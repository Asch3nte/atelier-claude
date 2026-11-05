"""Montages communs des bancs de caracterisation de l'atelier.

Les scripts sous test s'appuient sur git et sur le repertoire courant. Chaque banc
travaille dans un depot git jetable sous `tmp_path`, avec un environnement git
neutralise : les hooks git (pre-commit) exportent GIT_DIR / GIT_INDEX_FILE, qui
feraient viser le vrai depot au lieu du depot jetable.
"""

import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _env_isole(monkeypatch, tmp_path):
    for cle in list(os.environ):
        if cle.startswith("GIT_") or cle == "CI":
            monkeypatch.delenv(cle, raising=False)
    # [M1] lancee par une porte (pre-push), la suite herite de cette variable :
    # les portes des bancs se croiraient imbriquees (ni verrou ni cache).
    monkeypatch.delenv("ATELIER_PORTE_EN_COURS", raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "banc")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "banc@exemple.invalid")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "banc")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "banc@exemple.invalid")
    # Les gardes lisent os.getcwd() en repli : jamais le vrai depot.
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def racine():
    return RACINE


@pytest.fixture
def charger():
    """Importe un script par son chemin (les noms a tiret ne s'importent pas)."""

    def _charger(relatif, nom):
        spec = importlib.util.spec_from_file_location(nom, RACINE / relatif)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    return _charger


def _git(chemin, *args):
    r = subprocess.run(["git", *args], check=False, cwd=chemin, capture_output=True, text=True)
    assert r.returncode == 0, f"git {args} : {r.stderr}"
    return r.stdout.strip()


@pytest.fixture
def git():
    return _git


@pytest.fixture
def depot(tmp_path):
    """Cree un depot git jetable sur `main`, avec un premier commit.

    depot(fichiers={chemin: contenu}, manifeste=dict|str|None) -> Path
    """

    def _depot(fichiers=None, manifeste=None, nom="depot"):
        d = tmp_path / nom
        d.mkdir()
        _git(d, "init", "-q", "-b", "main")
        if manifeste is not None:
            (d / ".claude").mkdir()
            texte = manifeste if isinstance(manifeste, str) else json.dumps(manifeste)
            (d / ".claude" / "project.json").write_text(texte)
        ecrire(d, fichiers or {"LISEZMOI": "depot jetable\n"})
        _git(d, "add", "-A")
        _git(d, "commit", "-q", "-m", "initial")
        return d

    return _depot


def ecrire(racine, fichiers):
    for chemin, contenu in fichiers.items():
        p = Path(racine) / chemin
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(contenu, bytes):
            p.write_bytes(contenu)
        else:
            p.write_text(contenu)


@pytest.fixture
def ecrit():
    return ecrire
