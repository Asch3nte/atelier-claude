"""Contract of the suites form of templates/atelier-tests.py (batch 1a, cases 1 to
24, 27 to 29).

The suites are `cat`s of fake outputs: nothing long runs. Most tests run the
script as a subprocess (the contract is the CLI); the duration thresholds (30 s,
90 s) are tested in process by neutralising the clock.

The manifests below use the former French keys (`complet`, `sortie`, `unites`,
`ignorer`, `branche_principale`, `tout_si`): an existing manifest stays valid.
The English keys (D2) and the conflicts inside a suite are covered at the end.
"""

import json
import os
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest

PYTEST_GREEN = "tests/test_a.py ...\n3 passed in 0.01s\n"
PYTEST_RED = (
    "tests/test_a.py:4: AssertionError\n"
    "FAILED tests/test_a.py::test_one - assert 1 == 2\n"
    "1 failed, 2 passed in 0.02s\n"
)
UNITTEST_GREEN = "..\n" + "-" * 70 + "\nRan 2 tests in 0.001s\n\nOK\n"
PYTEST_DURATIONS = (
    "====== slowest 5 durations ======\n"
    "9.00s call     tests/t.py::test_slow\n"
    "5.00s call     tests/t.py::test_medium\n"
    "3.00s call     tests/t.py::test_small\n"
    "1.00s call     tests/t.py::test_tiny\n"
    "4 passed in 18.00s\n"
)


@pytest.fixture
def script(root):
    return root / "templates" / "atelier-tests.py"


@pytest.fixture
def launch(script):
    def _launch(cwd, *args, env=None):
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

    return _launch


def suite(name, **kw):
    # red if the fake output contains FAILED (the verdict comes from the exit code)
    cat = f"sh -c 'cat {name}.out; ! grep -q FAILED {name}.out'"
    s = {
        "complet": cat,
        "sortie": "pytest",
        "delta": f"{cat} # {{cibles}}",
        "unites": {f"src_{name}/": f"tests_{name}/"},
    }
    s.update(kw)
    return s


@pytest.fixture
def multi(repo):
    """Repository with two suites A and B; multi(suites=..., tests=..., files=...) -> Path."""

    def _multi(suites=None, tests=None, files=None, manifest=None):
        if suites is None:
            suites = {"A": suite("A"), "B": suite("B")}
        conf = {"suites": suites, "ignorer": ["A.out", "B.out"], "branche_principale": "main"}
        conf.update(tests or {})
        f = {
            "A.out": PYTEST_GREEN,
            "B.out": PYTEST_GREEN,
            "src_A/a.py": "a\n",
            "src_B/b.py": "b\n",
            "src_A/a2.py": "a2\n",
        }
        f.update(files or {})
        return repo(f, manifest=manifest if manifest is not None else {"tests": conf})

    return _multi


def nopid(text):
    """`text` with the pid of every run log written `<pid>`: each run writes
    tests-<mode>[.<suite>].<pid>.log (B1), a name no test can know in advance."""
    return re.sub(r"\.\d+\.log\b", ".<pid>.log", text)


def logs(d):
    folder = d / ".git" / "atelier"
    return sorted(nopid(p.name) for p in folder.glob("*.log")) if folder.is_dir() else []


def blocks(output):
    return re.findall(r"^TESTS (\S+) \[([^\]]+)\]: (\S+(?: \S+)*?)(?: —|$)", output, re.MULTILINE)


# ---------------------------------------------------------------- 1. flat form (backward compat)


@pytest.fixture
def flat(repo):
    def _flat(tests=None, commands=None, files=None):
        conf = {
            "complet": "cat out.txt",
            "delta": "cat out.txt # {cibles}",
            "sortie": "pytest",
            "branche_principale": "main",
            "unites": {"src/": "tests/"},
            "ignorer": ["out.txt"],
        }
        conf.update(tests or {})
        f = {"out.txt": PYTEST_GREEN, "src/a.py": "a\n"}
        f.update(files or {})
        return repo(f, manifest={"tests": conf, "commandes": commands or {}})

    return _flat


def test_flat_full_without_brackets_historical_log(flat, launch):
    d = flat()
    r = launch(d, "complet")
    assert r.returncode == 0
    assert re.search(r"^TESTS full: PASS — 3 passed", r.stdout, re.MULTILINE)
    assert "[" not in r.stdout
    assert "log: .git/atelier/tests-full.<pid>.log" in nopid(r.stdout)
    assert logs(d) == ["tests-full.<pid>.log"]
    assert "⚠" not in r.stdout and "slowest" not in r.stdout


def test_flat_delta_nothing_to_run_and_list(flat, launch, write):
    d = flat()
    r = launch(d, "delta")
    assert r.returncode == 0 and re.search(r"^TESTS delta: NOTHING TO RUN", r.stdout, re.MULTILINE)
    assert "[" not in r.stdout and logs(d) == []
    write(d, {"src/a.py": "b\n"})
    r = launch(d, "delta")
    assert re.search(r"^TESTS delta: PASS", r.stdout, re.MULTILINE) and "[" not in r.stdout
    assert logs(d) == ["tests-delta.<pid>.log"]
    r = launch(d, "delta", "--liste")
    assert r.returncode == 0 and "command: cat out.txt # tests/" in r.stdout


def test_flat_fallback_commands_test(flat, launch):
    d = flat()
    m = json.loads((d / ".claude" / "project.json").read_text())
    del m["tests"]["complet"]
    m["commandes"] = {"test": "cat out.txt"}
    (d / ".claude" / "project.json").write_text(json.dumps(m))
    r = launch(d, "complet")
    assert r.returncode == 0 and re.search(r"^TESTS full: PASS", r.stdout, re.MULTILINE)


def test_flat_warning_90s_also_holds_flat(flat, load, monkeypatch, capsys):
    at = load("templates/atelier-tests.py", "atelier_tests_flat")
    d = flat()
    monkeypatch.chdir(d)
    monkeypatch.setattr(at, "WARNING_THRESHOLD", -1)
    code = call(at, ["complet"])
    output = capsys.readouterr().out
    assert code == 0
    assert re.search(r"^⚠ \d+\.\ds: the Bash timeout is 120 s", output.splitlines()[-1])


def test_flat_no_warning_under_threshold(flat, launch):
    r = launch(flat(), "complet")
    assert "⚠" not in r.stdout


# ---------------------------------------------------------------- 2-4. manifest errors -> 2


@pytest.mark.parametrize(
    "key,val",
    [
        ("complet", "cat A.out"),
        ("sortie", "pytest"),
        ("unites", {"src/": "t/"}),
        ("delta", "cat A.out"),
    ],
)
def test_flat_key_alongside_suites_exit_2(multi, launch, key, val):
    d = multi(tests={key: val})
    r = launch(d, "complet")
    assert r.returncode == 2
    assert r.stderr.startswith("atelier-tests: ") and key in r.stderr
    assert logs(d) == []


@pytest.mark.parametrize("suites", [{}, [], "x", ["A"], 3])
def test_suites_empty_or_not_an_object(multi, launch, suites):
    d = multi(suites=suites)
    r = launch(d, "complet")
    assert r.returncode == 2 and r.stderr.startswith("atelier-tests: ")
    assert logs(d) == []


def test_suites_null_exit_2(multi, launch):
    d = multi(manifest={"tests": {"suites": None}})
    assert launch(d, "complet").returncode == 2


@pytest.mark.parametrize("value", ["cat A.out", [], 3, None])
def test_suite_not_an_object(multi, launch, value):
    d = multi(suites={"A": value})
    r = launch(d, "complet")
    assert r.returncode == 2 and logs(d) == []


@pytest.mark.parametrize("name", ["a b", "a/b", "a.b", "a[b]", "a]", "", "é"])
def test_invalid_suite_name(multi, launch, name):
    d = multi(suites={name: suite("A")})
    r = launch(d, "complet")
    assert r.returncode == 2 and logs(d) == []


@pytest.mark.parametrize("name", ["A", "a_b", "a-b", "A1"])
def test_valid_suite_name(multi, launch, name):
    d = multi(suites={name: suite("A")})
    assert launch(d, "complet").returncode == 0


@pytest.mark.parametrize("mode", ["complet", "delta", "rapide"])
def test_suite_without_full_exit_2_nothing_runs(multi, launch, mode):
    s = suite("B", rapide="sh -c 'echo B >> .git/trace'")
    del s["complet"]
    d = multi(suites={"A": suite("A", complet="sh -c 'echo A >> .git/trace; cat A.out'"), "B": s})
    r = launch(d, mode)
    assert r.returncode == 2 and r.stderr.startswith("atelier-tests: ")
    assert not (d / ".git" / "trace").exists() and logs(d) == []


@pytest.mark.parametrize("key", ["ignorer", "branche_principale"])
def test_global_key_in_a_suite_exit_2(multi, launch, key):
    d = multi(suites={"A": suite("A", **{key: ["x"] if key == "ignorer" else "main"})})
    r = launch(d, "complet")
    assert r.returncode == 2 and key in r.stderr


@pytest.mark.parametrize("value", [3, ["x"], {"k": "v"}, None])
def test_unknown_non_string_key_in_a_suite(multi, launch, value):
    d = multi(suites={"A": suite("A", rapide=value)})
    r = launch(d, "complet")
    assert r.returncode == 2 and logs(d) == []


@pytest.mark.parametrize(
    "key,val",
    [
        ("unites", []),
        ("unites", "x"),
        ("delta", 3),
        ("sortie", 3),
        ("tout_si", "x"),
        ("complet", ["cat"]),
        ("complet", 3),
    ],
)
def test_type_errors_in_a_suite_exit_2_no_traceback(multi, launch, key, val):
    d = multi(suites={"A": suite("A", **{key: val})})
    r = launch(d, "complet")
    assert r.returncode == 2, r.stderr[-300:]
    assert "Traceback" not in r.stderr and logs(d) == []


@pytest.mark.parametrize(
    "key,val", [("ignorer", "x"), ("tout_si", {"a": 1}), ("branche_principale", 3)]
)
def test_type_errors_at_tests_level_exit_2(multi, launch, key, val):
    d = multi(tests={key: val})
    r = launch(d, "complet")
    assert r.returncode == 2 and "Traceback" not in r.stderr


# ---------------------------------------------------------------- 5-8. execution


def test_single_suite_multi_form(multi, launch):
    d = multi(suites={"A": suite("A")})
    r = launch(d, "complet")
    assert r.returncode == 0
    assert re.search(r"^TESTS full \[A\]: PASS", r.stdout, re.MULTILINE)
    assert "log: .git/atelier/tests-full.A.<pid>.log" in nopid(r.stdout)
    assert logs(d) == ["tests-full.A.<pid>.log"]


def test_declaration_order(multi, launch):
    suites = {n: suite(n, complet=f"sh -c 'echo {n} >> .git/trace'") for n in ["Z", "A", "M"]}
    d = multi(suites=suites)
    r = launch(d, "complet")
    assert (d / ".git" / "trace").read_text().split() == ["Z", "A", "M"]
    assert [b[1] for b in blocks(r.stdout)] == ["Z", "A", "M"]


def test_a_red_then_b_green_both_run(multi, launch):
    d = multi(files={"A.out": PYTEST_RED})
    r = launch(d, "complet")
    assert r.returncode == 1
    assert re.search(r"^TESTS full \[A\]: FAIL", r.stdout, re.MULTILINE)
    assert re.search(r"^TESTS full \[B\]: PASS", r.stdout, re.MULTILINE)
    assert r.stdout.index("[A]") < r.stdout.index("[B]")
    assert "✗" in r.stdout
    assert logs(d) == ["tests-full.A.<pid>.log", "tests-full.B.<pid>.log"]


def test_no_global_line(multi, launch):
    r = launch(multi(), "complet")
    assert len(re.findall(r"^TESTS ", r.stdout, re.MULTILINE)) == 2


def test_command_not_found_is_a_fail_not_an_exit_2(multi, launch):
    d = multi(suites={"A": suite("A", complet="command-that-does-not-exist-xyz"), "B": suite("B")})
    r = launch(d, "complet")
    assert r.returncode == 1
    assert re.search(r"^TESTS full \[A\]: FAIL", r.stdout, re.MULTILINE)
    assert re.search(r"^TESTS full \[B\]: PASS", r.stdout, re.MULTILINE)


def test_output_defaults_to_generic(multi, launch):
    s = suite("A")
    del s["sortie"]
    r = launch(multi(suites={"A": s}, files={"A.out": "nothing\n"}), "complet")
    assert r.returncode == 0 and re.search(r"^TESTS full \[A\]: PASS", r.stdout, re.MULTILINE)


def test_pytest_and_unittest_each_its_form(multi, launch):
    suites = {"P": suite("P"), "U": suite("U", sortie="unittest")}
    d = multi(
        suites=suites,
        tests={"ignorer": ["P.out", "U.out"]},
        files={"P.out": PYTEST_RED, "U.out": UNITTEST_GREEN},
    )
    r = launch(d, "complet")
    assert r.returncode == 1
    assert re.search(r"^TESTS full \[P\]: FAIL — 1 failed", r.stdout, re.MULTILINE) or re.search(
        r"^TESTS full \[P\]: FAIL — .*2 passed", r.stdout, re.MULTILINE
    )
    assert re.search(r"^TESTS full \[U\]: PASS — 2 passed", r.stdout, re.MULTILINE)


def test_unittest_red_lists_failures(multi, launch):
    output = (
        "F\n"
        + "=" * 70
        + "\nFAIL: test_x (m.C.test_x)\n"
        + "-" * 70
        + '\nTraceback (most recent call last):\n  File "/a/m.py", line 9, in test_x\n'
        "AssertionError: no\n\n" + "-" * 70 + "\nRan 1 test in 0.0s\n\nFAILED (failures=1)\n"
    )
    d = multi(
        suites={"U": suite("U", sortie="unittest")},
        tests={"ignorer": ["U.out"]},
        files={"U.out": output},
    )
    r = launch(d, "complet")
    assert r.returncode == 1
    assert "✗ m.C.test_x" in r.stdout and "/a/m.py:9" in r.stdout


# ---------------------------------------------------------------- 9-18. delta


def delta(d, launch, *args, env=None):
    return launch(d, "delta", *args, env=env)


def status(output, name):
    m = re.search(
        rf"^TESTS delta \[{name}\]: (PASS|FAIL|NOTHING TO RUN|NOT APPLICABLE)", output, re.MULTILINE
    )
    return m.group(1) if m else None


def test_delta_file_only(multi, launch, write):
    d = multi()
    write(d, {"src_A/a.py": "x\n"})
    r = delta(d, launch)
    assert r.returncode == 0
    assert status(r.stdout, "A") == "PASS" and status(r.stdout, "B") == "NOTHING TO RUN"
    assert logs(d) == ["tests-delta.A.<pid>.log"]


def test_delta_orphan_all_in_full(multi, launch, write):
    d = multi()
    write(d, {"orphan.py": "x\n"})
    r = delta(d, launch)
    assert status(r.stdout, "A") == "PASS" and status(r.stdout, "B") == "PASS"
    assert r.stdout.count("tied to no unit") == 2
    assert r.stdout.count("delta → FULL") == 2
    assert "TESTS delta [A]" in r.stdout  # the mode stays delta


def test_delta_orphans_capped_at_five(multi, launch, write):
    d = multi()
    write(d, {f"orph{i}.py": "x\n" for i in range(7)})
    r = delta(d, launch)
    line = next(line for line in r.stdout.splitlines() if "tied to no unit" in line)
    assert line.count("orph") == 5 and "…" in line


def test_delta_global_ignore_plus_file(multi, launch, write):
    d = multi()
    write(d, {"A.out": "ignore\n", "src_A/a.py": "x\n"})
    r = delta(d, launch)
    assert status(r.stdout, "A") == "PASS" and status(r.stdout, "B") == "NOTHING TO RUN"
    assert "tied to no unit" not in r.stdout


def test_delta_ignored_file_only_nothing_to_run(multi, launch, write):
    d = multi()
    write(d, {"A.out": PYTEST_GREEN + "\n"})
    r = delta(d, launch)
    assert status(r.stdout, "A") == status(r.stdout, "B") == "NOTHING TO RUN"
    assert logs(d) == []


def test_delta_all_if(multi, launch, write):
    d = multi(suites={"A": suite("A", tout_si=["conf_a/*"]), "B": suite("B")})
    write(d, {"conf_a/x": "x\n"})
    r = delta(d, launch)
    assert r.returncode == 0
    assert status(r.stdout, "A") == "PASS" and status(r.stdout, "B") == "NOTHING TO RUN"
    assert "delta → FULL" in r.stdout and "tied to no unit" not in r.stdout


def test_delta_global_all_if_all_in_full(multi, launch, write):
    d = multi(tests={"tout_si": ["conf_g/*"]})
    write(d, {"conf_g/x": "x\n"})
    r = delta(d, launch)
    assert status(r.stdout, "A") == status(r.stdout, "B") == "PASS"
    assert r.stdout.count("delta → FULL") == 2 and "all_if" in r.stdout


def test_delta_file_tied_to_two_suites(multi, launch, write):
    d = multi(
        suites={
            "A": suite("A", unites={"src/": "tests_A/"}),
            "B": suite("B", unites={"src/": "tests_B/"}),
        },
        files={"src/x.py": "x\n"},
    )
    write(d, {"src/x.py": "y\n"})
    r = delta(d, launch, "--liste")
    assert "selection [A]" in r.stdout and "tests_A/" in r.stdout
    assert "selection [B]" in r.stdout and "tests_B/" in r.stdout
    r = delta(d, launch)
    assert status(r.stdout, "A") == status(r.stdout, "B") == "PASS"


def test_delta_files_and_targets_without_duplicate_nor_b_file(multi, launch, write):
    suites = {
        "A": suite("A", delta="sh -c 'echo \"{fichiers}|{cibles}\" > .git/fa; cat A.out'"),
        "B": suite("B", delta="sh -c 'echo \"{fichiers}|{cibles}\" > .git/fb; cat B.out'"),
    }
    d = multi(suites=suites)
    write(d, {"src_A/a.py": "x\n", "src_A/a2.py": "y\n", "src_B/b.py": "z\n"})
    delta(d, launch)
    fa = (d / ".git" / "fa").read_text().strip()
    files, targets = fa.split("|")
    assert sorted(files.split()) == ["src_A/a.py", "src_A/a2.py"]
    assert targets.split() == ["tests_A/"]
    fb = (d / ".git" / "fb").read_text().strip()
    assert fb.split("|")[0].split() == ["src_B/b.py"] and "src_A" not in fb


def test_delta_targets_without_delta_template_switch_to_full(multi, launch, write):
    s = suite("A")
    del s["delta"]
    d = multi(suites={"A": s, "B": suite("B")})
    write(d, {"src_A/a.py": "x\n"})
    r = delta(d, launch)
    assert status(r.stdout, "A") == "PASS"
    assert "tests.suites.A.delta missing from the manifest" in r.stdout
    assert "delta → FULL" in r.stdout


def test_delta_null_unit_no_tests_declared(multi, launch, write):
    d = multi(
        suites={"A": suite("A", unites={"src_A/": None, "src_A/a2": "tests_A/"}), "B": suite("B")}
    )
    write(d, {"src_A/a.py": "x\n"})
    r = delta(d, launch)
    assert status(r.stdout, "A") == "NOTHING TO RUN" and "no tests declared" in r.stdout
    assert r.returncode == 0 and logs(d) == []
    write(d, {"src_A/a2.py": "x\n"})
    r = delta(d, launch)
    assert status(r.stdout, "A") == "PASS" and "no tests declared" in r.stdout


def test_delta_longest_prefix_wins(multi, launch, write):
    d = multi(suites={"A": suite("A", unites={"src_A/": "big/", "src_A/a2": "end/"})})
    write(d, {"src_A/a2.py": "x\n"})
    r = delta(d, launch, "--liste")
    assert "end/" in r.stdout and "big/" not in r.stdout


def test_delta_no_file_changed(multi, launch):
    d = multi()
    r = delta(d, launch)
    assert r.returncode == 0
    assert status(r.stdout, "A") == status(r.stdout, "B") == "NOTHING TO RUN"
    assert r.stdout.count("no file changed since") == 2
    assert logs(d) == []


def test_nothing_to_run_does_not_touch_old_log(multi, launch):
    d = multi()
    (d / ".git" / "atelier").mkdir()
    old = d / ".git" / "atelier" / "tests-delta.A.4242.log"
    old.write_text("OLD\n")
    r = delta(d, launch)
    assert status(r.stdout, "A") == "NOTHING TO RUN"
    assert old.read_text() == "OLD\n"
    assert "tests-delta.A.4242.log" not in r.stdout


def test_delta_resolved_before_execution_no_partial_execution(multi, launch, write):
    s = suite("B")
    del s["complet"]
    d = multi(suites={"A": suite("A", delta="sh -c 'echo A >> .git/trace'"), "B": s})
    write(d, {"src_A/a.py": "x\n"})
    r = delta(d, launch)
    assert r.returncode == 2 and not (d / ".git" / "trace").exists()


# ---------------------------------------------------------------- 19. named modes


def test_named_mode_in_one_only(multi, launch):
    d = multi(
        suites={
            "A": suite("A", rapide="sh -c 'cat A.out; ! grep -q FAILED A.out'"),
            "B": suite("B"),
        }
    )
    r = launch(d, "rapide")
    assert r.returncode == 0
    assert re.search(r"^TESTS rapide \[A\]: PASS", r.stdout, re.MULTILINE)
    assert re.search(
        r"^TESTS rapide \[B\]: NOT APPLICABLE — no 'rapide' key in this suite",
        r.stdout,
        re.MULTILINE,
    )
    assert logs(d) == ["tests-rapide.A.<pid>.log"]


def test_named_mode_exit_per_suite(multi, launch):
    d = multi(
        suites={
            "A": suite("A", rapide="sh -c 'cat A.out; ! grep -q FAILED A.out'"),
            "B": suite("B"),
        },
        files={"A.out": PYTEST_RED},
    )
    assert launch(d, "rapide").returncode == 1


def test_named_mode_nowhere_exit_2(multi, launch):
    r = launch(multi(), "rapide")
    assert r.returncode == 2 and r.stderr.startswith("atelier-tests: ")


def test_output_is_not_a_mode_in_multi(multi, launch):
    assert launch(multi(), "sortie").returncode == 2


# ---------------------------------------------------------------- 20. --list


def test_list_multi_pairs_and_nothing_executed(multi, launch, write):
    s = suite("B", rapide="cat B.out")
    d = multi(suites={"A": suite("A", complet="sh -c 'echo A >> .git/trace'"), "B": s})
    write(d, {"src_A/a.py": "x\n"})
    r = launch(d, "delta", "--liste")
    assert r.returncode == 0 and not (d / ".git" / "trace").exists() and logs(d) == []
    assert re.search(r"^command  \[A\]: .+", r.stdout, re.MULTILINE)
    assert re.search(r"^selection \[A\]: ", r.stdout, re.MULTILINE)
    assert re.search(r"^command  \[B\]: (\(nothing\)|.+)", r.stdout, re.MULTILINE)
    assert r.stdout.index("[A]") < r.stdout.index("[B]")


def test_list_nothing_to_run_shows_its_selection(multi, launch, write):
    d = multi()
    write(d, {"src_A/a.py": "x\n"})
    r = launch(d, "delta", "--liste")
    assert re.search(r"^command  \[B\]: \(nothing\)", r.stdout, re.MULTILINE)
    assert re.search(r"^selection \[B\]: ", r.stdout, re.MULTILINE)


def test_list_not_applicable_nothing_only(multi, launch):
    d = multi(
        suites={
            "A": suite("A", rapide="sh -c 'cat A.out; ! grep -q FAILED A.out'"),
            "B": suite("B"),
        }
    )
    r = launch(d, "rapide", "--liste")
    assert r.returncode == 0
    assert re.search(r"^command  \[B\]: \(nothing\)", r.stdout, re.MULTILINE)
    assert not re.search(r"^selection \[B\]", r.stdout, re.MULTILINE)


# ---------------------------------------------------------------- 21-22. --suite and -- args


def test_suite_restricted(multi, launch):
    d = multi()
    r = launch(d, "complet", "--suite", "B")
    assert r.returncode == 0
    assert [b[1] for b in blocks(r.stdout)] == ["B"] and logs(d) == ["tests-full.B.<pid>.log"]


def test_suite_unknown_exit_2(multi, launch):
    r = launch(multi(), "complet", "--suite", "Z")
    assert r.returncode == 2 and r.stderr.startswith("atelier-tests: ") and "Z" in r.stderr


def test_suite_on_flat_manifest_exit_2(flat, launch):
    r = launch(flat(), "complet", "--suite", "A")
    assert r.returncode == 2 and "TESTS" not in r.stdout


def test_suite_on_suite_without_mode_exit_2(multi, launch):
    d = multi(
        suites={
            "A": suite("A", rapide="sh -c 'cat A.out; ! grep -q FAILED A.out'"),
            "B": suite("B"),
        }
    )
    assert launch(d, "rapide", "--suite", "B").returncode == 2


def test_args_without_suite_with_two_suites_exit_2(multi, launch):
    d = multi(suites={"A": suite("A", complet="sh -c 'echo A >> .git/trace'"), "B": suite("B")})
    r = launch(d, "complet", "--", "-x")
    assert r.returncode == 2
    assert "-- args requires --suite when several suites run" in r.stderr
    assert not (d / ".git" / "trace").exists()


def test_args_with_suite_appended_to_command(multi, launch):
    d = multi(
        suites={
            "A": suite("A", complet="sh -c 'echo \"$@\" > .git/args; cat A.out' x"),
            "B": suite("B"),
        }
    )
    r = launch(d, "complet", "--suite", "A", "--", "-k", "pattern")
    assert r.returncode == 0
    assert (d / ".git" / "args").read_text().split() == ["-k", "pattern"]


def test_args_single_suite_actually_run(multi, launch, write):
    d = multi(
        suites={
            "A": suite("A", delta="sh -c 'echo \"$@\" > .git/args; cat A.out' x"),
            "B": suite("B"),
        }
    )
    write(d, {"src_A/a.py": "x\n"})
    r = launch(d, "delta", "--", "-v")
    assert r.returncode == 0, r.stderr
    assert (d / ".git" / "args").read_text().split() == ["-v"]


# ---------------------------------------------------------------- 23. CI


def test_ci_dumps_only_the_red_suite_log(multi, launch):
    d = multi(files={"A.out": PYTEST_RED + "MARK_A\n", "B.out": PYTEST_GREEN + "MARK_B\n"})
    r = launch(d, "complet", env={"CI": "1"})
    assert r.returncode == 1
    assert "---- full log [A] ----" in r.stdout
    assert "MARK_A" in r.stdout and "MARK_B" not in r.stdout
    assert "full log [B]" not in r.stdout


def test_outside_ci_never_dumps(multi, launch):
    d = multi(files={"A.out": PYTEST_RED + "MARK_A\n"})
    r = launch(d, "complet")
    assert r.returncode == 1 and "MARK_A" not in r.stdout and "full log" not in r.stdout


# ---------------------------------------------------------------- 28-29. durations and warning (in process)


def call(at, argv):
    try:
        code = at.main(argv)
    except SystemExit as e:
        code = e.code
    return 0 if code is None else code


@pytest.fixture
def in_process(load, monkeypatch, capsys):
    at = load("templates/atelier-tests.py", "atelier_tests_proc")

    def _run(d, argv, slow_threshold=None, warning_threshold=None):
        monkeypatch.chdir(d)
        if slow_threshold is not None:
            monkeypatch.setattr(at, "SLOW_THRESHOLD", slow_threshold)
        if warning_threshold is not None:
            monkeypatch.setattr(at, "WARNING_THRESHOLD", warning_threshold)
        code = call(at, argv)
        return code, capsys.readouterr().out

    return at, _run, monkeypatch


def test_slowest_three_longest_descending_even_green(multi, in_process):
    _at, run, _ = in_process
    d = multi(suites={"A": suite("A")}, files={"A.out": PYTEST_DURATIONS})
    code, out = run(d, ["complet"], slow_threshold=0)
    assert code == 0 and "PASS" in out
    line = next(x for x in out.splitlines() if x.startswith("  slowest:"))
    assert line == (
        "  slowest: 9.0s tests/t.py::test_slow ; 5.0s tests/t.py::test_medium ;"
        " 3.0s tests/t.py::test_small"
    )


def test_slowest_fewer_than_three_available(multi, in_process):
    _at, run, _ = in_process
    output = "====== slowest 2 durations ======\n2.00s call     t.py::a\n1.00s call     t.py::b\n2 passed in 3s\n"
    d = multi(suites={"A": suite("A")}, files={"A.out": output})
    _, out = run(d, ["complet"], slow_threshold=0)
    line = next(x for x in out.splitlines() if x.startswith("  slowest:"))
    assert line == "  slowest: 2.0s t.py::a ; 1.0s t.py::b"


def test_slowest_durations_unavailable(multi, in_process):
    _at, run, _ = in_process
    d = multi(suites={"A": suite("A", sortie="generique")}, files={"A.out": "nothing\n"})
    _, out = run(d, ["complet"], slow_threshold=0)
    assert "  slowest: durations unavailable (output 'generique')" in out


def test_slowest_pytest_without_durations_unavailable(multi, in_process):
    _at, run, _ = in_process
    d = multi(suites={"A": suite("A")})
    _, out = run(d, ["complet"], slow_threshold=0)
    assert "  slowest: durations unavailable (output 'pytest')" in out


def test_no_slowest_under_threshold(multi, in_process):
    _at, run, _ = in_process
    d = multi(suites={"A": suite("A")}, files={"A.out": PYTEST_DURATIONS})
    _, out = run(d, ["complet"])
    assert "slowest" not in out


def test_slowest_flat_too(flat, in_process):
    _at, run, _ = in_process
    d = flat(files={"out.txt": PYTEST_DURATIONS})
    _, out = run(d, ["complet"], slow_threshold=0)
    assert "  slowest: 9.0s tests/t.py::test_slow" in out


def test_constants_contract(load):
    at = load("templates/atelier-tests.py", "atelier_tests_const")
    assert (at.SLOW_THRESHOLD, at.SLOWEST_COUNT, at.WARNING_THRESHOLD) == (30, 3, 90)


def clock(step):
    t = {"v": 1000.0}

    def _time():
        t["v"] += step
        return t["v"]

    return SimpleNamespace(time=_time, sleep=lambda s: None)


def test_warning_two_suites_50s_single_line_at_the_end(multi, in_process):
    at, run, mp = in_process
    mp.setattr(at, "time", clock(50.0))
    d = multi()
    code, out = run(d, ["complet"])
    assert code == 0
    lines = out.splitlines()
    warnings = [x for x in lines if "⚠" in x]
    assert len(warnings) == 1 and lines[-1] == warnings[0]
    assert re.fullmatch(
        r"⚠ \d+\.\ds: the Bash timeout is 120 s — run it in the background or hand the command back",
        warnings[0],
    )
    assert "100.0s" in warnings[0]  # sum of the suites' durations (implementer's assumption)


def test_no_warning_at_90s_or_less(multi, in_process):
    at, run, mp = in_process
    mp.setattr(at, "time", clock(30.0))  # 2 suites x 30 s = 60 s
    _, out = run(multi(), ["complet"])
    assert "⚠" not in out


def test_warning_holds_even_if_nothing_is_long_per_suite(multi, in_process):
    at, run, mp = in_process
    mp.setattr(at, "time", clock(50.0))
    _, out = run(multi(), ["complet"])
    assert out.count("slowest:") == 2  # each 50 s suite >= 30 s announces its slowest (unavailable)


# ---------------------------------------------------------------- findings 6 to 11 (validation, exit 2)


def trace(name="A"):
    return f"sh -c 'echo {name} >> .git/trace'"


def refused(d, r, pattern=None):
    """exit 2, prefixed stderr, nothing ran, no log."""
    assert r.returncode == 2
    assert r.stderr.startswith("atelier-tests: ")
    assert pattern is None or pattern in r.stderr
    assert "TESTS" not in r.stdout
    assert not (d / ".git" / "trace").exists()
    assert logs(d) == []


def test_duplicated_suite_exit_2_no_execution(multi, launch):
    # #6: json.load kept the last one, the first (red) one did not run
    raw = (
        '{"tests": {"ignorer": ["A.out", "B.out"], "branche_principale": "main", "suites": {'
        '"a": {"complet": "sh -c \'echo a >> .git/trace; exit 1\'"}, '
        '"a": {"complet": "sh -c \'echo a2 >> .git/trace\'"}, '
        '"b": {"complet": "sh -c \'echo b >> .git/trace\'"}'
        "}}}"
    )
    d = multi(manifest=raw)
    refused(d, launch(d, "complet"), "a")


def test_duplicate_under_tests_in_suites_form_exit_2(multi, launch):
    # #13: refusing duplicates holds for the whole `tests` in suites form, not
    # only for the children of `suites`
    raw = (
        '{"tests": {"ignorer": ["A.out"], "branche_principale": "nonexistent", '
        '"branche_principale": "main", "suites": {"a": {'
        '"complet": "sh -c \'exit 1\'", "complet": "sh -c \'echo ok\'"}}}}'
    )
    d = multi(manifest=raw)
    refused(d, launch(d, "complet"))


def test_duplicate_key_flat_last_value_wins(repo, launch):
    # backward compat: in flat form, a duplicate stays accepted (as at HEAD)
    raw = (
        '{"tests": {"complet": "sh -c \'exit 1\'", "complet": "sh -c \'echo ok\'", '
        '"branche_principale": "main"}}'
    )
    d = repo({"README": "x\n"}, manifest=raw)
    r = launch(d, "complet")
    assert r.returncode == 0, r.stderr
    assert re.search(r"^TESTS full: PASS", r.stdout, re.MULTILINE)
    assert "[" not in r.stdout


@pytest.mark.parametrize("empty", [" ", "\t", "  \n "])
def test_full_blank_exit_2(multi, launch, empty):
    # #7: `bash -lc " "` returns 0, hence a lying PASS
    d = multi(suites={"A": suite("A", complet=empty), "B": suite("B", complet=trace("B"))})
    refused(d, launch(d, "complet"))


def test_full_empty_exit_2(multi, launch):
    d = multi(suites={"A": suite("A", complet=""), "B": suite("B", complet=trace("B"))})
    refused(d, launch(d, "complet"))


@pytest.mark.parametrize("empty", ["", " ", "\t"])
def test_named_mode_empty_or_blank_exit_2(multi, launch, empty):
    # #7 / #8: an empty mode key is neither absent (NOT APPLICABLE) nor runnable
    d = multi(
        suites={
            "A": suite("A", rapide=empty, complet=trace("A")),
            "B": suite("B", rapide=trace("B")),
        }
    )
    refused(d, launch(d, "rapide"))
    # validation happens when reading the manifest: it holds for every mode
    refused(d, launch(d, "complet"))


def test_suite_repeated_exit_2_no_execution(multi, launch):
    # #9: only the last one ran, silently
    d = multi(suites={"A": suite("A", complet=trace("A")), "B": suite("B", complet=trace("B"))})
    r = launch(d, "complet", "--suite", "A", "--suite", "B")
    refused(d, r, "--suite")


def test_suite_repeated_same_name_exit_2(multi, launch):
    d = multi(suites={"A": suite("A", complet=trace("A")), "B": suite("B")})
    refused(d, launch(d, "complet", "--suite", "A", "--suite", "A"))


def test_output_unknown_in_suites_exit_2(multi, launch):
    # #11
    d = multi(suites={"A": suite("A", sortie="pytes", complet=trace("A")), "B": suite("B")})
    refused(d, launch(d, "complet"), "pytes")


def test_unknown_output_flat_stays_accepted(flat, launch):
    # #11: backward compat, the flat form does not change
    d = flat(tests={"sortie": "pytes"})
    r = launch(d, "complet")
    assert r.returncode == 0
    assert "count not recognised" in r.stdout


# ---------------------------------------------------------------- #12 to #17 (adversarial 1)


@pytest.mark.parametrize("value", ["exit 1", None])
def test_suites_key_not_an_object_stays_flat_form(flat, launch, value):
    # #12: `suites` as a string or null is a mode key / dead data in flat form
    d = flat(tests={"suites": value})
    r = launch(d, "complet")
    assert r.returncode == 0, r.stderr
    assert re.search(r"^TESTS full: PASS", r.stdout, re.MULTILINE)
    assert "[" not in r.stdout


def test_suites_key_string_is_a_flat_mode(repo, launch):
    d = repo({"README": "x\n"}, manifest={"tests": {"complet": "echo fine", "suites": "exit 1"}})
    r = launch(d, "complet")
    assert r.returncode == 0, r.stderr
    assert "TESTS full: PASS" in r.stdout and "[" not in r.stdout


def test_suites_empty_object_exit_2(repo, launch):
    d = repo({"README": "x\n"}, manifest={"tests": {"complet": "echo fine", "suites": {}}})
    refused(d, launch(d, "complet"))


DUPLICATES = {
    "suites": (
        '{"tests": {"ignorer": ["A.out"], "suites": {"red": {"complet": "sh -c \'echo r >> .git/trace\'"}}, '
        '"suites": {"green": {"complet": "sh -c \'echo v >> .git/trace\'"}}}}'
    ),
    "tests": (
        '{"tests": {"suites": {"a": {"complet": "sh -c \'echo a >> .git/trace\'"}}}, '
        '"tests": {"suites": {"b": {"complet": "sh -c \'echo b >> .git/trace\'"}}}}'
    ),
    "complet": (
        '{"tests": {"suites": {"a": {"complet": "sh -c \'echo x >> .git/trace; exit 1\'", '
        '"complet": "sh -c \'echo y >> .git/trace\'"}}}}'
    ),
    "unites": (
        '{"tests": {"suites": {"a": {"complet": "sh -c \'echo a >> .git/trace\'", '
        '"delta": "sh -c \'echo d >> .git/trace\' # {cibles}", '
        '"unites": {"src/": "tests/", "src/": null}}}}}'
    ),
}


@pytest.mark.parametrize("case", sorted(DUPLICATES))
@pytest.mark.parametrize("mode", ["complet", "delta"])
def test_duplicate_in_suites_form_exit_2_without_execution(repo, launch, write, case, mode):
    # #13: repeated suites / tests / complet / units prefix
    d = repo({"src/m.py": "1\n", "tests/t.py": "1\n"}, manifest=DUPLICATES[case])
    write(d, {"src/m.py": "2\n"})
    refused(d, launch(d, mode))


def test_delta_blank_in_form_suites_exit_2(multi, launch, write):
    # #14: `" "` would make a false PASS (bash -lc " " returns 0)
    d = multi(suites={"a": suite("a", delta=" "), "B": suite("B", complet=trace("B"))})
    write(d, {"src_a/m.py": "2\n"})
    refused(d, launch(d, "delta"))
    refused(d, launch(d, "complet"))


@pytest.mark.parametrize("name, code", [("x" * 64, 0), ("x" * 65, 2)])
def test_suite_name_max_length(multi, launch, name, code):
    # #17: "tests-<mode>.<name>.log" must fit in 255; 64 accepted, 65 refused
    d = multi(suites={"a": suite("a", complet=trace("a")), name: {"complet": "true"}})
    r = launch(d, "complet")
    if code == 2:
        refused(d, r)
        assert "Traceback" not in r.stderr
    else:
        assert r.returncode == 0, r.stderr
        assert len(blocks(r.stdout)) == 2


@pytest.mark.parametrize("n, code", [(64, 0), (65, 2)])
def test_mode_key_max_length(multi, launch, n, code):
    d = multi(suites={"a": suite("a", complet=trace("a"), **{"m" * n: "true"})})
    r = launch(d, "complet")
    if code == 2:
        refused(d, r)
        assert "Traceback" not in r.stderr
    else:
        assert r.returncode == 0, r.stderr


# ---------------------------------------------------------------- edges: depth, length in bytes


def test_units_nested_1100_levels_exit_2_without_traceback(multi, launch):
    # #20: recursive duplicates_under -> RecursionError, exit 1
    depth = {}
    for _ in range(1100):
        depth = {"x": depth}
    d = multi(suites={"A": suite("A", unites=depth)})
    r = launch(d, "complet")
    assert r.returncode == 2 and logs(d) == []
    assert r.stderr.startswith("atelier-tests: ")
    assert "Traceback" not in r.stderr


def test_json_very_deep_exit_2_without_traceback(multi, launch):
    # beyond the recursion limit of json.load itself
    d = multi()
    depth = 200_000
    (d / ".claude" / "project.json").write_text(
        '{"tests": {"suites": {"A": {"unites": ' + '{"x":' * depth + "{}" + "}" * depth + "}}}}"
    )
    r = launch(d, "complet")
    assert r.returncode == 2
    assert "Traceback" not in r.stderr
    assert r.stderr.startswith("atelier-tests: ")
    assert "nesting" in r.stderr


def test_mode_key_cjk_64_chars_exit_2_before_execution(multi, launch):
    # #21: 64 characters but 192 bytes > file name limit
    mode = "漢" * 64
    d = multi(suites={"A": suite("A", **{mode: "true"}), "B": suite("B")})
    r = launch(d, mode)
    assert r.returncode == 2 and logs(d) == []
    assert "OSError" not in r.stderr and "Traceback" not in r.stderr
    assert r.stderr.startswith("atelier-tests: ")


def test_mode_key_64_ascii_bytes_accepted(multi, launch):
    mode = "m" * 64
    d = multi(suites={"A": suite("A", **{mode: "true"}), "B": suite("B", **{mode: "true"})})
    r = launch(d, mode)
    assert r.returncode == 0, r.stderr


# ------------------------------------------- F2 / F3: English keys and mode alias, suites form


def english_suite(name, **kw):
    """`suite()` with the English keys only (D2)."""
    cat = f"sh -c 'cat {name}.out; ! grep -q FAILED {name}.out'"
    s = {
        "full": cat,
        "output": "pytest",
        "delta": f"{cat} # {{cibles}}",
        "units": {f"src_{name}/": f"tests_{name}/"},
    }
    s.update(kw)
    return s


@pytest.fixture
def english_multi(multi):
    def _english(suites=None, **tests):
        if suites is None:
            suites = {"A": english_suite("A"), "B": english_suite("B")}
        conf = {"suites": suites, "ignore": ["A.out", "B.out"], "main_branch": "main"}
        conf.update(tests)
        return multi(manifest={"tests": conf})

    return _english


@pytest.mark.parametrize("mode", ["full", "complet"])
def test_f2_english_suites_full_under_both_mode_names(english_multi, launch, mode):
    d = english_multi()
    r = launch(d, mode)
    assert r.returncode == 0, r.stdout + r.stderr
    assert [b[:2] for b in blocks(r.stdout)] == [("full", "A"), ("full", "B")]
    assert re.search(
        r"^TESTS full \[A\]: PASS — 3 passed, 0 failed, 0 skipped \(", r.stdout, re.MULTILINE
    )
    assert "  log: .git/atelier/tests-full.A.<pid>.log" in nopid(r.stdout).splitlines()
    assert logs(d) == ["tests-full.A.<pid>.log", "tests-full.B.<pid>.log"]


@pytest.mark.parametrize("mode", ["full", "complet"])
def test_f3_former_suite_with_only_complet_serves_full(multi, launch, mode):
    # A manifest from before D2 only has `complet` in each suite.
    r = launch(multi(), mode)
    assert r.returncode == 0, r.stdout + r.stderr
    assert [b[:2] for b in blocks(r.stdout)] == [("full", "A"), ("full", "B")]


def test_f2_english_suites_delta_units_and_ignore(english_multi, launch, write):
    d = english_multi()
    write(d, {"src_A/a.py": "x\n", "A.out": PYTEST_GREEN + "\n"})
    r = delta(d, launch)
    assert r.returncode == 0, r.stderr
    assert status(r.stdout, "A") == "PASS" and status(r.stdout, "B") == "NOTHING TO RUN"
    assert "tied to no unit" not in r.stdout


def test_f2_english_suite_all_if(english_multi, launch, write):
    d = english_multi(
        suites={"A": english_suite("A", all_if=["conf_a/*"]), "B": english_suite("B")}
    )
    write(d, {"conf_a/x": "x\n"})
    r = delta(d, launch)
    assert status(r.stdout, "A") == "PASS" and status(r.stdout, "B") == "NOTHING TO RUN"
    assert "delta → FULL: conf_a/x touched (all_if: conf_a/*)" in r.stdout


def test_f2_english_global_all_if(english_multi, launch, write):
    d = english_multi(all_if=["conf_g/*"])
    write(d, {"conf_g/x": "x\n"})
    r = delta(d, launch)
    assert status(r.stdout, "A") == status(r.stdout, "B") == "PASS"
    assert r.stdout.count("delta → FULL: conf_g/x touched (all_if: conf_g/*)") == 2


def test_f2_english_output_unknown_in_suite_names_the_written_key(english_multi, launch):
    d = english_multi(suites={"A": english_suite("A", output="pytes"), "B": english_suite("B")})
    r = launch(d, "full")
    refused(d, r)
    assert r.stderr == (
        "atelier-tests: tests.suites.A.output 'pytes' unknown "
        "(forms: cargo, pytest, go, unittest, generic).\n"
    )


def test_f2_former_sortie_unknown_in_suite_names_the_written_key(multi, launch):
    d = multi(suites={"A": suite("A", sortie="pytes"), "B": suite("B")})
    r = launch(d, "complet")
    refused(d, r)
    assert r.stderr == (
        "atelier-tests: tests.suites.A.sortie 'pytes' unknown "
        "(forms: cargo, pytest, go, unittest, generic).\n"
    )


@pytest.mark.parametrize("value", ["generic", "generique"])
def test_f2_generic_output_in_suite_both_spellings(english_multi, launch, value):
    d = english_multi(suites={"A": english_suite("A", output=value)})
    r = launch(d, "full")
    assert r.returncode == 0, r.stderr
    assert f"count not recognised (output '{value}')" in r.stdout


def test_f2_english_suite_without_full_names_full(english_multi, launch):
    s = english_suite("B")
    del s["full"]
    d = english_multi(suites={"A": english_suite("A"), "B": s})
    r = launch(d, "full")
    refused(d, r)
    assert r.stderr == (
        "atelier-tests: tests.suites.B.full missing: each suite declares its full command.\n"
    )


@pytest.mark.parametrize("key", ["ignore", "main_branch"])
def test_f2_english_global_key_in_a_suite_exit_2(english_multi, launch, key):
    s = english_suite("A", **{key: ["x"] if key == "ignore" else "main"})
    d = english_multi(suites={"A": s})
    r = launch(d, "full")
    refused(d, r)
    assert key in r.stderr


SUITE_PAIRS = [
    ("full", "complet", "sh -c 'echo A >> .git/trace'"),
    ("output", "sortie", "pytest"),
    ("units", "unites", {"src_A/": "tests_A/"}),
    ("all_if", "tout_si", ["conf/*"]),
]


@pytest.mark.parametrize("mode", ["full", "complet", "delta"])
@pytest.mark.parametrize("new,old,value", SUITE_PAIRS, ids=[p[0] for p in SUITE_PAIRS])
def test_f2_both_spellings_in_a_suite_exit_2_naming_both(
    multi, launch, write, new, old, value, mode
):
    a = {"full": trace("A"), "delta": trace("A") + " # {cibles}"}
    a[new] = value
    a[old] = value
    d = multi(suites={"A": a, "B": suite("B", complet=trace("B"))})
    write(d, {"src_A/a.py": "x\n"})
    r = launch(d, mode)
    refused(d, r)
    assert r.stderr == (
        f"atelier-tests: manifest error — both 'tests.suites.A.{new}' and "
        f"'tests.suites.A.{old}' are set; keep only 'tests.suites.A.{new}'\n"
    )


TESTS_LEVEL_PAIRS = [
    ("ignore", "ignorer", ["A.out"]),
    ("main_branch", "branche_principale", "main"),
    ("all_if", "tout_si", ["conf/*"]),
]


@pytest.mark.parametrize("mode", ["full", "delta"])
@pytest.mark.parametrize("new,old,value", TESTS_LEVEL_PAIRS, ids=[p[0] for p in TESTS_LEVEL_PAIRS])
def test_f2_both_spellings_at_tests_level_with_suites_exit_2(multi, launch, new, old, value, mode):
    suites = {"A": suite("A", complet=trace("A")), "B": suite("B", complet=trace("B"))}
    conf = {"suites": suites, new: value, old: value}
    d = multi(manifest={"tests": conf})
    r = launch(d, mode)
    refused(d, r)
    assert r.stderr == (
        f"atelier-tests: manifest error — both 'tests.{new}' and 'tests.{old}' are set; "
        f"keep only 'tests.{new}'\n"
    )


def test_f2_conflict_in_a_later_suite_refuses_before_any_suite_runs(multi, launch):
    b = {"full": trace("B"), "complet": trace("B")}
    d = multi(suites={"A": suite("A", complet=trace("A")), "B": b})
    r = launch(d, "complet")
    refused(d, r, "both 'tests.suites.B.full' and 'tests.suites.B.complet'")


@pytest.mark.parametrize("option", ["--list", "--liste"])
def test_d3b_list_suites_form_exact_lines(multi, launch, write, option):
    d = multi()
    write(d, {"src_A/a.py": "x\n"})
    r = launch(d, "delta", option)
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    cat_a = "sh -c 'cat A.out; ! grep -q FAILED A.out'"
    assert lines[0] == f"command  [A]: {cat_a} # tests_A/"
    assert re.fullmatch(r"selection \[A\]: 1 file\(s\) since main@[0-9a-f]{7} → tests_A/", lines[1])
    assert lines[2] == "command  [B]: (nothing)"
    # The selection counts every touched file; B has no target among them.
    assert re.fullmatch(r"selection \[B\]: 1 file\(s\) since main@[0-9a-f]{7}", lines[3])
    assert len(lines) == 4
    assert logs(d) == []


def test_d3b_list_not_applicable_suite_says_nothing(multi, launch):
    d = multi(suites={"A": suite("A", rapide="true"), "B": suite("B")})
    r = launch(d, "rapide", "--list")
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["command  [A]: true", "command  [B]: (nothing)"]


def test_d3_nothing_to_run_and_not_applicable_exact_lines(multi, launch):
    d = multi(suites={"A": suite("A", rapide="true"), "B": suite("B")})
    r = launch(d, "rapide")
    assert (
        "TESTS rapide [B]: NOT APPLICABLE — no 'rapide' key in this suite" in r.stdout.splitlines()
    )
    r = launch(d, "delta")
    assert re.search(
        r"^TESTS delta \[A\]: NOTHING TO RUN — no file changed since main@[0-9a-f]{7}$",
        r.stdout,
        re.MULTILINE,
    )
