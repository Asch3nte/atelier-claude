"""Characterisation of tools/mutant-dossier.py.

Contract: from a cargo-mutants survivors file (`file:line:col: desc`), writes
Markdown with, for each survivor, the mutated line in its context, the enclosing
function, the tests that already call it and a pre-triage; exit 0, or 2 if the
survivors file is unreadable. A fake Rust tree under tmp_path.
"""

import importlib.util
import subprocess
import sys

import pytest

LIB = """\
pub fn add(a: i32, b: i32) -> i32 {
    a + b
}

pub fn log_state(x: i32) {
    info!("state {}", x);
}

pub fn guard(x: i32) -> i32 {
    if x > 3 {
        warn!(
            "big {}",
            x
        );
    }
    x
}

pub fn branch(x: i32) -> i32 {
    if x > 3 {
        warn!("big");
    } else {
        return 0;
    }
    x
}

pub fn orphan() -> i32 {
    7
}

impl fmt::Display for Priority {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        write!(f, "p")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_addition() {
        assert_eq!(add(1, 2), 3);
    }
}
"""

IT = """\
#[test]
fn integration() {
    assert_eq!(mycrate::add(2, 2), 4);
}
"""


@pytest.fixture
def tree(tmp_path, ecrit):
    d = tmp_path / "tree"
    ecrit(d, {"mycrate/src/lib.rs": LIB, "mycrate/tests/it.rs": IT})
    return d


@pytest.fixture
def dossier(racine):
    script = racine / "tools" / "mutant-dossier.py"

    def _dossier(cwd, missed, *args):
        if missed is not None:
            (cwd / "missed.txt").write_text(missed)
        return subprocess.run(
            [sys.executable, str(script), "missed.txt", *args],
            check=False,
            cwd=cwd,
            capture_output=True,
            text=True,
        )

    return _dossier


def output(r):
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_nominal_survivor(dossier, tree):
    r = dossier(tree, "mycrate/src/lib.rs:2:7: replace + with - in add\n")
    out = output(r)
    assert out.startswith("# Triage dossier — 1 survivor(s)\n\n\n## mycrate/src/lib.rs\n\n")
    assert "### M1 — `mycrate/src/lib.rs:2:7` — replace + with - in add\n" in out
    assert "- pre-triage: **must kill**\n" in out
    assert "- function: `add`, lines 1-3\n" in out
    # The context is bounded to the enclosing function.
    assert "```rust\n      1 pub fn add(a: i32, b: i32) -> i32 {\n" in out
    assert ">>    2     a + b\n      3 }\n```\n" in out
    assert "- tests that already call it:\n" in out
    assert "  - `test_addition` — mycrate/src/lib.rs:44\n" in out
    assert "  - `integration` — mycrate/tests/it.rs:3\n" in out
    assert out.endswith("\n## Pre-triage\n\n- must kill: 1\n")


def test_adjustable_context(dossier, tree):
    out = output(dossier(tree, "mycrate/src/lib.rs:21:5: x in branch\n", "--context", "1"))
    block = out.split("```rust\n")[1].split("```")[0]
    assert block.splitlines() == [
        "     20     if x > 3 {",
        '>>   21         warn!("big");',
        "     22     } else {",
    ]


def test_tests_capped(dossier, tree):
    out = output(dossier(tree, "mycrate/src/lib.rs:2:7: x in add\n", "--tests", "1"))
    assert "  - `test_addition` — mycrate/src/lib.rs:44\n" in out
    assert "integration" not in out


def test_no_test(dossier, tree):
    out = output(dossier(tree, "mycrate/src/lib.rs:29:5: replace -> 0 in orphan\n"))
    assert (
        "- tests that already call it: none found (indirect call, or function never exercised)"
        in out
    )


@pytest.mark.parametrize(
    "line,triage",
    [
        (
            (
                "mycrate/src/lib.rs:33:9: replace <impl fmt::Display for Priority>::fmt -> "
                "fmt::Result with Ok(Default::default())"
            ),
            "probable equivalent (display/logging)",
        ),
        (
            "mycrate/src/lib.rs:6:5: replace log_state with () in log_state",
            "probable equivalent (display/logging)",
        ),
        (
            "mycrate/src/lib.rs:6:5: replace body with ()",
            "probable equivalent (logging-only function)",
        ),
        (
            "mycrate/src/lib.rs:10:10: replace > with >= in guard",
            "probable equivalent (the condition only guards a log)",
        ),
        ("mycrate/src/lib.rs:20:10: replace > with >= in branch", "must kill"),
    ],
)
def test_pre_triage(dossier, tree, line, triage):
    assert f"- pre-triage: **{triage}**\n" in output(dossier(tree, line + "\n"))


def test_display_named_outside_its_crate(dossier, tree, ecrit):
    ecrit(tree, {"other/src/main.rs": "use mycrate::Priority;\nfn main() {}\n"})
    line = "mycrate/src/lib.rs:33:9: replace <impl fmt::Display for Priority>::fmt -> x\n"
    out = output(dossier(tree, line))
    assert (
        "- pre-triage: **needs check (display named outside its crate: read by a caller?)**" in out
    )
    assert "- displayed type, named outside its crate (check which one by the `use` line):\n" in out
    assert "  - other/src/main.rs:1 — `use mycrate::Priority;`\n" in out


def test_stale_position(dossier, tree):
    out = output(dossier(tree, "mycrate/src/lib.rs:999:1: x\nabsent/src/x.rs:1:1: y\n"))
    assert (
        out.count(
            "_unreadable source or position outside the file: the file changed since the pass._"
        )
        == 2
    )
    assert out.endswith("## Pre-triage\n\n- stale position: 2\n")


def test_pattern_filter_and_invalid_lines(dossier, tree, ecrit):
    ecrit(tree, {"other/src/b.rs": "fn b() {\n    1\n}\n"})
    missed = (
        "line that does not follow the format\n\n"
        "mycrate/src/lib.rs:2:7: x in add\n"
        "other/src/b.rs:2:5: y in b\n"
    )
    out = output(dossier(tree, missed, "other/"))
    assert out.startswith("# Triage dossier — 1 survivor(s)\n")
    assert "## other/src/b.rs" in out and "mycrate/src" not in out.split("## Pre-triage")[0]


def test_empty_file(dossier, tree):
    assert output(dossier(tree, "")) == "# Triage dossier — 0 survivor(s)\n\n\n## Pre-triage\n\n"


def test_features_by_header(dossier, tree, ecrit):
    ecrit(tree, {"mycrate/src/gated.rs": '#![cfg(feature = "gated")]\nfn f() {\n    1\n}\n'})
    out = output(dossier(tree, "mycrate/src/gated.rs:3:5: x in f\n"))
    assert "> **Compiles only with `--features gated`**: run its tests with " in out
    assert "`atelier-tests.py delta -- --features gated`." in out


def test_features_by_module_declaration(dossier, tree, ecrit):
    ecrit(
        tree,
        {
            "c2/src/lib.rs": '#[cfg(feature = "b")]\n#[cfg(feature = "a")]\npub mod sup;\n',
            "c2/src/sup.rs": "fn f() {\n    1\n}\n",
        },
    )
    out = output(dossier(tree, "c2/src/sup.rs:2:5: x in f\n"))
    assert "Compiles only with `--features a,b`" in out


def test_no_argument(dossier, tree, racine):
    script = racine / "tools" / "mutant-dossier.py"
    r = subprocess.run(
        [sys.executable, str(script)], check=False, cwd=tree, capture_output=True, text=True
    )
    assert r.returncode == 2
    assert "mutant-dossier.py MISSED [PATTERN...]" in r.stderr


def test_missed_absent(dossier, tree):
    r = dossier(tree, None)
    assert r.returncode == 2
    assert r.stderr.startswith("mutant-dossier: [Errno 2] ")


def refusal(r, *words):
    """Input-error convention: code 2, one line that names what is wrong."""
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert "Traceback" not in r.stderr, r.stderr
    error_lines = r.stderr.strip().splitlines()
    assert len(error_lines) == 1, r.stderr
    assert error_lines[0].startswith("mutant-dossier: "), r.stderr
    for word in words:
        assert word in error_lines[0], r.stderr
    assert r.stdout == ""


def test_missed_non_utf8(dossier, tree):
    # [F4]
    (tree / "missed.txt").write_bytes(b"\xff\xfe:1:1: x\n")
    refusal(dossier(tree, None), "missed.txt")


@pytest.mark.parametrize("option", ["--context", "--tests"])
@pytest.mark.parametrize(
    "value", [[], ["abc"], ["1.5"], [""]], ids=["none", "word", "float", "empty"]
)
def test_option_without_integer_usage_error(dossier, tree, option, value):
    # [F4] the four usage inputs, and their neighbours.
    refusal(dossier(tree, "", option, *value), option)


@pytest.mark.parametrize(
    "option, value",
    [("--context", "-1"), ("--context", "-3"), ("--tests", "-1"), ("--tests", "0")],
)
def test_option_out_of_bounds_refused(dossier, tree, option, value):
    # [G7] the bounds: `--context` from 0, `--tests` from 1.
    r = dossier(tree, "mycrate/src/lib.rs:2:7: replace + with - in add\n", option, value)
    refusal(r, option)


def test_context_zero_keeps_the_survivor_line(dossier, tree):
    r = dossier(tree, "mycrate/src/lib.rs:2:7: replace + with - in add\n", "--context", "0")
    out = output(r)
    assert "a + b" in out
    assert "      1 pub fn add" not in out
    assert "      3 }" not in out


def test_tests_one_accepted(dossier, tree):
    r = dossier(tree, "mycrate/src/lib.rs:2:7: replace + with - in add\n", "--tests", "1")
    assert output(r).startswith("# Triage dossier — 1 survivor(s)\n")


def test_integer_option_accepted(dossier, tree):
    r = dossier(tree, "mycrate/src/lib.rs:2:7: replace + with - in add\n", "--context", "1")
    assert output(r).startswith("# Triage dossier — 1 survivor(s)\n")


def test_non_utf8_source_does_not_interrupt_the_dossier(dossier, tree, ecrit):
    # [F4] the source cited first carries an invalid byte on the mutated line; the
    # next survivor, in another file, comes out anyway.
    raw = LIB.encode().replace(b"    a + b\n", b"    a + b // \xff\n")
    assert b"\xff" in raw
    ecrit(tree, {"mycrate/src/lib.rs": raw, "mycrate/src/z.rs": "pub fn z() -> i32 {\n    1\n}\n"})
    r = dossier(
        tree,
        "mycrate/src/lib.rs:2:7: replace + with - in add\n"
        "mycrate/src/z.rs:2:5: replace z -> i32 with 0\n",
    )
    out = output(r)
    assert out.startswith("# Triage dossier — 2 survivor(s)\n")
    assert "## mycrate/src/lib.rs" in out
    assert "a + b // " in out
    assert "## mycrate/src/z.rs" in out


def test_non_utf8_test_does_not_interrupt_the_dossier(dossier, tree, ecrit):
    # [F4] same input through the other read: the search for calling tests.
    ecrit(tree, {"mycrate/tests/it.rs": IT.encode() + b"// \xff\n"})
    r = dossier(tree, "mycrate/src/lib.rs:2:7: replace + with - in add\n")
    assert "## mycrate/src/lib.rs" in output(r)


@pytest.fixture
def dossier_module(racine, monkeypatch):
    """Loads the module (hyphenated name); its global cache is isolated per test."""
    spec = importlib.util.spec_from_file_location(
        "mutant_dossier_under_test", racine / "tools" / "mutant-dossier.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "_READ_CACHE", {})
    return mod


def test_read_cache_shared_between_calls(dossier_module, tmp_path):
    f = tmp_path / "a.rs"
    f.write_text("one\ntwo", encoding="utf-8")
    assert dossier_module.read(str(f)) == ["one", "two"]
    f.write_text("other", encoding="utf-8")
    assert dossier_module.read(str(f)) == ["one", "two"]
    f.unlink()
    assert dossier_module.read(str(f)) == ["one", "two"]
    assert str(f) in dossier_module._READ_CACHE


def test_read_explicit_cache_replaces_the_global(dossier_module, tmp_path):
    f = tmp_path / "b.rs"
    f.write_text("v1", encoding="utf-8")
    local = {}
    assert dossier_module.read(str(f), local) == ["v1"]
    assert str(f) in local
    assert str(f) not in dossier_module._READ_CACHE
    f.write_text("v2", encoding="utf-8")
    assert dossier_module.read(str(f), local) == ["v1"]
    assert dossier_module.read(str(f)) == ["v2"]


# ------------------------------------------------- former CLI options still accepted


def test_former_option_contexte_is_an_alias_of_context(dossier, tree):
    missed = "mycrate/src/lib.rs:21:5: x in branch\n"
    new = output(dossier(tree, missed, "--context", "1"))
    former = output(dossier(tree, missed, "--contexte", "1"))
    assert former == new
    assert former.count("\n>>") == 1


def test_former_option_bancs_is_an_alias_of_tests(dossier, tree):
    missed = "mycrate/src/lib.rs:2:7: x in add\n"
    former = output(dossier(tree, missed, "--bancs", "1"))
    assert former == output(dossier(tree, missed, "--tests", "1"))
    assert "integration" not in former


@pytest.mark.parametrize("former", ["--contexte", "--bancs"])
def test_former_options_keep_their_bounds_and_name_the_typed_option(dossier, tree, former):
    refusal(dossier(tree, "", former, "abc"), former)
    refusal(dossier(tree, "", former, "-1"), former)
