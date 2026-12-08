"""G6: no pre-rename agent or command name survives in the plugin's shipped files."""

import re

OLD = (
    "implementeur",
    "testeur",
    "relecteur-hostile",
    "expert-domaine",
    "atelier-chantier",
    "atelier-portes",
)
PATTERN = re.compile("|".join(OLD))
ALLOWED = {"commands/atelier-init.md"}  # the rename table (migration of existing projects)


def _files(root):
    for d in ("agents", "commands", "skills", "templates", ".claude-plugin"):
        yield from (p for p in (root / d).rglob("*") if p.is_file())
    yield root / "CLAUDE.md"
    yield root / "README.md"


def test_no_old_agent_or_command_name_remains(root):
    found = []
    for p in _files(root):
        rel = p.relative_to(root).as_posix()
        if rel in ALLOWED or "__pycache__" in rel:
            continue
        for n, line in enumerate(p.read_text(errors="ignore").splitlines(), 1):
            if PATTERN.search(line):
                found.append(f"{rel}:{n}: {line.strip()[:80]}")
    assert not found, "\n".join(found)


def test_rename_table_is_the_only_place_in_init(root):
    txt = (root / "commands" / "atelier-init.md").read_text()
    for old in OLD:
        assert old in txt, old  # the migration table still lists every old name
