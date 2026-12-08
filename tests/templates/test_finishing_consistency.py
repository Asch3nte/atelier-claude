"""Contracts K3 (tester's model) and K5 (--durations) of the Finishing batch."""

import json
import re


def _line_template(txt, pattern):
    """The model named in the sentence that follows/contains `pattern`."""
    m = re.search(pattern + r"[^\n]*", txt)
    assert m, pattern
    return m.group(0)


def test_tester_sonnet_by_default_everywhere(root):
    work = (root / "commands" / "atelier-chantier.md").read_text()
    skill = (root / "skills" / "atelier" / "SKILL.md").read_text()
    agent = (root / "agents" / "testeur.md").read_text()
    assert re.search(r"^model: sonnet$", agent.split("---")[1], re.MULTILINE)
    block = work[work.index("**`testeur`**") :].split("\n\n")[0]
    assert re.search(r"[Dd]efaut `sonnet`", block)
    assert "`opus`" in block  # opus on an observed failure
    assert "parallele" in block and "concurrent" in block  # the parallel exception
    line = _line_template(skill, r"\| `testeur` \|")
    assert "`sonnet`" in line
    assert "opus" in line  # the parallel exception is there too
    assert "parallele" in line and "concurrent" in line


def test_manifest_gives_durations(root):
    tests = json.loads((root / ".claude" / "project.json").read_text())["tests"]
    # D2: the repository's manifest is migrated to the English keys (`full`).
    assert "--durations" in tests["full"]
    assert "--durations" in tests["delta"]
