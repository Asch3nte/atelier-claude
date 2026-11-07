"""Caracterisation de modeles/atelier-tests.py : selection du delta et correspondance.

Contrat : le delta part de la branche principale (merge-base), compte commits,
index, modifications et non suivis ; chaque fichier se rattache a l'unite du
prefixe le plus long ; `null` = pas de tests ; `tout_si` et fichier orphelin
escaladent en complet ; `ignorer` ecarte.
"""

import re
import subprocess
import sys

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


def test_depuis_inexistant_refuse_au_lieu_de_perdre_les_commits(at, dans_depot, ecrit, git, capsys):
    # [F1] un `git diff` en echec rendait « aucun fichier modifie » : faux vert.
    d = dans_depot()
    git(d, "checkout", "-q", "-b", "lot")
    ecrit(d, {"src/a.py": "m\n"})
    git(d, "commit", "-qam", "lot")
    with pytest.raises(SystemExit) as e:
        at.selectionner(CONF, "ref-inexistante")
    assert e.value.code == 2
    assert "ref-inexistante" in capsys.readouterr().err


# ---------------------------------------------- [G4] pas de merge-base : escalade en complet


@pytest.fixture
def cli(racine):
    script = racine / "modeles" / "atelier-tests.py"

    def _cli(cwd, *args):
        return subprocess.run(
            [sys.executable, str(script), *args],
            check=False,
            cwd=cwd,
            capture_output=True,
            text=True,
        )

    return _cli


def tests_plats(branche="tronc", **kw):
    """Le complet et le delta laissent chacun leur marque : on voit lequel a tourne."""
    conf = {
        "complet": "touch complet.txt",
        "delta": "touch delta.txt # {cibles}",
        "branche_principale": branche,
        "unites": {"src/": "tests/"},
    }
    conf.update(kw)
    return {k: v for k, v in conf.items() if v is not None}


def tests_a_suites(branche="tronc"):
    def s(nom):
        return {
            "complet": f"touch complet-{nom}.txt",
            "delta": f"touch delta-{nom}.txt # {{cibles}}",
            "unites": {"src/": "tests/"},
        }

    return {"suites": {"A": s("A"), "B": s("B")}, "branche_principale": branche}


def amene(d, etat, ecrit, git):
    """`commite` et `propre` laissent l'arbre propre : aucun fichier ne trahit le lot."""
    if etat == "propre":
        return
    git(d, "checkout", "-q", "-b", "lot")
    ecrit(d, {"src/a.py": "m\n"})
    if etat == "commite":
        git(d, "commit", "-qam", "lot")


ETATS_LOT = ["propre", "modifie", "commite"]


@pytest.mark.parametrize("etat", ETATS_LOT)
def test_branche_principale_introuvable(cli, depot, ecrit, git, etat):
    # Partir de HEAD oubliait les commits du lot : « rien a lancer » sur un lot commite.
    d = depot({"src/a.py": "a\n"}, manifeste={"tests": tests_plats()})
    amene(d, etat, ecrit, git)
    r = cli(d, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "delta → COMPLET" in r.stdout and "'tronc'" in r.stdout, r.stdout
    assert "RIEN A LANCER" not in r.stdout
    assert (d / "complet.txt").exists()
    assert not (d / "delta.txt").exists()


def test_branche_principale_introuvable_liste(cli, depot, ecrit, git):
    d = depot({"src/a.py": "a\n"}, manifeste={"tests": tests_plats()})
    amene(d, "commite", ecrit, git)
    r = cli(d, "delta", "--liste")
    assert r.returncode == 0, r.stderr
    commande, selection = r.stdout.splitlines()
    assert commande == "commande  : touch complet.txt"
    assert selection.startswith("selection : delta → COMPLET : ") and "'tronc'" in selection
    assert not (d / "complet.txt").exists()


@pytest.mark.parametrize("etat", ETATS_LOT)
def test_branche_principale_introuvable_forme_a_suites(cli, depot, ecrit, git, etat):
    d = depot({"src/a.py": "a\n"}, manifeste={"tests": tests_a_suites()})
    amene(d, etat, ecrit, git)
    r = cli(d, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("delta → COMPLET") == 2, r.stdout
    assert r.stdout.count("'tronc'") == 2, r.stdout
    assert "RIEN A LANCER" not in r.stdout
    for nom in "AB":
        assert (d / f"complet-{nom}.txt").exists()
        assert not (d / f"delta-{nom}.txt").exists()


def test_branche_principale_introuvable_une_suite_demandee(cli, depot, ecrit, git):
    d = depot({"src/a.py": "a\n"}, manifeste={"tests": tests_a_suites()})
    amene(d, "commite", ecrit, git)
    r = cli(d, "delta", "--suite", "A")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "delta → COMPLET" in r.stdout and "'tronc'" in r.stdout, r.stdout
    assert (d / "complet-A.txt").exists()
    assert not (d / "complet-B.txt").exists()


@pytest.fixture
def clone_superficiel(depot, ecrit, git, tmp_path):
    """Clone CI : la seule pointe du lot, dont les parents manquent. `avec_origin` y
    ajoute la pointe de main : la reference existe, et merge-base echoue quand meme."""

    def _clone(tests, avec_origin):
        o = depot({"src/a.py": "a\n"}, manifeste={"tests": tests}, nom="origine")
        git(o, "checkout", "-q", "-b", "lot")
        ecrit(o, {"src/a.py": "m\n"})
        git(o, "commit", "-qam", "lot")
        c = tmp_path / "clone"
        url = f"file://{o}"
        git(tmp_path, "clone", "-q", "--depth", "1", "--branch", "lot", url, str(c))
        if avec_origin:
            git(c, "fetch", "-q", "--depth", "1", "origin", "main:refs/remotes/origin/main")
        return c

    return _clone


@pytest.mark.parametrize("avec_origin", [True, False], ids=["origin-sans-ancetre", "origin-absent"])
def test_clone_superficiel_escalade(cli, clone_superficiel, avec_origin):
    c = clone_superficiel(tests_plats(branche="main"), avec_origin)
    r = cli(c, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "delta → COMPLET" in r.stdout and "'main'" in r.stdout, r.stdout
    assert "RIEN A LANCER" not in r.stdout
    assert (c / "complet.txt").exists()


@pytest.mark.parametrize("avec_origin", [True, False], ids=["origin-sans-ancetre", "origin-absent"])
def test_clone_superficiel_forme_a_suites_escalade(cli, clone_superficiel, avec_origin):
    c = clone_superficiel(tests_a_suites(branche="main"), avec_origin)
    r = cli(c, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("delta → COMPLET") == 2, r.stdout
    assert r.stdout.count("'main'") == 2, r.stdout
    assert (c / "complet-A.txt").exists() and (c / "complet-B.txt").exists()


def test_escalade_prend_le_repli_de_complet(cli, depot, ecrit, git):
    m = {"tests": tests_plats(complet=None), "commandes": {"test": "touch repli.txt"}}
    d = depot({"src/a.py": "a\n"}, manifeste=m)
    amene(d, "commite", ecrit, git)
    r = cli(d, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "delta → COMPLET" in r.stdout and "'tronc'" in r.stdout, r.stdout
    assert (d / "repli.txt").exists()


@pytest.mark.parametrize("liste", [[], ["--liste"]], ids=["lance", "liste"])
@pytest.mark.parametrize(
    "commandes",
    [{}, {"test": "python3 .githooks/atelier-tests.py complet"}],
    ids=["sans-repli", "repli-qui-boucle"],
)
def test_escalade_sans_complet_ni_repli_exit_2(cli, depot, ecrit, git, commandes, liste):
    m = {"tests": tests_plats(complet=None), "commandes": commandes}
    d = depot({"src/a.py": "a\n"}, manifeste=m)
    amene(d, "commite", ecrit, git)
    r = cli(d, "delta", *liste)
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert "Traceback" not in r.stderr
    assert len(r.stderr.strip().splitlines()) == 1, r.stderr
    assert "complet" in r.stderr
    assert "RIEN A LANCER" not in r.stdout
    assert not (d / "delta.txt").exists()


def test_depuis_explicite_sans_branche_principale_n_escalade_pas(cli, depot, ecrit, git):
    # La base est donnee : l'absence de la branche principale ne la regarde pas.
    d = depot({"src/a.py": "a\n"}, manifeste={"tests": tests_plats()})
    amene(d, "commite", ecrit, git)
    r = cli(d, "delta", "--depuis", "HEAD~1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "COMPLET" not in r.stdout
    assert (d / "delta.txt").exists()
    assert not (d / "complet.txt").exists()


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


# ---------------------------------------------- [G3] renommage : origine et arrivee

UNITES_AB = {"a/": "tests/a/", "b/": "tests/b/"}
LONG = "une\ndeux\ntrois\nquatre\ncinq\nsix\n"


def renomme(d, ecrit, git, origine, arrivee, etat, retouche):
    git(d, "checkout", "-q", "-b", "lot")
    (d / arrivee).parent.mkdir(parents=True, exist_ok=True)
    git(d, "mv", origine, arrivee)
    if retouche:  # assez semblable pour que git y voie encore un renommage
        ecrit(d, {arrivee: LONG + "sept\n"})
        git(d, "add", arrivee)
    if etat == "commite":
        git(d, "commit", "-qm", "renommage")


@pytest.mark.parametrize("retouche", [False, True], ids=["pur", "retouche"])
@pytest.mark.parametrize("etat", ["indexe", "commite"])
def test_renommage_entre_unites_lance_les_deux(at, dans_depot, ecrit, git, etat, retouche):
    d = dans_depot({"a/f.py": LONG, "b/g.py": "g\n"})
    renomme(d, ecrit, git, "a/f.py", "b/f.py", etat, retouche)
    commande = at.selectionner(dict(CONF, unites=UNITES_AB), None)[0]
    assert sorted(commande.split()[2:]) == ["tests/a/", "tests/b/"], commande


def test_renommage_vers_une_unite_sans_tests_lance_l_origine(at, dans_depot, ecrit, git):
    d = dans_depot({"src/f.py": LONG})
    renomme(d, ecrit, git, "src/f.py", "docs2/f.py", "indexe", False)
    assert at.selectionner(CONF, None)[0] == "pytest -q tests/"


def test_renommage_entre_unites_forme_a_suites_lance_les_deux(cli, depot, ecrit, git):
    def s(unite):
        return {"complet": "true", "delta": "true {cibles}", "unites": {unite: "t/" + unite}}

    m = {"tests": {"suites": {"A": s("a/"), "B": s("b/")}, "branche_principale": "main"}}
    d = depot({"a/f.py": LONG, "b/g.py": "g\n"}, manifeste=m)
    renomme(d, ecrit, git, "a/f.py", "b/f.py", "commite", False)
    r = cli(d, "delta", "--liste")
    assert r.returncode == 0, r.stderr
    assert "commande  [A] : true t/a/" in r.stdout.splitlines()
    assert "commande  [B] : true t/b/" in r.stdout.splitlines()


# ---------------------------------------------- [F7] noms que git met entre guillemets

NOMS = [
    pytest.param("src/é.py", id="non-ascii"),
    pytest.param("src/日本語/ü.py", id="non-ascii-dossier"),
    pytest.param("src/a b.py", id="espace"),
    pytest.param('src/a"b.py', id="guillemet"),
    pytest.param("src/a\nb.py", id="saut-de-ligne"),
    pytest.param("src/a\\b.py", id="antislash"),
]


@pytest.mark.parametrize("quote_path", ["true", "false"])
@pytest.mark.parametrize("etat", ["suivi", "nouveau", "indexe"])
@pytest.mark.parametrize("nom", NOMS)
def test_nom_rattache_a_son_unite_sans_escalade(at, dans_depot, ecrit, git, nom, etat, quote_path):
    d = dans_depot({"src/a.py": "a\n", nom: "x\n"} if etat == "suivi" else None)
    git(d, "config", "core.quotePath", quote_path)
    ecrit(d, {nom: "modifie\n"})
    if etat == "indexe":
        git(d, "add", "--", nom)
    assert at.fichiers_touches("main") == [nom]
    commande, _, escalade = at.selectionner(CONF, None)
    assert escalade is None
    assert commande == "pytest -q tests/"


@pytest.mark.parametrize("quote_path", ["true", "false"])
def test_nom_non_ascii_rattache_a_l_unite_du_prefixe_le_plus_long(
    at, dans_depot, ecrit, git, quote_path
):
    d = dans_depot()
    git(d, "config", "core.quotePath", quote_path)
    ecrit(d, {"src/x/é.py": "x\n"})
    assert at.selectionner(CONF, None)[0] == "pytest -q tests/x/"


@pytest.mark.parametrize("quote_path", ["true", "false"])
def test_nom_non_ascii_ecarte_par_ignorer(at, dans_depot, ecrit, git, quote_path):
    d = dans_depot()
    git(d, "config", "core.quotePath", quote_path)
    ecrit(d, {"é è/note à lire.md": "x\n"})
    commande, _, escalade = at.selectionner(CONF, None)
    assert (commande, escalade) == (None, None)


@pytest.mark.parametrize("quote_path", ["true", "false"])
def test_nom_non_ascii_sans_unite_escalade_toujours(at, dans_depot, ecrit, git, quote_path):
    # L'escalade reste due quand le fichier n'a vraiment pas d'unite.
    d = dans_depot()
    git(d, "config", "core.quotePath", quote_path)
    ecrit(d, {"ailleurs/é.py": "x\n"})
    assert "ailleurs/é.py" in at.selectionner(CONF, None)[2]


# ------------------------------------------------- [H3] sous-module ignore=all


def test_h3_bump_de_sous_module_ignore_all_n_est_pas_rien_a_lancer(at, dans_depot, git, depot):
    sub = depot({"s.txt": "1\n"}, nom="amont")
    d = dans_depot({"src/a.py": "a\n"})
    # Le protocole `file` est refuse par defaut : il faut l'autoriser pour monter le sous-module.
    git(d, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "src/sub")
    git(d, "config", "-f", ".gitmodules", "submodule.src/sub.ignore", "all")
    git(d, "config", "submodule.src/sub.ignore", "all")
    git(d, "add", "-A")
    git(d, "commit", "-qm", "ajout sous-module")
    git(d, "checkout", "-q", "-b", "lot")
    (d / "src" / "sub" / "s.txt").write_text("1\n2\n")
    git(d / "src" / "sub", "commit", "-qam", "bump")
    # `git add` ignore un sous-module en ignore=all : on pose le gitlink a la main.
    sha = git(d / "src" / "sub", "rev-parse", "HEAD")
    git(d, "update-index", "--cacheinfo", f"160000,{sha},src/sub")
    git(d, "commit", "-qm", "bump")
    commande, desc, escalade = at.selectionner(CONF, None)
    assert commande is not None or escalade is not None, desc
    assert "aucun fichier modifie" not in desc
