"""Contract of `delta --only <path>...` and of list values in `units` (batch B1).

`--only` (domain-expert decision 4): the delta as if only these files had
changed — no git diff, no merge-base —, through `units`, `all_if`, `ignore`.
Delta only; exclusive of `--since`; consumes up to the next `--...` argument,
repeatable; paths resolved from the caller's directory, outside the repository
refused, missing on disk accepted. A path tied to no unit is a usage error
(exit 2, the paths named), never an escalation to full. `--` stays a filter.

`units` values (decision 3): a string, null, or a non-empty list of non-empty
strings whose targets are added in order without duplicates. Anything else is
a manifest error (exit 2) in both forms.

`--list` is used wherever the selection is the subject: it runs nothing.
"""

import os
import re
import subprocess
import sys

import pytest

PYTEST_GREEN = "tests/test_a.py ...\n3 passed in 0.01s\n"


@pytest.fixture
def script(root):
    return root / "templates" / "atelier-tests.py"


@pytest.fixture
def launch(script):
    def _launch(cwd, *args, env=None):
        e = dict(os.environ)
        e.pop("ATELIER_TESTS_LOCK_TIMEOUT", None)
        e.update(env or {})
        return subprocess.run(
            [sys.executable, str(script), *args],
            check=False,
            cwd=cwd,
            capture_output=True,
            text=True,
            env=e,
            timeout=60,
        )

    return _launch


def flat_tests(**kw):
    tests = {
        "full": "cat out.txt # FULL",
        "delta": "cat out.txt # {cibles}",
        "output": "pytest",
        "main_branch": "main",
        "units": {"src/": "tests/", "lib/": ["tests/lib", "tests/common"], "doc/": None},
        "ignore": ["out.txt", "*.md"],
        "all_if": ["setup.cfg"],
    }
    tests.update(kw)
    return tests


FILES = {
    "out.txt": PYTEST_GREEN,
    "src/a.py": "a\n",
    "lib/x.py": "x\n",
    "doc/d.txt": "d\n",
    "README.md": "r\n",
    "setup.cfg": "s\n",
    "other/o.py": "o\n",
}


@pytest.fixture
def flat(repo):
    def _flat(**kw):
        return repo(FILES, manifest={"tests": flat_tests(**kw)})

    return _flat


def listed(r):
    """{'command': ..., 'selection': ...} of a flat `--list` output."""
    assert r.returncode == 0, r.stdout + r.stderr
    return dict(line.split(": ", 1) for line in r.stdout.splitlines())


def atelier_logs(d):
    folder = d / ".git" / "atelier"
    return sorted(p.name for p in folder.glob("*.log")) if folder.is_dir() else []


def refused(r):
    """An exit 2 that runs nothing and says why in one stderr line."""
    assert r.returncode == 2, r.stdout + r.stderr
    assert r.stdout == ""
    assert len(r.stderr.splitlines()) == 1, r.stderr
    assert r.stderr.startswith("atelier-tests: ")
    assert "Traceback" not in r.stderr
    return r.stderr


# ---------------------------------------------------------------- selection


def test_only_selects_through_units_and_ignores_git_diff(flat, launch, write):
    d = flat()
    # Touched in the working tree but not given: not part of the delta.
    write(d, {"lib/x.py": "changed\n", "other/o.py": "changed\n"})
    out = listed(launch(d, "delta", "--only", "src/a.py", "--list"))
    assert out["command"] == "cat out.txt # tests/"
    assert "given by --only" in out["selection"]
    assert out["selection"].startswith("1 file(s)")


def test_only_without_main_branch_needs_no_base(repo, launch):
    # A missing main branch makes a normal delta escalate; --only needs no base.
    d = repo(FILES, manifest={"tests": flat_tests(main_branch="nowhere")})
    out = listed(launch(d, "delta", "--only", "src/a.py", "--list"))
    assert out["command"] == "cat out.txt # tests/"
    assert "FULL" not in out["selection"]


def test_only_repeatable_and_cumulative(flat, launch):
    d = flat()
    r = launch(d, "delta", "--only", "src/a.py", "--only", "lib/x.py", "--list")
    assert listed(r)["command"] == "cat out.txt # tests/ tests/lib tests/common"
    r = launch(d, "delta", "--only", "lib/x.py", "src/a.py", "--list")
    assert listed(r)["command"] == "cat out.txt # tests/lib tests/common tests/"


def test_only_relative_to_the_callers_directory(flat, launch):
    d = flat()
    out = listed(launch(d / "src", "delta", "--only", "a.py", "../lib/x.py", "--list"))
    assert out["command"] == "cat out.txt # tests/ tests/lib tests/common"


def test_only_absolute_path_inside_the_repository(flat, launch):
    d = flat()
    out = listed(launch(d / "src", "delta", "--only", str(d / "lib" / "x.py"), "--list"))
    assert out["command"] == "cat out.txt # tests/lib tests/common"


def test_only_missing_file_accepted(flat, launch):
    # Deleting a file is a change too.
    d = flat()
    out = listed(launch(d, "delta", "--only", "src/gone.py", "--list"))
    assert out["command"] == "cat out.txt # tests/"


def test_only_unit_without_tests(flat, launch):
    d = flat()
    r = launch(d, "delta", "--only", "doc/d.txt")
    assert r.returncode == 0
    assert r.stdout.startswith("TESTS delta: NOTHING TO RUN")
    assert "no tests declared: doc/" in r.stdout


def test_only_ignored_path_alone_nothing_to_run(flat, launch):
    d = flat()
    r = launch(d, "delta", "--only", "README.md")
    assert r.returncode == 0
    assert len(r.stdout.splitlines()) == 1
    assert r.stdout.startswith("TESTS delta: NOTHING TO RUN — ")
    assert "given by --only" in r.stdout and "README.md" in r.stdout
    assert atelier_logs(d) == []


def test_only_all_if_escalates_to_full(flat, launch):
    d = flat()
    out = listed(launch(d, "delta", "--only", "setup.cfg", "--list"))
    assert out["command"] == "cat out.txt # FULL"
    assert out["selection"] == "delta → FULL: setup.cfg touched (all_if: setup.cfg)"
    r = launch(d, "delta", "--only", "setup.cfg")
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    assert lines[0].startswith("TESTS delta: PASS — 3 passed")
    assert "  selection: delta → FULL: setup.cfg touched (all_if: setup.cfg)" in lines


def test_only_runs_and_reports_the_selection(flat, launch):
    d = flat()
    r = launch(d, "delta", "--only", "src/a.py")
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert lines[0].startswith("TESTS delta: PASS — 3 passed")
    assert lines[1] == "  selection: 1 file(s) given by --only → tests/"
    assert re.fullmatch(r"  log: \.git/atelier/tests-delta\.\d+\.log", lines[2])


# ---------------------------------------------------------------- orphans


def test_only_orphan_exit_2_naming_the_paths(flat, launch):
    d = flat()
    err = refused(launch(d, "delta", "--only", "src/a.py", "other/o.py", "zzz/new.py"))
    assert "other/o.py" in err and "zzz/new.py" in err
    assert "src/a.py" not in err
    assert atelier_logs(d) == []


def test_only_orphan_with_list_also_refused(flat, launch):
    err = refused(launch(flat(), "delta", "--only", "other/o.py", "--list"))
    assert "other/o.py" in err


@pytest.mark.parametrize(
    "paths", [["setup.cfg", "other/o.py"], ["other/o.py", "setup.cfg"]], ids=["after", "before"]
)
def test_only_orphan_wins_over_all_if(flat, launch, paths):
    err = refused(launch(flat(), "delta", "--only", *paths))
    assert "other/o.py" in err


def test_only_directory_without_unit_prefix_is_an_orphan(flat, launch):
    # Accepted deviation: `src` (no slash) is not under the `src/` prefix.
    err = refused(launch(flat(), "delta", "--only", "src", "--list"))
    assert "src" in err


def test_normal_delta_keeps_escalating_on_orphan(flat, launch, write):
    d = flat()
    write(d, {"other/o.py": "changed\n"})
    out = listed(launch(d, "delta", "--list"))
    assert out["command"] == "cat out.txt # FULL"
    assert out["selection"].startswith("delta → FULL: file(s) tied to no unit: other/o.py")


# ---------------------------------------------------------------- usage errors


@pytest.mark.parametrize(
    "path_of",
    [lambda d: "../outside.py", lambda d: str(d.parent / "elsewhere" / "x.py")],
    ids=["relative", "absolute"],
)
def test_only_outside_the_repository(flat, launch, path_of):
    d = flat()
    err = refused(launch(d, "delta", "--only", path_of(d), "--list"))
    assert "outside the repository" in err


@pytest.mark.parametrize(
    "args",
    [
        ["delta", "--only", "src/a.py", "--since", "main"],
        ["delta", "--since", "main", "--only", "src/a.py"],
        ["delta", "--depuis", "main", "--only", "src/a.py"],
    ],
)
def test_only_and_since_exclusive(flat, launch, args):
    err = refused(launch(flat(), *args))
    assert "--only" in err and "--since" in err


@pytest.mark.parametrize("mode", ["full", "complet", "rapide"])
def test_only_delta_mode_only(flat, launch, mode):
    err = refused(launch(flat(), mode, "--only", "src/a.py"))
    assert "--only" in err and "delta" in err


@pytest.mark.parametrize(
    "args",
    [
        ["delta", "--only"],
        ["delta", "--only", "--list"],
        ["delta", "--only", "--", "-k", "x"],
        ["delta", "--only", "--only", "src/a.py"],
    ],
)
def test_only_without_path(flat, launch, args):
    err = refused(launch(flat(), *args))
    assert "--only" in err


def test_double_dash_stays_a_filter(flat, launch):
    d = flat()
    r = launch(d, "delta", "--only", "src/a.py", "--list", "--", "-k", "x y", "--only")
    assert listed(r)["command"] == "cat out.txt # tests/ -k 'x y' --only"
    r = launch(d, "delta", "--only", "src/a.py", "--", "-k", "x")
    assert r.returncode == 0, r.stderr
    log = d / r.stdout.splitlines()[-1].split("log: ", 1)[1]
    assert log.read_text().startswith("$ cat out.txt # tests/ -k x\n")


# ---------------------------------------------------------------- suites form


def suite(name, **kw):
    s = {
        "full": f"cat {name}.out # FULL",
        "delta": f"cat {name}.out # {{cibles}}",
        "output": "pytest",
        "units": {f"src_{name}/": f"tests_{name}/"},
    }
    s.update(kw)
    return s


@pytest.fixture
def multi(repo):
    def _multi(suites=None, **kw):
        tests = {
            "suites": suites or {"A": suite("A"), "B": suite("B")},
            "ignore": ["*.out", "*.md"],
            "all_if": ["setup.cfg"],
            "main_branch": "main",
        }
        tests.update(kw)
        files = {"A.out": PYTEST_GREEN, "B.out": PYTEST_GREEN, "src_A/a.py": "a\n"}
        return repo(files, manifest={"tests": tests})

    return _multi


def test_suites_only_routes_to_the_suite_that_ties_the_path(multi, launch):
    d = multi()
    r = launch(d, "delta", "--only", "src_A/a.py", "--list")
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert "command  [A]: cat A.out # tests_A/" in lines
    assert "command  [B]: (nothing)" in lines
    assert any(lg.startswith("selection [A]: 1 file(s) given by --only") for lg in lines)


def test_suites_only_with_suite(multi, launch):
    d = multi()
    r = launch(d, "delta", "--suite", "B", "--only", "src_A/a.py", "--list")
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines()[0] == "command  [B]: (nothing)"
    assert "[A]" not in r.stdout
    r = launch(d, "delta", "--suite", "A", "--only", "src_A/a.py", "src_B/b.py")
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("TESTS delta [A]: PASS — 3 passed")
    assert "[B]" not in r.stdout


def test_suites_only_orphan_exit_2(multi, launch):
    d = multi()
    err = refused(launch(d, "delta", "--only", "src_A/a.py", "nowhere/n.py"))
    assert "nowhere/n.py" in err
    # Orphan for the whole manifest, even when --suite names another suite.
    err = refused(launch(d, "delta", "--suite", "A", "--only", "nowhere/n.py", "--list"))
    assert "nowhere/n.py" in err


def test_suites_only_ignored_and_all_if(multi, launch):
    d = multi()
    r = launch(d, "delta", "--only", "README.md")
    assert r.returncode == 0
    assert r.stdout.count("NOTHING TO RUN") == 2
    r = launch(d, "delta", "--only", "setup.cfg", "--list")
    assert r.returncode == 0
    assert "command  [A]: cat A.out # FULL" in r.stdout.splitlines()
    assert "command  [B]: cat B.out # FULL" in r.stdout.splitlines()


def test_flat_form_with_suite_and_only_exit_2(flat, launch):
    err = refused(launch(flat(), "delta", "--suite", "A", "--only", "src/a.py"))
    assert "--suite" in err


# ---------------------------------------------------------------- units as lists


def test_units_list_order_without_duplicates_through_git_diff(repo, launch, write):
    units = {"src/": ["t/b", "t/a"], "lib/": ["t/a", "t/c", "t/b"]}
    d = repo(FILES, manifest={"tests": flat_tests(units=units)})
    write(d, {"src/a.py": "m\n", "lib/x.py": "m\n"})
    out = listed(launch(d, "delta", "--list"))
    # git lists lib/x.py before src/a.py: lib's targets first, then src's new one.
    assert out["command"] == "cat out.txt # t/a t/c t/b"


def test_units_string_list_and_null_mixed(repo, launch):
    units = {"src/": "t/s", "lib/": ["t/l1", "t/s", "t/l2"], "doc/": None}
    d = repo(FILES, manifest={"tests": flat_tests(units=units)})
    r = launch(d, "delta", "--only", "doc/d.txt", "src/a.py", "lib/x.py", "--list")
    out = listed(r)
    assert out["command"] == "cat out.txt # t/s t/l1 t/l2"
    assert "no tests declared: doc/" in out["selection"]


def test_units_list_with_former_french_key(repo, launch):
    tests = flat_tests()
    tests["unites"] = {"src/": ["t/x", "t/y"]}
    del tests["units"]
    d = repo(FILES, manifest={"tests": tests})
    out = listed(launch(d, "delta", "--only", "src/a.py", "--list"))
    assert out["command"] == "cat out.txt # t/x t/y"


def test_units_list_in_a_suite(multi, launch):
    d = multi(suites={"A": suite("A", units={"src_A/": ["ta1", "ta2", "ta1"]}), "B": suite("B")})
    r = launch(d, "delta", "--only", "src_A/a.py", "--list")
    assert r.returncode == 0, r.stderr
    assert "command  [A]: cat A.out # ta1 ta2" in r.stdout.splitlines()


BAD_UNITS = [[], [""], [1], ["t/a", None], ["t/a", ["t/b"]], 3, {"x": "y"}]


@pytest.mark.parametrize("value", BAD_UNITS, ids=repr)
def test_units_bad_value_flat_form_exit_2_only_when_selected(repo, launch, write, value):
    d = repo(FILES, manifest={"tests": flat_tests(units={"src/": value})})
    # Clean tree: the value is never read, the run goes on as on main (H3).
    r = launch(d, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.startswith("TESTS delta: NOTHING TO RUN")
    # Selected, through --only then through the git diff: a manifest error.
    err = refused(launch(d, "delta", "--only", "src/a.py", "--list"))
    assert "units" in err
    write(d, {"src/a.py": "changed\n"})
    err = refused(launch(d, "delta"))
    assert "units" in err
    assert atelier_logs(d) == []


# Register H3 (invariant 2): a flat manifest that main ran is not refused now.
# Exit codes and commands measured against `git show main:templates/
# atelier-tests.py` (2026-12-09), hard-coded: the CI checkout is shallow, and
# once merged, main would be the code under test.
@pytest.mark.parametrize(
    ("units", "command"),
    [
        # Not an object: every file is tied to no unit, delta escalates to full.
        ([], "cat out.txt # FULL"),
        # A bad value under a prefix nothing touches is never read.
        ({"src/": "tests/", "legacy/": 5}, "cat out.txt # tests/"),
    ],
    ids=["empty-list", "untouched-bad-value"],
)
def test_flat_manifest_main_ran_is_still_run(repo, launch, write, units, command):
    d = repo({**FILES, "legacy/l.py": "l\n"}, manifest={"tests": flat_tests(units=units)})
    write(d, {"src/a.py": "changed\n"})
    assert listed(launch(d, "delta", "--list"))["command"] == command
    r = launch(d, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.startswith("TESTS delta: PASS")
    assert r.stderr == ""


@pytest.mark.parametrize("value", BAD_UNITS, ids=repr)
def test_units_bad_value_suites_form_exit_2(multi, launch, value):
    d = multi(suites={"A": suite("A", units={"src_A/": value}), "B": suite("B")})
    for args in (["delta", "--list"], ["full"]):
        err = refused(launch(d, *args))
        assert "units" in err
    assert atelier_logs(d) == []


def test_only_absolute_path_through_a_symlinked_directory(flat, launch, tmp_path):
    d = flat()
    link = tmp_path / "link"
    link.symlink_to(d, target_is_directory=True)
    out = listed(launch(d, "delta", "--only", str(link / "src" / "a.py"), "--list"))
    assert out["command"] == "cat out.txt # tests/"


def test_only_relative_path_from_a_logical_cwd_through_a_symlink(flat, launch, tmp_path):
    d = flat()
    link = tmp_path / "link"
    link.symlink_to(d, target_is_directory=True)
    out = listed(
        launch(d / "src", "delta", "--only", "a.py", "--list", env={"PWD": str(link / "src")})
    )
    assert out["command"] == "cat out.txt # tests/"


def test_only_before_the_mode_says_the_mode_must_precede(flat, launch):
    err = refused(launch(flat(), "--only", "a.py", "delta"))
    assert "mode" in err and "--only" in err
    assert "before" in err or "precede" in err


# ---------------------------------------------------------------- adversarial pass 3: P3-2

ORPHAN, ALL_IF, LINKED = "other/o.py", "setup.cfg", "src/a.py"


def _permutations():
    from itertools import permutations

    return [p for n in (2,) for p in permutations((ORPHAN, ALL_IF, LINKED), n)]


@pytest.mark.parametrize("units", [None, 5, ["src/"]], ids=repr)
def test_only_with_units_not_an_object_same_issue_for_every_path_order(repo, launch, units):
    d = repo(FILES, manifest={"tests": flat_tests(units=units)})
    outcomes = {}
    for paths in _permutations():
        r = launch(d, "delta", "--only", *paths, "--list")
        outcomes[paths] = (r.returncode, r.stdout)
    assert set(outcomes.values()) == {(2, "")}, outcomes
