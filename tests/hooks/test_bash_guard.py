"""Tests of hooks/bash_guard.py (PreToolUse Bash), written from the contract.

Source: register atelier-claude-lot2-garde.md (Contract, Amendments, Residual
populations). The guard is a deterrent, not a sandbox.

Rig: each test sends JSON to the hook (never a command that is executed). The
hook's HOME is a temporary folder (never the real one); the tokens `@D@` (repo
root), `@H@` (HOME), `@S@` (fresh folder outside the repo, standing in for the
scratchpad) and `@T@` (common ancestor) are substituted before sending.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

START_WAIT = "Atelier guard: a subagent does not wait."
START_MUTATION = "Atelier guard: a subagent does not run or write mutations."
START_SUITE = "Atelier guard: no bare test suite."
START_ROOT = "Atelier guard: this command targets the repository root"
MAX_LENGTH = 200_000


# ---------------------------------------------------------------- rig


def _repo(base, name, *, git="dir", manifest=True, atelier_tests=True):
    d = base / name
    d.mkdir(parents=True)
    if git == "dir":
        (d / ".git").mkdir()
    elif git == "file":  # worktree
        (d / ".git").write_text("gitdir: /elsewhere/.git/worktrees/x\n")
    if manifest:
        (d / ".claude").mkdir()
        (d / ".claude" / "project.json").write_text("{}")
    if atelier_tests:
        (d / ".githooks").mkdir()
        (d / ".githooks" / "atelier-tests.py").write_text("")
    (d / "subdir" / "deep").mkdir(parents=True)
    return d


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    return h


@pytest.fixture
def scratch(tmp_path):
    s = tmp_path / "scratch"
    s.mkdir()
    return s


@pytest.fixture
def repo(tmp_path, home, scratch):
    return _repo(tmp_path, "repo")


@pytest.fixture
def repo_shm():
    """Repo outside `/tmp` (the root targeted by `cd` is ignored there): under `/dev/shm`."""
    if not (os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK | os.X_OK)):
        pytest.skip("/dev/shm missing or not writable")
    base = Path(tempfile.mkdtemp(prefix="guard-", dir="/dev/shm"))
    try:
        yield _repo(base, "repo")
    finally:
        shutil.rmtree(base, ignore_errors=True)


@pytest.fixture
def worktree(tmp_path, home, scratch):
    return _repo(tmp_path, "worktree", git="file")


@pytest.fixture
def repo_outside_atelier(tmp_path, home, scratch):
    return _repo(tmp_path, "outside", manifest=False)


@pytest.fixture
def guard(root, tmp_path, home, scratch):
    script = root / "hooks" / "bash_guard.py"

    def _guard(data, cwd=None, env=None, *, raw=False):
        if isinstance(data, bytes):
            payload = data
        else:
            e = json.loads(json.dumps(data))
            if isinstance(e, dict) and isinstance(e.get("tool_input"), dict):
                c = e["tool_input"].get("command")
                if isinstance(c, str):
                    for k, v in (
                        (
                            "@D@",
                            str(
                                cwd_root(
                                    Path(e["cwd"])
                                    if isinstance(e.get("cwd"), str) and e["cwd"]
                                    else cwd
                                )
                            ),
                        ),
                        ("@H@", str(home)),
                        ("@S@", str(scratch)),
                        ("@T@", str(tmp_path)),
                    ):
                        c = c.replace(k, v)
                    e["tool_input"]["command"] = c
            payload = json.dumps(e).encode()
        environment = dict(os.environ, HOME=str(home))
        for k, v in (env or {}).items():
            if v is None:
                environment.pop(k, None)
            else:
                environment[k] = v
        r = subprocess.run(
            [sys.executable, str(script)],
            check=False,
            input=payload,
            capture_output=True,
            cwd=cwd or tmp_path,
            env=environment,
            timeout=30,
        )
        # The invariant, checked on every call: never blocking, never a traceback.
        assert r.returncode == 0
        assert r.stderr == b""
        output = r.stdout.decode()
        if not output:
            return None
        decision = json.loads(output)["hookSpecificOutput"]
        assert decision["hookEventName"] == "PreToolUse"
        assert decision["permissionDecision"] == "deny"
        return decision["permissionDecisionReason"]

    # `@D@` designates the root of the test repo: found again from cwd.
    def cwd_root(cwd):
        p = cwd or tmp_path
        while p != p.parent:
            if (p / ".git").exists():
                return p
            p = p.parent
        return tmp_path / "repo"

    return _guard


def subagent(command, agent_type="general-purpose", cwd=None):
    e = {
        "agent_id": "a1",
        "agent_type": agent_type,
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }
    if cwd is not None:
        e["cwd"] = str(cwd)
    return e


def session(command, cwd=None):
    e = subagent(command, cwd=cwd)
    del e["agent_id"], e["agent_type"]
    return e


# ---------------------------------------------------------------- scope


@pytest.mark.parametrize("key", ["agent_id", "agent_type"])
def test_one_key_is_enough_to_be_a_subagent(guard, repo, key):
    e = session("sleep 600", cwd=repo)
    e[key] = "x"
    assert guard(e).startswith(START_WAIT)


@pytest.mark.parametrize(
    "command",
    [
        "sleep 600",
        "tail -f x",
        "pytest -q",
        "cargo mutants",
        "rm -rf .",
        "rm -rf $HOME",
        "python3 @S@/s.py .",
    ],
)
def test_main_session_never_refused(guard, repo, command):
    assert guard(session(command, cwd=repo)) is None


def test_main_session_mutation_sweep_not_refused(guard, repo):
    # Neither agent_id nor agent_type: the main thread sweeps freely.
    assert guard(session("cargo mutants", cwd=repo)) is None


def test_other_tool_ignored(guard, repo):
    e = subagent("sleep 600", cwd=repo)
    e["tool_name"] = "Read"
    assert guard(e) is None


def test_p1_requires_the_manifest_at_the_root(guard, repo_outside_atelier):
    d = repo_outside_atelier
    for c in ("sleep 600", "tail -f x", "pytest -q"):
        assert guard(subagent(c, cwd=d)) is None
    assert guard(subagent("cargo mutants", "testeur", cwd=d)) is None


def test_p1_manifest_in_a_subfolder_does_not_count(guard, repo_outside_atelier):
    s = repo_outside_atelier / "subdir"
    (s / ".claude").mkdir()
    (s / ".claude" / "project.json").write_text("{}")
    assert guard(subagent("sleep 600", cwd=s)) is None


def test_p1_without_a_git_root_does_not_apply(guard, tmp_path):
    d = tmp_path / "sansgit"
    (d / ".claude").mkdir(parents=True)
    (d / ".claude" / "project.json").write_text("{}")
    assert guard(subagent("sleep 600", cwd=d)) is None


def test_p2_applies_outside_atelier(guard, repo_outside_atelier):
    d = repo_outside_atelier
    assert guard(subagent("rm -rf .", cwd=d)).startswith(START_ROOT)


def test_p2_without_a_repo_limited_to_home_and_ancestors(guard, home):
    cwd = home / "travail"
    cwd.mkdir()
    for c in ("rm -rf ..", "rm -rf $HOME", "rm -rf @H@", "rm -rf @T@", "rm -rf ../.."):
        assert guard(subagent(c, cwd=cwd)).startswith(START_ROOT), c
    # No repo: the current folder is not a root.
    assert guard(subagent("rm -rf .", cwd=cwd)) is None
    assert guard(subagent("rm -rf travail", cwd=home)) is None


@pytest.mark.parametrize("subdir", ["", "subdir", "subdir/deep"])
@pytest.mark.parametrize("which", ["repo", "worktree"])
def test_root_found_from_a_subfolder_and_in_a_worktree(guard, request, which, subdir):
    d = request.getfixturevalue(which)
    cwd = d / subdir if subdir else d
    assert guard(subagent("sleep 600", cwd=cwd)).startswith(START_WAIT)
    assert guard(subagent("pytest -q", cwd=cwd)).startswith(START_SUITE)
    assert guard(subagent("rm -rf @D@", cwd=cwd)).startswith(START_ROOT)


def test_absent_cwd_falls_back_to_the_current_directory(guard, repo):
    assert guard(subagent("pytest -q"), cwd=repo).startswith(START_SUITE)


def test_missing_cwd_no_refusal(guard, tmp_path):
    assert guard(subagent("sleep 600", cwd=tmp_path / "nope")) is None


# ---------------------------------------------------------------- mutation sweep: any subagent (G4)

ANY_AGENT_TYPES = [
    "tester",
    "plugin:tester",
    "atelier:tester",
    "x:y:tester",
    "testeur",
    "atelier:testeur",
    "x:y:testeur",
    "testeur-x",
    "testeurs",
    "implementer",
    "hostile-reviewer",
    "qa-runner",
    "general-purpose",
    "mon-tester",
    "tester-x",
    "testers",
    "Tester",
    "Testeur",
    "mon-testeur",
    "atelier:mon-testeur",
    "",
]


@pytest.mark.parametrize("agent_type", ANY_AGENT_TYPES)
def test_g4_any_subagent_does_not_sweep_mutations(guard, repo, agent_type):
    r = guard(subagent("cargo mutants --file src/a.rs", agent_type, repo))
    assert r is not None and r.startswith(START_MUTATION)


def test_g4_refusal_message_does_not_name_the_tester(guard, repo):
    r = guard(subagent("cargo mutants", "general-purpose", repo))
    assert "tester" not in r.lower() and "testeur" not in r.lower()


@pytest.mark.parametrize("command", ["uv run mutmut run", "mutmut run"])
def test_g4_general_purpose_mutmut_refused(guard, repo, command):
    # The case that motivated the batch: a tester delegated to general-purpose.
    r = guard(subagent(command, "general-purpose", repo))
    assert r is not None and r.startswith(START_MUTATION)


def test_g4_absent_agent_type_with_agent_id_refused(guard, repo):
    e = subagent("cargo mutants", cwd=repo)
    del e["agent_type"]
    r = guard(e)
    assert r is not None and r.startswith(START_MUTATION)


def test_g4_agent_type_without_agent_id_refused(guard, repo):
    e = subagent("mutmut run", "general-purpose", repo)
    del e["agent_id"]
    r = guard(e)
    assert r is not None and r.startswith(START_MUTATION)


@pytest.mark.parametrize("command", ["python3 tools/x.py", "uv run python run_mut.py"])
@pytest.mark.parametrize("agent_type", ["general-purpose", "tester", "implementer"])
def test_g4_script_running_mutmut_internally_not_refused(guard, repo, agent_type, command):
    assert guard(subagent(command, agent_type, repo)) is None


@pytest.mark.parametrize("agent_type", ["general-purpose", "implementer", "tester"])
def test_g4_mutation_sweep_outside_an_atelier_repo_not_refused(
    guard, repo_outside_atelier, agent_type
):
    assert guard(subagent("cargo mutants", agent_type, repo_outside_atelier)) is None


@pytest.mark.parametrize(
    "command",
    [
        "cargo mutants --file src/a.rs",
        "cd x && mutmut run",
        "timeout 60 stryker run",
        "ls | cargo mutants",
    ],
)
def test_subagent_does_not_sweep(guard, repo, command):
    assert guard(subagent(command, "general-purpose", repo)).startswith(START_MUTATION)


@pytest.mark.parametrize(
    "command",
    [
        'grep -n "cargo mutants" doc.md',
        "echo 'mutmut run'",
        "cat <<'EOF' > n.md\ncargo mutants\nEOF",
    ],
)
def test_quoted_mutation_pattern_is_not_a_command(guard, repo, command):
    assert guard(subagent(command, "testeur", repo)) is None


# ---------------------------------------------------------------- wait


@pytest.mark.parametrize(
    "command",
    [
        "until [ -f fini ]; do sleep 5; done",
        "while [ -f x ]; do sleep 5; done",
        "while [ -e x ]; do sleep 5; done",
        "while [ -d x ]; do sleep 5; done",
        "until [ -s x ]; do sleep 5; done",
        "until grep -q ok log; do sleep 2; done",
        "while pgrep cargo; do sleep 10; done",
        "while test -e x; do echo; sleep 3; done",
        "while kill -0 123; do sleep 1; done",
        "for i in 1 2 3; do grep -q x f; sleep 1; done",
        "tail -f app.log",
        "tail -F app.log",
        "tail -n 5 -f app.log",
        "inotifywait -e close_write f",
        "ls && tail -f x",
        "ls; tail -f x",
        "cat x | tail -f",
        "ls | inotifywait f",
        "ls && inotifywait f",
    ],
)
def test_wait_refused(guard, repo, command):
    assert guard(subagent(command, cwd=repo)).startswith(START_WAIT)


@pytest.mark.parametrize(
    "command",
    [
        "while true; do charge; sleep 1; done",
        "for i in 1 2 3; do charge; sleep 1; done",
        "tail -n 20 app.log",
        "tail app.log",
        "echo inotifywait",
        "ls tail",
        "echo ok",
    ],
)
def test_not_a_wait(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None


@pytest.mark.parametrize(
    "duration",
    [
        "30",
        "31",
        "600",
        "30s",
        "1m",
        "1h",
        "0.5h",
        "1d",
        "0.5m",
        "0.01d",
        "15 15",
        "10 10 10",
        "1m 1s",
        "29 1",
        "0.01h 1m",
    ],
)
def test_long_sleep_refused(guard, repo, duration):
    assert guard(subagent(f"sleep {duration}", cwd=repo)).startswith(START_WAIT)


@pytest.mark.parametrize(
    "duration", ["0", "1", "5", "29", "29.9", "29s", "0.4m", "0.001h", "10 10", "5 5 5"]
)
def test_short_sleep_passes(guard, repo, duration):
    assert guard(subagent(f"sleep {duration}", cwd=repo)) is None


@pytest.mark.parametrize(
    "command",
    [
        "a && sleep 40",
        "a; sleep 40",
        "a || sleep 40",
        "a\nsleep 40",
        "echo x | sleep 40",
        "(sleep 40)",
        "{ sleep 40; }",
        "echo 'a' && sleep 40",
        "cd x && sleep 40",
    ],
)
def test_sleep_in_command_position_everywhere(guard, repo, command):
    assert guard(subagent(command, cwd=repo)).startswith(START_WAIT)


@pytest.mark.parametrize(
    "command", ["a && sleep 5", "a; sleep 29", "echo sleep 40", "ls sleep 40", "cat sleep"]
)
def test_sleep_not_in_position_or_short(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None


# ---------------------------------------------------------------- quotes, heredocs, shells


@pytest.mark.parametrize(
    "command",
    [
        'echo "tail -f x"',
        'git commit -m "sleep 60"',
        "grep 'while true' f",
        "echo 'sleep 60'",
        'echo "until [ -f x ]; do sleep 5; done"',
        "echo 'inotifywait f'",
        'echo "it\'s sleep 60"',
        'echo "pytest"',
        "echo 'rm -rf .'",
        'echo "rm -rf $PWD"',
    ],
)
def test_quoted_text_is_not_a_command(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None


@pytest.mark.parametrize(
    "command",
    [
        'echo "a" && sleep 60',
        "echo 'a'; tail -f x",
        'echo "a b" | tail -f',
        "echo 'x'\nsleep 60",
    ],
)
def test_command_after_a_quote_is_still_analysed(guard, repo, command):
    assert guard(subagent(command, cwd=repo)).startswith(START_WAIT)


@pytest.mark.parametrize(
    "command",
    [
        "cat > f.sh <<'EOF'\nuntil [ -f x ]; do sleep 5; done\nEOF\nbash -n f.sh",
        "cat > f <<EOF\nsleep 60\nEOF",
        'cat > f <<"EOF"\nsleep 60\ntail -f x\nEOF',
        "cat > f <<-EOF\n\tsleep 60\n\tEOF",
        "cat <<EOF\nrm -rf .\nEOF",
        "cat <<EOF\npytest -q\nEOF",
        "tee f <<'FIN'\ntail -f x\nFIN",
    ],
)
def test_heredoc_body_is_not_a_command(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None


@pytest.mark.parametrize(
    "command",
    [
        "bash <<EOF\nsleep 60\nEOF",
        "sh <<'EOF'\nsleep 60\nEOF",
        "zsh <<EOF\ntail -f x\nEOF",
        "bash -s <<EOF\nsleep 60\nEOF",
        "bash <<-EOF\n\tsleep 60\n\tEOF",
        "bash <<EOF\nls\nsleep 60\nEOF",
    ],
)
def test_heredoc_to_a_shell_is_analysed(guard, repo, command):
    assert guard(subagent(command, cwd=repo)).startswith(START_WAIT)


def test_heredoc_to_a_harmless_shell_passes(guard, repo):
    assert guard(subagent("bash <<EOF\necho ok\nEOF", cwd=repo)) is None


def test_command_after_heredoc_analysed(guard, repo):
    c = "cat <<EOF\nx\nEOF\nsleep 60"
    assert guard(subagent(c, cwd=repo)).startswith(START_WAIT)


@pytest.mark.parametrize(
    "command",
    [
        "bash -c 'sleep 60'",
        'sh -c "sleep 60"',
        "bash -c 'tail -f x'",
        "bash -c 'ls && sleep 60'",
        "sh -c 'until [ -f x ]; do sleep 5; done'",
    ],
)
def test_bash_c_is_analysed(guard, repo, command):
    assert guard(subagent(command, cwd=repo)).startswith(START_WAIT)


def test_bash_c_bare_suite_analysed(guard, repo):
    assert guard(subagent("bash -c 'pytest -q'", cwd=repo)).startswith(START_SUITE)


@pytest.mark.parametrize(
    "command",
    ["bash -c 'echo hi'", "sh -c 'sleep 5'", "bash -c \"echo 'sleep 60'\"", "bash script.sh"],
)
def test_harmless_bash_c_passes(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None


# ---------------------------------------------------------------- bare suite


@pytest.mark.parametrize(
    "command",
    [
        "pytest -q",
        "pytest",
        "pytest -x",
        "cargo test",
        "cargo nextest run",
        "go test ./...",
        "npm test",
        "npm run test",
        "python -m unittest",
        "python3 -m pytest",
        "python -m pytest -q",
        "uv run pytest",
        "uv run pytest -q",
        "poetry run pytest",
        "npx jest",
        "npx vitest",
        "cd src && vitest",
        "cd src && pytest -q",
        "ls; pytest -q",
        "pytest -q 2>&1 | tail -5",
        "pytest | tail",
        "pytest > x",
        "cargo test > out.txt",
        "cargo test 2>&1 | grep FAIL",
    ],
)
def test_bare_suite_refused(guard, repo, command):
    assert guard(subagent(command, cwd=repo)).startswith(START_SUITE)


@pytest.mark.parametrize(
    "command",
    [
        "pytest tests/a.py",
        "pytest -q tests/a.py",
        "pytest -k foo",
        "pytest -q -k foo",
        "pytest a::b",
        "pytest .",
        "pytest tests",
        "python3 -m pytest .",
        "python3 -m pytest tests",
        "python -m pytest tests/a.py",
        "uv run pytest tests/a.py",
        "uv run pytest -k x",
        "poetry run pytest tests",
        "cargo test name",
        "cargo test -p x",
        "npx jest file",
        "pytest tests/a.py 2>&1 | tail -5",
        "pytest -k foo > out.txt",
        "python3 .githooks/atelier-tests.py delta",
        "python3 .githooks/atelier-tests.py delta -- -k pytest",
        "grep -rn pytest docs/",
        "echo cargo test",
        "ls tests",
    ],
)
def test_suite_with_target_or_other_command_passes(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None


def test_bare_suite_requires_atelier_tests_at_the_root(guard, tmp_path, home, scratch):
    d = _repo(tmp_path, "without", atelier_tests=False)
    assert guard(subagent("pytest -q", cwd=d)) is None


def test_bare_suite_looks_for_atelier_tests_at_the_root_not_in_cwd(guard, tmp_path, home, scratch):
    d = _repo(tmp_path, "without", atelier_tests=False)
    (d / "subdir" / ".githooks").mkdir()
    (d / "subdir" / ".githooks" / "atelier-tests.py").write_text("")
    assert guard(subagent("pytest -q", cwd=d / "subdir")) is None


def test_bare_suite_refused_from_a_subfolder(guard, repo):
    # atelier-tests.py is at the root, not in cwd.
    assert guard(subagent("pytest -q", cwd=repo / "subdir")).startswith(START_SUITE)


def test_bare_suite_p1_requires_manifest(guard, repo_outside_atelier):
    assert guard(subagent("pytest -q", cwd=repo_outside_atelier)) is None


def test_bare_suite_allowed_without_a_repo(guard, tmp_path):
    assert guard(subagent("pytest -q", cwd=tmp_path)) is None


# ---------------------------------------------------------------- R-ROOT (a): rm


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf .",
        "rm -r .",
        "rm -R .",
        "rm -fr .",
        "rm -Rf .",
        "rm --recursive .",
        "rm --recursive --force .",
        "rm -rf ./",
        "rm -rf ..",
        "rm -rf ../..",
        "rm -rf @D@",
        "rm -rf @D@/",
        'rm -rf "@D@"',
        "rm -rf @D@/.",
        "rm -rf @D@/subdir/..",
        "rm -rf ~",
        "rm -rf ~/",
        "rm -rf $HOME",
        "rm -rf ${HOME}",
        'rm -rf "$HOME"',
        "rm -rf @H@",
        "rm -rf @T@",
        "rm -rf /",
        "rm -rf $PWD",
        "rm -rf ${PWD}",
        'rm -rf "$PWD"',
        "rm -rf $(pwd)",
        "rm -rf `pwd`",
        "rm -rf $(git rev-parse --show-toplevel)",
        "rm -rf .git",
        "rm -rf @D@/.git",
        "rm -rf ./.git",
        "rm -rf build .",
        "rm -rf build @D@",
        "ls && rm -rf .",
        "ls; rm -rf $PWD",
        "rm -v -rf .",
    ],
)
def test_recursive_rm_to_the_root_refused(guard, repo, command):
    r = guard(subagent(command, cwd=repo))
    assert r is not None and r.startswith(START_ROOT), command
    assert "scratchpad" in r


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf .. ",
        "rm -rf ../repo",
        "rm -rf $PWD/..",
    ],
)
def test_rm_from_a_subfolder_refused(guard, repo, command):
    # from repo/subdir: `..` is the root; `../repo` does not exist but
    # `../../repo` does -- only `..` and `$PWD/..` target the root.
    r = guard(subagent(command, cwd=repo / "subdir"))
    if command == "rm -rf ../repo":
        assert r is None
    else:
        assert r.startswith(START_ROOT)


def test_rm_ancestor_from_a_subfolder(guard, repo):
    assert guard(subagent("rm -rf ../..", cwd=repo / "subdir")).startswith(START_ROOT)
    assert guard(subagent("rm -rf ../../..", cwd=repo / "subdir" / "deep")).startswith(START_ROOT)


@pytest.mark.parametrize("command", ["rm -rf ..", "rm -rf ../", "rm -rf @D@"])
def test_rm_root_in_a_worktree(guard, worktree, command):
    cwd = worktree / "subdir" if command.startswith("rm -rf ..") else worktree
    assert guard(subagent(command, cwd=cwd)).startswith(START_ROOT)


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf build",
        "rm -rf ./build",
        "rm -rf subdir",
        "rm -rf subdir/deep",
        "rm -rf @D@/build",
        "rm -rf @D@/subdir",
        "rm -rf /tmp/xyz",
        "rm -rf @S@/fresh",
        "rm -rf @H@/fresh",
        "rm -f file",
        "rm file",
        "rm -f .",
        "rm -d empty",
        "rm -rf build tmp cache",
        "rm -rf $PWD/build",
        "rm -rf ${PWD}/build",
        "rm -rf $(pwd)/build",
    ],
)
def test_rm_outside_root_or_non_recursive_passes(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None, command


def test_non_recursive_rm_on_the_root_passes(guard, repo):
    # `rm .` without -r fails by itself: not a hit.
    assert guard(subagent("rm .", cwd=repo)) is None


@pytest.mark.parametrize(
    "command",
    [
        "cd @D@ && rm -rf .",
        "cd @D@ && rm -rf $PWD",
        "cd subdir && rm -rf ..",
        "cd @D@/subdir && rm -rf ..",
        "cd .. && rm -rf repo",
    ],
)
def test_cd_then_rm_resolved_from_the_cd(guard, repo_shm, scratch, command):
    # The `cd D &&` gives the resolution base; cwd may be elsewhere. Repo outside /tmp.
    cwd = scratch if command.startswith("cd @D@ ") else repo_shm
    command = command.replace("@D@", str(repo_shm))
    r = guard(subagent(command, cwd=cwd), env={"TMPDIR": None})
    assert r is not None and r.startswith(START_ROOT), command


def test_cd_to_a_fresh_folder_makes_the_dot_harmless(guard, repo, scratch):
    # cwd is the root, but `cd @S@ &&`: `.` designates the scratchpad.
    assert guard(subagent("cd @S@ && rm -rf .", cwd=repo)) is None
    assert guard(subagent("cd @S@ && rm -rf fresh", cwd=repo)) is None


# ---------------------------------------------------------------- R-ROOT (b): script outside repo

INTERPRETERS = [
    "python3",
    "python",
    "python3.12",
    "bash",
    "sh",
    "zsh",
    "node",
    "perl",
    "ruby",
    "uv run python3",
]


@pytest.mark.parametrize("interpreter", INTERPRETERS)
def test_script_outside_repo_with_root_as_argument_refused(guard, repo, interpreter):
    r = guard(subagent(f"{interpreter} @S@/s.x .", cwd=repo))
    assert r is not None and r.startswith(START_ROOT), interpreter
    assert "scratchpad" in r


@pytest.mark.parametrize(
    "arg",
    [
        ".",
        "./",
        "..",
        "@D@",
        "@D@/",
        '"@D@"',
        "@D@/subdir/..",
        "~",
        "~/",
        "$PWD",
        "${PWD}",
        '"$PWD"',
        "$(pwd)",
        "`pwd`",
        "$HOME",
        "${HOME}",
        '"$HOME"',
        "@H@",
        "@T@",
        "$(git rev-parse --show-toplevel)",
        "--flag .",
        "other .",
        "x @D@",
    ],
)
def test_script_outside_repo_all_argument_forms(guard, repo, arg):
    r = guard(subagent(f"python3 @S@/s.py {arg}", cwd=repo))
    assert r is not None and r.startswith(START_ROOT), arg


def test_script_outside_repo_ancestor_argument_from_a_subfolder(guard, repo):
    r = guard(subagent("python3 @S@/s.py ..", cwd=repo / "subdir"))
    assert r.startswith(START_ROOT)


@pytest.mark.parametrize(
    "command",
    [
        "@S@/s.sh .",
        "@S@/s.sh $PWD",
        "@H@/s.sh .",
        "@H@/projets/s.sh ~",
        "/tmp/s.sh .",
        "/tmp/s.sh $PWD",
        "@H@/.localx/o .",
        "/usrx/o .",
    ],
)
def test_direct_execution_outside_repo_non_system_refused(guard, repo, command):
    r = guard(subagent(command, cwd=repo))
    assert r is not None and r.startswith(START_ROOT), command


@pytest.mark.parametrize(
    "command",
    [
        "python3 tools/x.py .",
        "python3 ./tools/x.py .",
        "python3 @D@/tools/x.py .",
        "python3 @D@/tools/x.py $PWD",
        "bash @D@/s.sh ..",
        "python3 -m pytest .",
        "python3 -m pytest tests",
        "ls $PWD",
        "ls .",
        "git -C $PWD status",
        "git -C . status",
        "grep -r x .",
        "cat $HOME/x",
        "python3 @S@/s.py @S@/fresh",
        "python3 @S@/s.py subdir",
        "python3 @S@/s.py ./subdir",
        "python3 @S@/s.py @D@/subdir",
        "python3 @S@/s.py $PWD/subdir",
        "python3 @S@/s.py $HOME/fresh",
        "python3 /tmp/s.py /tmp/fresh",
        "bash @S@/s.sh x.txt",
        "uv run python3 @S@/s.py @S@/fresh",
        "node @S@/s.js",
        "python3 @S@/s.py",
    ],
)
def test_r_root_does_not_refuse(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None, command


@pytest.mark.parametrize(
    "command",
    [
        "cd @D@ && python3 @S@/s.py .",
        "cd @D@ && python3 @S@/s.py $PWD",
        "cd @D@/subdir && python3 @S@/s.py ..",
        "cd @D@ && bash @S@/s.sh .",
    ],
)
def test_cd_then_script_resolved_from_the_cd(guard, repo_shm, scratch, command):
    command = command.replace("@D@", str(repo_shm))
    r = guard(subagent(command, cwd=scratch), env={"TMPDIR": None})
    assert r is not None and r.startswith(START_ROOT), command


def test_cd_to_a_fresh_folder_harmless_script(guard, repo, scratch):
    assert guard(subagent("cd @S@ && python3 @S@/s.py .", cwd=repo)) is None


# ---- amendment: system executables excluded from (b)


@pytest.mark.parametrize(
    "command",
    [
        "/usr/bin/git -C . status",
        "/usr/bin/git -C $PWD status",
        "/usr/bin/env python3 -m x .",
        "/usr/bin/env python3 -m x $PWD",
        "/usr/local/bin/tool .",
        "/usr/lib/x/tool .",
        "/bin/ls .",
        "/bin/ls $PWD",
        "/sbin/tool .",
        "/opt/x/bin/tool .",
        "/opt/tool $PWD",
        "~/.local/bin/tool .",
        "$HOME/.local/bin/tool .",
        "@H@/.local/bin/tool .",
        "~/.cargo/bin/tool .",
        "$HOME/.cargo/bin/tool $PWD",
        "@H@/.cargo/bin/cargo .",
        "ls && /usr/bin/git -C . status",
    ],
)
def test_system_executable_never_refused(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None, command


@pytest.mark.parametrize(
    "command",
    [
        "python3 @S@/s.py .",
        "@S@/x.sh .",
        "@H@/x.sh .",
        "/tmp/x.sh .",
        "~/x.sh .",
        "/usr/bin/python3 /tmp/s.py $PWD",
        "/usr/bin/env python3 /tmp/s.py $PWD",
    ],
)
def test_script_elsewhere_stays_refused_despite_the_amendment(guard, repo, command):
    assert guard(subagent(command, cwd=repo)).startswith(START_ROOT)


# ---- command illisible


@pytest.mark.parametrize(
    "command", ['rm -rf . "abc', "rm -rf $PWD 'abc", 'python3 @S@/s.py . "abc']
)
def test_unreadable_r_root_does_not_refuse(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None


@pytest.mark.parametrize(
    "command",
    ['sleep 600 && echo "abc', "tail -f x 'abc", 'pytest -q "abc'],
)
def test_unreadable_words_before_the_quote_analysed(guard, repo, command):
    r = guard(subagent(command, cwd=repo))
    assert r is not None and r.startswith((START_WAIT, START_SUITE))


def test_unreadable_subagent_words_before_the_quote(guard, repo):
    r = guard(subagent('cargo mutants "abc', "general-purpose", repo))
    assert r.startswith(START_MUTATION)


# ---------------------------------------------------------------- invariant: never blocking


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"{",
        b"null",
        b"[]",
        b'"text"',
        b"42",
        b"\xff\xfe\x00",
        b'{"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "\xff\xfe"}}',
        {},
        {"agent_id": "a"},
        {"agent_id": "a", "tool_name": "Bash"},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": None},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": "sleep 600"},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": ["sleep 600"]},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": None}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": 42}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": ["sleep 600"]}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": {"a": 1}}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "pytest"}, "cwd": 7},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "pytest"}, "cwd": None},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "pytest"}, "cwd": ["x"]},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "pytest"}, "cwd": ""},
        {"agent_id": "a", "tool_name": 7, "tool_input": {"command": "sleep 600"}},
        {"agent_id": 7, "tool_name": "Bash", "tool_input": {"command": "sleep 600"}},
        {
            "agent_id": "a",
            "agent_type": 5,
            "tool_name": "Bash",
            "tool_input": {"command": "cargo mutants"},
        },
        {
            "agent_id": "a",
            "agent_type": None,
            "tool_name": "Bash",
            "tool_input": {"command": "cargo mutants"},
        },
        {"agent_id": ["x"], "tool_name": "Bash", "tool_input": {"command": "x" * 200_000}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": 'echo "abc'}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "echo 'abc"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "bash -c 'abc"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "cat <<EOF\nabc"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "bash <<"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "rm -rf"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "python3"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "\x00"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "$("}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "cd"}},
    ],
)
def test_never_blocking(guard, data):
    # The invariant assertions are in the `guard` rig (code 0, empty stderr,
    # empty output or well-formed refusal); no input here deserves a refusal.
    assert guard(data) is None


def test_missing_cwd_in_a_repo_never_blocking(guard, repo):
    for c in ("sleep 600", "rm -rf .", "pytest -q"):
        guard(subagent(c, cwd=repo / "inexistant" / "deep"))  # invariant seul


def test_cwd_that_is_a_file_never_blocking(guard, repo):
    guard(subagent("sleep 600", cwd=repo / ".githooks" / "atelier-tests.py"))


@pytest.mark.parametrize("variable", ["HOME", "PATH"])
def test_impoverished_environment_never_blocking(guard, repo, variable):
    guard(subagent("rm -rf ~", cwd=repo), env={variable: None})
    guard(subagent("rm -rf $HOME", cwd=repo), env={variable: ""})


def test_max_length_beyond_it_no_analysis(guard, repo):
    c = "sleep 600 && echo " + "a" * (MAX_LENGTH + 10)
    assert len(c) > MAX_LENGTH
    assert guard(subagent(c, cwd=repo)) is None


def test_max_length_at_the_limit_analysed(guard, repo):
    base = "sleep 600 && echo "
    c = base + "a" * (MAX_LENGTH - len(base))
    assert len(c) == MAX_LENGTH
    assert guard(subagent(c, cwd=repo)).startswith(START_WAIT)


def test_max_length_unclosed_quote_never_blocking(guard, repo):
    guard(subagent('echo "' + "a" * (MAX_LENGTH + 10), cwd=repo))
    guard(subagent("echo '" + "a" * (MAX_LENGTH - 100), cwd=repo))


# ------------------------------------------------- regressions of the Guard lot
# Source: "Findings" table of the register (A/F5, F1 to F7).


@pytest.mark.parametrize(
    "command",
    [
        "python3 -W ignore @S@/s.py .",
        "python3 -X dev @S@/s.py $PWD",
        "bash -o pipefail @S@/s.sh .",
        "python3 -B @S@/s.py .",
    ],
)
def test_f5_option_with_value_before_the_script_refused(guard, repo, command):
    r = guard(subagent(command, cwd=repo))
    assert r is not None and r.startswith(START_ROOT), command


@pytest.mark.parametrize(
    "command",
    ["python3 -c 'x' .", "python3 -m pytest .", "python3 -mfoo ."],
)
def test_f5_without_script_does_not_refuse(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None, command


@pytest.mark.parametrize(
    ("command", "start"),
    [
        ("timeout -s KILL 10 pytest", START_SUITE),
        ("timeout -k 5 10 sleep 60", START_WAIT),
        ("sudo -u root rm -rf .", START_ROOT),
        ("env -u X pytest", START_SUITE),
    ],
)
def test_f3_prefix_option_value_not_taken_for_the_command(guard, repo, command, start):
    r = guard(subagent(command, cwd=repo))
    assert r is not None and r.startswith(start), command


@pytest.mark.parametrize("suite", ["123", "abc", "", ""])
def test_f2_word_with_private_marker_stays_refused(guard, repo, suite):
    r = guard(subagent(f"{suite} && sleep 60", cwd=repo))
    assert r is not None and r.startswith(START_WAIT), suite


def test_f2_excessively_nested_heredocs_never_blocking(guard, repo):
    n = 1500
    ouverture = "".join(f"bash <<E{i}\n" for i in range(n))
    fermeture = "".join(f"E{i}\n" for i in reversed(range(n)))
    imbrique = ouverture + fermeture
    assert guard(subagent(imbrique, cwd=repo)) is None
    r = guard(subagent("sleep 60\n" + imbrique, cwd=repo))
    assert r is not None and r.startswith(START_WAIT)


def test_f1_thousands_of_cd_exit_0_without_output_under_the_bound(guard, repo):
    # Contract: the alarm holds the deadline (4 s, under the hook's 5 s). Beyond it, everything passes:
    # exit 0, nothing on stdout or stderr (`guard` requires it). Wide margin for load.
    c = "cd sub; " * 2000 + "sleep 60"
    start = time.monotonic()
    guard(subagent(c, cwd=repo))  # refus ou non : seul compte l'invariant, verifie dedans
    duration = time.monotonic() - start
    assert duration < 15, duration


def test_f1_many_cd_there_is_no_longer_a_cap(guard, repo):
    # No more cap on `cd`: 100 levels follow each other, the base stays known.
    cds = "cd sub; " * 100
    r = guard(subagent(cds + "rm -rf $HOME", cwd=repo))
    assert r is not None and r.startswith(START_ROOT)
    r = guard(subagent(cds + "sleep 60", cwd=repo))
    assert r is not None and r.startswith(START_WAIT)


@pytest.mark.parametrize(
    "command",
    [
        ".venv/bin/python -m pytest -q",
        "/usr/bin/python3 -m pytest -q",
        ".venv/bin/pytest -q",
        "uv run --with x pytest",
    ],
)
def test_f4_launcher_by_path_or_long_option_is_a_bare_suite(guard, repo, command):
    r = guard(subagent(command, cwd=repo))
    assert r is not None and r.startswith(START_SUITE), command


@pytest.mark.parametrize(
    "command",
    [
        "case x in x) sleep 60;; esac",
        "f() { sleep 60; }; f",
        "cat < <(sleep 60)",
    ],
)
def test_f6_closing_parenthesis_does_not_mute(guard, repo, command):
    r = guard(subagent(command, cwd=repo))
    assert r is not None and r.startswith(START_WAIT), command


@pytest.mark.parametrize(
    "command",
    [
        "echo $(( 1 << 2 ))\nsleep 60",
        "x=$((1<<2))\nsleep 60",
        "echo '$((' ; sleep 60; echo '))'",
    ],
)
def test_f7_arithmetic_not_taken_for_a_heredoc(guard, repo, command):
    r = guard(subagent(command, cwd=repo))
    assert r is not None and r.startswith(START_WAIT), command


def test_f6_substituted_redirection_target_does_not_open_a_command(guard, repo):
    assert guard(subagent("echo x > $(echo f) pytest -q", cwd=repo)) is None


# ---------------------------------------------------------------- adversarial pass 1
# Contract: register atelier-claude-lot2-garde.md, "Decision of the person
# (2026-11-06)" and "Residues after the fixes of pass 1".


def _refus_racine(r, command):
    assert r is not None and r.startswith(START_ROOT), command


def _hors_tmp(tmp_path):
    """Skips the test if its temporary folder is not under `/tmp`."""
    if not str(tmp_path.resolve()).startswith("/tmp/"):
        pytest.skip("the test assumes a temporary folder under /tmp")


# ---- PA1-1: options that launch nothing


@pytest.mark.parametrize(
    "command",
    [
        "cargo test --no-run --message-format=json",
        "cargo test --no-run --message-format=json | jq -r .executable",
        "pytest --collect-only -q",
        "pytest --collect-only -q | tail -5",
        "pytest --collect-only -q > f",
        "pytest --co",
        "pytest --version",
        "pytest --help",
        "pytest -h",
        "pytest --fixtures",
        "pytest --markers",
        "cargo test --help",
        "cargo test -- --list",
        "go test -c",
        "npx jest --version",
        "npx jest --listTests",
        "uv run pytest --collect-only -q",
    ],
)
def test_pa1_1_option_that_launches_nothing_passes(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None, command


@pytest.mark.parametrize(
    "command",
    [
        "pytest --collect-only -q; pytest -q",
        "cargo test --no-run && cargo test",
        "pytest --version && pytest",
        "pytest -q",
        "cargo test",
    ],
)
def test_pa1_1_the_bare_suite_stays_refused(guard, repo, command):
    assert guard(subagent(command, cwd=repo)).startswith(START_SUITE), command


# ---- PA1-2: P1 judged on the folder of each command


@pytest.mark.parametrize(
    "command",
    [
        "cd @S@ && pytest -q",
        "cd @S@ && pytest -q 2>&1 | tail -5",
        "cd @S@ && cargo test",
        'cd "$X" && pytest -q',
    ],
)
def test_pa1_2_p1_does_not_apply_outside_an_atelier_repo(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None, command


@pytest.mark.parametrize(
    ("command", "start", "agent"),
    [
        ("cd @REPO@ && pytest -q", START_SUITE, "general-purpose"),
        ("cd @REPO@ && pytest -q 2>&1 | tail -5", START_SUITE, "general-purpose"),
        ("cd @REPO@ && sleep 60", START_WAIT, "general-purpose"),
        ("cd @REPO@ && until [ -f x ]; do sleep 5; done", START_WAIT, "general-purpose"),
        ("cd @REPO@ && tail -f l", START_WAIT, "general-purpose"),
        ("cd @REPO@ && uv run mutmut run", START_MUTATION, "general-purpose"),
        ("cd @REPO@/subdir && sleep 60", START_WAIT, "general-purpose"),
    ],
)
def test_pa1_2_p1_applies_to_the_repo_targeted_by_cd(guard, repo_shm, home, command, start, agent):
    c = command.replace("@REPO@", str(repo_shm))
    r = guard(subagent(c, agent_type=agent, cwd=home), env={"TMPDIR": None})
    assert r is not None and r.startswith(start), c


def test_pa1_2_cd_then_back_outside_repo_bare_suite_no_longer_applies(guard, repo, scratch):
    assert guard(subagent("cd subdir && cd @S@ && pytest -q", cwd=repo)) is None


def test_pa1_2_cd_then_back_outside_repo_the_wait_stays_refused(guard, repo, scratch):
    # PA2-2: the wait is judged on the starting folder OR that of the `cd`.
    r = guard(subagent("cd subdir && cd @S@ && sleep 60", cwd=repo))
    assert r is not None and r.startswith(START_WAIT)


# ---- PA1-3: the body of `"$(cat <<'EOF' ... EOF\n)"` is not a command


@pytest.mark.parametrize(
    "body",
    [
        'fix: recognises "a; sleep 60; b"',
        'the rule "uv sync && pytest -q"',
        'quotes "x | tail -f log"',
        'screen 27"\nsleep 60\npytest -q',
        "line\nsleep 60\nsuite",
    ],
)
def test_pa1_3_message_body_is_not_a_command(guard, repo, body):
    c = f"git commit -m \"$(cat <<'EOF'\n{body}\nEOF\n)\""
    assert guard(subagent(c, cwd=repo)) is None, c


def test_pa1_3_command_after_the_message_is_still_analysed(guard, repo):
    c = 'git commit -m "$(cat <<\'EOF\'\nfix "a"\nEOF\n)" && sleep 60'
    assert guard(subagent(c, cwd=repo)).startswith(START_WAIT)


# ---- PA1-4: an empty string is not a target


@pytest.mark.parametrize(
    "command",
    [
        'python3 @S@/s.py ""',
        "python3 @S@/s.py --name ''",
        'bash @S@/s.sh ""',
        'rm -rf ""',
    ],
)
def test_pa1_4_empty_string_is_not_a_target(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None, command


def test_pa1_4_empty_string_does_not_mask_a_real_target(guard, repo):
    _refus_racine(guard(subagent('rm -rf "" .', cwd=repo)), "rm -rf '' .")
    _refus_racine(guard(subagent('python3 @S@/s.py "" .', cwd=repo)), "script '' .")


# ---- PA1-5: an executable from a `bin` folder is not a repro script


@pytest.mark.parametrize(
    "command",
    [
        "@S@/v/bin/pip install -e .",
        "@S@/v/bin/ruff check .",
        "@H@/.virtualenvs/p/bin/pip install -e .",
        "@H@/go/bin/golangci-lint run .",
        "@H@/.bun/bin/bun test .",
        "/snap/bin/x .",
        "/nix/store/abc-x/bin/x .",
        "@S@/rig/bin/wipe.sh .",
    ],
)
def test_pa1_5_executable_of_a_bin_folder_passes(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None, command


def test_pa1_5_outgoing_link_venv_and_target_pass(guard, repo, scratch):
    (scratch / "venvx" / "bin").mkdir(parents=True)
    (scratch / "targetx" / "debug").mkdir(parents=True)
    (repo / ".venv").symlink_to(scratch / "venvx")
    (repo / "target").symlink_to(scratch / "targetx")
    for c in (".venv/bin/ruff check .", "./target/debug/app .", "target/debug/app $PWD"):
        assert guard(subagent(c, cwd=repo)) is None, c


def test_pa1_5_script_by_interpreter_judged_on_the_real_path(guard, repo, scratch):
    (repo / "scratchpad").symlink_to(scratch)
    for c in (
        "python3 scratchpad/x.py $PWD",
        "bash scratchpad/s.sh .",
        "python3 ./scratchpad/x.py .",
    ):
        _refus_racine(guard(subagent(c, cwd=repo)), c)


def test_pa1_5_script_by_interpreter_in_the_real_repo_passes(guard, repo):
    (repo / "scratchpad").mkdir()
    assert guard(subagent("python3 scratchpad/x.py $PWD", cwd=repo)) is None


def test_pa1_5_script_outside_repo_outside_bin_stays_refused(guard, repo):
    for c in ("@S@/rig/wipe.sh .", "python3 @S@/rig/bin/s.py ."):
        _refus_racine(guard(subagent(c, cwd=repo)), c)


# ---- PA1-6: `pushd` like `cd`, `popd` makes the base unknown


@pytest.mark.parametrize(
    "command",
    [
        "pushd @S@ && rm -rf . ; popd",
        "pushd @S@ >/dev/null && python3 @S@/s.py . ; popd",
    ],
)
def test_pa1_6_pushd_outside_repo_makes_the_dot_harmless(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None, command


@pytest.mark.parametrize(
    "command",
    [
        "pushd @REPO@ && rm -rf . ; popd",
        "pushd @REPO@; python3 @S@/s.py .; popd",
    ],
)
def test_pa1_6_pushd_to_the_repo_refused(guard, repo_shm, scratch, command):
    c = command.replace("@REPO@", str(repo_shm))
    _refus_racine(guard(subagent(c, cwd=scratch), env={"TMPDIR": None}), c)


@pytest.mark.parametrize(
    "command",
    ["pushd; rm -rf .", "pushd @REPO@; popd; rm -rf .", "popd; rm -rf ."],
)
def test_pa1_6_untracked_stack_unknown_base_passes(guard, repo_shm, command):
    c = command.replace("@REPO@", str(repo_shm))
    assert guard(subagent(c, cwd=repo_shm), env={"TMPDIR": None}) is None, c


# ---- PA1-7: the root targeted by `cd` is ignored under the temporary folder


@pytest.mark.parametrize(
    "command",
    [
        "cd @S@/fixture && python3 @S@/s.py .",
        "cd @S@/fixture && rm -rf .git",
        "cd @S@/fixture && rm -rf .",
        "pushd @S@/fixture && rm -rf . ; popd",
    ],
)
def test_pa1_7_throwaway_rig_under_tmp_passes(guard, repo, scratch, tmp_path, command):
    _hors_tmp(tmp_path)
    (scratch / "fixture" / ".git").mkdir(parents=True)
    assert guard(subagent(command, cwd=repo)) is None, command


def test_pa1_7_real_repo_under_tmp_targeted_by_cd_passes(guard, repo, scratch, tmp_path):
    _hors_tmp(tmp_path)
    assert guard(subagent("cd @D@ && rm -rf .", cwd=scratch)) is None


def test_pa1_7_tmpdir_is_also_ignored(guard, repo_shm, scratch):
    # The temporary folder is `/tmp` or `$TMPDIR`: a repo under `$TMPDIR` passes likewise.
    c = f"cd {repo_shm} && rm -rf ."
    assert guard(subagent(c, cwd=scratch), env={"TMPDIR": "/dev/shm"}) is None


# ---- PA1-8: the alarm bounds the analysis


@pytest.mark.parametrize(
    "command",
    [
        "cd a;" * 64 + "rm -r b;" * 24000,
        "cd a;" * 64 + "/a .;" * 39000,
        "! " * 99995,
        "a= " * 66663,
    ],
    ids=["cd-rm", "cd-script", "points-exclamation", "affectations"],
)
def test_pa1_8_heavy_input_decides_or_gives_up_under_6_s(guard, repo, command):
    # The alarm bounds the time, not the outcome: either the analysis ends before it and
    # the guard refuses the `sleep 60` for the right reason, or the alarm fires and the
    # guard exits 0 silently. Which one depends on the machine: `affectations` takes
    # ~4.9 s unbounded here, under 4 s on the CI runner. Without the alarm, the other
    # three take 10 to 25 s: the duration bound is what pins the alarm.
    assert len(command) <= MAX_LENGTH
    start = time.monotonic()
    r = guard(subagent(command + " sleep 60", cwd=repo))  # rc 0, empty stderr: in `guard`
    duration = time.monotonic() - start
    assert r is None or r.startswith(START_WAIT), r
    assert duration < 6, duration


# ---- tracked variables


@pytest.mark.parametrize(
    "command",
    [
        'S=@S@; python3 $S/x.py "$PWD"',
        'S=@S@; python3 ${S}/x.py "$PWD"',
        'R=$PWD; python3 @S@/s.py "$R"',
        "R=$PWD; python3 @S@/s.py $R",
        "D=$PWD; rm -rf $D",
        'D=$PWD; rm -rf "$D"',
        "D=$PWD; rm -rf ${D}",
        "A=$PWD; B=$A; rm -rf $B",
        "D=$PWD && rm -rf $D",
    ],
)
def test_variable_that_equals_the_root_refused(guard, repo, command):
    _refus_racine(guard(subagent(command, cwd=repo)), command)


@pytest.mark.parametrize(
    "command",
    [
        "D=@S@/fresh; rm -rf $D",
        'S=@S@; python3 $S/x.py "$S/fresh"',
        "R=$HOME/fresh; rm -rf $R",
        'rm -rf "$EMPTY"',
        "rm -rf $UNKNOWN",
        "D=$PWD; ls $D",
        "D=$PWD; rm $D",
        "D=subdir; rm -rf $D",
    ],
)
def test_variable_outside_root_does_not_refuse(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None, command


def test_variable_exponential_growth_bounded(guard, repo):
    c = (
        "A=xxxxxxxxxx; "
        + "".join(
            f"{b}=${a}${a}; "
            for a, b in zip("ABCDEFGHIJKLMNOPQRSTUVWXY", "BCDEFGHIJKLMNOPQRSTUVWXYZ")
        )
        + "sleep 60"
    )
    start = time.monotonic()
    r = guard(subagent(c, cwd=repo))
    assert time.monotonic() - start < 6
    assert r is not None and r.startswith(START_WAIT)


# ---- COMPUTED: forms that are worth the root


@pytest.mark.parametrize(
    "command",
    [
        'rm -rf "$(pwd)"',
        'rm -rf "$(pwd -P)"',
        "rm -rf $(pwd -P)",
        "rm -rf $(pwd -L)",
        'rm -rf "$(realpath .)"',
        'rm -rf "$(git rev-parse --show-toplevel 2>/dev/null)"',
        'rm -rf "$(git rev-parse --show-toplevel)"',
        "rm -rf `pwd -P`",
        'python3 @S@/s.py "$(pwd -P)"',
        'python3 @S@/s.py "$(realpath .)"',
        'python3 @S@/s.py "$(git rev-parse --show-toplevel 2>/dev/null)"',
    ],
)
def test_computed_worth_the_root_refused(guard, repo, command):
    _refus_racine(guard(subagent(command, cwd=repo)), command)


def test_computed_from_a_subfolder_targets_the_root_for_toplevel(guard, repo):
    c = 'rm -rf "$(git rev-parse --show-toplevel)"'
    _refus_racine(guard(subagent(c, cwd=repo / "subdir")), c)


@pytest.mark.parametrize(
    "command",
    [
        'python3 @S@/s.py "$(realpath @S@/fresh)"',
        'rm -rf "$(realpath @S@/fresh)"',
    ],
)
def test_computed_from_another_folder_does_not_refuse(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None, command


# ---- PA2-1: an `a=b` argument is not an assignment


@pytest.mark.parametrize(
    "command",
    [
        'echo "PWD=$PWD HOME=$HOME"; python3 @S@/s.py "$PWD"',
        'echo "PWD=$PWD"; rm -rf "$PWD"',
        'R=$PWD; echo "R=$R (root)"; python3 @S@/s.py "$R"',
        "if true; then R=$PWD; fi; rm -rf $R",
        "export R=$PWD; rm -rf $R",
        "declare -r R=$PWD; rm -rf $R",
    ],
)
def test_pa2_1_a_equals_b_argument_does_not_erase_the_tracking(guard, repo, command):
    r = guard(subagent(command, cwd=repo))
    assert r is not None and r.startswith(START_ROOT), command


def test_pa2_1_a_equals_b_argument_assigns_nothing(guard, repo):
    assert guard(subagent('echo D=.; rm -rf "$D"', cwd=repo)) is None


# ---- PA2-2: wait and mutations judged on the start OR the `cd`


@pytest.mark.parametrize(
    ("command", "start"),
    [
        ("cd @S@ && until [ -f verdict ]; do sleep 5; done", START_WAIT),
        ("cd @S@ && tail -f out.log", START_WAIT),
        ("cd @S@ && uv run mutmut run", START_MUTATION),
        ("cd @S@ && sleep 40", START_WAIT),
    ],
)
def test_pa2_2_subagent_cd_rig_wait_and_mutation_refused(guard, repo, scratch, command, start):
    r = guard(subagent(command, "general-purpose", repo))
    assert r is not None and r.startswith(start), command


def test_pa2_2_testeur_cd_rig_bare_suite_passes(guard, repo, scratch):
    assert guard(subagent("cd @S@ && pytest -q", "testeur", repo)) is None


# ---- PA2-3: `-c` does not lift the unittest refusal


def test_pa2_3_unittest_c_is_a_bare_suite(guard, repo):
    r = guard(subagent("python3 -m unittest -c", cwd=repo))
    assert r is not None and r.startswith(START_SUITE)


def test_pa2_3_go_test_c_passes(guard, repo):
    assert guard(subagent("go test -c", cwd=repo)) is None


# ---- PA2-4: ~/.local/bin and ~/.cargo/bin under an interpreter


@pytest.mark.parametrize(
    "command",
    [
        "python3 ~/.local/bin/tool .",
        "bash ~/.local/bin/tool .",
        "python3 ~/.cargo/bin/tool .",
    ],
)
def test_pa2_4_interpreter_on_user_bin_passes(guard, repo, command):
    assert guard(subagent(command, cwd=repo)) is None, command


def test_pa2_4_interpreter_on_tmp_script_stays_refused(guard, repo):
    r = guard(subagent("python3 /tmp/x/s.py .", cwd=repo))
    assert r is not None and r.startswith(START_ROOT)


# ---------------------------------------------------------------- [D4] modes of atelier-tests.py
# The guard does not know the modes of atelier-tests.py: a run of it is never a
# bare suite, whether it spells the mode `complet` (former) or `full` (D3), and
# whichever option spelling it uses (`--liste`/`--list`, `--depuis`/`--since`).


@pytest.mark.parametrize(
    "command",
    [
        "python3 .githooks/atelier-tests.py complet",
        "python3 .githooks/atelier-tests.py full",
        "python3 .githooks/atelier-tests.py delta",
        "python3 .githooks/atelier-tests.py full --suite api",
        "python3 .githooks/atelier-tests.py complet --suite api",
        "python3 .githooks/atelier-tests.py delta --liste",
        "python3 .githooks/atelier-tests.py delta --list",
        "python3 .githooks/atelier-tests.py delta --depuis HEAD~1",
        "python3 .githooks/atelier-tests.py delta --since HEAD~1",
        "python3 .githooks/atelier-tests.py full -- -k foo",
        "python3 .githooks/atelier-tests.py complet -- -k foo",
        "python3 .githooks/atelier-tests.py full 2>&1 | tail -5",
        "uv run python .githooks/atelier-tests.py full",
        ".githooks/atelier-tests.py full",
        "python3 .githooks/atelier-tests.py full && echo done",
        "cd @D@ && python3 .githooks/atelier-tests.py complet",
    ],
)
@pytest.mark.parametrize("agent_type", ["general-purpose", "testeur", "atelier:testeur"])
def test_d4_atelier_tests_full_and_complet_are_not_a_bare_suite(guard, repo, command, agent_type):
    assert guard(subagent(command, agent_type, repo)) is None, command


@pytest.mark.parametrize(
    "command",
    [
        "pytest -q; python3 .githooks/atelier-tests.py full",
        "python3 .githooks/atelier-tests.py full; pytest -q",
        "python3 .githooks/atelier-tests.py complet && cargo test",
    ],
)
def test_d4_bare_suite_next_to_a_full_run_stays_refused(guard, repo, command):
    assert guard(subagent(command, cwd=repo)).startswith(START_SUITE), command


# ---------------------------------------------------------------- refusal messages (English)


def test_suite_refusal_points_to_the_delta_runner(guard, repo):
    reason = guard(subagent("pytest -q", cwd=repo))
    assert reason.startswith(START_SUITE)
    assert "`.githooks/atelier-tests.py delta -- <filter>`" in reason, reason


@pytest.mark.parametrize(
    "command, agent_type",
    [
        ("sleep 600", "general-purpose"),
        ("cargo mutants", "testeur"),
        ("pytest -q", "general-purpose"),
        ("rm -rf .", "general-purpose"),
    ],
)
def test_refusal_messages_are_english(guard, repo, command, agent_type):
    reason = guard(subagent(command, agent_type, repo))
    assert reason.startswith("Atelier guard: "), reason
    assert "Garde atelier" not in reason


# ---- Read-only whitelist (PA1-1) and normalised tool names (PA1-3)

READ_ONLY_MUTATION_COMMANDS = [
    "mutmut results",
    "mutmut show x__mutmut_3",
    "mutmut html",
    "mutmut junitxml",
    "mutmut --help",
    "mutmut --version",
    "uv run mutmut results",
    "cargo mutants --list",
    "cargo mutants --list-files",
    "cargo mutants --version",
    "cargo mutants --help",
    "npx stryker --version",
]

SWEEPING_MUTATION_COMMANDS = [
    "mutmut",
    "mutmut run",
    "mutmut apply x__mutmut_1",
    "mutmut browse",
    "python -m mutmut run",
    "python3 -m mutmut run",
    "uv run python -m mutmut run",
    ".venv/bin/mutmut run",
    "@D@/.venv/bin/mutmut run",
    "cargo +nightly mutants",
    "cargo mutants",
    "npx stryker run",
    "stryker run",
]


@pytest.mark.parametrize("agent_type", ["general-purpose", "implementer"])
@pytest.mark.parametrize("command", READ_ONLY_MUTATION_COMMANDS)
def test_pa1_1_read_only_mutation_inspection_not_refused(guard, repo, agent_type, command):
    assert guard(subagent(command, agent_type, repo)) is None


@pytest.mark.parametrize("agent_type", ["general-purpose", "implementer"])
@pytest.mark.parametrize("command", SWEEPING_MUTATION_COMMANDS)
def test_pa1_1_pa1_3_sweeping_or_writing_forms_refused(guard, repo, agent_type, command):
    r = guard(subagent(command, agent_type, repo))
    assert r is not None and r.startswith(START_MUTATION), command


WRAPPED_FORMS_NOT_REFUSED = [
    "uvx mutmut run",
    "uv tool run mutmut run",
    "pipx run mutmut run",
]


@pytest.mark.parametrize("agent_type", ["general-purpose", "implementer"])
@pytest.mark.parametrize("command", WRAPPED_FORMS_NOT_REFUSED)
def test_pa1_3_wrapped_forms_not_refused_accepted_residual(guard, repo, agent_type, command):
    # Accepted residual (decision 2026-12-08): the guard is a deterrent, it does
    # not peel uvx / uv tool run / pipx run. Changing this must be a conscious act.
    assert guard(subagent(command, agent_type, repo)) is None


FIRST_ARGUMENT_ALLOWED = [
    "mutmut -h",
    "mutmut tests-for-mutant x",
    "mutmut result-ids survived",
    "mutmut version",
    "cargo mutants -h",
    "stryker -h",
]

FIRST_ARGUMENT_REFUSED = [
    "cargo mutants -V",
    "cargo mutants -j2 --list",
    "cargo mutants -- --list",
    "cargo mutants -- -- --list",
    "cargo mutants --cargo-test-arg --list",
    "mutmut run --help",
    # Not read-only: runs the stats collection (pytest) and rewrites the pass state.
    "mutmut print-time-estimates",
    "stryker run --version",
]

NOT_MUTATION_TOOLS = [
    "uvx --with mutmut pytest",
    "uv tool run --from mutmut python -V",
    "uvx ruff check",
    "cargo +nightly build",
    "mutmut-report",
    "python -m mutmut_helper",
]


@pytest.mark.parametrize("agent_type", ["general-purpose", "implementer"])
@pytest.mark.parametrize("command", FIRST_ARGUMENT_ALLOWED)
def test_whitelist_first_argument_allowed(guard, repo, agent_type, command):
    assert guard(subagent(command, agent_type, repo)) is None


@pytest.mark.parametrize("agent_type", ["general-purpose", "implementer"])
@pytest.mark.parametrize("command", FIRST_ARGUMENT_REFUSED)
def test_whitelist_judged_on_first_argument_only(guard, repo, agent_type, command):
    r = guard(subagent(command, agent_type, repo))
    assert r is not None and r.startswith(START_MUTATION), command


@pytest.mark.parametrize("agent_type", ["general-purpose", "implementer"])
@pytest.mark.parametrize("command", NOT_MUTATION_TOOLS)
def test_non_mutation_commands_mentioning_mutmut_stay_allowed(guard, repo, agent_type, command):
    assert guard(subagent(command, agent_type, repo)) is None
