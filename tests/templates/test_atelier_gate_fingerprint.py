"""Contract R5 of batch 1b: fingerprint of the pre-commit gate.

Reference: register `atelier-claude-lot1b.md`, §Contract B (items 13-20), C
(invariants), edge cases §D 14-27. The numbers between brackets refer to the
contract.

A skip is proven by a counter outside the tree: the step increments it, a skip
leaves it as is.
"""

import json
import os
import re
import signal
import subprocess
import textwrap
import time
from pathlib import Path

import pytest
from gate_helpers import (
    GATE,
    contract_fingerprint,
    declare_exemption,
    fixed_log_dir,
    forge_cache,
    json_cache,
)

SKIP_LINE = "GATE pre-commit: PASS (already green on this tree {} min ago)\n"
IS_ROOT = os.geteuid() == 0


def man(steps, commands, others=None):
    gates = {"pre-commit": steps}
    gates.update(others or {})
    return {"portes": gates, "commandes": commands}


@pytest.fixture
def green(repo, counter):
    """Repository whose pre-commit gate is a green step counting its runs."""

    def _green(**kw):
        c = counter()
        cmds = {"count": c.command}
        cmds.update(kw.pop("commands", {}))
        d = repo(manifest=man(kw.pop("steps", ["count"]), cmds, kw.pop("others", None)), **kw)
        return d, c

    return _green


def pass_gate(run_gate, d, **kw):
    r = run_gate(d, "--verdict", "pre-commit", **kw)
    assert r.returncode == 0, r.stdout + r.stderr
    return r


# ------------------------------------------------------- [B15] [B16] file


def test_json_gate_fingerprint_composed_per_contract(run_gate, green, gate_env):
    d, _ = green(files={"tracked.txt": "a\n"})
    (d / "untracked.txt").write_text("b\n")
    pass_gate(run_gate, d)
    content = json.loads(json_cache(d).read_text())
    assert set(content) == {"format", "fingerprint", "verdict", "date"}
    # L2: `format` stays 1 or becomes 2, at the implementer's choice.
    assert content["format"] in (1, 2) and type(content["format"]) is int
    assert content["verdict"] == "PASS"
    assert isinstance(content["date"], (int, float)) and abs(content["date"] - time.time()) < 60
    assert content["fingerprint"] == contract_fingerprint(d, gate_env, content["format"])


# ---------------------------------------------------------- [B18] [D14] skip


def test_skip_line_single_exit_0_step_not_rerun(run_gate, green):
    d, c = green()
    pass_gate(run_gate, d)
    assert c.value() == 1
    r = pass_gate(run_gate, d)
    assert r.stdout == SKIP_LINE.format(0)
    assert r.stderr == ""
    assert c.value() == 1


def test_skip_touches_neither_log_nor_json(run_gate, green):
    # [D26] JSON not rewritten; [B18] no log touched.
    d, _ = green()
    pass_gate(run_gate, d)
    atelier = d / ".git" / "atelier"
    before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in atelier.iterdir()}
    time.sleep(0.05)  # mtime_ns must be able to move if the file were rewritten
    r = pass_gate(run_gate, d)
    assert r.stdout == SKIP_LINE.format(0)
    after = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in atelier.iterdir()}
    assert after == before


# ---------------------------------------------------- [D15] invalidations


def _fake_node(tmp_path, version):
    b = tmp_path / "fake-bin"
    b.mkdir(exist_ok=True)
    n = b / "node"
    n.write_text(f"#!/bin/sh\necho {version}\n")
    n.chmod(0o755)
    return str(b)


INVALIDATIONS = [
    "tracked-modified",
    "untracked-added",
    "tracked-deleted",
    "chmod-x",
    "manifest-modified",
    "commit-with-identical-tree",
    "node-version",
]


@pytest.mark.parametrize("case", INVALIDATIONS)
def test_change_reruns_gate(run_gate, green, git, tmp_path, gate_env, case):
    d, c = green(files={"tracked.txt": "a\n", "script.sh": "echo\n"})
    env = None
    if case == "node-version":
        env = {"PATH": _fake_node(tmp_path, "v1.0.0") + os.pathsep + gate_env["PATH"]}
    pass_gate(run_gate, d, env=env)
    assert c.value() == 1
    if case == "tracked-modified":
        (d / "tracked.txt").write_text("b\n")
    elif case == "untracked-added":
        (d / "new.txt").write_text("n\n")
    elif case == "tracked-deleted":
        (d / "tracked.txt").unlink()
    elif case == "chmod-x":
        (d / "script.sh").chmod(0o755)
    elif case == "manifest-modified":
        p = d / ".claude" / "project.json"
        p.write_text(p.read_text() + "\n")
    elif case == "commit-with-identical-tree":
        git(d, "commit", "-q", "--allow-empty", "-m", "empty")
    elif case == "node-version":
        _fake_node(tmp_path, "v2.0.0")
    r = pass_gate(run_gate, d, env=env)
    assert "already green" not in r.stdout
    assert c.value() == 2


def test_change_same_second_as_indexing_then_gate_next_second_reruns(run_gate, repo, counter):
    # [B15] [D15] « tracked modified » in the « racy git » window: the file is
    # indexed then modified (same size) within the same second S, and the next
    # gate starts at S+1. The real index, written at S, stays « racy » for git
    # (content re-read); a copy that does not keep its date loses that guard.
    # The test puts each step in its own second; if the machine is too slow to
    # hold S, it starts over (the timing, not the assertion).
    for _ in range(8):
        while time.time() % 1 > 0.05:
            time.sleep(0.005)
        s = int(time.time())
        c = counter(f"counter-{s}")
        d = repo(
            manifest=man(["count"], {"count": c.command}),
            files={"tracked.txt": "a\n"},
            name=f"repo-{s}",
        )
        pass_gate(run_gate, d)
        (d / "tracked.txt").write_text("b\n")
        if int(time.time()) == s:
            break
    else:
        pytest.skip("machine too slow to hold one second")
    while int(time.time()) == s:
        time.sleep(0.01)
    r = pass_gate(run_gate, d)
    assert "already green" not in r.stdout
    assert c.value() == 2


def test_ignored_file_modified_still_skipped(run_gate, green):
    # [D16] Accepted limit: `git add -A` does not see ignored files.
    d, c = green(files={".gitignore": "ignored.txt\n"})
    (d / "ignored.txt").write_text("1\n")
    pass_gate(run_gate, d)
    (d / "ignored.txt").write_text("2\n")
    r = pass_gate(run_gate, d)
    assert r.stdout == SKIP_LINE.format(0)
    assert c.value() == 1


# ------------------------------------------------------- [B15] [D17] index


def test_real_index_never_written(run_gate, green, git):
    d, _ = green(files={"tracked.txt": "a\n"})
    (d / "tracked.txt").write_text("modified\n")
    (d / "untracked.txt").write_text("n\n")
    index = d / ".git" / "index"
    # `git status` refreshes the index: it runs before the fingerprint is taken.
    status = git(d, "status", "--porcelain")
    before = (index.read_bytes(), index.stat().st_mtime_ns)
    time.sleep(0.05)
    pass_gate(run_gate, d)
    assert (index.read_bytes(), index.stat().st_mtime_ns) == before
    assert git(d, "diff", "--cached", "--name-only") == ""
    assert git(d, "status", "--porcelain") == status


def _bare_repo(tmp_path, counter, git):
    c = counter()
    d = tmp_path / "bare"
    d.mkdir()
    git(d, "init", "-q", "-b", "main")
    (d / ".claude").mkdir()
    (d / ".claude" / "project.json").write_text(json.dumps(man(["count"], {"count": c.command})))
    return d, c


def test_repo_without_commit_nor_index_untracked_manifest_refused(run_gate, tmp_path, counter, git):
    # S17: with neither commit nor index the manifest is untracked, so the scope check
    # refuses it explicitly, before any step and any cache. (The fingerprint of a
    # repository without commit is tested below with a staged manifest: the cache only
    # exists on pre-commit, which is also the gate that checks the manifest is tracked.)
    d, c = _bare_repo(tmp_path, counter, git)
    assert not (d / ".git" / "index").exists()
    r = run_gate(d, "--verdict", "pre-commit")
    assert r.returncode == 1, r.stdout + r.stderr
    assert '.claude/project.json is not tracked by git: run "git add' in r.stdout
    assert c.value() == 0
    assert not (d / ".git" / "index").exists()
    assert not json_cache(d).exists()


def test_repo_without_commit_fingerprint_computed(run_gate, tmp_path, counter, git, gate_env):
    # Same property as before S17 (fingerprint computed with no commit: head=none), the
    # manifest being now staged, the index exists; it is still only read, never written.
    d, c = _bare_repo(tmp_path, counter, git)
    git(d, "add", ".claude/project.json")
    assert (
        subprocess.run(
            ["git", "rev-parse", "-q", "--verify", "HEAD"], cwd=d, check=False
        ).returncode
        != 0
    )
    index = d / ".git" / "index"
    before = (index.read_bytes(), index.stat().st_mtime_ns)
    pass_gate(run_gate, d)
    assert (index.read_bytes(), index.stat().st_mtime_ns) == before
    content = json.loads(json_cache(d).read_text())
    assert content["fingerprint"] == contract_fingerprint(d, gate_env, content["format"])
    r = pass_gate(run_gate, d)
    assert r.stdout == SKIP_LINE.format(0)
    assert c.value() == 1


def test_gitindexfile_not_exported_to_steps(run_gate, green, tmp_path):
    output = tmp_path / "step-env"
    d, _ = green(commands={"env": f"echo \"[${{GIT_INDEX_FILE-}}]\" > '{output}'"}, steps=["env"])
    pass_gate(run_gate, d)
    assert output.read_text() == "[]\n"


# ------------------------------------------------ [D18] real git commit -a


def test_under_a_real_git_commit_skip_works(root, repo, counter, git, tmp_path, gate_env):
    c = counter()
    allowed = tmp_path / "message-allowed"
    d = repo(
        manifest=man(["count"], {"count": c.command}),
        files={
            "tracked.txt": "a\n",
            ".githooks/pre-commit": (root / "templates" / "githooks" / "pre-commit").read_text(),
            ".githooks/atelier-gate.sh": GATE.read_text(),
            # The commit-msg hook makes the commit fail as long as `allowed`
            # (outside the tree) does not exist: HEAD does not move between attempts.
            ".githooks/commit-msg": f"#!/bin/sh\n[ -f '{allowed}' ]\n",
        },
    )
    for h in ("pre-commit", "atelier-gate.sh", "commit-msg"):
        (d / ".githooks" / h).chmod(0o755)
    git(d, "add", "-A")
    git(d, "commit", "-q", "--no-verify", "-m", "hooks")
    git(d, "config", "core.hooksPath", ".githooks")
    (d / "tracked.txt").write_text("modified\n")
    (d / "new.txt").write_text("untracked\n")

    def commit():
        return subprocess.run(
            ["git", "commit", "-a", "-m", "attempt"],
            cwd=d,
            env=gate_env,
            capture_output=True,
            text=True,
            check=False,
        )

    first = commit()
    assert first.returncode != 0  # commit-msg
    assert c.value() == 1
    assert "GATE pre-commit: PASS" in first.stdout + first.stderr
    second = commit()
    assert c.value() == 1
    assert SKIP_LINE.format(0).strip() in second.stdout + second.stderr
    allowed.write_text("")
    third = commit()
    assert third.returncode == 0, third.stdout + third.stderr
    assert c.value() == 1
    for r in (first, second, third):
        output = (r.stdout + r.stderr).lower()
        assert "fatal" not in output and "error" not in output
    assert git(d, "show", "HEAD:tracked.txt") == "modified"


# ------------------------------------------------------- [B13] scope


@pytest.mark.parametrize("gate", ["pre-push", "other"])
def test_other_gate_green_no_json(run_gate, green, gate):
    d, _ = green(others={gate: ["count"]})
    r = run_gate(d, "--verdict", gate)
    assert r.returncode == 0
    assert not (d / ".git" / "atelier" / "gate-pre-commit.json").exists()
    assert not list((d / ".git" / "atelier").glob("*.json"))


def test_classic_mode_pre_commit_neither_writes_nor_reads(run_gate, green, gate_env):
    # [A2] [D1]
    d, c = green()
    r = run_gate(d, "pre-commit")
    assert r.returncode == 0
    assert not json_cache(d).exists()
    p = forge_cache(d, contract_fingerprint(d, gate_env), int(time.time()))
    txt = p.read_text()
    run_gate(d, "pre-commit")
    assert c.value() == 2
    assert p.read_text() == txt


def test_classic_mode_red_does_not_delete_json(run_gate, green, gate_env):
    # [A2] without --verdict, no fingerprint written — deleting is writing one.
    d, _ = green(commands={"r": "false"}, steps=["r"])
    p = forge_cache(d, "x" * 64, int(time.time()))
    assert run_gate(d, "pre-commit").returncode == 1
    assert p.exists()


def test_ci_neither_reads_nor_writes(run_gate, green, gate_env):
    d, c = green()
    pass_gate(run_gate, d, env={"CI": "1"})
    assert not json_cache(d).exists()
    p = forge_cache(d, contract_fingerprint(d, gate_env), int(time.time()) - 5)
    txt = p.read_text()
    r = pass_gate(run_gate, d, env={"CI": "1"})
    assert "already green" not in r.stdout
    assert c.value() == 2
    assert p.read_text() == txt


# --------------------------------------------- [B14] [D20] ATELIER_NO_CACHE
#
# Contract F3 (batch 1a-2): `ATELIER_NO_CACHE`, former name `ATELIER_SANS_CACHE`
# still read; the first non-empty one wins; `0`/empty = cache.

NO_CACHE_VARS = ["ATELIER_NO_CACHE", "ATELIER_SANS_CACHE"]


@pytest.mark.parametrize("var", NO_CACHE_VARS)
@pytest.mark.parametrize("value", ["1", "yes"])
def test_no_cache_reruns_and_rewrites(run_gate, green, value, var):
    d, c = green()
    pass_gate(run_gate, d)
    p = json_cache(d)
    old = json.loads(p.read_text())
    old["date"] -= 100
    p.write_text(json.dumps(old))
    r = pass_gate(run_gate, d, env={var: value})
    assert "already green" not in r.stdout
    assert c.value() == 2
    new = json.loads(p.read_text())
    assert new["date"] > old["date"]
    assert new["fingerprint"] == old["fingerprint"]


@pytest.mark.parametrize("var", NO_CACHE_VARS)
@pytest.mark.parametrize("value", ["0", ""])
def test_no_cache_zero_or_empty_skipped(run_gate, green, value, var):
    d, c = green()
    pass_gate(run_gate, d)
    r = pass_gate(run_gate, d, env={var: value})
    assert r.stdout == SKIP_LINE.format(0)
    assert c.value() == 1


# --------------------------------------------------- [B20] never cached


def test_fail_after_pass_on_same_tree_deletes_json(run_gate, green, counter):
    # [D21] the step depends on an ignored file: same fingerprint, different verdict.
    d, c = green(
        files={".gitignore": "flag\n"},
        commands={"flag": "test -f flag"},
        steps=["count", "flag"],
    )
    (d / "flag").write_text("")
    pass_gate(run_gate, d)
    assert json_cache(d).exists()
    (d / "flag").unlink()
    r = run_gate(d, "--verdict", "pre-commit", env={"ATELIER_SANS_CACHE": "1"})
    assert r.returncode == 1
    assert not json_cache(d).exists()
    (d / "flag").write_text("")
    r = pass_gate(run_gate, d)
    assert "already green" not in r.stdout
    assert c.value() == 3


def test_gate_incomplete_no_json(run_gate, green):
    d, _ = green(steps=["count", "lacking"])
    r = run_gate(d, "--verdict", "pre-commit")
    assert r.returncode == 2
    assert not json_cache(d).exists()


def test_json_pass_valid_and_step_missing_exit_2_without_skip(run_gate, green, gate_env):
    # [D22] [C] the cache is only read after the MISSING detection: the JSON is
    # forged with this tree's exact fingerprint, so a skip would be possible.
    d, _ = green(steps=["count", "lacking"])
    forge_cache(d, contract_fingerprint(d, gate_env), int(time.time()) - 5)
    r = run_gate(d, "--verdict", "pre-commit")
    assert r.returncode == 2
    assert "already green" not in r.stdout
    assert "~ lacking: missing from the manifest (step skipped)" in r.stdout
    assert not json_cache(d).exists()


CONFLICTS = {
    # F2 (batch 1a-2): a new key next to its former name is a manifest error.
    "conflict-gates": {"gates": {"pre-commit": []}, "portes": {"pre-commit": []}, "commands": {}},
    "conflict-commands": {"gates": {"pre-commit": []}, "commands": {}, "commandes": {}},
    "conflict-fingerprint": {
        "gates": {"pre-commit": []},
        "commands": {},
        "fingerprint_without_index": True,
        "empreinte_sans_index": True,
    },
}


@pytest.mark.parametrize("case", ["unreadable", "unknown-gate", *CONFLICTS])
def test_json_pass_valid_and_manifest_in_error_exit_2_without_skip(run_gate, repo, gate_env, case):
    # [D3] [C] same JSON with the exact fingerprint: manifest errors come first.
    if case == "unreadable":
        txt = "{oops"
    elif case == "unknown-gate":
        txt = json.dumps({"portes": {"p": []}, "commandes": {}})
    else:
        txt = json.dumps(CONFLICTS[case])
    d = repo(manifest=txt)
    forge_cache(d, contract_fingerprint(d, gate_env), int(time.time()) - 5)
    classic = run_gate(d, "pre-commit")
    assert json_cache(d).exists()  # [A2] the classic mode does not touch it
    r = run_gate(d, "--verdict", "pre-commit")
    assert r.returncode == 2
    assert r.stderr == classic.stderr
    assert r.stdout == ""
    assert not json_cache(d).exists()
    if case in CONFLICTS:
        assert "both '" in r.stderr and "are set; keep only '" in r.stderr, r.stderr


def test_json_exists_and_manifest_missing_exit_2_json_deleted(run_gate, repo):
    d = repo()
    forge_cache(d, "x" * 64, int(time.time()))
    r = run_gate(d, "--verdict", "pre-commit")
    assert r.returncode == 2
    assert r.stderr.startswith("atelier: no manifest")
    assert not json_cache(d).exists()


def test_malformed_usage_does_not_delete_json(run_gate, green):
    # Implementer decision: undetermined gate, JSON left in place.
    d, _ = green()
    p = forge_cache(d, "x" * 64, int(time.time()))
    assert run_gate(d, "--verdict", "pre-commit", "extra").returncode == 2
    assert p.exists()


def test_empty_gate_does_not_touch_json(run_gate, repo):
    d = repo(manifest=man([], {}))
    r = run_gate(d, "--verdict", "pre-commit")
    assert r.returncode == 0
    assert not json_cache(d).exists()
    p = forge_cache(d, "x" * 64, 12)
    txt = p.read_text()
    run_gate(d, "--verdict", "pre-commit")
    assert p.read_text() == txt


def test_step_creating_an_untracked_file_pass_without_json(run_gate, green):
    # [D23] fingerprint computed again after the steps: different, no write.
    d, c = green(
        commands={"creates": "date +%s%N > created-$RANDOM.txt"}, steps=["count", "creates"]
    )
    r = pass_gate(run_gate, d)
    assert r.stdout.splitlines()[-1] == "GATE pre-commit: PASS"
    assert not json_cache(d).exists()
    pass_gate(run_gate, d)
    assert c.value() == 2


# ------------------------------------------------------ [B17] [D24] clock


@pytest.mark.parametrize(
    "offset,minutes",
    [(-1790, 29), (-1800, None), (60, None), (-150, 2), (0, 0)],
    ids=[
        "minus-1790-skipped",
        "minus-1800-rerun",
        "future-rerun",
        "minus-150-two-min",
        "now",
    ],
)
def test_validity_thirty_minutes(run_gate, green, offset, minutes):
    # `date` rewritten after a real PASS. The -1790 case leaves ten seconds of
    # margin before the 30 min (1790 s = 29 min); the -1800 case is the exact
    # bound and does not flip if a second elapses. The gate offers no injectable
    # clock (debt reported in the register).
    d, c = green()
    pass_gate(run_gate, d)
    p = json_cache(d)
    content = json.loads(p.read_text())
    content["date"] = int(time.time()) + offset
    p.write_text(json.dumps(content))
    r = pass_gate(run_gate, d)
    if minutes is None:
        assert "already green" not in r.stdout
        assert c.value() == 2
    else:
        assert r.stdout == SKIP_LINE.format(minutes)
        assert c.value() == 1


# ----------------------------------------------- [B17] [D25] invalid JSONs


def _alter(case, p):
    content = json.loads(p.read_text())
    if case == "corrupt":
        p.write_text("{oops")
    elif case == "truncated":
        t = p.read_text()
        p.write_text(t[: len(t) // 2])
    elif case == "empty":
        p.write_text("")
    elif case == "list":
        p.write_text(json.dumps([content]))
    elif case == "format-2":
        p.write_text(json.dumps(dict(content, format=2)))
    elif case == "format-string":
        p.write_text(json.dumps(dict(content, format="1")))
    elif case == "format-boolean":
        p.write_text(json.dumps(dict(content, format=True)))
    elif case == "verdict-fail":
        p.write_text(json.dumps(dict(content, verdict="FAIL")))
    elif case == "fingerprint-other":
        p.write_text(json.dumps(dict(content, fingerprint="0" * 64)))
    elif case.startswith("without-"):
        del content[case[8:]]
        p.write_text(json.dumps(content))
    elif case == "date-string":
        p.write_text(json.dumps(dict(content, date=str(content["date"]))))
    elif case == "date-boolean":
        p.write_text(json.dumps(dict(content, date=True)))
    elif case == "date-null":
        p.write_text(json.dumps(dict(content, date=None)))
    elif case == "date-nan":
        p.write_text(json.dumps(content).replace(str(content["date"]), "NaN"))
    elif case == "date-huge":
        p.write_text(json.dumps(content).replace(str(content["date"]), "1e400"))
    elif case == "unreadable":
        p.chmod(0)
    elif case == "directory":
        p.unlink()
        p.mkdir()
    else:
        raise AssertionError(case)


INVALID_JSONS = [
    "corrupt",
    "truncated",
    "empty",
    "list",
    "format-2",
    "format-string",
    "format-boolean",
    "verdict-fail",
    "fingerprint-other",
    "without-format",
    "without-fingerprint",
    "without-verdict",
    "without-date",
    "date-string",
    "date-boolean",
    "date-null",
    "date-nan",
    "date-huge",
    pytest.param("unreadable", marks=pytest.mark.skipif(IS_ROOT, reason="root reads a 000 file")),
    "directory",
]


@pytest.mark.parametrize("case", INVALID_JSONS)
def test_invalid_json_reruns_without_noise(run_gate, green, case):
    d, c = green()
    pass_gate(run_gate, d)
    p = json_cache(d)
    _alter(case, p)
    try:
        r = run_gate(d, "--verdict", "pre-commit")
    finally:
        if p.exists() and not p.is_dir():
            p.chmod(0o644)
    assert r.returncode == 0
    assert r.stderr == ""
    assert "already green" not in r.stdout
    assert r.stdout.splitlines()[-1] == "GATE pre-commit: PASS"
    assert c.value() == 2


# --------------------------------------------- [B19] [D26] write failure


@pytest.mark.skipif(IS_ROOT, reason="root writes into a 555 directory")
@pytest.mark.parametrize("step,code", [("true", 0), ("false", 1)])
def test_read_only_atelier_dir_does_not_affect_code(run_gate, green, step, code):
    d, _ = green(commands={"e": step}, steps=["count", "e"])
    run_gate(d, "--verdict", "pre-commit")  # creates .git/atelier
    (d / "new-tracked.txt").write_text("changes the fingerprint\n")
    atelier = d / ".git" / "atelier"
    atelier.chmod(0o555)
    try:
        r = run_gate(d, "--verdict", "pre-commit")
    finally:
        atelier.chmod(0o755)
    assert r.returncode == code
    assert r.stderr == ""
    expected = "GATE pre-commit: PASS" if code == 0 else "GATE pre-commit: FAIL (1 step(s))"
    assert r.stdout.splitlines()[-1] == expected
    assert not list(atelier.glob("*.tmp"))


# ------------------------------------------------ [B19] [D27] temporaries


def test_no_residual_temp_after_pass_and_fail(run_gate, green, gate_env):
    d, _ = green(commands={"r": "test -f flag"}, steps=["count", "r"])
    (d / "flag").write_text("")
    pass_gate(run_gate, d)
    pass_gate(run_gate, d, env={"ATELIER_NO_CACHE": "1"})
    (d / "flag").unlink()
    run_gate(d, "--verdict", "pre-commit")
    assert not list((d / ".git" / "atelier").glob("*.tmp"))
    assert not list(Path(gate_env["TMPDIR"]).iterdir())


def _wait(path, delay=20.0):
    end = time.monotonic() + delay
    while not path.exists():
        assert time.monotonic() < end, f"{path} never created"
        time.sleep(0.02)


@pytest.mark.parametrize("phase", ["fingerprint", "step"])
def test_sigterm_leaves_neither_index_temp_nor_tmp(tmp_path, green, gate_env, phase):
    # `node -v` (fingerprint) or the step signals its start then sleeps: the gate
    # receives SIGTERM at that moment.
    flag = tmp_path / "running"
    b = tmp_path / "bin-slow"
    b.mkdir()
    node = b / "node"
    slow = (
        f"#!/bin/sh\n: > '{flag}'\nsleep 5\necho v0\n"
        if phase == "fingerprint"
        else "#!/bin/sh\necho v0\n"
    )
    node.write_text(slow)
    node.chmod(0o755)
    step = "true" if phase == "fingerprint" else f": > '{flag}'; sleep 5"
    d, _ = green(commands={"e": step}, steps=["e"])
    env = dict(gate_env, PATH=str(b) + os.pathsep + gate_env["PATH"])
    p = subprocess.Popen(
        ["bash", str(GATE), "--verdict", "pre-commit"],
        cwd=d,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        _wait(flag)
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=20)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    assert p.returncode != 0
    assert not list(Path(gate_env["TMPDIR"]).iterdir())
    atelier = d / ".git" / "atelier"
    assert not (atelier.exists() and list(atelier.glob("*.tmp")))
    assert not json_cache(d).exists()


def test_stdlib_only_neither_jq_nor_sha256sum(tmp_path, run_gate, green, gate_env):
    # [C] the gate runs without jq nor sha256sum/shasum in the PATH.
    b = tmp_path / "bin-trap"
    b.mkdir()
    trace = tmp_path / "trap-called"
    for tool in ("jq", "sha256sum", "shasum", "openssl"):
        f = b / tool
        f.write_text(f"#!/bin/sh\necho {tool} >> '{trace}'\nexit 1\n")
        f.chmod(0o755)
    d, _ = green()
    env = {"PATH": str(b) + os.pathsep + gate_env["PATH"]}
    pass_gate(run_gate, d, env=env)
    r = pass_gate(run_gate, d, env=env)
    assert r.stdout == SKIP_LINE.format(0)
    assert not trace.exists()


@pytest.mark.skipif(IS_ROOT, reason="root reads a 000 file")
def test_fingerprint_uncomputable_pass_without_json_nor_line(run_gate, green):
    # [B15] an unreadable untracked file makes `git add -A` fail: no cache for this
    # call, no extra line, verdict unchanged.
    d, c = green()
    secret = d / "unreadable.txt"
    secret.write_text("x\n")
    secret.chmod(0)
    try:
        r1 = run_gate(d, "--verdict", "pre-commit")
        r2 = run_gate(d, "--verdict", "pre-commit")
    finally:
        secret.chmod(0o644)
    for r in (r1, r2):
        assert r.returncode == 0
        assert r.stderr == ""
        lines = r.stdout.splitlines()
        assert len(lines) == 2 and lines[-1] == "GATE pre-commit: PASS"
    assert not json_cache(d).exists()
    assert c.value() == 2


# =====================================================================
# Fixes after review (batch 1b register, « Contract of the fixes »)
# K2 = S2, K3 = S3/R3, K5 = S5. Tests written from the contract.
# =====================================================================

# ---------------------------------- [K2] [S2] JSON not deletable after a FAIL


def _pass_then_fail_on_same_tree(run_gate, green, counter, perms, also_file):
    """PASS (JSON written), step made red by an ignored file (same fingerprint),
    `atelier/` in 555 (and the JSON in 444 if `also_file`), then forced FAIL."""
    d, c = green(
        files={".gitignore": "flag\n"},
        commands={"flag": "test -f flag"},
        steps=["count", "flag"],
    )
    (d / "flag").write_text("")
    pass_gate(run_gate, d)
    assert json_cache(d).exists()
    (d / "flag").unlink()
    if also_file:
        perms(json_cache(d), 0o444)
    perms(d / ".git" / "atelier", 0o555)
    r = run_gate(d, "--verdict", "pre-commit", env={"ATELIER_NO_CACHE": "1"})
    return d, c, r


@pytest.mark.skipif(IS_ROOT, reason="root deletes in a 555 directory")
def test_fail_json_not_deletable_rewritten_as_fail_and_no_skip_after(
    run_gate, green, counter, restored_perms
):
    d, c, r = _pass_then_fail_on_same_tree(
        run_gate, green, counter, restored_perms, also_file=False
    )
    assert r.returncode == 1
    assert r.stderr == ""
    assert not any("cannot be invalidated" in x for x in r.stdout.splitlines())
    assert json.loads(json_cache(d).read_text())["verdict"] == "FAIL"
    # Normal call, same tree, still red: never a skip.
    r = run_gate(d, "--verdict", "pre-commit")
    assert "already green" not in r.stdout
    assert r.returncode == 1
    assert c.value() == 3


@pytest.mark.skipif(IS_ROOT, reason="root writes into a 555 directory and a 444 file")
def test_fail_json_neither_deletable_nor_rewritable_says_so_without_changing_code(
    run_gate, green, counter, restored_perms
):
    _d, _, r = _pass_then_fail_on_same_tree(
        run_gate, green, counter, restored_perms, also_file=True
    )
    assert r.returncode == 1
    assert r.stderr == ""
    signal_ = [
        x
        for x in r.stdout.splitlines()
        if x.startswith("atelier: gate cache cannot be invalidated: ")
    ]
    assert len(signal_) == 1, r.stdout
    assert signal_[0].endswith("gate-pre-commit.json")
    assert "GATE pre-commit: FAIL (1 step(s))" in r.stdout.splitlines()


# ------------------------------------- [K3] [S3] [R3] deeply nested JSON


@pytest.mark.parametrize(
    "content",
    ["[" * 200_000, '{"a":' * 100_000],
    ids=["brackets", "objects"],
)
def test_deeply_nested_json_no_cache_no_traceback_and_does_not_block(run_gate, green, content):
    d, c = green()
    pass_gate(run_gate, d)
    json_cache(d).write_text(content + "\n")
    r = run_gate(d, "--verdict", "pre-commit")
    assert "Traceback" not in r.stdout + r.stderr
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stderr == ""
    assert "already green" not in r.stdout
    assert r.stdout.splitlines()[-1] == "GATE pre-commit: PASS"
    assert c.value() == 2
    # The faulty file does not survive: the next call skips normally.
    r = pass_gate(run_gate, d)
    assert r.stdout == SKIP_LINE.format(0)
    assert c.value() == 2


# ------------------------------------------- [K5] [S5] single logs directory


def _gate_dir(gate_env, root):
    return fixed_log_dir(gate_env["TMPDIR"], root)


def test_outside_git_logs_in_a_single_reused_dir(run_gate, tmp_path, gate_env):
    h = tmp_path / "outsidegit"
    (h / ".claude").mkdir(parents=True)
    (h / ".claude" / "project.json").write_text(
        json.dumps({"portes": {"p": ["a"]}, "commandes": {"a": "cat src.txt; exit 1"}})
    )
    (h / "src.txt").write_text("first\n")
    logs = []
    for content in ("first\n", "second\n"):
        (h / "src.txt").write_text(content)
        r = run_gate(h, "--verdict", "p")
        assert r.returncode == 1
        logs.append(r.stdout.split(" — log: ")[1].splitlines()[0])
    expected = _gate_dir(gate_env, h) / "gate-p-a.log"
    assert logs == [str(expected), str(expected)]
    assert expected.read_text() == "$ cat src.txt; exit 1\nsecond\n"
    assert list(Path(gate_env["TMPDIR"]).iterdir()) == [_gate_dir(gate_env, h)]


@pytest.mark.skipif(IS_ROOT, reason="root writes into a 555 directory")
def test_atelier_not_writable_logs_in_a_single_reused_dir(run_gate, repo, gate_env, restored_perms):
    d = repo(manifest={"portes": {"p": ["a"]}, "commandes": {"a": "exit 1"}})
    atelier = d / ".git" / "atelier"
    atelier.mkdir()
    restored_perms(atelier, 0o555)
    seen = []
    for _ in range(2):
        r = run_gate(d, "--verdict", "p")
        assert r.returncode == 1
        seen.append(r.stdout.split(" — log: ")[1].splitlines()[0])
    expected = _gate_dir(gate_env, d) / "gate-p-a.log"
    assert seen == [str(expected), str(expected)]
    assert expected.is_file()
    assert list(Path(gate_env["TMPDIR"]).iterdir()) == [_gate_dir(gate_env, d)]


# =====================================================================
# Fixes after adversarial 1 (batch 1b register, « Contract of the fixes after
# adversarial 1 »): L1, L2, L3, L6 (cache read under lock). Each test is built
# on the repro of the source finding (A1, A2, A3, A6).
# =====================================================================

# ------------------------------------------- [L1] [A1] fallback logs directory


def _outside_git(tmp_path, name, output="trace"):
    """Project outside git: a green step `v`, a red `r` (code 3) that writes `output`."""
    h = tmp_path / name
    (h / ".claude").mkdir(parents=True)
    (h / ".claude" / "project.json").write_text(
        json.dumps(
            {"portes": {"p": ["v", "r"]}, "commandes": {"v": "true", "r": f"echo {output}; exit 3"}}
        )
    )
    return h


def _log_cited(r):
    return Path(r.stdout.split(" — log: ")[1].splitlines()[0])


def _gate_runs_normally(r, output="trace"):
    """The gate does not fail on its logs directory: `v` green, `r` red with its
    own code, cited log readable and holding `r`'s output."""
    assert "gate error" not in r.stdout, r.stdout
    assert r.returncode == 1, r.stdout + r.stderr
    lines = r.stdout.splitlines()
    assert any(x.startswith("✓ v (") for x in lines), r.stdout
    assert any(x.startswith("✗ r (") and ", code 3) — " in x for x in lines), r.stdout
    log = _log_cited(r)
    assert log.is_file() and output in log.read_text()
    return log


def _fresh_fallback(log, gate_env, fixed):
    """The log lives in a fresh `atelier-gate-*` directory under TMPDIR, private
    (0700), which is not the refused fixed name."""
    folder = log.parent
    assert folder != fixed
    assert folder.parent == Path(gate_env["TMPDIR"])
    assert folder.name.startswith("atelier-gate-")
    assert not folder.is_symlink() and folder.is_dir()
    st = os.lstat(folder)
    assert st.st_uid == os.getuid()
    assert st.st_mode & 0o777 == 0o700


def test_fallback_per_project_two_projects_outside_git_two_dirs(run_gate, tmp_path, gate_env):
    # A6 mirror: the fallback was shared by all the user's projects.
    x = _outside_git(tmp_path, "project-x", "output-of-x")
    y = _outside_git(tmp_path, "project-y", "output-of-y")
    rx = run_gate(x, "--verdict", "p")
    ry = run_gate(y, "--verdict", "p")
    jx = _gate_runs_normally(rx, "output-of-x")
    jy = _gate_runs_normally(ry, "output-of-y")
    assert jx.parent == fixed_log_dir(gate_env["TMPDIR"], x)
    assert jy.parent == fixed_log_dir(gate_env["TMPDIR"], y)
    assert jx.parent != jy.parent
    # The log cited for X still holds X's output after Y's run.
    assert "output-of-x" in jx.read_text() and "output-of-y" not in jx.read_text()


REFUSED_FIXED_NAMES = ["link-to-a-dir", "broken-link", "file", "non-writable-dir"]


@pytest.mark.parametrize("case", REFUSED_FIXED_NAMES)
def test_fixed_name_refused_under_my_uid_fallback_on_fresh_dir_per_call(
    run_gate, tmp_path, gate_env, restored_perms, case
):
    if case == "non-writable-dir" and IS_ROOT:
        pytest.skip("root writes into a 555 directory")
    h = _outside_git(tmp_path, "outsidegit")
    fixed = fixed_log_dir(gate_env["TMPDIR"], h)
    target = tmp_path / "target"
    target.mkdir()
    if case == "link-to-a-dir":
        fixed.symlink_to(target)
    elif case == "broken-link":
        fixed.symlink_to(tmp_path / "nowhere")
    elif case == "file":
        fixed.write_text("taken\n")
    else:
        fixed.mkdir()
        restored_perms(fixed, 0o555)
    logs = []
    for _ in range(2):
        j = _gate_runs_normally(run_gate(h, "--verdict", "p"))
        _fresh_fallback(j, gate_env, fixed)
        logs.append(j)
    # « fresh for this call »: two calls, two directories.
    assert logs[0].parent != logs[1].parent
    # The refused fixed name is neither followed nor modified.
    assert list(target.iterdir()) == []
    assert not (tmp_path / "nowhere").exists()
    if case == "file":
        assert fixed.read_text() == "taken\n"
    if case == "non-writable-dir":
        assert list(fixed.iterdir()) == []


def _unshare_available():
    try:
        r = subprocess.run(
            ["unshare", "--map-root-user", "--map-auto", "true"],
            capture_output=True,
            check=False,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


@pytest.fixture
def other_owner():
    """Creates an entry owned by another uid, without root: `unshare --map-auto`
    (sub-uid from /etc/subuid, like the `podman unshare` of repro A1, without
    touching podman's state). Uid 1 of the namespace = first sub-uid. Removed on
    teardown."""
    if IS_ROOT:
        pytest.skip("the test targets an unprivileged user")
    if not Path("/etc/subuid").exists() or not _unshare_available():
        pytest.skip("no usable sub-uid (unshare --map-auto)")
    created = []

    def _create(path, link_to=None):
        if link_to is None:
            script = 'mkdir -m 777 "$1" && chown 1:1 "$1"'
        else:
            script = 'ln -s "$2" "$1" && chown -h 1:1 "$1"'
        # Real attempt: the `true` probe can pass while the chown to another uid
        # fails (userns restricted by AppArmor, no subuid range in CI).
        # Setup impossible, not a defect: skip.
        try:
            r = subprocess.run(
                [
                    "unshare",
                    "--map-root-user",
                    "--map-auto",
                    "sh",
                    "-c",
                    script,
                    "sh",
                    str(path),
                    str(link_to),
                ],
                capture_output=True,
                check=False,
                timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired) as e:
            pytest.skip(f"setup impossible (unshare --map-auto): {e}")
        if r.returncode != 0:
            pytest.skip(
                "setup impossible: unshare --map-auto failed "
                f"(code {r.returncode}): {r.stderr.decode(errors='replace').strip()[:200]}"
            )
        created.append(path)
        assert os.lstat(path).st_uid != os.getuid()

    yield _create
    for path in created:
        subprocess.run(
            ["unshare", "--map-root-user", "--map-auto", "rm", "-rf", str(path)],
            check=False,
            timeout=20,
        )


@pytest.mark.parametrize("form", ["dir", "link"])
def test_fixed_name_of_another_owner_fallback_without_gate_failure(
    run_gate, tmp_path, gate_env, restored_perms, other_owner, form
):
    # Repro A1: a local third party pre-creates the fixed name in a sticky TMPDIR (1777).
    tmpd = Path(gate_env["TMPDIR"])
    restored_perms(tmpd, 0o1777)
    h = _outside_git(tmp_path, "outsidegit")
    fixed = fixed_log_dir(tmpd, h)
    target = tmp_path / "target"
    target.mkdir()
    other_owner(fixed, link_to=target if form == "link" else None)
    j = _gate_runs_normally(run_gate(h, "--verdict", "p"))
    _fresh_fallback(j, gate_env, fixed)
    assert list(target.iterdir()) == []
    if form == "dir":
        assert list(fixed.iterdir()) == []


# ------------------------------------------------- [L2] [A2] index and branch


def test_index_add_without_tree_change_reruns_step_reading_index(run_gate, green, git):
    # Repro A2 without hook: `tree=` (after add -A) is the same before and after
    # `git add f.txt`; only the index changes.
    d, c = green(
        files={"f.txt": "base\n"},
        commands={"indexed": "! git diff --cached | grep -q '^+.*BROKEN'"},
        steps=["count", "indexed"],
    )
    (d / "f.txt").write_text("base\nBROKEN\n")
    (d / "g.txt").write_text("ok\n")
    git(d, "add", "g.txt")
    pass_gate(run_gate, d)
    assert c.value() == 1
    git(d, "add", "f.txt")
    r = run_gate(d, "--verdict", "pre-commit")
    assert "already green" not in r.stdout
    assert c.value() == 2
    assert r.returncode == 1, r.stdout
    assert r.stdout.splitlines()[-1] == "GATE pre-commit: FAIL (1 step(s))"


def test_commit_abandoned_then_forgotten_file_added_hook_refuses_commit(root, repo, git, gate_env):
    # Exact repro A2: `git commit` -> hook green on the partial index -> editor
    # quit without a message -> `git add` of the forgotten file -> `git commit -m`.
    d = repo(
        manifest=man(["indexed"], {"indexed": "! git diff --cached | grep -q '^+.*BROKEN'"}),
        files={
            "f.txt": "base\n",
            ".githooks/pre-commit": (root / "templates" / "githooks" / "pre-commit").read_text(),
            ".githooks/atelier-gate.sh": GATE.read_text(),
        },
    )
    for h in ("pre-commit", "atelier-gate.sh"):
        (d / ".githooks" / h).chmod(0o755)
    git(d, "add", "-A")
    git(d, "commit", "-q", "--no-verify", "-m", "hooks")
    git(d, "config", "core.hooksPath", ".githooks")
    before = git(d, "rev-parse", "HEAD")
    (d / "f.txt").write_text("base\nBROKEN\n")
    (d / "g.txt").write_text("ok\n")
    git(d, "add", "g.txt")

    def commit(*args, **env):
        return subprocess.run(
            ["git", "commit", *args],
            cwd=d,
            env=dict(gate_env, **env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )

    abandon = commit(GIT_EDITOR="true")
    assert abandon.returncode != 0
    assert "GATE pre-commit: PASS" in abandon.stdout + abandon.stderr
    assert git(d, "rev-parse", "HEAD") == before
    git(d, "add", "f.txt")
    second = commit("-m", "add")
    output = second.stdout + second.stderr
    assert "already green" not in output
    assert second.returncode != 0, output
    assert git(d, "rev-parse", "HEAD") == before
    assert "BROKEN" not in git(d, "show", "HEAD:f.txt")


@pytest.mark.parametrize("switches", ["switch-to-main", "detached-head"])
def test_reference_change_identical_tree_and_commit_reruns(run_gate, green, git, switches):
    # A2 mirror: PASS on `feature`, then same commit, other reference; tree identical
    # to the commit except the staged scope declaration (same property).
    d, c = green(
        commands={"branch": '[ "$(git symbolic-ref -q HEAD)" = refs/heads/feature ]'},
        steps=["count", "branch"],
    )
    git(d, "switch", "-q", "-c", "feature")
    # tree identical to the commit, except the staged scope declaration
    declare_exemption(d, "feature")
    pass_gate(run_gate, d)
    assert c.value() == 1
    if switches == "switch-to-main":
        git(d, "switch", "-q", "main")
    else:
        git(d, "switch", "-q", "--detach")
    r = run_gate(d, "--verdict", "pre-commit")
    assert "already green" not in r.stdout
    assert c.value() == 2
    assert r.returncode == 1, r.stdout


def test_json_gate_fingerprint_with_partial_index_and_detached_head(run_gate, green, git, gate_env):
    # index= distinct from tree= and from HEAD; ref= detached.
    d, _ = green(files={"a.txt": "a\n", "b.txt": "b\n"})
    git(d, "switch", "-q", "--detach")
    (d / "a.txt").write_text("a indexed\n")
    git(d, "add", "a.txt")
    (d / "b.txt").write_text("b not indexed\n")
    pass_gate(run_gate, d)
    content = json.loads(json_cache(d).read_text())
    assert content["fingerprint"] == contract_fingerprint(d, gate_env, content["format"])


# ------------------------------------------ [L3] [A3] neutralising the JSON


@pytest.mark.skipif(IS_ROOT, reason="root writes into a 555 directory and a 444 file")
def test_fail_json_neither_deletable_nor_rewritable_no_skip_after(
    run_gate, green, counter, restored_perms
):
    # Repro A3: FAIL with double invalidation failure, then normal call on the same tree.
    d, c, r = _pass_then_fail_on_same_tree(run_gate, green, counter, restored_perms, also_file=True)
    assert r.returncode == 1
    r = run_gate(d, "--verdict", "pre-commit")
    assert "already green" not in r.stdout
    assert r.returncode == 1, r.stdout
    assert c.value() == 3


@pytest.mark.skipif(IS_ROOT, reason="root writes into a 555 directory and a 444 file")
def test_json_pass_not_neutralisable_never_skips_and_says_so(run_gate, green, restored_perms):
    # Valid PASS, but neither deletable nor rewritable: the read does not skip,
    # the gate runs, writes no PASS and says so.
    d, c = green()
    pass_gate(run_gate, d)
    restored_perms(json_cache(d), 0o444)
    restored_perms(d / ".git" / "atelier", 0o555)
    for expected in (2, 3):
        r = run_gate(d, "--verdict", "pre-commit")
        assert r.returncode == 0, r.stdout + r.stderr
        assert "already green" not in r.stdout
        assert c.value() == expected
        signal_ = [
            x
            for x in r.stdout.splitlines()
            if x.startswith("atelier: gate cache cannot be invalidated: ")
        ]
        assert len(signal_) == 1 and signal_[0].endswith("gate-pre-commit.json"), r.stdout
        assert r.stdout.splitlines()[-1] == "GATE pre-commit: PASS"


def test_sigterm_during_a_step_never_leaves_a_pass(tmp_path, green, gate_env):
    # A3 mirror: same tree, verdict turned red (ignored file), non-skipped run
    # (stale PASS) interrupted after a ✗: the JSON no longer says PASS.
    flag = tmp_path / "running"
    armed = tmp_path / "armed"
    d, _ = green(
        files={".gitignore": "flag\n"},
        commands={
            "flag": "test -f flag",
            "sleeps": f"if [ -e '{armed}' ]; then : > '{flag}'; sleep 30; fi",
        },
        steps=["flag", "sleeps"],
    )
    (d / "flag").write_text("")
    r = subprocess.run(
        ["bash", str(GATE), "--verdict", "pre-commit"],
        cwd=d,
        env=gate_env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert r.returncode == 0, r.stdout
    p = json_cache(d)
    content = json.loads(p.read_text())
    assert content["verdict"] == "PASS"
    content["date"] = int(time.time()) - 3600  # stale: the next run is not skipped
    p.write_text(json.dumps(content))
    (d / "flag").unlink()
    armed.write_text("")
    proc = subprocess.Popen(
        ["bash", str(GATE), "--verdict", "pre-commit"],
        cwd=d,
        env=gate_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        _wait(flag)
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert proc.returncode != 0
    assert not p.exists() or json.loads(p.read_text()).get("verdict") != "PASS"


# ---------------------------------------- [L6] [A6] lock: reading the cache


def test_two_concurrent_pre_commits_second_waits_and_reads_first_pass(tmp_path, green, gate_env):
    # A starts its step (lock held); B, started meanwhile, waits for the lock then
    # reads A's PASS on the same tree: a single execution. Without a lock, B runs
    # the step, which frees A (file `go`): two executions. A waits for `go` at
    # most 4 s then comes out green: the correct outcome does not depend on the delay.
    flag = tmp_path / "a-started"
    go = tmp_path / "go"
    d, c = green(
        commands={
            "role": (
                f"if [ \"$ROLE\" = A ]; then : > '{flag}'; i=0; "
                f"while [ ! -e '{go}' ] && [ $i -lt 40 ]; do sleep 0.1; i=$((i+1)); done; "
                f"else : > '{go}'; fi"
            )
        },
        steps=["count", "role"],
    )

    def gate(role):
        return subprocess.Popen(
            ["bash", str(GATE), "--verdict", "pre-commit"],
            cwd=d,
            env=dict(gate_env, ROLE=role),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    a = gate("A")
    b = None
    try:
        _wait(flag)
        b = gate("B")
        sb, _ = b.communicate(timeout=60)
        sa, _ = a.communicate(timeout=60)
    finally:
        for p in (a, b):
            if p is not None and p.poll() is None:
                p.kill()
                p.wait()
    assert a.returncode == 0 and b.returncode == 0, sa + sb
    assert sa.splitlines()[-1] == "GATE pre-commit: PASS"
    # [P4] B first says it waits for the lock (waiting line), then skips.
    lines = sb.splitlines()
    assert len(lines) == 2 and WAIT.match(lines[0]), sb
    assert lines[1] + "\n" == SKIP_LINE.format(0), sb
    assert c.value() == 1


# ------------------------------------- [M1] [A10] nested gate (step that commits)


def _repo_with_hooks(root, repo, git, manifest, commit_msg=None):
    """Repository whose `core.hooksPath` points at the template's hooks and the batch's gate."""
    files = {
        "tracked.txt": "a\n",
        ".githooks/pre-commit": (root / "templates" / "githooks" / "pre-commit").read_text(),
        ".githooks/atelier-gate.sh": GATE.read_text(),
    }
    if commit_msg is not None:
        files[".githooks/commit-msg"] = commit_msg
    d = repo(manifest=manifest, files=files)
    for h in (d / ".githooks").iterdir():
        h.chmod(0o755)
    git(d, "add", "-A")
    git(d, "commit", "-q", "--no-verify", "-m", "hooks")
    git(d, "config", "core.hooksPath", ".githooks")
    return d


def _launch_bounded(args, cwd, env, delay=60):
    """Runs `args` in its own session, bounded to `delay` s: beyond, the whole
    session is killed (gate, nested git commit, nested gate) and the test fails on
    « deadlock ». Orphans are killed in every case."""
    p = subprocess.Popen(
        args,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        out, err = p.communicate(timeout=delay)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        pytest.fail(f"deadlock: {' '.join(args)} still running after {delay} s")
    finally:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    return p.returncode, out, err


# The strings watched in the logs are cut by quotes in the command: the
# `$ <command>` line heading the log does not contain them.
CONTROL_STEP = 'if [ -n "${NESTED:-}" ]; then r=nes"ted"; else r=out"er"; fi; echo "control-$r-end"'
NESTED_STEP = (
    'if [ -n "${NESTED:-}" ]; then echo "s-nes""ted"; else '
    'echo "s-out""er-before"; NESTED=1 git commit -q --allow-empty -m nested || exit 1; '
    'if [ -e .git/atelier/gate-pre-commit.json ]; then echo "json-written-""by-the-nested"; fi; '
    'echo "s-out""er-after"; fi'
)


def test_pre_commit_step_that_commits_neither_deadlock_nor_outer_log_rewritten(
    root, repo, git, gate_env
):
    # Repro A10: the nested gate waited for the lock held by the outer gate,
    # which waited for its step -> blocked forever, silently.
    d = _repo_with_hooks(root, repo, git, man(["t", "s"], {"t": CONTROL_STEP, "s": NESTED_STEP}))
    (d / "tracked.txt").write_text("modified\n")
    git(d, "add", "tracked.txt")
    _, out, err = _launch_bounded(["git", "commit", "-m", "outer"], d, gate_env)
    output = out + err
    # The outer gate's verdict, not `git commit`'s code: the nested commit has
    # already taken the index, and what git then does with the outer commit
    # (nothing to commit) is not the gate's business.
    assert "GATE pre-commit: PASS" in output.splitlines(), output
    assert "nested" in git(d, "log", "--format=%s").splitlines()
    atelier = d / ".git" / "atelier"
    t = (atelier / "gate-pre-commit-t.log").read_text(errors="replace")
    assert "control-outer-end" in t and "control-nested-end" not in t, t
    s = (atelier / "gate-pre-commit-s.log").read_text(errors="replace")
    assert "s-outer-before" in s and "s-outer-after" in s, s
    assert "s-nested" not in s and "\0" not in s, s
    # The nested gate wrote no JSON while the outer one was running.
    assert "json-written-by-the-nested" not in s, s


def test_nested_gate_neither_reads_nor_rewrites_json(root, repo, git, counter, gate_env, tmp_path):
    # Outer `pre-push` gate (no cache of its own) whose step commits; the hook
    # triggers a nested pre-commit gate while a valid PASS exists for this tree.
    # commit-msg always refuses: HEAD never moves.
    c = counter()
    d = _repo_with_hooks(
        root,
        repo,
        git,
        man(
            ["count"],
            {"count": c.command, "n": "NESTED=1 git commit -q --allow-empty -m nested; true"},
            {"pre-push": ["n"]},
        ),
        commit_msg="#!/bin/sh\nexit 1\n",
    )

    def commit_direct():
        return subprocess.run(
            ["git", "commit", "--allow-empty", "-m", "c"],
            cwd=d,
            env=gate_env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    # Control: outside nesting, the hook writes then reads this PASS (skip on the 2nd run).
    commit_direct()
    assert c.value() == 1
    second = commit_direct()
    assert c.value() == 1, second.stdout + second.stderr
    p = json_cache(d)
    content = json.loads(p.read_text())
    content["date"] = int(time.time()) - 60  # still valid, but recognisable
    p.write_text(json.dumps(content))
    before = p.read_bytes()

    rc, out, err = _launch_bounded(["bash", str(GATE), "--verdict", "pre-push"], d, gate_env)
    assert rc == 0, out + err
    assert c.value() == 2, "the nested gate skipped on the pre-commit gate's JSON"
    assert p.read_bytes() == before


# ------------------------------------------------------- [M4] Ctrl-C (SIGINT)


@pytest.mark.parametrize("target", ["gate", "group"])
def test_sigint_during_a_step_no_traceback_code_130_neither_pass_nor_temp(
    tmp_path, green, gate_env, target
):
    # Same setup as the SIGTERM test (stale PASS on this tree, verdict turned red,
    # run interrupted after a ✗). `gate`: `kill -INT <gate>`; `group`: what
    # Ctrl-C does at the terminal (the whole group, step included).
    flag = tmp_path / "running"
    armed = tmp_path / "armed"
    d, _ = green(
        files={".gitignore": "flag\n"},
        commands={
            "flag": "test -f flag",
            "sleeps": f"if [ -e '{armed}' ]; then : > '{flag}'; sleep 30; fi",
        },
        steps=["flag", "sleeps"],
    )
    (d / "flag").write_text("")
    r = subprocess.run(
        ["bash", str(GATE), "--verdict", "pre-commit"],
        cwd=d,
        env=gate_env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert r.returncode == 0, r.stdout
    p = json_cache(d)
    content = json.loads(p.read_text())
    content["date"] = int(time.time()) - 3600
    p.write_text(json.dumps(content))
    (d / "flag").unlink()
    armed.write_text("")
    proc = subprocess.Popen(
        ["bash", str(GATE), "--verdict", "pre-commit"],
        cwd=d,
        env=gate_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        _wait(flag)
        if target == "gate":
            proc.send_signal(signal.SIGINT)
        else:
            os.killpg(proc.pid, signal.SIGINT)
        _, err = proc.communicate(timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # orphan `sleep` of the step
        except ProcessLookupError:
            pass
    assert "Traceback" not in err and "KeyboardInterrupt" not in err, err
    assert proc.returncode == 130, err
    assert not p.exists() or json.loads(p.read_text()).get("verdict") != "PASS"
    assert not list(Path(gate_env["TMPDIR"]).iterdir())
    assert not list((d / ".git" / "atelier").glob("*.tmp"))


# ------------------------------------- [N1] [A9] key `fingerprint_without_index`
#
# Contract N1: `"fingerprint_without_index": true` (former name
# `empreinte_sans_index`, D2) at the top of the manifest removes `index=` from the
# pre-commit fingerprint; missing, `false` or any other value (non-boolean
# included, without manifest error): index included.

MISSING = object()
INACTIVE_VALUES = [
    pytest.param(MISSING, id="missing"),
    pytest.param(False, id="false"),
    pytest.param("yes", id="string-yes"),
    pytest.param(1, id="integer-1"),
    pytest.param(None, id="null"),
]
FINGERPRINT_KEYS = ["fingerprint_without_index", "empreinte_sans_index"]


def man_n1(steps, commands, key=MISSING, name="empreinte_sans_index"):
    m = man(steps, commands)
    if key is not MISSING:
        m[name] = key
    return m


def _repo_with_hook(root, repo, git, manifest, files=None):
    """Throwaway repository whose pre-commit hook is the template's."""
    f = {
        ".githooks/pre-commit": (root / "templates" / "githooks" / "pre-commit").read_text(),
        ".githooks/atelier-gate.sh": GATE.read_text(),
    }
    f.update(files or {})
    d = repo(manifest=manifest, files=f)
    for h in ("pre-commit", "atelier-gate.sh"):
        (d / ".githooks" / h).chmod(0o755)
    git(d, "add", "-A")
    git(d, "commit", "-q", "--no-verify", "-m", "hooks")
    git(d, "config", "core.hooksPath", ".githooks")
    return d


def _stream_a9(
    root, repo, counter, git, run_gate, gate_env, key, form, name="empreinte_sans_index"
):
    """Stream A9: gate `--verdict pre-commit` on a non-indexed tree (what the
    qa-runner does), then a real commit of everything (`add -A` + commit, or
    `commit -a`). Returns (counter after the gate, counter after the commit,
    commit output)."""
    c = counter()
    d = _repo_with_hook(
        root, repo, git, man_n1(["count"], {"count": c.command}, key, name), {"tracked.txt": "a\n"}
    )
    (d / "tracked.txt").write_text("modified\n")
    if form == "add-A":
        (d / "new.txt").write_text("untracked\n")
    r = run_gate(d, "--verdict", "pre-commit")
    assert r.returncode == 0, r.stdout + r.stderr  # never exit 2 for the key
    assert r.stdout.splitlines()[-1] == "GATE pre-commit: PASS", r.stdout
    after_gate = c.value()
    if form == "add-A":
        git(d, "add", "-A")
        args = ["commit", "-m", "everything"]
    else:
        args = ["commit", "-a", "-m", "everything"]
    commit = subprocess.run(
        ["git", *args],
        cwd=d,
        env=gate_env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    output = commit.stdout + commit.stderr
    assert commit.returncode == 0, output
    assert git(d, "show", "HEAD:tracked.txt") == "modified"
    return after_gate, c.value(), output


@pytest.mark.parametrize("name", FINGERPRINT_KEYS)
@pytest.mark.parametrize("form", ["add-A", "commit-a"])
def test_key_true_stream_a9_hook_skipped(root, repo, counter, git, run_gate, gate_env, form, name):
    after_gate, after_commit, output = _stream_a9(
        root, repo, counter, git, run_gate, gate_env, True, form, name
    )
    assert after_gate == 1
    assert after_commit == 1, output
    assert SKIP_LINE.format(0).strip() in output


@pytest.mark.parametrize("name", FINGERPRINT_KEYS)
@pytest.mark.parametrize("key", INACTIVE_VALUES)
def test_key_inactive_stream_a9_hook_reruns_without_manifest_error(
    root, repo, counter, git, run_gate, gate_env, key, name
):
    after_gate, after_commit, output = _stream_a9(
        root, repo, counter, git, run_gate, gate_env, key, "add-A", name
    )
    assert after_gate == 1
    assert after_commit == 2, output
    assert "already green" not in output
    assert "unreadable" not in output


@pytest.mark.parametrize("key", INACTIVE_VALUES)
def test_key_inactive_repro_a2_hook_refuses_commit(root, repo, git, gate_env, key):
    # Repro A2 (cf. test_commit_abandoned_then_forgotten_file_added...) under each
    # value that does not enable the option: the index stays in the fingerprint.
    d = _repo_with_hook(
        root,
        repo,
        git,
        man_n1(["indexed"], {"indexed": "! git diff --cached | grep -q '^+.*BROKEN'"}, key),
        {"f.txt": "base\n"},
    )
    before = git(d, "rev-parse", "HEAD")
    (d / "f.txt").write_text("base\nBROKEN\n")
    (d / "g.txt").write_text("ok\n")
    git(d, "add", "g.txt")

    def commit(*args, **env):
        return subprocess.run(
            ["git", "commit", *args],
            cwd=d,
            env=dict(gate_env, **env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )

    abandon = commit(GIT_EDITOR="true")
    assert abandon.returncode != 0
    assert "GATE pre-commit: PASS" in abandon.stdout + abandon.stderr
    git(d, "add", "f.txt")
    second = commit("-m", "add")
    output = second.stdout + second.stderr
    assert "already green" not in output
    assert "unreadable" not in output
    assert second.returncode != 0, output
    assert git(d, "rev-parse", "HEAD") == before


@pytest.mark.parametrize("switches", ["switch-to-main", "detached-head"])
def test_key_true_ref_still_holds(run_gate, repo, counter, git, switches):
    c = counter()
    d = repo(
        manifest=man_n1(
            ["count", "branch"],
            {
                "count": c.command,
                "branch": '[ "$(git symbolic-ref -q HEAD)" = refs/heads/feature ]',
            },
            True,
        )
    )
    git(d, "switch", "-q", "-c", "feature")
    # tree identical to the commit, except the staged scope declaration
    declare_exemption(d, "feature")
    pass_gate(run_gate, d)
    assert c.value() == 1
    if switches == "switch-to-main":
        git(d, "switch", "-q", "main")
    else:
        git(d, "switch", "-q", "--detach")
    r = run_gate(d, "--verdict", "pre-commit")
    assert "already green" not in r.stdout
    assert c.value() == 2
    assert r.returncode == 1, r.stdout


@pytest.mark.parametrize(
    "before,after",
    [(True, MISSING), (MISSING, True), (True, False), (False, True)],
    ids=["true-to-missing", "missing-to-true", "true-to-false", "false-to-true"],
)
def test_key_switch_invalidates_cache(run_gate, repo, counter, git, before, after):
    # S17: the manifest must be tracked. Formerly ignored (untracked) so that only
    # `manifest=` (and the presence of `index=`) saw the switch, not `tree=`; it is now
    # tracked but flagged skip-worktree, so `add -A` keeps the indexed blob and `tree=`
    # still does not see the worktree edit.
    c = counter()
    d = repo(manifest=man_n1(["count"], {"count": c.command}, before))
    git(d, "update-index", "--skip-worktree", ".claude/project.json")
    pass_gate(run_gate, d)
    assert c.value() == 1
    assert SKIP_LINE.format(0) in pass_gate(run_gate, d).stdout  # control: the cache serves
    assert c.value() == 1
    (d / ".claude" / "project.json").write_text(
        json.dumps(man_n1(["count"], {"count": c.command}, after))
    )
    r = pass_gate(run_gate, d)
    assert "already green" not in r.stdout
    assert c.value() == 2


@pytest.mark.parametrize("name", FINGERPRINT_KEYS)
def test_key_true_index_only_change_skipped(run_gate, green, git, name):
    # Mirror of test_index_add_without_tree_change...: under the key, a
    # `git add` that does not change the tree no longer reruns.
    d, c = green(files={"f.txt": "base\n"})
    m = json.loads((d / ".claude" / "project.json").read_text())
    m[name] = True
    (d / ".claude" / "project.json").write_text(json.dumps(m))
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "key")
    (d / "f.txt").write_text("base\nmore\n")
    pass_gate(run_gate, d)
    assert c.value() == 1
    git(d, "add", "f.txt")
    r = pass_gate(run_gate, d)
    assert SKIP_LINE.format(0) in r.stdout
    assert c.value() == 1


@pytest.mark.parametrize("name", FINGERPRINT_KEYS)
def test_json_gate_fingerprint_without_index_per_contract(run_gate, repo, git, gate_env, name):
    d = repo(
        manifest=man_n1(["true"], {"true": "true"}, True, name),
        files={"a.txt": "a\n", "b.txt": "b\n"},
    )
    (d / "a.txt").write_text("a indexed\n")
    git(d, "add", "a.txt")
    (d / "b.txt").write_text("b not indexed\n")
    pass_gate(run_gate, d)
    content = json.loads(json_cache(d).read_text())
    assert content["fingerprint"] == contract_fingerprint(d, gate_env, content["format"])


# ------------------------------------------- [P4] [A13] lock: bounded and announced wait
#
# Contract P4: lock taken -> line `atelier: gate <p> already running (lock
# <path>), waiting…` on stdout, wait bounded to ATELIER_LOCK_TIMEOUT s (former
# name ATELIER_VERROU_DELAI, still read; integer >= 0; invalid -> 600); beyond,
# the gate runs without lock nor cache and says so.

WAIT = re.compile(r"^atelier: gate pre-commit already running \(lock .+\), waiting…$")
NO_CACHE = "atelier: lock not obtained after 2 s, gate without cache"
LOCK_VARS = ["ATELIER_LOCK_TIMEOUT", "ATELIER_VERROU_DELAI"]


@pytest.mark.parametrize("var", LOCK_VARS)
def test_step_committing_under_cleaned_env_bounded_verdict_and_says_so(
    root, repo, git, gate_env, tmp_path, var
):
    # Repro A13: `env -i` loses ATELIER_GATE_RUNNING (and its former name); the
    # nested hook thinks it is outer and waits for the lock held by the outer
    # gate, which waits for its step. Red = the session exceeds 30 s (deadlock).
    # TMPDIR is passed on so that the nested gate does not write in the machine's /tmp.
    nested_output = tmp_path / "nested.out"
    nested_error = tmp_path / "nested.err"
    step = (
        '[ -n "${NESTED:-}" ] || { env -i PATH="$PATH" HOME="$HOME" TMPDIR="$TMPDIR" '
        f"{var}=2 NESTED=1 GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t "
        "GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t "
        f"git commit -q --allow-empty -m nested >'{nested_output}' 2>'{nested_error}' || exit 1; "
        "if [ -e .git/atelier/gate-pre-commit.json ]; then "
        f"echo json-written >>'{nested_error}'; fi; }}"
    )
    d = _repo_with_hooks(root, repo, git, man(["c"], {"c": step}))
    (d / "tracked.txt").write_text("modified\n")
    git(d, "add", "tracked.txt")
    start = time.monotonic()
    _, out, err = _launch_bounded(["git", "commit", "-m", "outer"], d, gate_env, delay=30)
    duration = time.monotonic() - start
    assert "GATE pre-commit: PASS" in (out + err).splitlines(), out + err
    assert "nested" in git(d, "log", "--format=%s").splitlines()
    # git sends a hook's output to stderr: both streams of the nested gate.
    nested = (nested_output.read_text() + nested_error.read_text()).splitlines()
    assert any(WAIT.match(line) for line in nested), nested
    assert NO_CACHE in nested, nested
    # Without cache: the nested gate wrote no JSON during the outer one.
    assert "json-written" not in nested, nested
    assert duration >= 2, f"verdict in {duration:.1f} s: the 2 s wait did not happen"


@pytest.mark.parametrize("var", LOCK_VARS)
@pytest.mark.parametrize("delay", ["abc", "-1", "", "1.5", " 3"])
def test_invalid_lock_timeout_free_gate_does_not_wait_and_keeps_its_cache(
    run_gate, green, delay, var
):
    # Invalid value -> 600 kept: without a competitor, no wait, no error, and the
    # cache works (neither « without cache », nor abandoned lock).
    d, c = green()
    start = time.monotonic()
    r = pass_gate(run_gate, d, env={var: delay})
    assert time.monotonic() - start < 20
    assert r.stdout.splitlines()[-1] == "GATE pre-commit: PASS", r.stdout
    assert "lock" not in r.stdout + r.stderr, r.stdout + r.stderr
    r2 = pass_gate(run_gate, d, env={var: delay})
    assert r2.stdout == SKIP_LINE.format(0), r2.stdout + r2.stderr
    assert c.value() == 1


@pytest.mark.parametrize("delay", [None, "abc", "-1"], ids=["default", "abc", "minus-1"])
def test_two_concurrent_gates_second_says_it_waits_then_succeeds(tmp_path, green, gate_env, delay):
    # A holds the lock ~1.5 s; B, started meanwhile, writes the waiting line on
    # stdout then reads A's PASS (a single execution). Invalid timeout: 600 kept,
    # so B waits as by default (a 0 would make it run at once without cache, and
    # the step twice).
    flag = tmp_path / "a-started"
    d, c = green(
        commands={"holds": f"if [ \"$ROLE\" = A ]; then : > '{flag}'; sleep 1.5; fi"},
        steps=["count", "holds"],
    )

    def gate(role):
        env = dict(gate_env, ROLE=role)
        for name in LOCK_VARS:
            env.pop(name, None)
        if delay is not None:
            env["ATELIER_LOCK_TIMEOUT"] = delay
        return subprocess.Popen(
            ["bash", str(GATE), "--verdict", "pre-commit"],
            cwd=d,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )

    a = gate("A")
    b = None
    try:
        _wait(flag)
        b = gate("B")
        sb, eb = b.communicate(timeout=30)
        sa, _ = a.communicate(timeout=30)
    finally:
        for p in (a, b):
            if p is not None:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.wait()
    assert a.returncode == 0 and b.returncode == 0, sa + sb + eb
    assert sa.splitlines()[-1] == "GATE pre-commit: PASS"
    lines = sb.splitlines()
    assert len(lines) == 2 and WAIT.match(lines[0]), sb + eb
    assert lines[1] + "\n" == SKIP_LINE.format(0), sb
    assert c.value() == 1


# ----------------------------------------- [P1] [A15] Ctrl-C at gate startup
#
# Contract P1: python run with `-S`, handler as first instruction. Accepted
# residue: a SIGINT during the import of the signal module, or before the first
# instruction (`<stdin>`, line 0), correct code 130. Amendment F6: during the
# interpreter's initialisation, before the heredoc, also `Fatal Python error`
# rc=1 or a traceback without `<stdin>` (`_init_residue`). Never PASS nor JSON.

INSTANTS_P1 = [round(i * 0.08 / 14, 4) for i in range(15)]  # 0 to 80 ms


def _without_inherited_signals():
    # Like a terminal: SIGINT by default, whatever the tests' runner inherited.
    for s in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
        signal.signal(s, signal.SIG_DFL)


def _heredoc_signal_import_lines():
    """Line numbers (1 = first heredoc line) where EACH python program of the gate
    imports `signal` (and nothing but `sys`): a traceback whose last `<stdin>` line
    is one of them falls during `import signal`."""
    body, in_progress = [], None
    for line in GATE.read_text().splitlines():
        if in_progress is None and line.rstrip().endswith("<<'PY'"):
            in_progress = []
        elif in_progress is not None and line == "PY":
            body.append(in_progress)
            in_progress = None
        elif in_progress is not None:
            in_progress.append(line)
    imp = re.compile(r"^import\s+_?signal\s*(,\s*sys\s*)?$|^import\s+sys\s*,\s*_?signal\s*$")
    assert body
    return {
        n
        for n in range(1, max(len(c) for c in body) + 1)
        if all(n <= len(c) and imp.match(c[n - 1].strip()) for c in body)
    }


def _init_residue(rc, output):
    """The only two forms of amendment F6, signal during the interpreter's
    initialisation: no heredoc line has run, hence no `<stdin>`."""
    if 'File "<stdin>"' in output:
        return False
    if rc == 1:
        return re.match(r"Fatal Python error: init_", output) is not None
    return rc in (130, -signal.SIGINT) and "KeyboardInterrupt" in output


def test_sigint_group_at_startup_neither_code_1_nor_traceback_outside_accepted_residue(
    green, gate_env
):
    d, _ = green(commands={"sleeps": "sleep 5"}, steps=["sleeps"])
    # Accepted residue (decision P1): the import of the signal module, and line 0
    # (module entry instruction, signal during initialisation).
    tolerated = _heredoc_signal_import_lines() | {0}
    issues = []
    for instant in INSTANTS_P1:
        p = subprocess.Popen(
            ["bash", str(GATE), "--verdict", "pre-commit"],
            cwd=d,
            env=gate_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
            # No thread in pytest at this point: preexec_fn is safe.
            preexec_fn=_without_inherited_signals,  # noqa: PLW1509
        )
        try:
            time.sleep(instant)
            os.killpg(p.pid, signal.SIGINT)
            output, _ = p.communicate(timeout=10)
        finally:
            try:
                os.killpg(p.pid, signal.SIGKILL)  # the step's `sleep`, if it survived
            except ProcessLookupError:
                pass
            p.wait()
        issues.append((instant, p.returncode, output, json_cache(d).exists()))
    faults = []
    for instant, rc, output, json_written in issues:
        a = f"{instant * 1000:.1f} ms, rc={rc}"
        residue = _init_residue(rc, output)
        # Accepted residue (decision H5): a SIGINT absorbed by bash during a startup
        # `$(...)`, or swallowed before the handler. The gate goes to the end, true
        # verdict, rc=0, JSON written: the interruption is lost. Only that PASS goes
        # through; a PASS with another code stays a fault. Forbidding PASS for a
        # signal received by python is guarded by the deterministic tests of F6.
        pass_residue = rc == 0 and "GATE pre-commit: PASS" in output
        if pass_residue:
            continue
        if rc not in (130, -signal.SIGINT) and not residue:  # 1 = the code of a FAIL
            faults.append(f"{a}: expected code 130\n{output}")
        if "GATE pre-commit: PASS" in output:
            faults.append(f"{a}: PASS with rc != 0\n{output}")
        if json_written:
            faults.append(f"{a}: JSON written\n{output}")
        if ("Traceback" in output or "KeyboardInterrupt" in output) and not residue:
            stdin = re.findall(r'File "<stdin>", line (\d+)', output)
            if not (stdin and int(stdin[-1]) in tolerated):
                faults.append(f"{a}: traceback outside the accepted residue\n{output}")
    assert not faults, f"{len(faults)}/{len(issues)} instants:\n" + "\n".join(faults)
    assert not list(Path(gate_env["TMPDIR"]).iterdir())


# ------------------------------------- [P2] [A16] signal ignored on entry, stays ignored
#
# Contract P2: the gate sets no handler on SIGINT, SIGTERM or SIGHUP if it is
# ignored on entry (`&` job of a non-interactive script, `nohup`).


def _ignore(sig):
    def pre():
        _without_inherited_signals()
        signal.signal(sig, signal.SIG_IGN)

    return pre


@pytest.mark.parametrize(
    "runner, sig, target",
    [
        pytest.param("preexec", signal.SIGINT, "group", id="INT-preexec-group"),
        pytest.param("preexec", signal.SIGINT, "gate", id="INT-preexec-gate"),
        pytest.param("trap", signal.SIGINT, "group", id="INT-trap-bash-group"),
        pytest.param("nohup", signal.SIGHUP, "group", id="HUP-nohup-group"),
        pytest.param("preexec", signal.SIGHUP, "gate", id="HUP-preexec-gate"),
        pytest.param("preexec", signal.SIGTERM, "group", id="TERM-preexec-group"),
    ],
)
def test_signal_ignored_on_entry_gate_continues_and_returns_its_verdict(
    tmp_path, green, gate_env, runner, sig, target
):
    flag = tmp_path / "running"
    d, c = green(
        commands={"sleeps": f": > '{flag}'; sleep 1"},
        steps=["count", "sleeps"],
    )
    gate = ["bash", str(GATE), "--verdict", "pre-commit"]
    if runner == "trap":
        args, pre = (
            ["bash", "-c", 'trap "" INT; exec "$@"', "bash", *gate],
            _without_inherited_signals,
        )
    elif runner == "nohup":
        # stdout is not a terminal: nohup writes no nohup.out.
        args, pre = ["nohup", *gate], _without_inherited_signals
    else:
        args, pre = gate, _ignore(sig)
    p = subprocess.Popen(
        args,
        cwd=d,
        env=gate_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
        preexec_fn=pre,  # noqa: PLW1509 (no thread here)
    )
    try:
        _wait(flag)
        if target == "group":
            os.killpg(p.pid, sig)
        else:
            os.kill(p.pid, sig)
        out, err = p.communicate(timeout=30)
    finally:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.wait()
    assert p.returncode == 0, f"rc={p.returncode}\n{out}{err}"
    assert out.splitlines()[-1] == "GATE pre-commit: PASS", out + err
    assert "Traceback" not in err, err
    assert json.loads(json_cache(d).read_text())["verdict"] == "PASS"
    assert c.value() == 1


# ------------------------------------ [F6] a received signal never ends in PASS rc=0
#
# None of these tests waits on a delay: the signal comes either from the gate
# itself, at a chosen point (copy of the template, the only way to reach a
# `__del__` or the middle of `mkdtemp`: the template has no entry point, see the
# register's Debts), or from the test, once a mark proves the target process is in
# place. `communicate`'s delays are ceilings, not assumptions.

SIGNALS = [
    pytest.param(signal.SIGINT, id="INT"),
    pytest.param(signal.SIGTERM, id="TERM"),
    pytest.param(signal.SIGHUP, id="HUP"),
]

# `__del__`: the handler's SystemExit is swallowed there by the interpreter.
# `time.sleep` guarantees the handler runs inside it, not on return.
SWALLOWED = """\
import os as _os, time as _t
class _Swallowed:
    def __del__(self):
        _os.kill(_os.getpid(), {sig})
        _t.sleep(0.05)
_Swallowed()
"""

# location -> (anchor, indentation): the code goes in just before the anchor.
# Anchors follow the template's English identifiers (batch 1a-2).
SWALLOWED_LOCATIONS = {
    "reader": ("    lines=[]\n", 4),
    "before-steps": ("failures = 0\ntaken = set()\n", 0),
    "before-cache": ("    if before and not NO_CACHE and invalidatable", 4),
    "before-verdict": ("if CACHE:\n    if (failures or missing)", 0),
}


def _gate_copy(tmp_path, anchor, replacement):
    txt = GATE.read_text()
    assert txt.count(anchor) == 1, f"anchor lost in the template: {anchor!r}"
    copy = tmp_path / "injected-gate.sh"
    copy.write_text(txt.replace(anchor, replacement))
    return copy


def _swallowed_at(tmp_path, location, sig):
    anchor, margin = SWALLOWED_LOCATIONS[location]
    code = textwrap.indent(SWALLOWED.format(sig=int(sig)), " " * margin)
    return _gate_copy(tmp_path, anchor, code + anchor)


# [G1] last locations before handing back: the code goes in just after the anchor,
# hence before `_received` is read again. The anchor does not carry that re-read:
# without it, the test turns red on the verdict, not on « anchor lost ».
BEFORE_RETURN = {
    "already-green": ("        if n is not None:\n", 12),
    "end-of-reader": ('    print("\\n".join(lines))\n', 4),
}


def _swallowed_before_returning(tmp_path, location, sig):
    anchor, margin = BEFORE_RETURN[location]
    code = textwrap.indent(SWALLOWED.format(sig=int(sig)), " " * margin)
    return _gate_copy(tmp_path, anchor, anchor + code)


def _launch_without_inherited_signals(gate, d, env, *args, pre=_without_inherited_signals):
    return subprocess.run(
        ["bash", str(gate), *args],
        check=False,
        cwd=d,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        preexec_fn=pre,
    )


def _interrupted(r, d, sig, gate_env):
    """M4: 128+n, no PASS neither at the terminal nor in the JSON, no traceback, no temporary."""
    output = r.stdout + r.stderr
    assert r.returncode == 128 + sig, output
    assert "PASS" not in output, output
    assert "Traceback" not in output and "Exception ignored" not in output, output
    assert not json_cache(d).exists()
    assert not list(Path(gate_env["TMPDIR"]).iterdir())


@pytest.mark.parametrize("sig", SIGNALS)
@pytest.mark.parametrize("location", list(SWALLOWED_LOCATIONS))
def test_signal_swallowed_in_a_del_never_pass(tmp_path, green, gate_env, location, sig):
    d, _ = green()
    copy = _swallowed_at(tmp_path, location, sig)
    r = _launch_without_inherited_signals(copy, d, gate_env, "--verdict", "pre-commit")
    _interrupted(r, d, sig, gate_env)


@pytest.mark.parametrize("sig", SIGNALS)
def test_signal_swallowed_by_reader_in_classic_mode(tmp_path, green, gate_env, sig):
    d, c = green()
    copy = _swallowed_at(tmp_path, "reader", sig)
    r = _launch_without_inherited_signals(copy, d, gate_env, "pre-commit")
    _interrupted(r, d, sig, gate_env)
    assert c.value() == 0


@pytest.mark.parametrize("sig", SIGNALS)
def test_signal_swallowed_before_already_green_output_never_pass(
    tmp_path, run_gate, green, gate_env, sig
):
    # [G1] the `__del__` only runs if the cache is valid: the signal only goes on
    # that path, and without it the gate would return `PASS (already green...)`.
    d, _ = green()
    pass_gate(run_gate, d)
    copy = _swallowed_before_returning(tmp_path, "already-green", sig)
    r = _launch_without_inherited_signals(copy, d, gate_env, "--verdict", "pre-commit")
    output = r.stdout + r.stderr
    assert r.returncode == 128 + sig, output
    assert "PASS" not in output, output
    assert "Traceback" not in output and "Exception ignored" not in output, output


@pytest.mark.parametrize("sig", SIGNALS)
@pytest.mark.parametrize("mode", [["--verdict"], []], ids=["verdict", "classic"])
def test_signal_swallowed_at_reader_end_never_pass(tmp_path, green, gate_env, mode, sig):
    # [G1] after the `print`: the steps are already handed back, only the exit code
    # stops the gate.
    d, c = green()
    copy = _swallowed_before_returning(tmp_path, "end-of-reader", sig)
    r = _launch_without_inherited_signals(copy, d, gate_env, *mode, "pre-commit")
    _interrupted(r, d, sig, gate_env)
    assert c.value() == 0


@pytest.mark.parametrize("location", list(BEFORE_RETURN))
def test_signal_ignored_on_entry_before_return_normal_verdict(
    tmp_path, run_gate, green, gate_env, location
):
    # [P2] on the same locations: the re-read must not take an ignored signal.
    d, _ = green()
    if location == "already-green":
        pass_gate(run_gate, d)
    copy = _swallowed_before_returning(tmp_path, location, signal.SIGINT)
    r = _launch_without_inherited_signals(
        copy, d, gate_env, "--verdict", "pre-commit", pre=_ignore(signal.SIGINT)
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "GATE pre-commit: PASS" in r.stdout.splitlines()[-1]


@pytest.mark.parametrize("location", ["reader", "before-steps", "before-verdict"])
def test_signal_ignored_on_entry_and_sent_in_a_del_normal_verdict(
    tmp_path, green, gate_env, location
):
    # [P2] the flag only exists for a signal the gate took charge of.
    d, c = green()
    copy = _swallowed_at(tmp_path, location, signal.SIGINT)
    r = _launch_without_inherited_signals(
        copy, d, gate_env, "--verdict", "pre-commit", pre=_ignore(signal.SIGINT)
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.splitlines()[-1] == "GATE pre-commit: PASS"
    assert c.value() == 1
    assert json.loads(json_cache(d).read_text())["verdict"] == "PASS"


# The signal falls where an immediate exit lost the temporary's name, skipped its
# removal or left an already written PASS.
KILLS = "os.kill(os.getpid(), {sig})"
WINDOWS = {
    "end-of-mkdtemp": (
        'tmp = tempfile.mkdtemp(prefix="atelier-index-")',
        "tmp = (lambda t: (" + KILLS + ', t)[1])(tempfile.mkdtemp(prefix="atelier-index-"))',
    ),
    "before-rmtree": (
        "if tmp:\n            shutil.rmtree(tmp, ignore_errors=True)",
        "if tmp:\n            " + KILLS + "\n            shutil.rmtree(tmp, ignore_errors=True)",
    ),
    "after-json-write": (
        "        write_cache(before)\n",
        "        write_cache(before)\n        " + KILLS + "\n",
    ),
}


@pytest.mark.parametrize("sig", SIGNALS)
@pytest.mark.parametrize("window", list(WINDOWS))
def test_signal_in_a_temp_window_nothing_stays(tmp_path, green, gate_env, window, sig):
    anchor, replacement = WINDOWS[window]
    d, _ = green()
    copy = _gate_copy(tmp_path, anchor, replacement.format(sig=int(sig)))
    r = _launch_without_inherited_signals(copy, d, gate_env, "--verdict", "pre-commit")
    _interrupted(r, d, sig, gate_env)


@pytest.mark.parametrize("sig", SIGNALS)
def test_signal_during_fingerprint_no_index_temp(tmp_path, green, gate_env, sig):
    # Without a copy: the real gate, held in the fingerprint by a sleeping `node -v`.
    flag = tmp_path / "running"
    b = tmp_path / "bin-slow"
    b.mkdir()
    node = b / "node"
    node.write_text(f"#!/bin/sh\n: > '{flag}'\nsleep 60\n")
    node.chmod(0o755)
    d, c = green()
    p = subprocess.Popen(
        ["bash", str(GATE), "--verdict", "pre-commit"],
        cwd=d,
        env=dict(gate_env, PATH=str(b) + os.pathsep + gate_env["PATH"]),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
        preexec_fn=_without_inherited_signals,  # noqa: PLW1509
    )
    try:
        _wait(flag)
        p.send_signal(sig)
        output, error = p.communicate(timeout=30)
    finally:
        _kill_group(p)
    _interrupted(subprocess.CompletedProcess(p.args, p.returncode, output, error), d, sig, gate_env)
    assert c.value() == 0


def _kill_group(p):
    try:
        os.killpg(p.pid, signal.SIGKILL)  # what would have survived of the step
    except ProcessLookupError:
        pass
    p.wait()


@pytest.mark.parametrize(
    "args", [["--verdict", "pre-commit"], ["pre-commit"]], ids=["verdict", "classic"]
)
@pytest.mark.parametrize("sig", SIGNALS)
def test_reader_killed_by_a_signal_without_handler_128_plus(tmp_path, green, gate_env, sig, args):
    # The reader alone dies of the signal, bash receives nothing: a fake `python3`,
    # dead before any handler, on the real gate.
    b = tmp_path / "bin-reader"
    b.mkdir()
    fake = b / "python3"
    fake.write_text(f"#!/bin/sh\nkill -{int(sig)} $$\n")
    fake.chmod(0o755)
    d, c = green()
    env = dict(gate_env, PATH=str(b) + os.pathsep + gate_env["PATH"])
    r = _launch_without_inherited_signals(GATE, d, env, *args)
    _interrupted(r, d, sig, gate_env)
    assert "unreadable" not in r.stderr
    assert c.value() == 0


@pytest.mark.parametrize(
    "args", [["--verdict", "pre-commit"], ["pre-commit"]], ids=["verdict", "classic"]
)
@pytest.mark.parametrize("sig", SIGNALS)
def test_reader_alone_receives_signal_its_handler_returns_128_plus(
    tmp_path, green, gate_env, sig, args
):
    # Same outcome, the reader's handler in place: `sys.exit` makes it exit with 128+n.
    anchor = "    lines=[]\n"
    code = f"    import os as _os\n    _os.kill(_os.getpid(), {int(sig)})\n"
    d, c = green()
    copy = _gate_copy(tmp_path, anchor, code + anchor)
    r = _launch_without_inherited_signals(copy, d, gate_env, *args)
    _interrupted(r, d, sig, gate_env)
    assert "unreadable" not in r.stderr
    assert c.value() == 0


def _catches(sig, flag):
    """Step that catches `sig`, says so by its mark once the handler is set, and
    exits with 0 on the signal. `signal.pause`: no delay to hold."""
    return (
        "python3 -c 'import pathlib, signal, sys; "
        f"signal.signal({int(sig)}, lambda *_: sys.exit(0)); "
        f'pathlib.Path("{flag}").touch(); signal.pause()\''
    )


def _classic_gate_interrupted(
    d, gate_env, flag, send, pre=_without_inherited_signals, before_end=None
):
    p = subprocess.Popen(
        ["bash", str(GATE), "pre-commit"],
        cwd=d,
        env=gate_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
        preexec_fn=pre,  # noqa: PLW1509
    )
    try:
        _wait(flag)
        send(p)
        if before_end:
            before_end()
        output, _ = p.communicate(timeout=30)
    finally:
        _kill_group(p)
    return p.returncode, output


def test_classic_mode_step_catching_sigint_and_exiting_0_code_130(tmp_path, green, gate_env):
    flag = tmp_path / "running"
    d, c = green(commands={"catches": _catches(signal.SIGINT, flag)}, steps=["catches", "count"])
    rc, output = _classic_gate_interrupted(
        d, gate_env, flag, lambda p: os.killpg(p.pid, signal.SIGINT)
    )
    assert rc == 130, output
    assert "PASS" not in output, output
    assert c.value() == 0


@pytest.mark.parametrize(
    "sig", [pytest.param(signal.SIGTERM, id="TERM"), pytest.param(signal.SIGHUP, id="HUP")]
)
def test_classic_mode_step_catching_and_exiting_0_never_pass(tmp_path, green, gate_env, sig):
    # bash dies of the signal: -n seen from here, 128+n seen from a parent shell.
    flag = tmp_path / "running"
    d, c = green(commands={"catches": _catches(sig, flag)}, steps=["catches", "count"])
    rc, output = _classic_gate_interrupted(d, gate_env, flag, lambda p: os.killpg(p.pid, sig))
    assert rc in (128 + sig, -sig), output
    assert "PASS" not in output, output
    assert c.value() == 0


def test_classic_mode_sigint_ignored_on_entry_normal_verdict(tmp_path, green, gate_env):
    # [P2] same step: the gate ignored the signal, it returns its verdict.
    flag = tmp_path / "running"
    d, c = green(commands={"catches": _catches(signal.SIGINT, flag)}, steps=["catches", "count"])
    rc, output = _classic_gate_interrupted(
        d, gate_env, flag, lambda p: os.killpg(p.pid, signal.SIGINT), pre=_ignore(signal.SIGINT)
    )
    assert rc == 0, output
    assert output.splitlines()[-1] == "GATE pre-commit: PASS"
    assert c.value() == 1


def test_classic_mode_sigint_on_gate_only_code_130(tmp_path, green, gate_env):
    # The step receives nothing and ends with 0, freed after the signal: `kill` has
    # returned, the signal is already pending on bash.
    flag = tmp_path / "running"
    free = tmp_path / "free"
    d, c = green(
        commands={"holds": f": > '{flag}'; while [ ! -e '{free}' ]; do sleep 0.02; done"},
        steps=["holds", "count"],
    )
    rc, output = _classic_gate_interrupted(
        d, gate_env, flag, lambda p: p.send_signal(signal.SIGINT), before_end=free.touch
    )
    assert rc == 130, output
    assert "PASS" not in output, output
    assert c.value() == 0
