#!/usr/bin/env python3
"""Tracking-file upkeep reminder.

On Stop: if code files changed in an atelier project without the tracking file
being touched, emit a reminder. Display only — never blocks, never returns a
permission decision, always exits 0.
"""

import json
import os
import subprocess
import sys

TRACKING = ("RESTE_A_FAIRE.md", "TODO.md", "ROADMAP.md")
# Extensions and paths that do not count as a code change.
IGNORED = (".md", ".txt", ".lock", ".log", ".json.lock")
IGNORED_DIRS = ("docs/", ".github/", ".claude/", ".githooks/")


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

        status = git("status", "--porcelain", cwd=root)
        if not status.strip():
            if messages:
                print(json.dumps({"systemMessage": "atelier — " + " ".join(messages)}))
            return

        changed_code, tracking_touched = [], False
        for line in status.splitlines():
            path = line[3:].strip().strip('"')
            if " -> " in path:
                path = path.split(" -> ", 1)[1]
            if path in TRACKING:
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
