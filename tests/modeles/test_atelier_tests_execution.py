"""Caracterisation de modeles/atelier-tests.py : execution, verdict, journal.

Contrat : codes 0 vert / 1 rouge / 2 manifeste-usage ; un resume court sur la
sortie standard ; la sortie brute va dans .git/atelier/tests-<mode>.log et n'est
jamais deversee hors CI (invariant du manifeste) ; en CI, deversee sur echec.
Les « suites » sont des `cat` de fausses sorties : rien de long ne tourne.
"""

import json
import os
import re
import shutil
import subprocess
import sys

import pytest

MARQUE = "LIGNE_BRUTE_QUI_NE_DOIT_PAS_REMONTER"

PYTEST_VERT = f"{MARQUE}\ntests/test_a.py ...\n3 passed in 0.01s\n"
PYTEST_ROUGE = (
    f"{MARQUE}\n"
    "tests/test_a.py:4: AssertionError\n"
    "FAILED tests/test_a.py::test_un - assert 1 == 2\n"
    "1 failed, 2 passed in 0.02s\n"
)


@pytest.fixture
def script(racine):
    return racine / "modeles" / "atelier-tests.py"


@pytest.fixture
def projet(depot):
    """Depot avec manifeste ; `tests` fusionne par-dessus une base pytest."""

    def _projet(tests=None, commandes=None, fichiers=None, manifeste=None):
        conf = {
            "complet": "cat sortie.txt",
            "delta": "cat sortie.txt # {cibles}",
            "sortie": "pytest",
            "branche_principale": "main",
            "unites": {"src/": "tests/"},
            "ignorer": ["sortie.txt"],
        }
        conf.update(tests or {})
        m = manifeste if manifeste is not None else {"tests": conf, "commandes": commandes or {}}
        f = {"sortie.txt": PYTEST_VERT, "src/a.py": "a\n"}
        f.update(fichiers or {})
        return depot(f, manifeste=m)

    return _projet


def lancer(script, cwd, *args, env=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(
        [sys.executable, str(script), *args],
        check=False,
        cwd=cwd,
        capture_output=True,
        text=True,
        env=e,
    )


# ---------------------------------------------------------------- usage et manifeste


@pytest.mark.parametrize(
    "args",
    [[], ["delta", "complet"]],
)
def test_usage(script, projet, args):
    r = lancer(script, projet(), *args)
    assert r.returncode == 2
    assert r.stderr == (
        "atelier-tests: usage: atelier-tests.py <delta|complet|...> "
        "[--depuis REF] [--liste] [-- args]\n"
    )
    assert r.stdout == ""


def test_depuis_sans_reference(script, projet):
    r = lancer(script, projet(), "delta", "--depuis")
    assert r.returncode == 2
    assert r.stderr == "atelier-tests: --depuis attend une reference git\n"


def test_sans_manifeste(script, depot):
    d = depot()
    r = lancer(script, d, "complet")
    assert r.returncode == 2
    assert r.stderr == (
        f"atelier-tests: pas de manifeste ({d}/.claude/project.json) — projet non amorce, "
        "lancer /atelier-init.\n"
    )


def test_manifeste_illisible(script, depot):
    r = lancer(script, depot(manifeste="{pas du json"), "complet")
    assert r.returncode == 2
    assert r.stderr.startswith("atelier-tests: manifeste illisible — ")


def test_mode_inconnu(script, projet):
    r = lancer(script, projet(), "rapide")
    assert r.returncode == 2
    assert r.stderr == (
        "atelier-tests: mode 'rapide' : ni tests.rapide ni commande de repli dans le manifeste.\n"
    )


def test_repli_sur_commandes_test(script, projet):
    d = projet(manifeste={"commandes": {"test": "cat sortie.txt"}, "tests": {"sortie": "pytest"}})
    r = lancer(script, d, "complet", "--liste")
    assert r.returncode == 0
    assert r.stdout == "commande  : cat sortie.txt\n"


def test_repli_refuse_de_boucler_sur_lui_meme(script, projet):
    d = projet(manifeste={"commandes": {"test": "python3 .githooks/atelier-tests.py complet"}})
    r = lancer(script, d, "complet")
    assert r.returncode == 2
    assert "mode 'complet' : ni tests.complet ni commande de repli" in r.stderr


def refus(r, *mots):
    """Convention d'erreur d'entree : code 2, une ligne qui nomme le probleme, pas
    de trace, et surtout pas de « rien a lancer »."""
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert "Traceback" not in r.stderr, r.stderr
    lignes = r.stderr.strip().splitlines()
    assert len(lignes) == 1, r.stderr
    assert lignes[0].startswith("atelier-tests: "), r.stderr
    for mot in mots:
        assert mot in lignes[0], r.stderr
    assert "RIEN A LANCER" not in r.stdout, r.stdout


@pytest.mark.parametrize("texte", ["[]", "null", "3", '"x"'])
@pytest.mark.parametrize("args", [["complet"], ["delta"], ["delta", "--liste"]])
def test_manifeste_qui_n_est_pas_un_objet(script, depot, texte, args):
    # [F2] JSON valide, racine non-objet.
    r = lancer(script, depot(manifeste=texte), *args)
    refus(r, "manifeste illisible")
    assert r.stdout == ""


# ---------------------------------------------------------------- [F1] --depuis


@pytest.fixture
def lot_commite(projet, ecrit, git):
    """Arbre propre, un commit de code sur une branche de lot : une base mal lue
    rend alors « aucun fichier touche » sans que rien ne le trahisse."""

    def _lot(tests=None):
        d = projet(tests={"delta": "touch lance.txt; cat sortie.txt # {cibles}", **(tests or {})})
        git(d, "checkout", "-q", "-b", "lot")
        ecrit(d, {"src/a.py": "m\n"})
        git(d, "commit", "-qam", "lot")
        return d

    return _lot


@pytest.mark.parametrize("liste", [[], ["--liste"]], ids=["lance", "liste"])
@pytest.mark.parametrize(
    "base, nom",
    [
        pytest.param("ref-inexistante", "ref-inexistante", id="inexistante"),
        pytest.param("src/a.py", "src/a.py", id="fichier-suivi"),
        pytest.param("--cached", "--cached", id="option-cached"),
        pytest.param("--stat", "--stat", id="option-stat"),
        pytest.param("--", "--", id="double-tiret"),
        pytest.param("", "''", id="chaine-vide"),
    ],
)
def test_depuis_qui_n_est_pas_une_revision_refuse(script, lot_commite, base, nom, liste):
    d = lot_commite()
    r = lancer(script, d, "delta", "--depuis", base, *liste)
    refus(r, nom)
    assert not (d / "lance.txt").exists()


@pytest.mark.parametrize("base", ["HEAD", "lot", "sha"])
def test_depuis_valide_sans_changement_reste_rien_a_lancer(script, lot_commite, git, base):
    d = lot_commite()
    base = git(d, "rev-parse", "HEAD") if base == "sha" else base
    r = lancer(script, d, "delta", "--depuis", base)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("TESTS delta : RIEN A LANCER — ")
    assert r.stderr == ""
    assert not (d / "lance.txt").exists()


@pytest.mark.parametrize("depuis", [[], ["--depuis", "main"]], ids=["defaut", "explicite"])
@pytest.mark.parametrize("panne", ["diff", "ls-files"])
def test_git_qui_echoue_ne_vaut_pas_aucun_fichier_touche(
    script, lot_commite, tmp_path, panne, depuis
):
    # Une commande git qui echoue, reference valide ou non : aucune base, meme par
    # defaut, ne transforme la panne en vert.
    d = lot_commite()
    b = tmp_path / "bin-git"
    b.mkdir()
    faux = b / "git"
    faux.write_text(
        f'#!/bin/sh\nif [ "$1" = {panne} ]; then echo "fatal: panne" >&2; exit 128; fi\n'
        f'exec {shutil.which("git")} "$@"\n'
    )
    faux.chmod(0o755)
    env = {"PATH": f"{b}{os.pathsep}{os.environ['PATH']}"}
    refus(lancer(script, d, "delta", *depuis, env=env))
    assert not (d / "lance.txt").exists()


@pytest.mark.parametrize(
    "panne, lecture", [("diff", "depuis 'HEAD'"), ("ls-files", "sur les non suivis")]
)
@pytest.mark.parametrize("dit", ["", "fatal: panne"], ids=["muet", "bavard"])
def test_git_qui_echoue_le_refus_nomme_la_lecture(
    script, lot_commite, tmp_path, panne, lecture, dit
):
    # [R4] stderr vide : le message finissait sur le tiret, sans rien nommer ; et il
    # nommait la base meme quand `ls-files` avait echoue.
    d = lot_commite()
    b = tmp_path / "bin-git"
    b.mkdir()
    faux = b / "git"
    parole = f'echo "{dit}" >&2; ' if dit else ""
    faux.write_text(
        f'#!/bin/sh\nif [ "$1" = {panne} ]; then {parole}exit 3; fi\n'
        f'exec {shutil.which("git")} "$@"\n'
    )
    faux.chmod(0o755)
    env = {"PATH": f"{b}{os.pathsep}{os.environ['PATH']}"}
    r = lancer(script, d, "delta", "--depuis", "HEAD", env=env)
    refus(r, lecture, dit or "code 3")
    if panne == "ls-files":
        assert "depuis" not in r.stderr, r.stderr
    assert not (d / "lance.txt").exists()


@pytest.mark.parametrize(
    "args",
    [["delta"], ["delta", "--liste"], ["delta", "--depuis", "HEAD"], ["complet"]],
    ids=["delta", "liste", "depuis", "complet"],
)
def test_git_absent_du_path_refuse_sans_trace(script, projet, tmp_path, args):
    # [G6]
    d = projet(tests={"complet": "touch lance.txt", "delta": "touch lance.txt # {cibles}"})
    vide = tmp_path / "bin-vide"
    vide.mkdir()
    r = lancer(script, d, *args, env={"PATH": str(vide)})
    refus(r, "git")
    assert r.stdout == ""
    assert not (d / "lance.txt").exists()


@pytest.mark.parametrize("depuis", [[], ["--depuis", "HEAD"]], ids=["defaut", "explicite"])
def test_hors_depot_git_refuse(script, tmp_path, ecrit, depuis):
    d = tmp_path / "pas-un-depot"
    ecrit(d, {".claude/project.json": json.dumps({"tests": {"delta": "touch lance.txt"}})})
    env = {"GIT_CEILING_DIRECTORIES": str(tmp_path)}
    refus(lancer(script, d, "delta", *depuis, env=env), "pas de depot git")
    assert not (d / "lance.txt").exists()


@pytest.fixture
def sans_commit(tmp_path, git, ecrit):
    """Depot sans aucun commit, manifeste ecarte du delta."""
    d = tmp_path / "neuf"
    d.mkdir()
    git(d, "init", "-q", "-b", "main")
    conf = {
        "delta": "touch lance.txt; cat sortie.txt # {cibles}",
        "sortie": "pytest",
        "unites": {"src/": "tests/"},
        "ignorer": [".claude/", "sortie.txt", "lance.txt"],
    }
    ecrit(d, {".claude/project.json": json.dumps({"tests": conf}), "sortie.txt": PYTEST_VERT})
    return d


@pytest.mark.parametrize("indexe", [True, False], ids=["indexe", "non-suivi"])
def test_depot_sans_commit_le_delta_part_de_l_arbre_vide(script, sans_commit, ecrit, git, indexe):
    # Le premier commit reste possible : ses fichiers comptent.
    ecrit(sans_commit, {"src/a.py": "a\n"})
    if indexe:
        git(sans_commit, "add", "src/a.py")
    r = lancer(script, sans_commit, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (sans_commit / "lance.txt").exists()


def test_depot_sans_commit_ni_code_rien_a_lancer(script, sans_commit):
    r = lancer(script, sans_commit, "delta")
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("TESTS delta : RIEN A LANCER — ")


def test_depot_sans_commit_depuis_head_refuse(script, sans_commit, ecrit, git):
    ecrit(sans_commit, {"src/a.py": "a\n"})
    git(sans_commit, "add", "src/a.py")
    refus(lancer(script, sans_commit, "delta", "--depuis", "HEAD"), "HEAD")


# ------------------------------------------------- [F7] nom hors UTF-8, de bout en bout


@pytest.mark.parametrize("gabarit", ["{cibles}", "{fichiers}"])
def test_nom_non_utf8_ne_plante_pas_le_delta_et_reste_rattache(script, projet, gabarit):
    d = projet(tests={"delta": f"touch lance.txt; cat sortie.txt # {gabarit}"})
    (d / os.fsdecode(b"src/\xff.py")).write_text("x\n")
    r = lancer(script, d, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Traceback" not in r.stderr
    assert "COMPLET" not in r.stdout
    assert (d / "lance.txt").exists()


# ---------------------------------------------------------------- --liste et delta


def test_liste_ne_lance_rien(script, projet, ecrit):
    d = projet(tests={"complet": "touch lance.txt"})
    r = lancer(script, d, "complet", "--liste")
    assert r.returncode == 0
    assert r.stdout == "commande  : touch lance.txt\n"
    assert not (d / "lance.txt").exists()
    assert not (d / ".git" / "atelier").exists()


def test_delta_rien_a_lancer(script, projet):
    r = lancer(script, projet(), "delta")
    assert r.returncode == 0
    assert re.fullmatch(
        r"TESTS delta : RIEN A LANCER — aucun fichier modifie depuis main@[0-9a-f]{7}\n", r.stdout
    )


def test_delta_liste_cible(script, projet, ecrit):
    d = projet()
    ecrit(d, {"src/a.py": "modifie\n"})
    r = lancer(script, d, "delta", "--liste")
    lignes = r.stdout.splitlines()
    assert lignes[0] == "commande  : cat sortie.txt # tests/"
    assert re.fullmatch(r"selection : 1 fichier\(s\) depuis main@[0-9a-f]{7} → tests/", lignes[1])


def test_delta_escalade_vers_complet(script, projet, ecrit):
    d = projet()
    ecrit(d, {"orphelin.py": "x\n"})
    r = lancer(script, d, "delta", "--liste")
    assert r.stdout.splitlines() == [
        "commande  : cat sortie.txt",
        "selection : delta → COMPLET : fichier(s) rattache(s) a aucune unite : orphelin.py",
    ]


def test_arguments_apres_double_tiret_cites(script, projet):
    r = lancer(script, projet(), "complet", "--liste", "--", "-k", "a b")
    assert r.stdout == "commande  : cat sortie.txt -k 'a b'\n"


def test_depuis_avant_le_mode(script, projet, ecrit, git):
    d = projet()
    base = git(d, "rev-parse", "HEAD")
    ecrit(d, {"src/a.py": "m\n"})
    r = lancer(script, d, "--depuis", base, "delta", "--liste")
    assert r.returncode == 0
    assert f"selection : 1 fichier(s) depuis {base} → tests/" in r.stdout


def test_lance_depuis_un_sous_repertoire(script, projet):
    d = projet()
    r = lancer(script, d / "src", "complet")
    assert r.returncode == 0
    assert (d / ".git" / "atelier" / "tests-complet.log").is_file()


# ---------------------------------------------------------------- verdict et journal


def test_vert_resume_une_ligne_et_journal(script, projet):
    d = projet()
    r = lancer(script, d, "complet")
    assert r.returncode == 0
    lignes = r.stdout.splitlines()
    assert re.fullmatch(
        r"TESTS complet : PASS — 3 reussis, 0 echec\(s\), 0 ignore\(s\) \(\d+\.\ds\)", lignes[0]
    )
    assert lignes[1:] == ["  journal   : .git/atelier/tests-complet.log"]
    assert MARQUE not in r.stdout + r.stderr
    journal = (d / ".git" / "atelier" / "tests-complet.log").read_text()
    assert journal.startswith("$ cat sortie.txt\n")
    assert MARQUE in journal


def test_journal_du_delta_porte_le_nom_du_mode(script, projet, ecrit):
    d = projet()
    ecrit(d, {"src/a.py": "m\n"})
    r = lancer(script, d, "delta")
    assert r.returncode == 0
    lignes = r.stdout.splitlines()
    assert lignes[0].startswith("TESTS delta : PASS — 3 reussis")
    assert re.fullmatch(r"  selection : 1 fichier\(s\) depuis main@[0-9a-f]{7} → tests/", lignes[1])
    assert lignes[2] == "  journal   : .git/atelier/tests-delta.log"
    assert (d / ".git" / "atelier" / "tests-delta.log").is_file()


def test_rouge_pytest_detail_sans_sortie_brute(script, projet):
    d = projet(fichiers={"sortie.txt": PYTEST_ROUGE}, tests={"complet": "cat sortie.txt; exit 1"})
    r = lancer(script, d, "complet")
    assert r.returncode == 1
    lignes = r.stdout.splitlines()
    assert re.fullmatch(
        r"TESTS complet : FAIL — 2 reussis, 1 echec\(s\), 0 ignore\(s\) \(\d+\.\ds\)", lignes[0]
    )
    assert lignes[1:] == [
        "  ✗ tests/test_a.py::test_un",
        "      tests/test_a.py:4: AssertionError",
        "      assert 1 == 2",
        "  journal   : .git/atelier/tests-complet.log",
    ]
    assert MARQUE not in r.stdout + r.stderr


def test_code_non_nul_quelconque_rend_1(script, projet):
    d = projet(tests={"complet": "cat sortie.txt; exit 7"})
    r = lancer(script, d, "complet")
    assert r.returncode == 1
    assert " : FAIL — 3 reussis" in r.stdout


def test_vert_malgre_echecs_lus_si_code_nul(script, projet):
    # Le code de sortie fait le verdict ; la lecture ne fait que le compte.
    d = projet(fichiers={"sortie.txt": PYTEST_ROUGE})
    r = lancer(script, d, "complet")
    assert r.returncode == 0
    assert "PASS — 2 reussis, 1 echec(s)" in r.stdout
    assert "✗" not in r.stdout


def test_plus_de_dix_echecs(script, projet):
    sortie = "".join(f"FAILED tests/t.py::test_{i}\n" for i in range(12)) + "12 failed in 1s\n"
    d = projet(fichiers={"sortie.txt": sortie}, tests={"complet": "cat sortie.txt; exit 1"})
    r = lancer(script, d, "complet")
    assert "  ✗ tests/t.py::test_9" in r.stdout
    assert "test_10" not in r.stdout
    assert "  … et 2 autre(s) — voir le journal" in r.stdout


def test_rouge_non_reconnu_montre_douze_lignes_de_fin(script, projet):
    brut = MARQUE + "\n" + "".join(f"ligne {i}\n\n" for i in range(20))
    d = projet(fichiers={"sortie.txt": brut}, tests={"complet": "cat sortie.txt; exit 1"})
    r = lancer(script, d, "complet")
    assert r.returncode == 1
    lignes = r.stdout.splitlines()
    assert lignes[0].startswith("TESTS complet : FAIL — compte non reconnu (sortie 'pytest') (")
    assert lignes[1] == "  sortie non reconnue — fin du journal :"
    assert lignes[2:14] == [f"      ligne {i}" for i in range(8, 20)]
    assert lignes[14] == "  journal   : .git/atelier/tests-complet.log"
    assert MARQUE not in r.stdout


def test_ligne_longue_coupee_a_200(script, projet):
    long = "FAILED tests/t.py::" + "x" * 300
    d = projet(fichiers={"sortie.txt": long + "\n"}, tests={"complet": "cat sortie.txt; exit 1"})
    r = lancer(script, d, "complet")
    ligne = next(lg for lg in r.stdout.splitlines() if lg.startswith("  ✗ "))
    assert len(ligne) == 4 + 200
    assert ligne.endswith("…")


def test_ci_deverse_le_journal_sur_echec(script, projet):
    d = projet(fichiers={"sortie.txt": PYTEST_ROUGE}, tests={"complet": "cat sortie.txt; exit 1"})
    r = lancer(script, d, "complet", env={"CI": "true"})
    assert r.returncode == 1
    avant, _, apres = r.stdout.partition("---- journal complet ----\n")
    assert MARQUE not in avant
    assert apres.startswith("$ cat sortie.txt; exit 1\n")
    assert MARQUE in apres


def test_ci_ne_deverse_rien_si_vert(script, projet):
    r = lancer(script, projet(), "complet", env={"CI": "true"})
    assert r.returncode == 0
    assert "journal complet" not in r.stdout and MARQUE not in r.stdout


def test_ci_vide_ne_compte_pas(script, projet):
    d = projet(fichiers={"sortie.txt": PYTEST_ROUGE}, tests={"complet": "cat sortie.txt; exit 1"})
    r = lancer(script, d, "complet", env={"CI": ""})
    assert MARQUE not in r.stdout


def test_stderr_de_la_suite_va_au_journal(script, projet):
    d = projet(tests={"complet": f"echo {MARQUE}-err >&2; cat sortie.txt"})
    r = lancer(script, d, "complet")
    assert MARQUE not in r.stdout + r.stderr
    assert f"{MARQUE}-err" in (d / ".git" / "atelier" / "tests-complet.log").read_text()


# ---------------------------------------------------------------- autres formes


def test_forme_go_unite_paquets(script, projet):
    sortie = "ok  \tex.com/a\t0.1s\nFAIL\tex.com/b\t0.1s\n--- FAIL: TestX (0.0s)\n"
    d = projet(
        fichiers={"sortie.txt": sortie},
        tests={"sortie": "go", "complet": "cat sortie.txt; exit 1"},
    )
    lignes = lancer(script, d, "complet").stdout.splitlines()
    assert re.fullmatch(
        r"TESTS complet : FAIL — 1 reussis, 1 echec\(s\), 0 ignore\(s\) — paquet\(s\) \(\d+\.\ds\)",
        lignes[0],
    )
    assert "  ✗ TestX" in lignes


def test_forme_cargo_ne_compile_pas(script, projet):
    sortie = (
        "error[E0425]: cannot find value `x`\n --> src/lib.rs:3:5\nerror: could not compile `c`\n"
    )
    d = projet(
        fichiers={"sortie.txt": sortie},
        tests={"sortie": "cargo", "complet": "cat sortie.txt; exit 101"},
    )
    r = lancer(script, d, "complet")
    assert r.returncode == 1
    lignes = r.stdout.splitlines()
    assert lignes[0].startswith("TESTS complet : FAIL — compte non reconnu (sortie 'cargo')")
    assert lignes[1:3] == [
        "  ✗ ne compile pas :",
        "      error[E0425]: cannot find value `x`  @ src/lib.rs:3:5",
    ]
    assert "sortie non reconnue" not in r.stdout


def test_forme_generique_et_forme_inconnue(script, projet):
    d = projet(
        fichiers={"sortie.txt": "bla\nError: quelque chose\n"},
        tests={"sortie": "inconnue", "complet": "cat sortie.txt; exit 1"},
    )
    lignes = lancer(script, d, "complet").stdout.splitlines()
    assert lignes[0].startswith("TESTS complet : FAIL — compte non reconnu (sortie 'inconnue')")
    assert lignes[1] == "      Error: quelque chose"


def test_sortie_par_defaut_generique(script, depot):
    m = {"tests": {"complet": "echo ok"}}
    r = lancer(script, depot(manifeste=json.dumps(m)), "complet")
    assert r.returncode == 0
    assert "compte non reconnu (sortie 'generique')" in r.stdout
