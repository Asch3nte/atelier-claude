#!/usr/bin/env python3
"""Tracking-file upkeep reminder.

On Stop: if code files changed in an atelier project without the tracking file
being touched, emit a reminder. The current branch's fragment
`.atelier/batches/<branch>.md` counts as the tracking file (no other fragment
does; branch unreadable: only the tracking file counts). In a project equipped
with `.githooks/atelier-tracking.py`, also remind of the fragments merged in the
main branch still waiting to be consolidated. Display only — never blocks,
never returns a permission decision, always exits 0.
"""

import json
import os
import subprocess
import sys

TRACKING = ("RESTE_A_FAIRE.md", "TODO.md", "ROADMAP.md")
# Extensions and paths that do not count as a code change.
IGNORED = (".md", ".txt", ".lock", ".log", ".json.lock")
IGNORED_DIRS = ("docs/", ".github/", ".claude/", ".githooks/")
FRAGMENTS = ".atelier/batches/"


def git(*args, cwd):
    return subprocess.run(
        ("git",) + args,
        cwd=cwd,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=5,
        check=False,
    ).stdout


def main_branch(root):
    """tests.main_branch of the manifest (formerly tests.branche_principale), `main`."""
    try:
        with open(os.path.join(root, ".claude", "project.json"), encoding="utf-8") as f:
            tests = json.load(f).get("tests", {})
        name = tests.get("main_branch", tests.get("branche_principale", "main"))
        return name if isinstance(name, str) and name else "main"
    except Exception:  # noqa: BLE001 — unreadable manifest: the gate says so, not this reminder
        return "main"


def unconsolidated(root, branch):
    """Fragments of the main branch's tree still in the working tree, except the
    branch's own and `<main>.md` (as atelier-tracking.py check)."""
    main = main_branch(root)
    if branch is None or branch == main:
        return 0
    # As the tool: the first of the two refs that exists (the local branch, then
    # origin's, as a CI clone has only the latter), even if it holds no fragment.
    listed = ""
    for ref in (f"refs/heads/{main}", f"refs/remotes/origin/{main}"):
        if git("rev-parse", "-q", "--verify", ref + "^{commit}", cwd=root).strip():
            listed = git("ls-tree", "-r", "-z", "--name-only", ref, "--", FRAGMENTS, cwd=root)
            break
    skip = (f"{FRAGMENTS}{branch}.md", f"{FRAGMENTS}{main}.md")
    return sum(
        1
        for p in listed.split("\0")
        if p.endswith(".md") and p not in skip and os.path.isfile(os.path.join(root, p))
    )


def main():
    try:
        json.load(sys.stdin)
    except Exception:  # noqa: BLE001, S110 — invariant "a hook never fails in a blocking way": unreadable input = nothing to report
        pass

    try:
        cwd = os.getcwd()
        root = git("rev-parse", "--show-toplevel", cwd=cwd).strip()
        if not root:
            return  # not a git repository

        # Atelier projects only: otherwise there is nothing to say.
        if not os.path.isfile(os.path.join(root, ".claude", "project.json")):
            return

        tracking_file = next((f for f in TRACKING if os.path.isfile(os.path.join(root, f))), None)
        if not tracking_file:
            return

        # A struck-through entry has no place in the active file: it goes to the
        # archive, append-only. Mechanical count, without reading the archive.
        messages = []
        try:
            # errors="replace": the count only looks at ASCII, and a non-UTF-8 byte
            # must not silence the whole reminder.
            with open(os.path.join(root, tracking_file), encoding="utf-8", errors="replace") as f:
                struck = sum(1 for l in f if l.startswith("- ") and "~~" in l)
        except OSError:
            struck = 0
        if struck:
            archive = tracking_file[:-3] + ".archive.md"
            messages.append(
                f"{struck} struck-through entry(ies) still in {tracking_file}: "
                f"they go to {archive}, append-only (scribe agent)."
            )

        # Only this branch's fragment stands for the tracking file: another
        # batch's fragment says nothing of the work done here.
        branch = git("symbolic-ref", "-q", "--short", "HEAD", cwd=root).strip() or None
        own_fragment = f"{FRAGMENTS}{branch}.md" if branch else None

        if os.path.isfile(os.path.join(root, ".githooks", "atelier-tracking.py")):
            pending = unconsolidated(root, branch)
            if pending:
                messages.append(
                    f"{pending} merged fragment(s) in {FRAGMENTS} to consolidate: "
                    f"python3 .githooks/atelier-cleanup.py (without it: "
                    f"python3 .githooks/atelier-tracking.py consolidate)."
                )

        # -z: paths are neither quoted nor escaped (a non-ASCII branch name would
        # be, and its fragment never recognised); a rename is "XY new\0old\0".
        # --untracked-files=all: otherwise a new untracked folder collapses to
        # "dir/" and the first fragment of a branch "feat/x" is not recognised.
        status = git("status", "--porcelain", "-z", "--untracked-files=all", cwd=root)
        if not status.strip("\0"):
            if messages:
                print(json.dumps({"systemMessage": "atelier — " + " ".join(messages)}))
            return

        changed_code, tracking_touched = [], False
        records = iter(status.split("\0"))
        for record in records:
            if len(record) < 4:
                continue
            path = record[3:]
            if record[0] in "RC":
                next(records, None)  # the rename's former path
            if path in TRACKING or path == own_fragment:
                tracking_touched = True
                continue
            if path.startswith(IGNORED_DIRS) or path.endswith(IGNORED):
                continue
            changed_code.append(path)

        if changed_code and not tracking_touched:
            preview = ", ".join(changed_code[:3])
            if len(changed_code) > 3:
                preview += f" (+{len(changed_code) - 3})"
            messages.insert(
                0,
                f"{len(changed_code)} code file(s) changed "
                f"without updating {tracking_file}: {preview}. "
                f"If a work item progressed, changed state or finished, "
                f"the tracking file must reflect it (scribe agent).",
            )
        if messages:
            print(json.dumps({"systemMessage": "atelier — " + " ".join(messages)}))
    except Exception:  # noqa: BLE001, S110 — invariant "a hook never fails in a blocking way"
        pass  # a reminder must never get in the way of the work


if __name__ == "__main__":
    main()
    sys.exit(0)
