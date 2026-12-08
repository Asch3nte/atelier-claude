#!/usr/bin/env python3
"""Spot mutant: one mutated line, the suite of its unit, a verdict.

    spot-mutant.py <file>:<line> '<replacement>' [--suite NAME]
                   [--timeout S] [--no-control] [--no-negative-control]
                   [-- filter...]

    <file>:<line>      the line to mutate (1-indexed), path relative to the
                       current directory, inside the repository
    <replacement>      replaces the whole line; if it does not start with
                       whitespace, the indentation of the original line is kept
    --suite NAME       suite form of the manifest: run only this suite
    --timeout S        beyond it, the mutant is KILLED by timeout; default: 10
                       times the control duration, at least 60 s (600 s
                       without control)
    --no-control       skip the control run, and say so
    --no-negative-control  skip the negative control after a SURVIVED, and say
                       so: SURVIVED unconfirmed (lint/grep/generic suites, which
                       read the copy without failing on unreadable content)
    -- filter          appended to the test command (a test name)

    Former options still accepted: `--delai`, `--sans-temoin`,
    `--sans-temoin-negatif`, `--aide`.

Run from anywhere inside a repository that has .claude/project.json and
.githooks/atelier-tests.py. The repository is never modified: everything
happens in a temporary copy (tracked and untracked non-ignored files, in their
on-disk state), removed in every case, interruption included. Every write into
the copy goes through a single guard, which refuses (exit 2, before writing)
to write beyond a symbolic link or outside the copy. The copy is `git init`-ed
so that `atelier-tests.py delta` picks the suite like the gate does; it
receives `info/exclude` and `core.quotePath` from the origin. Verdicts are
given by a copy of atelier-tests.py taken before the mutation, outside the
tree: mutating the runner does not make it judge its own mutant. The only
write into the repository: the log <git-dir>/atelier/spot-mutant.<pid>.log
(one per run: two concurrent runs do not overwrite each other; old ones are
not purged), which receives the raw output.

The control. The copy carries two commits: the first without the target
file, the second with it, as is. Control and mutant run the same command,
`atelier-tests.py delta --depuis HEAD~1`; atelier-tests picks the suite, not
this script. The touched files are the target file in both cases, provided
the control suite left nothing that going back to the control commit does not
erase: this is not guaranteed, it is checked — the selection (`--liste`) is
taken before each run, and differing selections stop with exit 2. A red
control stops there: a pre-existing failure would make a false KILLED. The
target read back in the copy must be the one that was mutated: modified
during the copy, exit 2.

The negative control, only after a SURVIVED: the target in the copy replaced
by a junk line that Python, JSON, TOML, INI and the shell reject (checked,
Python 3.14) but that YAML accepts (checked with yaml.safe_load) and that
free-text formats (Markdown, templates, CSV, .env) do not reject; same
selection. A suite that stays green does not read the file of the copy (it
loads the origin through an absolute path, an editable install), only looks
for an absent pattern in it, or the target's format accepts this content: its
SURVIVED proves nothing, exit 2. Red, at least one named test (`✗` line) must
also fail, otherwise exit 2: a step that reads the copy without exercising it
(`compileall`, lint) would turn the suite red without any useful test reading
the target. A red negative control proves that at least one test reads the
copy, not that the tests that would kill the mutant exercise it; the output
names the failed tests. PYTHONPATH entries that lead under the origin are
redirected to the copy; a non-editable install (code copied into
site-packages) stays out of reach.

The suite command (`--liste`, `command` line) must not execute the target:
first word of a segment, argument of an interpreter (`uv run` / `poetry run`
skipped), or target with a shebang / executable bit named in the command; a
script launched that way would be the wrapper of the verdict, mutating the
wrapper changes what is judged, exit 2 (unparseable split: exit 2). A target
that is only read (grep, lint) is not refused; residue: target launched
indirectly (Makefile, tox.ini, conftest.py). Exit 2 also when the counts of
the verdict contradict each other (PASS with failures) or when the mutant no
longer has a recognised count while the control had one: a SURVIVED is not
established on an unreadable verdict.

Both outputs of the project's atelier-tests.py are read: the former French one
(`TESTS delta : PASS — 3 reussis, …`) and the English one (`TESTS delta: PASS
— 3 passed, …`). The project's copy may predate the English version, hence
`--depuis` / `--liste`, the only options both versions understand.

Why it exists. Checking that a test bites used to cost about ten qa-runner
turns (mutate, run, read, restore). Here it is one call, which the
orchestrator runs in the background without paying any token while it runs.
Python mostly: for Rust, `cargo mutants --file F --re PATTERN` already covers
the need.

Verdicts, first line of standard output:
    KILLED by N test(s): a, b, c        exit 0
    KILLED (timeout exceeded: S s)      exit 0
    KILLED (the suite does not start: …)  exit 0
    KILLED (red without a named test: …)  exit 0 (code 1 and a TESTS …: FAIL
                                        line, output form without names)
    SURVIVED                            exit 1 (negative control red, named test)
    NOTHING TO RUN                      exit 2 (neither killed nor survived)
    CONTROL RED / CONTROL TIMED OUT     exit 2
    ERROR — no verdict / no test        exit 2 (atelier-tests crashed, or
                                        0 passed and 0 failed, PASS or FAIL:
                                        neither killed nor survived)
    ERROR — different selections        exit 2 (control and mutant, or mutant
                                        and negative control)
    ERROR — negative control green / without a named test / without verdict
                                        exit 2 (the SURVIVED is not confirmed)
    ERROR — inconsistent counts         exit 2 (PASS with failures, or count
                                        recognised for the control and not
                                        for the mutant)
Usage, manifest or environment error, target inside the suite command, write
refused by the guard, target modified during the copy, and any internal
exception: exit 2, on stderr.
Interruption (SIGINT, SIGTERM, SIGHUP): 128 + signal number.
"""

import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

TIMEOUT_FLOOR = 60
TIMEOUT_FACTOR = 10
# Without control, nothing to measure the suite against: a wide ceiling rather
# than the floor, which would make a slow suite look like a mutant KILLED by
# timeout.
TIMEOUT_WITHOUT_CONTROL = 600
# `--liste` runs nothing: a few git diffs and reading the manifest.
LIST_TIMEOUT = 60
# The content of the negative control: rejected by Python, JSON, TOML, INI and
# bash -n (checked, Python 3.14); YAML accepts it (yaml.safe_load, checked) and
# so do free-text formats — the suite only fails if it reads the copy AND its
# format rejects it.
NEGATIVE_CONTROL = b"<<<< spot-mutant : negative control >>>>\n"
# The time left to the group to exit on SIGTERM before SIGKILL.
SIGTERM_GRACE = 3
MAX_NAMES = 10
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)

# Identity and settings of the copy's commits, on the command line: the user's
# configuration is neither read for the identity nor written. Hooks disabled
# (a global core.hooksPath would run the user's gates in the copy), no
# signing, no line-ending conversion.
GIT_COPY = [
    "git",
    "-c",
    "user.name=spot-mutant",
    "-c",
    "user.email=spot-mutant@invalid",
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "core.autocrlf=false",
    "-c",
    "gc.auto=0",
    "--literal-pathspecs",
]

INTERPRETERS = re.compile(r"(?:bash|sh|zsh|python[\d.]*|node|perl|ruby|source|\.)$")
SEPARATORS = {"&&", "||", ";", "|", "&"}
# The verdict of the project's atelier-tests.py, in both its forms: the former
# French one (`TESTS delta : PASS — 3 reussis, 0 echec(s)`, `RIEN A LANCER`,
# `… et 2 autre(s)`, `✗ ne compile pas`, `selection : `) and the English one
# (`TESTS delta: PASS — 3 passed, 0 failed`, `NOTHING TO RUN`, `… and 2 more`,
# `✗ does not compile:`, `selection: `). Register lot 1a-1, decisions D3 and D4.
TESTS_RUN = re.compile(r"^TESTS \S+(?: \[[^\]]+\])? ?: (PASS|FAIL)\b")
NOTHING_TO_RUN = re.compile(r"^TESTS \S+(?: \[[^\]]+\])? ?: (?:RIEN A LANCER|NOTHING TO RUN)\b")
PASSED_COUNT = re.compile(r": (?:PASS|FAIL) — (\d+) (?:reussis|passed), (\d+) (?:echec|failed)")
TEST = re.compile(r"^  ✗ (?P<name>.+?)(?:  \[[^\]]*\])?$")
MORE = re.compile(r"^  … (?:et (\d+) autre\(s\)|and (\d+) more)")
DOES_NOT_COMPILE = ("  ✗ ne compile pas", "  ✗ does not compile")
SELECTION = re.compile(r"^  selection ?: ")
# A `command` line of `--liste`: `commande  [unit] : …` (French) or
# `command [unit]: …` (English). What follows the prefix is the command.
COMMAND_LINE = re.compile(r"^command\w*\s*(?:\[[^\]]*\])?\s*: ?")


class Refusal(Exception):
    """Usage, manifest or environment error: exit 2."""


class Interruption(BaseException):
    """A received signal: propagates up to the cleanup, like KeyboardInterrupt."""

    def __init__(self, number):
        super().__init__(number)
        self.number = number


def interrupt(number, _frame):
    raise Interruption(number)


def git(*args, cwd=None):
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        raise Refusal("git not found") from None
    if r.returncode != 0:
        raise Refusal(f"git {' '.join(args)} failed: {r.stderr.strip() or 'no message'}")
    return r.stdout.strip()


def copy_environment():
    """The environment of the commands run in the copy, without any GIT_*
    variable. Run from a git hook, GIT_DIR or GIT_INDEX_FILE would point to the
    origin repository: a `git add` in the copy would then write its index."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    # Without this, the control's .pyc (in an ignored __pycache__, hence
    # surviving `clean -fd`) would be replayed for a mutant of the same size
    # written within the same second: same cache key (mtime in s + size).
    # Source: repro in register atelier-claude-lot1-r6, finding 1; not re-read
    # in CPython.
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def remap_pythonpath(env, root, copy):
    """Redirect to the copy every absolute PYTHONPATH entry that resolves under
    the origin: otherwise the suite would import the origin's code, and the
    negative control (red through a step that reads the copy) would confirm a
    false SURVIVED. Repro `f1_chaine.py banc` in register
    atelier-claude-lot1-r6, finding B1. A relative entry already resolves from
    the cwd, the copy."""
    entries = env.get("PYTHONPATH")
    if not entries:
        return
    real = os.path.realpath(root)
    out = []
    for e in entries.split(os.pathsep):
        if e and os.path.isabs(e):
            r = os.path.realpath(e)
            if os.path.commonpath([real, r]) == real:
                e = os.path.normpath(os.path.join(copy, os.path.relpath(r, real)))
        out.append(e)
    env["PYTHONPATH"] = os.pathsep.join(out)


# ---------------------------------------------------------------- arguments


def read_arguments(argv):
    """Return (file, line, replacement, suite, timeout, no_control,
    no_negative, filter)."""
    positionals, suite, timeout, no_control, no_negative, filter_ = [], None, None, False, False, []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--":
            filter_ = argv[i + 1 :]
            break
        if a in ("--suite", "--timeout", "--delai"):
            if i + 1 >= len(argv):
                raise Refusal(f"{a} expects a value")
            value = argv[i + 1]
            if a == "--suite":
                suite = value
            else:
                try:
                    timeout = float(value)
                except ValueError:
                    timeout = -1.0
                if not timeout > 0:
                    raise Refusal(f"{a} expects a positive number of seconds, not '{value}'")
            i += 1
        elif a in ("--no-control", "--sans-temoin"):
            no_control = True
        elif a in ("--no-negative-control", "--sans-temoin-negatif"):
            no_negative = True
        elif a in ("-h", "--aide", "--help"):
            raise Refusal(__doc__.split("\n\n")[1])
        else:
            # Everything else is positional: a replacement may start with a
            # dash (`-1`, `-x`).
            positionals.append(a)
        i += 1
    if len(positionals) != 2:
        raise Refusal(
            "usage: spot-mutant.py <file>:<line> '<replacement>' "
            "[--suite NAME] [--timeout S] [--no-control] [--no-negative-control] [-- filter...]"
        )
    position, replacement = positionals
    file, _, line = position.rpartition(":")
    if not file or not line.isdigit() or int(line) < 1:
        raise Refusal(f"'{position}': expected <file>:<line>, line starting at 1")
    return file, int(line), replacement, suite, timeout, no_control, no_negative, filter_


# ---------------------------------------------------------------- mutation


def mutate(content, number, replacement):
    """Return (mutated content, original line, mutated line). Lines are split
    on \\n alone — `str.splitlines` would also split on \\x0c or \\u2028, and
    the numbering would diverge from that of editors and tracebacks. A final
    \\r (CRLF line ending) is kept."""
    lines = content.split("\n")
    count = len(lines) - 1 if lines[-1] == "" else len(lines)
    if number > count:
        raise Refusal(f"line {number} outside the file ({count} line(s))")
    original = lines[number - 1]
    end = "\r" if original.endswith("\r") else ""
    original = original[: len(original) - len(end)]
    if replacement[:1] in (" ", "\t"):
        mutated = replacement
    else:
        mutated = re.match(r"[ \t]*", original).group(0) + replacement
    if mutated == original:
        raise Refusal(
            f"the replacement is identical to line {number}: a null mutant always survives"
        )
    lines[number - 1] = mutated + end
    return "\n".join(lines), original, mutated


# ---------------------------------------------------------------- copy


def repository_files(root):
    """Tracked and untracked non-ignored files, paths relative to the root. A
    tracked file deleted from disk is not returned: the copy reproduces the
    disk."""
    r = subprocess.run(
        ["git", "-C", root, "ls-files", "-z", "-co", "--exclude-standard"],
        capture_output=True,
        check=False,
    )
    if r.returncode != 0:
        raise Refusal("git ls-files failed: " + r.stderr.decode(errors="replace").strip())
    paths = sorted({c for c in r.stdout.decode(errors="surrogateescape").split("\0") if c})
    return [c for c in paths if os.path.lexists(os.path.join(root, c))]


def guard(base, destination):
    """The single gate of every write, creation or deletion by this script
    under `base` (the copy, or the temporary directory that holds it): return
    `destination` if none of its components from `base` on — itself included
    — is a symbolic link and if its resolved parent stays under resolved
    `base`; otherwise Refusal, before anything is written. Without it, a
    relative link copied into the copy (`vendor -> ../../../lib`) leads
    somewhere else than into the origin, and `makedirs`/`copy2` write through
    it: repro `c0_lien.py` in register atelier-claude-lot1-r6, finding A1,
    which overwrote a file of the origin."""
    prefix = base.rstrip(os.sep) + os.sep
    if not destination.startswith(prefix):
        raise Refusal(f"{destination}: write refused, outside {base}")
    # Lexical, not os.path.relpath: relpath would normalise `a/../b` before the
    # check. The trailing slash (`bac/`, nested repository listed by ls-files)
    # is not a component.
    parts = destination[len(prefix) :].rstrip(os.sep).split(os.sep)
    if any(p in ("", os.curdir, os.pardir) for p in parts):
        raise Refusal(f"{destination}: write refused, non-canonical path")
    current = base
    for part in parts:
        current = os.path.join(current, part)
        if os.path.islink(current):
            raise Refusal(
                f"{destination[len(prefix) :]}: write refused, "
                f"{current[len(prefix) :]} is a symbolic link — "
                "a repository directory replaced by a link? nothing was written"
            )
    real = os.path.realpath(base)
    parent = os.path.realpath(os.path.dirname(destination.rstrip(os.sep)))
    if os.path.commonpath([real, parent]) != real:
        raise Refusal(f"{destination}: write refused, the resolved parent leaves {base}")
    return destination


def copy_files(root, files, copy):
    """Copy `files` under `copy`. A link stays a link; its target is never
    followed when writing: every destination goes through `guard`, which
    refuses to write beyond a link. A listed directory (submodule, nested
    repository) is copied without its .git."""
    for path in files:
        source = os.path.join(root, path)
        target = guard(copy, os.path.join(copy, path))
        os.makedirs(os.path.dirname(target) or copy, exist_ok=True)
        if os.path.islink(source):
            os.symlink(os.readlink(source), target)
        elif os.path.isdir(source):
            shutil.copytree(source, target, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        else:
            shutil.copy2(source, target)


def git_copy(copy, env, *args, stdin=None):
    r = subprocess.run(
        [*GIT_COPY, *args],
        cwd=copy,
        env=env,
        input=stdin,
        capture_output=True,
        check=False,
    )
    if r.returncode != 0:
        raise Refusal(
            f"git {args[0]} in the copy failed: " + r.stderr.decode(errors="replace").strip()
        )
    return r.stdout.decode(errors="replace")


def prepare_copy(copy, env, files, target, branch, settings):
    """Two commits on `branch`: without the target, then with it. `git add -f`
    on the exact list: a file tracked although ignored in the origin
    repository must be tracked in the copy as well. The copy receives from the
    origin what changes what the delta sees (findings A4 and A6 of the
    register): its personal exclusions (`info/exclude`, otherwise an artefact
    of the suite ignored only there would become an orphan) and
    `core.quotePath` (otherwise a non-ASCII name comes out quoted differently
    than in the gate)."""
    git_copy(copy, env, "init", "-q", "-b", branch)
    if settings["quotepath"] is not None:
        git_copy(copy, env, "config", "core.quotePath", settings["quotepath"])
    if settings["exclude"] is not None:
        exclude = guard(copy, os.path.join(copy, ".git", "info", "exclude"))
        os.makedirs(os.path.dirname(exclude), exist_ok=True)
        with open(exclude, "wb") as f:
            f.write(settings["exclude"])
    listing = "\0".join(files).encode(errors="surrogateescape")
    git_copy(copy, env, "add", "-f", "--pathspec-from-file=-", "--pathspec-file-nul", stdin=listing)
    git_copy(copy, env, "rm", "-q", "--cached", "--", target)
    git_copy(copy, env, "commit", "-q", "--allow-empty", "--no-verify", "-m", "without the target")
    git_copy(copy, env, "add", "-f", "--", target)
    git_copy(copy, env, "commit", "-q", "--allow-empty", "--no-verify", "-m", "control")


def reset_to_control(copy, env):
    """What the control suite left behind (file written, tracked file modified)
    would change the touched files seen by the mutant's delta: go back to the
    control commit. Nothing to do in the usual case, where the tree is clean.
    `-unormal`: a global `status.showUntrackedFiles=no` would hide untracked
    files; `-ff`: `clean -fd` skips a nested repository created by the suite
    (finding A4 of the register, repro `e1_reste.py`). Whatever would remain
    anyway is seen by the comparison of selections (`different_selections`)."""
    if git_copy(copy, env, "status", "--porcelain", "-unormal").strip():
        git_copy(copy, env, "reset", "-q", "--hard", "HEAD")
        git_copy(copy, env, "clean", "-q", "-ffd")


def purge_bytecode(copy):
    """Remove every __pycache__ under the copy (belt and braces: `clean -fd`
    leaves those git ignores, and `clean -x` would destroy the `.venv` of
    `uv run`). Does not descend into links: a link to a directory is never
    followed."""
    for current, dirs, _ in os.walk(copy):
        if "__pycache__" in dirs:
            dirs.remove("__pycache__")
            path = os.path.join(current, "__pycache__")
            if os.path.islink(path):
                continue
            if not remove(guard(copy, path)):
                raise Refusal(
                    f"{path}: __pycache__ not removed — a stale .pyc would skew the verdict"
                )


def remove(directory):
    """rmtree does not follow links: it unlinks them (shutil.py, 3.14,
    `_rmtree_safe_fd_step`, `entry.is_dir(follow_symlinks=False)` then
    `os.unlink`). A directory left without write permission by the suite
    would block the removal: restore permissions, then retry. Return True if
    the directory no longer exists."""
    try:
        shutil.rmtree(directory)
    except FileNotFoundError:
        pass
    except OSError:
        # os.walk does not descend into links (followlinks=False): only real
        # directories of the copy get the chmod.
        for current, _, _ in os.walk(directory):
            try:
                os.chmod(current, 0o700)
            except OSError:
                pass
        shutil.rmtree(directory, ignore_errors=True)
    return not os.path.lexists(directory)


# ---------------------------------------------------------------- execution


def kill_group(group):
    """SIGTERM to the group, then SIGKILL to whatever remains after SIGTERM_GRACE."""
    try:
        os.killpg(group, signal.SIGTERM)
    except OSError:
        # ESRCH: nobody left in the group, the usual case after a normal end.
        return
    deadline = time.monotonic() + SIGTERM_GRACE
    while time.monotonic() < deadline:
        try:
            os.killpg(group, 0)
        except OSError:
            return
        time.sleep(0.05)
    try:
        os.killpg(group, signal.SIGKILL)
    except OSError:
        pass


def run(command, copy, env, timeout, output):
    """Run `command` in the copy, in a process group of its own, output into
    the file `output` (a file rather than a pipe: a grandchild that survived
    while holding it open would block the read). The group is killed on the way
    out, whatever happens: at the timeout, on interruption, and also after a
    normal end for whatever the suite left in the background. A process that
    leaves the group (setsid) escapes it. Return (code | None if timeout,
    duration)."""
    start = time.monotonic()
    with open(output, "w") as s:
        proc = subprocess.Popen(
            command,
            cwd=copy,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=s,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        code = None
    finally:
        # A second signal during the kill would leave the group alive: blocked
        # while it is done, delivered afterwards.
        mask = signal.pthread_sigmask(signal.SIG_BLOCK, SIGNALS)
        kill_group(proc.pid)
        proc.wait()
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)
    return code, time.monotonic() - start


def read_verdict(output):
    """What the atelier-tests verdict says: TESTS lines that ran, NOTHING TO
    RUN, red tests (`✗` lines), and what says the suite did not run. Reads both
    the French and the English output (see TESTS_RUN)."""
    v = {"run": [], "nothing": [], "tests": [], "more": 0, "startup": [], "selections": []}
    lines = output.splitlines()
    for k, l in enumerate(lines):
        if TESTS_RUN.match(l):
            v["run"].append(l)
        elif NOTHING_TO_RUN.match(l):
            v["nothing"].append(l)
        elif l.startswith(DOES_NOT_COMPILE):
            following = lines[k + 1].strip() if k + 1 < len(lines) else ""
            v["startup"].append("does not compile" + (": " + following if following else ""))
        elif TEST.match(l):
            v["tests"].append(TEST.match(l).group("name"))
        elif m := MORE.match(l):
            v["more"] += int(m.group(1) or m.group(2))
        elif SELECTION.match(l):
            v["selections"].append(l.strip())
    return v


def red_test(verdict):
    """A `TESTS …: FAIL` line appears in the verdict."""
    return any(TESTS_RUN.match(l).group(1) == "FAIL" for l in verdict["run"])


def no_test_passed(verdict):
    """Every TESTS line gives its count and it is zero, in passed as well as in
    failed: no test ran (filter that keeps nothing; pytest and unittest exit
    with 5 "no tests ran", which atelier-tests renders as FAIL at 0/0). An
    unrecognised count, a named test or a suite that does not compile are not
    conclusive."""
    if verdict["tests"] or verdict["startup"]:
        return False
    counts = [PASSED_COUNT.search(l) for l in verdict["run"]]
    return (
        bool(counts) and all(counts) and sum(int(c.group(1)) + int(c.group(2)) for c in counts) == 0
    )


def recognised_counts(verdict):
    """Every TESTS line that ran gives its count, and there is at least one."""
    return bool(verdict["run"]) and all(PASSED_COUNT.search(l) for l in verdict["run"])


def inconsistent_counts(control, mutant):
    """Why the mutant's counts do not allow a SURVIVED, or None: a PASS that
    declares failures, or a count recognised for the control and no longer for
    the mutant (finding B2 of the register, repros `f3_enveloppe.py` and
    `f3b_muet.py`: a silent wrapper script returns PASS without running
    anything)."""
    for l in mutant["run"]:
        c = PASSED_COUNT.search(l)
        if TESTS_RUN.match(l).group(1) == "PASS" and c and int(c.group(2)) > 0:
            return f"PASS that declares failures ({l.strip()})"
    if control is not None and recognised_counts(control) and not recognised_counts(mutant):
        return "count recognised for the control, not recognised for the mutant"
    return None


def read_file(path):
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except OSError as e:
        raise Refusal(f"cannot read {path}: {e.strerror or e}") from None


def test_run(name, command, copy, env, timeout, log, work):
    """One atelier-tests run in the copy; its verdict and the raw logs it
    wrote (in the copy's .git, which is about to disappear) are copied to the
    log. Return (code | None, duration, verdict)."""
    internal = guard(copy, os.path.join(copy, ".git", "atelier"))
    shutil.rmtree(internal, ignore_errors=True)
    output = guard(work, os.path.join(work, f"output-{name}.txt"))
    code, duration = run(command, copy, env, timeout, output)
    text = read_file(output)
    with open(log, "a") as j:
        state = "timeout exceeded" if code is None else f"code {code}"
        j.write(f"\n==== {name}: {state}, {duration:.1f}s\n$ {' '.join(command)}\n{text}")
        if os.path.isdir(internal):
            for f in sorted(os.listdir(internal)):
                j.write(f"\n---- {name}: {f}\n")
                j.write(read_file(os.path.join(internal, f)))
    return code, duration, read_verdict(text)


def atelier_command(runner, arguments, listing=False):
    """The atelier-tests command run in the copy, identical for every run;
    with `listing`, what it would pick, without running anything. `--depuis`
    and `--liste` on purpose: the only spellings both the former (French) and
    the English atelier-tests.py understand (register lot 1a-1, D4)."""
    _, _, _, suite, _, _, _, filter_ = arguments
    command = [sys.executable, runner, "delta", "--depuis", "HEAD~1"]
    if listing:
        command.append("--liste")
    if suite is not None:
        command += ["--suite", suite]
    if filter_:
        command += ["--", *filter_]
    return command


def command_of(line):
    """The command carried by a `command` line of `--liste`, French or English
    form. A line whose prefix is not recognised is taken whole."""
    m = COMMAND_LINE.match(line)
    return line[m.end() :] if m else line


def target_executed(commands, target, copy):
    """True if a `command` line of `--liste` executes the target (and does not
    read it as data: grep, lint). Execution = the target is (a) first word of a
    segment (separators && || ; | &), (b) the argument following an
    interpreter (`uv run` / `poetry run` are skipped), or (c) appears in the
    command while it carries a shebang or the executable bit. Split by shlex
    (punctuation_chars); if that fails, true: safe side, refuse. Not checked:
    the forms `bash -c '...'`, `env X=1 target`, `xargs`."""
    path = os.path.join(copy, target)
    try:
        with open(path, "rb") as f:
            runnable = f.read(2) == b"#!" or os.access(path, os.X_OK)
    except OSError:
        runnable = False

    def is_target(word):
        return os.path.normpath(word) == target or os.path.realpath(word) == os.path.realpath(path)

    for line in commands:
        command = command_of(line)
        try:
            lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            words = list(lexer)
        except ValueError:
            return True
        segments, current = [], []
        for w in words:
            if w in SEPARATORS:
                segments.append(current)
                current = []
            else:
                current.append(w)
        segments.append(current)
        for seg in segments:
            while seg and re.fullmatch(r"\w+=.*", seg[0]):
                seg = seg[1:]
            if seg[:2] in (["uv", "run"], ["poetry", "run"]):
                seg = seg[2:]
            if not seg:
                continue
            if is_target(seg[0]):
                return True
            if INTERPRETERS.match(os.path.basename(seg[0])):
                args = [a for a in seg[1:] if not a.startswith("-")]
                if args and is_target(args[0]):
                    return True
        if runnable and any(is_target(w) for w in words):
            return True
    return False


def list_selection(name, target, arguments, runner, copy, env, log, work):
    """The selection the delta would make on the current state of the copy
    (`--liste`: command / selection / NOTHING TO RUN lines, nothing run).
    Taken right before each run rather than read from its output: the verdict
    only prints the selection at the end of a run (templates/atelier-tests.py:890-891),
    so never for a run killed at the timeout. Return the text, or Refusal — also
    when the suite command executes the target (finding B2 of the register,
    repro `f3_enveloppe.py`): a script launched by the command judges the
    mutant, mutating it changes the judge."""
    command = atelier_command(runner, arguments, listing=True)
    output = guard(work, os.path.join(work, f"list-{name}.txt"))
    code, duration = run(command, copy, env, LIST_TIMEOUT, output)
    text = read_file(output)
    state = "timeout exceeded" if code is None else f"code {code}"
    with open(log, "a") as j:
        j.write(f"\n==== list {name}: {state}, {duration:.1f}s\n$ {' '.join(command)}\n{text}")
    if code != 0:
        raise Refusal(f"atelier-tests --liste failed in the copy ({name}, {state}): see the log")
    if target_executed([l for l in text.splitlines() if l.startswith("command")], target, copy):
        raise Refusal(
            f"{target} is executed by the suite command: the target is part of the "
            "command that judges the mutant, neither KILLED nor SURVIVED (see the log)"
        )
    return text


def take_runner(copy, work):
    """Copy atelier-tests.py (the content at the end of the `.githooks/` link),
    before any mutation, outside the copy's tree: this copy gives the
    verdicts. Otherwise, mutating the runner (atelier-claude: `.githooks/`
    leads to `templates/atelier-tests.py`) makes the mutant judge itself —
    finding A3 of the register, repro `e4_runner.py`, false SURVIVED. Run
    from there, it finds the repository through its cwd: `git rev-parse
    --show-toplevel` (templates/atelier-tests.py:1010), no `__file__`, standard
    library imports only (l.55-63)."""
    source = os.path.join(copy, ".githooks", "atelier-tests.py")
    try:
        with open(source, "rb") as f:
            text = f.read()
    except OSError as e:
        raise Refusal(
            f".githooks/atelier-tests.py unreadable in the copy: {e.strerror or e}"
        ) from None
    runner = guard(work, os.path.join(work, "atelier-tests.py"))
    with open(runner, "wb") as f:
        f.write(text)
    return runner


def write_target(copy, target, content):
    """Write the target, then move its mtime 2 s past the one it had: a .pyc
    written outside the copy (PYTHONPYCACHEPREFIX, `compileall` step) only
    keeps the source's whole-second mtime + size, and a mutant of the same
    size written within the same second would reuse it (finding B3 of the
    register, repro `f2b_compileall.py prefixe`). The mtime never goes back to
    that of a previous run: each write adds 2 s."""
    path = guard(copy, os.path.join(copy, target))
    before = os.stat(path).st_mtime_ns
    with open(path, "wb") as f:
        f.write(content)
    os.utime(path, ns=(before + 2_000_000_000, before + 2_000_000_000))


# ---------------------------------------------------------------- rendering


def relay(verdict):
    """The lines of the atelier-tests verdict that say what ran."""
    for l in verdict["run"] + verdict["nothing"]:
        print("  " + l)
    for l in verdict["selections"]:
        print("    " + l)


def is_survivor(code, verdict):
    """The case, and the only one, where `conclude_mutant` returns SURVIVED."""
    return code == 0 and bool(verdict["run"]) and not no_test_passed(verdict)


def different_selections(control, mutant):
    """Header line and code when the selections diverge: the mutant would not
    be judged by the suite that validated the control (control artefact turned
    orphan → escalation to the full suite, finding A4 of the register)."""
    lines_c, lines_m = control.splitlines(), mutant.splitlines()
    print("ERROR — different selections between control and mutant: neither KILLED nor SURVIVED")
    for l in [l for l in lines_c if l not in lines_m][:3]:
        print("  control: " + l.strip())
    for l in [l for l in lines_m if l not in lines_c][:3]:
        print("  mutant: " + l.strip())
    return 2


def conclude_mutant(code, verdict, timeout):
    """Print the mutant's header line and return the exit code."""
    if code is None:
        print(f"KILLED (timeout exceeded: {timeout:g} s)")
        return 0
    if code == 2:
        print("ERROR — atelier-tests refuses to run the mutant (manifest or usage)")
        return 2
    if code == 0 and not verdict["run"]:
        print("NOTHING TO RUN — the delta ties the file to no suite to run")
        print("  neither KILLED nor SURVIVED: no test was run against this mutant")
        relay(verdict)
        return 2
    if code in (0, 1) and no_test_passed(verdict):
        print("ERROR — no test ran on the mutant (0 passed, 0 failed): neither KILLED nor SURVIVED")
        relay(verdict)
        return 2
    if is_survivor(code, verdict):
        print("SURVIVED")
        relay(verdict)
        return 1
    if code != 1:
        # Code < 0 (signal, OOM), 3…: atelier-tests crashed, it said nothing
        # about the mutant. Source of code 1 = red: templates/atelier-tests.py:977,1072.
        print(f"ERROR — atelier-tests returned no verdict (code {code})")
        relay(verdict)
        return 2
    if verdict["startup"]:
        print("KILLED (the suite does not start: " + "; ".join(verdict["startup"]) + ")")
        relay(verdict)
        return 0
    if not verdict["tests"]:
        if not red_test(verdict):
            print(f"ERROR — atelier-tests returned no verdict (code {code})")
            relay(verdict)
            return 2
        # Red that the output form cannot detail (`generic`, or an
        # unrecognised output): killed, but without claiming to know by what.
        print("KILLED (red without a named test: see the log)")
        relay(verdict)
        return 0
    names = verdict["tests"][:MAX_NAMES]
    total = len(verdict["tests"]) + verdict["more"]
    tail = " …" if total > len(names) else ""
    print(f"KILLED by {total} test(s): " + ", ".join(names) + tail)
    relay(verdict)
    return 0


# ---------------------------------------------------------------- main


def resolve(root, file, files):
    """The path of the target file relative to the root, or Refusal."""
    absolute = os.path.abspath(file)
    # The parent directory is resolved (git root returned without links), not
    # the file: a link file must be seen as a link.
    real = os.path.join(os.path.realpath(os.path.dirname(absolute)), os.path.basename(absolute))
    relative = os.path.relpath(real, root)
    if relative == os.pardir or relative.startswith(os.pardir + os.sep):
        raise Refusal(f"{file}: outside the repository ({root})")
    if not os.path.lexists(real):
        raise Refusal(f"{file}: file missing")
    if os.path.islink(real):
        raise Refusal(f"{file}: symbolic link — mutate its target")
    if not os.path.isfile(real):
        raise Refusal(f"{file}: not a regular file")
    if relative not in files:
        raise Refusal(f"{file}: ignored by git — absent from the copy, no test would see it mutate")
    return relative


def origin_config(root, key):
    """The value of `key` as seen from the origin, or None if it is not set."""
    try:
        r = subprocess.run(
            ["git", "-C", root, "config", "--get", key],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        raise Refusal("git not found") from None
    if r.returncode == 1:
        return None
    if r.returncode != 0:
        raise Refusal(f"git config --get {key} failed: {r.stderr.strip() or 'no message'}")
    return r.stdout.strip()


def main_branch(tests):
    """`tests.main_branch`, or the former `tests.branche_principale`, or "main".
    Both at once is a manifest error, never a silent choice (register lot
    1a-1, D2)."""
    tests = tests or {}
    if "main_branch" in tests and "branche_principale" in tests:
        raise Refusal(
            "manifest error: tests.main_branch and tests.branche_principale are both set; "
            "keep only tests.main_branch"
        )
    branch = (
        tests.get("main_branch") if "main_branch" in tests else tests.get("branche_principale")
    ) or "main"
    if not isinstance(branch, str):
        key = "main_branch" if "main_branch" in tests else "branche_principale"
        raise Refusal(f"tests.{key} is not a string")
    return branch


def run_mutant(root, log, arguments):
    file, number, replacement = arguments[:3]
    manifest = os.path.join(root, ".claude", "project.json")
    try:
        with open(manifest) as f:
            conf = json.load(f)
    except FileNotFoundError:
        raise Refusal(f"no manifest ({manifest})") from None
    except (ValueError, RecursionError) as e:
        raise Refusal(f"unreadable manifest — {e}") from None
    if not os.path.exists(os.path.join(root, ".githooks", "atelier-tests.py")):
        raise Refusal("no .githooks/atelier-tests.py in the repository (or broken link)")
    tests = conf.get("tests") if isinstance(conf, dict) else None
    branch = main_branch(tests)

    files = repository_files(root)
    target = resolve(root, file, files)
    with open(os.path.join(root, target), "rb") as f:
        raw = f.read()
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Refusal(f"{file}: not UTF-8") from None
    # The mutation's refusals (bounds, null mutant) happen before the copy.
    mutated_content, original, mutated = mutate(content, number, replacement)
    exclude = os.path.join(root, git("rev-parse", "--git-path", "info/exclude", cwd=root))
    settings = {"quotepath": origin_config(root, "core.quotePath"), "exclude": None}
    if os.path.isfile(exclude):
        with open(exclude, "rb") as f:
            settings["exclude"] = f.read()
    with open(log, "w") as j:
        j.write(f"spot-mutant {target}:{number}\n- {original}\n+ {mutated}\n")
    code = play(root, log, files, branch, target, raw, mutated_content, arguments, settings)
    print(f"  mutation: {target}:{number}: `{original.strip()}` → `{mutated.strip()}`")
    return code


def play_control(command, copy, env, timeout, log, work):
    """The control run. Return (exit code | None if green, duration, verdict)."""
    code, duration, verdict = test_run("control", command, copy, env, timeout, log, work)
    if code is None:
        print(f"CONTROL TIMED OUT — the unmutated copy exceeds {timeout:g} s")
        return 2, duration, verdict
    if code == 2:
        print("ERROR — atelier-tests refuses to run the control (manifest or usage)")
        return 2, duration, verdict
    if code == 0 and not verdict["run"]:
        print("NOTHING TO RUN — the delta ties the file to no suite to run")
        print("  neither KILLED nor SURVIVED: no test would be run against this mutant")
        relay(verdict)
        return 2, duration, verdict
    if code in (0, 1) and no_test_passed(verdict):
        print(
            "ERROR — no test ran on the control (0 passed, 0 failed): neither KILLED nor SURVIVED"
        )
        relay(verdict)
        return 2, duration, verdict
    if code != 0:
        print(
            "CONTROL RED — the suite already fails without mutation: a KILLED would prove nothing"
        )
        for name in verdict["tests"][:MAX_NAMES]:
            print("  ✗ " + name)
        for cause in verdict["startup"]:
            print("  " + cause)
        relay(verdict)
        return 2, duration, verdict
    return None, duration, verdict


def negative_refusal(state):
    """The header line of a negative control that does not confirm the SURVIVED."""
    print(
        f"ERROR — negative control {state}: the suite does not reject the target made unreadable "
        "— it does not read the file of the copy (absolute path, editable install…), "
        "only looks for an absent pattern in it, or the target's format accepts this content "
        "(YAML, Markdown, template, CSV, .env); if a test fails without a name, only a step that "
        "reads the copy without exercising it (compileall, lint) turns red; neither KILLED nor "
        "SURVIVED"
    )


def play_negative(target, arguments, runner, copy, env, timeout, log, work, mutant_selection):
    """The negative control, after a SURVIVED: the target in the copy is
    replaced by NEGATIVE_CONTROL, same selection. A suite that stays green does
    not read the file of the copy (absolute PYTHONPATH, editable install, login
    profile re-read by `bash -lc`: finding A2 of the register, repros
    `e2_srclayout.py` and `e2b.py`) and its SURVIVED proves nothing. Red without
    a named test (`✗` line) proves nothing either: a step that reads the copy
    without exercising it (`compileall`) is enough to turn red (finding B1 of
    the register, repro `f1_chaine.py chaine`). Return (None, "N test(s): a, b")
    if at least one named test fails (SURVIVED confirmed), otherwise (2, None)
    after printing the header line."""
    command = atelier_command(runner, arguments)
    reset_to_control(copy, env)
    purge_bytecode(copy)
    write_target(copy, target, NEGATIVE_CONTROL)
    selection = list_selection("negative", target, arguments, runner, copy, env, log, work)
    if selection != mutant_selection:
        print(
            "ERROR — different selections between mutant and negative control: "
            "neither KILLED nor SURVIVED"
        )
        return 2, None
    code, _, verdict = test_run("negative", command, copy, env, timeout, log, work)
    if code == 1 and verdict["tests"]:
        names = verdict["tests"][:MAX_NAMES]
        total = len(verdict["tests"]) + verdict["more"]
        return None, f"{total} test(s): " + ", ".join(names) + (" …" if total > len(names) else "")
    if code == 1:
        negative_refusal("red without a named test")
        relay(verdict)
        return 2, None
    if code == 0:
        negative_refusal("green")
        relay(verdict)
        return 2, None
    state = "timeout exceeded" if code is None else f"code {code}"
    print(f"ERROR — negative control without verdict ({state}): the SURVIVED is not confirmed")
    relay(verdict)
    return 2, None


def play(root, log, files, branch, target, raw, mutated_content, arguments, settings):
    """Copy, control, mutant, negative control if the mutant survives; print
    the header line and return the code."""
    _, _, _, _, timeout, no_control, no_negative, _ = arguments
    env = copy_environment()
    # Signals blocked while the directory is created and named: a signal in
    # between would leave a directory the `finally` does not know about.
    signal.pthread_sigmask(signal.SIG_BLOCK, SIGNALS)
    work = tempfile.mkdtemp(prefix="spot-mutant-")
    copy = os.path.join(work, "repo")
    try:
        signal.pthread_sigmask(signal.SIG_UNBLOCK, SIGNALS)
        os.mkdir(guard(work, copy))
        remap_pythonpath(env, root, copy)
        copy_files(root, files, copy)
        # The target was read and mutated before the copy: an edit in between
        # would run the control on B and the mutant on mutation(A) (finding A5
        # of the register, repro `e3_toctou.py`). Identical, the computed
        # mutation holds for the content of the copy.
        with open(guard(copy, os.path.join(copy, target)), "rb") as f:
            if f.read() != raw:
                raise Refusal(
                    f"{target}: modified during the copy — run again once the edit is done"
                )
        runner = take_runner(copy, work)
        prepare_copy(copy, env, files, target, branch, settings)
        command = atelier_command(runner, arguments)

        if no_control:
            mutant_timeout = timeout or TIMEOUT_WITHOUT_CONTROL
            control_selection, control_verdict = None, None
        else:
            control_selection = list_selection(
                "control", target, arguments, runner, copy, env, log, work
            )
            stop, duration, control_verdict = play_control(
                command, copy, env, timeout or TIMEOUT_WITHOUT_CONTROL, log, work
            )
            if stop is not None:
                return stop
            mutant_timeout = timeout or max(TIMEOUT_FLOOR, TIMEOUT_FACTOR * duration)
            reset_to_control(copy, env)

        purge_bytecode(copy)
        write_target(copy, target, mutated_content.encode("utf-8"))
        mutant_selection = list_selection("mutant", target, arguments, runner, copy, env, log, work)
        if control_selection is not None and control_selection != mutant_selection:
            return different_selections(control_selection, mutant_selection)
        code, _, verdict = test_run("mutant", command, copy, env, mutant_timeout, log, work)
        survives = is_survivor(code, verdict)
        inconsistency = inconsistent_counts(control_verdict, verdict) if survives else None
        if inconsistency:
            print(f"ERROR — inconsistent counts: {inconsistency}; neither KILLED nor SURVIVED")
            relay(verdict)
            return 2
        negative_tests = None
        if survives and not no_negative:
            stop, negative_tests = play_negative(
                target,
                arguments,
                runner,
                copy,
                env,
                mutant_timeout,
                log,
                work,
                mutant_selection,
            )
            if stop is not None:
                return stop
        result = conclude_mutant(code, verdict, mutant_timeout)
        if survives and no_negative:
            print("  negative control skipped (--no-negative-control): SURVIVED unconfirmed,")
            print("    the suite may read another file than the one in the copy")
        elif survives:
            print(f"  negative control: red ({negative_tests}) — at least one test reads the copy;")
            print("    this does not prove that the tests that would kill this mutant exercise it")
        if no_control:
            print("  control skipped (--no-control): a pre-existing failure would pass for KILLED,")
            print("    and the selections of control and mutant are not compared")
        return result
    finally:
        # A second signal during the removal would leave it half done: blocked
        # here, it is delivered by `main` once the copy is removed.
        signal.pthread_sigmask(signal.SIG_BLOCK, SIGNALS)
        if not remove(work):
            print(f"spot-mutant: temporary copy not removed: {work}", file=sys.stderr)


def main(argv):
    try:
        arguments = read_arguments(argv)
    except Refusal as e:
        print(f"spot-mutant: {e}", file=sys.stderr)
        return 2
    try:
        root = git("rev-parse", "--show-toplevel")
        git_dir = git("rev-parse", "--absolute-git-dir")
        directory = os.path.join(git_dir, "atelier")
        os.makedirs(directory, exist_ok=True)
    except Refusal as e:
        print(f"spot-mutant: not in a usable git repository — {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"spot-mutant: internal error: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    # One log per run: the pid is unique among the runs alive at the same time
    # (the background-run case). Reused after an old one ended, the pid
    # overwrites its log: acceptable, not purged.
    log = os.path.join(directory, f"spot-mutant.{os.getpid()}.log")

    previous = {s: signal.getsignal(s) for s in SIGNALS}
    for s in SIGNALS:
        signal.signal(s, interrupt)
    try:
        code = run_mutant(root, log, arguments)
    except Refusal as e:
        print(f"spot-mutant: {e}", file=sys.stderr)
        return 2
    except Interruption as e:
        print(f"spot-mutant: interrupted (signal {e.number})", file=sys.stderr)
        return 128 + e.number
    except Exception as e:  # noqa: BLE001 — last safety net, exit 2 and a message
        # Without it, an unforeseen exception would exit with 1: the SURVIVED
        # code, without a verdict (finding S1 of the register).
        print(f"spot-mutant: internal error: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    finally:
        # Original handlers first: a signal left pending during the cleanup is
        # delivered to them on unblocking, not to `interrupt`.
        for s, handler in previous.items():
            signal.signal(s, handler)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, SIGNALS)
    print(f"  log: {log}")
    if os.environ.get("CI"):
        # In CI, nobody pays for the context, and the log dies with the
        # machine: dump it (same rule as atelier-tests).
        print("---- full log ----")
        try:
            print(read_file(log))
        except Refusal as e:
            print(f"spot-mutant: {e}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
