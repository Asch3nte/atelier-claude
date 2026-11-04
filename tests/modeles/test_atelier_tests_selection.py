"""Caracterisation de modeles/atelier-tests.py : selection du delta et correspondance.

Contrat : le delta part de la branche principale (merge-base), compte commits,
index, modifications et non suivis ; chaque fichier se rattache a l'unite du
prefixe le plus long ; `null` = pas de tests ; `tout_si` et fichier orphelin
escaladent en complet ; `ignorer` ecarte.
"""

import re

import pytest

CONF = {
    "delta": "pytest -q {cibles}",
    "branche_principale": "main",
    "unites": {"src/": "tests/", "src/x/": "tests/x/", "docs2/": None},
    "tout_si": ["pyproject.toml"],
    "ignorer": ["*.md", "agents/"],
}


@pytest.fixture
def at(charger):
    return charger("modeles/atelier-tests.py", "atelier_tests_sel")


@pytest.fixture
def dans_depot(depot, monkeypatch):
    def _f(fichiers=None):
        d = depot(fichiers or {"src/a.py": "a\n", "src/x/b.py": "b\n", "LISEZMOI": "x\n"})
        monkeypatch.chdir(d)
        return d

    return _f


# ---------------------------------------------------------------- correspond


@pytest.mark.parametrize(
    "chemin,motif,attendu",
    [
        ("agents/a.md", "agents/", True),
        ("x/agents/a.md", "agents/", False),  # prefixe de repertoire, pas sous-chaine
        ("docs/sous/a.md", "*.md", True),  # glob teste aussi sur le nom seul
        ("docs/a.txt", "docs/*.txt", True),
        ("a.txt", "docs/*.txt", False),
        ("pyproject.toml", "pyproject.toml", True),
        ("sous/pyproject.toml", "pyproject.toml", True),  # nom seul
    ],
)
def test_correspond(at, chemin, motif, attendu):
    assert at.correspond(chemin, motif) is attendu


# ---------------------------------------------------------------- selectionner


def test_rien_de_modifie_rend_rien_a_lancer(at, dans_depot):
    dans_depot()
    commande, desc, escalade = at.selectionner(CONF, None)
    assert commande is None and escalade is None
    assert re.fullmatch(r"aucun fichier modifie depuis main@[0-9a-f]{7}", desc)


def test_modification_non_commitee_vise_son_unite(at, dans_depot, ecrit):
    d = dans_depot()
    ecrit(d, {"src/a.py": "modifie\n"})
    commande, desc, escalade = at.selectionner(CONF, None)
    assert escalade is None
    assert commande == "pytest -q tests/"
    assert re.fullmatch(r"1 fichier\(s\) depuis main@[0-9a-f]{7} → tests/", desc)


def test_commits_de_la_branche_comptent(at, dans_depot, ecrit, git):
    d = dans_depot()
    git(d, "checkout", "-q", "-b", "lot")
    ecrit(d, {"src/a.py": "commite sur la branche\n"})
    git(d, "commit", "-qam", "lot")
    commande, _, escalade = at.selectionner(CONF, None)
    assert escalade is None and commande == "pytest -q tests/"


def test_fichier_non_suivi_compte(at, dans_depot, ecrit):
    d = dans_depot()
    ecrit(d, {"src/nouveau.py": "n\n"})
    assert at.selectionner(CONF, None)[0] == "pytest -q tests/"


def test_prefixe_le_plus_long_gagne(at, dans_depot, ecrit):
    d = dans_depot()
    ecrit(d, {"src/x/b.py": "modifie\n"})
    commande, desc, _ = at.selectionner(CONF, None)
    assert commande == "pytest -q tests/x/"
    assert desc.endswith("→ tests/x/")


def test_cibles_dedoublonnees_dans_l_ordre(at, dans_depot, ecrit):
    d = dans_depot({"src/a.py": "a\n", "src/c.py": "c\n", "src/x/b.py": "b\n"})
    ecrit(d, {"src/a.py": "1\n", "src/c.py": "2\n", "src/x/b.py": "3\n"})
    commande, desc, _ = at.selectionner(CONF, None)
    assert commande == "pytest -q tests/ tests/x/"
    assert desc.startswith("3 fichier(s) depuis ")


def test_unite_null_dit_sans_tests_et_ne_lance_rien(at, dans_depot, ecrit):
    d = dans_depot()
    ecrit(d, {"docs2/a.txt": "x\n"})
    commande, desc, escalade = at.selectionner(CONF, None)
    assert commande is None and escalade is None
    assert desc.endswith(" ; sans tests declares : docs2/")


def test_unite_null_avec_une_autre_cible(at, dans_depot, ecrit):
    d = dans_depot()
    ecrit(d, {"docs2/a.txt": "x\n", "src/a.py": "m\n"})
    commande, desc, _ = at.selectionner(CONF, None)
    assert commande == "pytest -q tests/"
    assert "sans tests declares : docs2/ → tests/" in desc


def test_tout_si_escalade(at, dans_depot, ecrit):
    d = dans_depot()
    ecrit(d, {"pyproject.toml": "[x]\n", "src/a.py": "m\n"})
    commande, desc, escalade = at.selectionner(CONF, None)
    assert commande is None
    assert escalade == "pyproject.toml touche (tout_si : pyproject.toml)"
    assert re.fullmatch(r"main@[0-9a-f]{7}", desc)


def test_orphelin_escalade(at, dans_depot, ecrit):
    d = dans_depot()
    ecrit(d, {"ailleurs.py": "x\n", "src/a.py": "m\n"})
    commande, _, escalade = at.selectionner(CONF, None)
    assert commande is None
    assert escalade == "fichier(s) rattache(s) a aucune unite : ailleurs.py"


def test_orphelins_plus_de_cinq_tronques(at, dans_depot, ecrit):
    d = dans_depot()
    ecrit(d, {f"o{i}.py": "x\n" for i in range(7)})
    escalade = at.selectionner(CONF, None)[2]
    assert escalade == (
        "fichier(s) rattache(s) a aucune unite : o0.py, o1.py, o2.py, o3.py, o4.py …"
    )


def test_ignorer_ecarte_glob_et_prefixe(at, dans_depot, ecrit):
    d = dans_depot()
    ecrit(d, {"docs/sous/a.md": "x\n", "agents/z.txt": "y\n"})
    commande, desc, escalade = at.selectionner(CONF, None)
    # Ignores, ils ne sont ni orphelins ni cibles ; ils restent dans le compte.
    assert commande is None and escalade is None
    assert desc.startswith("2 fichier(s) depuis main@")


def test_ignorer_passe_avant_tout_si(at, dans_depot, ecrit):
    d = dans_depot()
    conf = dict(CONF, tout_si=["*.md"])
    ecrit(d, {"note.md": "x\n"})
    assert at.selectionner(conf, None)[2] is None


def test_delta_absent_escalade(at, dans_depot, ecrit):
    d = dans_depot()
    ecrit(d, {"src/a.py": "m\n"})
    conf = {k: v for k, v in CONF.items() if k != "delta"}
    assert at.selectionner(conf, None)[2] == "tests.delta absent du manifeste"


def test_gabarit_fichiers_cite_les_chemins(at, dans_depot, ecrit):
    d = dans_depot()
    ecrit(d, {"src/a b.py": "x\n", "src/a.py": "m\n", "note.md": "ignore\n"})
    conf = dict(CONF, delta="lint {fichiers} -- {cibles}")
    assert at.selectionner(conf, None)[0] == "lint 'src/a b.py' src/a.py -- tests/"


def test_depuis_explicite(at, dans_depot, ecrit, git):
    d = dans_depot()
    premier = git(d, "rev-parse", "HEAD")
    ecrit(d, {"src/a.py": "m\n"})
    git(d, "commit", "-qam", "deux")
    commande, desc, _ = at.selectionner(CONF, premier)
    assert commande == "pytest -q tests/"
    assert desc.startswith(f"1 fichier(s) depuis {premier} ")


def test_depuis_inexistant_ignore_les_commits(at, dans_depot, ecrit, git):
    # CARACTERISATION: comportement douteux — une reference --depuis mal tapee fait
    # echouer `git diff` en silence : les changements commites disparaissent du
    # delta, qui rend « RIEN A LANCER » (faux vert) au lieu d'une erreur d'usage.
    d = dans_depot()
    git(d, "checkout", "-q", "-b", "lot")
    ecrit(d, {"src/a.py": "m\n"})
    git(d, "commit", "-qam", "lot")
    commande, desc, escalade = at.selectionner(CONF, "ref-inexistante")
    assert (commande, escalade) == (None, None)
    assert desc == "aucun fichier modifie depuis ref-inexistante"


def test_branche_principale_introuvable(at, dans_depot, ecrit):
    d = dans_depot()
    ecrit(d, {"src/a.py": "m\n"})
    conf = dict(CONF, branche_principale="tronc")
    commande, desc, _ = at.selectionner(conf, None)
    # Base HEAD : le non commite reste vu.
    assert commande == "pytest -q tests/"
    assert "depuis HEAD (branche 'tronc' introuvable) →" in desc


def test_repli_sur_origin(at, dans_depot, ecrit, git):
    d = dans_depot()
    git(d, "update-ref", "refs/remotes/origin/tronc", "HEAD")
    ecrit(d, {"src/a.py": "m\n"})
    desc = at.selectionner(dict(CONF, branche_principale="tronc"), None)[1]
    assert re.match(r"1 fichier\(s\) depuis origin/tronc@[0-9a-f]{7} ", desc)


def test_branche_principale_par_defaut_main(at, dans_depot):
    dans_depot()
    conf = {k: v for k, v in CONF.items() if k != "branche_principale"}
    assert at.selectionner(conf, None)[1].startswith("aucun fichier modifie depuis main@")
