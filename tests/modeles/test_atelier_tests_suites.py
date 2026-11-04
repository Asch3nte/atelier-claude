"""Contrat de la forme a suites de modeles/atelier-tests.py (lot 1a, cas 1 a 24, 27 a 29).

Les suites sont des `cat` de fausses sorties : rien de long ne tourne. La plupart
des bancs lancent le script en sous-processus (le contrat est la CLI) ; les seuils
de duree (30 s, 90 s) se testent en processus en neutralisant l'horloge.
"""

import json
import os
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest

PYTEST_VERT = "tests/test_a.py ...\n3 passed in 0.01s\n"
PYTEST_ROUGE = (
    "tests/test_a.py:4: AssertionError\n"
    "FAILED tests/test_a.py::test_un - assert 1 == 2\n"
    "1 failed, 2 passed in 0.02s\n"
)
UNITTEST_VERT = "..\n" + "-" * 70 + "\nRan 2 tests in 0.001s\n\nOK\n"
PYTEST_DUREES = (
    "====== slowest 5 durations ======\n"
    "9.00s call     tests/t.py::test_lent\n"
    "5.00s call     tests/t.py::test_moyen\n"
    "3.00s call     tests/t.py::test_petit\n"
    "1.00s call     tests/t.py::test_mini\n"
    "4 passed in 18.00s\n"
)


@pytest.fixture
def script(racine):
    return racine / "modeles" / "atelier-tests.py"


@pytest.fixture
def lancer(script):
    def _lancer(cwd, *args, env=None):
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

    return _lancer


def suite(nom, **kw):
    # rouge si la sortie fausse contient FAILED (le verdict vient du code de sortie)
    cat = f"sh -c 'cat {nom}.out; ! grep -q FAILED {nom}.out'"
    s = {
        "complet": cat,
        "sortie": "pytest",
        "delta": f"{cat} # {{cibles}}",
        "unites": {f"src_{nom}/": f"tests_{nom}/"},
    }
    s.update(kw)
    return s


@pytest.fixture
def multi(depot):
    """Depot a deux suites A et B ; multi(suites=..., tests=..., fichiers=...) -> Path."""

    def _multi(suites=None, tests=None, fichiers=None, manifeste=None):
        if suites is None:
            suites = {"A": suite("A"), "B": suite("B")}
        conf = {"suites": suites, "ignorer": ["A.out", "B.out"], "branche_principale": "main"}
        conf.update(tests or {})
        f = {
            "A.out": PYTEST_VERT,
            "B.out": PYTEST_VERT,
            "src_A/a.py": "a\n",
            "src_B/b.py": "b\n",
            "src_A/a2.py": "a2\n",
        }
        f.update(fichiers or {})
        return depot(f, manifeste=manifeste if manifeste is not None else {"tests": conf})

    return _multi


def journaux(d):
    rep = d / ".git" / "atelier"
    return sorted(p.name for p in rep.glob("*.log")) if rep.is_dir() else []


def blocs(sortie):
    return re.findall(r"^TESTS (\S+) \[([^\]]+)\] : (\S+(?: \S+)*?)(?: —|$)", sortie, re.MULTILINE)


# ---------------------------------------------------------------- 1. forme a plat (rétrocompat)


@pytest.fixture
def plat(depot):
    def _plat(tests=None, commandes=None, fichiers=None):
        conf = {
            "complet": "cat sortie.txt",
            "delta": "cat sortie.txt # {cibles}",
            "sortie": "pytest",
            "branche_principale": "main",
            "unites": {"src/": "tests/"},
            "ignorer": ["sortie.txt"],
        }
        conf.update(tests or {})
        f = {"sortie.txt": PYTEST_VERT, "src/a.py": "a\n"}
        f.update(fichiers or {})
        return depot(f, manifeste={"tests": conf, "commandes": commandes or {}})

    return _plat


def test_plat_complet_sans_crochets_journal_historique(plat, lancer):
    d = plat()
    r = lancer(d, "complet")
    assert r.returncode == 0
    assert re.search(r"^TESTS complet : PASS — 3 reussis", r.stdout, re.MULTILINE)
    assert "[" not in r.stdout
    assert "journal   : .git/atelier/tests-complet.log" in r.stdout
    assert journaux(d) == ["tests-complet.log"]
    assert "⚠" not in r.stdout and "lents" not in r.stdout


def test_plat_delta_et_rien_a_lancer_et_liste(plat, lancer, ecrit):
    d = plat()
    r = lancer(d, "delta")
    assert r.returncode == 0 and re.search(r"^TESTS delta : RIEN A LANCER", r.stdout, re.MULTILINE)
    assert "[" not in r.stdout and journaux(d) == []
    ecrit(d, {"src/a.py": "b\n"})
    r = lancer(d, "delta")
    assert re.search(r"^TESTS delta : PASS", r.stdout, re.MULTILINE) and "[" not in r.stdout
    assert journaux(d) == ["tests-delta.log"]
    r = lancer(d, "delta", "--liste")
    assert r.returncode == 0 and "commande  : cat sortie.txt # tests/" in r.stdout


def test_plat_repli_commandes_test(plat, lancer):
    d = plat()
    m = json.loads((d / ".claude" / "project.json").read_text())
    del m["tests"]["complet"]
    m["commandes"] = {"test": "cat sortie.txt"}
    (d / ".claude" / "project.json").write_text(json.dumps(m))
    r = lancer(d, "complet")
    assert r.returncode == 0 and re.search(r"^TESTS complet : PASS", r.stdout, re.MULTILINE)


def test_plat_alerte_90s_vaut_aussi_a_plat(plat, charger, monkeypatch, capsys):
    at = charger("modeles/atelier-tests.py", "atelier_tests_plat")
    d = plat()
    monkeypatch.chdir(d)
    monkeypatch.setattr(at, "SEUIL_ALERTE", -1)
    code = appel(at, ["complet"])
    sortie = capsys.readouterr().out
    assert code == 0
    assert re.search(r"^⚠ \d+\.\ds : le delai Bash est de 120 s", sortie.splitlines()[-1])


def test_plat_sans_alerte_hors_seuil(plat, lancer):
    r = lancer(plat(), "complet")
    assert "⚠" not in r.stdout


# ---------------------------------------------------------------- 2-4. erreurs de manifeste -> 2


@pytest.mark.parametrize(
    "cle,val",
    [
        ("complet", "cat A.out"),
        ("sortie", "pytest"),
        ("unites", {"src/": "t/"}),
        ("delta", "cat A.out"),
    ],
)
def test_cle_a_plat_avec_suites_exit_2(multi, lancer, cle, val):
    d = multi(tests={cle: val})
    r = lancer(d, "complet")
    assert r.returncode == 2
    assert r.stderr.startswith("atelier-tests: ") and cle in r.stderr
    assert journaux(d) == []


@pytest.mark.parametrize("suites", [{}, [], "x", ["A"], 3])
def test_suites_vide_ou_non_objet(multi, lancer, suites):
    d = multi(suites=suites)
    r = lancer(d, "complet")
    assert r.returncode == 2 and r.stderr.startswith("atelier-tests: ")
    assert journaux(d) == []


def test_suites_null_exit_2(multi, lancer):
    d = multi(manifeste={"tests": {"suites": None}})
    assert lancer(d, "complet").returncode == 2


@pytest.mark.parametrize("valeur", ["cat A.out", [], 3, None])
def test_suite_non_objet(multi, lancer, valeur):
    d = multi(suites={"A": valeur})
    r = lancer(d, "complet")
    assert r.returncode == 2 and journaux(d) == []


@pytest.mark.parametrize("nom", ["a b", "a/b", "a.b", "a[b]", "a]", "", "é"])
def test_nom_de_suite_invalide(multi, lancer, nom):
    d = multi(suites={nom: suite("A")})
    r = lancer(d, "complet")
    assert r.returncode == 2 and journaux(d) == []


@pytest.mark.parametrize("nom", ["A", "a_b", "a-b", "A1"])
def test_nom_de_suite_valide(multi, lancer, nom):
    d = multi(suites={nom: suite("A")})
    assert lancer(d, "complet").returncode == 0


@pytest.mark.parametrize("mode", ["complet", "delta", "rapide"])
def test_suite_sans_complet_exit_2_rien_ne_tourne(multi, lancer, mode):
    s = suite("B", rapide="sh -c 'echo B >> .git/trace'")
    del s["complet"]
    d = multi(suites={"A": suite("A", complet="sh -c 'echo A >> .git/trace; cat A.out'"), "B": s})
    r = lancer(d, mode)
    assert r.returncode == 2 and r.stderr.startswith("atelier-tests: ")
    assert not (d / ".git" / "trace").exists() and journaux(d) == []


@pytest.mark.parametrize("cle", ["ignorer", "branche_principale"])
def test_cle_globale_dans_une_suite_exit_2(multi, lancer, cle):
    d = multi(suites={"A": suite("A", **{cle: ["x"] if cle == "ignorer" else "main"})})
    r = lancer(d, "complet")
    assert r.returncode == 2 and cle in r.stderr


@pytest.mark.parametrize("valeur", [3, ["x"], {"k": "v"}, None])
def test_cle_inconnue_non_chaine_dans_une_suite(multi, lancer, valeur):
    d = multi(suites={"A": suite("A", rapide=valeur)})
    r = lancer(d, "complet")
    assert r.returncode == 2 and journaux(d) == []


@pytest.mark.parametrize(
    "cle,val",
    [
        ("unites", []),
        ("unites", "x"),
        ("delta", 3),
        ("sortie", 3),
        ("tout_si", "x"),
        ("complet", ["cat"]),
        ("complet", 3),
    ],
)
def test_erreurs_de_types_dans_une_suite_exit_2_pas_de_trace(multi, lancer, cle, val):
    d = multi(suites={"A": suite("A", **{cle: val})})
    r = lancer(d, "complet")
    assert r.returncode == 2, r.stderr[-300:]
    assert "Traceback" not in r.stderr and journaux(d) == []


@pytest.mark.parametrize(
    "cle,val", [("ignorer", "x"), ("tout_si", {"a": 1}), ("branche_principale", 3)]
)
def test_erreurs_de_types_niveau_tests_exit_2(multi, lancer, cle, val):
    d = multi(tests={cle: val})
    r = lancer(d, "complet")
    assert r.returncode == 2 and "Traceback" not in r.stderr


# ---------------------------------------------------------------- 5-8. execution


def test_une_seule_suite_forme_multi(multi, lancer):
    d = multi(suites={"A": suite("A")})
    r = lancer(d, "complet")
    assert r.returncode == 0
    assert re.search(r"^TESTS complet \[A\] : PASS", r.stdout, re.MULTILINE)
    assert "journal   : .git/atelier/tests-complet.A.log" in r.stdout
    assert journaux(d) == ["tests-complet.A.log"]


def test_ordre_de_declaration(multi, lancer):
    suites = {n: suite(n, complet=f"sh -c 'echo {n} >> .git/trace'") for n in ["Z", "A", "M"]}
    d = multi(suites=suites)
    r = lancer(d, "complet")
    assert (d / ".git" / "trace").read_text().split() == ["Z", "A", "M"]
    assert [b[1] for b in blocs(r.stdout)] == ["Z", "A", "M"]


def test_a_rouge_puis_b_verte_les_deux_tournent(multi, lancer):
    d = multi(fichiers={"A.out": PYTEST_ROUGE})
    r = lancer(d, "complet")
    assert r.returncode == 1
    assert re.search(r"^TESTS complet \[A\] : FAIL", r.stdout, re.MULTILINE)
    assert re.search(r"^TESTS complet \[B\] : PASS", r.stdout, re.MULTILINE)
    assert r.stdout.index("[A]") < r.stdout.index("[B]")
    assert "✗" in r.stdout
    assert journaux(d) == ["tests-complet.A.log", "tests-complet.B.log"]


def test_pas_de_ligne_globale(multi, lancer):
    r = lancer(multi(), "complet")
    assert len(re.findall(r"^TESTS ", r.stdout, re.MULTILINE)) == 2


def test_commande_introuvable_est_un_fail_pas_un_exit_2(multi, lancer):
    d = multi(suites={"A": suite("A", complet="commande-qui-n-existe-pas-xyz"), "B": suite("B")})
    r = lancer(d, "complet")
    assert r.returncode == 1
    assert re.search(r"^TESTS complet \[A\] : FAIL", r.stdout, re.MULTILINE)
    assert re.search(r"^TESTS complet \[B\] : PASS", r.stdout, re.MULTILINE)


def test_sortie_par_defaut_generique(multi, lancer):
    s = suite("A")
    del s["sortie"]
    r = lancer(multi(suites={"A": s}, fichiers={"A.out": "rien\n"}), "complet")
    assert r.returncode == 0 and re.search(r"^TESTS complet \[A\] : PASS", r.stdout, re.MULTILINE)


def test_pytest_et_unittest_chacun_sa_forme(multi, lancer):
    suites = {"P": suite("P"), "U": suite("U", sortie="unittest")}
    d = multi(
        suites=suites,
        tests={"ignorer": ["P.out", "U.out"]},
        fichiers={"P.out": PYTEST_ROUGE, "U.out": UNITTEST_VERT},
    )
    r = lancer(d, "complet")
    assert r.returncode == 1
    assert re.search(
        r"^TESTS complet \[P\] : FAIL — 1 echec\(s\)", r.stdout, re.MULTILINE
    ) or re.search(r"^TESTS complet \[P\] : FAIL — .*2 reussis", r.stdout, re.MULTILINE)
    assert re.search(r"^TESTS complet \[U\] : PASS — 2 reussis", r.stdout, re.MULTILINE)


def test_unittest_rouge_echecs_listes(multi, lancer):
    sortie = (
        "F\n"
        + "=" * 70
        + "\nFAIL: test_x (m.C.test_x)\n"
        + "-" * 70
        + '\nTraceback (most recent call last):\n  File "/a/m.py", line 9, in test_x\n'
        "AssertionError: no\n\n" + "-" * 70 + "\nRan 1 test in 0.0s\n\nFAILED (failures=1)\n"
    )
    d = multi(
        suites={"U": suite("U", sortie="unittest")},
        tests={"ignorer": ["U.out"]},
        fichiers={"U.out": sortie},
    )
    r = lancer(d, "complet")
    assert r.returncode == 1
    assert "✗ m.C.test_x" in r.stdout and "/a/m.py:9" in r.stdout


# ---------------------------------------------------------------- 9-18. delta


def delta(d, lancer, *args, env=None):
    return lancer(d, "delta", *args, env=env)


def statut(sortie, nom):
    m = re.search(
        rf"^TESTS delta \[{nom}\] : (PASS|FAIL|RIEN A LANCER|SANS OBJET)", sortie, re.MULTILINE
    )
    return m.group(1) if m else None


def test_delta_fichier_de_a_seul(multi, lancer, ecrit):
    d = multi()
    ecrit(d, {"src_A/a.py": "x\n"})
    r = delta(d, lancer)
    assert r.returncode == 0
    assert statut(r.stdout, "A") == "PASS" and statut(r.stdout, "B") == "RIEN A LANCER"
    assert journaux(d) == ["tests-delta.A.log"]


def test_delta_orphelin_toutes_en_complet(multi, lancer, ecrit):
    d = multi()
    ecrit(d, {"orphelin.py": "x\n"})
    r = delta(d, lancer)
    assert statut(r.stdout, "A") == "PASS" and statut(r.stdout, "B") == "PASS"
    assert r.stdout.count("rattache(s) a aucune unite") == 2
    assert r.stdout.count("delta → COMPLET") == 2
    assert "TESTS delta [A]" in r.stdout  # le mode reste delta


def test_delta_orphelins_plafonnes_a_cinq(multi, lancer, ecrit):
    d = multi()
    ecrit(d, {f"orph{i}.py": "x\n" for i in range(7)})
    r = delta(d, lancer)
    ligne = next(line for line in r.stdout.splitlines() if "aucune unite" in line)
    assert ligne.count("orph") == 5 and "…" in ligne


def test_delta_ignorer_global_plus_fichier_de_a(multi, lancer, ecrit):
    d = multi()
    ecrit(d, {"A.out": "ignore\n", "src_A/a.py": "x\n"})
    r = delta(d, lancer)
    assert statut(r.stdout, "A") == "PASS" and statut(r.stdout, "B") == "RIEN A LANCER"
    assert "aucune unite" not in r.stdout


def test_delta_fichier_ignore_seul_rien_a_lancer(multi, lancer, ecrit):
    d = multi()
    ecrit(d, {"A.out": PYTEST_VERT + "\n"})
    r = delta(d, lancer)
    assert statut(r.stdout, "A") == statut(r.stdout, "B") == "RIEN A LANCER"
    assert journaux(d) == []


def test_delta_tout_si_de_a(multi, lancer, ecrit):
    d = multi(suites={"A": suite("A", tout_si=["conf_a/*"]), "B": suite("B")})
    ecrit(d, {"conf_a/x": "x\n"})
    r = delta(d, lancer)
    assert r.returncode == 0
    assert statut(r.stdout, "A") == "PASS" and statut(r.stdout, "B") == "RIEN A LANCER"
    assert "delta → COMPLET" in r.stdout and "aucune unite" not in r.stdout


def test_delta_tout_si_global_toutes_en_complet(multi, lancer, ecrit):
    d = multi(tests={"tout_si": ["conf_g/*"]})
    ecrit(d, {"conf_g/x": "x\n"})
    r = delta(d, lancer)
    assert statut(r.stdout, "A") == statut(r.stdout, "B") == "PASS"
    assert r.stdout.count("delta → COMPLET") == 2 and "tout_si" in r.stdout


def test_delta_fichier_rattache_a_deux_suites(multi, lancer, ecrit):
    d = multi(
        suites={
            "A": suite("A", unites={"src/": "tests_A/"}),
            "B": suite("B", unites={"src/": "tests_B/"}),
        },
        fichiers={"src/x.py": "x\n"},
    )
    ecrit(d, {"src/x.py": "y\n"})
    r = delta(d, lancer, "--liste")
    assert "selection [A]" in r.stdout and "tests_A/" in r.stdout
    assert "selection [B]" in r.stdout and "tests_B/" in r.stdout
    r = delta(d, lancer)
    assert statut(r.stdout, "A") == statut(r.stdout, "B") == "PASS"


def test_delta_fichiers_et_cibles_sans_doublon_ni_fichier_de_b(multi, lancer, ecrit):
    suites = {
        "A": suite("A", delta="sh -c 'echo \"{fichiers}|{cibles}\" > .git/fa; cat A.out'"),
        "B": suite("B", delta="sh -c 'echo \"{fichiers}|{cibles}\" > .git/fb; cat B.out'"),
    }
    d = multi(suites=suites)
    ecrit(d, {"src_A/a.py": "x\n", "src_A/a2.py": "y\n", "src_B/b.py": "z\n"})
    delta(d, lancer)
    fa = (d / ".git" / "fa").read_text().strip()
    fichiers, cibles = fa.split("|")
    assert sorted(fichiers.split()) == ["src_A/a.py", "src_A/a2.py"]
    assert cibles.split() == ["tests_A/"]
    fb = (d / ".git" / "fb").read_text().strip()
    assert fb.split("|")[0].split() == ["src_B/b.py"] and "src_A" not in fb


def test_delta_cibles_sans_gabarit_delta_bascule_en_complet(multi, lancer, ecrit):
    s = suite("A")
    del s["delta"]
    d = multi(suites={"A": s, "B": suite("B")})
    ecrit(d, {"src_A/a.py": "x\n"})
    r = delta(d, lancer)
    assert statut(r.stdout, "A") == "PASS"
    assert "tests.suites.A.delta absent du manifeste" in r.stdout
    assert "delta → COMPLET" in r.stdout


def test_delta_unite_null_sans_tests_declares(multi, lancer, ecrit):
    d = multi(
        suites={"A": suite("A", unites={"src_A/": None, "src_A/a2": "tests_A/"}), "B": suite("B")}
    )
    ecrit(d, {"src_A/a.py": "x\n"})
    r = delta(d, lancer)
    assert statut(r.stdout, "A") == "RIEN A LANCER" and "sans tests declares" in r.stdout
    assert r.returncode == 0 and journaux(d) == []
    ecrit(d, {"src_A/a2.py": "x\n"})
    r = delta(d, lancer)
    assert statut(r.stdout, "A") == "PASS" and "sans tests declares" in r.stdout


def test_delta_plus_long_prefixe_gagne(multi, lancer, ecrit):
    d = multi(suites={"A": suite("A", unites={"src_A/": "gros/", "src_A/a2": "fin/"})})
    ecrit(d, {"src_A/a2.py": "x\n"})
    r = delta(d, lancer, "--liste")
    assert "fin/" in r.stdout and "gros/" not in r.stdout


def test_delta_aucun_fichier_modifie(multi, lancer):
    d = multi()
    r = delta(d, lancer)
    assert r.returncode == 0
    assert statut(r.stdout, "A") == statut(r.stdout, "B") == "RIEN A LANCER"
    assert r.stdout.count("aucun fichier modifie depuis") == 2
    assert journaux(d) == []


def test_rien_a_lancer_ne_touche_pas_l_ancien_journal(multi, lancer):
    d = multi()
    (d / ".git" / "atelier").mkdir()
    ancien = d / ".git" / "atelier" / "tests-delta.A.log"
    ancien.write_text("ANCIEN\n")
    r = delta(d, lancer)
    assert statut(r.stdout, "A") == "RIEN A LANCER"
    assert ancien.read_text() == "ANCIEN\n"
    assert "tests-delta.A.log" not in r.stdout


def test_delta_resolu_avant_execution_aucune_execution_partielle(multi, lancer, ecrit):
    s = suite("B")
    del s["complet"]
    d = multi(suites={"A": suite("A", delta="sh -c 'echo A >> .git/trace'"), "B": s})
    ecrit(d, {"src_A/a.py": "x\n"})
    r = delta(d, lancer)
    assert r.returncode == 2 and not (d / ".git" / "trace").exists()


# ---------------------------------------------------------------- 19. modes nommes


def test_mode_nomme_dans_a_seule(multi, lancer):
    d = multi(
        suites={
            "A": suite("A", rapide="sh -c 'cat A.out; ! grep -q FAILED A.out'"),
            "B": suite("B"),
        }
    )
    r = lancer(d, "rapide")
    assert r.returncode == 0
    assert re.search(r"^TESTS rapide \[A\] : PASS", r.stdout, re.MULTILINE)
    assert re.search(
        r"^TESTS rapide \[B\] : SANS OBJET — pas de cle 'rapide' dans cette suite",
        r.stdout,
        re.MULTILINE,
    )
    assert journaux(d) == ["tests-rapide.A.log"]


def test_mode_nomme_exit_selon_a(multi, lancer):
    d = multi(
        suites={
            "A": suite("A", rapide="sh -c 'cat A.out; ! grep -q FAILED A.out'"),
            "B": suite("B"),
        },
        fichiers={"A.out": PYTEST_ROUGE},
    )
    assert lancer(d, "rapide").returncode == 1


def test_mode_nomme_nulle_part_exit_2(multi, lancer):
    r = lancer(multi(), "rapide")
    assert r.returncode == 2 and r.stderr.startswith("atelier-tests: ")


def test_sortie_n_est_pas_un_mode_en_multi(multi, lancer):
    assert lancer(multi(), "sortie").returncode == 2


# ---------------------------------------------------------------- 20. --liste


def test_liste_multi_paires_et_rien_ne_s_execute(multi, lancer, ecrit):
    s = suite("B", rapide="cat B.out")
    d = multi(suites={"A": suite("A", complet="sh -c 'echo A >> .git/trace'"), "B": s})
    ecrit(d, {"src_A/a.py": "x\n"})
    r = lancer(d, "delta", "--liste")
    assert r.returncode == 0 and not (d / ".git" / "trace").exists() and journaux(d) == []
    assert re.search(r"^commande  \[A\] : .+", r.stdout, re.MULTILINE)
    assert re.search(r"^selection \[A\] : ", r.stdout, re.MULTILINE)
    assert re.search(r"^commande  \[B\] : (\(rien\)|.+)", r.stdout, re.MULTILINE)
    assert r.stdout.index("[A]") < r.stdout.index("[B]")


def test_liste_rien_a_lancer_affiche_sa_selection(multi, lancer, ecrit):
    d = multi()
    ecrit(d, {"src_A/a.py": "x\n"})
    r = lancer(d, "delta", "--liste")
    assert re.search(r"^commande  \[B\] : \(rien\)", r.stdout, re.MULTILINE)
    assert re.search(r"^selection \[B\] : ", r.stdout, re.MULTILINE)


def test_liste_sans_objet_seulement_rien(multi, lancer):
    d = multi(
        suites={
            "A": suite("A", rapide="sh -c 'cat A.out; ! grep -q FAILED A.out'"),
            "B": suite("B"),
        }
    )
    r = lancer(d, "rapide", "--liste")
    assert r.returncode == 0
    assert re.search(r"^commande  \[B\] : \(rien\)", r.stdout, re.MULTILINE)
    assert not re.search(r"^selection \[B\]", r.stdout, re.MULTILINE)


# ---------------------------------------------------------------- 21-22. --suite et -- args


def test_suite_restreint(multi, lancer):
    d = multi()
    r = lancer(d, "complet", "--suite", "B")
    assert r.returncode == 0
    assert [b[1] for b in blocs(r.stdout)] == ["B"] and journaux(d) == ["tests-complet.B.log"]


def test_suite_inconnue_exit_2(multi, lancer):
    r = lancer(multi(), "complet", "--suite", "Z")
    assert r.returncode == 2 and r.stderr.startswith("atelier-tests: ") and "Z" in r.stderr


def test_suite_sur_manifeste_a_plat_exit_2(plat, lancer):
    r = lancer(plat(), "complet", "--suite", "A")
    assert r.returncode == 2 and "TESTS" not in r.stdout


def test_suite_sur_suite_sans_le_mode_exit_2(multi, lancer):
    d = multi(
        suites={
            "A": suite("A", rapide="sh -c 'cat A.out; ! grep -q FAILED A.out'"),
            "B": suite("B"),
        }
    )
    assert lancer(d, "rapide", "--suite", "B").returncode == 2


def test_args_sans_suite_avec_deux_suites_exit_2(multi, lancer):
    d = multi(suites={"A": suite("A", complet="sh -c 'echo A >> .git/trace'"), "B": suite("B")})
    r = lancer(d, "complet", "--", "-x")
    assert r.returncode == 2
    assert "-- args demande --suite quand plusieurs suites tournent" in r.stderr
    assert not (d / ".git" / "trace").exists()


def test_args_avec_suite_ajoutes_a_la_commande(multi, lancer):
    d = multi(
        suites={
            "A": suite("A", complet="sh -c 'echo \"$@\" > .git/args; cat A.out' x"),
            "B": suite("B"),
        }
    )
    r = lancer(d, "complet", "--suite", "A", "--", "-k", "motif")
    assert r.returncode == 0
    assert (d / ".git" / "args").read_text().split() == ["-k", "motif"]


def test_args_une_seule_suite_effectivement_lancee(multi, lancer, ecrit):
    d = multi(
        suites={
            "A": suite("A", delta="sh -c 'echo \"$@\" > .git/args; cat A.out' x"),
            "B": suite("B"),
        }
    )
    ecrit(d, {"src_A/a.py": "x\n"})
    r = lancer(d, "delta", "--", "-v")
    assert r.returncode == 0, r.stderr
    assert (d / ".git" / "args").read_text().split() == ["-v"]


# ---------------------------------------------------------------- 23. CI


def test_ci_deverse_seulement_le_journal_de_la_suite_rouge(multi, lancer):
    d = multi(fichiers={"A.out": PYTEST_ROUGE + "MARQUE_A\n", "B.out": PYTEST_VERT + "MARQUE_B\n"})
    r = lancer(d, "complet", env={"CI": "1"})
    assert r.returncode == 1
    assert "---- journal complet [A] ----" in r.stdout
    assert "MARQUE_A" in r.stdout and "MARQUE_B" not in r.stdout
    assert "journal complet [B]" not in r.stdout


def test_hors_ci_jamais_de_deversement(multi, lancer):
    d = multi(fichiers={"A.out": PYTEST_ROUGE + "MARQUE_A\n"})
    r = lancer(d, "complet")
    assert r.returncode == 1 and "MARQUE_A" not in r.stdout and "journal complet" not in r.stdout


# ---------------------------------------------------------------- 28-29. durees et alerte (en processus)


def appel(at, argv):
    try:
        code = at.main(argv)
    except SystemExit as e:
        code = e.code
    return 0 if code is None else code


@pytest.fixture
def en_processus(charger, monkeypatch, capsys):
    at = charger("modeles/atelier-tests.py", "atelier_tests_proc")

    def _run(d, argv, seuil_lents=None, seuil_alerte=None):
        monkeypatch.chdir(d)
        if seuil_lents is not None:
            monkeypatch.setattr(at, "SEUIL_LENTS", seuil_lents)
        if seuil_alerte is not None:
            monkeypatch.setattr(at, "SEUIL_ALERTE", seuil_alerte)
        code = appel(at, argv)
        return code, capsys.readouterr().out

    return at, _run, monkeypatch


def test_lents_trois_plus_longs_decroissants_meme_vert(multi, en_processus):
    _at, run, _ = en_processus
    d = multi(suites={"A": suite("A")}, fichiers={"A.out": PYTEST_DUREES})
    code, out = run(d, ["complet"], seuil_lents=0)
    assert code == 0 and "PASS" in out
    ligne = next(x for x in out.splitlines() if x.startswith("  lents     :"))
    assert ligne == (
        "  lents     : 9.0s tests/t.py::test_lent ; 5.0s tests/t.py::test_moyen ;"
        " 3.0s tests/t.py::test_petit"
    )


def test_lents_moins_de_trois_disponibles(multi, en_processus):
    _at, run, _ = en_processus
    sortie = "====== slowest 2 durations ======\n2.00s call     t.py::a\n1.00s call     t.py::b\n2 passed in 3s\n"
    d = multi(suites={"A": suite("A")}, fichiers={"A.out": sortie})
    _, out = run(d, ["complet"], seuil_lents=0)
    ligne = next(x for x in out.splitlines() if x.startswith("  lents     :"))
    assert ligne == "  lents     : 2.0s t.py::a ; 1.0s t.py::b"


def test_lents_durees_non_disponibles(multi, en_processus):
    _at, run, _ = en_processus
    d = multi(suites={"A": suite("A", sortie="generique")}, fichiers={"A.out": "rien\n"})
    _, out = run(d, ["complet"], seuil_lents=0)
    assert "  lents     : durees non disponibles (sortie 'generique')" in out


def test_lents_pytest_sans_durations_non_disponibles(multi, en_processus):
    _at, run, _ = en_processus
    d = multi(suites={"A": suite("A")})
    _, out = run(d, ["complet"], seuil_lents=0)
    assert "  lents     : durees non disponibles (sortie 'pytest')" in out


def test_pas_de_lents_sous_le_seuil(multi, en_processus):
    _at, run, _ = en_processus
    d = multi(suites={"A": suite("A")}, fichiers={"A.out": PYTEST_DUREES})
    _, out = run(d, ["complet"])
    assert "lents" not in out


def test_lents_a_plat_aussi(plat, en_processus):
    _at, run, _ = en_processus
    d = plat(fichiers={"sortie.txt": PYTEST_DUREES})
    _, out = run(d, ["complet"], seuil_lents=0)
    assert "  lents     : 9.0s tests/t.py::test_lent" in out


def test_constantes_du_contrat(charger):
    at = charger("modeles/atelier-tests.py", "atelier_tests_const")
    assert (at.SEUIL_LENTS, at.NB_LENTS, at.SEUIL_ALERTE) == (30, 3, 90)


def horloge(pas):
    t = {"v": 1000.0}

    def _time():
        t["v"] += pas
        return t["v"]

    return SimpleNamespace(time=_time, sleep=lambda s: None)


def test_alerte_deux_suites_de_50s_une_seule_ligne_en_dernier(multi, en_processus):
    at, run, mp = en_processus
    mp.setattr(at, "time", horloge(50.0))
    d = multi()
    code, out = run(d, ["complet"])
    assert code == 0
    lignes = out.splitlines()
    alertes = [x for x in lignes if "⚠" in x]
    assert len(alertes) == 1 and lignes[-1] == alertes[0]
    assert re.fullmatch(
        r"⚠ \d+\.\ds : le delai Bash est de 120 s — lancer en arriere-plan ou rendre la commande",
        alertes[0],
    )
    assert "100.0s" in alertes[0]  # somme des durees des suites (hypothese de l'implementeur)


def test_pas_d_alerte_a_90s_pile_ou_moins(multi, en_processus):
    at, run, mp = en_processus
    mp.setattr(at, "time", horloge(30.0))  # 2 suites x 30 s = 60 s
    _, out = run(multi(), ["complet"])
    assert "⚠" not in out


def test_alerte_vaut_meme_si_rien_n_est_long_par_suite(multi, en_processus):
    at, run, mp = en_processus
    mp.setattr(at, "time", horloge(50.0))
    _, out = run(multi(), ["complet"])
    assert (
        out.count("lents") == 2
    )  # chaque suite de 50 s >= 30 s annonce ses lents (non disponibles)


# ---------------------------------------------------------------- constats 6 a 11 (validation, exit 2)


def trace(nom="A"):
    return f"sh -c 'echo {nom} >> .git/trace'"


def refuse(d, r, motif=None):
    """exit 2, stderr prefixe, rien n'a tourne, aucun journal."""
    assert r.returncode == 2
    assert r.stderr.startswith("atelier-tests: ")
    assert motif is None or motif in r.stderr
    assert "TESTS" not in r.stdout
    assert not (d / ".git" / "trace").exists()
    assert journaux(d) == []


def test_suite_dupliquee_exit_2_aucune_execution(multi, lancer):
    # #6 : json.load gardait la derniere, la premiere (rouge) ne tournait pas
    brut = (
        '{"tests": {"ignorer": ["A.out", "B.out"], "branche_principale": "main", "suites": {'
        '"a": {"complet": "sh -c \'echo a >> .git/trace; exit 1\'"}, '
        '"a": {"complet": "sh -c \'echo a2 >> .git/trace\'"}, '
        '"b": {"complet": "sh -c \'echo b >> .git/trace\'"}'
        "}}}"
    )
    d = multi(manifeste=brut)
    refuse(d, lancer(d, "complet"), "a")


def test_doublon_sous_tests_en_forme_a_suites_exit_2(multi, lancer):
    # #13 : le refus des doublons vaut pour tout `tests` en forme a suites, pas
    # seulement pour les enfants de `suites`
    brut = (
        '{"tests": {"ignorer": ["A.out"], "branche_principale": "inexistante", '
        '"branche_principale": "main", "suites": {"a": {'
        '"complet": "sh -c \'exit 1\'", "complet": "sh -c \'echo ok\'"}}}}'
    )
    d = multi(manifeste=brut)
    refuse(d, lancer(d, "complet"))


def test_doublon_de_cle_a_plat_derniere_valeur_gagne(depot, lancer):
    # rétrocompat : en forme a plat, un doublon reste accepte (comme a HEAD)
    brut = (
        '{"tests": {"complet": "sh -c \'exit 1\'", "complet": "sh -c \'echo ok\'", '
        '"branche_principale": "main"}}'
    )
    d = depot({"LISEZMOI": "x\n"}, manifeste=brut)
    r = lancer(d, "complet")
    assert r.returncode == 0, r.stderr
    assert re.search(r"^TESTS complet : PASS", r.stdout, re.MULTILINE)
    assert "[" not in r.stdout


@pytest.mark.parametrize("vide", [" ", "\t", "  \n "])
def test_complet_blanc_exit_2(multi, lancer, vide):
    # #7 : `bash -lc " "` vaut 0, donc un PASS mensonger
    d = multi(suites={"A": suite("A", complet=vide), "B": suite("B", complet=trace("B"))})
    refuse(d, lancer(d, "complet"))


def test_complet_vide_exit_2(multi, lancer):
    d = multi(suites={"A": suite("A", complet=""), "B": suite("B", complet=trace("B"))})
    refuse(d, lancer(d, "complet"))


@pytest.mark.parametrize("vide", ["", " ", "\t"])
def test_mode_nomme_vide_ou_blanc_exit_2(multi, lancer, vide):
    # #7 / #8 : une cle de mode vide n'est ni absente (SANS OBJET) ni lancable
    d = multi(
        suites={
            "A": suite("A", rapide=vide, complet=trace("A")),
            "B": suite("B", rapide=trace("B")),
        }
    )
    refuse(d, lancer(d, "rapide"))
    # la validation est a la lecture du manifeste : elle vaut pour tout mode
    refuse(d, lancer(d, "complet"))


def test_suite_repetee_exit_2_aucune_execution(multi, lancer):
    # #9 : seule la derniere tournait, en silence
    d = multi(suites={"A": suite("A", complet=trace("A")), "B": suite("B", complet=trace("B"))})
    r = lancer(d, "complet", "--suite", "A", "--suite", "B")
    refuse(d, r, "--suite")


def test_suite_repetee_meme_nom_exit_2(multi, lancer):
    d = multi(suites={"A": suite("A", complet=trace("A")), "B": suite("B")})
    refuse(d, lancer(d, "complet", "--suite", "A", "--suite", "A"))


def test_sortie_inconnue_en_suites_exit_2(multi, lancer):
    # #11
    d = multi(suites={"A": suite("A", sortie="pytes", complet=trace("A")), "B": suite("B")})
    refuse(d, lancer(d, "complet"), "pytes")


def test_sortie_inconnue_a_plat_reste_acceptee(plat, lancer):
    # #11 : rétrocompat, la forme a plat ne change pas
    d = plat(tests={"sortie": "pytes"})
    r = lancer(d, "complet")
    assert r.returncode == 0
    assert "compte non reconnu" in r.stdout


# ---------------------------------------------------------------- #12 a #17 (adverse 1)


@pytest.mark.parametrize("valeur", ["exit 1", None])
def test_cle_suites_non_objet_reste_forme_a_plat(plat, lancer, valeur):
    # #12 : `suites` chaine ou null est une cle de mode / une donnee morte a plat
    d = plat(tests={"suites": valeur})
    r = lancer(d, "complet")
    assert r.returncode == 0, r.stderr
    assert re.search(r"^TESTS complet : PASS", r.stdout, re.MULTILINE)
    assert "[" not in r.stdout


def test_cle_suites_chaine_est_un_mode_a_plat(depot, lancer):
    d = depot(
        {"LISEZMOI": "x\n"}, manifeste={"tests": {"complet": "echo fine", "suites": "exit 1"}}
    )
    r = lancer(d, "complet")
    assert r.returncode == 0, r.stderr
    assert "TESTS complet : PASS" in r.stdout and "[" not in r.stdout


def test_suites_objet_vide_exit_2(depot, lancer):
    d = depot({"LISEZMOI": "x\n"}, manifeste={"tests": {"complet": "echo fine", "suites": {}}})
    refuse(d, lancer(d, "complet"))


DOUBLONS = {
    "suites": (
        '{"tests": {"ignorer": ["A.out"], "suites": {"rouge": {"complet": "sh -c \'echo r >> .git/trace\'"}}, '
        '"suites": {"verte": {"complet": "sh -c \'echo v >> .git/trace\'"}}}}'
    ),
    "tests": (
        '{"tests": {"suites": {"a": {"complet": "sh -c \'echo a >> .git/trace\'"}}}, '
        '"tests": {"suites": {"b": {"complet": "sh -c \'echo b >> .git/trace\'"}}}}'
    ),
    "complet": (
        '{"tests": {"suites": {"a": {"complet": "sh -c \'echo x >> .git/trace; exit 1\'", '
        '"complet": "sh -c \'echo y >> .git/trace\'"}}}}'
    ),
    "unites": (
        '{"tests": {"suites": {"a": {"complet": "sh -c \'echo a >> .git/trace\'", '
        '"delta": "sh -c \'echo d >> .git/trace\' # {cibles}", '
        '"unites": {"src/": "tests/", "src/": null}}}}}'
    ),
}


@pytest.mark.parametrize("cas", sorted(DOUBLONS))
@pytest.mark.parametrize("mode", ["complet", "delta"])
def test_doublon_en_forme_a_suites_exit_2_sans_execution(depot, lancer, ecrit, cas, mode):
    # #13 : suites / tests / complet / prefixe d'unites repetes
    d = depot({"src/m.py": "1\n", "tests/t.py": "1\n"}, manifeste=DOUBLONS[cas])
    ecrit(d, {"src/m.py": "2\n"})
    refuse(d, lancer(d, mode))


def test_delta_blanc_en_forme_a_suites_exit_2(multi, lancer, ecrit):
    # #14 : `" "` ferait un faux PASS (bash -lc " " vaut 0)
    d = multi(suites={"a": suite("a", delta=" "), "B": suite("B", complet=trace("B"))})
    ecrit(d, {"src_a/m.py": "2\n"})
    refuse(d, lancer(d, "delta"))
    refuse(d, lancer(d, "complet"))


@pytest.mark.parametrize("nom, code", [("x" * 64, 0), ("x" * 65, 2)])
def test_nom_de_suite_longueur_max(multi, lancer, nom, code):
    # #17 : "tests-<mode>.<nom>.log" doit tenir dans 255 ; 64 accepte, 65 refuse
    d = multi(suites={"a": suite("a", complet=trace("a")), nom: {"complet": "true"}})
    r = lancer(d, "complet")
    if code == 2:
        refuse(d, r)
        assert "Traceback" not in r.stderr
    else:
        assert r.returncode == 0, r.stderr
        assert len(blocs(r.stdout)) == 2


@pytest.mark.parametrize("n, code", [(64, 0), (65, 2)])
def test_cle_de_mode_longueur_max(multi, lancer, n, code):
    d = multi(suites={"a": suite("a", complet=trace("a"), **{"m" * n: "true"})})
    r = lancer(d, "complet")
    if code == 2:
        refuse(d, r)
        assert "Traceback" not in r.stderr
    else:
        assert r.returncode == 0, r.stderr


# ---------------------------------------------------------------- bords : profondeur, longueur en octets


def test_unites_imbriquees_sur_1100_niveaux_exit_2_sans_trace(multi, lancer):
    # #20 : doublons_sous recursif -> RecursionError, exit 1
    prof = {}
    for _ in range(1100):
        prof = {"x": prof}
    d = multi(suites={"A": suite("A", unites=prof)})
    r = lancer(d, "complet")
    assert r.returncode == 2 and journaux(d) == []
    assert r.stderr.startswith("atelier-tests: ")
    assert "Traceback" not in r.stderr


def test_json_tres_profond_exit_2_sans_trace(multi, lancer):
    # au-dela de la limite de recursion de json.load lui-meme
    d = multi()
    prof = 200_000
    (d / ".claude" / "project.json").write_text(
        '{"tests": {"suites": {"A": {"unites": ' + '{"x":' * prof + "{}" + "}" * prof + "}}}}"
    )
    r = lancer(d, "complet")
    assert r.returncode == 2
    assert "Traceback" not in r.stderr
    assert r.stderr.startswith("atelier-tests: ")
    assert "imbrication" in r.stderr


def test_cle_de_mode_cjk_64_caracteres_exit_2_avant_execution(multi, lancer):
    # #21 : 64 caracteres mais 192 octets > limite du nom de fichier
    mode = "漢" * 64
    d = multi(suites={"A": suite("A", **{mode: "true"}), "B": suite("B")})
    r = lancer(d, mode)
    assert r.returncode == 2 and journaux(d) == []
    assert "OSError" not in r.stderr and "Traceback" not in r.stderr
    assert r.stderr.startswith("atelier-tests: ")


def test_cle_de_mode_64_octets_ascii_accepte(multi, lancer):
    mode = "m" * 64
    d = multi(suites={"A": suite("A", **{mode: "true"}), "B": suite("B", **{mode: "true"})})
    r = lancer(d, mode)
    assert r.returncode == 0, r.stderr
