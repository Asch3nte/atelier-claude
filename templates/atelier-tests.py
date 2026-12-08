#!/usr/bin/env python3
"""The atelier's test runner: the suite runs, only the verdict comes back.

    usage: atelier-tests.py <mode> [--since REF] [--list] [--suite NAME] [-- args...]

    mode    delta, or any command key of the manifest's `tests` section
            (full, quick...). `delta` only runs the units touched since the
            main branch. `complet` is accepted as an alias of `full`.
    --since REF    base of the delta (default: merge-base with tests.main_branch;
                   without a merge-base, the delta escalates to full)
    --list         says what delta would run, without running anything
    --suite NAME   suites form: only runs that suite
    -- args        appended as is to the command (a test name filter);
                   with several suites run, requires --suite
    `--depuis` and `--liste` are accepted as aliases of `--since` and `--list`.

Why it exists. An agent pays for every line of tool output on every turn that
follows: 1,000 lines of `test ... ok` produced on the tenth turn of an
eighty-turn batch are read again seventy times. Filtering by hand in each
command works as long as the agent does not forget the filter; here, the raw
output goes to a log outside the repository, and only the count, the red tests
and their `file:line` come back. The detail of a failure is asked of the log,
targeted.

Stack-agnostic like atelier-gate.sh: it knows no command, it reads them in
.claude/project.json, section `tests`. It only knows output forms (`output`):
cargo, pytest, go, unittest, and a generic form.

Manifest keys: English first (`full`, `output`, `units`, `all_if`, `ignore`,
`main_branch`, `commands`); the former French spelling (`complet`, `sortie`,
`unites`, `tout_si`, `ignorer`, `branche_principale`, `commandes`) is read when
the English one is absent. Both at the same level is a manifest error (exit 2):
never a silent choice.

Two manifest forms, told apart by the presence of `tests.suites`:
  - flat: `tests` directly holds full, delta, output, units... ;
    output and log (.git/atelier/tests-<mode>.log) from before the suites;
  - suites: `tests.suites = {name: {full, delta, output, units, all_if,
    <mode>...}}`, with ignore, all_if and main_branch at the `tests` level.
    A project with several runners (pytest and unittest, cargo and vitest)
    declares each of them there. The suites run one after the other in the
    manifest's order, without stopping at the first red; each one gives its
    `TESTS <mode> [name]` block and its log tests-<mode>.<name>.log. The delta
    ties each file to the suites whose units cover it; a file that none ties
    turns everything to full.

A suite of 30 s or more names its three slowest tests, if the manifest's
command asks for durations (`--durations`: pytest, unittest 3.12+; go: with
`-v`) — this script never adds it. An invocation of more than 90 s says so on
its last line.

Exit codes: 0 green (or nothing to run), 1 red, 2 manifest or usage.
"""

import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import sysconfig
import time

MAX_DETAILED_FAILURES = 10
MAX_LINES_PER_FAILURE = 5
MAX_WIDTH = 200
# Duration (s) beyond which a suite names its SLOWEST_COUNT slowest tests.
SLOW_THRESHOLD = 30
SLOWEST_COUNT = 3
# Invocation duration (s) beyond which we warn: Claude Code's Bash tool cuts at
# 120 s by default (its tool description: « default 120000 » ms).
WARNING_THRESHOLD = 90

# D2: English key -> former French key. The English key is read first, the
# former one when it is absent; both at the same level = manifest error.
FORMER_KEYS = {
    "commands": "commandes",
    "full": "complet",
    "output": "sortie",
    "units": "unites",
    "all_if": "tout_si",
    "ignore": "ignorer",
    "main_branch": "branche_principale",
}
# The keys of `tests` (and of a suite) whose two spellings must not coexist.
TESTS_KEYS = ("full", "output", "units", "all_if", "ignore", "main_branch")
# Former `output` values still accepted.
FORMER_OUTPUTS = {"generique": "generic"}
DEFAULT_OUTPUT = "generic"


def both_spellings(*keys):
    return {k for new in keys for k in (new, FORMER_KEYS.get(new, new))}


# Suites form: the only keys allowed next to `suites`, and the keys of a suite
# that are not mode commands (both spellings).
SUITES_FORM_TESTS_KEYS = {"suites"} | both_spellings("ignore", "all_if", "main_branch")
NON_MODE_KEYS = both_spellings("output", "units", "all_if", "delta")


def fail(message, code=2):
    print("atelier-tests: " + message, file=sys.stderr)
    sys.exit(code)


# ---------------------------------------------------------------- manifest keys (D2)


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


def check_conflicts(obj, where, keys):
    """Exits with 2 if `obj` holds both spellings of one of `keys`. `where` is
    the path of `obj` in the manifest (`tests`, `tests.suites.api`), or ''."""
    prefix = where + "." if where else ""
    for new in keys:
        former = FORMER_KEYS[new]
        if new in obj and former in obj:
            fail(
                f"manifest error — both '{prefix}{new}' and '{prefix}{former}' are set; "
                f"keep only '{prefix}{new}'"
            )


def mode_command(obj, mode):
    """The command of `mode` in `obj`: `full` under either spelling, any other
    mode under its own name."""
    return get_key(obj, "full") if mode == "full" else obj.get(mode)


def run_git(*args, **options):
    try:
        return subprocess.run(["git", *args], capture_output=True, check=False, **options)
    except OSError as e:
        fail(f"git not found — {e.strerror}")


def git(*args):
    r = run_git(*args, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def clip(line):
    line = line.rstrip()
    return line if len(line) <= MAX_WIDTH else line[: MAX_WIDTH - 1] + "…"


# ---------------------------------------------------------------- selection


def matches(path, pattern):
    """A pattern ending with / is a directory prefix, otherwise a glob tested
    on the full path and on the name alone (`*.md` catches docs/a.md)."""
    if pattern.endswith("/"):
        return path.startswith(pattern)
    return fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(os.path.basename(path), pattern)


def git_paths(reading, *args):
    """The paths of a git command in `-z`: neither quotes nor octal, whatever
    core.quotePath, and a non UTF-8 name survives in surrogateescape. A git
    failure exits with 2: it never means « no file touched »."""
    r = run_git(*args)
    if r.returncode != 0:
        error = os.fsdecode(r.stderr).strip().split("\n")[0]
        fail(
            f"cannot compute the delta {reading} — {error or f'git {args[0]}: code {r.returncode}'}"
        )
    return [os.fsdecode(f) for f in r.stdout.split(b"\0") if f]


def touched_files(base):
    """Everything that differs from `base` in the working tree — commits of the
    branch, index and unstaged changes — plus the untracked files. The current
    batch is often not committed yet: ignoring it would empty the delta.
    `--end-of-options` and `--` force `base` to be a revision: without them, a
    file name passes for a path, and a value starting with `-` for an option.
    `--no-renames`: a rename touches its origin as much as its destination.
    `--ignore-submodules=none`: a changed submodule (`ignore` config) is a
    touched file, otherwise a mere bump would give an empty delta."""
    tracked = git_paths(
        f"since '{base}'",
        "diff",
        "--name-only",
        "--no-renames",
        "--ignore-submodules=none",
        "-z",
        "--end-of-options",
        base,
        "--",
    )
    new = git_paths("on the untracked files", "ls-files", "-z", "--others", "--exclude-standard")
    return sorted(set(tracked + new))


def delta_base(conf, since):
    """Returns (base, name of the base), or (None, reason) if the delta has no base."""
    if git("rev-parse", "--git-dir") is None:
        fail("cannot compute the delta: not a git repository.")
    if since is not None:
        # `--` alone is git's path separator: `diff ... -- --` succeeds and
        # gives an empty delta (measured).
        if since == "--":
            fail("cannot compute the delta since '--' — not a revision")
        return since, since
    branch = get_key(conf, "main_branch", "main")
    for ref in (branch, "origin/" + branch):
        mb = git("merge-base", "HEAD", ref)
        if mb:
            # On the main branch itself, merge-base == HEAD: the delta is then
            # what is not committed yet, which is the right meaning.
            return mb, f"{ref}@{mb[:7]}"
    # Without any commit, HEAD does not exist: the delta starts from the empty
    # tree, otherwise the staged files of the first commit disappear.
    if git("rev-parse", "-q", "--verify", "HEAD") is None:
        return git("hash-object", "-t", "tree", os.devnull), f"HEAD (branch '{branch}' not found)"
    # Starting from HEAD would forget the branch's commits: nothing to run on a
    # committed batch (measured). Nor exit 2: a repository without that branch
    # must stay usable.
    return None, f"no merge-base with branch '{branch}' (missing, or shallow clone)"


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


def select_suites(conf, suites, since):
    """The delta of the suites form. Returns {name: (command | None, description,
    escalation_reason | None)} for all the suites, `--suite` or not: a file is
    an orphan only if no suite of the manifest ties it."""
    base, base_name = delta_base(conf, since)
    if base is None:
        return {name: (None, base_name, base_name) for name, _ in suites}
    touched = touched_files(base)
    if not touched:
        desc = f"no file changed since {base_name}"
        return {name: (None, desc, None) for name, _ in suites}

    ignore = get_key(conf, "ignore", [])
    all_if = get_key(conf, "all_if", [])
    state = {
        name: {"targets": [], "without_tests": [], "kept": [], "escalation": None}
        for name, _ in suites
    }
    orphans, global_escalation = [], None
    for f in touched:
        if any(matches(f, p) for p in ignore):
            continue
        trigger = next((p for p in all_if if matches(f, p)), None)
        if trigger:
            global_escalation = f"{f} touched (all_if: {trigger})"
            break
        tied = False
        for name, suite in suites:
            s = state[name]
            trigger = next((p for p in get_key(suite, "all_if", []) if matches(f, p)), None)
            if trigger:
                tied = True
                if s["escalation"] is None:
                    s["escalation"] = f"{f} touched (all_if: {trigger})"
                continue
            units = get_key(suite, "units", {})
            prefix = unit_of(f, units)
            if prefix is None:
                continue
            tied = True
            s["kept"].append(f)
            target = units[prefix]
            if target is None:
                s["without_tests"].append(prefix)
            elif target not in s["targets"]:
                s["targets"].append(target)
        if not tied:
            orphans.append(f)

    if global_escalation:
        return {name: (None, base_name, global_escalation) for name, _ in suites}
    if orphans:
        reason = "file(s) tied to no unit: " + orphans_excerpt(orphans)
        return {name: (None, base_name, reason) for name, _ in suites}

    result = {}
    for name, suite in suites:
        s = state[name]
        if s["escalation"]:
            result[name] = (None, base_name, s["escalation"])
            continue
        desc = f"{len(touched)} file(s) since {base_name}"
        if s["without_tests"]:
            desc += "; no tests declared: " + ", ".join(sorted(set(s["without_tests"])))
        if not s["targets"]:
            result[name] = (None, desc, None)
            continue
        template = suite.get("delta")
        if not template:
            result[name] = (None, desc, f"tests.suites.{name}.delta missing from the manifest")
            continue
        command = delta_command(template, s["targets"], s["kept"])
        result[name] = (command, desc + " → " + " ".join(s["targets"]), None)
    return result


# ---------------------------------------------------------------- reading the outputs


def read_cargo(lines):
    total = {"passed": 0, "failed": 0, "skipped": 0}
    seen = False
    failures, details, binary, binary_of = [], {}, "", {}
    compilation = []
    current = None
    i = 0
    while i < len(lines):
        l = lines[i]
        m = re.match(r"\s*Running (.+?) \(.*/deps/([A-Za-z0-9_]+)-[0-9a-f]+", l)
        if m:
            binary = f"{m.group(2)}, {m.group(1)}"
        elif re.match(r"\s*Doc-tests (\S+)", l):
            binary = "doc-tests " + l.split()[-1]
        m = re.match(r"test result: \w+\. (\d+) passed; (\d+) failed; (\d+) ignored", l)
        if m:
            seen = True
            total["passed"] += int(m.group(1))
            total["failed"] += int(m.group(2))
            total["skipped"] += int(m.group(3))
        m = re.match(r"test (.+?) \.\.\. FAILED$", l)
        if m and m.group(1) not in binary_of:
            failures.append(m.group(1))
            binary_of[m.group(1)] = binary
        m = re.match(r"---- (.+?) stdout ----$", l)
        if m:
            current = m.group(1)
            details[current] = []
        elif current is not None:
            # Recent Rust inserts the thread id: 'name' (12345) panicked.
            p = re.match(r"thread '.*'(?: \(\d+\))? panicked at (.+):$", l)
            if l == "failures:" or l.startswith("test result:"):
                current = None
            elif p:
                details[current].append(p.group(1))
            elif l.strip() and not l.startswith("note: run with"):
                details[current].append(l)
        # Compilation error: the only useful one is the first, with its location.
        # « error: test failed » and « error: N targets failed » are cargo's
        # summary, not a code error.
        if re.match(r"error(\[E\d+\])?: ", l) and not re.match(
            r"error: (test failed|\d+ targets? failed|could not compile)", l
        ):
            location = ""
            for following in lines[i + 1 : i + 4]:
                s = re.match(r"\s*--> (.+)", following)
                if s:
                    location = s.group(1)
                    break
            compilation.append((l, location))
        i += 1
    return (
        total if seen else None,
        [(n, binary_of.get(n, ""), details.get(n, [])) for n in failures],
        compilation,
    )


def read_pytest(lines):
    total = None
    for l in reversed(lines):
        # `-q` gives the bare summary, without the === that frame it otherwise.
        m = re.match(r"=*\s*(\d+ \w+.*?) in [\d.]+s", l)
        if m:
            total = {"passed": 0, "failed": 0, "skipped": 0}
            for n, what in re.findall(r"(\d+) (\w+)", m.group(1)):
                if what == "passed":
                    total["passed"] += int(n)
                elif what in ("failed", "error", "errors"):
                    total["failed"] += int(n)
                elif what in ("skipped", "xfailed", "deselected"):
                    total["skipped"] += int(n)
            break
    locations = [l.strip() for l in lines if re.match(r"^\S+\.py:\d+: \w", l)]
    failures = []
    for l in lines:
        m = re.match(r"(FAILED|ERROR) (\S+)(?: - (.*))?", l)
        if m:
            failures.append((m.group(2), "", [m.group(3)] if m.group(3) else []))
    # The locations come out in the order of the failures: pairing them is the
    # best we can do without running again, and the output says it is a pairing.
    for k, (name, b, d) in enumerate(failures):
        if k < len(locations):
            d.insert(0, locations[k])
    return total, failures, []


def read_go(lines):
    failures, current = [], None
    for l in lines:
        m = re.match(r"\s*--- FAIL: (\S+)", l)
        if m:
            current = (m.group(1), "", [])
            failures.append(current)
        elif current and re.match(r"\s+\S+_test\.go:\d+: ", l):
            current[2].append(l.strip())
    ok = sum(1 for l in lines if re.match(r"ok\s+\S+", l))
    ko = sum(1 for l in lines if re.match(r"FAIL\s+\S+", l))
    total = {"passed": ok, "failed": ko, "skipped": 0, "unit": "package(s)"} if ok or ko else None
    compilation = [(l, "") for l in lines if re.match(r"\S+\.go:\d+:\d+: ", l)]
    return total, failures, compilation


def read_generic(lines):
    pattern = re.compile(r"(FAIL|Error|error|panic|assert|✗|✕)")
    seen = []
    for l in lines:
        if pattern.search(l) and l.strip() not in seen:
            seen.append(l.strip())
    return None, [("", "", seen[:20])] if seen else [], []


def without_group_frames(block):
    """An ExceptionGroup prints its frames behind `  | ` and bounds them with
    `+ …` / `+-+---` lines. We return the lines without that prefix, relative
    indentation kept (otherwise a bare `raise` source line would pass for an
    exception). Form read on a real python 3.14 trace, register #18."""
    result = []
    for l in block:
        if re.match(r"\s*(\|\s*)*\+[-+ ]", l):
            continue
        result.append(re.sub(r"^\s*\| ?", "", l))
    return result


STDLIB_POSIX = re.compile(r"/lib(64)?/python3(\.\d+)?/")
STDLIB_WINDOWS = re.compile(r"\\Lib\\", re.IGNORECASE)
DEPENDENCIES = ("site-packages", "dist-packages")


def in_stdlib(path):
    """True for a frame of the standard library (or `<frozen …>`).

    Recognised by path pattern, not by the interpreter running this script:
    the tests may run under another Python (register #22).
    """
    if path.startswith("<"):
        return True
    if any(d in path for d in DEPENDENCIES):
        return False
    if STDLIB_POSIX.search(path) or STDLIB_WINDOWS.search(path):
        return True
    roots = {sysconfig.get_path("stdlib"), sysconfig.get_path("platstdlib")}
    return any(path.startswith(r + os.sep) for r in roots)


def read_unittest(lines):
    total = None
    for i in range(len(lines) - 1, -1, -1):
        m = re.match(r"Ran (\d+) tests? in [\d.]+s", lines[i])
        if not m:
            continue
        n, counters, none_ran = int(m.group(1)), {}, False
        for l in lines[i + 1 :]:
            # First status line: the tests' stdout, buffered, may be flushed
            # after the summary and carry another one (measured, register #15).
            s = re.match(r"(OK|FAILED)(?: \((.*)\))?\s*$", l)
            if s:
                counters = dict(re.findall(r"([a-z][a-z ]*)=(\d+)", s.group(2) or ""))
                break
            if l.strip() == "NO TESTS RAN":
                none_ran = True
                break
        if none_ran:
            total = {"passed": 0, "failed": 0, "skipped": 0}
        else:
            c = {k.strip(): int(v) for k, v in counters.items()}
            ko = c.get("failures", 0) + c.get("errors", 0) + c.get("unexpected successes", 0)
            skipped = c.get("skipped", 0) + c.get("expected failures", 0)
            total = {"passed": max(0, n - ko - skipped), "failed": ko, "skipped": skipped}
        break

    # A line of dashes follows each header and closes each block; the durations
    # section (--durations, 3.12+) follows the last one with no separator between
    # them (measured, python 3.14: `python3 -m unittest --durations 3`).
    separator = re.compile(r"(=+|-+)$")
    failures, seen = [], set()
    i = 0
    while i < len(lines):
        m = re.match(r"(FAIL|ERROR): (\S+) \(([^()\s]+)\)(.*)$", lines[i])
        if not m or lines[i].rstrip() in seen:
            i += 1
            continue
        seen.add(lines[i].rstrip())
        meth, ident = m.group(2), m.group(3)
        # 3.11+ writes the full identifier, before it the method alone after the class.
        name = ident if ident.endswith("." + meth) else ident + "." + meth
        name += m.group(4).rstrip()
        i += 1
        while i < len(lines) and separator.match(lines[i]):
            i += 1
        block = []
        while (
            i < len(lines)
            and not separator.match(lines[i])
            and lines[i].strip() != "Slowest test durations"
        ):
            block.append(lines[i])
            i += 1
        # The output captured by -b (`Stdout:`/`Stderr:`, measured register #19)
        # and the traces the tested code logs there are not the failure: the
        # useful zone stops at the first of those lines.
        for k, l in enumerate(block):
            if l.rstrip() in ("Stdout:", "Stderr:"):
                block = block[:k]
                break
        block = without_group_frames(block)
        # With a chain (`raise ... from`, or an exception while handling another
        # one), the failure is the final exception: we start again after the
        # last linking line (measured, python 3.14, register #18).
        for k in range(len(block) - 1, -1, -1):
            if re.match(
                r"(The above exception was the direct cause|During handling of the above)",
                block[k],
            ):
                block = block[k + 1 :]
                break
        detail = []
        raw_locations = [re.match(r'\s*File "(.+)", line (\d+)(?:, in |\s*$)', l) for l in block]
        locations = [f"{x.group(1)}:{x.group(2)}" for x in raw_locations if x]
        # Last frame of the project: a frame of the standard library (path
        # `/lib[64]/python3[.N]/` or `\\Lib\\`, `<...>` frame, never under
        # site-packages/dist-packages) is the location only if there is no other
        # (loading error: the last raw frame is unittest/loader.py, measured
        # register #18).
        own = [x for x in locations if not in_stdlib(x.rsplit(":", 1)[0])]
        if locations:
            detail.append((own or locations)[-1])
        # The exception line follows the last `File`: not indented, `Type: message`
        # or bare name (`<locals>` allowed). The end of a multi-line diff does not
        # pass (measured, register #16).
        exc_start = max((k for k, x in enumerate(raw_locations) if x), default=None)
        exception = None
        if exc_start is not None:
            exception = next(
                (
                    l.strip()
                    for l in block[exc_start + 1 :]
                    if re.match(r"[A-Za-z_][\w.<>]*(: .*)?\s*$", l)
                ),
                None,
            )
        if exception is None:
            non_blank = [l.strip() for l in block if l.strip()]
            exception = non_blank[-1] if non_blank else None
        if exception:
            detail.append(exception)
        failures.append((name, "", detail))
    return total, failures, []


READERS = {
    "cargo": read_cargo,
    "pytest": read_pytest,
    "go": read_go,
    "unittest": read_unittest,
    "generic": read_generic,
}


def reader_of(form):
    """The reader of an `output` form, former values (`generique`) included;
    the generic one for an unknown form."""
    return READERS.get(FORMER_OUTPUTS.get(form, form), read_generic)


def known_output(form):
    return FORMER_OUTPUTS.get(form, form) in READERS


def read_durations(form, lines):
    """The slowest tests, [(seconds, name)] decreasing, or []: the output only
    gives them if the manifest's command asks for them (`--durations`), and
    this script never adds it."""
    durations = []
    if form == "go":
        for l in lines:
            m = re.match(r"\s*--- (?:PASS|FAIL): (\S+) \((\d+(?:\.\d+)?)s\)", l)
            if m:
                durations.append((float(m.group(2)), m.group(1)))
    elif form in ("pytest", "unittest"):
        if form == "pytest":
            header = re.compile(r"=+ slowest .*durations? =+$")
            line = re.compile(r"\s*(\d+(?:\.\d+)?)s (?:call|setup|teardown)\s+(\S.*)$")
        else:
            header = re.compile(r"Slowest test durations$")
            line = re.compile(r"\s*(\d+(?:\.\d+)?)s\s+(\S.*)$")
        inside = False
        for l in lines:
            if header.match(l.strip()):
                inside = True
            elif inside and re.match(r"=+|Ran \d+ tests? in ", l):
                inside = False
            elif inside:
                m = line.match(l)
                if m:
                    durations.append((float(m.group(1)), m.group(2).rstrip()))
    return sorted(durations, key=lambda d: d[0], reverse=True)


# ---------------------------------------------------------------- execution


def check_types(obj, path, expected):
    """Exits with 2 if a present key of `obj` does not have the expected shape:
    `string`, `list` (of strings) or `units` (object path → string or null).
    `expected` is keyed by English name; either spelling is checked, and the
    message names the one written."""
    shapes = {
        "string": (lambda v: isinstance(v, str), "a string"),
        "list": (
            lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
            "a list of strings",
        ),
        "units": (
            lambda v: (
                isinstance(v, dict) and all(x is None or isinstance(x, str) for x in v.values())
            ),
            "an object {prefix: target | null}",
        ),
    }
    for new, shape in expected.items():
        valid, wanted = shapes[shape]
        k = key_of(obj, new)
        if k is not None and not valid(obj[k]):
            fail(f"{path}.{k} must be {wanted}.")


class ObjectWithDuplicates(dict):
    """JSON object in which a key appears twice: `duplicates` names them. The
    content stays the one of json.load (the last value wins)."""

    duplicates = ()


def keep_duplicates(pairs):
    obj = dict(pairs)
    if len(obj) == len(pairs):
        return obj
    seen, doubles = set(), []
    for key, _ in pairs:
        if key in seen and key not in doubles:
            doubles.append(key)
        seen.add(key)
    result = ObjectWithDuplicates(obj)
    result.duplicates = doubles
    return result


def duplicates_under(value, path):
    """Paths of the objects with a repeated key under `value`. Explicit stack:
    a deep manifest must not exhaust Python's recursion (measured, register
    #20: 1100 levels -> RecursionError with the recursive form)."""
    found, stack = [], [(value, path)]
    while stack:
        v, p = stack.pop()
        if isinstance(v, dict):
            if getattr(v, "duplicates", ()):
                found.append(f"{p} ({', '.join(v.duplicates)})")
            stack.extend((x, f"{p}.{key}") for key, x in reversed(list(v.items())))
    return found


def manifest_suites(conf, json_root=None):
    """Validates the suites form before any execution and returns [(name, suite)]
    in declaration order. Any error exits with 2: no suite runs until the
    manifest is readable as a whole."""
    suites = conf["suites"]
    if not isinstance(suites, dict) or not suites:
        fail("tests.suites must be a non-empty object {name: suite}.")
    # json.load keeps the last value: the first one would never run.
    doubles = duplicates_under(conf, "tests")
    if "tests" in getattr(json_root, "duplicates", ()):
        doubles.append("manifest (tests)")
    if doubles:
        fail("key declared twice: " + "; ".join(doubles))
    extra = sorted(set(conf) - SUITES_FORM_TESTS_KEYS)
    if extra:
        fail(
            "with tests.suites, these keys are declared in a suite, not in tests: "
            + ", ".join(extra)
        )
    check_types(conf, "tests", {"ignore": "list", "all_if": "list", "main_branch": "string"})
    for name, suite in suites.items():
        # The name ends up between brackets in the verdict and in the log name.
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            fail(f"tests.suites: invalid suite name '{name}' (letters, digits, _ and -).")
        # The file name is bounded in bytes, not in characters (register #21).
        if len(name.encode()) > 64:
            fail(
                f"tests.suites: suite name too long ({len(name.encode())} > 64 bytes): '{name[:20]}...'"
            )
        if not isinstance(suite, dict):
            fail(f"tests.suites.{name} must be an object.")
        check_conflicts(suite, f"tests.suites.{name}", TESTS_KEYS)
        long_keys = sorted(k for k in suite if len(k.encode()) > 64)
        if long_keys:
            fail(f"tests.suites.{name}: key longer than 64 bytes: '{long_keys[0][:20]}...'")
        if isinstance(suite.get("delta"), str) and not suite["delta"].strip():
            fail(f"tests.suites.{name}.delta is empty or blank.")
        global_keys = sorted(k for k in suite if k in both_spellings("ignore", "main_branch"))
        if global_keys:
            fail(f"tests.suites.{name}: {', '.join(global_keys)} is declared at the tests level.")
        unknown = sorted(
            k for k, v in suite.items() if k not in NON_MODE_KEYS and not isinstance(v, str)
        )
        if unknown:
            fail(f"tests.suites.{name}: unknown key(s): {', '.join(unknown)}")
        check_types(
            suite,
            f"tests.suites.{name}",
            {"units": "units", "all_if": "list", "output": "string", "delta": "string"},
        )
        output = key_of(suite, "output")
        if output is not None and not known_output(suite[output]):
            fail(
                f"tests.suites.{name}.{output} '{suite[output]}' unknown (forms: "
                + ", ".join(READERS)
                + ")."
            )
        full = get_key(suite, "full")
        if not isinstance(full, str) or not full:
            fail(f"tests.suites.{name}.full missing: each suite declares its full command.")
        # `bash -lc " "` returns 0: a blank command would make a PASS without running anything.
        blank = sorted(
            k
            for k, v in suite.items()
            if (k in both_spellings("full") or k not in NON_MODE_KEYS) and not v.strip()
        )
        if blank:
            fail(f"tests.suites.{name}: empty or blank command: {', '.join(blank)}")
    return list(suites.items())


def log_dir(root):
    directory = os.path.join(
        git("rev-parse", "--absolute-git-dir") or os.path.join(root, ".git"), "atelier"
    )
    os.makedirs(directory, exist_ok=True)
    return directory


def execute(command, log):
    """Runs `command`, raw output to the log. Returns (code, duration, lines)."""
    start = time.time()
    with open(log, "w", errors="replace") as j:
        j.write(f"$ {command}\n")
        j.flush()
        # Login shell, for the same reason as atelier-gate.sh: rustup, nvm,
        # pyenv install themselves in the profile, which a non-login shell does
        # not read.
        code = subprocess.run(
            ["bash", "-lc", command], stdout=j, stderr=subprocess.STDOUT, check=False
        ).returncode
    duration = time.time() - start
    with open(log, errors="replace") as reread:
        lines = reread.read().splitlines()
    return code, duration, lines


def report(mode, name, command, form, selection, log, root):
    """Runs a suite and prints its verdict block. `name` is None for the flat
    form: no brackets, output from before the suites. Returns (code, duration)."""
    code, duration, lines = execute(command, log)
    total, failures, compilation = reader_of(form)(lines)

    unit = (total or {}).get("unit", "tests")
    if total:
        count = f"{total['passed']} passed, {total['failed']} failed, {total['skipped']} skipped"
        if unit != "tests":
            count += " — " + unit
    else:
        count = f"count not recognised (output '{form}')"
    verdict = "PASS" if code == 0 else "FAIL"
    label = f"TESTS {mode}" if name is None else f"TESTS {mode} [{name}]"
    print(f"{label}: {verdict} — {count} ({duration:.1f}s)")

    if code != 0:
        if compilation and not (total and total["passed"]):
            print("  ✗ does not compile:")
            for err, location in compilation[:3]:
                print("      " + clip(err) + ("  @ " + location if location else ""))
        for failure_name, binary, detail in failures[:MAX_DETAILED_FAILURES]:
            if failure_name:
                print("  ✗ " + clip(failure_name + ("  [" + binary + "]" if binary else "")))
            for d in detail[:MAX_LINES_PER_FAILURE]:
                print("      " + clip(d))
        if len(failures) > MAX_DETAILED_FAILURES:
            print(f"  … and {len(failures) - MAX_DETAILED_FAILURES} more — see the log")
        if not failures and not compilation:
            # Red without a recognised failure: an exit code does not lie, the
            # reading may. We show the end of the log rather than nothing.
            print("  unrecognized output — end of log:")
            for l in [l for l in lines if l.strip()][-12:]:
                print("      " + clip(l))
    if duration >= SLOW_THRESHOLD:
        # Even green: a slow suite gets shorter by knowing where the time goes.
        slowest = read_durations(FORMER_OUTPUTS.get(form, form), lines)[:SLOWEST_COUNT]
        if slowest:
            print(clip("  slowest: " + " ; ".join(f"{s:.1f}s {n}" for s, n in slowest)))
        else:
            print(f"  slowest: durations unavailable (output '{form}')")
    if selection:
        print("  selection: " + selection)
    print("  log: " + os.path.relpath(log, root))
    if code != 0 and os.environ.get("CI"):
        # In CI, nobody pays for the context, and the log dies with the
        # machine: we dump it.
        print("---- full log ----" if name is None else f"---- full log [{name}] ----")
        print("\n".join(lines))
    return code, duration


def warn_if_long(total_duration):
    if total_duration > WARNING_THRESHOLD:
        print(
            f"⚠ {total_duration:.1f}s: the Bash timeout is 120 s — "
            "run it in the background or hand the command back"
        )


def main_suites(conf, mode, since, listing, extra, wanted_suite, root, json_root=None):
    """The suites form: everything is resolved before the first execution, then
    each suite runs in turn, without stopping at the first red."""
    suites = manifest_suites(conf, json_root)
    kept = suites
    if wanted_suite is not None:
        kept = [(n, s) for n, s in suites if n == wanted_suite]
        if not kept:
            fail(
                f"--suite {wanted_suite}: no suite by that name (known: "
                + ", ".join(n for n, _ in suites)
                + ")."
            )

    # plan: [(name, suite, command | None, selection, line_if_nothing_runs)]
    plan = []
    if mode == "delta":
        choice = select_suites(conf, suites, since)
        for name, suite in kept:
            command, selection, escalation = choice[name]
            if escalation:
                plan.append(
                    (name, suite, get_key(suite, "full"), "delta → FULL: " + escalation, "")
                )
            elif command is None:
                line = f"TESTS delta [{name}]: NOTHING TO RUN — {selection}"
                plan.append((name, suite, None, selection, line))
            else:
                plan.append((name, suite, command, selection, ""))
    else:

        def suite_command(suite):
            c = mode_command(suite, mode)
            return c if mode not in NON_MODE_KEYS and isinstance(c, str) and c else None

        if not any(suite_command(s) for _, s in kept):
            fail(f"mode '{mode}': neither tests.{mode} nor a fallback command in the manifest.")
        for name, suite in kept:
            command = suite_command(suite)
            line = f"TESTS {mode} [{name}]: NOT APPLICABLE — no '{mode}' key in this suite"
            plan.append((name, suite, command, "", "" if command else line))

    run = [p for p in plan if p[2]]
    if extra and len(run) >= 2:
        fail("-- args requires --suite when several suites run")
    if extra:
        tail = " " + " ".join(shlex.quote(a) for a in extra)
        plan = [(n, s, c + tail if c else c, sel, l) for n, s, c, sel, l in plan]

    if listing:
        for name, _, command, selection, _ in plan:
            print(f"command  [{name}]: " + (command or "(nothing)"))
            if selection:
                print(f"selection [{name}]: " + selection)
        return 0

    directory = log_dir(root) if run else None
    red, total_duration = False, 0.0
    for name, suite, command, selection, line in plan:
        if not command:
            print(line)
            continue
        log = os.path.join(directory, f"tests-{mode}.{name}.log")
        form = get_key(suite, "output", DEFAULT_OUTPUT)
        code, duration = report(mode, name, command, form, selection, log, root)
        red = red or code != 0
        total_duration += duration
    warn_if_long(total_duration)
    return 1 if red else 0


def main(argv):
    since, listing, extra, args, wanted_suite = None, False, [], [], None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--":
            extra = argv[i + 1 :]
            break
        if a in ("--since", "--depuis"):
            if i + 1 >= len(argv):
                fail(f"{a} expects a git reference")
            since = argv[i + 1]
            i += 1
        elif a == "--suite":
            if i + 1 >= len(argv):
                fail("--suite expects a suite name")
            if wanted_suite is not None:
                fail("--suite can only be given once")
            wanted_suite = argv[i + 1]
            i += 1
        elif a in ("--list", "--liste"):
            listing = True
        else:
            args.append(a)
        i += 1
    if len(args) != 1:
        fail("usage: atelier-tests.py <delta|full|...> [--since REF] [--list] [-- args]")
    # D3: `complet` is the former name of `full`.
    mode = "full" if args[0] == "complet" else args[0]

    root = git("rev-parse", "--show-toplevel") or os.getcwd()
    os.chdir(root)
    manifest = os.path.join(root, ".claude", "project.json")
    try:
        with open(manifest) as fm:
            m = json.load(fm, object_pairs_hook=keep_duplicates)
    except FileNotFoundError:
        fail(f"no manifest ({manifest}) — project not bootstrapped, run /atelier-init.")
    except ValueError as e:
        fail(f"unreadable manifest — {e}")
    except RecursionError:
        fail("unreadable manifest — nesting too deep.")
    if not isinstance(m, dict):
        fail("unreadable manifest — the root is not an object.")
    check_conflicts(m, "", ("commands",))
    conf = m.get("tests") or {}
    if isinstance(conf, dict):
        check_conflicts(conf, "tests", TESTS_KEYS)

    # The form is read from the presence of `suites`, never from their number:
    # a single declared suite keeps brackets and named log.
    if isinstance(conf, dict) and isinstance(conf.get("suites"), dict):
        return main_suites(conf, mode, since, listing, extra, wanted_suite, root, m)
    if wanted_suite is not None:
        fail("--suite requires the suites form of the manifest (tests.suites).")

    def command_or_fallback(name):
        c = mode_command(conf, name)
        if isinstance(c, str) and c:
            return c
        # Manifest from before the `tests` section: we fall back on `commands`,
        # unless it points at this script, which would loop.
        fallback = {"full": "test", "rapide": "test:rapide"}.get(name)
        c = (get_key(m, "commands") or {}).get(fallback or "")
        if c and "atelier-tests" not in c:
            return c
        fail(f"mode '{name}': neither tests.{name} nor a fallback command in the manifest.")

    selection = ""
    if mode == "delta":
        command, selection, escalation = select(conf, since)
        if escalation:
            selection = "delta → FULL: " + escalation
            command = command_or_fallback("full")
        elif command is None:
            print("TESTS delta: NOTHING TO RUN — " + selection)
            return 0
    else:
        command = command_or_fallback(mode)

    if extra:
        command += " " + " ".join(shlex.quote(a) for a in extra)
    if listing:
        print("command: " + command)
        if selection:
            print("selection: " + selection)
        return 0

    log = os.path.join(log_dir(root), f"tests-{mode}.log")
    form = get_key(conf, "output", DEFAULT_OUTPUT)
    code, duration = report(mode, None, command, form, selection, log, root)
    warn_if_long(duration)
    return 1 if code != 0 else 0


if __name__ == "__main__":
    # A non UTF-8 file name (surrogateescape) must not crash a print.
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main(sys.argv[1:]))
