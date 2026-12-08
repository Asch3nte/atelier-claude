"""Contract K2: the two awk checks of `agents/scribe.md`, extracted from the file
as written and run on throwaway tracking files.

The tracking files and the checks' output stay in French: tracking files are
written for the person, in French, and `scribe.md` is a prompt (batch 1b).
"""

import os
import re
import shutil
import subprocess

import pytest

pytestmark = pytest.mark.skipif(shutil.which("gawk") is None, reason="gawk missing: tests skipped")


@pytest.fixture
def commands(root):
    txt = (root / "agents" / "scribe.md").read_text()
    blocks = re.findall(r"```sh\n(.*?)```", txt, re.DOTALL)
    c1 = [b for b in blocks if "OUVERTE MAIS DITE FAITE" in b]
    c2 = [b for b in blocks if "merge-base --is-ancestor" in b]
    assert len(c1) == 1 and len(c2) == 1
    return c1[0], c2[0]


def _run(cmd, file, cwd, **env):
    e = dict(os.environ, **env)
    return subprocess.run(
        ["bash", "-c", cmd.replace("<fichier>", str(file))],
        cwd=cwd,
        capture_output=True,
        check=False,
        text=True,
        env=e,
        timeout=60,
    )


def _tracked(tmp_path, txt):
    f = tmp_path / "SUIVI.md"
    f.write_text(txt)
    return f


DERIVED = {
    "case": "- [ ] chantier\n  fusionné dans main\n",
    "case-sans-accent": "- [ ] chantier\n  fusionne dans main\n",
    "pr-feminin-accent": "- [ ] chantier\n  PR fusionnée dans main\n",
    "branche-feminin": "- **b** branche fusionnee dans main\n",
    "gras": "- **chantier** ✅ **fait** (2026-01-01)\n",
    "gras-fusionne": "- **chantier**\n  **fusionné** hier\n",
    "raye": "- **chantier** ~~fini~~\n",
    "debut-raye": "- ~~chantier~~\n",
    "ancetre": "- **chantier**\n  le commit est ancêtre de main\n",
}


@pytest.mark.parametrize("key", list(DERIVED))
@pytest.mark.parametrize("loc", [{}, {"LC_ALL": "C"}], ids=["locale", "C"])
def test_check1_flags_derived_entries(commands, tmp_path, key, loc):
    f = _tracked(tmp_path, "# Titre\n\n" + DERIVED[key])
    r = _run(commands[0], f, tmp_path, **loc)
    assert "OUVERTE MAIS DITE FAITE, ligne 3" in r.stdout, r.stderr


LEGITIMATE = {
    "sont-fusionnes": "- **1a**\n  1a, 1b et R6 sont fusionnés ; reste R7.\n",
    "lot-fusionne": "- [ ] Restes\n  Lot fusionné (PR #11) : restent deux points.\n",
    "close": "- [x] fini ✅ **fait** ~~x~~\n",
    "close-gras-apres": "- [x] fini\n  fusionné dans main\n",
    "ordinaire": "- [ ] a faire\n  rien d'autre\n",
}


@pytest.mark.parametrize("key", list(LEGITIMATE))
@pytest.mark.parametrize("loc", [{}, {"LC_ALL": "C"}], ids=["locale", "C"])
def test_check1_stays_quiet_on_legitimate(commands, tmp_path, key, loc):
    f = _tracked(tmp_path, "# Titre\n\n" + LEGITIMATE[key])
    r = _run(commands[0], f, tmp_path, **loc)
    assert r.stdout == "" and r.returncode == 0, r.stderr


def test_check1_closed_entry_then_title(commands, tmp_path):
    f = _tracked(tmp_path, "- [ ] a\n# Fait\nfusionné dans main\n")
    assert _run(commands[0], f, tmp_path).stdout == ""


@pytest.fixture
def main_repo(tmp_path, monkeypatch):
    d = tmp_path / "repo"
    d.mkdir()
    env = dict(
        os.environ,
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_SYSTEM="/dev/null",
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@t",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@t",
        GIT_CEILING_DIRECTORIES=str(tmp_path),
    )
    for a in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "x"]):
        subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, env=env)
    sha = subprocess.run(
        ["git", "-C", str(d), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    ).stdout.strip()
    return d, sha, env


@pytest.mark.parametrize("marker", ["- **chantier**", "- [ ] chantier", "- ~~chantier~~"])
def test_check2_commit_already_on_main_cited(commands, main_repo, tmp_path, marker):
    d, sha, env = main_repo
    f = tmp_path / "SUIVI.md"
    f.write_text(f"# T\n\n{marker}\n  voir {sha[:9]} pour la suite\n")
    r = subprocess.run(
        ["bash", "-c", commands[1].replace("<fichier>", str(f))],
        cwd=d,
        capture_output=True,
        check=False,
        text=True,
        env=env,
        timeout=60,
    )
    assert f"ligne 3 : commit {sha[:9]} deja dans main" in r.stdout, r.stderr


def test_check2_quiet_on_closed_entry_or_unknown_hash(commands, main_repo, tmp_path):
    d, sha, env = main_repo
    f = tmp_path / "SUIVI.md"
    f.write_text(f"- [x] close {sha[:9]}\n- **ouverte** abcdef0123 inconnu\n")
    r = subprocess.run(
        ["bash", "-c", commands[1].replace("<fichier>", str(f))],
        cwd=d,
        capture_output=True,
        check=False,
        text=True,
        env=env,
        timeout=60,
    )
    assert r.stdout == ""
