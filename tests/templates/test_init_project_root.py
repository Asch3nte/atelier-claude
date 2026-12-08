"""/atelier-init must not hardcode a machine-specific project root, and must state its resolution rule."""

import re

# A home-relative "projets" root, in any spelling: ~/projets, $HOME/projets, ${HOME}/projets.
MACHINE_ROOT = re.compile(r"(~|\$\{?HOME\}?)/projets\b")


def find_machine_roots(text):
    return [
        f"{n}: {line.strip()[:80]}"
        for n, line in enumerate(text.splitlines(), 1)
        if MACHINE_ROOT.search(line)
    ]


def _init(root):
    return (root / "commands" / "atelier-init.md").read_text()


def test_guard_detects_machine_root_spellings():
    # The detector itself must bite on every spelling.
    for bad in ("create ~/projets/<name>", "in $HOME/projets/x", "${HOME}/projets/x"):
        assert find_machine_roots(bad), bad
    assert not find_machine_roots("a bare name is created in the current directory")


def test_no_machine_specific_project_root(root):
    found = []
    for rel in ("commands/atelier-init.md", "README.md"):
        found += [f"{rel}:{f}" for f in find_machine_roots((root / rel).read_text())]
    assert not found, "\n".join(found)


def test_init_states_resolution_rule(root):
    txt = " ".join(_init(root).lower().split())  # normalise line wraps
    assert "current working directory" in txt or "current directory" in txt
    assert "bare name" in txt
    assert "~" in txt and re.search(r"containing\s+`/`", txt)
    assert re.search(r"absolute path", txt)
    # the path is announced before anything is created
    assert re.search(r"before creating anything[^.]*absolute path", txt, re.DOTALL)
