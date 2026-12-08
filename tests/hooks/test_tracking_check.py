"""Characterisation of hooks/tracking_check.py (Stop).

Contract: in an atelier project (git repo + .claude/project.json + tracking file),
remind when code moved without the tracking file, and when struck-through entries
linger in the active file. Display only (systemMessage), never a decision;
manifest invariant: never crashes in a blocking way.
"""

import json
import os
import subprocess
import sys

import pytest

CODE_TAIL = (
    "If a work item progressed, changed state or finished, "
    "the tracking file must reflect it (scribe agent)."
)


@pytest.fixture
def tracking(root):
    script = root / "hooks" / "tracking_check.py"

    def _tracking(cwd, stdin_data=b"{}"):
        r = subprocess.run(
            [sys.executable, str(script)],
            check=False,
            input=stdin_data,
            capture_output=True,
            cwd=cwd,
        )
        assert r.returncode == 0
        assert r.stderr == b""
        output = r.stdout.decode()
        if not output:
            return None
        message = json.loads(output)
        assert set(message) == {"systemMessage"}
        return message["systemMessage"]

    return _tracking


@pytest.fixture
def project(repo):
    def _project(files=None):
        f = {"RESTE_A_FAIRE.md": "# Tracking\n- to do\n", "src/a.py": "a\n", "src/b.py": "b\n"}
        f.update(files or {})
        return repo(f, manifest={"name": "x"})

    return _project


def test_outside_git_repo(tracking, tmp_path):
    assert tracking(tmp_path) is None


def test_repo_without_manifest(tracking, repo, write):
    d = repo({"RESTE_A_FAIRE.md": "x\n", "a.py": "a\n"})
    write(d, {"a.py": "modified\n"})
    assert tracking(d) is None


def test_without_tracking_file(tracking, repo, write):
    d = repo({"a.py": "a\n"}, manifest={})
    write(d, {"a.py": "modified\n"})
    assert tracking(d) is None


def test_clean_repo(tracking, project):
    assert tracking(project()) is None


def test_code_changed_without_tracking(tracking, project, write):
    d = project()
    write(d, {"src/a.py": "modified\n"})
    assert tracking(d) == (
        "atelier — 1 code file(s) changed without updating RESTE_A_FAIRE.md: src/a.py. " + CODE_TAIL
    )


def test_preview_limited_to_three(tracking, project, write):
    d = project()
    write(d, {f"{n}.py": "x\n" for n in "cdefg"})
    message = tracking(d)
    assert message.startswith("atelier — 5 code file(s) changed without updating ")
    assert ": c.py, d.py, e.py (+2). " in message


def test_code_and_tracking_changed(tracking, project, write):
    d = project()
    write(d, {"src/a.py": "m\n", "RESTE_A_FAIRE.md": "# Tracking\n- in progress\n"})
    assert tracking(d) is None


@pytest.mark.parametrize(
    "path",
    ["notes.md", "docs/a.py", ".github/w.yml", ".claude/x.json", ".githooks/h", "uv.lock", "x.log"],
)
def test_ignored_changes(tracking, project, write, path):
    d = project()
    write(d, {path: "x\n"})
    assert tracking(d) is None


def test_rename_counts_the_destination(tracking, project, git):
    d = project()
    git(d, "mv", "src/a.py", "src/z.py")
    assert ": src/z.py. " in tracking(d)


def test_struck_entries_even_on_clean_repo(tracking, project):
    d = project({"RESTE_A_FAIRE.md": "- ~~done~~\n- ~~done too~~\n  - ~~indented~~\n* ~~x~~\n"})
    assert tracking(d) == (
        "atelier — 2 struck-through entry(ies) still in RESTE_A_FAIRE.md: "
        "they go to RESTE_A_FAIRE.archive.md, append-only (scribe agent)."
    )


def test_code_then_struck(tracking, project, write):
    d = project({"RESTE_A_FAIRE.md": "- ~~done~~\n"})
    write(d, {"src/a.py": "m\n"})
    message = tracking(d)
    assert message.startswith("atelier — 1 code file(s) changed")
    assert message.endswith(
        CODE_TAIL + " 1 struck-through entry(ies) still in RESTE_A_FAIRE.md: they go to "
        "RESTE_A_FAIRE.archive.md, append-only (scribe agent)."
    )


def test_tracking_file_order(tracking, repo, write):
    d = repo({"TODO.md": "x\n", "ROADMAP.md": "y\n", "a.py": "a\n"}, manifest={})
    write(d, {"a.py": "m\n"})
    assert "without updating TODO.md: a.py." in tracking(d)


def test_from_a_subdirectory(tracking, project, write):
    d = project()
    write(d, {"src/a.py": "m\n"})
    assert ": src/a.py. " in tracking(d / "src")


def test_non_utf8_tracking_does_not_silence_the_reminder(tracking, project, write):
    # [F3] the `tracking` fixture also requires rc 0 and empty stderr: non-blocking.
    d = project({"RESTE_A_FAIRE.md": b"- \xff\xfe to do\n"})
    write(d, {"src/a.py": "m\n"})
    assert ": src/a.py. " in tracking(d)


def test_non_utf8_tracking_still_counts_struck_entries(tracking, project, write):
    d = project({"RESTE_A_FAIRE.md": b"- \xff\xfe ~~x~~\n- ~~y~~\n- to do\n"})
    write(d, {"src/a.py": "m\n"})
    message = tracking(d)
    assert "2 struck-through entry(ies) still in RESTE_A_FAIRE.md" in message
    assert ": src/a.py. " in message


def test_non_utf8_tracking_clean_tree_struck_only(tracking, project):
    d = project({"RESTE_A_FAIRE.md": b"- \xff ~~x~~\n"})
    assert "1 struck-through entry(ies) still in RESTE_A_FAIRE.md" in tracking(d)


NON_UTF8_NAME = os.fsdecode(b"src/\xff.py")


@pytest.mark.parametrize("state", ["new", "modified"])
def test_non_utf8_name_does_not_silence_the_reminder(tracking, project, write, git, state):
    # [G5] core.quotePath=false: git returns the byte as is. The `tracking` fixture
    # also requires rc 0 and empty stderr.
    d = project({NON_UTF8_NAME: "x\n"} if state == "modified" else None)
    git(d, "config", "core.quotePath", "false")
    write(d, {NON_UTF8_NAME: "m\n"})
    message = tracking(d)
    assert message is not None
    assert "1 code file(s) changed without updating RESTE_A_FAIRE.md" in message


def test_non_utf8_name_does_not_silence_struck_entries(tracking, project, write, git):
    d = project({"RESTE_A_FAIRE.md": "- ~~x~~\n"})
    git(d, "config", "core.quotePath", "false")
    write(d, {NON_UTF8_NAME: "m\n"})
    message = tracking(d)
    assert message is not None
    assert "1 struck-through entry(ies) still in RESTE_A_FAIRE.md" in message


@pytest.mark.parametrize(
    "stdin_data", [b"", b"{", b"null", b"[1, 2]", b"\xff\xfe", b'{"stop_hook_active": "yes"}']
)
def test_never_blocking_whatever_the_input(tracking, project, write, stdin_data):
    # The input has no effect: the reminder comes out anyway.
    d = project()
    write(d, {"src/a.py": "m\n"})
    assert ": src/a.py. " in tracking(d, stdin_data)


# --------------------------------------------------- fragments (lot A, contract 4)

FRAGMENT_TEXT = "Exempt: fix — a reason that is long enough\n"


def _on_branch(d, git, name):
    git(d, "switch", "-q", "-c", name)


@pytest.fixture
def fproject(project, git):
    """`project`, with `.atelier/batches/` (and subfolders) already tracked, as on a
    real repository: git then lists each new fragment by its own path."""

    def _fproject(files=None):
        d = project(files)
        for sub in ("", "feat/", "feat/sub/"):
            p = d / ".atelier" / "batches" / f"{sub}.keep"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(FRAGMENT_TEXT)
        git(d, "add", "-A")
        git(d, "commit", "-q", "-m", "fragments dir")
        return d

    return _fproject


def test_own_fragment_counts_as_tracking_touched(tracking, fproject, write, git):
    d = fproject()
    _on_branch(d, git, "feat/x")
    write(d, {"src/a.py": "m\n", ".atelier/batches/feat/x.md": FRAGMENT_TEXT})
    assert tracking(d) is None


def test_another_branch_fragment_does_not_count(tracking, fproject, write, git):
    d = fproject()
    _on_branch(d, git, "feat/x")
    write(d, {"src/a.py": "m\n", ".atelier/batches/feat/other.md": FRAGMENT_TEXT})
    assert "1 code file(s) changed without updating RESTE_A_FAIRE.md" in tracking(d)


def test_fragment_of_a_branch_that_is_not_current_does_not_count_on_main(
    tracking, fproject, write, git
):
    d = fproject()
    write(d, {"src/a.py": "m\n", ".atelier/batches/feat/x.md": FRAGMENT_TEXT})
    assert "1 code file(s) changed" in tracking(d)


def test_unreadable_branch_keeps_old_behaviour(tracking, fproject, write, git):
    d = fproject()
    git(d, "checkout", "-q", "--detach")
    write(d, {"src/a.py": "m\n", ".atelier/batches/main.md": FRAGMENT_TEXT})
    assert "1 code file(s) changed" in tracking(d)  # no branch: no fragment stands for tracking
    write(d, {"RESTE_A_FAIRE.md": "# Tracking\n- changed\n"})
    assert tracking(d) is None  # the tracking file still does


def test_struck_count_is_limited_to_the_active_file(tracking, fproject, write, git):
    d = fproject()
    _on_branch(d, git, "feat/x")
    write(d, {".atelier/batches/feat/x.md": FRAGMENT_TEXT + "- ~~done~~ ✅\n"})
    write(d, {"RESTE_A_FAIRE.archive.md": "- ~~a~~\n- ~~b~~\n"})
    assert tracking(d) is None  # neither the fragment nor the archive is counted


def test_struck_count_still_reports_the_active_file(tracking, fproject, write, git):
    d = fproject({"RESTE_A_FAIRE.md": "- ~~x~~\n"})
    _on_branch(d, git, "feat/x")
    write(d, {".atelier/batches/feat/x.md": "- ~~y~~\n- ~~z~~\n"})
    message = tracking(d)
    assert "1 struck-through entry(ies) still in RESTE_A_FAIRE.md" in message


NON_ASCII_BRANCH = "feat/é-日本"


def test_non_ascii_branch_fragment_counts_as_tracking(tracking, fproject, write, git):
    d = fproject()
    git(d, "config", "core.quotePath", "true")  # git would quote the path without -z
    _on_branch(d, git, NON_ASCII_BRANCH)
    write(d, {"src/a.py": "m\n", f".atelier/batches/{NON_ASCII_BRANCH}.md": FRAGMENT_TEXT})
    assert tracking(d) is None


def test_non_ascii_code_path_is_reported_unquoted(tracking, fproject, write, git):
    d = fproject()
    git(d, "config", "core.quotePath", "true")
    write(d, {"src/é.py": "m\n"})
    assert "src/é.py" in tracking(d)


def test_pending_fragments_reminder_only_when_equipped(tracking, fproject, write, git):
    d = fproject({".atelier/batches/old.md": FRAGMENT_TEXT})
    _on_branch(d, git, "feat/x")
    assert tracking(d) is None  # not equipped: silent
    write(d, {".githooks/atelier-tracking.py": "#!/usr/bin/env python3\n"})
    assert "1 merged fragment(s)" in tracking(d)


def test_pending_reminder_ignores_own_and_main_fragments(tracking, fproject, write, git):
    d = fproject(
        {
            ".atelier/batches/main.md": FRAGMENT_TEXT,
            ".atelier/batches/feat/x.md": FRAGMENT_TEXT,
            ".githooks/atelier-tracking.py": "#!/usr/bin/env python3\n",
        }
    )
    _on_branch(d, git, "feat/x")
    assert tracking(d) is None


def test_never_blocks_in_a_repo_with_broken_main_ref(tracking, fproject, write, git):
    d = fproject({".githooks/atelier-tracking.py": "x\n"})
    _on_branch(d, git, "feat/x")
    git(d, "branch", "-m", "main", "elsewhere")  # main ref gone
    write(d, {"src/a.py": "m\n"})
    assert "1 code file(s) changed" in tracking(d)  # fixture also asserts rc 0, empty stderr


def test_new_fragment_in_an_untracked_subfolder_counts_as_tracking(tracking, project, write, git):
    # Reachable path: first fragment of a `feat/x` branch where `.atelier/batches/feat/`
    # does not exist yet. `git status --porcelain` collapses the untracked directory to
    # `.atelier/batches/feat/`, so the fragment path is never listed.
    d = project()
    _on_branch(d, git, "feat/x")
    write(d, {"src/a.py": "m\n", ".atelier/batches/feat/x.md": FRAGMENT_TEXT})
    assert tracking(d) is None


def test_pending_reminder_works_with_only_the_remote_main_ref(tracking, fproject, write, git):
    d = fproject(
        {
            ".atelier/batches/old.md": FRAGMENT_TEXT,
            ".githooks/atelier-tracking.py": "#!/usr/bin/env python3\n",
        }
    )
    git(d, "update-ref", "refs/remotes/origin/main", "main")
    _on_branch(d, git, "feat/x")
    git(d, "branch", "-D", "main")
    assert "1 merged fragment(s)" in tracking(d)


def test_pending_reminder_agrees_with_the_tool_when_local_main_exists_without_fragments(
    tracking, fproject, write, git
):
    # H8: the tool reads the first existing ref (local main) and finds nothing to
    # consolidate; the reminder must not fall back on origin/main's fragments.
    d = fproject({".githooks/atelier-tracking.py": "#!/usr/bin/env python3\n"})
    git(d, "switch", "-q", "-c", "side")
    write(d, {".atelier/batches/old.md": FRAGMENT_TEXT})
    git(d, "add", "-A")
    git(d, "commit", "-qm", "fragment merged upstream")
    git(d, "update-ref", "refs/remotes/origin/main", "side")
    git(d, "switch", "-q", "main")
    git(d, "branch", "-D", "side")
    _on_branch(d, git, "feat/x")
    write(d, {".atelier/batches/old.md": FRAGMENT_TEXT})
    assert tracking(d) is None
