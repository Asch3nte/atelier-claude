"""Helpers of the fragment benches: a throwaway repository with a tracking file, its
archive, merged fragments on `main`, and a batch branch checked out."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TOOL = ROOT / "templates" / "atelier-tracking.py"
RESIDUES = "<!-- atelier:residues -->"
ACTIVE = f"# Tracking\n\n## Open\n\n{RESIDUES}\n\n- [ ] existing open entry\n"
ARCHIVE = "# Archive\n\n- ~~old~~ done\n"


def fragment(name, scope="Scope: docs/x.md", archive="", residues=""):
    """A fragment text; `archive` / `residues` are section bodies (empty: no section)."""
    text = f"{scope}\nRegister: ~/reg/{name.replace('/', '-')}.md\n\n## State\nshipped\n"
    if archive:
        text += f"\n## Archive\n{archive}\n"
    if residues:
        text += f"\n## Residues\n{residues}\n"
    return text


def arch_block(tag):
    return f"### Section {tag} — archivé le 2026-01-01\n- ~~entry {tag}~~ ✅ **fait** (2026-01-01)"


def res_block(tag):
    return f"- [ ] residue {tag}"


def sh(git, d, *args):
    return git(d, *args)


def make_repo(tmp_path, git, fragments, manifest=None, equipped=True, branch="batch"):
    """Repo on `main` holding the given fragments (name -> text) already merged, then
    the batch branch checked out (None: stay on main)."""
    d = tmp_path / "repo"
    d.mkdir()
    git(d, "init", "-q", "-b", "main")
    (d / ".claude").mkdir()
    (d / ".claude" / "project.json").write_text(manifest or "{}")
    (d / "RESTE_A_FAIRE.md").write_text(ACTIVE)
    (d / "RESTE_A_FAIRE.archive.md").write_text(ARCHIVE)
    for name, text in fragments.items():
        p = d / ".atelier" / "batches" / f"{name}.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    if equipped:
        (d / ".githooks").mkdir()
        (d / ".githooks" / "atelier-tracking.py").write_text(TOOL.read_text())
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "initial")
    if branch:
        git(d, "switch", "-q", "-c", branch)
    return d


def run_tool(d, *args):
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        cwd=d,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def snapshot(d):
    """Content of every tracked-or-not file outside .git, to prove nothing was written."""
    return {
        str(p.relative_to(d)): p.read_bytes()
        for p in sorted(d.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(d).parts
    }
