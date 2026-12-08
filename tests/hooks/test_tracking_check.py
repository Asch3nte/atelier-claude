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
def tracking(racine):
    script = racine / "hooks" / "tracking_check.py"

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
def project(depot):
    def _project(files=None):
        f = {"RESTE_A_FAIRE.md": "# Tracking\n- to do\n", "src/a.py": "a\n", "src/b.py": "b\n"}
        f.update(files or {})
        return depot(f, manifeste={"name": "x"})

    return _project


def test_outside_git_repo(tracking, tmp_path):
    assert tracking(tmp_path) is None


def test_repo_without_manifest(tracking, depot, ecrit):
    d = depot({"RESTE_A_FAIRE.md": "x\n", "a.py": "a\n"})
    ecrit(d, {"a.py": "modified\n"})
    assert tracking(d) is None


def test_without_tracking_file(tracking, depot, ecrit):
    d = depot({"a.py": "a\n"}, manifeste={})
    ecrit(d, {"a.py": "modified\n"})
    assert tracking(d) is None


def test_clean_repo(tracking, project):
    assert tracking(project()) is None


def test_code_changed_without_tracking(tracking, project, ecrit):
    d = project()
    ecrit(d, {"src/a.py": "modified\n"})
    assert tracking(d) == (
        "atelier — 1 code file(s) changed without updating RESTE_A_FAIRE.md: src/a.py. " + CODE_TAIL
    )


def test_preview_limited_to_three(tracking, project, ecrit):
    d = project()
    ecrit(d, {f"{n}.py": "x\n" for n in "cdefg"})
    message = tracking(d)
    assert message.startswith("atelier — 5 code file(s) changed without updating ")
    assert ": c.py, d.py, e.py (+2). " in message


def test_code_and_tracking_changed(tracking, project, ecrit):
    d = project()
    ecrit(d, {"src/a.py": "m\n", "RESTE_A_FAIRE.md": "# Tracking\n- in progress\n"})
    assert tracking(d) is None


@pytest.mark.parametrize(
    "path",
    ["notes.md", "docs/a.py", ".github/w.yml", ".claude/x.json", ".githooks/h", "uv.lock", "x.log"],
)
def test_ignored_changes(tracking, project, ecrit, path):
    d = project()
    ecrit(d, {path: "x\n"})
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


def test_code_then_struck(tracking, project, ecrit):
    d = project({"RESTE_A_FAIRE.md": "- ~~done~~\n"})
    ecrit(d, {"src/a.py": "m\n"})
    message = tracking(d)
    assert message.startswith("atelier — 1 code file(s) changed")
    assert message.endswith(
        CODE_TAIL + " 1 struck-through entry(ies) still in RESTE_A_FAIRE.md: they go to "
        "RESTE_A_FAIRE.archive.md, append-only (scribe agent)."
    )


def test_tracking_file_order(tracking, depot, ecrit):
    d = depot({"TODO.md": "x\n", "ROADMAP.md": "y\n", "a.py": "a\n"}, manifeste={})
    ecrit(d, {"a.py": "m\n"})
    assert "without updating TODO.md: a.py." in tracking(d)


def test_from_a_subdirectory(tracking, project, ecrit):
    d = project()
    ecrit(d, {"src/a.py": "m\n"})
    assert ": src/a.py. " in tracking(d / "src")


def test_non_utf8_tracking_does_not_silence_the_reminder(tracking, project, ecrit):
    # [F3] the `tracking` fixture also requires rc 0 and empty stderr: non-blocking.
    d = project({"RESTE_A_FAIRE.md": b"- \xff\xfe to do\n"})
    ecrit(d, {"src/a.py": "m\n"})
    assert ": src/a.py. " in tracking(d)


def test_non_utf8_tracking_still_counts_struck_entries(tracking, project, ecrit):
    d = project({"RESTE_A_FAIRE.md": b"- \xff\xfe ~~x~~\n- ~~y~~\n- to do\n"})
    ecrit(d, {"src/a.py": "m\n"})
    message = tracking(d)
    assert "2 struck-through entry(ies) still in RESTE_A_FAIRE.md" in message
    assert ": src/a.py. " in message


def test_non_utf8_tracking_clean_tree_struck_only(tracking, project):
    d = project({"RESTE_A_FAIRE.md": b"- \xff ~~x~~\n"})
    assert "1 struck-through entry(ies) still in RESTE_A_FAIRE.md" in tracking(d)


NON_UTF8_NAME = os.fsdecode(b"src/\xff.py")


@pytest.mark.parametrize("state", ["new", "modified"])
def test_non_utf8_name_does_not_silence_the_reminder(tracking, project, ecrit, git, state):
    # [G5] core.quotePath=false: git returns the byte as is. The `tracking` fixture
    # also requires rc 0 and empty stderr.
    d = project({NON_UTF8_NAME: "x\n"} if state == "modified" else None)
    git(d, "config", "core.quotePath", "false")
    ecrit(d, {NON_UTF8_NAME: "m\n"})
    message = tracking(d)
    assert message is not None
    assert "1 code file(s) changed without updating RESTE_A_FAIRE.md" in message


def test_non_utf8_name_does_not_silence_struck_entries(tracking, project, ecrit, git):
    d = project({"RESTE_A_FAIRE.md": "- ~~x~~\n"})
    git(d, "config", "core.quotePath", "false")
    ecrit(d, {NON_UTF8_NAME: "m\n"})
    message = tracking(d)
    assert message is not None
    assert "1 struck-through entry(ies) still in RESTE_A_FAIRE.md" in message


@pytest.mark.parametrize(
    "stdin_data", [b"", b"{", b"null", b"[1, 2]", b"\xff\xfe", b'{"stop_hook_active": "yes"}']
)
def test_never_blocking_whatever_the_input(tracking, project, ecrit, stdin_data):
    # The input has no effect: the reminder comes out anyway.
    d = project()
    ecrit(d, {"src/a.py": "m\n"})
    assert ": src/a.py. " in tracking(d, stdin_data)
