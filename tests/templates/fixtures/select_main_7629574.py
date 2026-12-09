"""Frozen reference: `select` of the flat form, as on `main` at 7629574.

Extracted verbatim from `git show 7629574:templates/atelier-tests.py`
(sha256 a0f9647f3ec8a4249a6a5a7ef90f706230092c54922541c27d01b62cd940a3dd),
with its strict dependencies only. Read by test_atelier_tests_select_compat.py,
the machine gate of invariant 2 ("an existing manifest stays valid").

NEVER REALIGN THIS FILE on the current template: it is the behaviour existing
manifests were written against. When an evolution is meant to differ, grow
the list of allowed deviations in the bench instead, and say why there.

`delta_base` and `touched_files` (git I/O) are not copied: the bench
substitutes them, in this module as in the template under test.
"""

import fnmatch
import os
import shlex
import sys


def delta_base(conf, since):
    raise NotImplementedError("substituted by the bench")


def touched_files(base):
    raise NotImplementedError("substituted by the bench")


FORMER_KEYS = {
    "commands": "commandes",
    "full": "complet",
    "output": "sortie",
    "units": "unites",
    "all_if": "tout_si",
    "ignore": "ignorer",
    "main_branch": "branche_principale",
}


def fail(message, code=2):
    print("atelier-tests: " + message, file=sys.stderr)
    sys.exit(code)


def key_of(obj, new):
    """The spelling `obj` uses for `new`: `new`, its former French key, or None.
    Conflicts are refused beforehand by check_conflicts."""
    if new in obj:
        return new
    former = FORMER_KEYS.get(new)
    return former if former is not None and former in obj else None


def get_key(obj, new, default=None):
    """The value of `new` in `obj` under either spelling, or `default`."""
    k = key_of(obj, new)
    return obj[k] if k is not None else default


def matches(path, pattern):
    """A pattern ending with / is a directory prefix, otherwise a glob tested
    on the full path and on the name alone (`*.md` catches docs/a.md)."""
    if pattern.endswith("/"):
        return path.startswith(pattern)
    return fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(os.path.basename(path), pattern)


def unit_of(path, units):
    """The `units` prefix that ties `path`, or None. The longest wins:
    crates/x/tests/ can aim finer than crates/x/."""
    prefixes = sorted((p for p in units if path.startswith(p)), key=len, reverse=True)
    return prefixes[0] if prefixes else None


def orphans_excerpt(orphans):
    return ", ".join(orphans[:5]) + (" …" if len(orphans) > 5 else "")


def delta_command(template, targets, kept):
    """The manifest's `delta` template, `{cibles}` and `{fichiers}` substituted."""
    return template.replace("{cibles}", " ".join(targets)).replace(
        "{fichiers}", " ".join(shlex.quote(f) for f in kept)
    )


def select(conf, since):
    """Returns (command | None, description, escalation_reason | None)."""
    base, base_name = delta_base(conf, since)
    if base is None:
        return None, base_name, base_name
    touched = touched_files(base)
    if not touched:
        return None, f"no file changed since {base_name}", None

    ignore = get_key(conf, "ignore", [])
    all_if = get_key(conf, "all_if", [])
    units = get_key(conf, "units", {})

    targets, without_tests, orphans, kept = [], [], [], []
    for f in touched:
        if any(matches(f, p) for p in ignore):
            continue
        trigger = next((p for p in all_if if matches(f, p)), None)
        if trigger:
            return None, base_name, f"{f} touched (all_if: {trigger})"
        prefix = unit_of(f, units)
        if prefix is None:
            orphans.append(f)
            continue
        kept.append(f)
        target = units[prefix]
        if target is None:
            without_tests.append(prefix)
        elif target not in targets:
            targets.append(target)

    if orphans:
        # On the safe side: a file the manifest ties to nothing may concern
        # anyone. Saying it here is what will get `units` or `ignore`
        # completed instead of paying for the whole suite in silence.
        return (
            None,
            base_name,
            "file(s) tied to no unit: " + orphans_excerpt(orphans),
        )

    desc = f"{len(touched)} file(s) since {base_name}"
    if without_tests:
        desc += "; no tests declared: " + ", ".join(sorted(set(without_tests)))
    if not targets:
        return None, desc, None

    template = conf.get("delta")
    if not template:
        return None, desc, "tests.delta missing from the manifest"
    command = delta_command(template, targets, kept)
    return command, desc + " → " + " ".join(targets), None
