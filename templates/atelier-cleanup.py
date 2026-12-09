#!/usr/bin/env python3
"""Cleanup at the start of a batch: what the merged batches left behind.

    atelier-cleanup.py [--dry-run]

Run from anywhere inside the repository, on the new batch's branch. Copied
into each project as `.githooks/atelier-cleanup.py`, next to
`atelier-tracking.py`, whose functions it loads from the file beside it.

The code of this script writes only inside the repository and its git common
dir: the logs, worktree entries and branch refs of the common dir; it writes
nothing in HOME, under the temporary root or on `origin`. What it runs does
not carry that guarantee: `consolidate` (templates/atelier-tracking.py)
follows a tracked link when it writes the archive or the active file, and the
repository's git hooks run on `git update-ref` (and `git worktree prune`).

The whole plan is printed first, one line per action, with what is only
listed; then the actions run, in the order below, and each failure or refusal
prints one line. `--dry-run` stops after the plan and writes nothing. No raw
git output is relayed.

1. Fragments: `atelier-tracking.py consolidate --dry-run` gives the fragments
   this pass consolidates; the `Register:` line of each is read from the main
   branch's blob while planning, before `consolidate` deletes the fragment. A
   line of its output that is not recognised is a refusal; what it writes on
   stderr is relayed. Then `consolidate` itself runs as a subprocess, as the
   first action; if it fails, nothing else is done.
2. Logs, in `<git-common-dir>/atelier/` and `<git-common-dir>/worktrees/*/atelier/`:
   `spot-mutant.<pid>.log` and `mutant-ponctuel.<pid>.log` whose pid is dead
   and that are older than an hour; the former names `mutant-ponctuel.log`,
   `porte-*.log`, `porte-pre-commit.json`, older than an hour. Never a
   `*.lock`, never the current `gate-*` files, never a `tests-*.log`.
3. Worktrees whose folder is gone: `git worktree prune`.
4. Branches of an atelier batch, local only: the tip is exactly the second
   parent of a merge commit of the main branch (first-parent history) titled
   `Merge pull request #<n> from <owner>/<branch>`, and
   `git diff-tree -r --name-only --diff-filter=A <merge>^1 <merge>` lists the
   batch's fragment `.atelier/batches/<branch>.md`. Deleted
   by `git update-ref -d refs/heads/<branch> <planned tip>`, which refuses if
   the tip moved since the plan (the tip is in the main branch, so no commit
   is lost). Never the current branch, the main one, or one checked out in a
   worktree. A squash or fast-forward merge is not recognised: kept. A
   long-lived branch merged by PR carries a fragment too (the gate asks one of
   every branch but the main one, templates/atelier-gate.sh:226-228), so it is
   deleted locally as well: its tip is in the main branch, and origin still has it.
   A branch whose `origin/<branch>` (as of the last fetch: no network here) is
   at that same tip is only listed, with GitHub's setting that deletes it.

Listed with the plan, never acted on; each command suggested is quoted with
`shlex.quote`, and none is suggested for a path with a non-printable
character, a link in one of its components (its real path differs), or that
lies in a worktree of the repository (a scratchpad folder: also one that holds
a worktree or the common dir), the reason being given instead.

- The registers cited by the fragments consolidated here: the first word
  after `Register:` (no command if the line holds more), `~` expanded, with the `mkdir -p` and `mv -n` that
  archive it as `<register's folder>/archive/<name>`. No command either when
  the path is not absolute, the register is absent, or the target exists.
- The scratchpad folders `<tmp root>/s/<id>/scratchpad/<...>` those registers
  cite, each with the `rm -r` to run oneself once sure nothing uses it. A path
  between backquotes may hold spaces; a bare one ends at the first blank, so a
  bare citation not set off by blanks or line ends is ambiguous: no command.
- The processes of this user whose cwd or an argv element lies under the
  temporary root: pid, age, command. This process and its ancestors are
  never listed; a process of another user cannot be read and is not seen.

The temporary root is `ATELIER_CLEANUP_TMP_ROOT` when set (reserved for the
tests), `/tmp/claude-<uid>` otherwise.

Departures from the scoping (docs/scoping/workflow-audit.md, batch E), to be
told: registers are listed, not moved; scratchpad folders are listed, not
removed; processes are listed, not signalled; nothing is deleted on origin.
Each of these acted outside the repository on a path or a remote that the
text of a merged fragment pointed at.

Exit 0 (done, or nothing to do), 1 (an action failed or was refused, or once
an action has started: an interruption, an unexpected error or a closed
output; the actions left are not run, the summary is printed if it still
can be), 2 (an error, an interruption or a closed output before any action,
or `consolidate` failing as the first action). SIGTERM and SIGHUP are an
interruption, as Ctrl-C; all three are ignored once the summary is printed.
A `--dry-run` with a refusal exits 1. A reader that closes the output early
(`| head`) is only noticed at the next line written: the actions may have
begun by then.
"""

import importlib.util
import os
import re
import shlex
import signal
import subprocess
import sys
import time

TMP_ROOT_VARIABLE = "ATELIER_CLEANUP_TMP_ROOT"
REGISTER = re.compile(r"^Register:[ \t]*(\S*)(.*)$", re.MULTILINE)
PREFIX = "atelier-tracking: "
WOULD = "would consolidate "
DONE = "consolidated "
STAGE = "commit it as "
# The notes `consolidate` prints (templates/atelier-tracking.py, `notes.append`);
# any other line is not understood, so refused rather than ignored.
NOTES = re.compile(
    r"^(?:nothing to consolidate"
    r"|ignored \S+\.md \(named after the main branch\)"
    r"|\S+\.md differs from '.*': the version of '.*' is consolidated, the working copy is deleted"
    r"|\S+\.md: already in .+, block not repeated)$"
)
PID_LOG = re.compile(r"^(?:spot-mutant|mutant-ponctuel)\.([0-9]+)\.log$")
# Not `tests-<mode>.log`: still the current name in atelier-tests.py on main
# (templates/atelier-tests.py:1068, read 2026-12-09), written by a live run
# that may be silent for over an hour; to come back once batch B1 is merged.
OLD_LOG = re.compile(r"^(?:mutant-ponctuel\.log|porte-.+\.log|porte-pre-commit\.json)$")
PR_MERGE = re.compile(r"^Merge pull request #([0-9]+) from [^/\s]+/(\S+)$")
LOG_AGE = 3600
AUTO_DELETE = "GitHub's setting 'Automatically delete head branches' deletes it at the merge"

T = None  # atelier-tracking.py, loaded from the file beside this one


class Error(Exception):
    """An error before any action: exit 2, after one line."""


class Actions:
    """What the action phase did, for the summary: the actions that succeeded,
    those that failed, and whether the phase has begun (exit 2 only before)."""

    def __init__(self):
        self.started = False
        self.done = 0
        self.failures = []

    def ok(self, count=1):
        self.done += count

    def fail(self, line):
        self.failures.append(line)


def tracking_path():
    """atelier-tracking.py beside this file: `abspath` keeps a link's own folder,
    so `.githooks/atelier-cleanup.py` finds `.githooks/atelier-tracking.py`."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "atelier-tracking.py")


def load_tracking():
    """The module atelier-tracking.py beside this file."""
    path = tracking_path()
    if not os.path.isfile(path):
        raise Error(f"{path} is missing: copy it from the atelier's templates/")
    sys.dont_write_bytecode = True  # --dry-run writes nothing, not even __pycache__
    spec = importlib.util.spec_from_file_location("atelier_tracking", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def say(line):
    print(f"atelier-cleanup: {line}", flush=True)


def complain(line):
    """One line on stderr; a reader gone (`2>&1 | true`) silences it, so that the
    exit code stays the contract's and not the 120 of a failed flush at exit."""
    try:
        print(f"atelier-cleanup: {line}", file=sys.stderr, flush=True)
    except BrokenPipeError:
        silence(sys.stderr)


def first_line(data):
    lines = data.decode("utf-8", "replace").strip().splitlines() if data else []
    return lines[0] if lines else ""


def visible(text):
    """text on one line: each non-printable character (a line break, an escape
    sequence) written as its Python escape, so that no path or argv forges a line."""
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in text)


def under(path, folder):
    """True if path is folder or lies inside it (both already normalised)."""
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def shown(path, root):
    """path relative to the repository when inside it, else as is; visible."""
    return visible(os.path.relpath(path, root) if under(path, root) else path)


def git_out(root, *args):
    return T.git(root, *args).decode("utf-8", "replace")


def common_dir(root):
    return os.path.join(root, git_out(root, "rev-parse", "--git-common-dir").strip())


def worktree_paths(root):
    """Folders of the worktrees of the repository, this one included."""
    return [
        line[len("worktree ") :]
        for line in git_out(root, "worktree", "list", "--porcelain").splitlines()
        if line.startswith("worktree ")
    ]


# -- 1. fragments --------------------------------------------------------------


def read_consolidate(r, verb):
    """(fragment names after verb, notes, lines not understood) of a run of
    `consolidate`; its stderr counts among the notes."""
    names, notes, unknown = [], [], []
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        text = line[len(PREFIX) :] if line.startswith(PREFIX) else None
        if text is None:
            unknown.append(line)
        elif text.startswith(verb):
            path = text[len(verb) :]
            if path.startswith(T.FRAGMENTS) and path.endswith(".md"):
                names.append(path[len(T.FRAGMENTS) : -len(".md")])
            else:
                unknown.append(line)
        elif NOTES.match(text):
            if not text.startswith("nothing to consolidate"):
                notes.append(text)
        elif text.startswith(STAGE):
            notes.append(text)
        else:
            unknown.append(line)
    notes += [f"consolidate: {e}" for e in r.stderr.decode("utf-8", "replace").splitlines() if e]
    return names, notes, unknown


def consolidated_names(root, refusals):
    """(names the coming `consolidate` handles, its notes); Error if it fails."""
    r = subprocess.run(
        [sys.executable, tracking_path(), "consolidate", "--dry-run"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if r.returncode != 0:
        raise Error(f"consolidate --dry-run failed: {first_line(r.stderr) or r.returncode}")
    names, notes, unknown = read_consolidate(r, WOULD)
    for line in unknown:
        refusals.append(f"line of consolidate --dry-run not understood: {visible(line)}")
    return names, notes


def register_of(text):
    """(first word after `Register:`, `~` expanded; whether the line holds more
    than that word) in a fragment's text; None if there is no such line.
    Relative or empty: left to the caller to refuse."""
    m = REGISTER.search(text)
    return (os.path.expanduser(m.group(1)), bool(m.group(2).strip())) if m else None


# -- listed: registers, scratchpad folders, processes ---------------------------


def not_proposed(path, inside):
    """Why no command is suggested for path, "" if one can be: a non-printable
    character, a link in a component, or a place inside one of the folders of
    inside (the worktrees of the repository, and its common dir for a folder)."""
    if not path.isprintable():
        return "a non-printable character in the path"
    real = os.path.realpath(path)
    if real != os.path.normpath(path):
        return f"reached through a link (real path {visible(real)})"
    for folder in inside:
        if under(real, folder):
            return f"inside {visible(folder)}, which belongs to the repository"
    return ""


def list_registers(root, commit, names, inside, listed):
    """The registers the fragments consolidated here cite, each with the commands
    that archive it; [(fragment name, register)] of those that can be read."""
    on_main = T.merged_fragments(root, commit)
    readable, seen = [], set()
    for name in names:
        blob = on_main.get(name)
        text = T.git(root, "cat-file", "blob", blob).decode("utf-8", "replace") if blob else ""
        found = register_of(text)
        if found is None:
            continue
        path, more = found
        fragment = f"{T.FRAGMENTS}{name}.md"
        if not os.path.isabs(path):
            listed.append(
                f"register {visible(path)} of {fragment} — not proposed: not an absolute path"
            )
            continue
        if more:
            listed.append(
                f"register {visible(path)} of {fragment} — not proposed: ambiguous Register line"
            )
            continue
        path = os.path.normpath(path)
        if path in seen:
            continue
        seen.add(path)
        target = os.path.join(os.path.dirname(path), "archive", os.path.basename(path))
        head = f"register {visible(path)} of {fragment}"
        if os.path.isfile(path):
            readable.append((fragment, path))
        why = not_proposed(path, inside)
        if not why and not os.path.lexists(path):
            why = "not found"
        elif not why and not os.path.isfile(path):
            why = "not a regular file"
        elif not why and os.path.lexists(target):
            why = f"{visible(target)} exists"
        if why:
            listed.append(f"{head} — not proposed: {why}")
            continue
        folder = shlex.quote(os.path.dirname(target))
        listed.append(
            f"{head}, to archive yourself: mkdir -p -- {folder} && "
            f"mv -n -- {shlex.quote(path)} {shlex.quote(target)}"
        )
    return readable


def scratch_folders(text, tmp_root):
    """{folder: ambiguous} of the folders `<tmp root>/s/<id>/scratchpad/<...>`
    cited by a register's text: between backquotes first, where a space belongs
    to the path and nothing is stripped, then bare, where a blank ends it. A bare
    citation not set off by an ASCII blank or the start before and the end of the
    line (or closing punctuation then a blank) after, or holding a quote or
    bracket, may be the head of a longer path: ambiguous, unless the same folder is also cited unambiguously."""
    head = re.escape(tmp_root.rstrip("/")) + r"/s/[^/\s]+/scratchpad/"
    quoted = re.compile("`(" + head + "[^`\n]+)`")
    candidates = [(m.group(1), False) for m in quoted.finditer(text)]
    bare = quoted.sub(" ", text)  # so that `.../run 2/` is not also read as `.../run`
    for m in re.finditer(head + r"[^\s`]+", bare):
        word = m.group(0)
        stripped = word.rstrip(".,;:")
        before = bare[m.start() - 1 : m.start()]
        after = bare[m.end() : m.end() + 1]
        # Unambiguous: set off by the start or an ASCII blank before, and the end
        # of the line after, or closing punctuation then an ASCII blank.
        delimited = before in ("", " ", "\t", "\n") and (
            after in ("", "\n", "\r") or (stripped != word and after in (" ", "\t"))
        )
        glued = any(c in stripped for c in "'\"<>()[]")
        candidates.append((stripped, not delimited or glued))
    found = {}
    for candidate, ambiguous in candidates:
        path = os.path.normpath(candidate)
        parts = os.path.relpath(path, tmp_root).split(os.sep)
        if len(parts) >= 4 and parts[0] == "s" and parts[2] == "scratchpad" and ".." not in parts:
            found[path] = found.get(path, True) and ambiguous
    # A folder inside another one cited unambiguously goes with it.
    return {
        p: a
        for p, a in sorted(found.items())
        if not any(under(p, q) and p != q and not found[q] for q in found)
    }


def list_scratch(registers, tmp_root, inside, listed):
    """The scratchpad folders the registers cite, for the person to remove:
    nothing under the temporary root is removed by this script."""
    real_root = os.path.realpath(tmp_root)
    seen = set()
    for fragment, register in registers:
        try:
            text = T.read(register)
        except (OSError, ValueError) as e:
            listed.append(f"register {visible(register)} of {fragment} not read: {e}")
            continue
        for folder, ambiguous in scratch_folders(text, tmp_root).items():
            if folder in seen or not os.path.lexists(folder):
                continue
            seen.add(folder)
            head = f"scratchpad folder {visible(folder)}, cited by the register {visible(register)}"
            why = not_proposed(folder, inside)
            if not why and not under(os.path.realpath(folder), real_root):
                why = f"outside the real temporary root {visible(real_root)}"
            if not why:
                held = next((w for w in inside if under(w, folder)), None)
                if held:
                    why = f"holds {visible(held)}, which belongs to the repository"
            if not why and ambiguous:
                why = "ambiguous citation (bare, not set off by blanks or line ends)"
            if why:
                listed.append(f"{head} — not proposed: {why}")
            else:
                listed.append(
                    f"{head}, left in place; once nothing uses it: rm -r -- {shlex.quote(folder)}"
                )


def proc_info(pid):
    """{uid, start, cwd, argv} of a process, None if it cannot be read."""
    base = f"/proc/{pid}"
    try:
        with open(f"{base}/status", encoding="utf-8", errors="replace") as f:
            uid = next(int(line.split()[1]) for line in f if line.startswith("Uid:"))
        with open(f"{base}/stat", encoding="utf-8", errors="replace") as f:
            start_ticks = int(f.read().rsplit(")", 1)[1].split()[19])
        with open(f"{base}/cmdline", "rb") as f:
            argv = [os.fsdecode(a) for a in f.read().split(b"\0") if a]
        cwd = os.readlink(f"{base}/cwd")
    except (OSError, ValueError, IndexError, StopIteration):
        return None
    return {"uid": uid, "start": start_ticks, "cwd": cwd, "argv": argv}


def boot_time():
    with open("/proc/stat", encoding="utf-8") as f:
        return next(int(line.split()[1]) for line in f if line.startswith("btime "))


def processes():
    """{pid: info} of the readable processes, this one and its ancestors aside."""
    mine, pid = set(), os.getpid()
    while pid > 1 and pid not in mine:
        mine.add(pid)
        try:
            with open(f"/proc/{pid}/status", encoding="utf-8", errors="replace") as f:
                pid = next(int(line.split()[1]) for line in f if line.startswith("PPid:"))
        except (OSError, ValueError, StopIteration):
            break
    found = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit() and int(entry) not in mine:
            info = proc_info(int(entry))
            if info:
                found[int(entry)] = info
    return found


def holds(info, folder):
    """True if the process has its cwd in folder or names it in an argv element."""
    return under(info["cwd"], folder) or any(folder in arg for arg in info["argv"])


def describe(pid, info, boot, ticks):
    age = int(time.time() - (boot + info["start"] / ticks))
    command = visible(shlex.join(info["argv"]))[:80] or "?"
    return f"pid {pid}, {age // 3600} h {age % 3600 // 60:02d} min, {command}"


def list_processes(tmp_root, listed):
    """The processes of this user working under the temporary root; none is signalled."""
    if not os.path.isdir("/proc"):
        return
    boot, ticks = boot_time(), os.sysconf("SC_CLK_TCK")
    for p, i in sorted(processes().items()):
        if i["uid"] == os.getuid() and holds(i, tmp_root):
            listed.append(
                f"process under {visible(tmp_root)}, left running: {describe(p, i, boot, ticks)}"
            )


# -- 2. logs -------------------------------------------------------------------


def pid_alive(pid):
    """False only when no process has this pid (ESRCH); a pid of another user is alive."""
    if pid <= 0:
        return True  # 0 and below name process groups, never a log's writer
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OverflowError:
        return False  # beyond any pid the kernel hands out
    return True


def plan_logs(root, common, plan):
    folders = [os.path.join(common, "atelier")]
    worktrees = os.path.join(common, "worktrees")
    if os.path.isdir(worktrees):
        folders += sorted(
            os.path.join(e.path, "atelier")
            for e in os.scandir(worktrees)
            if e.is_dir(follow_symlinks=False)
        )
    now = time.time()
    logs = []
    for folder in folders:
        if os.path.islink(folder) or not os.path.isdir(folder):
            continue
        for e in sorted(os.scandir(folder), key=lambda e: e.name):
            if e.name.endswith(".lock") or not e.is_file(follow_symlinks=False):
                continue
            m = PID_LOG.match(e.name)
            if not m and not OLD_LOG.match(e.name):
                continue
            if now - e.stat(follow_symlinks=False).st_mtime <= LOG_AGE:
                continue
            if m and pid_alive(int(m.group(1))):
                continue
            plan.append(f"delete log {shown(e.path, root)}")
            logs.append(e.path)
    return logs


# -- 3. worktrees --------------------------------------------------------------


def plan_worktrees(root, plan):
    """Names of the stale worktree entries (`prune -n -v` writes them on stderr)."""
    try:
        r = subprocess.run(
            ["git", "-C", root, "worktree", "prune", "-n", "-v"], capture_output=True, check=False
        )
    except OSError as e:
        raise Error(f"git cannot be run ({e.strerror})") from e
    if r.returncode != 0:
        raise Error(f"git worktree prune -n failed: {first_line(r.stderr)}")
    # The message around the name is translated; `worktrees/<name>` is not.
    names = sorted(set(re.findall(r"worktrees/([^\s:]+)", r.stderr.decode("utf-8", "replace"))))
    for name in names:
        plan.append(f"prune worktree entry worktrees/{visible(name)} (its folder is gone)")
    return names


# -- 4. branches ---------------------------------------------------------------


def merged_tips(root, commit, candidates):
    """{branch: {tip: PR number}} from the PR merge commits of the main branch
    whose second parent is the tip of a branch of candidates ({branch: {tips}})
    and that added the branch's own fragment: the merges of atelier batches."""
    tips = {}
    out = T.git(root, "log", "--first-parent", "--merges", "-z", "--format=%H%x1f%P%x1f%s", commit)
    for rec in out.decode("utf-8", "replace").split("\0"):
        merge, _, rest = rec.strip("\n").partition("\x1f")
        parents, _, subject = rest.partition("\x1f")
        parents = parents.split()
        m = PR_MERGE.match(subject)
        if not (m and len(parents) == 2 and parents[1] in candidates.get(m.group(2), ())):
            continue
        if fragment_added(root, parents[0], merge, m.group(2)):
            tips.setdefault(m.group(2), {})[parents[1]] = m.group(1)
    return tips


def fragment_added(root, first_parent, merge, branch):
    """True if the merge added `.atelier/batches/<branch>.md` to its first parent.
    `diff-tree` between two commits: no `--diff-merges` (git 2.31 and later), and
    no rename detection, plumbing reading no `diff.renames` (a file renamed into
    the fragment counts as added: it is the fragment)."""
    fragment = f"{T.FRAGMENTS}{branch}.md"
    out = T.git(
        root,
        "diff-tree",
        "-r",
        "--name-only",
        "--diff-filter=A",
        "-z",
        first_parent,
        merge,
        "--",
        fragment,
    )
    return fragment in os.fsdecode(out).split("\0")


def checked_out(root):
    branches = set()
    for line in git_out(root, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("branch refs/heads/"):
            branches.add(line[len("branch refs/heads/") :])
    return branches


def ref_tips(root, prefix):
    tips = {}
    out = git_out(root, "for-each-ref", "--format=%(objectname) %(refname)", prefix)
    for line in out.splitlines():
        sha, _, ref = line.partition(" ")
        tips[ref[len(prefix) :]] = sha
    return tips


def plan_branches(root, main, commit, plan, refusals, listed):
    """[(branch, PR, tip)] of the local branches to delete; origin is never touched,
    a branch still there is only listed."""
    local, origin = ref_tips(root, "refs/heads/"), ref_tips(root, "refs/remotes/origin/")
    candidates = {}
    for found in (local, origin):
        for branch, sha in found.items():
            if branch not in (main, "HEAD") and not branch.startswith("-"):
                candidates.setdefault(branch, set()).add(sha)
    tips = merged_tips(root, commit, candidates) if candidates else {}
    if not tips:
        return []
    current = T.current_branch(root)
    busy = checked_out(root)
    deleted = []
    for branch, sha in sorted(local.items()):
        pr = tips.get(branch, {}).get(sha)
        if pr is None:
            continue
        if branch == current or branch in busy:
            refusals.append(f"branch {branch} kept: checked out (merged by PR #{pr})")
            continue
        plan.append(f"delete branch {branch} (merged by PR #{pr})")
        deleted.append((branch, pr, sha))
    for branch, sha in sorted(origin.items()):
        pr = tips.get(branch, {}).get(sha)
        if pr is not None:
            listed.append(
                f"origin/{branch} (merged by PR #{pr}) is still on origin as of the last "
                f"fetch, left there: {AUTO_DELETE}"
            )
    return deleted


# -- the command ---------------------------------------------------------------


def interrupted(signum, frame):
    """SIGTERM and SIGHUP as Ctrl-C: the summary is printed (cleanup). Further
    signals are ignored from here on: a second one landing after `main` returned
    would otherwise find the default action back (measured 2026-12-09: 4 of 40
    double SIGTERMs exited -15)."""
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, signal.SIG_IGN)
    raise KeyboardInterrupt


def silence(stream):
    """A standard stream closed by its reader (`| head`, `| true`): what is still
    written goes to /dev/null, so that neither a later line nor the flush at
    exit fails (measured 2026-12-09 through `| true`: exit 2 then 120)."""
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, stream.fileno())
    os.close(devnull)


def cleanup(root, dry_run, actions):
    main = T.main_branch(root)
    commit = T.main_commit(root, main)
    tmp_root = os.environ.get(TMP_ROOT_VARIABLE) or f"/tmp/claude-{os.getuid()}"
    tmp_root = os.path.normpath(tmp_root)
    common = common_dir(root)
    inside = sorted({os.path.realpath(p) for p in worktree_paths(root)})
    plan, refusals, listed = [], [], []

    names, notes = consolidated_names(root, refusals)
    # While planning: `consolidate` deletes the fragments that name the registers.
    registers = list_registers(root, commit, names, inside, listed)
    for name in names:
        plan.append(f"consolidate {T.FRAGMENTS}{name}.md")
    logs = plan_logs(root, common, plan)
    worktrees = plan_worktrees(root, plan)
    local = plan_branches(root, main, commit, plan, refusals, listed)
    list_scratch(registers, tmp_root, inside + [os.path.realpath(common)], listed)
    list_processes(tmp_root, listed)

    try:
        say(f"plan, {len(plan)} action(s)" + (":" if plan else ""))
        for line in plan:
            print(f"  {line}", flush=True)
        for line in notes + listed:
            say(line)
        for line in refusals:
            say(line)
        if dry_run:
            say("dry run: nothing done")
            return 1 if refusals else 0
    except BrokenPipeError:
        silence(sys.stdout)  # the plan was not read in full: nothing is done
        return 2

    try:
        act(root, names, logs, worktrees, local, actions)
    except Error as e:
        if not actions.done and not actions.failures:
            say(str(e))  # `consolidate` failed as the first action: nothing else run
            return 2
        actions.fail(str(e))
    except BaseException as e:  # Ctrl-C included: the summary is due once anything is done
        if not actions.started:
            raise
        if isinstance(e, BrokenPipeError):
            silence(sys.stdout)
            what = "standard output closed"
        elif isinstance(e, KeyboardInterrupt):
            what = "interrupted"
        else:
            what = f"{type(e).__name__}: {e}"
        actions.fail(f"{what}; the actions left were not run")

    # A failure here (signal, closed or broken output) reaches `main`, which
    # answers 1 since actions.started is set.
    closed = False
    try:
        for line in actions.failures:
            say(line)
        say(
            f"done, {actions.done} of {len(plan)} action(s); "
            f"{len(actions.failures)} failed, {len(refusals)} refused"
        )
    except BrokenPipeError:
        silence(sys.stdout)
        closed = True
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, signal.SIG_IGN)
    return 1 if closed or actions.failures or refusals else 0


def act(root, names, logs, worktrees, local, actions):
    """The actions of the plan, in its order; Error if `consolidate` fails."""
    actions.started = True
    if names:
        r = subprocess.run(
            [sys.executable, tracking_path(), "consolidate"],
            cwd=root,
            capture_output=True,
            check=False,
        )
        if r.returncode != 0:
            raise Error(
                f"consolidate failed, nothing else done: {first_line(r.stderr) or r.returncode}"
            )
        done, notes, unknown = read_consolidate(r, DONE)
        actions.ok(len(done))
        for line in notes:
            say(line)
        for line in unknown:
            actions.fail(f"line of consolidate not understood: {visible(line)}")
        if sorted(done) != sorted(names):
            actions.fail(f"consolidate handled {sorted(done)}, the plan said {sorted(names)}")

    for path in logs:
        try:
            os.unlink(path)
            actions.ok()
        except FileNotFoundError:
            pass  # gone since the plan: nothing done, nothing failed
        except OSError as e:
            actions.fail(f"deleting log {shown(path, root)} failed: {e.strerror}")

    if worktrees:
        code, _, err = T.git_run(root, "worktree", "prune")
        if code != 0:
            actions.fail(f"git worktree prune failed: {err}")
        else:
            actions.ok(len(worktrees))

    for branch, pr, sha in local:
        code, _, err = T.git_run(root, "update-ref", "-d", f"refs/heads/{branch}", sha)
        if code != 0:
            actions.fail(f"git refused to delete branch {branch} (PR #{pr}): {err}")
        else:
            actions.ok()


def main(argv):
    global T
    if argv not in ([], ["--dry-run"]):
        complain("usage: atelier-cleanup.py [--dry-run]")
        return 2
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, interrupted)
    actions = Actions()
    try:
        T = load_tracking()
        root = T.git(os.getcwd(), "rev-parse", "--show-toplevel").decode().strip()
        return cleanup(root, argv == ["--dry-run"], actions)
    except BrokenPipeError:
        silence(sys.stdout)  # a line said while planning, or the summary
        return 1 if actions.started else 2
    except KeyboardInterrupt:
        if actions.started:
            complain("interrupted after the actions began")
            return 1
        complain("interrupted before any action")
        return 2
    except Exception as e:  # noqa: BLE001 — exit 2 before any action, 1 after, by contract
        known = (Error, OSError) + ((T.Failure,) if T else ())
        complain(str(e) if isinstance(e, known) else f"{type(e).__name__}: {e}")
        return 1 if actions.started else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
