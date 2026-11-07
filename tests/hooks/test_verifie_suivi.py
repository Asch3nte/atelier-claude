"""Caracterisation de hooks/verifie_suivi.py (Stop).

Contrat : dans un projet de l'atelier (depot git + .claude/project.json + fichier
de suivi), rappelle quand du code a bouge sans le suivi, et quand des entrees
rayees trainent dans le fichier actif. Affichage seul (systemMessage), jamais de
decision ; invariant du manifeste : ne plante jamais de facon bloquante.
"""

import json
import os
import subprocess
import sys

import pytest

FIN_CODE = (
    "Si un chantier a avance, change d'etat ou s'est termine, "
    "le suivi doit le refleter (agent scribe)."
)


@pytest.fixture
def suivi(racine):
    script = racine / "hooks" / "verifie_suivi.py"

    def _suivi(cwd, entree=b"{}"):
        r = subprocess.run(
            [sys.executable, str(script)], check=False, input=entree, capture_output=True, cwd=cwd
        )
        assert r.returncode == 0
        assert r.stderr == b""
        sortie = r.stdout.decode()
        if not sortie:
            return None
        message = json.loads(sortie)
        assert set(message) == {"systemMessage"}
        return message["systemMessage"]

    return _suivi


@pytest.fixture
def projet(depot):
    def _projet(fichiers=None):
        f = {"RESTE_A_FAIRE.md": "# Suivi\n- a faire\n", "src/a.py": "a\n", "src/b.py": "b\n"}
        f.update(fichiers or {})
        return depot(f, manifeste={"nom": "x"})

    return _projet


def test_hors_depot_git(suivi, tmp_path):
    assert suivi(tmp_path) is None


def test_depot_sans_manifeste(suivi, depot, ecrit):
    d = depot({"RESTE_A_FAIRE.md": "x\n", "a.py": "a\n"})
    ecrit(d, {"a.py": "modifie\n"})
    assert suivi(d) is None


def test_sans_fichier_de_suivi(suivi, depot, ecrit):
    d = depot({"a.py": "a\n"}, manifeste={})
    ecrit(d, {"a.py": "modifie\n"})
    assert suivi(d) is None


def test_depot_propre(suivi, projet):
    assert suivi(projet()) is None


def test_code_modifie_sans_suivi(suivi, projet, ecrit):
    d = projet()
    ecrit(d, {"src/a.py": "modifie\n"})
    assert suivi(d) == (
        "atelier — 1 fichier(s) de code modifie(s) sans mise a jour de RESTE_A_FAIRE.md : "
        "src/a.py. " + FIN_CODE
    )


def test_apercu_limite_a_trois(suivi, projet, ecrit):
    d = projet()
    ecrit(d, {f"{n}.py": "x\n" for n in "cdefg"})
    message = suivi(d)
    assert message.startswith("atelier — 5 fichier(s) de code modifie(s) sans mise a jour de ")
    assert ": c.py, d.py, e.py (+2). " in message


def test_code_et_suivi_modifies(suivi, projet, ecrit):
    d = projet()
    ecrit(d, {"src/a.py": "m\n", "RESTE_A_FAIRE.md": "# Suivi\n- en cours\n"})
    assert suivi(d) is None


@pytest.mark.parametrize(
    "chemin",
    ["notes.md", "docs/a.py", ".github/w.yml", ".claude/x.json", ".githooks/h", "uv.lock", "x.log"],
)
def test_changements_ignores(suivi, projet, ecrit, chemin):
    d = projet()
    ecrit(d, {chemin: "x\n"})
    assert suivi(d) is None


def test_renommage_compte_la_destination(suivi, projet, git):
    d = projet()
    git(d, "mv", "src/a.py", "src/z.py")
    assert ": src/z.py. " in suivi(d)


def test_entrees_rayees_meme_depot_propre(suivi, projet):
    d = projet({"RESTE_A_FAIRE.md": "- ~~fait~~\n- ~~fait aussi~~\n  - ~~indente~~\n* ~~x~~\n"})
    assert suivi(d) == (
        "atelier — 2 entree(s) rayee(s) encore dans RESTE_A_FAIRE.md : "
        "elles vont dans RESTE_A_FAIRE.archive.md, par ajout seul (agent scribe)."
    )


def test_code_puis_rayees(suivi, projet, ecrit):
    d = projet({"RESTE_A_FAIRE.md": "- ~~fait~~\n"})
    ecrit(d, {"src/a.py": "m\n"})
    message = suivi(d)
    assert message.startswith("atelier — 1 fichier(s) de code modifie(s)")
    assert message.endswith(
        FIN_CODE + " 1 entree(s) rayee(s) encore dans RESTE_A_FAIRE.md : elles vont dans "
        "RESTE_A_FAIRE.archive.md, par ajout seul (agent scribe)."
    )


def test_ordre_des_fichiers_de_suivi(suivi, depot, ecrit):
    d = depot({"TODO.md": "x\n", "ROADMAP.md": "y\n", "a.py": "a\n"}, manifeste={})
    ecrit(d, {"a.py": "m\n"})
    assert "sans mise a jour de TODO.md : a.py." in suivi(d)


def test_depuis_un_sous_repertoire(suivi, projet, ecrit):
    d = projet()
    ecrit(d, {"src/a.py": "m\n"})
    assert ": src/a.py. " in suivi(d / "src")


def test_suivi_non_utf8_n_eteint_pas_le_rappel(suivi, projet, ecrit):
    # [F3] le montage `suivi` exige aussi rc 0 et stderr vide : non bloquant.
    d = projet({"RESTE_A_FAIRE.md": b"- \xff\xfe a faire\n"})
    ecrit(d, {"src/a.py": "m\n"})
    assert ": src/a.py. " in suivi(d)


def test_suivi_non_utf8_compte_toujours_les_rayees(suivi, projet, ecrit):
    d = projet({"RESTE_A_FAIRE.md": b"- \xff\xfe ~~x~~\n- ~~y~~\n- a faire\n"})
    ecrit(d, {"src/a.py": "m\n"})
    message = suivi(d)
    assert "2 entree(s) rayee(s) encore dans RESTE_A_FAIRE.md" in message
    assert ": src/a.py. " in message


def test_suivi_non_utf8_arbre_propre_rayee_seule(suivi, projet):
    d = projet({"RESTE_A_FAIRE.md": b"- \xff ~~x~~\n"})
    assert "1 entree(s) rayee(s) encore dans RESTE_A_FAIRE.md" in suivi(d)


NOM_NON_UTF8 = os.fsdecode(b"src/\xff.py")


@pytest.mark.parametrize("etat", ["nouveau", "modifie"])
def test_nom_non_utf8_n_eteint_pas_le_rappel(suivi, projet, ecrit, git, etat):
    # [G5] core.quotePath=false : git rend l'octet tel quel. Le montage `suivi` exige
    # aussi rc 0 et stderr vide.
    d = projet({NOM_NON_UTF8: "x\n"} if etat == "modifie" else None)
    git(d, "config", "core.quotePath", "false")
    ecrit(d, {NOM_NON_UTF8: "m\n"})
    message = suivi(d)
    assert message is not None
    assert "1 fichier(s) de code modifie(s) sans mise a jour de RESTE_A_FAIRE.md" in message


def test_nom_non_utf8_n_eteint_pas_les_rayees(suivi, projet, ecrit, git):
    d = projet({"RESTE_A_FAIRE.md": "- ~~x~~\n"})
    git(d, "config", "core.quotePath", "false")
    ecrit(d, {NOM_NON_UTF8: "m\n"})
    message = suivi(d)
    assert message is not None
    assert "1 entree(s) rayee(s) encore dans RESTE_A_FAIRE.md" in message


@pytest.mark.parametrize(
    "entree", [b"", b"{", b"null", b"[1, 2]", b"\xff\xfe", b'{"stop_hook_active": "oui"}']
)
def test_jamais_bloquant_quelle_que_soit_l_entree(suivi, projet, ecrit, entree):
    # L'entree n'influe pas : le rappel sort quand meme.
    d = projet()
    ecrit(d, {"src/a.py": "m\n"})
    assert ": src/a.py. " in suivi(d, entree)
