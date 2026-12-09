"""Characterisation of templates/atelier-tests.py: execution, verdict, log.

Contract: codes 0 green / 1 red / 2 manifest-usage; a short summary on standard
output; the raw output goes to .git/atelier/tests-<mode>.<pid>.log and is never dumped
outside CI (manifest invariant); in CI, dumped on failure. The « suites » are
`cat`s of fake outputs: nothing long runs.

The `project` fixture writes a manifest with the former French keys (`complet`,
`sortie`, `unites`…): an existing manifest stays valid. The English keys (D2) and
the conflicts between both spellings are covered at the end of the file.
"""

import json
import os
import re
import shutil
import subprocess
import sys

import pytest

MARK = "RAW_LINE_THAT_MUST_NOT_COME_UP"

PYTEST_GREEN = f"{MARK}\ntests/test_a.py ...\n3 passed in 0.01s\n"
PYTEST_RED = (
    f"{MARK}\n"
    "tests/test_a.py:4: AssertionError\n"
    "FAILED tests/test_a.py::test_one - assert 1 == 2\n"
    "1 failed, 2 passed in 0.02s\n"
)


@pytest.fixture
def script(root):
    return root / "templates" / "atelier-tests.py"


@pytest.fixture
def project(repo):
    """Repository with a manifest; `tests` merged over a pytest base."""

    def _project(tests=None, commands=None, files=None, manifest=None):
        conf = {
            "complet": "cat out.txt",
            "delta": "cat out.txt # {cibles}",
            "sortie": "pytest",
            "branche_principale": "main",
            "unites": {"src/": "tests/"},
            "ignorer": ["out.txt"],
        }
        conf.update(tests or {})
        m = manifest if manifest is not None else {"tests": conf, "commandes": commands or {}}
        f = {"out.txt": PYTEST_GREEN, "src/a.py": "a\n"}
        f.update(files or {})
        return repo(f, manifest=m)

    return _project


def nopid(text):
    """`text` with the pid of every run log written `<pid>` (B1: one log per run)."""
    return re.sub(r"\.\d+\.log\b", ".<pid>.log", text)


def run_logs(d, prefix):
    """The run logs `<prefix>.<pid>.log` of the throwaway repository, by name."""
    folder = d / ".git" / "atelier"
    pattern = re.compile(re.escape(prefix) + r"\.\d+\.log")
    return sorted(p for p in folder.glob("*.log") if pattern.fullmatch(p.name))


def shown_log(d, stdout):
    """The log named by the `  log: <path>` line of a single-block output."""
    paths = [lg[len("  log: ") :] for lg in stdout.splitlines() if lg.startswith("  log: ")]
    assert len(paths) == 1, stdout
    return d / paths[0]


def launch(script, cwd, *args, env=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(
        [sys.executable, str(script), *args],
        check=False,
        cwd=cwd,
        capture_output=True,
        text=True,
        env=e,
    )


# ---------------------------------------------------------------- usage and manifest


@pytest.mark.parametrize(
    "args",
    [[], ["delta", "complet"]],
)
def test_usage(script, project, args):
    r = launch(script, project(), *args)
    assert r.returncode == 2
    assert r.stderr == (
        "atelier-tests: usage: atelier-tests.py <delta|full|...> [--since REF | --only PATH...]"
        " [--list] [--suite NAME] [-- args]\n"
    )
    assert r.stdout == ""


def test_since_without_reference(script, project):
    r = launch(script, project(), "delta", "--depuis")
    assert r.returncode == 2
    assert r.stderr == "atelier-tests: --depuis expects a git reference\n"


def test_without_manifest(script, repo):
    d = repo()
    r = launch(script, d, "complet")
    assert r.returncode == 2
    assert r.stderr == (
        f"atelier-tests: no manifest ({d}/.claude/project.json) — project not bootstrapped, "
        "run /atelier-init.\n"
    )


def test_manifest_unreadable(script, repo):
    r = launch(script, repo(manifest="{not json"), "complet")
    assert r.returncode == 2
    assert r.stderr.startswith("atelier-tests: unreadable manifest — ")


def test_mode_unknown(script, project):
    r = launch(script, project(), "rapide")
    assert r.returncode == 2
    assert r.stderr == (
        "atelier-tests: mode 'rapide': neither tests.rapide nor a fallback command in the manifest.\n"
    )


def test_fallback_on_commands_test(script, project):
    d = project(manifest={"commandes": {"test": "cat out.txt"}, "tests": {"sortie": "pytest"}})
    r = launch(script, d, "complet", "--liste")
    assert r.returncode == 0
    assert r.stdout == "command: cat out.txt\n"


def test_fallback_refused_when_it_loops_on_itself(script, project):
    d = project(manifest={"commandes": {"test": "python3 .githooks/atelier-tests.py complet"}})
    r = launch(script, d, "complet")
    assert r.returncode == 2
    assert "mode 'full': neither tests.full nor a fallback command" in r.stderr


def refusal(r, *words):
    """Input error convention: code 2, one line naming the problem, no traceback,
    and above all no « nothing to run »."""
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert "Traceback" not in r.stderr, r.stderr
    lines = r.stderr.strip().splitlines()
    assert len(lines) == 1, r.stderr
    assert lines[0].startswith("atelier-tests: "), r.stderr
    for word in words:
        assert word in lines[0], r.stderr
    assert "NOTHING TO RUN" not in r.stdout, r.stdout


@pytest.mark.parametrize("txt", ["[]", "null", "3", '"x"'])
@pytest.mark.parametrize("args", [["complet"], ["delta"], ["delta", "--liste"]])
def test_manifest_that_is_not_an_object(script, repo, txt, args):
    # [F2] valid JSON, non-object root.
    r = launch(script, repo(manifest=txt), *args)
    refusal(r, "unreadable manifest")
    assert r.stdout == ""


# ---------------------------------------------------------------- [F1] --since


@pytest.fixture
def committed_batch(project, write, git):
    """Clean tree, one code commit on a batch branch: a badly read base then
    returns « no file touched » with nothing to betray it."""

    def _batch(tests=None):
        d = project(tests={"delta": "touch ran.txt; cat out.txt # {cibles}", **(tests or {})})
        git(d, "checkout", "-q", "-b", "batch")
        write(d, {"src/a.py": "m\n"})
        git(d, "commit", "-qam", "batch")
        return d

    return _batch


@pytest.mark.parametrize("listing", [[], ["--liste"]], ids=["run", "list"])
@pytest.mark.parametrize(
    "base, name",
    [
        pytest.param("nonexistent-ref", "nonexistent-ref", id="nonexistent"),
        pytest.param("src/a.py", "src/a.py", id="tracked-file"),
        pytest.param("--cached", "--cached", id="option-cached"),
        pytest.param("--stat", "--stat", id="option-stat"),
        pytest.param("--", "--", id="double-dash"),
        pytest.param("", "''", id="empty-string"),
    ],
)
def test_since_that_is_not_a_revision_refused(script, committed_batch, base, name, listing):
    d = committed_batch()
    r = launch(script, d, "delta", "--depuis", base, *listing)
    refusal(r, name)
    assert not (d / "ran.txt").exists()


@pytest.mark.parametrize("base", ["HEAD", "batch", "sha"])
def test_valid_since_without_change_stays_nothing_to_run(script, committed_batch, git, base):
    d = committed_batch()
    base = git(d, "rev-parse", "HEAD") if base == "sha" else base
    r = launch(script, d, "delta", "--depuis", base)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("TESTS delta: NOTHING TO RUN — ")
    assert r.stderr == ""
    assert not (d / "ran.txt").exists()


@pytest.mark.parametrize("since", [[], ["--depuis", "main"]], ids=["default", "explicit"])
@pytest.mark.parametrize("broken", ["diff", "ls-files"])
def test_failing_git_does_not_mean_no_file_touched(
    script, committed_batch, tmp_path, broken, since
):
    # A failing git command, valid reference or not: no base, even the default
    # one, turns the failure into green.
    d = committed_batch()
    b = tmp_path / "bin-git"
    b.mkdir()
    fake = b / "git"
    fake.write_text(
        f'#!/bin/sh\nif [ "$1" = {broken} ]; then echo "fatal: broken" >&2; exit 128; fi\n'
        f'exec {shutil.which("git")} "$@"\n'
    )
    fake.chmod(0o755)
    env = {"PATH": f"{b}{os.pathsep}{os.environ['PATH']}"}
    refusal(launch(script, d, "delta", *since, env=env))
    assert not (d / "ran.txt").exists()


@pytest.mark.parametrize(
    "broken, read", [("diff", "since 'HEAD'"), ("ls-files", "on the untracked files")]
)
@pytest.mark.parametrize("says", ["", "fatal: broken"], ids=["mute", "chatty"])
def test_failing_git_refusal_names_the_read(script, committed_batch, tmp_path, broken, read, says):
    # [R4] empty stderr: the message ended on the dash, naming nothing; and it
    # named the base even when `ls-files` had failed.
    d = committed_batch()
    b = tmp_path / "bin-git"
    b.mkdir()
    fake = b / "git"
    speech = f'echo "{says}" >&2; ' if says else ""
    fake.write_text(
        f'#!/bin/sh\nif [ "$1" = {broken} ]; then {speech}exit 3; fi\n'
        f'exec {shutil.which("git")} "$@"\n'
    )
    fake.chmod(0o755)
    env = {"PATH": f"{b}{os.pathsep}{os.environ['PATH']}"}
    r = launch(script, d, "delta", "--depuis", "HEAD", env=env)
    refusal(r, read, says or "code 3")
    if broken == "ls-files":
        assert "since" not in r.stderr, r.stderr
    assert not (d / "ran.txt").exists()


@pytest.mark.parametrize(
    "args",
    [["delta"], ["delta", "--liste"], ["delta", "--depuis", "HEAD"], ["complet"]],
    ids=["delta", "list", "since", "full"],
)
def test_git_missing_from_path_refused_without_traceback(script, project, tmp_path, args):
    # [G6]
    d = project(tests={"complet": "touch ran.txt", "delta": "touch ran.txt # {cibles}"})
    empty = tmp_path / "bin-empty"
    empty.mkdir()
    r = launch(script, d, *args, env={"PATH": str(empty)})
    refusal(r, "git")
    assert r.stdout == ""
    assert not (d / "ran.txt").exists()


@pytest.mark.parametrize("since", [[], ["--depuis", "HEAD"]], ids=["default", "explicit"])
def test_outside_git_repo_refused(script, tmp_path, write, since):
    d = tmp_path / "not-a-repo"
    write(d, {".claude/project.json": json.dumps({"tests": {"delta": "touch ran.txt"}})})
    env = {"GIT_CEILING_DIRECTORIES": str(tmp_path)}
    refusal(launch(script, d, "delta", *since, env=env), "not a git repository")
    assert not (d / "ran.txt").exists()


@pytest.fixture
def without_commit(tmp_path, git, write):
    """Repository without any commit, manifest discarded from the delta."""
    d = tmp_path / "fresh"
    d.mkdir()
    git(d, "init", "-q", "-b", "main")
    conf = {
        "delta": "touch ran.txt; cat out.txt # {cibles}",
        "sortie": "pytest",
        "unites": {"src/": "tests/"},
        "ignorer": [".claude/", "out.txt", "ran.txt"],
    }
    write(d, {".claude/project.json": json.dumps({"tests": conf}), "out.txt": PYTEST_GREEN})
    return d


@pytest.mark.parametrize("indexed", [True, False], ids=["indexed", "untracked"])
def test_repo_without_commit_delta_starts_from_empty_tree(
    script, without_commit, write, git, indexed
):
    # The first commit stays possible: its files count.
    write(without_commit, {"src/a.py": "a\n"})
    if indexed:
        git(without_commit, "add", "src/a.py")
    r = launch(script, without_commit, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (without_commit / "ran.txt").exists()


def test_repo_without_commit_nor_code_nothing_to_run(script, without_commit):
    r = launch(script, without_commit, "delta")
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("TESTS delta: NOTHING TO RUN — ")


def test_repo_without_commit_since_head_refused(script, without_commit, write, git):
    write(without_commit, {"src/a.py": "a\n"})
    git(without_commit, "add", "src/a.py")
    refusal(launch(script, without_commit, "delta", "--depuis", "HEAD"), "HEAD")


# ------------------------------------------------- [F7] non-UTF-8 name, end to end


@pytest.mark.parametrize("template", ["{cibles}", "{fichiers}"])
def test_non_utf8_name_does_not_crash_delta_and_stays_tied(script, project, template):
    d = project(tests={"delta": f"touch ran.txt; cat out.txt # {template}"})
    (d / os.fsdecode(b"src/\xff.py")).write_text("x\n")
    r = launch(script, d, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Traceback" not in r.stderr
    assert "FULL" not in r.stdout
    assert (d / "ran.txt").exists()


# ---------------------------------------------------------------- --list and delta


def test_list_runs_nothing(script, project, write):
    d = project(tests={"complet": "touch ran.txt"})
    r = launch(script, d, "complet", "--liste")
    assert r.returncode == 0
    assert r.stdout == "command: touch ran.txt\n"
    assert not (d / "ran.txt").exists()
    assert not (d / ".git" / "atelier").exists()


def test_delta_nothing_to_run(script, project):
    r = launch(script, project(), "delta")
    assert r.returncode == 0
    assert re.fullmatch(
        r"TESTS delta: NOTHING TO RUN — no file changed since main@[0-9a-f]{7}\n", r.stdout
    )


def test_delta_list_targets(script, project, write):
    d = project()
    write(d, {"src/a.py": "changed\n"})
    r = launch(script, d, "delta", "--liste")
    lines = r.stdout.splitlines()
    assert lines[0] == "command: cat out.txt # tests/"
    assert re.fullmatch(r"selection: 1 file\(s\) since main@[0-9a-f]{7} → tests/", lines[1])


def test_delta_escalation_to_full(script, project, write):
    d = project()
    write(d, {"orphan.py": "x\n"})
    r = launch(script, d, "delta", "--liste")
    assert r.stdout.splitlines() == [
        "command: cat out.txt",
        "selection: delta → FULL: file(s) tied to no unit: orphan.py",
    ]


def test_arguments_after_double_dash_quoted(script, project):
    r = launch(script, project(), "complet", "--liste", "--", "-k", "a b")
    assert r.stdout == "command: cat out.txt -k 'a b'\n"


def test_since_before_mode(script, project, write, git):
    d = project()
    base = git(d, "rev-parse", "HEAD")
    write(d, {"src/a.py": "m\n"})
    r = launch(script, d, "--depuis", base, "delta", "--liste")
    assert r.returncode == 0
    assert f"selection: 1 file(s) since {base} → tests/" in r.stdout


def test_runs_from_a_subdirectory(script, project):
    d = project()
    r = launch(script, d / "src", "complet")
    assert r.returncode == 0
    assert len(run_logs(d, "tests-full")) == 1


# ---------------------------------------------------------------- verdict and log


def test_green_summary_one_line_and_log(script, project):
    d = project()
    r = launch(script, d, "complet")
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    assert re.fullmatch(r"TESTS full: PASS — 3 passed, 0 failed, 0 skipped \(\d+\.\ds\)", lines[0])
    assert nopid(r.stdout).splitlines()[1:] == ["  log: .git/atelier/tests-full.<pid>.log"]
    assert MARK not in r.stdout + r.stderr
    log = shown_log(d, r.stdout).read_text()
    assert log.startswith("$ cat out.txt\n")
    assert MARK in log


def test_delta_log_named_after_mode(script, project, write):
    d = project()
    write(d, {"src/a.py": "m\n"})
    r = launch(script, d, "delta")
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    assert lines[0].startswith("TESTS delta: PASS — 3 passed")
    assert re.fullmatch(r"  selection: 1 file\(s\) since main@[0-9a-f]{7} → tests/", lines[1])
    assert nopid(lines[2]) == "  log: .git/atelier/tests-delta.<pid>.log"
    assert shown_log(d, r.stdout).is_file()


def test_red_pytest_detail_without_raw_output(script, project):
    d = project(files={"out.txt": PYTEST_RED}, tests={"complet": "cat out.txt; exit 1"})
    r = launch(script, d, "complet")
    assert r.returncode == 1
    lines = r.stdout.splitlines()
    assert re.fullmatch(r"TESTS full: FAIL — 2 passed, 1 failed, 0 skipped \(\d+\.\ds\)", lines[0])
    assert nopid(r.stdout).splitlines()[1:] == [
        "  ✗ tests/test_a.py::test_one",
        "      tests/test_a.py:4: AssertionError",
        "      assert 1 == 2",
        "  log: .git/atelier/tests-full.<pid>.log",
    ]
    assert MARK not in r.stdout + r.stderr


def test_any_non_zero_code_returns_1(script, project):
    d = project(tests={"complet": "cat out.txt; exit 7"})
    r = launch(script, d, "complet")
    assert r.returncode == 1
    assert ": FAIL — 3 passed" in r.stdout


def test_green_despite_failures_read_if_code_zero(script, project):
    # The exit code makes the verdict; the reading only makes the count.
    d = project(files={"out.txt": PYTEST_RED})
    r = launch(script, d, "complet")
    assert r.returncode == 0
    assert "PASS — 2 passed, 1 failed" in r.stdout
    assert "✗" not in r.stdout


def test_more_than_ten_failures(script, project):
    output = "".join(f"FAILED tests/t.py::test_{i}\n" for i in range(12)) + "12 failed in 1s\n"
    d = project(files={"out.txt": output}, tests={"complet": "cat out.txt; exit 1"})
    r = launch(script, d, "complet")
    assert "  ✗ tests/t.py::test_9" in r.stdout
    assert "test_10" not in r.stdout
    assert "  … and 2 more — see the log" in r.stdout


def test_unrecognised_red_shows_last_twelve_lines(script, project):
    raw = MARK + "\n" + "".join(f"line {i}\n\n" for i in range(20))
    d = project(files={"out.txt": raw}, tests={"complet": "cat out.txt; exit 1"})
    r = launch(script, d, "complet")
    assert r.returncode == 1
    lines = r.stdout.splitlines()
    assert lines[0].startswith("TESTS full: FAIL — count not recognised (output 'pytest') (")
    assert lines[1] == "  unrecognized output — end of log:"
    assert lines[2:14] == [f"      line {i}" for i in range(8, 20)]
    assert nopid(lines[14]) == "  log: .git/atelier/tests-full.<pid>.log"
    assert MARK not in r.stdout


def test_long_line_clipped_at_200(script, project):
    long = "FAILED tests/t.py::" + "x" * 300
    d = project(files={"out.txt": long + "\n"}, tests={"complet": "cat out.txt; exit 1"})
    r = launch(script, d, "complet")
    line = next(lg for lg in r.stdout.splitlines() if lg.startswith("  ✗ "))
    assert len(line) == 4 + 200
    assert line.endswith("…")


def test_ci_dumps_log_on_failure(script, project):
    d = project(files={"out.txt": PYTEST_RED}, tests={"complet": "cat out.txt; exit 1"})
    r = launch(script, d, "complet", env={"CI": "true"})
    assert r.returncode == 1
    before, _, after = r.stdout.partition("---- full log ----\n")
    assert MARK not in before
    assert after.startswith("$ cat out.txt; exit 1\n")
    assert MARK in after


def test_ci_dumps_nothing_if_green(script, project):
    r = launch(script, project(), "complet", env={"CI": "true"})
    assert r.returncode == 0
    assert "full log" not in r.stdout and MARK not in r.stdout


def test_empty_ci_does_not_count(script, project):
    d = project(files={"out.txt": PYTEST_RED}, tests={"complet": "cat out.txt; exit 1"})
    r = launch(script, d, "complet", env={"CI": ""})
    assert MARK not in r.stdout


def test_suite_stderr_goes_to_log(script, project):
    d = project(tests={"complet": f"echo {MARK}-err >&2; cat out.txt"})
    r = launch(script, d, "complet")
    assert MARK not in r.stdout + r.stderr
    assert f"{MARK}-err" in shown_log(d, r.stdout).read_text()


# ---------------------------------------------------------------- other forms


def test_go_form_unit_packages(script, project):
    output = "ok  \tex.com/a\t0.1s\nFAIL\tex.com/b\t0.1s\n--- FAIL: TestX (0.0s)\n"
    d = project(
        files={"out.txt": output},
        tests={"sortie": "go", "complet": "cat out.txt; exit 1"},
    )
    lines = launch(script, d, "complet").stdout.splitlines()
    assert re.fullmatch(
        r"TESTS full: FAIL — 1 passed, 1 failed, 0 skipped — package\(s\) \(\d+\.\ds\)",
        lines[0],
    )
    assert "  ✗ TestX" in lines


def test_cargo_form_does_not_compile(script, project):
    output = (
        "error[E0425]: cannot find value `x`\n --> src/lib.rs:3:5\nerror: could not compile `c`\n"
    )
    d = project(
        files={"out.txt": output},
        tests={"sortie": "cargo", "complet": "cat out.txt; exit 101"},
    )
    r = launch(script, d, "complet")
    assert r.returncode == 1
    lines = r.stdout.splitlines()
    assert lines[0].startswith("TESTS full: FAIL — count not recognised (output 'cargo')")
    assert lines[1:3] == [
        "  ✗ does not compile:",
        "      error[E0425]: cannot find value `x`  @ src/lib.rs:3:5",
    ]
    assert "unrecognized output" not in r.stdout


def test_generic_form_and_unknown_form(script, project):
    d = project(
        files={"out.txt": "blah\nError: something\n"},
        tests={"sortie": "unknown", "complet": "cat out.txt; exit 1"},
    )
    lines = launch(script, d, "complet").stdout.splitlines()
    assert lines[0].startswith("TESTS full: FAIL — count not recognised (output 'unknown')")
    assert lines[1] == "      Error: something"


def test_output_defaults_to_generic(script, repo):
    m = {"tests": {"complet": "echo ok"}}
    r = launch(script, repo(manifest=json.dumps(m)), "complet")
    assert r.returncode == 0
    assert "count not recognised (output 'generic')" in r.stdout


# ------------------------------------------- F3: mode `full` and its alias `complet` (D3)


@pytest.mark.parametrize("key", ["full", "complet"])
@pytest.mark.parametrize("mode", ["full", "complet"])
def test_f3_full_and_complet_run_the_same_command_under_the_label_full(script, repo, mode, key):
    # A bootstrapped manifest calls `complet`; a manifest from before D2 only has
    # `tests.complet`: every combination serves the full suite, labelled `full`.
    m = {"tests": {key: "cat out.txt", "output": "pytest"}}
    d = repo({"out.txt": PYTEST_GREEN}, manifest=m)
    r = launch(script, d, mode)
    assert r.returncode == 0, r.stdout + r.stderr
    lines = r.stdout.splitlines()
    assert re.fullmatch(r"TESTS full: PASS — 3 passed, 0 failed, 0 skipped \(\d+\.\ds\)", lines[0])
    assert nopid(r.stdout).splitlines()[1:] == ["  log: .git/atelier/tests-full.<pid>.log"]
    assert shown_log(d, r.stdout).is_file()
    assert run_logs(d, "tests-complet") == []


@pytest.mark.parametrize("mode", ["full", "complet"])
def test_f3_full_alias_falls_back_on_commands_test(script, repo, mode):
    d = repo({"out.txt": PYTEST_GREEN}, manifest={"commands": {"test": "cat out.txt"}})
    r = launch(script, d, mode, "--list")
    assert r.returncode == 0, r.stderr
    assert r.stdout == "command: cat out.txt\n"


@pytest.mark.parametrize("option", ["--list", "--liste"])
def test_f3_list_and_liste_give_the_d3b_lines(script, project, write, option):
    d = project()
    write(d, {"src/a.py": "changed\n"})
    r = launch(script, d, "delta", option)
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert len(lines) == 2
    # D3b: column 0, `command: ` then `selection: `.
    assert lines[0] == "command: cat out.txt # tests/"
    assert re.fullmatch(r"selection: 1 file\(s\) since main@[0-9a-f]{7} → tests/", lines[1])
    assert not (d / ".git" / "atelier").exists()


@pytest.mark.parametrize("option", ["--since", "--depuis"])
def test_f3_since_and_depuis_set_the_base(script, project, write, git, option):
    d = project()
    base = git(d, "rev-parse", "HEAD")
    write(d, {"src/a.py": "m\n"})
    git(d, "commit", "-qam", "two")
    r = launch(script, d, "delta", option, "HEAD", "--list")
    assert r.returncode == 0, r.stderr
    assert r.stdout == "TESTS delta: NOTHING TO RUN — no file changed since HEAD\n"
    r = launch(script, d, "delta", option, base, "--list")
    assert r.stdout.splitlines() == [
        "command: cat out.txt # tests/",
        f"selection: 1 file(s) since {base} → tests/",
    ]


@pytest.mark.parametrize("option", ["--since", "--depuis"])
def test_f3_since_without_reference_names_the_typed_option(script, project, option):
    r = launch(script, project(), "delta", option)
    assert r.returncode == 2
    assert r.stderr == f"atelier-tests: {option} expects a git reference\n"
    assert r.stdout == ""


def test_f3_list_and_since_mixed_spellings(script, project, write, git):
    d = project()
    base = git(d, "rev-parse", "HEAD")
    write(d, {"src/a.py": "m\n"})
    a = launch(script, d, "delta", "--since", base, "--liste")
    b = launch(script, d, "delta", "--depuis", base, "--list")
    assert a.returncode == b.returncode == 0
    assert a.stdout == b.stdout
    assert a.stdout.startswith("command: cat out.txt # tests/\n")


# ------------------------------------------------ F2: manifest keys (D2), flat form

ENGLISH = {
    "full": "cat out.txt",
    "delta": "cat out.txt # {cibles}",
    "output": "pytest",
    "main_branch": "trunk",
    "units": {"src/": "tests/", "docs/": None},
    "all_if": ["pyproject.toml"],
    "ignore": ["out.txt", "*.md"],
}


@pytest.fixture
def english(repo, git):
    """Repository whose manifest only has the English keys (D2), on branch `trunk`."""

    def _english(**tests):
        conf = dict(ENGLISH, **tests)
        d = repo(
            {"out.txt": PYTEST_GREEN, "src/a.py": "a\n"},
            manifest={"tests": conf, "commands": {}},
        )
        git(d, "branch", "-m", "trunk")
        return d

    return _english


def test_f2_english_keys_full_reads_output_pytest(script, english):
    r = launch(script, english(), "full")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.startswith("TESTS full: PASS — 3 passed, 0 failed, 0 skipped (")


def test_f2_english_keys_delta_units_main_branch_ignore(script, english, write):
    d = english()
    write(d, {"src/a.py": "changed\n", "note.md": "x\n", "docs/x.txt": "x\n"})
    r = launch(script, d, "delta", "--list")
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [
        "command: cat out.txt # tests/",
        r.stdout.splitlines()[1],
    ]
    selection = r.stdout.splitlines()[1]
    # `main_branch` read (trunk), `ignore` discards note.md (not an orphan),
    # `units` null for docs/.
    assert re.fullmatch(
        r"selection: 3 file\(s\) since trunk@[0-9a-f]{7}; no tests declared: docs/ → tests/",
        selection,
    )


def test_f2_english_keys_all_if_escalates(script, english, write):
    d = english()
    write(d, {"pyproject.toml": "[x]\n"})
    r = launch(script, d, "delta", "--list")
    assert r.stdout.splitlines() == [
        "command: cat out.txt",
        "selection: delta → FULL: pyproject.toml touched (all_if: pyproject.toml)",
    ]


def test_f2_english_output_generic_and_former_generique(script, repo):
    for value in ("generic", "generique"):
        m = {"tests": {"full": "echo ok", "output": value}}
        r = launch(script, repo(manifest=m, name=value), "full")
        assert r.returncode == 0
        assert f"count not recognised (output '{value}')" in r.stdout


TESTS_PAIRS = [
    ("full", "complet", "cat out.txt"),
    ("output", "sortie", "pytest"),
    ("units", "unites", {"src/": "tests/"}),
    ("all_if", "tout_si", ["pyproject.toml"]),
    ("ignore", "ignorer", ["out.txt"]),
    ("main_branch", "branche_principale", "main"),
]


@pytest.mark.parametrize("args", [["full"], ["delta"], ["delta", "--list"], ["complet"]])
@pytest.mark.parametrize("new,old,value", TESTS_PAIRS, ids=[p[0] for p in TESTS_PAIRS])
def test_f2_both_spellings_of_a_tests_key_exit_2_naming_both(
    script, repo, write, new, old, value, args
):
    conf = {"full": "touch ran.txt", "delta": "touch ran.txt # {cibles}", "units": {"src/": "t/"}}
    conf[new] = value
    conf[old] = value
    d = repo({"src/a.py": "a\n"}, manifest={"tests": conf})
    write(d, {"src/a.py": "changed\n"})
    r = launch(script, d, *args)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert r.stderr == (
        f"atelier-tests: manifest error — both 'tests.{new}' and 'tests.{old}' are set; "
        f"keep only 'tests.{new}'\n"
    )
    assert r.stdout == ""
    assert not (d / "ran.txt").exists()


@pytest.mark.parametrize("args", [["full"], ["delta"], ["full", "--list"]])
def test_f2_both_commands_and_commandes_exit_2_naming_both(script, repo, args):
    m = {
        "commands": {"test": "touch ran.txt"},
        "commandes": {"test": "touch ran.txt"},
        "tests": {"delta": "touch ran.txt"},
    }
    d = repo(manifest=m)
    r = launch(script, d, *args)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert r.stderr == (
        "atelier-tests: manifest error — both 'commands' and 'commandes' are set; "
        "keep only 'commands'\n"
    )
    assert not (d / "ran.txt").exists()


def test_f2_conflict_detected_even_with_empty_values(script, repo):
    m = {"tests": {"full": "touch ran.txt", "ignore": [], "ignorer": []}}
    d = repo(manifest=m)
    r = launch(script, d, "full")
    assert r.returncode == 2
    assert "both 'tests.ignore' and 'tests.ignorer' are set" in r.stderr
    assert not (d / "ran.txt").exists()
