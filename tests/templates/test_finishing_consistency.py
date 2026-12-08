"""Contracts K3 (tester's model) and K5 (--durations) of the Finishing batch."""

import json
import re


def _line_template(txt, pattern):
    """The model named in the sentence that follows/contains `pattern`."""
    m = re.search(pattern + r"[^\n]*", txt)
    assert m, pattern
    return m.group(0)


def test_tester_sonnet_by_default_everywhere(root):
    work = (root / "commands" / "atelier-batch.md").read_text()
    skill = (root / "skills" / "atelier" / "SKILL.md").read_text()
    agent = (root / "agents" / "tester.md").read_text()
    assert re.search(r"^model: sonnet$", agent.split("---")[1], re.MULTILINE)
    block = work[work.index("**`tester`**") :].split("\n\n")[0]
    assert re.search(r"[Dd]efault `sonnet`", block)
    assert "`opus`" in block  # opus on an observed failure
    assert "parallel" in block and "concurrent" in block  # the parallel exception
    line = _line_template(skill, r"\| `tester` \|")
    assert "`sonnet`" in line
    assert "opus" in line  # the parallel exception is there too
    assert "parallel" in line and "concurrent" in line


def test_manifest_gives_durations(root):
    tests = json.loads((root / ".claude" / "project.json").read_text())["tests"]
    # D2: the repository's manifest is migrated to the English keys (`full`).
    assert "--durations" in tests["full"]
    assert "--durations" in tests["delta"]


def _ci_tracking_step(root, path):
    txt = (root / path).read_text()
    i = txt.index("name: Check the tracking fragments")
    return txt[i:]


def test_ci_tracking_step_errors_on_dangling_link_and_passes_the_base_sha(root):
    for path in ("templates/github-workflows/ci.yml", ".github/workflows/ci.yml"):
        step = _ci_tracking_step(root, path)
        assert "[ -L .githooks/atelier-tracking.py ]" in step, path
        assert "exit 2" in step.split("atelier-tracking.py check")[0], path
        assert "--branch" not in step, path  # H5: the CI does not judge "merged, unconsolidated"
        assert "GITHUB_HEAD_REF" not in step, path
        assert "github.event.pull_request.base.sha" in step, path
        assert '--base "$BASE_SHA"' in step, path
