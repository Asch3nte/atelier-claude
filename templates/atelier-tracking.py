#!/usr/bin/env python3
"""Consolidation of the batch fragments: tracking without an archiving PR.

    atelier-tracking.py consolidate [--dry-run]
    atelier-tracking.py check [--branch <name>] [--base <commit>]

Run from anywhere inside the repository. Copied into each project as
`.githooks/atelier-tracking.py`; its presence is what makes a project
"equipped" for fragments (the pre-commit gate and the Stop hook read it so).

A batch carries its tracking in its fragment `.atelier/batches/<branch>.md`
(the branch name may hold `/`: `feat/x` -> `.atelier/batches/feat/x.md`):

    line 1          the scope declaration (`Scope:` / `Exempt:`), read by the gate
    Register: <path>
    ## State        true before and after the merge
    ## Archive      optional: the exact text to append to the archive
    ## Residues     optional: open entries (`- [ ]`) to pour into the active file

A fragment holding neither `## Archive` nor `## Residues` (the former,
declaration-only form) is consolidated by being deleted.

consolidate
    For each fragment present in the working tree AND in the tree of the main
    branch ("merged": the path exists there, whatever way it was merged), in
    path order: append its `## Archive` section to `<tracking>.archive.md`,
    after a marker `<!-- atelier-fragment: <name> <blob> <date> -->`; insert
    its `## Residues` section in the active tracking file just before the line
    `<!-- atelier:residues -->`; delete the fragment. The text consolidated is
    the main branch's blob. The current branch's own fragment, when it differs
    from main's (a batch reusing a merged name, with its new declaration), is
    left alone. Any other working copy that differs from main's blob is
    deleted, a note says so, and main's version is consolidated: a link, or a
    regular file whose content is committed in HEAD (recoverable from git).
    A regular file that differs from HEAD (an edit not committed, or a file
    never committed) is refused, with nothing written: it would be lost with
    no copy anywhere; commit or restore it, then consolidate again. A fragment whose marker
    (same name and blob) is already in the archive is only deleted (a rerun,
    or a merge that brought it). `<main>.md` is never consolidated, only
    reported. A rerun after an interruption finishes the job (the archive is
    written first; on such a rerun, residues already in the active file as
    whole identical lines are not poured again). A `## ` heading other than the three above is an error.
    Nothing is staged: the command to stage the paths is printed (valid from
    any directory: it starts with a `cd` to the root when run from elsewhere). `--dry-run` prints the
    plan and writes nothing.
    Refused on the main branch itself: consolidation is the first change of a
    batch's branch.
    Exit 0 (done, or nothing to do), 2 (error: nothing has been written, except
    if a write itself fails).

check
    1 if: a merged fragment is still in the working tree of a branch other
    than the main one (its own fragment excepted when it differs from main's);
    the archive is not "append only" with respect to the merge base with the
    main branch (the main branch itself if there is none, as in a shallow CI
    clone), or to `--base` when given: the committed blobs HEAD:<archive> and
    <base>:<archive> are compared as bytes (a line-ending or encoding rewrite
    is a rewrite; the working copy is not read); a block appended since that base carries a marker that the archive
    holds twice (same name and blob); the active file holds the residues line
    more than once. One line per finding. 0 if clean, 2 on error.
    `--branch <name>` stands for the current branch when HEAD is detached;
    without it, a detached HEAD skips the "merged and not consolidated" finding.
    The CI does not pass it: on a pull request that finding would fire on every
    fragment merged since the branch left main (the branch never carried them,
    measured with a scripted repository), so only the local gate enforces
    "consolidated first" (`--no-verify` shows in review; the cost of an
    oversight is that the next batch consolidates). `--base <commit>` is the
    CI's way to name the real base of a pull request (its event's base sha,
    fetched) when the clone is shallow and merge-base finds none.
    Known limit: a duplicate or rewrite that reached the main branch itself is
    invisible (the base is then HEAD); the CI on a push does not see it.

The main branch is read as the gate reads it: exactly `tests.main_branch` of
`.claude/project.json` (formerly `tests.branche_principale`; both at once is an
error), `main` if absent; here in the working tree, not the index. Its commit
is `refs/heads/<main>`, otherwise `refs/remotes/origin/<main>` (CI clones have
only the latter). The tracking file is the first of RESTE_A_FAIRE.md, TODO.md,
ROADMAP.md present at the root (same list as hooks/tracking_check.py); its
archive is the same name ending in `.archive.md`.
"""

import datetime
import json
import os
import re
import shlex
import subprocess
import sys
import unicodedata

TRACKING = ("RESTE_A_FAIRE.md", "TODO.md", "ROADMAP.md")
FRAGMENTS = ".atelier/batches/"
MANIFEST = ".claude/project.json"
RESIDUES_LINE = "<!-- atelier:residues -->"
MARKER = re.compile(r"<!-- atelier-fragment: (.+) ([0-9a-f]+) (\S+) -->")
MARKER_BYTES = re.compile(rb"<!-- atelier-fragment: (.+) ([0-9a-f]+) (\S+) -->")
SECTIONS = ("State", "Archive", "Residues")


class Failure(Exception):
    """An error that stops the command with exit 2, after one line."""


def git_run(root, *args):
    """(exit code, stdout bytes, first stderr line) of a git command run at root."""
    try:
        r = subprocess.run(
            ["git", "--literal-pathspecs", "-C", root, *args], capture_output=True, check=False
        )
    except OSError as e:
        raise Failure(f"git cannot be run ({e.strerror})") from e
    err = r.stderr.decode("utf-8", "replace").strip().splitlines()
    return r.returncode, r.stdout, err[0] if err else f"git {args[0]} failed"


def git(root, *args):
    """stdout (bytes) of a git command run at root; Failure if it fails."""
    code, out, err = git_run(root, *args)
    if code != 0:
        raise Failure(err)
    return out


def main_branch(root):
    """tests.main_branch (or its former name) of the working-tree manifest, `main`."""
    try:
        with open(os.path.join(root, MANIFEST), encoding="utf-8") as f:
            manifest = json.load(f)
    except FileNotFoundError:
        return "main"
    except (OSError, ValueError, RecursionError) as e:
        raise Failure(f"{MANIFEST} unreadable ({e})") from e
    tests = manifest.get("tests", {}) if isinstance(manifest, dict) else None
    if not isinstance(tests, dict):
        raise Failure(f"{MANIFEST}: the root and 'tests' must be objects")
    if "main_branch" in tests and "branche_principale" in tests:
        raise Failure(f"{MANIFEST}: both tests.main_branch and tests.branche_principale are set")
    name = tests.get("main_branch", tests.get("branche_principale", "main"))
    if not isinstance(name, str) or not name.strip() or name != name.strip():
        raise Failure(f"{MANIFEST}: tests.main_branch must be a non-empty branch name")
    return name


def main_commit(root, main):
    """The commit of the main branch: local branch first, then origin's."""
    for ref in (f"refs/heads/{main}", f"refs/remotes/origin/{main}"):
        try:
            return git(root, "rev-parse", "-q", "--verify", ref + "^{commit}").decode().strip()
        except Failure:
            continue
    raise Failure(f"main branch '{main}' unreadable (neither refs/heads/ nor origin)")


def current_branch(root):
    """Short name of the checked-out branch, None when HEAD is detached.

    `git symbolic-ref -q` exits 1 for a detached HEAD and 128 on any other
    failure (read in git's documentation, not measured here): only the former
    means detached.
    """
    code, out, err = git_run(root, "symbolic-ref", "-q", "--short", "HEAD")
    if code == 1:
        return None
    if code != 0:
        raise Failure(err)
    return out.decode("utf-8", "replace").strip() or None


def merged_fragments(root, commit):
    """{fragment name: blob} of the fragments in the tree of commit."""
    found = {}
    for rec in git(root, "ls-tree", "-r", "-z", commit, "--", FRAGMENTS).split(b"\0"):
        meta, _, path = rec.partition(b"\t")
        fields = meta.split()
        if len(fields) != 3 or fields[1] != b"blob":
            continue
        rel = os.fsdecode(path)
        if rel.startswith(FRAGMENTS) and rel.endswith(".md"):
            found[rel[len(FRAGMENTS) : -len(".md")]] = fields[2].decode()
    return found


def fragment_path(root, name):
    return os.path.join(root, FRAGMENTS + name + ".md")


def same_as(root, name, blob):
    """True if the working copy of the fragment is a regular file holding blob."""
    path = fragment_path(root, name)
    if os.path.islink(path) or not os.path.isfile(path):
        return False
    return git(root, "hash-object", "--", FRAGMENTS + name + ".md").decode().strip() == blob


def sections(text, name):
    """{section title: body} of the `## <title>` sections of a fragment; the body
    loses its leading and trailing blank lines. A section ends at the next `## `."""
    found, current = {}, None
    for line in text.splitlines(keepends=True):
        if line.startswith("## "):
            title = line[3:].strip()
            if title not in SECTIONS:
                raise Failure(
                    f"{FRAGMENTS}{name}.md: unknown section '## {title}' "
                    f"(known: {', '.join(SECTIONS)}); a fragment already merged can only be "
                    f"fixed in the main branch, or removed with git rm (its residues are then lost)"
                )
            current = title
            if current in found:
                raise Failure(f"{FRAGMENTS}{name}.md: section '## {current}' appears twice")
            found[current] = []
            continue
        if current:
            found[current].append(line)
    for title, lines in found.items():
        while lines and not lines[0].strip():
            lines.pop(0)
        while lines and not lines[-1].strip():
            lines.pop()
        found[title] = "".join(lines).rstrip("\r\n")
    return found


def tracking_file(root):
    return next((f for f in TRACKING if os.path.isfile(os.path.join(root, f))), None)


def read(path):
    """Text of a file, line endings kept; "" if absent. A byte that is not UTF-8
    is kept as a surrogate (errors="surrogateescape"), so that it blocks nothing
    and a file written back with the same handler is unchanged byte for byte."""
    try:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
            return f.read()
    except FileNotFoundError:
        return ""
    except OSError as e:
        raise Failure(f"{path}: unreadable ({e})") from e


def head_blob(root, name):
    """Blob of the fragment in HEAD's tree, None if HEAD does not hold the path."""
    for rec in git(root, "ls-tree", "-z", "HEAD", "--", FRAGMENTS + name + ".md").split(b"\0"):
        meta, _, _ = rec.partition(b"\t")
        fields = meta.split()
        if len(fields) == 3 and fields[1] == b"blob":
            return fields[2].decode()
    return None


def holds_block(active, body):
    """True if the lines of body appear, identical and consecutive, in active."""
    wanted = body.replace("\r\n", "\n").split("\n")
    lines = active.replace("\r\n", "\n").split("\n")
    return any(lines[i : i + len(wanted)] == wanted for i in range(len(lines) - len(wanted) + 1))


def cd_root(root):
    """Prefix that makes a printed command valid from any directory."""
    if os.path.realpath(os.getcwd()) == os.path.realpath(root):
        return ""
    return f"cd {shlex.quote(root)} && "


def residue_lines(text):
    """Indices of the residues lines of the active file."""
    return [i for i, line in enumerate(text.splitlines()) if line.strip() == RESIDUES_LINE]


def consolidate(root, dry_run):
    main = main_branch(root)
    commit = main_commit(root, main)
    branch = current_branch(root)
    if branch == main:
        raise Failure(f"on the main branch '{main}': consolidate on the batch's branch")
    tracking = tracking_file(root)
    archive = tracking[: -len(".md")] + ".archive.md" if tracking else None
    archived = (
        {m.group(1, 2) for m in MARKER.finditer(read(os.path.join(root, archive)))}
        if archive
        else set()
    )
    active = read(os.path.join(root, tracking)) if tracking else ""
    today = datetime.date.today().isoformat()
    to_delete, blocks, residues, notes = [], [], [], []
    for name, blob in sorted(merged_fragments(root, commit).items()):
        if not os.path.lexists(fragment_path(root, name)):
            continue  # already consolidated here, or merged after this branch forked
        if name == main:
            notes.append(f"ignored {FRAGMENTS}{name}.md (named after the main branch)")
            continue
        if not same_as(root, name, blob):
            if name == branch:
                continue  # this batch's own declaration, under a reused name
            # What counts is what the main branch holds: a stuck copy (a link, an
            # old committed version) must not block every later batch. An edit
            # that git does not hold would be lost: refused.
            path = fragment_path(root, name)
            if (
                not os.path.islink(path)
                and os.path.isfile(path)
                and git(root, "hash-object", "--", FRAGMENTS + name + ".md").decode().strip()
                != head_blob(root, name)
            ):
                raise Failure(
                    f"{FRAGMENTS}{name}.md differs from '{main}' and from HEAD (not committed): "
                    f"consolidating would delete it, nothing is written; commit it or "
                    f"restore it (git restore -- {shlex.quote(FRAGMENTS + name + '.md')}), "
                    f"then consolidate again"
                )
            notes.append(
                f"{FRAGMENTS}{name}.md differs from '{main}': the version of '{main}' "
                f"is consolidated, the working copy is deleted"
            )
        if any(unicodedata.category(c) == "Cc" for c in name):
            # The marker `<!-- ... -->` sits on one line: a control character (a
            # line break above all) in the name cannot be written there.
            shown = name.encode("unicode_escape").decode()
            raise Failure(
                f"{FRAGMENTS}{shown}.md: the name holds a control character; rename "
                f"it (git mv) or remove it (git rm) on '{main}', then consolidate again"
            )
        try:
            text = git(root, "cat-file", "blob", blob).decode("utf-8")
        except UnicodeDecodeError as e:
            raise Failure(f"{FRAGMENTS}{name}.md: not UTF-8") from e
        found = sections(text, name)
        rerun = (name, blob) in archived
        if rerun:
            # Consolidated before (a rerun, or another batch whose work came in
            # through a merge). The archive is written before the active file, so
            # a run interrupted in between leaves the block without its residues:
            # they are poured below unless already present verbatim.
            notes.append(f"{FRAGMENTS}{name}.md: already in {archive}, block not repeated")
        elif found.get("Archive"):
            marker = f"<!-- atelier-fragment: {name} {blob} {today} -->"
            blocks.append(f"{marker}\n{found['Archive']}\n")
        body = found.get("Residues")
        if body and not (rerun and holds_block(active, body)):
            residues.append(body + "\n\n")
        to_delete.append(name)

    if (blocks or residues) and not tracking:
        raise Failure(f"no tracking file ({', '.join(TRACKING)}) at the root")
    if residues:
        where = residue_lines(active)
        if len(where) != 1:
            raise Failure(
                f"{tracking}: {len(where)} line(s) '{RESIDUES_LINE}', exactly one expected "
                f"(it marks where the residues of the batches go)"
            )
        lines = active.splitlines(keepends=True)
        eol = "\r\n" if lines[where[0]].endswith("\r\n") else "\n"
        poured = "".join(residues).replace("\r\n", "\n").replace("\n", eol)
        active = "".join(lines[: where[0]]) + poured + "".join(lines[where[0] :])

    for note in notes:
        print(f"atelier-tracking: {note}")
    if not to_delete:
        print("atelier-tracking: nothing to consolidate")
        return 0
    verb = "would consolidate" if dry_run else "consolidated"
    for name in to_delete:
        print(f"atelier-tracking: {verb} {FRAGMENTS}{name}.md")
    if dry_run:
        return 0

    touched = []
    if blocks:
        path = os.path.join(root, archive)
        current = read(path)
        lead = "" if not current else "\n" if current.endswith("\n") else "\n\n"
        # Archive first, then the active file, then the deletions: a run cut short
        # between two of them is finished by a rerun (marker present: block not
        # repeated; residues poured only if not already in the active file).
        with open(
            path, "a", encoding="utf-8", errors="surrogateescape"
        ) as f:  # append only: never rewritten
            f.write(lead + "\n".join(blocks))
        touched.append(archive)
    if residues:
        path = os.path.join(root, tracking)
        tmp = path + ".atelier-tmp"
        with open(tmp, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.write(active)
        os.replace(tmp, path)
        touched.append(tracking)
    for name in to_delete:
        os.remove(fragment_path(root, name))
        parent = os.path.dirname(fragment_path(root, name))
        while os.path.normpath(parent) != os.path.normpath(os.path.join(root, FRAGMENTS)):
            try:
                os.rmdir(parent)  # empty subfolder of a `feat/x` name
            except OSError:
                break
            parent = os.path.dirname(parent)
        touched.append(FRAGMENTS + name + ".md")
    print(
        "atelier-tracking: commit it as the batch's first change: "
        + cd_root(root)
        + "git add -A -- "
        + " ".join(shlex.quote(t) for t in touched)
    )
    return 0


def tree_blob(root, rev, path):
    """Bytes of `path` in the tree of `rev`; b"" if the path is absent there."""
    if not git(root, "ls-tree", "-z", rev, "--", path):
        return b""
    return git(root, "cat-file", "blob", f"{rev}:{path}")


def check(root, branch=None, base=None):
    main = main_branch(root)
    commit = main_commit(root, main)
    branch = branch or current_branch(root)
    findings = []

    if branch is not None and branch != main:
        for name, blob in sorted(merged_fragments(root, commit).items()):
            if name == main or not os.path.lexists(fragment_path(root, name)):
                continue
            if name == branch and not same_as(root, name, blob):
                continue
            findings.append(f"{FRAGMENTS}{name}.md is merged in '{main}' and not consolidated")

    tracking = tracking_file(root)
    if tracking:
        n = len(residue_lines(read(os.path.join(root, tracking))))
        if n > 1:
            findings.append(f"{tracking}: {n} lines '{RESIDUES_LINE}', at most one expected")
        archive = tracking[: -len(".md")] + ".archive.md"
        if base is not None:
            # An explicit base (CI on a pull request: its real base commit); a
            # shallow clone has no history to find one.
            base = git(root, "rev-parse", "-q", "--verify", base + "^{commit}").decode().strip()
        else:
            # merge-base exits 1 (no output) when there is no common ancestor, as in
            # a shallow clone; any other failure is an error, not a missing base.
            code, out, err = git_run(root, "merge-base", "HEAD", commit)
            if code == 0:
                base = out.decode().strip()
            elif code == 1:
                base = commit
            else:
                raise Failure(err)
        # Committed blobs, in bytes: neither the working copy (autocrlf), nor the
        # line endings (a CRLF -> LF rewrite is a rewrite), nor an encoding can hide
        # a change. ls-tree lists nothing for an archive absent from a commit, and
        # fails on anything else wrong.
        before = tree_blob(root, base, archive)
        now = tree_blob(root, "HEAD", archive)
        if not now.startswith(before):
            findings.append(f"{archive} is not append-only with respect to {base[:12]}")
        else:
            keys = [
                m.group(1, 2)
                for m in map(MARKER_BYTES.fullmatch, map(bytes.strip, now.splitlines()))
                if m
            ]
            added = [
                m.group(1, 2)
                for m in map(
                    MARKER_BYTES.fullmatch, map(bytes.strip, now[len(before) :].splitlines())
                )
                if m
            ]
            for key in sorted(set(added)):
                if keys.count(key) > 1:
                    findings.append(
                        f"{archive}: block of {key[0].decode('utf-8', 'replace')} "
                        f"({key[1][:12].decode()}) appended twice: remove the copy this branch added"
                    )

    for finding in findings:
        print(f"atelier-tracking: {finding}")
    if findings:
        return 1
    print("atelier-tracking: clean")
    return 0


def main(argv):
    options = {}
    rest = argv[1:]
    if argv[:1] == ["check"]:
        while len(rest) >= 2 and rest[0] in ("--branch", "--base") and rest[0] not in options:
            if rest[1].strip() == "":
                break
            options[rest[0]], rest = rest[1], rest[2:]
    ok = argv in (["consolidate"], ["consolidate", "--dry-run"]) or (
        argv[:1] == ["check"] and not rest
    )
    if not ok:
        print(
            "usage: atelier-tracking.py consolidate [--dry-run] | "
            "check [--branch <name>] [--base <commit>]",
            file=sys.stderr,
        )
        return 2
    try:
        root = git(os.getcwd(), "rev-parse", "--show-toplevel").decode().strip()
        if argv[0] == "check":
            return check(root, options.get("--branch"), options.get("--base"))
        return consolidate(root, dry_run=argv[1:] == ["--dry-run"])
    except Failure as e:
        print(f"atelier-tracking: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"atelier-tracking: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
