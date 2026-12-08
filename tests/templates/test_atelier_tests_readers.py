"""Characterisation of templates/atelier-tests.py: reading the suites' output.

Each reader returns (total | None, [(name, binary, details)], [(error, location)]).
"""

import pytest


@pytest.fixture
def at(load):
    return load("templates/atelier-tests.py", "atelier_tests_readers")


# ---------------------------------------------------------------- pytest


def test_pytest_summary_q(at):
    total, failures, comp = at.read_pytest(["..F", "1 failed, 3 passed, 1 skipped in 0.12s"])
    assert total == {"passed": 3, "failed": 1, "skipped": 1}
    assert failures == [] and comp == []


def test_pytest_summary_framed_and_categories(at):
    lines = [
        "==== 2 passed, 1 error, 2 errors, 1 xfailed, 1 deselected, 3 warnings in 1.50s ====",
    ]
    total = at.read_pytest(lines)[0]
    assert total == {"passed": 2, "failed": 3, "skipped": 2}


def test_pytest_last_summary_wins(at):
    lines = ["9 passed in 0.1s", "text", "1 passed in 0.2s"]
    assert at.read_pytest(lines)[0]["passed"] == 1


def test_pytest_without_summary(at):
    assert at.read_pytest(["nothing recognisable"]) == (None, [], [])


def test_pytest_failures_and_locations_paired(at):
    lines = [
        "tests/test_a.py:12: AssertionError",
        "tests/test_b.py:7: ValueError",
        "FAILED tests/test_a.py::test_un - assert 1 == 2",
        "ERROR tests/test_b.py::test_deux",
        "FAILED tests/test_c.py::test_trois - boom",
        "1 failed in 0.1s",
    ]
    _, failures, _ = at.read_pytest(lines)
    assert failures == [
        ("tests/test_a.py::test_un", "", ["tests/test_a.py:12: AssertionError", "assert 1 == 2"]),
        ("tests/test_b.py::test_deux", "", ["tests/test_b.py:7: ValueError"]),
        ("tests/test_c.py::test_trois", "", ["boom"]),
    ]


# ---------------------------------------------------------------- cargo

CARGO = [
    "     Running unittests src/lib.rs (target/debug/deps/ma_caisse-0123abcd)",
    "test a::ok ... ok",
    "test a::rouge ... FAILED",
    "",
    "failures:",
    "",
    "---- a::rouge stdout ----",
    "thread 'a::rouge' (4242) panicked at src/a.rs:10:5:",
    "assertion `left == right` failed",
    "note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace",
    "",
    "failures:",
    "    a::rouge",
    "",
    "test result: FAILED. 1 passed; 1 failed; 2 ignored; 0 measured; 0 filtered out",
    "     Running tests/it.rs (target/debug/deps/it-89abcdef)",
    "test vieux ... FAILED",
    "---- vieux stdout ----",
    "thread 'vieux' panicked at tests/it.rs:3:1:",
    "test result: FAILED. 4 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out",
    "   Doc-tests ma_caisse",
    "test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out",
    "error: test failed, to rerun pass `--lib`",
]


def test_cargo_totals_sums(at):
    total = at.read_cargo(CARGO)[0]
    assert total == {"passed": 7, "failed": 2, "skipped": 2}


def test_cargo_failures_binary_and_details(at):
    _, failures, comp = at.read_cargo(CARGO)
    assert failures == [
        (
            "a::rouge",
            "ma_caisse, unittests src/lib.rs",
            ["src/a.rs:10:5", "assertion `left == right` failed"],
        ),
        ("vieux", "it, tests/it.rs", ["tests/it.rs:3:1"]),
    ]
    # « error: test failed » is cargo's summary, not a code error.
    assert comp == []


def test_cargo_error_compilation_with_location(at):
    lines = [
        "error[E0425]: cannot find value `x` in this scope",
        "  |",
        " --> src/lib.rs:3:5",
        "error: could not compile `ma_caisse`",
        "error: 2 targets failed",
        "error: no location",
    ]
    total, failures, comp = at.read_cargo(lines)
    assert total is None and failures == []
    assert comp == [
        ("error[E0425]: cannot find value `x` in this scope", "src/lib.rs:3:5"),
        ("error: no location", ""),
    ]


# ---------------------------------------------------------------- go


def test_go(at):
    lines = [
        "--- FAIL: TestUn (0.00s)",
        "    un_test.go:12: expected 1, got 2",
        "    other line ignored",
        "FAIL\texemple.com/a\t0.01s",
        "ok  \texemple.com/b\t0.02s",
        "ok  \texemple.com/c\t0.02s",
        "a/x.go:3:4: undefined: y",
    ]
    total, failures, comp = at.read_go(lines)
    assert total == {"passed": 2, "failed": 1, "skipped": 0, "unit": "package(s)"}
    assert failures == [("TestUn", "", ["un_test.go:12: expected 1, got 2"])]
    assert comp == [("a/x.go:3:4: undefined: y", "")]


def test_go_without_package(at):
    assert at.read_go(["nothing"]) == (None, [], [])


# ---------------------------------------------------------------- generic


def test_generic_deduplicated_and_capped(at):
    lines = ["ok", "  FAIL one", "FAIL one", "Error two", "✗ three"] + [
        f"panic {i}" for i in range(30)
    ]
    total, failures, comp = at.read_generic(lines)
    assert total is None and comp == []
    assert len(failures) == 1
    name, binary, seen = failures[0]
    assert (name, binary) == ("", "")
    assert seen[:3] == ["FAIL one", "Error two", "✗ three"]
    assert len(seen) == 20


def test_generic_nothing(at):
    assert at.read_generic(["all is well"]) == (None, [], [])


def test_table_readers(at):
    # D2: the value `generique` became `generic`; the table only has the new name.
    assert set(at.READERS) == {"cargo", "pytest", "go", "generic", "unittest"}


@pytest.mark.parametrize("form", ["generic", "generique"])
def test_f2_both_spellings_of_generic_output_read_the_generic_way(at, form):
    # D2: the former value is still accepted (an existing manifest stays valid).
    assert at.known_output(form)
    assert at.reader_of(form) is at.read_generic


def test_f2_unknown_output_form_not_known(at):
    assert not at.known_output("generiq")
