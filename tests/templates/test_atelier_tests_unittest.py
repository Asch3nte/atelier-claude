"""Contract of the `unittest` reader and of the durations (batch 1a, cases 25, 26,
28, 30).

The outputs are real (python3 -m unittest, 3.14), frozen as data (the throwaway
modules' names are kept as captured); the old formats (< 3.11) are hand-written.
"""

import pytest


@pytest.fixture
def at(load):
    return load("templates/atelier-tests.py", "atelier_tests_unittest")


SEP_E = "=" * 70
SEP_T = "-" * 70

# Real output: 3 failures (2 of them subtests), 1 error, 1 skipped, 1 xfail, 1 unexpected success.
MIXED = f"""EF.sFFxu
{SEP_E}
ERROR: test_err (mod_ut.C.test_err)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_ut.py", line 7, in test_err
    def test_err(self): f(1)
                        ~^^^
  File "/x/mod_ut.py", line 2, in f
    def f(x): return g(x)
                     ~^^^
  File "/x/mod_ut.py", line 3, in g
    def g(x): raise ValueError("boum")
              ^^^^^^^^^^^^^^^^^^^^^^^^
ValueError: boum

{SEP_E}
FAIL: test_fail (mod_ut.C.test_fail)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_ut.py", line 6, in test_fail
    def test_fail(self): self.assertEqual(1, 2)
                         ~~~~~~~~~~~~~~~~^^^^^^
AssertionError: 1 != 2

{SEP_E}
FAIL: test_sub (mod_ut.C.test_sub) (i=0)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_ut.py", line 16, in test_sub
    with self.subTest(i=i): self.assertEqual(i, 5)
                            ~~~~~~~~~~~~~~~~^^^^^^
AssertionError: 0 != 5

{SEP_E}
FAIL: test_sub (mod_ut.C.test_sub) (i=1)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_ut.py", line 16, in test_sub
    with self.subTest(i=i): self.assertEqual(i, 5)
                            ~~~~~~~~~~~~~~~~^^^^^^
AssertionError: 1 != 5

{SEP_E}
UNEXPECTED SUCCESS: test_xs (mod_ut.C.test_xs)
{SEP_T}
Ran 7 tests in 0.001s

FAILED (failures=3, errors=1, skipped=1, expected failures=1, unexpected successes=1)
""".splitlines()

DURATIONS = f"""..s
Slowest test durations
{SEP_T}
0.020s     test_a (mod_ok.C.test_a)

(durations < 0.001s were hidden; use -v to show these durations)
{SEP_T}
Ran 3 tests in 0.020s

OK (skipped=1)
""".splitlines()

NO_TESTS = f"""
{SEP_T}
Ran 0 tests in 0.000s

NO TESTS RAN
""".splitlines()

VERBOSE = f"""test_a (mod_ok.C.test_a) ... ok
test_b (mod_ok.C.test_b) ... ok
test_c (mod_ok.C.test_c) ... skipped 'x'

{SEP_T}
Ran 3 tests in 0.020s

OK (skipped=1)
""".splitlines()


def total(at, lines):
    return at.read_unittest(lines)[0]


# ---------------------------------------------------------------- summaries (case 25)


def test_ok_simple(at):
    assert total(at, ["..", SEP_T, "Ran 2 tests in 0.001s", "", "OK"]) == {
        "passed": 2,
        "failed": 0,
        "skipped": 0,
    }


def test_ok_with_skipped(at):
    lines = [SEP_T, "Ran 5 tests in 0.1s", "", "OK (skipped=2, expected failures=1)"]
    assert total(at, lines) == {"passed": 2, "failed": 0, "skipped": 3}


def test_ran_single_test_singular(at):
    assert total(at, [SEP_T, "Ran 1 test in 0.000s", "", "OK"]) == {
        "passed": 1,
        "failed": 0,
        "skipped": 0,
    }


@pytest.mark.parametrize(
    "status",
    [
        "FAILED (failures=1, errors=2, skipped=1)",
        "FAILED (skipped=1, errors=2, failures=1)",
        "FAILED (errors=2, skipped=1, failures=1)",
    ],
)
def test_failed_counter_order_indifferent(at, status):
    t = total(at, [SEP_T, "Ran 10 tests in 0.1s", "", status])
    assert t == {"passed": 6, "failed": 3, "skipped": 1}


def test_failed_counter_optional_missing(at):
    t = total(at, [SEP_T, "Ran 4 tests in 0.1s", "", "FAILED (errors=1)"])
    assert t == {"passed": 3, "failed": 1, "skipped": 0}


def test_unexpected_successes_count_as_failures(at):
    t = total(at, [SEP_T, "Ran 4 tests in 0.1s", "", "FAILED (unexpected successes=2)"])
    assert t == {"passed": 2, "failed": 2, "skipped": 0}


def test_expected_failures_count_as_skipped(at):
    t = total(at, [SEP_T, "Ran 4 tests in 0.1s", "", "FAILED (failures=1, expected failures=2)"])
    assert t == {"passed": 1, "failed": 1, "skipped": 2}


def test_real_mixed_output(at):
    # 7 Ran, failed 3+1+1 = 5, skipped 1+1 = 2 -> floor at 0
    assert total(at, MIXED) == {"passed": 0, "failed": 5, "skipped": 2}


def test_errors_above_ran_floor_at_zero(at):
    t = total(at, [SEP_T, "Ran 1 test in 0.0s", "", "FAILED (errors=3)"])
    assert t == {"passed": 0, "failed": 3, "skipped": 0}


def test_no_tests_ran(at):
    assert total(at, NO_TESTS) == {"passed": 0, "failed": 0, "skipped": 0}


def test_without_ran_total_is_none(at):
    assert at.read_unittest(["nothing recognisable", "OK"]) == (None, [], [])


def test_empty(at):
    assert at.read_unittest([]) == (None, [], [])


def test_verbose_output_ok_lines_ignored(at):
    assert at.read_unittest(VERBOSE) == ({"passed": 2, "failed": 0, "skipped": 1}, [], [])


def test_durations_output_ok(at):
    assert at.read_unittest(DURATIONS) == ({"passed": 2, "failed": 0, "skipped": 1}, [], [])


def test_last_status_line_wins(at):
    lines = [
        SEP_T,
        "Ran 3 tests in 0.1s",
        "",
        "FAILED (failures=1)",
        SEP_T,
        "Ran 3 tests in 0.1s",
        "",
        "OK",
    ]
    assert total(at, lines) == {"passed": 3, "failed": 0, "skipped": 0}


def test_ran_without_status_all_passed(at):
    assert total(at, [SEP_T, "Ran 3 tests in 0.1s"]) == {"passed": 3, "failed": 0, "skipped": 0}


def test_total_keys_exact(at):
    assert set(total(at, VERBOSE)) == {"passed", "failed", "skipped"}


# ---------------------------------------------------------------- failures (case 26)


def test_real_failures_names_and_details(at):
    _, failures, comp = at.read_unittest(MIXED)
    assert comp == []
    assert failures == [
        ("mod_ut.C.test_err", "", ["/x/mod_ut.py:3", "ValueError: boum"]),
        ("mod_ut.C.test_fail", "", ["/x/mod_ut.py:6", "AssertionError: 1 != 2"]),
        ("mod_ut.C.test_sub (i=0)", "", ["/x/mod_ut.py:16", "AssertionError: 0 != 5"]),
        ("mod_ut.C.test_sub (i=1)", "", ["/x/mod_ut.py:16", "AssertionError: 1 != 5"]),
    ]


def test_last_file_block_wins(at):
    # The real ERROR block has 3 Files: the reported location is the last one (mod_ut.py:3).
    _, failures, _ = at.read_unittest(MIXED)
    assert failures[0][2][0].endswith("mod_ut.py:3")


def test_old_format_id_without_method(at):
    lines = [
        SEP_E,
        "FAIL: test_x (mod.Cls)",
        SEP_T,
        "Traceback (most recent call last):",
        '  File "/a/mod.py", line 9, in test_x',
        "AssertionError: no",
        "",
        SEP_T,
        "Ran 1 test in 0.0s",
        "",
        "FAILED (failures=1)",
    ]
    _, failures, _ = at.read_unittest(lines)
    assert failures == [("mod.Cls.test_x", "", ["/a/mod.py:9", "AssertionError: no"])]


def test_new_format_id_finished_by_method(at):
    lines = [
        SEP_E,
        "FAIL: test_x (mod.Cls.test_x)",
        SEP_T,
        "Traceback:",
        '  File "/a/mod.py", line 9, in test_x',
        "AssertionError: no",
        "",
        SEP_T,
        "Ran 1 test in 0.0s",
        "",
        "FAILED (failures=1)",
    ]
    assert at.read_unittest(lines)[1][0][0] == "mod.Cls.test_x"


def test_duplicate_in_head_deduplicated(at):
    block = [
        SEP_E,
        "FAIL: test_x (mod.Cls.test_x)",
        SEP_T,
        '  File "/a/mod.py", line 9, in test_x',
        "AssertionError: no",
        "",
    ]
    lines = block + block + [SEP_T, "Ran 1 test in 0.0s", "", "FAILED (failures=1)"]
    assert [e[0] for e in at.read_unittest(lines)[1]] == ["mod.Cls.test_x"]


def test_final_block_without_end_separator(at):
    lines = [
        "Ran 1 test in 0.0s",
        "FAILED (failures=1)",
        SEP_E,
        "ERROR: test_z (m.C.test_z)",
        SEP_T,
        '  File "/a/m.py", line 4, in test_z',
        "  boom",
        "KeyError: 'k'",
    ]
    failures = at.read_unittest(lines)[1]
    assert failures == [("m.C.test_z", "", ["/a/m.py:4", "KeyError: 'k'"])]


def test_block_without_file_keeps_last_line(at):
    lines = [
        SEP_E,
        "FAIL: test_x (m.C.test_x)",
        SEP_T,
        "Traceback",
        "AssertionError: alone",
        "",
        SEP_T,
        "Ran 1 test in 0.0s",
        "",
        "FAILED (failures=1)",
    ]
    failures = at.read_unittest(lines)[1]
    assert failures[0][0] == "m.C.test_x"
    assert failures[0][2][-1] == "AssertionError: alone"


def test_unexpected_success_is_not_a_detailed_failure(at):
    names = [e[0] for e in at.read_unittest(MIXED)[1]]
    assert not any("test_xs" in n for n in names)


# ---------------------------------------------------------------- durations (cases 28, 30)


def test_durations_unittest_real(at):
    assert at.read_durations("unittest", DURATIONS) == [(0.02, "test_a (mod_ok.C.test_a)")]


def test_durations_unittest_descending(at):
    lines = [
        "Slowest test durations",
        SEP_T,
        "0.500s     test_b (m.C.test_b)",
        "1.250s     test_a (m.C.test_a)",
        "0.010s     test_c (m.C.test_c)",
        "",
        "(durations < 0.001s were hidden)",
    ]
    assert at.read_durations("unittest", lines) == [
        (1.25, "test_a (m.C.test_a)"),
        (0.5, "test_b (m.C.test_b)"),
        (0.01, "test_c (m.C.test_c)"),
    ]


def test_durations_unittest_without_section(at):
    assert at.read_durations("unittest", VERBOSE) == []


def test_durations_pytest_call_setup_teardown(at):
    lines = [
        "====== slowest 3 durations ======",
        "1.50s call     tests/test_a.py::test_one",
        "0.40s setup    tests/test_a.py::test_one",
        "0.05s teardown tests/test_b.py::test_two",
        "",
        "3 passed in 2.00s",
    ]
    d = at.read_durations("pytest", lines)
    assert d == [
        (1.5, "tests/test_a.py::test_one"),
        (0.4, "tests/test_a.py::test_one"),
        (0.05, "tests/test_b.py::test_two"),
    ]


def test_durations_pytest_without_section(at):
    assert at.read_durations("pytest", ["3 passed in 2.00s"]) == []


def test_durations_go(at):
    lines = ["--- PASS: TestA (0.10s)", "--- FAIL: TestB (2.50s)", "ok pkg 2.7s"]
    assert at.read_durations("go", lines) == [(2.5, "TestB"), (0.1, "TestA")]


@pytest.mark.parametrize("form", ["cargo", "generic", "generique", "unknown", ""])
def test_durations_forms_without_durations(at, form):
    assert at.read_durations(form, ["--- PASS: TestA (0.10s)", "0.020s test_a"]) == []


def test_existing_readers_triplet_and_exact_keys(at):
    assert at.read_pytest(["nothing"]) == (None, [], [])
    t = at.read_pytest(["1 failed, 3 passed, 1 skipped in 0.12s"])
    assert len(t) == 3 and set(t[0]) == {"passed", "failed", "skipped"}
    assert at.READERS["unittest"] is at.read_unittest


# ---------------------------------------------------------------- finding 10: `..s` does not raise


def test_durations_go_dot_dot_does_not_raise(at):
    lines = ["--- PASS: TestA (..s)", "--- PASS: TestB (0.10s)"]
    assert at.read_durations("go", lines) == [(0.1, "TestB")]


def test_durations_pytest_dot_dot_does_not_raise(at):
    lines = [
        "====== slowest 2 durations ======",
        "..s call     tests/t.py::test_x",
        "0.20s call     tests/t.py::test_y",
        "",
        "2 passed in 1.00s",
    ]
    assert at.read_durations("pytest", lines) == [(0.2, "tests/t.py::test_y")]


def test_durations_unittest_dot_dot_does_not_raise(at):
    lines = [
        "Slowest test durations",
        SEP_T,
        "..s     test_x (m.C.test_x)",
        "0.300s     test_y (m.C.test_y)",
    ]
    assert at.read_durations("unittest", lines) == [(0.3, "test_y (m.C.test_y)")]


# ---------------------------------------------------------------- #15, #16 (real outputs, 3.14)

# #15: a test does print("OK"); its stdout, buffered, comes out after the stderr summary.
STDOUT_AFTER_SUMMARY = f"""FF.
{SEP_E}
FAIL: test_a (mod_p.C.test_a)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_p.py", line 3, in test_a
    def test_a(self): self.assertEqual(1, 2)
                      ~~~~~~~~~~~~~~~~^^^^^^
AssertionError: 1 != 2

{SEP_E}
FAIL: test_b (mod_p.C.test_b)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_p.py", line 4, in test_b
    def test_b(self): self.assertEqual(3, 4)
                      ~~~~~~~~~~~~~~~~^^^^^^
AssertionError: 3 != 4

{SEP_T}
Ran 3 tests in 0.001s

FAILED (failures=2)
OK
"""

# #16: `unittest -b`, the block ends with the captured output
WITH_B = f"""F
{SEP_E}
FAIL: test_a (mod_b.C.test_a)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_b.py", line 5, in test_a
    self.assertEqual(1, 2)
    ~~~~~~~~~~~~~~~~^^^^^^
AssertionError: 1 != 2

Stdout:
connexion etablie

{SEP_T}
Ran 1 test in 0.000s

FAILED (failures=1)

Stdout:
connexion etablie
"""

# #16: multiline assertEqual, the diff follows the exception
MULTILINE = f"""F
{SEP_E}
FAIL: test_a (mod_m.C.test_a)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_m.py", line 3, in test_a
    def test_a(self): self.assertEqual("alpha\\nbeta\\n", "alpha\\ngamma\\n")
                      ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'alpha\\nbeta\\n' != 'alpha\\ngamma\\n'
  alpha
- beta
+ gamma


{SEP_T}
Ran 1 test in 0.000s

FAILED (failures=1)
"""


def test_stdout_buffered_after_summary_does_not_fake_the_count(at):
    # #15: the summary is `FAILED (failures=2)`, not the `OK` printed by a test
    early, failures, _ = at.read_unittest(STDOUT_AFTER_SUMMARY.splitlines())
    assert early == {"passed": 1, "failed": 2, "skipped": 0}
    assert [e[0] for e in failures] == ["mod_p.C.test_a", "mod_p.C.test_b"]


def test_detail_with_b_is_the_exception_not_stdout(at):
    # #16
    _, failures, _ = at.read_unittest(WITH_B.splitlines())
    assert failures == [("mod_b.C.test_a", "", ["/x/mod_b.py:5", "AssertionError: 1 != 2"])]


def test_detail_assert_equal_multiline_is_the_exception(at):
    # #16: not `+ gamma`
    _, failures, _ = at.read_unittest(MULTILINE.splitlines())
    assert failures[0][2][-1] == "AssertionError: 'alpha\\nbeta\\n' != 'alpha\\ngamma\\n'"


# ---------------------------------------------------------------- real py3.14 outputs (register #18, #19)
# Frozen with python3 -m unittest on throwaway modules; path brought back to /x/.

TASKGROUP = """E
======================================================================
ERROR: test_taskgroup (test_tg.T.test_taskgroup)
----------------------------------------------------------------------
  + Exception Group Traceback (most recent call last):
  |   File "/usr/lib64/python3.14/asyncio/runners.py", line 128, in run
  |     return self._loop.run_until_complete(task)
  |            ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^
  |   File "/usr/lib64/python3.14/asyncio/base_events.py", line 720, in run_until_complete
  |     return future.result()
  |            ~~~~~~~~~~~~~^^
  |   File "/x/test_tg.py", line 6, in test_taskgroup
  |     async with asyncio.TaskGroup() as tg:
  |                ~~~~~~~~~~~~~~~~~^^
  |   File "/usr/lib64/python3.14/asyncio/taskgroups.py", line 72, in __aexit__
  |     return await self._aexit(et, exc)
  |            ^^^^^^^^^^^^^^^^^^^^^^^^^^
  |   File "/usr/lib64/python3.14/asyncio/taskgroups.py", line 174, in _aexit
  |     raise BaseExceptionGroup(
  |     ...<2 lines>...
  |     ) from None
  | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)
  +-+---------------- 1 ----------------
    | Traceback (most recent call last):
    |   File "/x/test_tg.py", line 5, in boum
    |     raise ValueError("tache")
    | ValueError: tache
    +------------------------------------

----------------------------------------------------------------------
Ran 1 test in 0.004s

FAILED (errors=1)
""".splitlines()

STRINGS = """EE
======================================================================
ERROR: test_during (test_from.T.test_during)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/x/test_from.py", line 10, in test_during
    {}["k"]
    ~~^^^^^
KeyError: 'k'

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/x/test_from.py", line 12, in test_during
    raise RuntimeError("pendant")
RuntimeError: pendant

======================================================================
ERROR: test_from (test_from.T.test_from)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/x/test_from.py", line 5, in test_from
    {}["k"]
    ~~^^^^^
KeyError: 'k'

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "/x/test_from.py", line 7, in test_from
    raise RuntimeError("final") from e
RuntimeError: final

----------------------------------------------------------------------
Ran 2 tests in 0.001s

FAILED (errors=2)
""".splitlines()

SYNTAX = """E
======================================================================
ERROR: test_syn (unittest.loader._FailedTest.test_syn)
----------------------------------------------------------------------
ImportError: Failed to import test module: test_syn
Traceback (most recent call last):
  File "/usr/lib64/python3.14/unittest/loader.py", line 433, in _find_test_path
    module = self._get_module_from_name(name)
  File "/usr/lib64/python3.14/unittest/loader.py", line 374, in _get_module_from_name
    __import__(name)
    ~~~~~~~~~~^^^^^^
  File "/x/test_syn.py", line 4
    x = = 1
        ^
SyntaxError: invalid syntax


----------------------------------------------------------------------
Ran 1 test in 0.000s

FAILED (errors=1)
""".splitlines()

CAPTURED = """EF
Stderr:
ERROR:root:cle absente, repli sur 0
Traceback (most recent call last):
  File "/x/test_b.py", line 5, in charger
    return {"a": 1}[cle]
           ~~~~~~~~^^^^^
KeyError: 'b'
F
Stderr:
Traceback (most recent call last):
  File "/x/test_b.py", line 12, in charger2
    return {"a": 1}[cle]
           ~~~~~~~~^^^^^
KeyError: 'b'

======================================================================
ERROR: test_locale_et_stdout (test_b.B.test_locale_et_stdout)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/x/test_b.py", line 28, in test_locale_et_stdout
    raise Refus("refuse")
test_b.B.test_locale_et_stdout.<locals>.Refus: refuse

Stdout:
INFO: connexion etablie

======================================================================
FAIL: test_log_puis_assert (test_b.B.test_log_puis_assert)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/x/test_b.py", line 19, in test_log_puis_assert
    self.assertEqual(charger("b"), 2)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
AssertionError: 0 != 2

Stderr:
ERROR:root:cle absente, repli sur 0
Traceback (most recent call last):
  File "/x/test_b.py", line 5, in charger
    return {"a": 1}[cle]
           ~~~~~~~~^^^^^
KeyError: 'b'

======================================================================
FAIL: test_print_exc_puis_assert (test_b.B.test_print_exc_puis_assert)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/x/test_b.py", line 22, in test_print_exc_puis_assert
    self.assertEqual(charger2("b"), 2)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^
AssertionError: 0 != 2

Stderr:
Traceback (most recent call last):
  File "/x/test_b.py", line 12, in charger2
    return {"a": 1}[cle]
           ~~~~~~~~^^^^^
KeyError: 'b'

----------------------------------------------------------------------
Ran 3 tests in 0.001s

FAILED (failures=2, errors=1)

Stdout:
INFO: connexion etablie
""".splitlines()

STDLIB = """E
======================================================================
ERROR: test_json (test_js.T.test_json)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/x/test_js.py", line 4, in test_json
    json.loads("{pas json")
    ~~~~~~~~~~^^^^^^^^^^^^^
  File "/usr/lib64/python3.14/json/__init__.py", line 352, in loads
    return _default_decoder.decode(s)
           ~~~~~~~~~~~~~~~~~~~~~~~^^^
  File "/usr/lib64/python3.14/json/decoder.py", line 345, in decode
    obj, end = self.raw_decode(s, idx=_w(s, 0).end())
               ~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib64/python3.14/json/decoder.py", line 361, in raw_decode
    obj, end = self.scan_once(s, idx)
               ~~~~~~~~~~~~~~^^^^^^^^
json.decoder.JSONDecodeError: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)

----------------------------------------------------------------------
Ran 1 test in 0.002s

FAILED (errors=1)
""".splitlines()


def failures_of(at, lines):
    return {name: det for name, _, det in at.read_unittest(lines)[1]}


def test_exception_group_location_in_test_and_detail_under_exception(at):
    # #18: frames prefixed `  | `, the output must be neither without location nor without exception
    det = failures_of(at, TASKGROUP)["test_tg.T.test_taskgroup"]
    assert det[0].startswith("/x/test_tg.py:")
    assert det[-1] == "ValueError: tache"


def test_raise_from_detail_is_the_final_exception(at):
    det = failures_of(at, STRINGS)["test_from.T.test_from"]
    assert det == ["/x/test_from.py:7", "RuntimeError: final"]


def test_during_handling_detail_is_the_final_exception(at):
    det = failures_of(at, STRINGS)["test_from.T.test_during"]
    assert det == ["/x/test_from.py:12", "RuntimeError: pendant"]


def test_syntax_error_discover_location_in_project_file(at):
    failures = at.read_unittest(SYNTAX)[1]
    assert len(failures) == 1
    det = failures[0][2]
    assert det[0] == "/x/test_syn.py:4"
    assert "loader.py" not in " ".join(det)
    assert det[-1] == "SyntaxError: invalid syntax"


def test_b_logged_caught_exception_does_not_mask_assertion(at):
    # #19: the caught exception is captured under `Stderr:`, after the failure
    det = failures_of(at, CAPTURED)["test_b.B.test_log_puis_assert"]
    assert det == ["/x/test_b.py:19", "AssertionError: 0 != 2"]


def test_b_print_exc_does_not_mask_assertion(at):
    det = failures_of(at, CAPTURED)["test_b.B.test_print_exc_puis_assert"]
    assert det == ["/x/test_b.py:22", "AssertionError: 0 != 2"]


def test_b_local_exception_class_and_print_info(at):
    det = failures_of(at, CAPTURED)["test_b.B.test_locale_et_stdout"]
    assert det[0] == "/x/test_b.py:28"
    assert det[-1].endswith("Refus: refuse")
    assert not any(d.startswith("INFO") for d in det)


def test_location_is_last_frame_outside_standard_library(at):
    # accepted rule: a failure raised in json.loads returns the test's frame
    det = failures_of(at, STDLIB)["test_js.T.test_json"]
    assert det[0] == "/x/test_js.py:4"
    assert det[-1].startswith("json.decoder.JSONDecodeError")


def _last_frame_block(last):
    return [
        SEP_E,
        "ERROR: test_x (mod_l.T.test_x)",
        SEP_T,
        "Traceback (most recent call last):",
        '  File "/x/test_l.py", line 4, in test_x',
        f'  File "{last}", line 9, in f',
        "ValueError: boum",
        "",
        SEP_T,
        "Ran 1 test in 0.0s",
        "",
        "FAILED (errors=1)",
    ]


@pytest.mark.parametrize(
    "last",
    [
        "/usr/lib64/python3.12/json/decoder.py",
        "/usr/lib/python3.9/json/decoder.py",
        "/usr/lib64/python3.99/json/decoder.py",
        "C:\\Python312\\Lib\\json\\decoder.py",
        "<frozen importlib._bootstrap>",
    ],
)
def test_stdlib_recognised_by_path_whatever_the_version(at, last):
    # the location is the test's frame, not the one of another version's stdlib
    det = failures_of(at, _last_frame_block(last))["mod_l.T.test_x"]
    assert det[0] == "/x/test_l.py:4"


@pytest.mark.parametrize(
    "last",
    [
        "/usr/lib/python3/dist-packages/x.py",
        "/usr/lib/python3.12/site-packages/x.py",
        "/home/u/.venv/lib/python3.12/site-packages/x.py",
    ],
)
def test_dependency_is_not_stdlib(at, last):
    # under site-packages / dist-packages: that frame is the location
    det = failures_of(at, _last_frame_block(last))["mod_l.T.test_x"]
    assert det[0] == f"{last}:9"
