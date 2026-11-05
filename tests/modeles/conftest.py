"""Fixtures des bancs du lot 1b (porte `--verdict` et empreinte) : voir aide_gate.py."""

import os
import subprocess

import pytest
from aide_gate import GATE


@pytest.fixture
def env_porte(tmp_path):
    """Environnement d'un appel de porte : HOME et TMPDIR isoles, CI retire."""
    home = tmp_path / "home"
    tmpd = tmp_path / "tmpd"
    home.mkdir(exist_ok=True)
    tmpd.mkdir(exist_ok=True)
    env = dict(os.environ, HOME=str(home), TMPDIR=str(tmpd), GIT_CEILING_DIRECTORIES=str(tmp_path))
    env.pop("CI", None)
    env.pop("ATELIER_SANS_CACHE", None)
    # [M1] un banc lance sous une porte (pre-push qui fait tourner les tests) ne
    # doit pas voir ses portes traitees en portes imbriquees.
    env.pop("ATELIER_PORTE_EN_COURS", None)
    return env


@pytest.fixture
def lancer_porte(env_porte):
    """lancer(cwd, *args, env={...}, entree=None) -> CompletedProcess.

    `env` complete l'environnement isole ; une valeur None retire la variable.
    """

    def _lancer(cwd, *args, env=None, entree=None):
        e = dict(env_porte)
        for k, v in (env or {}).items():
            if v is None:
                e.pop(k, None)
            else:
                e[k] = v
        return subprocess.run(
            ["bash", str(GATE), *args],
            check=False,
            cwd=cwd,
            env=e,
            input=entree,
            stdin=None if entree is not None else subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=120,
        )

    return _lancer


@pytest.fixture
def compteur(tmp_path):
    """Compteur hors de tout arbre de travail : (commande qui l'incremente, lecture)."""

    class Compteur:
        def __init__(self, nom="compteur"):
            self.chemin = tmp_path / nom
            self.commande = f"echo x >> '{self.chemin}'"

        def valeur(self):
            return len(self.chemin.read_text().splitlines()) if self.chemin.exists() else 0

    return Compteur


@pytest.fixture
def droits_restaures():
    """Applique des chmod et les defait en teardown, meme si le banc echoue."""
    poses = []

    def _chmod(chemin, mode):
        poses.append((chemin, chemin.stat().st_mode & 0o777))
        chemin.chmod(mode)

    yield _chmod
    for chemin, mode in reversed(poses):
        if chemin.exists():
            chemin.chmod(mode)
