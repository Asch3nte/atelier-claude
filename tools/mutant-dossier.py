#!/usr/bin/env python3
"""Triage dossier for surviving mutants: what the tester would look for, already found.

    mutant-dossier.py MISSED [PATTERN...] [--context N] [--tests N]

    MISSED    a file of survivors in cargo-mutants format
              (`missed.txt`, `timeout.txt`): `file:line:column: description`
    PATTERN   keep only the files whose path contains one of the patterns
              (substring); no pattern: the whole file

    `--contexte` and `--bancs` are still accepted for `--context` and `--tests`.

Run from the repository root. Writes the dossier to standard output, in
Markdown: for each survivor, the mutated line in its context, the enclosing
function, the tests that already call that function, and a pre-triage.

Why it exists. Measured on 2026-09-25 (onkyo-console, batch of 14 survivors):
the tester spent about five turns per mutant, and most of them went to
**searching** — the code around the position, the setups of neighbouring
tests. Every tool output stays in its context and is re-read on every following
turn; what this script extracts without a single model token, the tester no
longer has to look for. It judges nothing: the pre-triage is a lead, which the
tester confirms or refutes in one line.

Rust only for now (shape of `fn`, test modules `mod tests`, `tests/`
directory). Exit code 0, or 2 if MISSED is unreadable.
"""

import os
import re
import sys

LINE = re.compile(r"^(?P<file>[^:]+):(?P<line>\d+):(?P<col>\d+): (?P<desc>.*)$")
FUNCTION = re.compile(r"\bin (?P<name>\S+)\s*$")
DEF_FN = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?fn\s+(?P<name>\w+)"
)
LOG_MACRO = re.compile(r"\b(?:tracing::)?(?:trace|debug|info|warn|error|eprintln|println)!\s*\(")
MOD_TESTS = re.compile(r"^\s*mod\s+\w*(?:tests|bancs)\w*\s*\{")

# What the pre-triage flags as "probable equivalent": a display, a log. The
# tester confirms it in one line or refutes it; nothing is accepted on the
# strength of this pattern.
DISPLAY = re.compile(r"(?:Display|Debug) for|::fmt\b|\bjournaliser\w*|\blog\w*\b")


DISPLAYED_TYPE = re.compile(r"(?:Display|Debug) for (?P<type>[\w:]+)>")
MOD_DECL = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+(?P<name>\w+)\s*;")
CFG_FEATURE = re.compile(r'feature\s*=\s*"(?P<f>[^"]+)"')

# Pre-triage labels. Their alphabetical order is the order of the closing
# summary (`sorted(counts.items())`), kept identical to the former French labels.
MUST_KILL = "must kill"
NEEDS_CHECK = "needs check (display named outside its crate: read by a caller?)"
EQUIVALENT = "probable equivalent"
STALE = "stale position"


def rs_files(root="."):
    for directory, subdirs, files in os.walk(root):
        subdirs[:] = [
            d
            for d in subdirs
            if d not in ("target", "node_modules", ".git") and not d.startswith("mutants.out")
        ]
        for f in files:
            if f.endswith(".rs"):
                yield os.path.relpath(os.path.join(directory, f), root)


def required_features(path):
    """Features under which this file is compiled: a `#![cfg(feature = ..)]` at
    the top, or a `#[cfg(feature = ..)]` on the `mod <name>;` line that declares
    it in `lib.rs`/`main.rs`/`mod.rs`. Measured on 2026-09-25: a tester spent
    several turns finding out that a test-support module only compiled under
    `--features bancs`, and cargo-mutants does not enable it without `features`
    in its configuration."""
    required = set()
    lines = read(path) or []
    for l in lines[:30]:
        if l.strip().startswith("#![cfg") and CFG_FEATURE.search(l):
            required.update(CFG_FEATURE.findall(l))
    name = os.path.splitext(os.path.basename(path))[0]
    directory = os.path.dirname(path)
    for parent in ("lib.rs", "main.rs", "mod.rs"):
        declaring = read(os.path.join(directory, parent))
        if not declaring:
            continue
        for i, l in enumerate(declaring):
            m = MOD_DECL.match(l)
            if m and m["name"] == name:
                for k in range(max(0, i - 4), i):
                    if declaring[k].strip().startswith("#[cfg") and CFG_FEATURE.search(
                        declaring[k]
                    ):
                        required.update(CFG_FEATURE.findall(declaring[k]))
    return sorted(required)


def readers_outside_crate(path, displayed_type, maximum):
    """Where the type of a mutated `Display`/`Debug` is named outside its crate. A
    display is only equivalent if nobody reads it; the name alone does not say
    which type (two crates may both have a `Priorite`), hence the `use` line
    when there is one: the tester decides at a glance."""
    name = displayed_type.split("::")[-1]
    pattern = re.compile(r"\b" + re.escape(name) + r"\b")
    root = crate_root(path)
    found = []
    for file in sorted(rs_files()):
        if file.startswith(root + "/") or file == path:
            continue
        lines = read(file) or []
        for i, l in enumerate(lines):
            if pattern.search(l):
                found.append((file, i + 1, l.strip()[:120]))
                break
        if len(found) >= maximum:
            break
    return found


# Process-wide read cache (historical behaviour of the mutable default).
_READ_CACHE = {}


def read(path, cache=None):
    if cache is None:
        cache = _READ_CACHE
    if path not in cache:
        try:
            # errors="replace": a non-UTF-8 byte in a source does not cut the dossier short.
            with open(path, encoding="utf-8", errors="replace") as f:
                cache[path] = f.read().split("\n")
        except OSError:
            cache[path] = None
    return cache[path]


def short_name(function):
    """`<impl Display for X>::fmt` → `fmt`; `Regulateur::creneau` → `creneau`."""
    return re.split(r"::|>", function)[-1].strip() if function else None


def enclosing_function(lines, index):
    """First `fn` line above `index`, and the end of its body by brace
    counting. (start, end, name), or None."""
    for i in range(index, -1, -1):
        m = DEF_FN.match(lines[i])
        if m:
            depth, seen = 0, False
            for j in range(i, len(lines)):
                depth += lines[j].count("{") - lines[j].count("}")
                seen = seen or "{" in lines[j]
                if seen and depth <= 0:
                    return i, j, m.group("name")
            return i, len(lines) - 1, m.group("name")
    return None


def tests_start(lines):
    for i, l in enumerate(lines):
        if MOD_TESTS.match(l):
            return i
    return len(lines)


def crate_root(path):
    parts = path.split("/")
    return "/".join(parts[: parts.index("src")]) if "src" in parts else os.path.dirname(path)


def calling_tests(path, name, maximum):
    """Tests of the same crate that call `name(`: those of the file's test
    module, then those of `tests/`. (file, line, test)."""
    if not name:
        return []
    call = re.compile(r"\b" + re.escape(name) + r"\s*[(:<]")
    root = crate_root(path)
    candidates = []
    for directory, _, files in os.walk(root):
        if "/target" in directory:
            continue
        for f in files:
            if f.endswith(".rs"):
                candidates.append(os.path.join(directory, f))
    found = []
    for file in sorted(candidates, key=lambda c: (c != path, c)):
        lines = read(file)
        if lines is None:
            continue
        in_tests = "/tests/" in file
        threshold = 0 if in_tests else tests_start(lines)
        for i in range(threshold, len(lines)):
            if call.search(lines[i]) and not DEF_FN.match(lines[i]):
                enclosing = enclosing_function(lines, i)
                test = enclosing[2] if enclosing else "?"
                entry = (file, i + 1, test)
                if all(t[2] != test or t[0] != file for t in found):
                    found.append(entry)
                if len(found) >= maximum:
                    return found
    return found


def pre_triage(desc, lines, index, enclosing):
    if DISPLAY.search(desc):
        return f"{EQUIVALENT} (display/logging)"
    if enclosing:
        start, end, _ = enclosing
        body = lines[start + 1 : end]
        useful = [l for l in body if l.strip() and not l.strip().startswith("//")]
        if useful and all(
            LOG_MACRO.search(l) or l.strip() in ("}", ");", ")") or l.strip().endswith(",")
            for l in useful
        ):
            return f"{EQUIVALENT} (logging-only function)"
    # A condition whose block only logs: once the logging calls are removed
    # (from the `macro!(` to the `);` that closes it), nothing must remain —
    # no returned value, no assignment, no `else`.
    if re.search(r"\bif\b", lines[index]):
        rest, in_macro = [], False
        for l in (x.strip() for x in lines[index + 1 : index + 30]):
            if not in_macro and l.startswith("}"):
                if l != "}":
                    rest.append(l)  # `} else {`: the block has another branch
                break
            if not in_macro and LOG_MACRO.search(l):
                in_macro = True
            if in_macro:
                if l.endswith(");"):
                    in_macro = False
                continue
            if l and not l.startswith("//"):
                rest.append(l)
        else:
            rest.append("unclosed block")
        if not rest:
            return f"{EQUIVALENT} (the condition only guards a log)"
    return MUST_KILL


def int_value(argv, i, minimum):
    """The integer value of option `argv[i]`, at least `minimum`; usage error,
    exit code 2, otherwise."""
    try:
        value = int(argv[i + 1])
    except (IndexError, ValueError):
        value = minimum - 1
    if value < minimum:
        print(f"mutant-dossier: {argv[i]} expects an integer >= {minimum}", file=sys.stderr)
        sys.exit(2)
    return value


def main(argv):
    context, max_tests, patterns, source = 6, 6, [], None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--context", "--contexte"):
            context, i = int_value(argv, i, 0), i + 2
            continue
        if a in ("--tests", "--bancs"):
            max_tests, i = int_value(argv, i, 1), i + 2
            continue
        if source is None:
            source = a
        else:
            patterns.append(a)
        i += 1
    if source is None:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        with open(source, encoding="utf-8") as f:
            entries = [LINE.match(l.strip()) for l in f if l.strip()]
    except OSError as e:
        print(f"mutant-dossier: {e}", file=sys.stderr)
        return 2
    except UnicodeDecodeError:
        print(f"mutant-dossier: {source}: not UTF-8", file=sys.stderr)
        return 2
    entries = [e for e in entries if e and (not patterns or any(p in e["file"] for p in patterns))]

    counts = {}
    print(f"# Triage dossier — {len(entries)} survivor(s)\n")
    current_file = None
    for n, e in enumerate(entries, 1):
        path, index = e["file"], int(e["line"]) - 1
        if path != current_file:
            current_file = path
            print(f"\n## {path}\n")
            required = required_features(path)
            if required:
                flag = ",".join(required)
                print(
                    f"> **Compiles only with `--features {flag}`**: run its tests with "
                    f"`atelier-tests.py delta -- --features {flag}`. cargo-mutants does not enable it "
                    f"without `features` in its configuration: its mutants stay MISSED whatever the test.\n"
                )
        lines = read(path)
        m = FUNCTION.search(e["desc"])
        function = m["name"] if m else None
        print(f"### M{n} — `{path}:{e['line']}:{e['col']}` — {e['desc']}\n")
        if lines is None or index >= len(lines):
            print(
                "_unreadable source or position outside the file: the file changed since the pass._\n"
            )
            counts[STALE] = counts.get(STALE, 0) + 1
            continue
        enclosing = enclosing_function(lines, index)
        triage = pre_triage(e["desc"], lines, index, enclosing)
        displayed = DISPLAYED_TYPE.search(e["desc"])
        readers = readers_outside_crate(path, displayed["type"], 4) if displayed else []
        if readers and triage.startswith(EQUIVALENT):
            triage = NEEDS_CHECK
        counts[triage] = counts.get(triage, 0) + 1
        print(f"- pre-triage: **{triage}**")
        if enclosing:
            print(f"- function: `{enclosing[2]}`, lines {enclosing[0] + 1}-{enclosing[1] + 1}")
        a, b = max(0, index - context), min(len(lines), index + context + 1)
        if enclosing:
            a, b = max(a, enclosing[0]), min(b, enclosing[1] + 1)
        print("\n```rust")
        for k in range(a, b):
            mark = ">>" if k == index else "  "
            print(f"{mark}{k + 1:5} {lines[k]}")
        print("```")
        if readers:
            print("- displayed type, named outside its crate (check which one by the `use` line):")
            for file, line, text in readers:
                print(f"  - {file}:{line} — `{text}`")
        tests = calling_tests(
            path, short_name(function) or (enclosing[2] if enclosing else None), max_tests
        )
        if tests:
            print("- tests that already call it:")
            for file, line, test in tests:
                print(f"  - `{test}` — {file}:{line}")
        else:
            print(
                "- tests that already call it: none found (indirect call, or function never exercised)"
            )
        print()
    print("\n## Pre-triage\n")
    for triage, c in sorted(counts.items()):
        print(f"- {triage}: {c}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
