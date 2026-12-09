"""Machine gate of invariant 2 ("an existing manifest stays valid"), flat form.

Differential bench: `select` of the template under test against the frozen
`select` of `main` at 7629574 (fixtures/select_main_7629574.py), in process,
on a deterministic space covering every dimension of a flat `tests` manifest:
shapes of `units`, `delta` present or absent, `all_if`, `ignore`, sets of
touched files, missing merge-base.

The outcome compared is the decision — nothing to run, full (with its
reason), delta (command and announced targets) — or a trace, or an exit.
Only the deviations in `allowed_deviation` pass; any other one is red, and
the message names the case.

- `ATELIER_SELECT_COMPAT_FULL=1` runs the complete space (69 632 cases,
  every subset of the touched files) instead of the reduced one. Not run by
  default: too slow for pre-commit.
- `ATELIER_SELECT_COMPAT_MODULE=<path>` points the bench at another version
  of the script (used to prove the bench bites on known faulty versions).
"""

import ast
import collections
import contextlib
import importlib.util
import io
import itertools
import json
import os
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
FIXTURE = HERE / "fixtures" / "select_main_7629574.py"
TEMPLATE = Path(
    os.environ.get("ATELIER_SELECT_COMPAT_MODULE") or REPO / "templates" / "atelier-tests.py"
)
FULL_SPACE = os.environ.get("ATELIER_SELECT_COMPAT_FULL") == "1"

BASE = ("BASE", "main@x")
NO_BASE = (None, "no merge-base with branch 'main' (missing, or shallow clone)")

FILES = ["a_all/x", "doc/d.md", "legacy/l.py", "other/o.py", "src/a.py", "src/sub/b.py", "z_all/x"]

# Representative touched sets for the reduced space: empty, only ignored,
# one unit, nested units, orphan, all_if before / after a unit, a unit with
# another value next to it, everything.
TOUCHED_REDUCED = [
    (),
    ("doc/d.md",),
    ("src/a.py",),
    ("src/sub/b.py",),
    ("legacy/l.py",),
    ("other/o.py",),
    ("doc/d.md", "src/a.py"),
    ("src/a.py", "src/sub/b.py"),
    ("legacy/l.py", "src/a.py"),
    ("legacy/l.py", "src/a.py", "src/sub/b.py"),
    ("other/o.py", "src/a.py"),
    ("a_all/x", "src/a.py"),
    ("src/a.py", "z_all/x"),
    ("legacy/l.py", "z_all/x"),
    tuple(FILES),
]

VALUES = ["t", "", None, 5, True, False, 0, [], ["t"], [""], [5], {"x": 1}, ["t", "u", "t"], [None]]
MISSING = object()
UNITS = [{}, [], "", "src/", None, 0, True, ["src/"], ["zzz"], [5], ["", "x"], MISSING]
UNITS += (
    [{"src/": v} for v in VALUES]
    + [{"src/": "t", "legacy/": v} for v in VALUES]
    + [{"src/": v, "src/sub/": "s"} for v in VALUES]
    + [{"src/": "t", "src/sub/": v} for v in VALUES]
)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def outcome(module, conf, touched, base):
    """The observable issue of one `select` call, in a comparable form."""
    module.delta_base = lambda conf, since: base
    module.touched_files = lambda b: list(touched)
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            command, desc, escalation = module.select(conf, None)
    except SystemExit as e:
        return ("exit", e.code)
    except Exception as e:  # noqa: BLE001 — a trace is an outcome here
        return ("trace", type(e).__name__)
    # The description is display only (its wording may evolve); what is
    # compared is the decision: the escalation reason, the command, the
    # targets announced after the arrow.
    if escalation is not None:
        return ("full", command, escalation)
    if command is None:
        return ("nothing",)
    return ("run", command, desc.rpartition(" → ")[2])


def is_valid_list(value):
    return isinstance(value, list) and value and all(isinstance(t, str) and t for t in value)


def expected_with_lists(ref_module, conf, touched, base):
    """What `main` would have run had each valid list been a set of strings.

    Each valid list value is replaced by a sentinel string, `main` decides,
    and the sentinels of its command are developed back into their list, in
    order, without duplicates. None when `main` still does not run (another
    value is invalid, or it escalates): a list then grants nothing.
    """
    units = conf["units"]
    lists = {f"\x00{i}": v for i, v in enumerate(units.values()) if is_valid_list(v)}
    sentinel_of = {id(v): k for k, v in lists.items()}
    flat = {p: sentinel_of.get(id(v), v) for p, v in units.items()}
    ref = outcome(ref_module, dict(conf, units=flat), touched, base)
    if ref[0] != "run":
        return None
    targets = []
    for word in ref[2].split(" "):
        for target in lists.get(word, [word]):
            if target not in targets:
                targets.append(target)
    expanded = " ".join(targets)
    return ("run", conf["delta"].replace("{cibles}", expanded), expanded)


def allowed_deviation(ref_module, conf, touched, base, ref, cur):
    """The only deviations from `main` an evolution may introduce.

    1. `main` traced on a valid list value of an object `units` -> the
       current version runs exactly that list developed (lists are an
       addition; see expected_with_lists).
    2. `main` traced (an invalid value, or a non-object `units`: no verdict
       at all) -> the current version exits 2, "cannot judge", named.
    Nothing else widens: a non-object `units` may not run anything.
    """
    if ref[0] != "trace":
        return False
    if cur == ("exit", 2):
        return True
    if cur[0] == "run" and isinstance(conf.get("units"), dict):
        return cur == expected_with_lists(ref_module, conf, touched, base)
    return False


def space():
    touched_sets = (
        [c for k in range(len(FILES) + 1) for c in itertools.combinations(FILES, k)]
        if FULL_SPACE
        else TOUCHED_REDUCED
    )
    for touched in touched_sets:
        for units, delta, all_if, ignore in itertools.product(
            UNITS, (True, False), (True, False), (True, False)
        ):
            conf = {
                "full": "F",
                "ignore": ["doc/"] if ignore else [],
                "all_if": ["a_all/", "z_all/"] if all_if else [],
            }
            if units is not MISSING:
                conf["units"] = units
            if delta:
                conf["delta"] = "D {cibles}"
            yield touched, BASE, conf, units
    if not FULL_SPACE:
        # Missing merge-base: escalation before anything is read.
        for units in UNITS:
            conf = {"full": "F", "delta": "D {cibles}"}
            if units is not MISSING:
                conf["units"] = units
            yield ("src/a.py",), NO_BASE, conf, units


def describe(touched, base, conf):
    shown = {k: v for k, v in conf.items() if k != "full"}
    return f"touched={list(touched)} base={base[0]} conf={json.dumps(shown)}"


def test_fixture_is_main_verbatim():
    """Each function of the fixture appears as is in `main` at 7629574."""
    try:
        source = subprocess.run(
            ["git", "-C", str(REPO), "show", "7629574:templates/atelier-tests.py"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("commit 7629574 not available (shallow clone)")
    fixture = FIXTURE.read_text()
    tree = ast.parse(fixture)
    copied = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.Assign))]
    copied = [
        n
        for n in copied
        if not (isinstance(n, ast.FunctionDef) and n.name in ("delta_base", "touched_files"))
    ]
    assert copied, "fixture holds no copied definition"
    for node in copied:
        segment = ast.get_source_segment(fixture, node)
        assert segment in source, (
            f"fixture definition at line {node.lineno} differs from main@7629574"
        )


def test_select_flat_form_matches_main():
    ref_module = load("select_main_7629574", FIXTURE)
    cur_module = load("atelier_tests_under_compat", TEMPLATE)
    cases, deviations, kinds = 0, [], collections.Counter()
    for touched, base, conf, units in space():
        cases += 1
        ref = outcome(ref_module, conf, touched, base)
        cur = outcome(cur_module, conf, touched, base)
        if ref == cur or allowed_deviation(ref_module, conf, touched, base, ref, cur):
            continue
        kinds[f"main {ref[0]} -> current {cur[0]}"] += 1
        deviations.append(f"{describe(touched, base, conf)}\n    main={ref}\n    current={cur}")
    assert not deviations, (
        f"{len(deviations)} deviation(s) from main@7629574 out of {cases} cases ({TEMPLATE}): "
        + ", ".join(f"{k}: {n}" for k, n in sorted(kinds.items()))
        + "; first ones:\n"
        + "\n".join(deviations[:15])
    )
