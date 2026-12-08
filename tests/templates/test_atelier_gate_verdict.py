"""Contract R1 of batch 1b: `atelier-gate.sh --verdict <gate>`.

Reference: register `atelier-claude-lot1b.md`, §Contract A (items 1-12), edge
cases §D, and the « implementer: » decisions (position of the CI block, sanitised
gate name, collision rank, `code` of a killed step). The numbers between brackets
refer to the contract: [A4] = item 4, [D5] = case 5.
"""

import json
import os
import re
import subprocess
import time
from pathlib import Path

import pytest
from gate_helpers import GATE, fixed_log_dir

DURATION = r"\(\d+(?:\.\d)?s"
GREEN = re.compile(r"^✓ (?P<key>\S+) \((?P<duration>\d+\.\d)s\)$")
RED = re.compile(
    r"^✗ (?P<key>\S+) \((?P<duration>\d+\.\d)s, code (?P<code>\d+)\) — (?P<diag>.*) — log: (?P<log>\S.*)$"
)


def man(gates, commands):
    return {"portes": gates, "commandes": commands}


def red(stdout, key):
    for line in stdout.splitlines():
        m = RED.match(line)
        if m and m["key"] == key:
            return m
    raise AssertionError(f"no red line for {key!r} in:\n{stdout}")


def without_durations(txt):
    return re.sub(DURATION, "(Xs", txt)


# ------------------------------------------------------------------ [A1] call


def test_both_verdict_positions_give_same_output(run_gate, repo):
    d = repo(manifest=man({"p": ["v", "r"]}, {"v": "true", "r": "echo boom; exit 3"}))
    a = run_gate(d, "--verdict", "p")
    b = run_gate(d, "p", "--verdict")
    assert a.returncode == b.returncode == 1
    assert without_durations(a.stdout) == without_durations(b.stdout)
    assert a.stderr == b.stderr == ""


@pytest.mark.parametrize(
    "args",
    [
        ["--verdict"],
        ["--verdict", "p", "q"],
        ["--verdict", "--verdict"],
        ["--verdict", "-x"],
        ["-x", "--verdict"],
        ["p", "x", "--verdict"],
    ],
    ids=["alone", "two-gates", "double", "option-after", "option-before", "three-args"],
)
def test_malformed_verdict_usage_on_stderr_exit_2(run_gate, repo, counter, args):
    c = counter()
    d = repo(manifest=man({"p": ["a"], "q": ["a"]}, {"a": c.command}))
    r = run_gate(d, *args)
    assert r.returncode == 2
    assert r.stderr.startswith("usage: ")
    assert r.stdout == ""
    assert c.value() == 0


# ------------------------------------------- [A3] errors before execution


def _without_python3(tmp_path):
    """PATH where python3 is missing but bash, git and the base tools remain."""
    b = tmp_path / "bin-without-python"
    b.mkdir()
    for tool in ("bash", "git", "rm", "cat", "dirname", "mktemp", "env", "sed", "head"):
        for folder in os.environ["PATH"].split(os.pathsep):
            target = Path(folder) / tool
            if target.is_file() and os.access(target, os.X_OK):
                (b / tool).symlink_to(target)
                break
    return str(b)


@pytest.mark.parametrize("case", ["no-manifest", "unreadable", "unknown-gate", "no-python3"])
def test_error_before_execution_same_message_and_exit_2_in_both_modes(
    run_gate, repo, tmp_path, case
):
    env = None
    if case == "no-manifest":
        d = repo()
    elif case == "unreadable":
        d = repo(manifest="{oops")
    elif case == "unknown-gate":
        d = repo(manifest=man({"b": [], "a": []}, {}))
    else:
        d = repo(manifest=man({"p": ["a"]}, {"a": "true"}))
        env = {"PATH": _without_python3(tmp_path)}
    classic = run_gate(d, "p", env=env)
    verdict = run_gate(d, "--verdict", "p", env=env)
    assert classic.returncode == verdict.returncode == 2
    assert verdict.stderr == classic.stderr
    assert verdict.stderr.startswith("atelier: ")
    assert verdict.stdout == classic.stdout == ""


def test_empty_gate_in_verdict(run_gate, repo):
    r = run_gate(repo(manifest=man({"p": []}, {})), "--verdict", "p")
    assert r.returncode == 0
    assert r.stdout == "atelier: gate 'p' is empty, nothing to do.\n"


# ------------------------------------------------------- [A4] execution


@pytest.mark.parametrize("mode", ["classic", "verdict"])
def test_step_reading_stdin_does_not_swallow_the_next(run_gate, repo, mode):
    # [D5] Without stdin /dev/null, `cat` read the steps' here-string: the gate
    # returned PASS without having run `fake`.
    d = repo(manifest=man({"p": ["reads", "fake"]}, {"reads": "cat >/dev/null", "fake": "false"}))
    args = ["p"] if mode == "classic" else ["--verdict", "p"]
    r = run_gate(d, *args)
    assert r.returncode == 1
    output = r.stdout + r.stderr
    assert "GATE p: FAIL (1 step(s))" in output
    assert "PASS" not in output
    if mode == "verdict":
        lines = r.stdout.splitlines()
        assert GREEN.match(lines[0])["key"] == "reads"
        assert RED.match(lines[1])["key"] == "fake"


@pytest.mark.parametrize("mode", ["classic", "verdict"])
def test_steps_stdin_is_empty_even_if_gate_receives_one(run_gate, repo, mode):
    d = repo(manifest=man({"p": ["reads"]}, {"reads": "cat > seen.txt"}))
    args = ["p"] if mode == "classic" else ["--verdict", "p"]
    r = run_gate(d, *args, stdin_data="gate-data\n")
    assert r.returncode == 0
    assert (d / "seen.txt").read_text() == ""


def test_steps_in_order_from_root_without_stopping_on_red(run_gate, repo):
    d = repo(
        manifest=man(
            {"p": ["one", "two", "three"]},
            {
                "one": "pwd >> order.txt; false",
                "two": "echo two >> order.txt",
                "three": "echo three >> order.txt",
            },
        )
    )
    (d / "sub").mkdir()
    r = run_gate(d / "sub", "--verdict", "p")
    assert r.returncode == 1
    assert (d / "order.txt").read_text().splitlines() == [str(d), "two", "three"]
    assert [line[:1] for line in r.stdout.splitlines()[:3]] == ["✗", "✓", "✓"]


def test_steps_output_in_log_and_nothing_from_gate(run_gate, repo):
    # [D4]
    cmd = "echo ON-STDOUT; echo ON-STDERR >&2"
    d = repo(manifest=man({"p": ["a"]}, {"a": cmd}))
    r = run_gate(d, "--verdict", "p")
    assert r.returncode == 0
    assert "ON-STDOUT" not in r.stdout and "ON-STDERR" not in r.stdout
    assert r.stderr == ""
    log = (d / ".git" / "atelier" / "gate-p-a.log").read_text().splitlines()
    assert log[0] == f"$ {cmd}"
    assert set(log[1:]) == {"ON-STDOUT", "ON-STDERR"}


def test_chatty_login_profile_does_not_come_out_of_gate(run_gate, repo, gate_env):
    # [C] no raw output: the `bash -l` profile talks, the gate stays quiet.
    Path(gate_env["HOME"], ".bash_profile").write_text("echo CHATTY-PROFILE; echo CHATTY-ERR >&2\n")
    d = repo(manifest=man({"pre-commit": ["a"]}, {"a": "true"}))
    r = run_gate(d, "--verdict", "pre-commit")
    assert r.returncode == 0
    assert "CHATTY" not in r.stdout + r.stderr


# ----------------------------------------------------------- [A6] [A9] lines


def test_green_red_missing_and_final_lines_exact_on_stdout(run_gate, repo):
    # [D6]
    d = repo(manifest=man({"p": ["v", "r", "m"]}, {"v": "true", "r": "echo boom; exit 3"}))
    r = run_gate(d, "--verdict", "p")
    assert r.returncode == 1
    assert r.stderr == ""
    lines = r.stdout.splitlines()
    assert len(lines) == 4
    assert GREEN.match(lines[0])["key"] == "v"
    m = RED.match(lines[1])
    assert (m["key"], m["code"], m["diag"], m["log"]) == (
        "r",
        "3",
        "boom",
        ".git/atelier/gate-p-r.log",
    )
    assert lines[2] == "~ m: missing from the manifest (step skipped)"
    assert lines[3] == "GATE p: FAIL (1 step(s))"


def test_green_gate_no_header_final_line_pass(run_gate, repo):
    d = repo(manifest=man({"p": ["a", "b"]}, {"a": "true", "b": "true"}))
    r = run_gate(d, "--verdict", "p")
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    assert [GREEN.match(x)["key"] for x in lines[:2]] == ["a", "b"]
    assert lines[2:] == ["GATE p: PASS"]
    assert not any(x.startswith("atelier: gate") for x in lines)


def test_incomplete_manifest_same_strings_as_classic_but_on_stdout(run_gate, repo):
    d = repo(manifest=man({"p": ["v", "m"]}, {"v": "true"}))
    classic = run_gate(d, "p")
    r = run_gate(d, "--verdict", "p")
    assert r.returncode == classic.returncode == 2
    assert r.stderr == ""
    lines = r.stdout.splitlines()
    assert lines[1] == "~ m: missing from the manifest (step skipped)"
    assert lines[2] == "GATE p: INCOMPLETE MANIFEST (1 step(s) not found)"
    added = [x for x in classic.stderr.splitlines() if x.startswith("atelier: add these keys")]
    assert lines[3:] == added and added


# ------------------------------------------------------------- [D7] codes

CODES = {
    "green": ({"p": ["v"]}, {"v": "true"}, 0),
    "red-and-green": ({"p": ["r", "v"]}, {"r": "false", "v": "true"}, 1),
    "red-and-missing": ({"p": ["r", "m"]}, {"r": "false"}, 1),
    "missing-alone": ({"p": ["v", "m"]}, {"v": "true"}, 2),
    "command-not-found-127": ({"p": ["x"]}, {"x": "command-not-found-atelier-xyz"}, 1),
    "two-reds": ({"p": ["r", "s"]}, {"r": "exit 4", "s": "exit 5"}, 1),
}


@pytest.mark.parametrize("case", list(CODES))
def test_exit_code_equal_to_classic_mode(run_gate, repo, case):
    gates, cmds, expected = CODES[case]
    d = repo(manifest=man(gates, cmds))
    v = run_gate(d, "--verdict", "p")
    c = run_gate(d, "p")
    assert v.returncode == expected
    assert c.returncode == expected
    if case == "command-not-found-127":
        assert red(v.stdout, "x")["code"] == "127"
    if case == "two-reds":
        assert v.stdout.splitlines()[-1] == "GATE p: FAIL (2 step(s))"


def test_step_killed_by_a_signal_code_128_plus(run_gate, repo):
    # Implementer decision: `code <n>` of a killed step = 128+n.
    d = repo(manifest=man({"p": ["k"]}, {"k": "kill -TERM $$"}))
    r = run_gate(d, "--verdict", "p")
    assert r.returncode == 1
    assert red(r.stdout, "k")["code"] == "143"


# -------------------------------------------------------- [A8] [D8] diagnostic

DIAGNOSTICS = {
    "a-cross-block-and-indented-follow-up": (
        "  ✗ test_case\n      tests/f.py:12: assert 1 == 2\n",
        "test_case — tests/f.py:12: assert 1 == 2",
    ),
    "a-cross-follow-up-not-indented": ("✗ alone\nfollow-up at the same level\n", "alone"),
    "a-cross-follow-up-empty": ("✗ alone\n\n      far\n", "alone"),
    "a-does-not-compile": ("  ✗ does not compile: src/x.rs\n", "does not compile: src/x.rs"),
    "a-prevails-over-error": ("error: before\n✗ the cross\n", "the cross"),
    "b-file-line-column": (
        "start\nsrc/f.c:12:5: warning here\n",
        "src/f.c:12:5: warning here",
    ),
    "b-module-not-found": (
        "Traceback (most recent call last):\n  File \"x.py\", line 1\nModuleNotFoundError: No module named 'x'\n",
        "ModuleNotFoundError: No module named 'x'",
    ),
    "b-severity-case-insensitive-at-start": ("nothing\nFAILURE here\n", "FAILURE here"),
    "b-fatal": ("nothing\nfatal: not a repository\n", "fatal: not a repository"),
    "b-panic-at-start": ("nothing\npanicked at x\n", "panicked at x"),
    # [M2] real form of rustc >= 1.86 (thread id between the name and
    # `panicked`, A11); the form without an id stays recognised.
    "b-panic-rust-thread": (
        "nothing\nthread 'main' (692383) panicked at src/lib.rs:3:5:\n",
        "thread 'main' (692383) panicked at src/lib.rs:3:5:",
    ),
    "b-panic-rust-thread-without-id": (
        "nothing\nthread 'main' panicked at src/lib.rs:3:5:\n",
        "thread 'main' panicked at src/lib.rs:3:5:",
    ),
    # Repro A11: binary that writes a line then panics (outside `cargo test`).
    "b-panic-rust-binary-after-a-line": (
        (
            "loading the configuration\n"
            "thread 'main' (692383) panicked at src/main.rs:4:14:\n"
            "index out of bounds: the len is 3 but the index is 7\n"
            "note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace\n"
        ),
        "thread 'main' (692383) panicked at src/main.rs:4:14:",
    ),
    "b-panic-rust-test-thread": (
        "running 1 test\nthread 'tests::length' (595106) panicked at src/lib.rs:16:21:\n",
        "thread 'tests::length' (595106) panicked at src/lib.rs:16:21:",
    ),
    # French severity words are still recognised (outputs of French tools).
    "b-erreur-french-at-start": ("nothing\nErreur grave\n", "Erreur grave"),
    "c-first-non-empty-cleaned": (
        "\n\n   first   line\there  \nsecond\n",
        "first line here",
    ),
    "c-ansi-removed": ("\x1b[31mbright red\x1b[0m\n", "bright red"),
    "b-ansi-removed": ("nothing\n\x1b[1;31merror\x1b[0m: boom\n", "error: boom"),
    "d-only-tests-lines": ("TESTS delta : FAIL — 1 red\n", "(no output)"),
    "d-only-tests-lines-d3": ("TESTS delta: FAIL — 1 red\n", "(no output)"),
    "d-only-tests-lines-d3-suite": ("TESTS full [api]: FAIL — 1 red\n", "(no output)"),
}


@pytest.mark.parametrize("case", list(DIAGNOSTICS))
def test_first_diagnostic(run_gate, repo, case):
    content, expected = DIAGNOSTICS[case]
    d = repo(
        manifest=man({"p": ["e"]}, {"e": "cat out.txt; exit 1"}),
        files={"out.txt": content},
    )
    r = run_gate(d, "--verdict", "p")
    assert r.returncode == 1
    assert red(r.stdout, "e")["diag"] == expected


def test_diagnostic_empty_log_no_output(run_gate, repo):
    d = repo(manifest=man({"p": ["e"]}, {"e": "exit 1"}))
    assert red(run_gate(d, "--verdict", "p").stdout, "e")["diag"] == "(no output)"


def test_diagnostic_skips_dollar_line_even_if_it_contains_error(run_gate, repo):
    d = repo(manifest=man({"p": ["e"]}, {"e": "echo hello; : error fail fatal; exit 1"}))
    assert red(run_gate(d, "--verdict", "p").stdout, "e")["diag"] == "hello"


def test_long_diagnostic_clipped_at_160_with_ellipsis(run_gate, repo):
    txt = "error " + "x" * 494
    d = repo(
        manifest=man({"p": ["e"]}, {"e": "cat out.txt; exit 1"}),
        files={"out.txt": txt + "\n"},
    )
    diag = red(run_gate(d, "--verdict", "p").stdout, "e")["diag"]
    assert diag.endswith("…")
    assert len(diag) in (160, 161)
    assert txt.startswith(diag[:-1])


def test_long_diagnostic_clipped_after_concatenation(run_gate, repo):
    # Implementer decision: the clipping applies to the final diagnostic.
    content = "✗ " + "b" * 100 + "\n    " + "s" * 100 + "\n"
    d = repo(
        manifest=man({"p": ["e"]}, {"e": "cat out.txt; exit 1"}),
        files={"out.txt": content},
    )
    diag = red(run_gate(d, "--verdict", "p").stdout, "e")["diag"]
    full = "b" * 100 + " — " + "s" * 100
    assert diag.endswith("…")
    assert len(diag) in (160, 161)
    assert full.startswith(diag[:-1])


# ---------------------------------------------------- [A7] [D9] lines per suite

# Former French form (copies of atelier-tests.py not yet updated) and D3 form:
# the gate relays both, verbatim.
SUITES = (
    "TESTS delta [a] : PASS — 3 tests\n"
    "  lents     : 1.0s test_x\n"
    "  journal   : .git/atelier/tests-delta.a.log\n"
    "TESTS delta [b] : FAIL — 1 red\n"
    "  ✗ test_b\n"
    "  selection : tests/b\n"
    "  journal   : .git/atelier/tests-delta.b.log\n"
    "TESTS full [c]: FAIL — 1 passed, 1 failed, 0 skipped (0.1s)\n"
    "  slowest: 1.0s test_y\n"
    "  log: .git/atelier/tests-full.c.log\n"
    "⚠ 130.0s : le delai Bash est de 120 s\n"
    "⚠ 130.0s: the Bash timeout is 120 s\n"
    "  TESTS delta : PASS — indented, not in column 0\n"
    "  TESTS delta: PASS — indented, not in column 0\n"
    "TESTS of what without a colon\n"
)


def test_tests_lines_copied_verbatim_in_order_and_nothing_else(run_gate, repo):
    d = repo(
        manifest=man({"p": ["t", "v"]}, {"t": "cat out.txt; exit 1", "v": "true"}),
        files={"out.txt": SUITES},
    )
    r = run_gate(d, "--verdict", "p")
    lines = r.stdout.splitlines()
    assert RED.match(lines[0])["key"] == "t"
    assert lines[1:4] == [
        "  TESTS delta [a] : PASS — 3 tests",
        "  TESTS delta [b] : FAIL — 1 red",
        "  TESTS full [c]: FAIL — 1 passed, 1 failed, 0 skipped (0.1s)",
    ]
    assert GREEN.match(lines[4])["key"] == "v"
    assert lines[5:] == ["GATE p: FAIL (1 step(s))"]


@pytest.mark.parametrize(
    "line",
    [
        "TESTS delta : PASS — 12 tests",
        "TESTS delta [a] : RIEN A LANCER — rien touche",
        "TESTS complet [b] : SANS OBJET — pas de cle 'complet' dans cette suite",
        "TESTS delta: PASS — 12 passed, 0 failed, 0 skipped (0.1s)",
        "TESTS delta [a]: NOTHING TO RUN — no file changed since main@0385a60",
        "TESTS full [b]: NOT APPLICABLE — no 'full' key in this suite",
    ],
    ids=[
        "flat",
        "nothing-to-run",
        "not-applicable",
        "d3-flat",
        "d3-nothing-to-run",
        "d3-not-applicable",
    ],
)
def test_a_tests_line_under_a_green_step(run_gate, repo, line):
    d = repo(
        manifest=man({"p": ["t"]}, {"t": "cat out.txt"}),
        files={"out.txt": "noise\n" + line + "\nend\n"},
    )
    r = run_gate(d, "--verdict", "p")
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    assert GREEN.match(lines[0])
    assert lines[1:] == ["  " + line, "GATE p: PASS"]


# ------------------------------------------------------- [A5] [D10] logs


def test_log_name_sanitised(run_gate, repo):
    d = repo(manifest=man({"p": ["test:delta"]}, {"test:delta": "exit 1"}))
    r = run_gate(d, "--verdict", "p")
    assert red(r.stdout, "test:delta")["log"] == ".git/atelier/gate-p-test_delta.log"
    assert (d / ".git" / "atelier" / "gate-p-test_delta.log").is_file()


def test_gate_name_sanitised_in_log(run_gate, repo):
    d = repo(manifest=man({"p:q/r": ["a"]}, {"a": "exit 1"}))
    r = run_gate(d, "--verdict", "p:q/r")
    assert red(r.stdout, "a")["log"] == ".git/atelier/gate-p_q_r-a.log"


@pytest.mark.parametrize(
    "keys,expected_all",
    [
        (["a", "a"], ["gate-p-a.log", "gate-p-a-2.log"]),
        (["a:b", "a_b"], ["gate-p-a_b.log", "gate-p-a_b-2.log"]),
        (["m", "a", "a"], [None, "gate-p-a.log", "gate-p-a-3.log"]),
    ],
    ids=["repeated-key", "sanitised-collision", "rank-counts-the-missing"],
)
def test_log_collision_suffixed_by_rank(run_gate, repo, keys, expected_all):
    cmds = {k: f"echo output-{i}; exit 1" for i, k in enumerate(keys) if k != "m"}
    cmds = {k: f"echo sortie-{i}; exit 1" for i, k in enumerate(keys) if k != "m"}
    d = repo(manifest=man({"p": keys}, cmds))
    r = run_gate(d, "--verdict", "p")
    seen = [m["log"] for m in (RED.match(x) for x in r.stdout.splitlines()) if m]
    assert seen == [".git/atelier/" + a for a in expected_all if a]
    for a in expected_all:
        if a:
            assert (d / ".git" / "atelier" / a).is_file()


def test_log_overwritten_on_each_pass(run_gate, repo):
    d = repo(manifest=man({"p": ["a"]}, {"a": "cat src.txt"}), files={"src.txt": "first\n"})
    run_gate(d, "--verdict", "p")
    (d / "src.txt").write_text("second\n")
    run_gate(d, "--verdict", "p")
    assert (d / ".git" / "atelier" / "gate-p-a.log").read_text() == "$ cat src.txt\nsecond\n"


def test_cited_log_is_the_step_s_own(run_gate, repo):
    d = repo(
        manifest=man({"p": ["a", "b"]}, {"a": "echo from-a; exit 1", "b": "echo from-b; exit 1"})
    )
    r = run_gate(d, "--verdict", "p")
    for key in ("a", "b"):
        assert f"from-{key}" in (d / red(r.stdout, key)["log"]).read_text()


# ---------------------------------------------------- [A5] [D11] worktree


def test_worktree_logs_under_its_git_dir_absolute_path(run_gate, repo, git, tmp_path):
    d = repo(manifest=man({"p": ["a"]}, {"a": "exit 1"}))
    wt = tmp_path / "wt"
    git(d, "worktree", "add", "-q", str(wt), "-b", "wt")
    gd = Path(git(wt, "rev-parse", "--absolute-git-dir"))
    r = run_gate(wt, "--verdict", "p")
    log = red(r.stdout, "a")["log"]
    assert log == str(gd / "atelier" / "gate-p-a.log")
    assert Path(log).is_file()
    assert not (d / ".git" / "atelier" / "gate-p-a.log").exists()


# --------------------------------------------------- [A11] [D12] outside git


def test_outside_git_absolute_logs_under_a_temp(run_gate, tmp_path, gate_env):
    h = tmp_path / "outsidegit"
    (h / ".claude").mkdir(parents=True)
    (h / ".claude" / "project.json").write_text(
        json.dumps(man({"p": ["a", "v"]}, {"a": "echo outside; exit 1", "v": "true"}))
    )
    r = run_gate(h, "--verdict", "p")
    assert r.returncode == 1
    log = Path(red(r.stdout, "a")["log"])
    assert log.is_absolute()
    assert log.is_file() and "outside" in log.read_text()
    assert h not in log.parents
    assert Path(gate_env["TMPDIR"]) in log.parents
    assert not (h / ".git").exists()


# ---------------------------------------------------------- [A10] [D13] CI


def test_ci_dumps_red_step_log_after_its_tests_lines(run_gate, repo):
    d = repo(
        manifest=man({"p": ["r", "v"]}, {"r": "cat out.txt; exit 1", "v": "echo GREEN-OUTPUT"}),
        files={"out.txt": "RED-OUTPUT\nTESTS delta: FAIL — 1 red\n"},
    )
    r = run_gate(d, "--verdict", "p", env={"CI": "1"})
    assert r.returncode == 1
    lines = r.stdout.splitlines()
    assert RED.match(lines[0])["key"] == "r"
    assert lines[1] == "  TESTS delta: FAIL — 1 red"
    assert lines[2] == "---- full log [r] ----"
    log = (d / ".git" / "atelier" / "gate-p-r.log").read_text().splitlines()
    assert lines[3 : 3 + len(log)] == log
    assert log[0] == "$ cat out.txt; exit 1"
    assert "GREEN-OUTPUT" not in r.stdout
    assert "full log [v]" not in r.stdout
    assert lines[-1] == "GATE p: FAIL (1 step(s))"


@pytest.mark.parametrize("ci", [None, ""], ids=["missing", "empty"])
def test_outside_ci_log_never_dumped(run_gate, repo, ci):
    d = repo(manifest=man({"p": ["r"]}, {"r": "echo RED-OUTPUT; exit 1"}))
    r = run_gate(d, "--verdict", "p", env={"CI": ci})
    assert "full log" not in r.stdout
    assert len(r.stdout.splitlines()) == 2


# -------------------------------------------------------------- [A12] hooks


@pytest.mark.parametrize("hook,gate", [("pre-commit", "pre-commit"), ("pre-push", "pre-push")])
def test_hook_templates_call_verdict(root, hook, gate):
    txt = (root / "templates" / "githooks" / hook).read_text()
    assert re.search(rf"atelier-gate\.sh\"? --verdict {gate}\s*$", txt, re.MULTILINE)


@pytest.mark.parametrize("hook", ["pre-commit", "pre-push"])
def test_repo_hooks_identical_to_templates(root, hook):
    d, m = root / ".githooks" / hook, root / "templates" / "githooks" / hook
    assert d.resolve() == m.resolve() or d.read_bytes() == m.read_bytes()


def test_ci_template_identical_to_repo_workflow(root):
    template = root / "templates" / "github-workflows" / "ci.yml"
    assert template.read_bytes() == (root / ".github" / "workflows" / "ci.yml").read_bytes()
    assert "astral-sh/setup-uv" in template.read_text()
    assert "enable-cache: false" in template.read_text()


# =====================================================================
# Fixes after review (batch 1b register, « Contract of the fixes »)
# K1 = S1, K4 = S4/R1, K6 = R2, K7 = R4. Tests written from the contract.
# =====================================================================

# ------------------------------------- [K1] [S1] manifest of unexpected form

UNEXPECTED_FORMS = {
    "root-list": "[]",
    "root-number": "3",
    "gates-list": json.dumps({"portes": [], "commandes": {}}),
    "gate-null": json.dumps({"portes": {"p": None}, "commandes": {}}),
    "gate-number": json.dumps({"portes": {"p": 3}, "commandes": {}}),
    "commands-list": json.dumps({"portes": {"p": ["a"]}, "commandes": ["a"]}),
    # Partial variant of S1: before the fix, only `a` ran, PASS exit 0.
    "step-not-string": json.dumps(
        {"portes": {"p": ["a", ["b"], "c"]}, "commandes": {"a": "@A@", "b": "true", "c": "false"}}
    ),
    # Same forms with the English keys (D2).
    "gates-list-en": json.dumps({"gates": [], "commands": {}}),
    "gate-null-en": json.dumps({"gates": {"p": None}, "commands": {}}),
    "commands-list-en": json.dumps({"gates": {"p": ["a"]}, "commands": ["a"]}),
    "step-not-string-en": json.dumps(
        {"gates": {"p": ["a", ["b"], "c"]}, "commands": {"a": "@A@", "b": "true", "c": "false"}}
    ),
}


@pytest.mark.parametrize("mode", ["classic", "verdict"])
@pytest.mark.parametrize("form", list(UNEXPECTED_FORMS))
def test_manifest_of_unexpected_form_unreadable_exit_2_without_step(
    run_gate, repo, counter, form, mode
):
    c = counter()
    txt = UNEXPECTED_FORMS[form].replace("@A@", c.command)
    d = repo(manifest=txt)
    args = ["p"] if mode == "classic" else ["--verdict", "p"]
    r = run_gate(d, *args)
    assert r.returncode == 2, r.stdout + r.stderr
    assert r.stderr.startswith("atelier: unreadable manifest — "), r.stderr
    assert "Traceback" not in r.stderr
    assert r.stdout == ""
    assert c.value() == 0


@pytest.mark.parametrize("mode", ["classic", "verdict"])
def test_really_empty_gate_stays_exit_0_in_both_modes(run_gate, repo, mode):
    d = repo(manifest=man({"p": []}, {}))
    args = ["p"] if mode == "classic" else ["--verdict", "p"]
    r = run_gate(d, *args)
    assert r.returncode == 0
    assert "atelier: gate 'p' is empty, nothing to do." in r.stdout + r.stderr


# ------------------------------- [K4] [S4] [R1] gate exception on a step

GATE_ERROR = r"^✗ {key} \(0\.0s, code -\) — gate error: {type}: .+ — log: \(none\)$"


def _gate_error_line(stdout, key, type_):
    pattern = re.compile(GATE_ERROR.format(key=re.escape(key), type=type_))
    return [x for x in stdout.splitlines() if pattern.match(x)]


@pytest.mark.parametrize("failure_mode", ["name-too-long", "log-taken-by-a-dir"])
def test_log_cannot_be_opened_step_fails_and_next_runs(run_gate, repo, counter, failure_mode):
    after = counter("after")
    if failure_mode == "name-too-long":
        key, type_ = "x" * 300, "OSError"
    else:
        key, type_ = "b", "IsADirectoryError"
    d = repo(manifest=man({"p": ["a", key, "c"]}, {"a": "true", key: "true", "c": after.command}))
    if failure_mode == "log-taken-by-a-dir":
        (d / ".git" / "atelier" / "gate-p-b.log").mkdir(parents=True)
    r = run_gate(d, "--verdict", "p")
    assert "Traceback" not in r.stdout + r.stderr
    assert r.returncode == 1, r.stdout + r.stderr
    assert len(_gate_error_line(r.stdout, key, type_)) == 1, r.stdout
    assert after.value() == 1
    lines = r.stdout.splitlines()
    assert GREEN.match(lines[0])["key"] == "a"
    assert GREEN.match(lines[2])["key"] == "c"
    assert lines[-1] == "GATE p: FAIL (1 step(s))"


def test_gate_error_and_missing_fail_carries_exit_1(run_gate, repo):
    key = "x" * 300
    d = repo(manifest=man({"p": [key, "m"]}, {key: "true"}))
    r = run_gate(d, "--verdict", "p")
    assert "Traceback" not in r.stdout + r.stderr
    assert r.returncode == 1
    assert _gate_error_line(r.stdout, key, "OSError")
    assert "~ m: missing from the manifest (step skipped)" in r.stdout.splitlines()
    assert r.stdout.splitlines()[-1].startswith("GATE p: FAIL")


def test_outside_git_unusable_logs_dir_never_traceback(run_gate, tmp_path, gate_env):
    # [K4] [K5] [L1] the fixed name of the logs outside git
    # (`$TMPDIR/atelier-gate-<uid>-<root hash>`) taken by a file: the gate
    # returns a GATE line, never a traceback.
    h = tmp_path / "outsidegit"
    (h / ".claude").mkdir(parents=True)
    (h / ".claude" / "project.json").write_text(json.dumps(man({"p": ["a"]}, {"a": "true"})))
    fixed_log_dir(gate_env["TMPDIR"], h).write_text("taken\n")
    r = run_gate(h, "--verdict", "p")
    assert "Traceback" not in r.stdout + r.stderr
    assert r.returncode in (0, 1)
    assert r.stdout.splitlines()[-1].startswith("GATE p: ")


# ------------------------------------------- [K6] [R2] non-UTF-8 locale


def _locale_not_utf8():
    try:
        output = subprocess.run(
            ["locale", "-a"], capture_output=True, text=True, check=False
        ).stdout.split()
    except FileNotFoundError:
        return None
    for name in output:
        if name.lower().endswith((".iso88591", ".iso885915", ".iso88592")):
            enc = subprocess.run(
                ["python3", "-c", "import sys; print(sys.stdout.encoding)"],
                env=dict(
                    {
                        k: v
                        for k, v in os.environ.items()
                        if k not in ("PYTHONIOENCODING", "PYTHONUTF8")
                    },
                    LC_ALL=name,
                ),
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
            if enc and "utf" not in enc.lower():
                return name
    return None


@pytest.fixture
def launch_in_latin(gate_env):
    loc = _locale_not_utf8()
    if loc is None:
        pytest.skip("no non-UTF-8 locale installed (locale -a)")

    def _launch(cwd, *args):
        e = dict(gate_env, LC_ALL=loc)
        e.pop("PYTHONIOENCODING", None)
        e.pop("PYTHONUTF8", None)
        r = subprocess.run(
            ["bash", str(GATE), *args],
            cwd=cwd,
            env=e,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=120,
        )
        # Tolerant decoding: the test must not fail on the encoding chosen by the gate.
        return (
            r.returncode,
            r.stdout.decode("utf-8", "replace"),
            r.stderr.decode("utf-8", "replace"),
        )

    return _launch


def test_non_utf8_locale_pass_exit_0_and_json_written(launch_in_latin, repo):
    d = repo(manifest={"portes": {"pre-commit": ["v"]}, "commandes": {"v": "true"}})
    code, out, err = launch_in_latin(d, "--verdict", "pre-commit")
    assert "UnicodeEncodeError" not in err
    assert code == 0, out + err
    assert out.splitlines()[-1] == "GATE pre-commit: PASS"
    cache = d / ".git" / "atelier" / "gate-pre-commit.json"
    assert cache.is_file()
    assert json.loads(cache.read_text())["verdict"] == "PASS"


def test_non_utf8_locale_fail_exit_1_all_lines(launch_in_latin, repo):
    d = repo(manifest=man({"p": ["r", "v"]}, {"r": "echo boom; exit 1", "v": "true"}))
    code, out, err = launch_in_latin(d, "--verdict", "p")
    assert "UnicodeEncodeError" not in err
    assert code == 1, out + err
    lines = out.splitlines()
    assert len(lines) == 3
    assert lines[-1] == "GATE p: FAIL (1 step(s))"


# ------------------------------------------------- [K7] [R4] collision re-tested


@pytest.mark.parametrize(
    "keys",
    [
        ["a", "a-5", "c", "d", "a"],
        ["a", "a-3", "a", "a-3"],
        ["a", "a", "a-2", "a-2"],
    ],
    ids=["suffix-equals-earlier-key", "suffix-then-suffixed-key", "key-equals-earlier-suffix"],
)
def test_two_steps_never_write_the_same_log(run_gate, repo, keys):
    # Distinct keys = distinct outputs: a log overwritten by another key shows.
    cmds = {k: f"echo output-of-{k}; exit 1" for k in keys}
    d = repo(manifest=man({"p": keys}, cmds))
    r = run_gate(d, "--verdict", "p")
    logs = [m["log"] for m in (RED.match(x) for x in r.stdout.splitlines()) if m]
    assert len(logs) == len(keys), r.stdout
    assert len(set(logs)) == len(keys), logs
    for key, j in zip(keys, logs):
        assert (d / j).read_text() == f"$ echo output-of-{key}; exit 1\noutput-of-{key}\n"


# =====================================================================
# Fixes after adversarial 1 (batch 1b register, « Contract of the fixes after
# adversarial 1 »): L4 (step transport), L5 (first diagnostic on the real
# corpus), L6 (lock: logs). Source findings A4, A8, A5, A6.
# =====================================================================

MODES = ["classic", "verdict"]


def _launch_mode(run_gate, d, mode, gate="p"):
    return run_gate(d, gate) if mode == "classic" else run_gate(d, "--verdict", gate)


# ------------------------------------------- [L4] [A4] [A8] step transport


@pytest.mark.parametrize("mode", MODES)
def test_command_with_line_break_runs_whole_fail(run_gate, repo, mode):
    # Repro A4: "true\nfalse" was cut into `t`=true and an empty `false` step.
    d = repo(manifest=man({"pre-commit": ["t"]}, {"t": "true\nfalse"}))
    r = _launch_mode(run_gate, d, mode, "pre-commit")
    assert r.returncode == 1, r.stdout + r.stderr
    output = r.stdout + r.stderr
    assert "GATE pre-commit: FAIL (1 step(s))" in output.splitlines(), output
    if mode == "verdict":
        assert red(r.stdout, "t")["code"] == "1"
        assert not any(x.startswith("✓ ") for x in r.stdout.splitlines()), r.stdout
        assert not (d / ".git" / "atelier" / "gate-pre-commit.json").exists()


@pytest.mark.parametrize("mode", MODES)
def test_command_line_break_carriage_return_and_tab_carried_byte_for_byte(
    run_gate, repo, tmp_path, mode
):
    output = tmp_path / "received"
    d = repo(manifest=man({"p": ["e"]}, {"e": f"printf '%s' 'a\tb\rc\nd' > '{output}'"}))
    r = _launch_mode(run_gate, d, mode)
    assert r.returncode == 0, r.stdout + r.stderr
    assert output.read_bytes() == b"a\tb\rc\nd"


FORBIDDEN_KEYS_AND_COMMANDS = {
    "key-tab": ("x\ttrue", "{c}"),
    "key-line-break": ("x\ny", "{c}"),
    "key-carriage-return": ("x\ry", "{c}"),
    "key-null-byte": ("x\0y", "{c}"),
    "command-null-byte": ("x", "{c}\0; true"),
    # [M3] A12: the empty key lost its key in transport (the command became the key).
    "key-empty": ("", "{c}"),
}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("case", list(FORBIDDEN_KEYS_AND_COMMANDS))
def test_key_or_command_forbidden_char_unreadable_manifest_exit_2(
    run_gate, repo, counter, mode, case
):
    c = counter()
    key, cmd = FORBIDDEN_KEYS_AND_COMMANDS[case]
    d = repo(manifest=man({"p": ["v", key]}, {"v": c.command, key: cmd.format(c=c.command)}))
    r = _launch_mode(run_gate, d, mode)
    assert r.returncode == 2, r.stdout + r.stderr
    assert r.stderr.startswith("atelier: unreadable manifest — "), r.stderr
    assert r.stdout == ""
    assert c.value() == 0


@pytest.mark.parametrize("mode", MODES)
def test_empty_key_red_command_never_pass_exit_2_without_json(run_gate, repo, mode):
    # [M3] Repro A12: `"":"false"` gave `✓ false`, PASS, rc=0 and the JSON written.
    d = repo(manifest=man({"pre-commit": ["", "t"]}, {"": "false", "t": "true"}))
    r = _launch_mode(run_gate, d, mode, "pre-commit")
    assert r.returncode == 2, r.stdout + r.stderr
    assert r.stderr.startswith("atelier: unreadable manifest — "), r.stderr
    assert "PASS" not in r.stdout + r.stderr
    assert not (d / ".git" / "atelier" / "gate-pre-commit.json").exists()


# Current internal markers (batch 1a-2) and former ones: neither is special.
MARKER_KEYS = [
    "MISSING",
    "INVALID_MANIFEST",
    "UNKNOWN_GATE",
    "UNKNOWN_GATE_ok",
    "MANIFEST_ERROR",
    "ABSENTE",
    "MANIFESTE_INVALIDE",
    "PORTE_INCONNUE",
    "PORTE_INCONNUE_ok",
]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("key", MARKER_KEYS)
def test_key_namesake_of_an_internal_marker_is_a_normal_key(run_gate, repo, counter, mode, key):
    # [M3] mirror of A12 (E2): these keys imitated the transport markers -> exit 2
    # « unreadable manifest — true » or « Known gates: true ».
    c = counter()
    d = repo(manifest=man({"p": [key]}, {key: c.command + "; true"}))
    r = _launch_mode(run_gate, d, mode)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stderr == "", r.stderr
    assert c.value() == 1
    assert "GATE p: PASS" in r.stdout.splitlines(), r.stdout
    if mode == "verdict":
        assert GREEN.match(r.stdout.splitlines()[0])["key"] == key, r.stdout


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("marker", ["MISSING", "ABSENTE"])
def test_literal_missing_key_runs_and_really_missing_still_reported(
    run_gate, repo, counter, mode, marker
):
    # [M3] the `MISSING` key runs; the `lacking` step, really missing, stays
    # reported (exit 2): the internal marker is confused with neither.
    c = counter()
    d = repo(manifest=man({"p": [marker, "lacking"]}, {marker: c.command}))
    r = _launch_mode(run_gate, d, mode)
    assert r.returncode == 2, r.stdout + r.stderr
    assert c.value() == 1
    output = r.stdout + r.stderr
    assert "lacking" in output and "missing from the manifest" in output, output
    assert "unreadable manifest" not in output, output


@pytest.mark.parametrize("mode", MODES)
def test_manifest_over_128_kib_of_steps_no_e2big_code_per_step(run_gate, repo, mode):
    # A8: more than 128 KiB of steps in total (three commands of 50 000 bytes,
    # each under MAX_ARG_STRLEN: a single command beyond would not pass
    # `bash -lc`, and the contract does not ask for it); `lacking` missing -> exit 2
    # (see CODES « missing-alone »), as with short commands.
    keys = ["a", "b", "c"]
    d = repo(manifest=man({"p": [*keys, "lacking"]}, {k: "true #" + k * 50_000 for k in keys}))
    r = _launch_mode(run_gate, d, mode)
    output = r.stdout + r.stderr
    assert "trop longue" not in output and "too long" not in output, output[:300]
    assert r.returncode == 2, output[:300]
    if mode == "verdict":
        for k in keys:
            assert any(x.startswith(f"✓ {k} (") for x in r.stdout.splitlines()), r.stdout[:300]


# ------------------------------------------------ [L5] [A5] diagnostic, real corpus

# Real outputs (ruff, pytest, cargo, clippy) and copied ones (tsc, eslint, gcc,
# go test, timestamped logs) of the corpus of adversarial pass 1, user paths
# neutralised. The expected value of each is the one of the adversarial pass's
# rule (`adv1/regle.py`), which contract L5 adopts.
# [M2] except the three `cargo-test*`: the panic line (`thread '<test>' (<id>)
# panicked at <location>`, present in each output before `error: test failed`)
# becomes the expected value, register decision after adversarial 2 (A11).
CORPUS = Path(__file__).parent / "data" / "diagnostic"
EXPECTED = json.loads((CORPUS / "expected.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_first_diagnostic_on_real_output(run_gate, repo, name):
    d = repo(
        manifest=man({"p": ["e"]}, {"e": "cat out.txt; exit 1"}),
        files={"out.txt": (CORPUS / f"{name}.txt").read_text(encoding="utf-8")},
    )
    r = run_gate(d, "--verdict", "p")
    assert r.returncode == 1
    assert red(r.stdout, "e")["diag"] == EXPECTED[name]


# ------------------------------------------------- [L6] [A6] lock: logs


def test_two_concurrent_gates_each_shows_its_own_tests_line(repo, gate_env, tmp_path):
    # Repro A6: A (green, slow) and B (red) concurrent, same gate, same worktree.
    # A signals its start, then waits for `go` (created by B's step) at most 4 s:
    # without a lock, B overwrites A's log while it waits; with a lock, B waits
    # for A. The correct outcome does not depend on the delay.
    flag = tmp_path / "a-started"
    go = tmp_path / "go"
    cmd = (
        'echo "TESTS PASS: step seen by $ROLE"; '
        f"if [ \"$ROLE\" = A ]; then : > '{flag}'; i=0; "
        f"while [ ! -e '{go}' ] && [ $i -lt 40 ]; do sleep 0.1; i=$((i+1)); done; exit 0; fi; "
        f": > '{go}'; exit 1"
    )
    d = repo(manifest=man({"p": ["s"]}, {"s": cmd}))

    def gate(role):
        return subprocess.Popen(
            ["bash", str(GATE), "--verdict", "p"],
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
        end = time.monotonic() + 20
        while not flag.exists():
            assert time.monotonic() < end, "A never started its step"
            time.sleep(0.02)
        b = gate("B")
        sb, _ = b.communicate(timeout=60)
        sa, _ = a.communicate(timeout=60)
    finally:
        for p in (a, b):
            if p is not None and p.poll() is None:
                p.kill()
                p.wait()
    assert a.returncode == 0 and b.returncode == 1, sa + sb
    tests_a = [x for x in sa.splitlines() if x.startswith("  TESTS ")]
    tests_b = [x for x in sb.splitlines() if x.startswith("  TESTS ")]
    assert tests_a == ["  TESTS PASS: step seen by A"], sa
    assert tests_b == ["  TESTS PASS: step seen by B"], sb
    # The log cited by B is its own.
    assert "step seen by B" in (d / red(sb, "s")["log"]).read_text()


# ------------------------------------------- [F7] the gate's variables never leak

INTERNAL_NAMES = (
    "NESTED",
    "ROOT",
    "MANIFEST",
    "GATE",
    "CODE",
    "START",
    "STEPS",
    "FAILURES",
    "MISSING",
)


@pytest.mark.parametrize("mode", ["classic", "verdict"])
def test_exported_names_equal_to_gate_internals_reach_steps_unchanged(run_gate, repo, mode):
    # The gate's own shell variables must neither be read from the environment nor
    # overwrite the user's exported values seen by the steps.
    manifest = man({"p": ["dump", "bad"]}, {"dump": "env > dump.txt", "bad": "false"})
    d = repo(manifest=manifest)
    args = ["p"] if mode == "classic" else ["--verdict", "p"]
    base = run_gate(d, *args)
    (d / "dump.txt").unlink()
    values = {n: f"mine-{n.lower()}-é" for n in INTERNAL_NAMES}
    r = run_gate(d, *args, env=values)
    seen = dict(
        line.split("=", 1) for line in (d / "dump.txt").read_text().splitlines() if "=" in line
    )
    for name, value in values.items():
        assert seen.get(name) == value, f"{name}: step saw {seen.get(name)!r}"
    assert r.returncode == base.returncode == 1
    assert without_durations(r.stdout) == without_durations(base.stdout)
    assert [l for l in r.stderr.splitlines() if "GATE p" in l] == [
        l for l in base.stderr.splitlines() if "GATE p" in l
    ]


@pytest.mark.parametrize("mode", ["classic", "verdict"])
def test_exported_names_do_not_change_a_green_verdict(run_gate, repo, mode):
    d = repo(manifest=man({"p": ["ok"]}, {"ok": "true"}))
    args = ["p"] if mode == "classic" else ["--verdict", "p"]
    env = {n: "7" for n in INTERNAL_NAMES}
    r = run_gate(d, *args, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "FAIL" not in r.stdout + r.stderr
