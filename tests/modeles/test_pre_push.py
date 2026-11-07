"""Contrat K1 du lot Finitions : `modeles/githooks/pre-push`.

Le vrai hook tourne dans un depot jetable ; `.githooks/atelier-gate.sh` est
factice : elle ecrit un temoin et rend un code choisi.
"""

import os
import pty
import subprocess

import pytest

Z40, Z64 = "0" * 40, "0" * 64
S1, S2 = "a" * 40, "b" * 40
S64 = "c" * 64
SUPPR = f"(delete) {Z40} refs/heads/x {S1}"
MAJ = f"refs/heads/m {S1} refs/heads/m {S2}"
MESSAGE = "porte pre-push sautee"


def _git(cwd, *args, env=None):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, env=env)


@pytest.fixture
def env_git(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    return dict(
        os.environ,
        HOME=str(home),
        GIT_CEILING_DIRECTORIES=str(tmp_path),
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@t",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@t",
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_SYSTEM="/dev/null",
    )


def _installer(depot, racine, code):
    hooks = depot / ".githooks"
    hooks.mkdir(exist_ok=True)
    hook = hooks / "pre-push"
    hook.write_bytes((racine / "modeles" / "githooks" / "pre-push").read_bytes())
    hook.chmod(0o755)
    gate = hooks / "atelier-gate.sh"
    gate.write_text(f'#!/usr/bin/env bash\necho "$@" > "{depot}/temoin"\nexit {code}\n')
    gate.chmod(0o755)
    return hook


@pytest.fixture
def depot(tmp_path, racine, env_git):
    d = tmp_path / "depot"
    d.mkdir()
    _git(d, "init", "-q", "-b", "main", env=env_git)
    _installer(d, racine, 0)
    return d


@pytest.fixture
def lancer(depot, racine, env_git):
    def _l(entree, code=0):
        _installer(depot, racine, code)
        (depot / "temoin").unlink(missing_ok=True)
        r = subprocess.run(
            [str(depot / ".githooks" / "pre-push"), "origin", "url"],
            cwd=depot,
            input=entree.encode(),
            capture_output=True,
            check=False,
            env=env_git,
            timeout=30,
        )
        return r, (depot / "temoin").exists()

    return _l


@pytest.mark.parametrize(
    "entree",
    [
        SUPPR + "\n",
        SUPPR + "\n" + SUPPR.replace("/x ", "/y ") + "\n",
        f"(delete) {Z64} refs/heads/x {S64}\n",
        SUPPR,  # derniere ligne sans fin de ligne
    ],
    ids=["une", "deux", "sha-64", "sans-fin-de-ligne"],
)
def test_suppression_seule_saute_la_porte(lancer, entree):
    r, tourne = lancer(entree, code=7)
    assert r.returncode == 0
    assert not tourne
    assert MESSAGE in (r.stdout + r.stderr).decode()


@pytest.mark.parametrize(
    "entree",
    [
        "",
        MAJ + "\n",
        SUPPR + "\n" + MAJ + "\n",
        MAJ + "\n" + SUPPR + "\n",
        MAJ + "\n" + SUPPR,
        SUPPR + "\n" + MAJ,
        f"(delete) {Z40} refs/heads/x\n",
        f"(delete) {'0' * 39} refs/heads/x {S1}\n",
        SUPPR.replace(S1, S1[:12]) + "\n",  # SHA distant abrege : la porte tourne
        SUPPR + "\r\n",
        SUPPR + "\n\n",
    ],
    ids=[
        "vide",
        "maj",
        "mixte-suppr-maj",
        "mixte-maj-suppr",
        "mixte-maj-suppr-sans-fin",
        "mixte-suppr-maj-sans-fin",
        "trois-champs",
        "sha-nul-39",
        "sha-distant-abrege",
        "crlf",
        "ligne-vide",
    ],
)
def test_autres_cas_lancent_la_porte(lancer, entree):
    r, tourne = lancer(entree, code=0)
    assert tourne
    assert r.returncode == 0
    assert MESSAGE not in (r.stdout + r.stderr).decode()


@pytest.mark.parametrize("sous_dossier", [False, True], ids=["racine", "sous-dossier"])
def test_gitmodules_a_la_racine_lance_la_porte_sur_suppression_seule(
    depot, racine, env_git, sous_dossier
):
    (depot / ".gitmodules").write_text("")
    cwd = depot
    if sous_dossier:
        cwd = depot / "a" / "b"
        cwd.mkdir(parents=True)
    _installer(depot, racine, 7)
    r = subprocess.run(
        [str(depot / ".githooks" / "pre-push"), "origin", "url"],
        cwd=cwd,
        input=(SUPPR + "\n").encode(),
        capture_output=True,
        check=False,
        env=env_git,
        timeout=30,
    )
    assert (depot / "temoin").exists()
    assert r.returncode == 7
    assert MESSAGE not in (r.stdout + r.stderr).decode()


def test_la_porte_recoit_verdict_pre_push(lancer, depot):
    lancer(MAJ + "\n")
    assert (depot / "temoin").read_text().strip() == "--verdict pre-push"


@pytest.mark.parametrize("code", [1, 3, 42])
@pytest.mark.parametrize("entree", ["", MAJ + "\n", SUPPR + "\n" + MAJ + "\n"])
def test_porte_rouge_code_propage(lancer, entree, code):
    r, tourne = lancer(entree, code=code)
    assert tourne
    assert r.returncode == code


def test_hook_du_depot_identique_au_gabarit(racine):
    a = racine / ".githooks" / "pre-push"
    b = racine / "modeles" / "githooks" / "pre-push"
    assert a.read_bytes() == b.read_bytes()


def test_terminal_ne_bloque_pas_et_lance_la_porte(depot, racine, env_git):
    _installer(depot, racine, 0)
    maitre, esclave = pty.openpty()
    try:
        r = subprocess.run(
            [str(depot / ".githooks" / "pre-push"), "origin", "url"],
            cwd=depot,
            stdin=esclave,
            capture_output=True,
            check=False,
            env=env_git,
            timeout=15,  # un `read` bloque ici le ferait expirer
        )
    finally:
        os.close(maitre)
        os.close(esclave)
    assert r.returncode == 0
    assert (depot / "temoin").exists()


# ------------------------------------------------------------ bout en bout


@pytest.fixture
def paire(tmp_path, racine, env_git):
    nu = tmp_path / "nu.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(nu)], check=True, env=env_git)
    cl = tmp_path / "cl"
    cl.mkdir()
    _git(cl, "init", "-q", "-b", "main", env=env_git)
    _git(cl, "remote", "add", "origin", str(nu))
    _git(cl, "commit", "-q", "--allow-empty", "-m", "un", env=env_git)
    _git(cl, "push", "-q", "origin", "main", "main:vieille", env=env_git)
    _installer(cl, racine, 0)
    _git(cl, "config", "core.hooksPath", ".githooks")
    (cl / "temoin").unlink(missing_ok=True)
    return cl, nu


def test_e2e_push_delete_saute_la_porte(paire, env_git):
    cl, _ = paire
    r = subprocess.run(
        ["git", "-C", str(cl), "push", "origin", "--delete", "vieille"],
        capture_output=True,
        check=False,
        env=env_git,
        timeout=60,
    )
    assert r.returncode == 0, r.stderr
    assert not (cl / "temoin").exists()
    assert MESSAGE in (r.stdout + r.stderr).decode()


def test_e2e_push_mixte_lance_la_porte(paire, env_git):
    cl, nu = paire
    _git(cl, "commit", "-q", "--allow-empty", "-m", "deux", env=env_git)
    r = subprocess.run(
        ["git", "-C", str(cl), "push", "origin", ":vieille", "main"],
        capture_output=True,
        check=False,
        env=env_git,
        timeout=60,
    )
    assert r.returncode == 0, r.stderr
    assert (cl / "temoin").exists()
    refs = subprocess.run(
        ["git", "-C", str(nu), "branch", "--list"],
        capture_output=True,
        text=True,
        env=env_git,
        check=True,
    ).stdout
    assert "vieille" not in refs


def test_e2e_porte_rouge_bloque_le_push(paire, racine, env_git):
    cl, _ = paire
    _installer(cl, racine, 5)
    _git(cl, "commit", "-q", "--allow-empty", "-m", "deux", env=env_git)
    r = subprocess.run(
        ["git", "-C", str(cl), "push", "origin", "main"],
        capture_output=True,
        check=False,
        env=env_git,
        timeout=60,
    )
    assert r.returncode != 0


def test_e2e_prune_recurse_submodules_porte_rouge_n_avance_pas_le_sous_module(
    tmp_path, racine, env_git
):
    """R1 : git retire de l'entree du hook les refs rejetees (non-ff) mais pousse
    quand meme les sous-modules ; avec `--prune`, l'entree n'a plus que des
    suppressions. La porte doit tourner, et le sous-module distant ne bouger pas."""
    env = dict(
        env_git,
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0="protocol.file.allow",
        GIT_CONFIG_VALUE_0="always",
    )

    def git(cwd, *args, check=True):
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            check=check,
            env=env,
            timeout=60,
        )

    sub_nu, nu = tmp_path / "sub_nu.git", tmp_path / "nu.git"
    for d in (sub_nu, nu):
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(d)], check=True, env=env)
    amorce = tmp_path / "amorce"
    amorce.mkdir()
    git(amorce, "init", "-q", "-b", "main")
    git(amorce, "commit", "-q", "--allow-empty", "-m", "s1")
    git(amorce, "push", "-q", str(sub_nu), "main")

    cl = tmp_path / "cl"
    cl.mkdir()
    git(cl, "init", "-q", "-b", "main")
    git(cl, "remote", "add", "origin", str(nu))
    git(cl, "submodule", "add", "-q", "-b", "main", str(sub_nu), "sm")
    git(cl, "commit", "-q", "-m", "un")
    git(cl, "push", "-q", "origin", "main", "main:vieille")

    # main distant avance de son cote : le main local sera non-ff.
    autre = tmp_path / "autre"
    subprocess.run(["git", "clone", "-q", str(nu), str(autre)], check=True, env=env)
    git(autre, "commit", "-q", "--allow-empty", "-m", "distant")
    git(autre, "push", "-q", "origin", "main")
    git(cl, "fetch", "-q", "origin")  # git rejette le non-ff d'avance et le retire du hook

    # commit local de sous-module non pousse
    git(cl / "sm", "checkout", "-q", "-B", "main")
    git(cl / "sm", "commit", "-q", "--allow-empty", "-m", "s2")
    git(cl, "add", "sm")
    git(cl, "commit", "-q", "-m", "deux")

    _installer(cl, racine, 5)
    git(cl, "config", "core.hooksPath", ".githooks")
    (cl / "temoin").unlink(missing_ok=True)

    avant = git(sub_nu, "rev-list", "--count", "main").stdout.strip()
    assert avant == "1"
    r = git(
        cl,
        "push",
        "--prune",
        "--recurse-submodules=on-demand",
        "origin",
        "refs/heads/*:refs/heads/*",
        check=False,
    )
    assert (cl / "temoin").exists(), r.stderr
    assert r.returncode != 0
    assert git(sub_nu, "rev-list", "--count", "main").stdout.strip() == avant
