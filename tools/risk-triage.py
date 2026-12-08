#!/usr/bin/env python3
"""Risk triage of a batch: what it is worth in adversarial passes, and why.

    risk-triage.py [--base REV] [--all]

    --base REV   the comparison point; default: the merge base with
                 origin/<tests.main_branch of the manifest, otherwise main>. The diff goes from there to the working tree,
                 untracked files included.
    --all        list every occurrence instead of three per signal
                 (`--tout` is still accepted)

Run from the repository root. Returns a level, the adversarial-pass budget
that follows from it, and the reasons, each with `file:line`:

    level 2  normal review, then adversarial passes (budget 2 or 3)
    level 1  normal review, no adversarial pass
    level 0  the gates only

Why it exists. On onkyo-console, every adversarial pass that found C0-C2 was
about code where **a third party chooses the incoming value**, or that
**waits for, shares or consumes** a resource: the tolerie (slots frozen by a
`Pong`), the coffre (temporary destroyed by a second instance), the pairing
(unsolicited message), the transport (a configuration value crossing the 50 ms
cadence). None was predicted by the size of the diff. This script does that
triage without a model token, so that the announced budget is read instead of
estimated.

Two sources of signals:

- the **lexical patterns** below, on the added lines of production code
  (tests, comments, docs and lock files are ignored); `memory` only on
  Rust/C/C++/Go/C#/Swift files, where `unsafe` and `extern "C"` mean what they say;
- the manifest key `risk_zones` (formerly `zones_de_risque`), which says what
  the lexicon does not see: that a pure function is called by the decoder on
  the peer's bytes. **The signal is judged on the code reached, not on the
  modified file** — it is the zone that carries it. A zone lights on any
  change of a file under its paths except a test file: added or removed lines,
  code or not, a deleted, new or untracked file.

Reformatting is not told apart from a change: it counts in full. Detecting it
was tried and dropped on 2026-12-08:
three rules on the diff text each let a real change through at level 0, and a
Python AST exemption brought nothing on the only known case (batch 0 of
triage-false-positives).

Manifest keys are read in English first, then under their former French name
(`risk_zones`/`zones_de_risque`, `paths`/`chemins`, `signals`/`signaux`,
`reason`/`raison`, `level`/`niveau`, `tests.main_branch`/
`tests.branche_principale`); both names at once is a manifest error. Signal
values are accepted under their former French names too, and reported in
English.

It judges nothing but a floor. The orchestrator may raise the level by saying
why; it never lowers it silently. An observed false negative (a C0-C2 found on
a batch classed 0 or 1) is fixed here or in the manifest, not case by case.
Exit code 0, or 2 if git or the manifest fail.
"""

import fnmatch
import json
import os
import re
import subprocess
import sys

# Level 2: what produced C0-C2 in adversarial passes. Each signal is justified
# by a real defect in the docstring above or in the skill.
SIGNALS_2 = {
    "third-party-input": r"TcpStream|TcpListener|UdpSocket|WebSocket|tungstenite|"
    r"read_exact|read_to_end|read_buf|\brecv(?:_from)?\s*\(|from_utf8|"
    r"\bDeserialize\b|serde_json::from|toml::from|env::var|env::args|"
    r"#\[tauri::command\]|\binvoke\s*\(|\bfetch\s*\(|innerHTML|outerHTML|"
    r"dangerouslySetInnerHTML|\beval\s*\(|new Function\s*\(",
    "time": r"select!|\btimeout(?:_at)?\s*\(|\bsleep(?:_until)?\s*\(|"
    r"\binterval(?:_at)?\s*\(|\bInstant\b|\bdeadline\b|echeance|"
    r"setTimeout|setInterval|\bretry\b",
    "concurrency": r"\bspawn(?:_blocking)?\s*\(|\bMutex\b|\bRwLock\b|\bArc\s*<|"
    r"\bmpsc\b|\bbroadcast\b|\boneshot\b|\bwatch::|\bAtomic[A-Z]\w*|"
    r"\bthread::|\bNotify\b|\bSemaphore\b|\bWorker\s*\(",
    "resource": r"with_capacity|\breserve\s*\(|VecDeque|\bchannel\s*\(|"
    r"\bbounded\s*\(|\bextend_from_slice\s*\(|\brepeat\s*\(",
    "external-state": r"fs::rename|\brename\s*\(|remove_file|remove_dir|"
    r"create_dir|set_permissions|OpenOptions|\btempfile\b|temp_dir|"
    r"symlink|\bflock\b|tokio::fs|std::fs",
    "memory": r"\bunsafe\b|transmute|from_raw_parts|\bextern\s+\"C\"",
}
# `memory` is only judged there: elsewhere `unsafe` is a word in a regex or a
# string (tools/mutant-dossier.py, DEF_FN: level 2 for nothing). Go
# (`unsafe.Pointer`) and C# (`unsafe` blocks, pointers) give it its meaning too,
# and so does Swift (`unsafe` expressions, SE-0458).
MEMORY_CODE = re.compile(r"\.(?:rs|c|h|cc|cpp|hpp|go|cs|swift)$")

# Level 1: what mostly produces C3, which normal review and mutation testing
# catch without an adversarial pass.
SIGNALS_1 = {
    "silence": r"let\s+_\s*=|\.ok\(\)|unwrap_or_default|\bunwrap_or\s*\(|"
    r"catch\s*(?:\(\s*\w*\s*\))?\s*\{\s*\}|\bexcept\s*:|except Exception|"
    r"\.catch\(\s*\(\s*\)\s*=>",
    "conversion": r"\bas\s+[ui](?:8|16|32|64|128|size)\b|\bas\s+f(?:32|64)\b|"
    r"\bparseInt\s*\(|\bparseFloat\s*\(",
    "panic": r"\.unwrap\(\)|\.expect\s*\(|\bpanic!|\bunreachable!|\btodo!",
    "platform": r"#\[cfg\((?:not\()?(?:windows|unix|target_os)",
    "logging": r"\b(?:warn|error|info)!\s*\(",
}

# Former (French) signal names, still accepted in `risk_zones` and reported
# under their English name, so that the aggravating pairs below see them.
FORMER_SIGNALS = {
    "entree-tierce": "third-party-input",
    "temps": "time",
    "concurrence": "concurrency",
    "ressource": "resource",
    "etat-externe": "external-state",
    "memoire": "memory",
    "protocole": "protocol",
    "panique": "panic",
    "plateforme": "platform",
    "journal": "logging",
}

# Two level-2 signals that combine are worth three passes: concurrency or
# time under a third-party input or an invariant. It is the batch that bled the
# longest (sub-batch b: defects 5 and 6, seen only by a real-time
# multi-threaded test).
AGGRAVATING_A = {"concurrency", "time"}
AGGRAVATING_B = {"third-party-input", "invariant"}

CODE = re.compile(
    r"\.(?:rs|py|ts|tsx|js|jsx|mjs|cjs|go|c|h|cc|cpp|hpp|java|kt|swift|dart|"
    r"cs|rb|php|sh|ps1|sql|vue|svelte|html)$"
)
TESTS = re.compile(
    r"(?:^|/)(?:tests?|bancs?|benches|__tests__|spec)/|_test\.|\.test\.|"
    r"\.spec\.|(?:^|/)test_[^/]*$|(?:^|/)conftest\.py$"
)
# An inline test module (`mod tests {`): everything after it in the file is
# ignored. Assumes the Rust convention of the test module at the end of the file.
MOD_TESTS = re.compile(r"^\s*(?:#\[cfg\(test\)\]|mod\s+\w*(?:tests|bancs)\w*\s*\{)")
COMMENT = re.compile(r"^\s*(?://|#(?!\[)|\*|/\*)")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


class ManifestError(Exception):
    """A manifest that cannot be read without guessing: exit 2."""


def git(*args):
    r = subprocess.run(
        ["git", *args],
        capture_output=True,
        check=False,
    )
    # fsdecode: a non-UTF-8 name survives as surrogateescape and stays openable.
    r.stdout, r.stderr = os.fsdecode(r.stdout), os.fsdecode(r.stderr)
    if r.returncode != 0:
        error = r.stderr.strip().split("\n")[0]  # the first line gives the cause, the rest is help
        raise RuntimeError(f"git {' '.join(args)}: {error or f'code {r.returncode}'}")
    return r.stdout


def changes(base):
    """{file: [(number, text)]} since `base`: the added lines of every changed
    file. Paths come from `-z`: the `+++` header of the patch stays quoted even
    with `-z` (measured, git 2.55), hence one diff per file. A renamed file
    counts as deleted plus new. A file listed without any hunk (mode change,
    empty file created or deleted) is listed with no lines. So is an untracked
    file, even unreadable."""
    found = {}
    # `--end-of-options` and `--` force `base` to be a revision: without them, a
    # file name passes for a path and `--cached` for an option (measured: level 0).
    # `--name-only -z`: one NUL-terminated path per entry, `--no-renames` so that
    # a rename is two entries (the old path and the new one).
    tracked = git(
        "diff",
        "--name-only",
        "--no-renames",
        "--ignore-submodules=none",
        "-z",
        "--end-of-options",
        base,
        "--",
    ).split("\0")
    root = git("rev-parse", "--show-toplevel").rstrip("\n")
    for path in filter(None, tracked):
        added, hunks = [], 0
        # `-C root`: `-z` returns paths from the root, a pathspec starts from the
        # current directory. `--literal-pathspecs`: the name is not a pattern (a
        # path that matched nothing would give an empty diff, hence level 0).
        # Neither external diff nor textconv, `--text`: a binary or UTF-16 still
        # gives its lines. `split("\n")`, not `splitlines()`: git ends a diff
        # line on `\n` only, and `splitlines()` also cuts on `\r`, `\f`, `\x1c`…,
        # which would shift the line numbers after such a character.
        for l in git(
            "--literal-pathspecs",
            "-C",
            root,
            "diff",
            "-U0",
            "--no-color",
            "--no-ext-diff",
            "--no-textconv",
            "--text",
            "--ignore-submodules=none",
            "--end-of-options",
            base,
            "--",
            path,
        ).split("\n"):
            if m := HUNK.match(l):
                number = int(m.group(1))
                hunks += 1
            # No hunk yet: still in the header (`--- a/…`, `+++ b/…`). The new
            # start is not enough to say so: a hunk that only removes gives
            # `+0,0` when the file ends up empty (measured, git 2.56).
            elif hunks and l.startswith("+"):
                added.append((number, l[1:]))
                number += 1
        found[path] = added
    for path in filter(None, git("ls-files", "-z", "--others", "--exclude-standard").split("\0")):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                found[path] = list(enumerate(f.read().splitlines(), 1))
        except OSError:
            found[path] = []
    return found


def is_comment(text):
    """A line is a comment only if every fragment `splitlines()` cuts it into
    is one: a line terminator inside the line (U+2028, `\\r`, `\\x0c`) can end a
    comment for the language, and what follows is code (measured by the
    reviewer against HEAD: `// note\\u2028eval(s)` in .js)."""
    fragments = text.splitlines()
    return all(COMMENT.match(f) for f in fragments) if fragments else bool(COMMENT.match(text))


def production_lines(path, added):
    """The added lines that are neither tests nor comments."""
    if not CODE.search(path) or TESTS.search(path):
        return []
    tests_start = None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for n, l in enumerate(f, 1):
                if MOD_TESTS.match(l):
                    tests_start = n
                    break
    except OSError:
        pass
    return [
        (n, t) for n, t in added if (tests_start is None or n < tests_start) and not is_comment(t)
    ]


def manifest(path=".claude/project.json"):
    try:
        with open(path, encoding="utf-8") as f:
            project = json.load(f)
    except FileNotFoundError:
        return {}
    if not isinstance(project, dict):
        print("risk-triage: unreadable manifest — the root is not an object", file=sys.stderr)
        sys.exit(2)
    return project


def key(obj, new, former, where, default=None):
    """`obj[new]`, else `obj[former]`, else `default`. Both at once is a
    ManifestError, never a silent choice (register lot 1a-1, D2)."""
    if new in obj and former in obj:
        raise ManifestError(
            f"both '{where}{new}' and '{where}{former}' are set; keep only '{where}{new}'"
        )
    if new in obj:
        return obj[new]
    return obj.get(former, default)


def signal_name(signal):
    """The English name of a zone signal; a former French name is translated."""
    return FORMER_SIGNALS.get(signal, signal) if isinstance(signal, str) else signal


def risk_zones(project):
    """The `risk_zones` of the manifest, each one normalised to the English keys
    `paths`, `signals`, `reason`, `level` (only the keys present). A zone that
    is not an object, or a value that is not a list, is passed through as is."""
    zones = key(project, "risk_zones", "zones_de_risque", "", [])
    if not isinstance(zones, list):
        return zones  # left to fail where it used to, unchanged behaviour
    normalised = []
    for i, zone in enumerate(zones):
        if not isinstance(zone, dict):
            normalised.append(zone)
            continue
        where = f"risk_zones[{i}]."
        zone = dict(zone)
        for new, former in (
            ("paths", "chemins"),
            ("signals", "signaux"),
            ("reason", "raison"),
            ("level", "niveau"),
        ):
            if new in zone or former in zone:
                zone[new] = key(zone, new, former, where)
            zone.pop(former, None)
        normalised.append(zone)
    return normalised


def main(argv):
    base, show_all = None, False
    i = 0
    while i < len(argv):
        if argv[i] == "--base" and i + 1 < len(argv):
            base, i = argv[i + 1], i + 2
        elif argv[i] in ("--all", "--tout"):
            show_all, i = True, i + 1
        else:
            print(__doc__.split("\n\n")[1], file=sys.stderr)
            return 2
    if base == "--":  # path separator: `diff -- --` succeeds and gives an empty delta
        raise RuntimeError("base '--': not a revision")
    project = manifest()
    tests = project.get("tests", {})
    if isinstance(tests, dict):  # a conflict is refused even when --base makes it moot
        key(tests, "main_branch", "branche_principale", "tests.")
    if base is None:
        branch = key(tests, "main_branch", "branche_principale", "tests.") or "main"
        base = git("merge-base", f"origin/{branch}", "HEAD").strip()

    changed = changes(base)
    project_zones = risk_zones(project)
    findings = {}  # signal -> [(level, "file:line", excerpt)]

    def note(signal, level, place, excerpt):
        findings.setdefault(signal, []).append((level, place, excerpt))

    patterns = [(s, 2, re.compile(p)) for s, p in SIGNALS_2.items()]
    patterns += [(s, 1, re.compile(p)) for s, p in SIGNALS_1.items()]
    for path in sorted(changed):
        added = changed[path]
        for zone in project_zones:
            if not TESTS.search(path) and any(
                fnmatch.fnmatch(path, g) for g in zone.get("paths", [])
            ):
                for signal in zone.get("signals", ["zone"]):
                    note(signal_name(signal), zone.get("level", 2), path, zone.get("reason", ""))
        for n, text in production_lines(path, added):
            for signal, level, pattern in patterns:
                if signal == "memory" and not MEMORY_CODE.search(path):
                    continue
                if m := pattern.search(text):
                    note(signal, level, f"{path}:{n}", m.group(0))

    level = max((n for c in findings.values() for n, _, _ in c), default=0)
    present = {s for s, c in findings.items() if any(n == 2 for n, _, _ in c)}
    if level == 2:
        budget = 3 if present & AGGRAVATING_A and present & AGGRAVATING_B else 2
    else:
        budget = 0
    next_step = {0: "the gates only", 1: "normal review", 2: "normal review, then adversarial"}
    print(f"level {level} — {next_step[level]} — adversarial passes: {budget}")
    for signal in sorted(findings, key=lambda s: (-max(n for n, _, _ in findings[s]), s)):
        occ = findings[signal]
        print(f"  [{max(n for n, _, _ in occ)}] {signal} ({len(occ)})")
        for _, place, excerpt in occ if show_all else occ[:3]:
            print(f"      {place}  {excerpt}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # a non-UTF-8 name does not crash a print
    try:
        sys.exit(main(sys.argv[1:]))
    except ManifestError as e:
        print(f"risk-triage: manifest error — {e}", file=sys.stderr)
        sys.exit(2)
    except (RuntimeError, json.JSONDecodeError) as e:
        print(f"risk-triage: {e}", file=sys.stderr)
        sys.exit(2)
