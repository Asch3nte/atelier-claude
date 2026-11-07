"""Contrat R5 du lot 1b : empreinte de la porte pre-commit.

Reference : registre `atelier-claude-lot1b.md`, §Contrat B (points 13-20), C
(invariants), cas limites §D 14-27. Les numeros entre crochets renvoient au
contrat.

Le saut se prouve par un compteur hors de l'arbre : l'etape l'incremente, un
saut le laisse tel quel.
"""

import json
import os
import re
import signal
import subprocess
import textwrap
import time
from pathlib import Path

import pytest
from aide_gate import GATE, empreinte_contrat, forger_cache, json_cache, nom_fixe_journaux

SAUT = "PORTE pre-commit : PASS (deja verte sur cet arbre il y a {} min)\n"
ROOT = os.geteuid() == 0


def man(etapes, commandes, autres=None):
    portes = {"pre-commit": etapes}
    portes.update(autres or {})
    return {"portes": portes, "commandes": commandes}


@pytest.fixture
def vert(depot, compteur):
    """Depot dont la porte pre-commit est une etape verte qui compte ses passages."""

    def _vert(**kw):
        c = compteur()
        cmds = {"compte": c.commande}
        cmds.update(kw.pop("commandes", {}))
        d = depot(manifeste=man(kw.pop("etapes", ["compte"]), cmds, kw.pop("autres", None)), **kw)
        return d, c

    return _vert


def passer(lancer_porte, d, **kw):
    r = lancer_porte(d, "--verdict", "pre-commit", **kw)
    assert r.returncode == 0, r.stdout + r.stderr
    return r


# ------------------------------------------------------- [B15] [B16] fichier


def test_json_porte_l_empreinte_composee_selon_le_contrat(lancer_porte, vert, env_porte):
    d, _ = vert(fichiers={"suivi.txt": "a\n"})
    (d / "non-suivi.txt").write_text("b\n")
    passer(lancer_porte, d)
    contenu = json.loads(json_cache(d).read_text())
    assert set(contenu) == {"format", "empreinte", "verdict", "date"}
    # L2 : `format` reste 1 ou passe a 2, au choix de l'implementeur.
    assert contenu["format"] in (1, 2) and type(contenu["format"]) is int
    assert contenu["verdict"] == "PASS"
    assert isinstance(contenu["date"], (int, float)) and abs(contenu["date"] - time.time()) < 60
    assert contenu["empreinte"] == empreinte_contrat(d, env_porte, contenu["format"])


# ---------------------------------------------------------- [B18] [D14] saut


def test_saut_ligne_unique_exit_0_etape_non_relancee(lancer_porte, vert):
    d, c = vert()
    passer(lancer_porte, d)
    assert c.valeur() == 1
    r = passer(lancer_porte, d)
    assert r.stdout == SAUT.format(0)
    assert r.stderr == ""
    assert c.valeur() == 1


def test_saut_ne_touche_ni_journal_ni_json(lancer_porte, vert):
    # [D26] JSON non reecrit ; [B18] aucun journal touche.
    d, _ = vert()
    passer(lancer_porte, d)
    atelier = d / ".git" / "atelier"
    avant = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in atelier.iterdir()}
    time.sleep(0.05)  # mtime_ns doit pouvoir bouger si le fichier etait reecrit
    r = passer(lancer_porte, d)
    assert r.stdout == SAUT.format(0)
    apres = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in atelier.iterdir()}
    assert apres == avant


# ---------------------------------------------------- [D15] invalidations


def _faux_node(tmp_path, version):
    b = tmp_path / "faux-bin"
    b.mkdir(exist_ok=True)
    n = b / "node"
    n.write_text(f"#!/bin/sh\necho {version}\n")
    n.chmod(0o755)
    return str(b)


INVALIDATIONS = [
    "suivi-modifie",
    "non-suivi-ajoute",
    "suivi-supprime",
    "chmod-x",
    "manifeste-modifie",
    "commit-a-arbre-identique",
    "version-de-node",
]


@pytest.mark.parametrize("cas", INVALIDATIONS)
def test_changement_relance_la_porte(lancer_porte, vert, git, tmp_path, env_porte, cas):
    d, c = vert(fichiers={"suivi.txt": "a\n", "script.sh": "echo\n"})
    env = None
    if cas == "version-de-node":
        env = {"PATH": _faux_node(tmp_path, "v1.0.0") + os.pathsep + env_porte["PATH"]}
    passer(lancer_porte, d, env=env)
    assert c.valeur() == 1
    if cas == "suivi-modifie":
        (d / "suivi.txt").write_text("b\n")
    elif cas == "non-suivi-ajoute":
        (d / "neuf.txt").write_text("n\n")
    elif cas == "suivi-supprime":
        (d / "suivi.txt").unlink()
    elif cas == "chmod-x":
        (d / "script.sh").chmod(0o755)
    elif cas == "manifeste-modifie":
        p = d / ".claude" / "project.json"
        p.write_text(p.read_text() + "\n")
    elif cas == "commit-a-arbre-identique":
        git(d, "commit", "-q", "--allow-empty", "-m", "vide")
    elif cas == "version-de-node":
        _faux_node(tmp_path, "v2.0.0")
    r = passer(lancer_porte, d, env=env)
    assert "deja verte" not in r.stdout
    assert c.valeur() == 2


def test_modification_meme_seconde_que_l_indexation_puis_porte_a_la_seconde_suivante_relance(
    lancer_porte, depot, compteur
):
    # [B15] [D15] « suivi modifie » dans la fenetre « racy git » : le fichier est
    # indexe puis modifie (meme taille) dans la meme seconde S, et la porte
    # suivante demarre en S+1. L'index reel, ecrit en S, reste « racy » pour git
    # (contenu relu) ; une copie qui ne garde pas sa date n'a plus cette garde.
    # Le banc place chaque etape dans sa seconde ; si la machine est trop lente
    # pour tenir S, il recommence (le minutage, pas l'assertion).
    for _ in range(8):
        while time.time() % 1 > 0.05:
            time.sleep(0.005)
        s = int(time.time())
        c = compteur(f"compteur-{s}")
        d = depot(
            manifeste=man(["compte"], {"compte": c.commande}),
            fichiers={"suivi.txt": "a\n"},
            nom=f"depot-{s}",
        )
        passer(lancer_porte, d)
        (d / "suivi.txt").write_text("b\n")
        if int(time.time()) == s:
            break
    else:
        pytest.skip("machine trop lente pour tenir une seconde")
    while int(time.time()) == s:
        time.sleep(0.01)
    r = passer(lancer_porte, d)
    assert "deja verte" not in r.stdout
    assert c.valeur() == 2


def test_fichier_ignore_modifie_saute_quand_meme(lancer_porte, vert):
    # [D16] Limite assumee : `git add -A` ne voit pas les ignores.
    d, c = vert(fichiers={".gitignore": "ignore.txt\n"})
    (d / "ignore.txt").write_text("1\n")
    passer(lancer_porte, d)
    (d / "ignore.txt").write_text("2\n")
    r = passer(lancer_porte, d)
    assert r.stdout == SAUT.format(0)
    assert c.valeur() == 1


# ------------------------------------------------------- [B15] [D17] index


def test_index_reel_jamais_ecrit(lancer_porte, vert, git):
    d, _ = vert(fichiers={"suivi.txt": "a\n"})
    (d / "suivi.txt").write_text("modifie\n")
    (d / "non-suivi.txt").write_text("n\n")
    index = d / ".git" / "index"
    # `git status` rafraichit l'index : il passe avant la prise d'empreinte.
    statut = git(d, "status", "--porcelain")
    avant = (index.read_bytes(), index.stat().st_mtime_ns)
    time.sleep(0.05)
    passer(lancer_porte, d)
    assert (index.read_bytes(), index.stat().st_mtime_ns) == avant
    assert git(d, "diff", "--cached", "--name-only") == ""
    assert git(d, "status", "--porcelain") == statut


def test_depot_sans_commit_ni_index_empreinte_calculee(
    lancer_porte, tmp_path, compteur, git, env_porte
):
    c = compteur()
    d = tmp_path / "nu"
    d.mkdir()
    git(d, "init", "-q", "-b", "main")
    (d / ".claude").mkdir()
    (d / ".claude" / "project.json").write_text(json.dumps(man(["compte"], {"compte": c.commande})))
    assert not (d / ".git" / "index").exists()
    passer(lancer_porte, d)
    assert not (d / ".git" / "index").exists()
    contenu = json.loads(json_cache(d).read_text())
    assert contenu["empreinte"] == empreinte_contrat(d, env_porte, contenu["format"])
    r = passer(lancer_porte, d)
    assert r.stdout == SAUT.format(0)
    assert c.valeur() == 1


def test_gitindexfile_non_exporte_vers_les_etapes(lancer_porte, vert, tmp_path):
    sortie = tmp_path / "env-etape"
    d, _ = vert(commandes={"env": f"echo \"[${{GIT_INDEX_FILE-}}]\" > '{sortie}'"}, etapes=["env"])
    passer(lancer_porte, d)
    assert sortie.read_text() == "[]\n"


# ------------------------------------------------ [D18] vrai git commit -a


def test_sous_un_vrai_git_commit_a_le_saut_fonctionne(
    racine, depot, compteur, git, tmp_path, env_porte
):
    c = compteur()
    permis = tmp_path / "message-permis"
    d = depot(
        manifeste=man(["compte"], {"compte": c.commande}),
        fichiers={
            "suivi.txt": "a\n",
            ".githooks/pre-commit": (racine / "modeles" / "githooks" / "pre-commit").read_text(),
            ".githooks/atelier-gate.sh": GATE.read_text(),
            # Le hook commit-msg fait echouer le commit tant que `permis` (hors
            # de l'arbre) n'existe pas : HEAD ne bouge pas entre deux essais.
            ".githooks/commit-msg": f"#!/bin/sh\n[ -f '{permis}' ]\n",
        },
    )
    for h in ("pre-commit", "atelier-gate.sh", "commit-msg"):
        (d / ".githooks" / h).chmod(0o755)
    git(d, "add", "-A")
    git(d, "commit", "-q", "--no-verify", "-m", "hooks")
    git(d, "config", "core.hooksPath", ".githooks")
    (d / "suivi.txt").write_text("modifie\n")
    (d / "neuf.txt").write_text("non suivi\n")

    def commit():
        return subprocess.run(
            ["git", "commit", "-a", "-m", "essai"],
            cwd=d,
            env=env_porte,
            capture_output=True,
            text=True,
            check=False,
        )

    premier = commit()
    assert premier.returncode != 0  # commit-msg
    assert c.valeur() == 1
    assert "PORTE pre-commit : PASS" in premier.stdout + premier.stderr
    second = commit()
    assert c.valeur() == 1
    assert SAUT.format(0).strip() in second.stdout + second.stderr
    permis.write_text("")
    troisieme = commit()
    assert troisieme.returncode == 0, troisieme.stdout + troisieme.stderr
    assert c.valeur() == 1
    for r in (premier, second, troisieme):
        sortie = (r.stdout + r.stderr).lower()
        assert "fatal" not in sortie and "error" not in sortie
    assert git(d, "show", "HEAD:suivi.txt") == "modifie"


# ------------------------------------------------------- [B13] portee


@pytest.mark.parametrize("porte", ["pre-push", "autre"])
def test_autre_porte_verte_aucun_json(lancer_porte, vert, porte):
    d, _ = vert(autres={porte: ["compte"]})
    r = lancer_porte(d, "--verdict", porte)
    assert r.returncode == 0
    assert not (d / ".git" / "atelier" / "porte-pre-commit.json").exists()
    assert not list((d / ".git" / "atelier").glob("*.json"))


def test_mode_classique_pre_commit_ni_ecrit_ni_lu(lancer_porte, vert, env_porte):
    # [A2] [D1]
    d, c = vert()
    r = lancer_porte(d, "pre-commit")
    assert r.returncode == 0
    assert not json_cache(d).exists()
    p = forger_cache(d, empreinte_contrat(d, env_porte), int(time.time()))
    texte = p.read_text()
    lancer_porte(d, "pre-commit")
    assert c.valeur() == 2
    assert p.read_text() == texte


def test_mode_classique_rouge_ne_supprime_pas_le_json(lancer_porte, vert, env_porte):
    # [A2] sans --verdict, aucune empreinte ecrite — supprimer en est une.
    d, _ = vert(commandes={"r": "false"}, etapes=["r"])
    p = forger_cache(d, "x" * 64, int(time.time()))
    assert lancer_porte(d, "pre-commit").returncode == 1
    assert p.exists()


def test_ci_ni_lecture_ni_ecriture(lancer_porte, vert, env_porte):
    d, c = vert()
    passer(lancer_porte, d, env={"CI": "1"})
    assert not json_cache(d).exists()
    p = forger_cache(d, empreinte_contrat(d, env_porte), int(time.time()) - 5)
    texte = p.read_text()
    r = passer(lancer_porte, d, env={"CI": "1"})
    assert "deja verte" not in r.stdout
    assert c.valeur() == 2
    assert p.read_text() == texte


# --------------------------------------------- [B14] [D20] ATELIER_SANS_CACHE


@pytest.mark.parametrize("valeur", ["1", "oui"])
def test_sans_cache_relance_et_reecrit(lancer_porte, vert, valeur):
    d, c = vert()
    passer(lancer_porte, d)
    p = json_cache(d)
    ancien = json.loads(p.read_text())
    ancien["date"] -= 100
    p.write_text(json.dumps(ancien))
    r = passer(lancer_porte, d, env={"ATELIER_SANS_CACHE": valeur})
    assert "deja verte" not in r.stdout
    assert c.valeur() == 2
    nouveau = json.loads(p.read_text())
    assert nouveau["date"] > ancien["date"]
    assert nouveau["empreinte"] == ancien["empreinte"]


@pytest.mark.parametrize("valeur", ["0", ""])
def test_sans_cache_zero_ou_vide_saute(lancer_porte, vert, valeur):
    d, c = vert()
    passer(lancer_porte, d)
    r = passer(lancer_porte, d, env={"ATELIER_SANS_CACHE": valeur})
    assert r.stdout == SAUT.format(0)
    assert c.valeur() == 1


# --------------------------------------------------- [B20] jamais en cache


def test_fail_apres_pass_sur_le_meme_arbre_supprime_le_json(lancer_porte, vert, compteur):
    # [D21] l'etape depend d'un fichier ignore : meme empreinte, verdict different.
    d, c = vert(
        fichiers={".gitignore": "drapeau\n"},
        commandes={"drapeau": "test -f drapeau"},
        etapes=["compte", "drapeau"],
    )
    (d / "drapeau").write_text("")
    passer(lancer_porte, d)
    assert json_cache(d).exists()
    (d / "drapeau").unlink()
    r = lancer_porte(d, "--verdict", "pre-commit", env={"ATELIER_SANS_CACHE": "1"})
    assert r.returncode == 1
    assert not json_cache(d).exists()
    (d / "drapeau").write_text("")
    r = passer(lancer_porte, d)
    assert "deja verte" not in r.stdout
    assert c.valeur() == 3


def test_porte_incomplete_aucun_json(lancer_porte, vert):
    d, _ = vert(etapes=["compte", "manque"])
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert r.returncode == 2
    assert not json_cache(d).exists()


def test_json_pass_valide_et_etape_absente_exit_2_sans_saut(lancer_porte, vert, env_porte):
    # [D22] [C] le cache ne se lit qu'apres la detection des ABSENTE : le JSON est
    # forge avec l'empreinte exacte de cet arbre, un saut serait donc possible.
    d, _ = vert(etapes=["compte", "manque"])
    forger_cache(d, empreinte_contrat(d, env_porte), int(time.time()) - 5)
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert r.returncode == 2
    assert "deja verte" not in r.stdout
    assert "~ manque : absente du manifeste (etape sautee)" in r.stdout
    assert not json_cache(d).exists()


@pytest.mark.parametrize("cas", ["illisible", "porte-inconnue"])
def test_json_pass_valide_et_manifeste_en_erreur_exit_2_sans_saut(
    lancer_porte, depot, env_porte, cas
):
    # [D3] [C] meme JSON a l'empreinte exacte : les erreurs de manifeste passent avant.
    texte = "{oups" if cas == "illisible" else json.dumps({"portes": {"p": []}, "commandes": {}})
    d = depot(manifeste=texte)
    forger_cache(d, empreinte_contrat(d, env_porte), int(time.time()) - 5)
    classique = lancer_porte(d, "pre-commit")
    assert json_cache(d).exists()  # [A2] le mode classique n'y touche pas
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert r.returncode == 2
    assert r.stderr == classique.stderr
    assert r.stdout == ""
    assert not json_cache(d).exists()


def test_json_existant_et_manifeste_absent_exit_2_json_supprime(lancer_porte, depot):
    d = depot()
    forger_cache(d, "x" * 64, int(time.time()))
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert r.returncode == 2
    assert r.stderr.startswith("atelier: pas de manifeste")
    assert not json_cache(d).exists()


def test_usage_mal_forme_ne_supprime_pas_le_json(lancer_porte, vert):
    # Decision implementeur : porte indeterminee, JSON laisse en place.
    d, _ = vert()
    p = forger_cache(d, "x" * 64, int(time.time()))
    assert lancer_porte(d, "--verdict", "pre-commit", "en-trop").returncode == 2
    assert p.exists()


def test_porte_vide_ne_touche_pas_au_json(lancer_porte, depot):
    d = depot(manifeste=man([], {}))
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert r.returncode == 0
    assert not json_cache(d).exists()
    p = forger_cache(d, "x" * 64, 12)
    texte = p.read_text()
    lancer_porte(d, "--verdict", "pre-commit")
    assert p.read_text() == texte


def test_etape_qui_cree_un_non_suivi_pass_sans_json(lancer_porte, vert):
    # [D23] empreinte recalculee apres les etapes : differente, pas d'ecriture.
    d, c = vert(commandes={"cree": "date +%s%N > cree-$RANDOM.txt"}, etapes=["compte", "cree"])
    r = passer(lancer_porte, d)
    assert r.stdout.splitlines()[-1] == "PORTE pre-commit : PASS"
    assert not json_cache(d).exists()
    passer(lancer_porte, d)
    assert c.valeur() == 2


# ------------------------------------------------------ [B17] [D24] horloge


@pytest.mark.parametrize(
    "decalage,minutes",
    [(-1790, 29), (-1800, None), (60, None), (-150, 2), (0, 0)],
    ids=[
        "moins-1790-saute",
        "moins-1800-relance",
        "futur-relance",
        "moins-150-deux-min",
        "maintenant",
    ],
)
def test_validite_de_trente_minutes(lancer_porte, vert, decalage, minutes):
    # `date` reecrite apres un vrai PASS. Le cas -1790 laisse dix secondes de
    # marge avant les 30 min (1790 s = 29 min) ; le cas -1800 est la borne exacte
    # et ne s'inverse pas si une seconde s'ecoule. La porte n'offre pas d'horloge
    # injectable (dette signalee au registre).
    d, c = vert()
    passer(lancer_porte, d)
    p = json_cache(d)
    contenu = json.loads(p.read_text())
    contenu["date"] = int(time.time()) + decalage
    p.write_text(json.dumps(contenu))
    r = passer(lancer_porte, d)
    if minutes is None:
        assert "deja verte" not in r.stdout
        assert c.valeur() == 2
    else:
        assert r.stdout == SAUT.format(minutes)
        assert c.valeur() == 1


# ----------------------------------------------- [B17] [D25] JSON invalides


def _alterer(cas, p):
    contenu = json.loads(p.read_text())
    if cas == "corrompu":
        p.write_text("{oups")
    elif cas == "tronque":
        t = p.read_text()
        p.write_text(t[: len(t) // 2])
    elif cas == "vide":
        p.write_text("")
    elif cas == "liste":
        p.write_text(json.dumps([contenu]))
    elif cas == "format-2":
        p.write_text(json.dumps(dict(contenu, format=2)))
    elif cas == "format-chaine":
        p.write_text(json.dumps(dict(contenu, format="1")))
    elif cas == "format-booleen":
        p.write_text(json.dumps(dict(contenu, format=True)))
    elif cas == "verdict-fail":
        p.write_text(json.dumps(dict(contenu, verdict="FAIL")))
    elif cas == "empreinte-autre":
        p.write_text(json.dumps(dict(contenu, empreinte="0" * 64)))
    elif cas.startswith("sans-"):
        del contenu[cas[5:]]
        p.write_text(json.dumps(contenu))
    elif cas == "date-chaine":
        p.write_text(json.dumps(dict(contenu, date=str(contenu["date"]))))
    elif cas == "date-booleen":
        p.write_text(json.dumps(dict(contenu, date=True)))
    elif cas == "date-null":
        p.write_text(json.dumps(dict(contenu, date=None)))
    elif cas == "date-nan":
        p.write_text(json.dumps(contenu).replace(str(contenu["date"]), "NaN"))
    elif cas == "date-enorme":
        p.write_text(json.dumps(contenu).replace(str(contenu["date"]), "1e400"))
    elif cas == "illisible":
        p.chmod(0)
    elif cas == "repertoire":
        p.unlink()
        p.mkdir()
    else:
        raise AssertionError(cas)


JSON_INVALIDES = [
    "corrompu",
    "tronque",
    "vide",
    "liste",
    "format-2",
    "format-chaine",
    "format-booleen",
    "verdict-fail",
    "empreinte-autre",
    "sans-format",
    "sans-empreinte",
    "sans-verdict",
    "sans-date",
    "date-chaine",
    "date-booleen",
    "date-null",
    "date-nan",
    "date-enorme",
    pytest.param("illisible", marks=pytest.mark.skipif(ROOT, reason="root lit un fichier 000")),
    "repertoire",
]


@pytest.mark.parametrize("cas", JSON_INVALIDES)
def test_json_invalide_relance_sans_bruit(lancer_porte, vert, cas):
    d, c = vert()
    passer(lancer_porte, d)
    p = json_cache(d)
    _alterer(cas, p)
    try:
        r = lancer_porte(d, "--verdict", "pre-commit")
    finally:
        if p.exists() and not p.is_dir():
            p.chmod(0o644)
    assert r.returncode == 0
    assert r.stderr == ""
    assert "deja verte" not in r.stdout
    assert r.stdout.splitlines()[-1] == "PORTE pre-commit : PASS"
    assert c.valeur() == 2


# --------------------------------------------- [B19] [D26] ecriture en echec


@pytest.mark.skipif(ROOT, reason="root ecrit dans un dossier 555")
@pytest.mark.parametrize("etape,code", [("true", 0), ("false", 1)])
def test_dossier_atelier_en_lecture_seule_n_affecte_pas_le_code(lancer_porte, vert, etape, code):
    d, _ = vert(commandes={"e": etape}, etapes=["compte", "e"])
    lancer_porte(d, "--verdict", "pre-commit")  # cree .git/atelier
    (d / "suivi-neuf.txt").write_text("change l'empreinte\n")
    atelier = d / ".git" / "atelier"
    atelier.chmod(0o555)
    try:
        r = lancer_porte(d, "--verdict", "pre-commit")
    finally:
        atelier.chmod(0o755)
    assert r.returncode == code
    assert r.stderr == ""
    attendue = "PORTE pre-commit : PASS" if code == 0 else "PORTE pre-commit : FAIL (1 etape(s))"
    assert r.stdout.splitlines()[-1] == attendue
    assert not list(atelier.glob("*.tmp"))


# ------------------------------------------------ [B19] [D27] temporaires


def test_aucun_temporaire_residuel_apres_pass_et_fail(lancer_porte, vert, env_porte):
    d, _ = vert(commandes={"r": "test -f drapeau"}, etapes=["compte", "r"])
    (d / "drapeau").write_text("")
    passer(lancer_porte, d)
    passer(lancer_porte, d, env={"ATELIER_SANS_CACHE": "1"})
    (d / "drapeau").unlink()
    lancer_porte(d, "--verdict", "pre-commit")
    assert not list((d / ".git" / "atelier").glob("*.tmp"))
    assert not list(Path(env_porte["TMPDIR"]).iterdir())


def _attendre(chemin, delai=20.0):
    fin = time.monotonic() + delai
    while not chemin.exists():
        assert time.monotonic() < fin, f"{chemin} jamais cree"
        time.sleep(0.02)


@pytest.mark.parametrize("phase", ["empreinte", "etape"])
def test_sigterm_ne_laisse_ni_index_temporaire_ni_tmp(tmp_path, vert, env_porte, phase):
    # `node -v` (empreinte) ou l'etape signale son debut puis dort : la porte
    # recoit SIGTERM a ce moment-la.
    marque = tmp_path / "en-cours"
    b = tmp_path / "bin-lent"
    b.mkdir()
    node = b / "node"
    lent = (
        f"#!/bin/sh\n: > '{marque}'\nsleep 5\necho v0\n"
        if phase == "empreinte"
        else "#!/bin/sh\necho v0\n"
    )
    node.write_text(lent)
    node.chmod(0o755)
    etape = "true" if phase == "empreinte" else f": > '{marque}'; sleep 5"
    d, _ = vert(commandes={"e": etape}, etapes=["e"])
    env = dict(env_porte, PATH=str(b) + os.pathsep + env_porte["PATH"])
    p = subprocess.Popen(
        ["bash", str(GATE), "--verdict", "pre-commit"],
        cwd=d,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        _attendre(marque)
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=20)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    assert p.returncode != 0
    assert not list(Path(env_porte["TMPDIR"]).iterdir())
    atelier = d / ".git" / "atelier"
    assert not (atelier.exists() and list(atelier.glob("*.tmp")))
    assert not json_cache(d).exists()


def test_stdlib_seule_ni_jq_ni_sha256sum(tmp_path, lancer_porte, vert, env_porte):
    # [C] la porte tourne sans jq ni sha256sum/shasum dans le PATH.
    b = tmp_path / "bin-piege"
    b.mkdir()
    trace = tmp_path / "piege-appele"
    for outil in ("jq", "sha256sum", "shasum", "openssl"):
        f = b / outil
        f.write_text(f"#!/bin/sh\necho {outil} >> '{trace}'\nexit 1\n")
        f.chmod(0o755)
    d, _ = vert()
    env = {"PATH": str(b) + os.pathsep + env_porte["PATH"]}
    passer(lancer_porte, d, env=env)
    r = passer(lancer_porte, d, env=env)
    assert r.stdout == SAUT.format(0)
    assert not trace.exists()


@pytest.mark.skipif(ROOT, reason="root lit un fichier 000")
def test_empreinte_incalculable_pass_sans_json_ni_ligne(lancer_porte, vert):
    # [B15] un non-suivi illisible fait echouer `git add -A` : pas de cache pour
    # cet appel, aucune ligne de plus, verdict inchange.
    d, c = vert()
    secret = d / "illisible.txt"
    secret.write_text("x\n")
    secret.chmod(0)
    try:
        r1 = lancer_porte(d, "--verdict", "pre-commit")
        r2 = lancer_porte(d, "--verdict", "pre-commit")
    finally:
        secret.chmod(0o644)
    for r in (r1, r2):
        assert r.returncode == 0
        assert r.stderr == ""
        lignes = r.stdout.splitlines()
        assert len(lignes) == 2 and lignes[-1] == "PORTE pre-commit : PASS"
    assert not json_cache(d).exists()
    assert c.valeur() == 2


# =====================================================================
# Correctifs apres relecture (registre lot 1b, « Contrat des correctifs »)
# K2 = S2, K3 = S3/R3, K5 = S5. Bancs ecrits depuis le contrat.
# =====================================================================

# ---------------------------------- [K2] [S2] JSON non supprimable apres un FAIL


def _pass_puis_fail_sur_le_meme_arbre(lancer_porte, vert, compteur, droits, fichier_aussi):
    """PASS (JSON ecrit), etape rendue rouge par un fichier ignore (meme empreinte),
    `atelier/` en 555 (et le JSON en 444 si `fichier_aussi`), puis FAIL force."""
    d, c = vert(
        fichiers={".gitignore": "drapeau\n"},
        commandes={"drapeau": "test -f drapeau"},
        etapes=["compte", "drapeau"],
    )
    (d / "drapeau").write_text("")
    passer(lancer_porte, d)
    assert json_cache(d).exists()
    (d / "drapeau").unlink()
    if fichier_aussi:
        droits(json_cache(d), 0o444)
    droits(d / ".git" / "atelier", 0o555)
    r = lancer_porte(d, "--verdict", "pre-commit", env={"ATELIER_SANS_CACHE": "1"})
    return d, c, r


@pytest.mark.skipif(ROOT, reason="root supprime dans un dossier 555")
def test_fail_json_non_supprimable_reecrit_en_fail_et_aucun_saut_ensuite(
    lancer_porte, vert, compteur, droits_restaures
):
    d, c, r = _pass_puis_fail_sur_le_meme_arbre(
        lancer_porte, vert, compteur, droits_restaures, fichier_aussi=False
    )
    assert r.returncode == 1
    assert r.stderr == ""
    assert not any("non invalidable" in x for x in r.stdout.splitlines())
    assert json.loads(json_cache(d).read_text())["verdict"] == "FAIL"
    # Appel normal, meme arbre, toujours rouge : jamais de saut.
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert "deja verte" not in r.stdout
    assert r.returncode == 1
    assert c.valeur() == 3


@pytest.mark.skipif(ROOT, reason="root ecrit dans un dossier 555 et un fichier 444")
def test_fail_json_ni_supprimable_ni_reecrivable_le_dit_sans_changer_le_code(
    lancer_porte, vert, compteur, droits_restaures
):
    _d, _, r = _pass_puis_fail_sur_le_meme_arbre(
        lancer_porte, vert, compteur, droits_restaures, fichier_aussi=True
    )
    assert r.returncode == 1
    assert r.stderr == ""
    signal_ = [
        x
        for x in r.stdout.splitlines()
        if x.startswith("atelier: cache de porte non invalidable : ")
    ]
    assert len(signal_) == 1, r.stdout
    assert signal_[0].endswith("porte-pre-commit.json")
    assert "PORTE pre-commit : FAIL (1 etape(s))" in r.stdout.splitlines()


# ------------------------------------- [K3] [S3] [R3] JSON profondement imbrique


@pytest.mark.parametrize(
    "contenu",
    ["[" * 200_000, '{"a":' * 100_000],
    ids=["crochets", "objets"],
)
def test_json_profondement_imbrique_pas_de_cache_sans_trace_et_ne_bloque_plus(
    lancer_porte, vert, contenu
):
    d, c = vert()
    passer(lancer_porte, d)
    json_cache(d).write_text(contenu + "\n")
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert "Traceback" not in r.stdout + r.stderr
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stderr == ""
    assert "deja verte" not in r.stdout
    assert r.stdout.splitlines()[-1] == "PORTE pre-commit : PASS"
    assert c.valeur() == 2
    # Le fichier fautif ne survit pas : l'appel suivant saute normalement.
    r = passer(lancer_porte, d)
    assert r.stdout == SAUT.format(0)
    assert c.valeur() == 2


# ------------------------------------------- [K5] [S5] dossier de journaux unique


def _dossier_porte(env_porte, racine):
    return nom_fixe_journaux(env_porte["TMPDIR"], racine)


def test_hors_git_journaux_dans_un_dossier_unique_reutilise(lancer_porte, tmp_path, env_porte):
    h = tmp_path / "horsgit"
    (h / ".claude").mkdir(parents=True)
    (h / ".claude" / "project.json").write_text(
        json.dumps({"portes": {"p": ["a"]}, "commandes": {"a": "cat src.txt; exit 1"}})
    )
    (h / "src.txt").write_text("premier\n")
    journaux = []
    for contenu in ("premier\n", "second\n"):
        (h / "src.txt").write_text(contenu)
        r = lancer_porte(h, "--verdict", "p")
        assert r.returncode == 1
        journaux.append(r.stdout.split(" — journal : ")[1].splitlines()[0])
    attendu = _dossier_porte(env_porte, h) / "porte-p-a.log"
    assert journaux == [str(attendu), str(attendu)]
    assert attendu.read_text() == "$ cat src.txt; exit 1\nsecond\n"
    assert list(Path(env_porte["TMPDIR"]).iterdir()) == [_dossier_porte(env_porte, h)]


@pytest.mark.skipif(ROOT, reason="root ecrit dans un dossier 555")
def test_atelier_non_inscriptible_journaux_dans_le_dossier_unique_reutilise(
    lancer_porte, depot, env_porte, droits_restaures
):
    d = depot(manifeste={"portes": {"p": ["a"]}, "commandes": {"a": "exit 1"}})
    atelier = d / ".git" / "atelier"
    atelier.mkdir()
    droits_restaures(atelier, 0o555)
    vus = []
    for _ in range(2):
        r = lancer_porte(d, "--verdict", "p")
        assert r.returncode == 1
        vus.append(r.stdout.split(" — journal : ")[1].splitlines()[0])
    attendu = _dossier_porte(env_porte, d) / "porte-p-a.log"
    assert vus == [str(attendu), str(attendu)]
    assert attendu.is_file()
    assert list(Path(env_porte["TMPDIR"]).iterdir()) == [_dossier_porte(env_porte, d)]


# =====================================================================
# Correctifs apres adverse 1 (registre lot 1b, « Contrat des correctifs apres
# adverse 1 ») : L1, L2, L3, L6 (lecture du cache sous verrou). Chaque banc est
# construit sur la repro du constat source (A1, A2, A3, A6).
# =====================================================================

# ------------------------------------------- [L1] [A1] dossier de journaux de repli


def _hors_git(tmp_path, nom, sortie="trace"):
    """Projet hors git : une etape verte `v`, une rouge `r` (code 3) qui ecrit `sortie`."""
    h = tmp_path / nom
    (h / ".claude").mkdir(parents=True)
    (h / ".claude" / "project.json").write_text(
        json.dumps(
            {"portes": {"p": ["v", "r"]}, "commandes": {"v": "true", "r": f"echo {sortie}; exit 3"}}
        )
    )
    return h


def _journal_cite(r):
    return Path(r.stdout.split(" — journal : ")[1].splitlines()[0])


def _porte_tourne_normalement(r, sortie="trace"):
    """La porte n'echoue pas sur son dossier de journaux : `v` verte, `r` rouge a son
    propre code, journal cite lisible et qui contient la sortie de `r`."""
    assert "erreur de la porte" not in r.stdout, r.stdout
    assert r.returncode == 1, r.stdout + r.stderr
    lignes = r.stdout.splitlines()
    assert any(x.startswith("✓ v (") for x in lignes), r.stdout
    assert any(x.startswith("✗ r (") and ", code 3) — " in x for x in lignes), r.stdout
    journal = _journal_cite(r)
    assert journal.is_file() and sortie in journal.read_text()
    return journal


def _repli_neuf(journal, env_porte, fixe):
    """Le journal vit dans un dossier `atelier-porte-*` neuf sous TMPDIR, prive (0700),
    qui n'est pas le nom fixe refuse."""
    dossier = journal.parent
    assert dossier != fixe
    assert dossier.parent == Path(env_porte["TMPDIR"])
    assert dossier.name.startswith("atelier-porte-")
    assert not dossier.is_symlink() and dossier.is_dir()
    st = os.lstat(dossier)
    assert st.st_uid == os.getuid()
    assert st.st_mode & 0o777 == 0o700


def test_repli_propre_au_projet_deux_projets_hors_git_deux_dossiers(
    lancer_porte, tmp_path, env_porte
):
    # A6 miroir : le repli etait commun a tous les projets de l'usager.
    x = _hors_git(tmp_path, "projet-x", "sortie-de-x")
    y = _hors_git(tmp_path, "projet-y", "sortie-de-y")
    rx = lancer_porte(x, "--verdict", "p")
    ry = lancer_porte(y, "--verdict", "p")
    jx = _porte_tourne_normalement(rx, "sortie-de-x")
    jy = _porte_tourne_normalement(ry, "sortie-de-y")
    assert jx.parent == nom_fixe_journaux(env_porte["TMPDIR"], x)
    assert jy.parent == nom_fixe_journaux(env_porte["TMPDIR"], y)
    assert jx.parent != jy.parent
    # Le journal cite pour X contient encore la sortie de X apres le passage de Y.
    assert "sortie-de-x" in jx.read_text() and "sortie-de-y" not in jx.read_text()


NOMS_FIXES_REFUSES = ["lien-vers-un-dossier", "lien-casse", "fichier", "dossier-non-inscriptible"]


@pytest.mark.parametrize("cas", NOMS_FIXES_REFUSES)
def test_nom_fixe_refuse_sous_mon_uid_repli_sur_un_dossier_neuf_par_appel(
    lancer_porte, tmp_path, env_porte, droits_restaures, cas
):
    if cas == "dossier-non-inscriptible" and ROOT:
        pytest.skip("root ecrit dans un dossier 555")
    h = _hors_git(tmp_path, "horsgit")
    fixe = nom_fixe_journaux(env_porte["TMPDIR"], h)
    cible = tmp_path / "cible"
    cible.mkdir()
    if cas == "lien-vers-un-dossier":
        fixe.symlink_to(cible)
    elif cas == "lien-casse":
        fixe.symlink_to(tmp_path / "nulle-part")
    elif cas == "fichier":
        fixe.write_text("occupe\n")
    else:
        fixe.mkdir()
        droits_restaures(fixe, 0o555)
    journaux = []
    for _ in range(2):
        j = _porte_tourne_normalement(lancer_porte(h, "--verdict", "p"))
        _repli_neuf(j, env_porte, fixe)
        journaux.append(j)
    # « neuf pour cet appel » : deux appels, deux dossiers.
    assert journaux[0].parent != journaux[1].parent
    # Le nom fixe refuse n'est ni suivi ni modifie.
    assert list(cible.iterdir()) == []
    assert not (tmp_path / "nulle-part").exists()
    if cas == "fichier":
        assert fixe.read_text() == "occupe\n"
    if cas == "dossier-non-inscriptible":
        assert list(fixe.iterdir()) == []


def _unshare_disponible():
    try:
        r = subprocess.run(
            ["unshare", "--map-root-user", "--map-auto", "true"],
            capture_output=True,
            check=False,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


@pytest.fixture
def autre_proprietaire():
    """Cree une entree appartenant a un autre uid, sans root : `unshare --map-auto`
    (sous-uid de /etc/subuid, comme le `podman unshare` de la repro A1, sans toucher
    a l'etat de podman). L'uid 1 de l'espace = premier sous-uid. Retire en teardown."""
    if ROOT:
        pytest.skip("le banc vise un usager sans privilege")
    if not Path("/etc/subuid").exists() or not _unshare_disponible():
        pytest.skip("pas de sous-uid utilisable (unshare --map-auto)")
    crees = []

    def _creer(chemin, lien_vers=None):
        if lien_vers is None:
            script = 'mkdir -m 777 "$1" && chown 1:1 "$1"'
        else:
            script = 'ln -s "$2" "$1" && chown -h 1:1 "$1"'
        # Essai reel : la sonde `true` peut passer alors que le chown vers un autre
        # uid echoue (userns restreints par AppArmor, pas de plage subuid en CI).
        # Preparation impossible, pas un defaut : skip.
        try:
            r = subprocess.run(
                [
                    "unshare",
                    "--map-root-user",
                    "--map-auto",
                    "sh",
                    "-c",
                    script,
                    "sh",
                    str(chemin),
                    str(lien_vers),
                ],
                capture_output=True,
                check=False,
                timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired) as e:
            pytest.skip(f"preparation impossible (unshare --map-auto) : {e}")
        if r.returncode != 0:
            pytest.skip(
                "preparation impossible : unshare --map-auto a echoue "
                f"(code {r.returncode}) : {r.stderr.decode(errors='replace').strip()[:200]}"
            )
        crees.append(chemin)
        assert os.lstat(chemin).st_uid != os.getuid()

    yield _creer
    for chemin in crees:
        subprocess.run(
            ["unshare", "--map-root-user", "--map-auto", "rm", "-rf", str(chemin)],
            check=False,
            timeout=20,
        )


@pytest.mark.parametrize("forme", ["dossier", "lien"])
def test_nom_fixe_d_un_autre_proprietaire_repli_sans_echec_de_la_porte(
    lancer_porte, tmp_path, env_porte, droits_restaures, autre_proprietaire, forme
):
    # Repro A1 : un tiers local pre-cree le nom fixe dans un TMPDIR collant (1777).
    tmpd = Path(env_porte["TMPDIR"])
    droits_restaures(tmpd, 0o1777)
    h = _hors_git(tmp_path, "horsgit")
    fixe = nom_fixe_journaux(tmpd, h)
    cible = tmp_path / "cible"
    cible.mkdir()
    autre_proprietaire(fixe, lien_vers=cible if forme == "lien" else None)
    j = _porte_tourne_normalement(lancer_porte(h, "--verdict", "p"))
    _repli_neuf(j, env_porte, fixe)
    assert list(cible.iterdir()) == []
    if forme == "dossier":
        assert list(fixe.iterdir()) == []


# ------------------------------------------------- [L2] [A2] index et branche


def test_ajout_a_l_index_sans_changer_l_arbre_relance_l_etape_qui_lit_l_index(
    lancer_porte, vert, git
):
    # Repro A2 sans hook : `arbre=` (apres add -A) est le meme avant et apres
    # `git add f.txt` ; seul l'index change.
    d, c = vert(
        fichiers={"f.txt": "base\n"},
        commandes={"indexe": "! git diff --cached | grep -q '^+.*BROKEN'"},
        etapes=["compte", "indexe"],
    )
    (d / "f.txt").write_text("base\nBROKEN\n")
    (d / "g.txt").write_text("ok\n")
    git(d, "add", "g.txt")
    passer(lancer_porte, d)
    assert c.valeur() == 1
    git(d, "add", "f.txt")
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert "deja verte" not in r.stdout
    assert c.valeur() == 2
    assert r.returncode == 1, r.stdout
    assert r.stdout.splitlines()[-1] == "PORTE pre-commit : FAIL (1 etape(s))"


def test_commit_abandonne_puis_ajout_d_un_oublie_le_hook_refuse_le_commit(
    racine, depot, git, env_porte
):
    # Repro A2 exacte : `git commit` -> hook vert sur l'index partiel -> editeur
    # quitte sans message -> `git add` de l'oublie -> `git commit -m`.
    d = depot(
        manifeste=man(["indexe"], {"indexe": "! git diff --cached | grep -q '^+.*BROKEN'"}),
        fichiers={
            "f.txt": "base\n",
            ".githooks/pre-commit": (racine / "modeles" / "githooks" / "pre-commit").read_text(),
            ".githooks/atelier-gate.sh": GATE.read_text(),
        },
    )
    for h in ("pre-commit", "atelier-gate.sh"):
        (d / ".githooks" / h).chmod(0o755)
    git(d, "add", "-A")
    git(d, "commit", "-q", "--no-verify", "-m", "hooks")
    git(d, "config", "core.hooksPath", ".githooks")
    avant = git(d, "rev-parse", "HEAD")
    (d / "f.txt").write_text("base\nBROKEN\n")
    (d / "g.txt").write_text("ok\n")
    git(d, "add", "g.txt")

    def commit(*args, **env):
        return subprocess.run(
            ["git", "commit", *args],
            cwd=d,
            env=dict(env_porte, **env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )

    abandon = commit(GIT_EDITOR="true")
    assert abandon.returncode != 0
    assert "PORTE pre-commit : PASS" in abandon.stdout + abandon.stderr
    assert git(d, "rev-parse", "HEAD") == avant
    git(d, "add", "f.txt")
    second = commit("-m", "ajout")
    sortie = second.stdout + second.stderr
    assert "deja verte" not in sortie
    assert second.returncode != 0, sortie
    assert git(d, "rev-parse", "HEAD") == avant
    assert "BROKEN" not in git(d, "show", "HEAD:f.txt")


@pytest.mark.parametrize("bascule", ["switch-vers-main", "tete-detachee"])
def test_changement_de_reference_a_arbre_et_commit_identiques_relance(
    lancer_porte, vert, git, bascule
):
    # A2 miroir : PASS sur `feature`, puis meme commit, meme arbre, autre reference.
    d, c = vert(
        commandes={"branche": '[ "$(git symbolic-ref -q HEAD)" = refs/heads/feature ]'},
        etapes=["compte", "branche"],
    )
    git(d, "switch", "-q", "-c", "feature")
    passer(lancer_porte, d)
    assert c.valeur() == 1
    if bascule == "switch-vers-main":
        git(d, "switch", "-q", "main")
    else:
        git(d, "switch", "-q", "--detach")
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert "deja verte" not in r.stdout
    assert c.valeur() == 2
    assert r.returncode == 1, r.stdout


def test_json_porte_l_empreinte_avec_index_partiel_et_tete_detachee(
    lancer_porte, vert, git, env_porte
):
    # index= distinct de arbre= et de HEAD ; ref= detachee.
    d, _ = vert(fichiers={"a.txt": "a\n", "b.txt": "b\n"})
    git(d, "switch", "-q", "--detach")
    (d / "a.txt").write_text("a indexe\n")
    git(d, "add", "a.txt")
    (d / "b.txt").write_text("b non indexe\n")
    passer(lancer_porte, d)
    contenu = json.loads(json_cache(d).read_text())
    assert contenu["empreinte"] == empreinte_contrat(d, env_porte, contenu["format"])


# ------------------------------------------ [L3] [A3] neutralisation du JSON


@pytest.mark.skipif(ROOT, reason="root ecrit dans un dossier 555 et un fichier 444")
def test_fail_json_ni_supprimable_ni_reecrivable_aucun_saut_ensuite(
    lancer_porte, vert, compteur, droits_restaures
):
    # Repro A3 : FAIL en double echec d'invalidation, puis appel normal sur le meme arbre.
    d, c, r = _pass_puis_fail_sur_le_meme_arbre(
        lancer_porte, vert, compteur, droits_restaures, fichier_aussi=True
    )
    assert r.returncode == 1
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert "deja verte" not in r.stdout
    assert r.returncode == 1, r.stdout
    assert c.valeur() == 3


@pytest.mark.skipif(ROOT, reason="root ecrit dans un dossier 555 et un fichier 444")
def test_json_pass_non_neutralisable_jamais_de_saut_et_le_dit(lancer_porte, vert, droits_restaures):
    # PASS valide, mais ni supprimable ni reecrivable : la lecture ne saute pas,
    # la porte tourne, n'ecrit pas de PASS et le dit.
    d, c = vert()
    passer(lancer_porte, d)
    droits_restaures(json_cache(d), 0o444)
    droits_restaures(d / ".git" / "atelier", 0o555)
    for attendu in (2, 3):
        r = lancer_porte(d, "--verdict", "pre-commit")
        assert r.returncode == 0, r.stdout + r.stderr
        assert "deja verte" not in r.stdout
        assert c.valeur() == attendu
        signal_ = [
            x
            for x in r.stdout.splitlines()
            if x.startswith("atelier: cache de porte non invalidable : ")
        ]
        assert len(signal_) == 1 and signal_[0].endswith("porte-pre-commit.json"), r.stdout
        assert r.stdout.splitlines()[-1] == "PORTE pre-commit : PASS"


def test_sigterm_pendant_une_etape_ne_laisse_jamais_un_pass(tmp_path, vert, env_porte):
    # A3 miroir : meme arbre, verdict devenu rouge (fichier ignore), passage non
    # saute (PASS perime) interrompu apres un ✗ : le JSON ne dit plus PASS.
    marque = tmp_path / "en-cours"
    arme = tmp_path / "arme"
    d, _ = vert(
        fichiers={".gitignore": "drapeau\n"},
        commandes={
            "drapeau": "test -f drapeau",
            "dort": f"if [ -e '{arme}' ]; then : > '{marque}'; sleep 30; fi",
        },
        etapes=["drapeau", "dort"],
    )
    (d / "drapeau").write_text("")
    r = subprocess.run(
        ["bash", str(GATE), "--verdict", "pre-commit"],
        cwd=d,
        env=env_porte,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert r.returncode == 0, r.stdout
    p = json_cache(d)
    contenu = json.loads(p.read_text())
    assert contenu["verdict"] == "PASS"
    contenu["date"] = int(time.time()) - 3600  # perime : le passage suivant n'est pas saute
    p.write_text(json.dumps(contenu))
    (d / "drapeau").unlink()
    arme.write_text("")
    proc = subprocess.Popen(
        ["bash", str(GATE), "--verdict", "pre-commit"],
        cwd=d,
        env=env_porte,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        _attendre(marque)
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert proc.returncode != 0
    assert not p.exists() or json.loads(p.read_text()).get("verdict") != "PASS"


# ---------------------------------------- [L6] [A6] verrou : lecture du cache


def test_deux_pre_commit_concurrents_la_seconde_attend_et_lit_le_pass_de_la_premiere(
    tmp_path, vert, env_porte
):
    # A demarre son etape (verrou tenu) ; B, lancee pendant ce temps, attend le
    # verrou puis lit le PASS de A sur le meme arbre : une seule execution.
    # Sans verrou, B lance l'etape, qui libere A (fichier `go`) : deux executions.
    # A attend `go` au plus 4 s puis sort verte : l'issue correcte ne depend pas du delai.
    marque = tmp_path / "a-demarre"
    go = tmp_path / "go"
    d, c = vert(
        commandes={
            "role": (
                f"if [ \"$ROLE\" = A ]; then : > '{marque}'; i=0; "
                f"while [ ! -e '{go}' ] && [ $i -lt 40 ]; do sleep 0.1; i=$((i+1)); done; "
                f"else : > '{go}'; fi"
            )
        },
        etapes=["compte", "role"],
    )

    def porte(role):
        return subprocess.Popen(
            ["bash", str(GATE), "--verdict", "pre-commit"],
            cwd=d,
            env=dict(env_porte, ROLE=role),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    a = porte("A")
    b = None
    try:
        _attendre(marque)
        b = porte("B")
        sb, _ = b.communicate(timeout=60)
        sa, _ = a.communicate(timeout=60)
    finally:
        for p in (a, b):
            if p is not None and p.poll() is None:
                p.kill()
                p.wait()
    assert a.returncode == 0 and b.returncode == 0, sa + sb
    assert sa.splitlines()[-1] == "PORTE pre-commit : PASS"
    # [P4] B dit d'abord qu'elle attend le verrou (ligne d'attente), puis saute.
    lignes = sb.splitlines()
    assert len(lignes) == 2 and ATTENTE.match(lignes[0]), sb
    assert lignes[1] + "\n" == SAUT.format(0), sb
    assert c.valeur() == 1


# ------------------------------------- [M1] [A10] porte imbriquee (etape qui commite)


def _depot_a_hooks(racine, depot, git, manifeste, commit_msg=None):
    """Depot dont `core.hooksPath` pointe sur les hooks du modele et la porte du lot."""
    fichiers = {
        "suivi.txt": "a\n",
        ".githooks/pre-commit": (racine / "modeles" / "githooks" / "pre-commit").read_text(),
        ".githooks/atelier-gate.sh": GATE.read_text(),
    }
    if commit_msg is not None:
        fichiers[".githooks/commit-msg"] = commit_msg
    d = depot(manifeste=manifeste, fichiers=fichiers)
    for h in (d / ".githooks").iterdir():
        h.chmod(0o755)
    git(d, "add", "-A")
    git(d, "commit", "-q", "--no-verify", "-m", "hooks")
    git(d, "config", "core.hooksPath", ".githooks")
    return d


def _lancer_borne(args, cwd, env, delai=60):
    """Lance `args` dans sa propre session, borne a `delai` s : au-dela, toute la
    session est tuee (porte, git commit imbrique, porte imbriquee) et le banc
    echoue sur « interblocage ». Les orphelins sont tues dans tous les cas."""
    p = subprocess.Popen(
        args,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        out, err = p.communicate(timeout=delai)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        pytest.fail(f"interblocage : {' '.join(args)} toujours en cours apres {delai} s")
    finally:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    return p.returncode, out, err


# Les chaines guettees dans les journaux sont coupees par des guillemets dans la
# commande : la ligne `$ <commande>` en tete de journal ne les contient pas.
ETAPE_TEMOIN = (
    'if [ -n "${NICHE:-}" ]; then r=imbr"iquee"; else r=exte"rieure"; fi; echo "temoin-$r-fin"'
)
ETAPE_NICHE = (
    'if [ -n "${NICHE:-}" ]; then echo "s-imbr""iquee"; else '
    'echo "s-exte""rieure-avant"; NICHE=1 git commit -q --allow-empty -m niche || exit 1; '
    'if [ -e .git/atelier/porte-pre-commit.json ]; then echo "json-ecrit-""par-l-imbriquee"; fi; '
    'echo "s-exte""rieure-apres"; fi'
)


def test_etape_pre_commit_qui_commite_ni_interblocage_ni_journal_exterieur_reecrit(
    racine, depot, git, env_porte
):
    # Repro A10 : la porte imbriquee attendait le verrou tenu par la porte
    # exterieure, qui attendait son etape -> bloque sans fin, en silence.
    d = _depot_a_hooks(racine, depot, git, man(["t", "s"], {"t": ETAPE_TEMOIN, "s": ETAPE_NICHE}))
    (d / "suivi.txt").write_text("modifie\n")
    git(d, "add", "suivi.txt")
    _, out, err = _lancer_borne(["git", "commit", "-m", "externe"], d, env_porte)
    sortie = out + err
    # Le verdict de la porte exterieure, pas le code de `git commit` : le commit
    # imbrique a deja pris l'index, et ce que git fait ensuite du commit exterieur
    # (rien a valider) ne releve pas de la porte.
    assert "PORTE pre-commit : PASS" in sortie.splitlines(), sortie
    assert "niche" in git(d, "log", "--format=%s").splitlines()
    atelier = d / ".git" / "atelier"
    t = (atelier / "porte-pre-commit-t.log").read_text(errors="replace")
    assert "temoin-exterieure-fin" in t and "temoin-imbriquee-fin" not in t, t
    s = (atelier / "porte-pre-commit-s.log").read_text(errors="replace")
    assert "s-exterieure-avant" in s and "s-exterieure-apres" in s, s
    assert "s-imbriquee" not in s and "\0" not in s, s
    # La porte imbriquee n'a pas ecrit de JSON pendant que l'exterieure tournait.
    assert "json-ecrit-par-l-imbriquee" not in s, s


def test_porte_imbriquee_ne_lit_pas_le_json_et_ne_le_reecrit_pas(
    racine, depot, git, compteur, env_porte, tmp_path
):
    # Porte exterieure `pre-push` (aucun cache a elle) dont l'etape commite ; le
    # hook declenche une porte pre-commit imbriquee alors qu'un PASS valide existe
    # pour cet arbre. commit-msg refuse toujours : HEAD ne bouge jamais.
    c = compteur()
    d = _depot_a_hooks(
        racine,
        depot,
        git,
        man(
            ["compte"],
            {"compte": c.commande, "n": "NICHE=1 git commit -q --allow-empty -m niche; true"},
            {"pre-push": ["n"]},
        ),
        commit_msg="#!/bin/sh\nexit 1\n",
    )

    def commit_direct():
        return subprocess.run(
            ["git", "commit", "--allow-empty", "-m", "c"],
            cwd=d,
            env=env_porte,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    # Temoin : hors imbrication, le hook ecrit puis lit ce PASS (saut au 2e passage).
    commit_direct()
    assert c.valeur() == 1
    second = commit_direct()
    assert c.valeur() == 1, second.stdout + second.stderr
    p = json_cache(d)
    contenu = json.loads(p.read_text())
    contenu["date"] = int(time.time()) - 60  # toujours valide, mais reconnaissable
    p.write_text(json.dumps(contenu))
    avant = p.read_bytes()

    rc, out, err = _lancer_borne(["bash", str(GATE), "--verdict", "pre-push"], d, env_porte)
    assert rc == 0, out + err
    assert c.valeur() == 2, "la porte imbriquee a saute sur le JSON de la porte pre-commit"
    assert p.read_bytes() == avant


# ------------------------------------------------------- [M4] Ctrl-C (SIGINT)


@pytest.mark.parametrize("cible", ["porte", "groupe"])
def test_sigint_pendant_une_etape_sans_trace_code_130_ni_pass_ni_temporaire(
    tmp_path, vert, env_porte, cible
):
    # Meme montage que le banc SIGTERM (PASS perime sur cet arbre, verdict devenu
    # rouge, passage interrompu apres un ✗). `porte` : `kill -INT <porte>` ;
    # `groupe` : ce que fait Ctrl-C au terminal (tout le groupe, etape comprise).
    marque = tmp_path / "en-cours"
    arme = tmp_path / "arme"
    d, _ = vert(
        fichiers={".gitignore": "drapeau\n"},
        commandes={
            "drapeau": "test -f drapeau",
            "dort": f"if [ -e '{arme}' ]; then : > '{marque}'; sleep 30; fi",
        },
        etapes=["drapeau", "dort"],
    )
    (d / "drapeau").write_text("")
    r = subprocess.run(
        ["bash", str(GATE), "--verdict", "pre-commit"],
        cwd=d,
        env=env_porte,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert r.returncode == 0, r.stdout
    p = json_cache(d)
    contenu = json.loads(p.read_text())
    contenu["date"] = int(time.time()) - 3600
    p.write_text(json.dumps(contenu))
    (d / "drapeau").unlink()
    arme.write_text("")
    proc = subprocess.Popen(
        ["bash", str(GATE), "--verdict", "pre-commit"],
        cwd=d,
        env=env_porte,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        _attendre(marque)
        if cible == "porte":
            proc.send_signal(signal.SIGINT)
        else:
            os.killpg(proc.pid, signal.SIGINT)
        _, err = proc.communicate(timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # `sleep` orphelin de l'etape
        except ProcessLookupError:
            pass
    assert "Traceback" not in err and "KeyboardInterrupt" not in err, err
    assert proc.returncode == 130, err
    assert not p.exists() or json.loads(p.read_text()).get("verdict") != "PASS"
    assert not list(Path(env_porte["TMPDIR"]).iterdir())
    assert not list((d / ".git" / "atelier").glob("*.tmp"))


# ------------------------------------- [N1] [A9] cle `empreinte_sans_index`
#
# Contrat N1 : `"empreinte_sans_index": true` au sommet du manifeste retire
# `index=` de l'empreinte pre-commit ; absente, `false` ou toute autre valeur
# (non booleenne comprise, sans erreur de manifeste) : index compris.

ABSENTE = object()
VALEURS_INACTIVES = [
    pytest.param(ABSENTE, id="absente"),
    pytest.param(False, id="false"),
    pytest.param("oui", id="chaine-oui"),
    pytest.param(1, id="entier-1"),
    pytest.param(None, id="null"),
]


def man_n1(etapes, commandes, cle=ABSENTE):
    m = man(etapes, commandes)
    if cle is not ABSENTE:
        m["empreinte_sans_index"] = cle
    return m


def _depot_a_hook(racine, depot, git, manifeste, fichiers=None):
    """Depot jetable dont le hook pre-commit est celui du modele."""
    f = {
        ".githooks/pre-commit": (racine / "modeles" / "githooks" / "pre-commit").read_text(),
        ".githooks/atelier-gate.sh": GATE.read_text(),
    }
    f.update(fichiers or {})
    d = depot(manifeste=manifeste, fichiers=f)
    for h in ("pre-commit", "atelier-gate.sh"):
        (d / ".githooks" / h).chmod(0o755)
    git(d, "add", "-A")
    git(d, "commit", "-q", "--no-verify", "-m", "hooks")
    git(d, "config", "core.hooksPath", ".githooks")
    return d


def _flux_a9(racine, depot, compteur, git, lancer_porte, env_porte, cle, forme):
    """Flux A9 : porte `--verdict pre-commit` sur un arbre non indexe (ce que fait
    le qa-runner), puis vrai commit de tout (`add -A` + commit, ou `commit -a`).
    Rend (compteur apres la porte, compteur apres le commit, sortie du commit)."""
    c = compteur()
    d = _depot_a_hook(
        racine, depot, git, man_n1(["compte"], {"compte": c.commande}, cle), {"suivi.txt": "a\n"}
    )
    (d / "suivi.txt").write_text("modifie\n")
    if forme == "add-A":
        (d / "neuf.txt").write_text("non suivi\n")
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert r.returncode == 0, r.stdout + r.stderr  # jamais exit 2 pour la cle
    assert r.stdout.splitlines()[-1] == "PORTE pre-commit : PASS", r.stdout
    apres_porte = c.valeur()
    if forme == "add-A":
        git(d, "add", "-A")
        args = ["commit", "-m", "tout"]
    else:
        args = ["commit", "-a", "-m", "tout"]
    commit = subprocess.run(
        ["git", *args],
        cwd=d,
        env=env_porte,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    sortie = commit.stdout + commit.stderr
    assert commit.returncode == 0, sortie
    assert git(d, "show", "HEAD:suivi.txt") == "modifie"
    return apres_porte, c.valeur(), sortie


@pytest.mark.parametrize("forme", ["add-A", "commit-a"])
def test_cle_vraie_flux_a9_le_hook_saute(
    racine, depot, compteur, git, lancer_porte, env_porte, forme
):
    apres_porte, apres_commit, sortie = _flux_a9(
        racine, depot, compteur, git, lancer_porte, env_porte, True, forme
    )
    assert apres_porte == 1
    assert apres_commit == 1, sortie
    assert SAUT.format(0).strip() in sortie


@pytest.mark.parametrize("cle", VALEURS_INACTIVES)
def test_cle_inactive_flux_a9_le_hook_relance_sans_erreur_de_manifeste(
    racine, depot, compteur, git, lancer_porte, env_porte, cle
):
    apres_porte, apres_commit, sortie = _flux_a9(
        racine, depot, compteur, git, lancer_porte, env_porte, cle, "add-A"
    )
    assert apres_porte == 1
    assert apres_commit == 2, sortie
    assert "deja verte" not in sortie
    assert "illisible" not in sortie


@pytest.mark.parametrize("cle", VALEURS_INACTIVES)
def test_cle_inactive_repro_a2_le_hook_refuse_le_commit(racine, depot, git, env_porte, cle):
    # Repro A2 (cf. test_commit_abandonne_puis_ajout_d_un_oubli...) sous chaque
    # valeur qui n'active pas l'option : l'index reste dans l'empreinte.
    d = _depot_a_hook(
        racine,
        depot,
        git,
        man_n1(["indexe"], {"indexe": "! git diff --cached | grep -q '^+.*BROKEN'"}, cle),
        {"f.txt": "base\n"},
    )
    avant = git(d, "rev-parse", "HEAD")
    (d / "f.txt").write_text("base\nBROKEN\n")
    (d / "g.txt").write_text("ok\n")
    git(d, "add", "g.txt")

    def commit(*args, **env):
        return subprocess.run(
            ["git", "commit", *args],
            cwd=d,
            env=dict(env_porte, **env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )

    abandon = commit(GIT_EDITOR="true")
    assert abandon.returncode != 0
    assert "PORTE pre-commit : PASS" in abandon.stdout + abandon.stderr
    git(d, "add", "f.txt")
    second = commit("-m", "ajout")
    sortie = second.stdout + second.stderr
    assert "deja verte" not in sortie
    assert "illisible" not in sortie
    assert second.returncode != 0, sortie
    assert git(d, "rev-parse", "HEAD") == avant


@pytest.mark.parametrize("bascule", ["switch-vers-main", "tete-detachee"])
def test_cle_vraie_ref_tient_toujours(lancer_porte, depot, compteur, git, bascule):
    c = compteur()
    d = depot(
        manifeste=man_n1(
            ["compte", "branche"],
            {
                "compte": c.commande,
                "branche": '[ "$(git symbolic-ref -q HEAD)" = refs/heads/feature ]',
            },
            True,
        )
    )
    git(d, "switch", "-q", "-c", "feature")
    passer(lancer_porte, d)
    assert c.valeur() == 1
    if bascule == "switch-vers-main":
        git(d, "switch", "-q", "main")
    else:
        git(d, "switch", "-q", "--detach")
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert "deja verte" not in r.stdout
    assert c.valeur() == 2
    assert r.returncode == 1, r.stdout


@pytest.mark.parametrize(
    "avant,apres",
    [(True, ABSENTE), (ABSENTE, True), (True, False), (False, True)],
    ids=["vraie-vers-absente", "absente-vers-vraie", "vraie-vers-false", "false-vers-vraie"],
)
def test_basculer_la_cle_invalide_le_cache(lancer_porte, depot, compteur, avant, apres):
    # Manifeste ignore par git : seul `manifeste=` (et la presence d'`index=`)
    # peut voir la bascule, pas `arbre=`.
    c = compteur()
    d = depot(
        manifeste=man_n1(["compte"], {"compte": c.commande}, avant),
        fichiers={".gitignore": ".claude/\n"},
    )
    passer(lancer_porte, d)
    assert c.valeur() == 1
    assert SAUT.format(0) in passer(lancer_porte, d).stdout  # temoin : le cache sert
    assert c.valeur() == 1
    (d / ".claude" / "project.json").write_text(
        json.dumps(man_n1(["compte"], {"compte": c.commande}, apres))
    )
    r = passer(lancer_porte, d)
    assert "deja verte" not in r.stdout
    assert c.valeur() == 2


def test_cle_vraie_index_seul_change_saute(lancer_porte, vert, git):
    # Miroir de test_ajout_a_l_index_sans_changer_l_arbre... : sous la cle, un
    # `git add` qui ne change pas l'arbre ne relance plus.
    d, c = vert(fichiers={"f.txt": "base\n"})
    m = json.loads((d / ".claude" / "project.json").read_text())
    m["empreinte_sans_index"] = True
    (d / ".claude" / "project.json").write_text(json.dumps(m))
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "cle")
    (d / "f.txt").write_text("base\nplus\n")
    passer(lancer_porte, d)
    assert c.valeur() == 1
    git(d, "add", "f.txt")
    r = passer(lancer_porte, d)
    assert SAUT.format(0) in r.stdout
    assert c.valeur() == 1


def test_json_porte_l_empreinte_sans_index_selon_le_contrat(lancer_porte, depot, git, env_porte):
    d = depot(
        manifeste=man_n1(["vrai"], {"vrai": "true"}, True),
        fichiers={"a.txt": "a\n", "b.txt": "b\n"},
    )
    (d / "a.txt").write_text("a indexe\n")
    git(d, "add", "a.txt")
    (d / "b.txt").write_text("b non indexe\n")
    passer(lancer_porte, d)
    contenu = json.loads(json_cache(d).read_text())
    assert contenu["empreinte"] == empreinte_contrat(d, env_porte, contenu["format"])


# ------------------------------------------- [P4] [A13] verrou : attente bornee et dite
#
# Contrat P4 : verrou pris -> ligne `atelier: porte <p> deja en cours (verrou
# <chemin>), attente…` sur stdout, attente bornee a ATELIER_VERROU_DELAI s (entier
# >= 0 ; invalide -> 600) ; au-dela, la porte tourne sans verrou ni cache et le dit.

ATTENTE = re.compile(r"^atelier: porte pre-commit deja en cours \(verrou .+\), attente…$")
SANS_CACHE = "atelier: verrou non obtenu apres 2 s, porte sans cache"


def test_etape_qui_commite_sous_env_nettoye_verdict_borne_et_dit(
    racine, depot, git, env_porte, tmp_path
):
    # Repro A13 : `env -i` perd ATELIER_PORTE_EN_COURS ; le hook imbrique se croit
    # exterieur et attend le verrou que tient la porte exterieure, qui attend son
    # etape. Rouge = la session depasse 30 s (interblocage). TMPDIR est transmis
    # pour que la porte imbriquee n'ecrive pas dans le /tmp de la machine.
    sortie_imbr = tmp_path / "imbriquee.out"
    erreur_imbr = tmp_path / "imbriquee.err"
    etape = (
        '[ -n "${NICHE:-}" ] || { env -i PATH="$PATH" HOME="$HOME" TMPDIR="$TMPDIR" '
        "ATELIER_VERROU_DELAI=2 NICHE=1 GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t "
        "GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t "
        f"git commit -q --allow-empty -m niche >'{sortie_imbr}' 2>'{erreur_imbr}' || exit 1; "
        "if [ -e .git/atelier/porte-pre-commit.json ]; then "
        f"echo json-ecrit >>'{erreur_imbr}'; fi; }}"
    )
    d = _depot_a_hooks(racine, depot, git, man(["c"], {"c": etape}))
    (d / "suivi.txt").write_text("modifie\n")
    git(d, "add", "suivi.txt")
    debut = time.monotonic()
    _, out, err = _lancer_borne(["git", "commit", "-m", "externe"], d, env_porte, delai=30)
    duree = time.monotonic() - debut
    assert "PORTE pre-commit : PASS" in (out + err).splitlines(), out + err
    assert "niche" in git(d, "log", "--format=%s").splitlines()
    # git renvoie la sortie d'un hook sur stderr : les deux flux de l'imbriquee.
    imbr = (sortie_imbr.read_text() + erreur_imbr.read_text()).splitlines()
    assert any(ATTENTE.match(ligne) for ligne in imbr), imbr
    assert SANS_CACHE in imbr, imbr
    # Sans cache : la porte imbriquee n'a pas ecrit de JSON pendant l'exterieure.
    assert "json-ecrit" not in imbr, imbr
    assert duree >= 2, f"verdict en {duree:.1f} s : l'attente de 2 s n'a pas eu lieu"


@pytest.mark.parametrize("delai", ["abc", "-1", "", "1.5", " 3"])
def test_delai_de_verrou_invalide_porte_libre_n_attend_pas_et_garde_son_cache(
    lancer_porte, vert, delai
):
    # Valeur invalide -> 600 retenu : sans concurrent, aucune attente, aucune
    # erreur, et le cache marche (ni « sans cache », ni verrou abandonne).
    d, c = vert()
    debut = time.monotonic()
    r = passer(lancer_porte, d, env={"ATELIER_VERROU_DELAI": delai})
    assert time.monotonic() - debut < 20
    assert r.stdout.splitlines()[-1] == "PORTE pre-commit : PASS", r.stdout
    assert "verrou" not in r.stdout + r.stderr, r.stdout + r.stderr
    r2 = passer(lancer_porte, d, env={"ATELIER_VERROU_DELAI": delai})
    assert r2.stdout == SAUT.format(0), r2.stdout + r2.stderr
    assert c.valeur() == 1


@pytest.mark.parametrize("delai", [None, "abc", "-1"], ids=["defaut", "abc", "moins-1"])
def test_deux_portes_concurrentes_la_seconde_dit_qu_elle_attend_puis_aboutit(
    tmp_path, vert, env_porte, delai
):
    # A tient le verrou ~1,5 s ; B, lancee pendant ce temps, ecrit la ligne
    # d'attente sur stdout puis lit le PASS de A (une seule execution). Delai
    # invalide : 600 retenu, donc B attend comme par defaut (un 0 la ferait
    # tourner aussitot sans cache, et l'etape deux fois).
    marque = tmp_path / "a-demarre"
    d, c = vert(
        commandes={"tient": f"if [ \"$ROLE\" = A ]; then : > '{marque}'; sleep 1.5; fi"},
        etapes=["compte", "tient"],
    )

    def porte(role):
        env = dict(env_porte, ROLE=role)
        env.pop("ATELIER_VERROU_DELAI", None)
        if delai is not None:
            env["ATELIER_VERROU_DELAI"] = delai
        return subprocess.Popen(
            ["bash", str(GATE), "--verdict", "pre-commit"],
            cwd=d,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )

    a = porte("A")
    b = None
    try:
        _attendre(marque)
        b = porte("B")
        sb, eb = b.communicate(timeout=30)
        sa, _ = a.communicate(timeout=30)
    finally:
        for p in (a, b):
            if p is not None:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.wait()
    assert a.returncode == 0 and b.returncode == 0, sa + sb + eb
    assert sa.splitlines()[-1] == "PORTE pre-commit : PASS"
    lignes = sb.splitlines()
    assert len(lignes) == 2 and ATTENTE.match(lignes[0]), sb + eb
    assert lignes[1] + "\n" == SAUT.format(0), sb
    assert c.valeur() == 1


# ----------------------------------------- [P1] [A15] Ctrl-C au demarrage de la porte
#
# Contrat P1 : python lance avec `-S`, gestionnaire en premiere instruction.
# Residu accepte : un SIGINT pendant l'import du module de signaux, ou avant la
# premiere instruction (`<stdin>`, ligne 0), code 130 juste. Amendement F6 : pendant
# l'initialisation de l'interpreteur, avant le heredoc, aussi `Fatal Python error`
# rc=1 ou une trace sans `<stdin>` (`_residu_initialisation`). Jamais PASS ni JSON.

INSTANTS_P1 = [round(i * 0.08 / 14, 4) for i in range(15)]  # 0 a 80 ms


def _sans_signaux_herites():
    # Comme un terminal : SIGINT par defaut, quoi qu'herite le lanceur des bancs.
    for s in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
        signal.signal(s, signal.SIG_DFL)


def _lignes_import_signal_des_heredocs():
    """Numeros de ligne (1 = premiere ligne du heredoc) ou CHAQUE programme python
    de la porte importe `signal` (et rien d'autre que `sys`) : une trace dont la
    derniere ligne `<stdin>` en est une tombe pendant `import signal`."""
    corps, en_cours = [], None
    for ligne in GATE.read_text().splitlines():
        if en_cours is None and ligne.rstrip().endswith("<<'PY'"):
            en_cours = []
        elif en_cours is not None and ligne == "PY":
            corps.append(en_cours)
            en_cours = None
        elif en_cours is not None:
            en_cours.append(ligne)
    imp = re.compile(r"^import\s+_?signal\s*(,\s*sys\s*)?$|^import\s+sys\s*,\s*_?signal\s*$")
    assert corps
    return {
        n
        for n in range(1, max(len(c) for c in corps) + 1)
        if all(n <= len(c) and imp.match(c[n - 1].strip()) for c in corps)
    }


def _residu_initialisation(rc, sortie):
    """Les deux seules formes de l'amendement F6, signal pendant l'initialisation de
    l'interpreteur : aucune ligne du heredoc n'a tourne, donc pas de `<stdin>`."""
    if 'File "<stdin>"' in sortie:
        return False
    if rc == 1:
        return re.match(r"Fatal Python error: init_", sortie) is not None
    return rc in (130, -signal.SIGINT) and "KeyboardInterrupt" in sortie


def test_sigint_au_groupe_au_demarrage_ni_code_1_ni_trace_hors_residu_accepte(vert, env_porte):
    d, _ = vert(commandes={"dort": "sleep 5"}, etapes=["dort"])
    # Residu accepte (decision P1) : l'import du module de signaux, et la ligne 0
    # (instruction d'entree du module, signal pendant l'initialisation).
    tolerees = _lignes_import_signal_des_heredocs() | {0}
    issues = []
    for instant in INSTANTS_P1:
        p = subprocess.Popen(
            ["bash", str(GATE), "--verdict", "pre-commit"],
            cwd=d,
            env=env_porte,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
            # Aucun fil dans pytest a cet endroit : preexec_fn est sur.
            preexec_fn=_sans_signaux_herites,  # noqa: PLW1509
        )
        try:
            time.sleep(instant)
            os.killpg(p.pid, signal.SIGINT)
            sortie, _ = p.communicate(timeout=10)
        finally:
            try:
                os.killpg(p.pid, signal.SIGKILL)  # `sleep` de l'etape, s'il a survecu
            except ProcessLookupError:
                pass
            p.wait()
        issues.append((instant, p.returncode, sortie, json_cache(d).exists()))
    fautes = []
    for instant, rc, sortie, json_ecrit in issues:
        a = f"{instant * 1000:.1f} ms, rc={rc}"
        residu = _residu_initialisation(rc, sortie)
        # Residu accepte (decision H5) : un SIGINT absorbe par bash pendant un `$(...)`
        # du demarrage, ou avale avant le gestionnaire. La porte va au bout, verdict
        # vrai, rc=0, JSON ecrit : l'interruption est perdue. Seul ce PASS-la passe ;
        # un PASS avec un autre code reste une faute. L'interdiction du PASS pour un
        # signal recu par python est gardee par les bancs deterministes de F6.
        pass_residu = rc == 0 and "PORTE pre-commit : PASS" in sortie
        if pass_residu:
            continue
        if rc not in (130, -signal.SIGINT) and not residu:  # 1 = le code d'un FAIL
            fautes.append(f"{a} : code attendu 130\n{sortie}")
        if "PORTE pre-commit : PASS" in sortie:
            fautes.append(f"{a} : PASS avec rc != 0\n{sortie}")
        if json_ecrit:
            fautes.append(f"{a} : JSON ecrit\n{sortie}")
        if ("Traceback" in sortie or "KeyboardInterrupt" in sortie) and not residu:
            stdin = re.findall(r'File "<stdin>", line (\d+)', sortie)
            if not (stdin and int(stdin[-1]) in tolerees):
                fautes.append(f"{a} : trace hors du residu accepte\n{sortie}")
    assert not fautes, f"{len(fautes)}/{len(issues)} instants :\n" + "\n".join(fautes)
    assert not list(Path(env_porte["TMPDIR"]).iterdir())


# ------------------------------------- [P2] [A16] signal ignore a l'entree, reste ignore
#
# Contrat P2 : la porte ne pose pas de gestionnaire sur SIGINT, SIGTERM ni SIGHUP
# s'il est ignore a l'entree (job `&` d'un script non interactif, `nohup`).


def _ignorer(sig):
    def pre():
        _sans_signaux_herites()
        signal.signal(sig, signal.SIG_IGN)

    return pre


@pytest.mark.parametrize(
    "lanceur, sig, cible",
    [
        pytest.param("preexec", signal.SIGINT, "groupe", id="INT-preexec-groupe"),
        pytest.param("preexec", signal.SIGINT, "porte", id="INT-preexec-porte"),
        pytest.param("trap", signal.SIGINT, "groupe", id="INT-trap-bash-groupe"),
        pytest.param("nohup", signal.SIGHUP, "groupe", id="HUP-nohup-groupe"),
        pytest.param("preexec", signal.SIGHUP, "porte", id="HUP-preexec-porte"),
        pytest.param("preexec", signal.SIGTERM, "groupe", id="TERM-preexec-groupe"),
    ],
)
def test_signal_ignore_a_l_entree_la_porte_continue_et_rend_son_verdict(
    tmp_path, vert, env_porte, lanceur, sig, cible
):
    marque = tmp_path / "en-cours"
    d, c = vert(
        commandes={"dort": f": > '{marque}'; sleep 1"},
        etapes=["compte", "dort"],
    )
    porte = ["bash", str(GATE), "--verdict", "pre-commit"]
    if lanceur == "trap":
        args, pre = ["bash", "-c", 'trap "" INT; exec "$@"', "bash", *porte], _sans_signaux_herites
    elif lanceur == "nohup":
        # stdout n'est pas un terminal : nohup n'ecrit pas de nohup.out.
        args, pre = ["nohup", *porte], _sans_signaux_herites
    else:
        args, pre = porte, _ignorer(sig)
    p = subprocess.Popen(
        args,
        cwd=d,
        env=env_porte,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
        preexec_fn=pre,  # noqa: PLW1509 (aucun fil ici)
    )
    try:
        _attendre(marque)
        if cible == "groupe":
            os.killpg(p.pid, sig)
        else:
            os.kill(p.pid, sig)
        out, err = p.communicate(timeout=30)
    finally:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.wait()
    assert p.returncode == 0, f"rc={p.returncode}\n{out}{err}"
    assert out.splitlines()[-1] == "PORTE pre-commit : PASS", out + err
    assert "Traceback" not in err, err
    assert json.loads(json_cache(d).read_text())["verdict"] == "PASS"
    assert c.valeur() == 1


# ------------------------------------ [F6] un signal recu ne finit jamais en PASS rc=0
#
# Rien de ces bancs n'attend un delai : le signal part soit de la porte elle-meme, a
# un point choisi (copie du gabarit, seul moyen d'atteindre un `__del__` ou le milieu
# de `mkdtemp` : le gabarit n'a pas de point d'entree, voir Dettes du registre), soit
# du banc, une fois qu'une marque prouve que le processus cible est en place. Les
# delais de `communicate` sont des plafonds, pas des hypotheses.

SIGNAUX = [
    pytest.param(signal.SIGINT, id="INT"),
    pytest.param(signal.SIGTERM, id="TERM"),
    pytest.param(signal.SIGHUP, id="HUP"),
]

# `__del__` : le SystemExit du gestionnaire y est avale par l'interpreteur. `time.sleep`
# garantit que le gestionnaire tourne dedans, pas au retour.
AVALE = """\
import os as _os, time as _t
class _Avale:
    def __del__(self):
        _os.kill(_os.getpid(), {sig})
        _t.sleep(0.05)
_Avale()
"""

# lieu -> (ancre, indentation) : le code entre juste avant l'ancre.
LIEUX_AVALES = {
    "lecteur": ("    lignes=[]\n", 4),
    "avant-etapes": ("echecs = 0\npris = set()\n", 0),
    "avant-cache": ("    if avant and not SANS_CACHE and invalidable", 4),
    "avant-verdict": ("if CACHE:\n    if (echecs or absentes)", 0),
}


def _copie_de_la_porte(tmp_path, ancre, remplacement):
    texte = GATE.read_text()
    assert texte.count(ancre) == 1, f"ancre perdue dans le gabarit : {ancre!r}"
    copie = tmp_path / "porte-injectee.sh"
    copie.write_text(texte.replace(ancre, remplacement))
    return copie


def _avale_a(tmp_path, lieu, sig):
    ancre, marge = LIEUX_AVALES[lieu]
    code = textwrap.indent(AVALE.format(sig=int(sig)), " " * marge)
    return _copie_de_la_porte(tmp_path, ancre, code + ancre)


# [G1] derniers lieux avant de rendre la main : le code entre juste apres l'ancre, donc
# avant la relecture de `_recu`. L'ancre ne porte pas cette relecture : sans elle, le
# banc rougit sur le verdict, pas sur « ancre perdue ».
AVANT_DE_RENDRE = {
    "deja-verte": ("        if n is not None:\n", 12),
    "fin-du-lecteur": ('    print("\\n".join(lignes))\n', 4),
}


def _avale_avant_de_rendre(tmp_path, lieu, sig):
    ancre, marge = AVANT_DE_RENDRE[lieu]
    code = textwrap.indent(AVALE.format(sig=int(sig)), " " * marge)
    return _copie_de_la_porte(tmp_path, ancre, ancre + code)


def _lancer_sans_signaux_herites(porte, d, env, *args, pre=_sans_signaux_herites):
    return subprocess.run(
        ["bash", str(porte), *args],
        check=False,
        cwd=d,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        preexec_fn=pre,
    )


def _interrompue(r, d, sig, env_porte):
    """M4 : 128+n, aucun PASS ni au terminal ni au JSON, aucune trace, aucun temporaire."""
    sortie = r.stdout + r.stderr
    assert r.returncode == 128 + sig, sortie
    assert "PASS" not in sortie, sortie
    assert "Traceback" not in sortie and "Exception ignored" not in sortie, sortie
    assert not json_cache(d).exists()
    assert not list(Path(env_porte["TMPDIR"]).iterdir())


@pytest.mark.parametrize("sig", SIGNAUX)
@pytest.mark.parametrize("lieu", list(LIEUX_AVALES))
def test_signal_avale_dans_un_del_jamais_de_pass(tmp_path, vert, env_porte, lieu, sig):
    d, _ = vert()
    copie = _avale_a(tmp_path, lieu, sig)
    r = _lancer_sans_signaux_herites(copie, d, env_porte, "--verdict", "pre-commit")
    _interrompue(r, d, sig, env_porte)


@pytest.mark.parametrize("sig", SIGNAUX)
def test_signal_avale_par_le_lecteur_en_mode_classique(tmp_path, vert, env_porte, sig):
    d, c = vert()
    copie = _avale_a(tmp_path, "lecteur", sig)
    r = _lancer_sans_signaux_herites(copie, d, env_porte, "pre-commit")
    _interrompue(r, d, sig, env_porte)
    assert c.valeur() == 0


@pytest.mark.parametrize("sig", SIGNAUX)
def test_signal_avale_avant_la_sortie_deja_verte_jamais_de_pass(
    tmp_path, lancer_porte, vert, env_porte, sig
):
    # [G1] le `__del__` ne tourne que si le cache est valide : le signal ne part que
    # sur ce chemin, et sans lui la porte rendrait `PASS (deja verte...)`.
    d, _ = vert()
    passer(lancer_porte, d)
    copie = _avale_avant_de_rendre(tmp_path, "deja-verte", sig)
    r = _lancer_sans_signaux_herites(copie, d, env_porte, "--verdict", "pre-commit")
    sortie = r.stdout + r.stderr
    assert r.returncode == 128 + sig, sortie
    assert "PASS" not in sortie, sortie
    assert "Traceback" not in sortie and "Exception ignored" not in sortie, sortie


@pytest.mark.parametrize("sig", SIGNAUX)
@pytest.mark.parametrize("mode", [["--verdict"], []], ids=["verdict", "classique"])
def test_signal_avale_a_la_fin_du_lecteur_jamais_de_pass(tmp_path, vert, env_porte, mode, sig):
    # [G1] apres le `print` : les etapes sont deja rendues, seul le code de sortie arrete
    # la porte.
    d, c = vert()
    copie = _avale_avant_de_rendre(tmp_path, "fin-du-lecteur", sig)
    r = _lancer_sans_signaux_herites(copie, d, env_porte, *mode, "pre-commit")
    _interrompue(r, d, sig, env_porte)
    assert c.valeur() == 0


@pytest.mark.parametrize("lieu", list(AVANT_DE_RENDRE))
def test_signal_ignore_a_l_entree_avant_de_rendre_verdict_normal(
    tmp_path, lancer_porte, vert, env_porte, lieu
):
    # [P2] sur les memes lieux : la relecture ne doit pas prendre un signal ignore.
    d, _ = vert()
    if lieu == "deja-verte":
        passer(lancer_porte, d)
    copie = _avale_avant_de_rendre(tmp_path, lieu, signal.SIGINT)
    r = _lancer_sans_signaux_herites(
        copie, d, env_porte, "--verdict", "pre-commit", pre=_ignorer(signal.SIGINT)
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "PORTE pre-commit : PASS" in r.stdout.splitlines()[-1]


@pytest.mark.parametrize("lieu", ["lecteur", "avant-etapes", "avant-verdict"])
def test_signal_ignore_a_l_entree_et_envoye_dans_un_del_verdict_normal(
    tmp_path, vert, env_porte, lieu
):
    # [P2] le drapeau n'existe que pour un signal que la porte a pris en charge.
    d, c = vert()
    copie = _avale_a(tmp_path, lieu, signal.SIGINT)
    r = _lancer_sans_signaux_herites(
        copie, d, env_porte, "--verdict", "pre-commit", pre=_ignorer(signal.SIGINT)
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.splitlines()[-1] == "PORTE pre-commit : PASS"
    assert c.valeur() == 1
    assert json.loads(json_cache(d).read_text())["verdict"] == "PASS"


# Le signal tombe la ou une sortie immediate perdait le nom du temporaire, sautait son
# retrait ou laissait un PASS deja ecrit.
TUE = "os.kill(os.getpid(), {sig})"
FENETRES = {
    "fin-de-mkdtemp": (
        'tmp = tempfile.mkdtemp(prefix="atelier-index-")',
        "tmp = (lambda t: (" + TUE + ', t)[1])(tempfile.mkdtemp(prefix="atelier-index-"))',
    ),
    "avant-rmtree": (
        "if tmp:\n            shutil.rmtree(tmp, ignore_errors=True)",
        "if tmp:\n            " + TUE + "\n            shutil.rmtree(tmp, ignore_errors=True)",
    ),
    "apres-ecriture-du-json": (
        "        ecrire_cache(avant)\n",
        "        ecrire_cache(avant)\n        " + TUE + "\n",
    ),
}


@pytest.mark.parametrize("sig", SIGNAUX)
@pytest.mark.parametrize("fenetre", list(FENETRES))
def test_signal_dans_une_fenetre_de_temporaire_rien_ne_reste(
    tmp_path, vert, env_porte, fenetre, sig
):
    ancre, remplacement = FENETRES[fenetre]
    d, _ = vert()
    copie = _copie_de_la_porte(tmp_path, ancre, remplacement.format(sig=int(sig)))
    r = _lancer_sans_signaux_herites(copie, d, env_porte, "--verdict", "pre-commit")
    _interrompue(r, d, sig, env_porte)


@pytest.mark.parametrize("sig", SIGNAUX)
def test_signal_pendant_l_empreinte_aucun_index_temporaire(tmp_path, vert, env_porte, sig):
    # Sans copie : la porte reelle, tenue dans l'empreinte par un `node -v` qui dort.
    marque = tmp_path / "en-cours"
    b = tmp_path / "bin-lent"
    b.mkdir()
    node = b / "node"
    node.write_text(f"#!/bin/sh\n: > '{marque}'\nsleep 60\n")
    node.chmod(0o755)
    d, c = vert()
    p = subprocess.Popen(
        ["bash", str(GATE), "--verdict", "pre-commit"],
        cwd=d,
        env=dict(env_porte, PATH=str(b) + os.pathsep + env_porte["PATH"]),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
        preexec_fn=_sans_signaux_herites,  # noqa: PLW1509
    )
    try:
        _attendre(marque)
        p.send_signal(sig)
        sortie, erreur = p.communicate(timeout=30)
    finally:
        _tuer_le_groupe(p)
    _interrompue(
        subprocess.CompletedProcess(p.args, p.returncode, sortie, erreur), d, sig, env_porte
    )
    assert c.valeur() == 0


def _tuer_le_groupe(p):
    try:
        os.killpg(p.pid, signal.SIGKILL)  # ce qui aurait survecu de l'etape
    except ProcessLookupError:
        pass
    p.wait()


@pytest.mark.parametrize(
    "args", [["--verdict", "pre-commit"], ["pre-commit"]], ids=["verdict", "classique"]
)
@pytest.mark.parametrize("sig", SIGNAUX)
def test_lecteur_tue_par_un_signal_sans_gestionnaire_128_plus_n(
    tmp_path, vert, env_porte, sig, args
):
    # Le lecteur seul meurt du signal, bash ne recoit rien : un `python3` factice,
    # mort avant tout gestionnaire, sur la porte reelle.
    b = tmp_path / "bin-lecteur"
    b.mkdir()
    faux = b / "python3"
    faux.write_text(f"#!/bin/sh\nkill -{int(sig)} $$\n")
    faux.chmod(0o755)
    d, c = vert()
    env = dict(env_porte, PATH=str(b) + os.pathsep + env_porte["PATH"])
    r = _lancer_sans_signaux_herites(GATE, d, env, *args)
    _interrompue(r, d, sig, env_porte)
    assert "illisible" not in r.stderr
    assert c.valeur() == 0


@pytest.mark.parametrize(
    "args", [["--verdict", "pre-commit"], ["pre-commit"]], ids=["verdict", "classique"]
)
@pytest.mark.parametrize("sig", SIGNAUX)
def test_lecteur_seul_recoit_le_signal_son_gestionnaire_rend_128_plus_n(
    tmp_path, vert, env_porte, sig, args
):
    # Meme issue, le gestionnaire du lecteur en place : `sys.exit` le fait sortir en 128+n.
    ancre = "    lignes=[]\n"
    code = f"    import os as _os\n    _os.kill(_os.getpid(), {int(sig)})\n"
    d, c = vert()
    copie = _copie_de_la_porte(tmp_path, ancre, code + ancre)
    r = _lancer_sans_signaux_herites(copie, d, env_porte, *args)
    _interrompue(r, d, sig, env_porte)
    assert "illisible" not in r.stderr
    assert c.valeur() == 0


def _attrape(sig, marque):
    """Etape qui attrape `sig`, le dit par sa marque une fois le gestionnaire pose,
    et sort en 0 au signal. `signal.pause` : aucun delai a tenir."""
    return (
        "python3 -c 'import pathlib, signal, sys; "
        f"signal.signal({int(sig)}, lambda *_: sys.exit(0)); "
        f'pathlib.Path("{marque}").touch(); signal.pause()\''
    )


def _porte_classique_interrompue(
    d, env_porte, marque, envoyer, pre=_sans_signaux_herites, avant_fin=None
):
    p = subprocess.Popen(
        ["bash", str(GATE), "pre-commit"],
        cwd=d,
        env=env_porte,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
        preexec_fn=pre,  # noqa: PLW1509
    )
    try:
        _attendre(marque)
        envoyer(p)
        if avant_fin:
            avant_fin()
        sortie, _ = p.communicate(timeout=30)
    finally:
        _tuer_le_groupe(p)
    return p.returncode, sortie


def test_mode_classique_etape_qui_attrape_sigint_et_sort_en_0_code_130(tmp_path, vert, env_porte):
    marque = tmp_path / "en-cours"
    d, c = vert(
        commandes={"attrape": _attrape(signal.SIGINT, marque)}, etapes=["attrape", "compte"]
    )
    rc, sortie = _porte_classique_interrompue(
        d, env_porte, marque, lambda p: os.killpg(p.pid, signal.SIGINT)
    )
    assert rc == 130, sortie
    assert "PASS" not in sortie, sortie
    assert c.valeur() == 0


@pytest.mark.parametrize(
    "sig", [pytest.param(signal.SIGTERM, id="TERM"), pytest.param(signal.SIGHUP, id="HUP")]
)
def test_mode_classique_etape_qui_attrape_et_sort_en_0_jamais_de_pass(
    tmp_path, vert, env_porte, sig
):
    # bash meurt du signal : -n vu d'ici, 128+n vu d'un shell parent.
    marque = tmp_path / "en-cours"
    d, c = vert(commandes={"attrape": _attrape(sig, marque)}, etapes=["attrape", "compte"])
    rc, sortie = _porte_classique_interrompue(d, env_porte, marque, lambda p: os.killpg(p.pid, sig))
    assert rc in (128 + sig, -sig), sortie
    assert "PASS" not in sortie, sortie
    assert c.valeur() == 0


def test_mode_classique_sigint_ignore_a_l_entree_verdict_normal(tmp_path, vert, env_porte):
    # [P2] meme etape : la porte ignorait le signal, elle rend son verdict.
    marque = tmp_path / "en-cours"
    d, c = vert(
        commandes={"attrape": _attrape(signal.SIGINT, marque)}, etapes=["attrape", "compte"]
    )
    rc, sortie = _porte_classique_interrompue(
        d, env_porte, marque, lambda p: os.killpg(p.pid, signal.SIGINT), pre=_ignorer(signal.SIGINT)
    )
    assert rc == 0, sortie
    assert sortie.splitlines()[-1] == "PORTE pre-commit : PASS"
    assert c.valeur() == 1


def test_mode_classique_sigint_a_la_porte_seule_code_130(tmp_path, vert, env_porte):
    # L'etape ne recoit rien et finit en 0, liberee apres le signal : `kill` a rendu,
    # le signal est deja pendant sur bash.
    marque = tmp_path / "en-cours"
    libre = tmp_path / "libre"
    d, c = vert(
        commandes={"tient": f": > '{marque}'; while [ ! -e '{libre}' ]; do sleep 0.02; done"},
        etapes=["tient", "compte"],
    )
    rc, sortie = _porte_classique_interrompue(
        d, env_porte, marque, lambda p: p.send_signal(signal.SIGINT), avant_fin=libre.touch
    )
    assert rc == 130, sortie
    assert "PASS" not in sortie, sortie
    assert c.valeur() == 0
