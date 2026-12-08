"""Characterisation of templates/atelier-gate.sh.

Contract (manifest invariant): a gate referencing a missing command fails with
exit 2, never silently; a red step returns non-zero; a green gate returns 0. The
gates' commands are `true`/`false`/`echo`.
"""

import filecmp
import json
import subprocess

import pytest


@pytest.fixture
def gate(root):
    return root / "templates" / "atelier-gate.sh"


def call_gate(gate, cwd, *args):
    return subprocess.run(
        ["bash", str(gate), *args], check=False, cwd=cwd, capture_output=True, text=True
    )


def manifest(gates, commands, keys=("portes", "commandes")):
    return json.dumps({keys[0]: gates, keys[1]: commands})


def test_without_argument(gate, repo):
    r = call_gate(gate, repo())
    assert r.returncode == 2
    assert r.stderr.startswith("usage: ")


def test_without_manifest(gate, repo):
    d = repo()
    r = call_gate(gate, d, "pre-commit")
    assert r.returncode == 2
    assert (
        f"atelier: no manifest ({d}/.claude/project.json) — project not bootstrapped." in r.stderr
    )


def test_manifest_unreadable(gate, repo):
    r = call_gate(gate, repo(manifest="{oops"), "pre-commit")
    assert r.returncode == 2
    assert r.stderr.startswith("atelier: unreadable manifest — ")


def test_gate_unknown_list_gates(gate, repo):
    d = repo(manifest=manifest({"b": [], "a": []}, {}))
    r = call_gate(gate, d, "zz")
    assert r.returncode == 2
    assert r.stderr == "atelier: gate 'zz' missing from the manifest. Known gates: a, b\n"


@pytest.mark.parametrize("txt", [manifest({}, {}), '{"commandes": {}}', "{}"])
@pytest.mark.parametrize("args", [["zz"], ["--verdict", "zz"]])
def test_unknown_gate_with_no_gate_says_none(gate, repo, txt, args):
    # [F5] `%` binds before `or`: without parentheses, the fallback never came out.
    r = call_gate(gate, repo(manifest=txt), *args)
    assert r.returncode == 2
    assert r.stderr == "atelier: gate 'zz' missing from the manifest. Known gates: (none)\n"


@pytest.mark.parametrize("txt", ["[]", "null", "3", '"x"'])
@pytest.mark.parametrize("args", [["p"], ["--verdict", "p"]])
def test_manifest_not_object_refused_without_trace(gate, repo, txt, args):
    # [F2] check required by the contract: neither green nor traceback.
    r = call_gate(gate, repo(manifest=txt), *args)
    assert r.returncode == 2
    assert r.stderr == "atelier: unreadable manifest — the root is not an object\n"
    assert "PASS" not in r.stdout


def test_gate_empty(gate, repo):
    r = call_gate(gate, repo(manifest=manifest({"p": []}, {})), "p")
    assert r.returncode == 0
    assert r.stdout == "atelier: gate 'p' is empty, nothing to do.\n"


def test_gate_green(gate, repo):
    d = repo(manifest=manifest({"p": ["a", "b"]}, {"a": "true", "b": "echo says-b"}))
    r = call_gate(gate, d, "p")
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    assert lines[0] == "atelier: gate 'p'"
    assert lines[1] == "  → a"
    assert lines[2].startswith("  ✓ a (")
    assert "says-b" in lines
    assert lines[-1] == "GATE p: PASS"


def test_step_red(gate, repo):
    d = repo(manifest=manifest({"p": ["a", "b"]}, {"a": "exit 3", "b": "true"}))
    r = call_gate(gate, d, "p")
    assert r.returncode == 1
    assert "  ✗ a — failed" in r.stderr
    assert r.stderr.rstrip().endswith("GATE p: FAIL (1 step(s))")
    # The following steps run anyway.
    assert "  ✓ b (" in r.stdout


def test_command_missing_exit_2(gate, repo):
    d = repo(manifest=manifest({"p": ["a", "lacking"]}, {"a": "true"}))
    r = call_gate(gate, d, "p")
    assert r.returncode == 2
    assert "  ~ lacking: missing from the manifest (step skipped)" in r.stdout
    assert "GATE p: INCOMPLETE MANIFEST (1 step(s) not found)" in r.stderr
    assert "PASS" not in r.stdout


def test_missing_and_red_returns_1(gate, repo):
    # A real failure prevails over the incomplete manifest.
    d = repo(manifest=manifest({"p": ["a", "lacking"]}, {"a": "false"}))
    r = call_gate(gate, d, "p")
    assert r.returncode == 1
    assert "GATE p: FAIL (1 step(s))" in r.stderr


def test_keys_english_accepted(gate, repo):
    d = repo(manifest=manifest({"p": ["a"]}, {"a": "true"}, keys=("gates", "commands")))
    r = call_gate(gate, d, "p")
    assert r.returncode == 0
    assert r.stdout.endswith("GATE p: PASS\n")


def test_command_run_root(gate, repo):
    d = repo(manifest=manifest({"p": ["a"]}, {"a": "pwd > where.txt"}))
    (d / "sub").mkdir()
    r = call_gate(gate, d / "sub", "p")
    assert r.returncode == 0
    assert (d / "where.txt").read_text().strip() == str(d)


@pytest.mark.parametrize("name", ["atelier-gate.sh", "atelier-tests.py"])
def test_copy_githooks_identical(root, name):
    # Batch constraint: .githooks/ carries an identical copy of templates/.
    assert filecmp.cmp(root / "templates" / name, root / ".githooks" / name, shallow=False)


# ------------------------------------------------ F2: manifest keys (D2), both spellings

MODES = [[], ["--verdict"]]


@pytest.mark.parametrize("mode", MODES, ids=["classic", "verdict"])
@pytest.mark.parametrize(
    "keys",
    [
        ("gates", "commands"),
        ("portes", "commandes"),
        ("gates", "commandes"),
        ("portes", "commands"),
    ],
)
def test_f2_each_spelling_of_gates_and_commands_is_read(gate, repo, mode, keys):
    # An existing manifest stays valid; a migrated one (or half-migrated) too.
    d = repo(manifest=manifest({"p": ["a"]}, {"a": "echo ran > ran.txt"}, keys=keys))
    r = call_gate(gate, d, *mode, "p")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.splitlines()[-1] == "GATE p: PASS"
    assert (d / "ran.txt").read_text() == "ran\n"


@pytest.mark.parametrize("mode", MODES, ids=["classic", "verdict"])
@pytest.mark.parametrize(
    "new,old,other",
    [
        ("gates", "portes", {"commands": {"a": "true"}}),
        ("commands", "commandes", {"gates": {"p": ["a"]}}),
    ],
)
def test_f2_both_spellings_exit_2_naming_both_keys(gate, repo, mode, new, old, other):
    values = {"gates": {"p": ["a"]}, "commands": {"a": "echo ran > ran.txt"}}
    m = dict(other)
    m[new] = values[new]
    m[old] = values[new]
    d = repo(manifest=m)
    r = call_gate(gate, d, *mode, "p")
    assert r.returncode == 2
    assert r.stderr == (
        f"atelier: manifest error — both '{new}' and '{old}' are set; keep only '{new}'\n"
    )
    assert "PASS" not in r.stdout
    # Refused before any step runs.
    assert not (d / "ran.txt").exists()


@pytest.mark.parametrize("mode", MODES, ids=["classic", "verdict"])
def test_f2_both_fingerprint_keys_exit_2_naming_both_keys(gate, repo, mode):
    m = {
        "gates": {"p": ["a"]},
        "commands": {"a": "echo ran > ran.txt"},
        "fingerprint_without_index": True,
        "empreinte_sans_index": True,
    }
    d = repo(manifest=m)
    r = call_gate(gate, d, *mode, "p")
    assert r.returncode == 2
    assert r.stderr == (
        "atelier: manifest error — both 'fingerprint_without_index' and "
        "'empreinte_sans_index' are set; keep only 'fingerprint_without_index'\n"
    )
    assert not (d / "ran.txt").exists()


@pytest.mark.parametrize("mode", MODES, ids=["classic", "verdict"])
def test_f2_conflict_on_empty_values_still_refused(gate, repo, mode):
    # Two spellings present is the error, whatever their values.
    d = repo(manifest={"gates": {"p": ["a"]}, "portes": {}, "commands": {"a": "true"}})
    r = call_gate(gate, d, *mode, "p")
    assert r.returncode == 2
    assert "both 'gates' and 'portes' are set" in r.stderr
