"""Contrat K2 : les deux controles awk de `agents/scribe.md`, extraits du
fichier tel qu'il est ecrit et executes sur des fichiers de suivi jetables."""

import os
import re
import shutil
import subprocess

import pytest

pytestmark = pytest.mark.skipif(shutil.which("gawk") is None, reason="gawk absent : bancs sautes")


@pytest.fixture
def commandes(racine):
    texte = (racine / "agents" / "scribe.md").read_text()
    blocs = re.findall(r"```sh\n(.*?)```", texte, re.DOTALL)
    c1 = [b for b in blocs if "OUVERTE MAIS DITE FAITE" in b]
    c2 = [b for b in blocs if "merge-base --is-ancestor" in b]
    assert len(c1) == 1 and len(c2) == 1
    return c1[0], c2[0]


def _run(cmd, fichier, cwd, **env):
    e = dict(os.environ, **env)
    return subprocess.run(
        ["bash", "-c", cmd.replace("<fichier>", str(fichier))],
        cwd=cwd,
        capture_output=True,
        check=False,
        text=True,
        env=e,
        timeout=60,
    )


def _suivi(tmp_path, texte):
    f = tmp_path / "SUIVI.md"
    f.write_text(texte)
    return f


DERIVEES = {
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


@pytest.mark.parametrize("cle", list(DERIVEES))
@pytest.mark.parametrize("loc", [{}, {"LC_ALL": "C"}], ids=["locale", "C"])
def test_controle1_affiche_les_entrees_derivees(commandes, tmp_path, cle, loc):
    f = _suivi(tmp_path, "# Titre\n\n" + DERIVEES[cle])
    r = _run(commandes[0], f, tmp_path, **loc)
    assert "OUVERTE MAIS DITE FAITE, ligne 3" in r.stdout, r.stderr


LEGITIMES = {
    "sont-fusionnes": "- **1a**\n  1a, 1b et R6 sont fusionnés ; reste R7.\n",
    "lot-fusionne": "- [ ] Restes\n  Lot fusionné (PR #11) : restent deux points.\n",
    "close": "- [x] fini ✅ **fait** ~~x~~\n",
    "close-gras-apres": "- [x] fini\n  fusionné dans main\n",
    "ordinaire": "- [ ] a faire\n  rien d'autre\n",
}


@pytest.mark.parametrize("cle", list(LEGITIMES))
@pytest.mark.parametrize("loc", [{}, {"LC_ALL": "C"}], ids=["locale", "C"])
def test_controle1_se_tait_sur_les_legitimes(commandes, tmp_path, cle, loc):
    f = _suivi(tmp_path, "# Titre\n\n" + LEGITIMES[cle])
    r = _run(commandes[0], f, tmp_path, **loc)
    assert r.stdout == "" and r.returncode == 0, r.stderr


def test_controle1_ferme_l_entree_au_titre_suivant(commandes, tmp_path):
    f = _suivi(tmp_path, "- [ ] a\n# Fait\nfusionné dans main\n")
    assert _run(commandes[0], f, tmp_path).stdout == ""


@pytest.fixture
def depot_main(tmp_path, monkeypatch):
    d = tmp_path / "depot"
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


@pytest.mark.parametrize("marqueur", ["- **chantier**", "- [ ] chantier", "- ~~chantier~~"])
def test_controle2_cite_un_commit_de_main(commandes, depot_main, tmp_path, marqueur):
    d, sha, env = depot_main
    f = tmp_path / "SUIVI.md"
    f.write_text(f"# T\n\n{marqueur}\n  voir {sha[:9]} pour la suite\n")
    r = subprocess.run(
        ["bash", "-c", commandes[1].replace("<fichier>", str(f))],
        cwd=d,
        capture_output=True,
        check=False,
        text=True,
        env=env,
        timeout=60,
    )
    assert f"ligne 3 : commit {sha[:9]} deja dans main" in r.stdout, r.stderr


def test_controle2_se_tait_sur_entree_close_ou_hash_inconnu(commandes, depot_main, tmp_path):
    d, sha, env = depot_main
    f = tmp_path / "SUIVI.md"
    f.write_text(f"- [x] close {sha[:9]}\n- **ouverte** abcdef0123 inconnu\n")
    r = subprocess.run(
        ["bash", "-c", commandes[1].replace("<fichier>", str(f))],
        cwd=d,
        capture_output=True,
        check=False,
        text=True,
        env=env,
        timeout=60,
    )
    assert r.stdout == ""
