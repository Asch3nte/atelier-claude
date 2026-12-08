"""Caracterisation de outils/triage-risque.py.

Contrat : niveau 0/1/2 et budget de passes adverses (2, ou 3 si concurrence/temps
se combinent a entree-tierce/invariant) a partir des lignes ajoutees du code de
production (bancs, commentaires, non-code, module de tests ignores) et des
`zones_de_risque` du manifeste ; code 0, ou 2 si git ou le manifeste echouent.
"""

import os
import subprocess
import sys

import pytest

N0 = "niveau 0 — les portes seules — passes adverses : 0"


@pytest.fixture
def triage(racine):
    script = racine / "outils" / "triage-risque.py"

    def _triage(cwd, *args):
        return subprocess.run(
            [sys.executable, str(script), *args],
            check=False,
            cwd=cwd,
            capture_output=True,
            text=True,
        )

    return _triage


@pytest.fixture
def projet(depot):
    def _projet(manifeste=None):
        return depot({"src/a.rs": "fn a() {}\n", "LISEZMOI": "x\n"}, manifeste=manifeste)

    return _projet


def lignes(r):
    assert r.returncode == 0, r.stderr
    return r.stdout.splitlines()


def test_rien_ajoute(triage, projet):
    assert lignes(triage(projet(), "--base", "HEAD")) == [N0]


def test_niveau_2_concurrence(triage, projet, ecrit):
    d = projet()
    ecrit(d, {"src/a.rs": "fn a() {}\nlet m = Mutex::new(0);\n"})
    assert lignes(triage(d, "--base", "HEAD")) == [
        "niveau 2 — relecture normale, puis adverse — passes adverses : 2",
        "  [2] concurrence (1)",
        "      src/a.rs:2  Mutex",
    ]


def test_aggravant_budget_3(triage, projet, ecrit):
    d = projet()
    ecrit(d, {"src/a.rs": "fn a() {}\nlet m = Mutex::new(0);\nlet s = TcpStream::connect(x);\n"})
    sortie = lignes(triage(d, "--base", "HEAD"))
    assert sortie[0] == "niveau 2 — relecture normale, puis adverse — passes adverses : 3"
    # Tri : niveau decroissant, puis nom.
    assert [s for s in sortie if s.startswith("  [")] == [
        "  [2] concurrence (1)",
        "  [2] entree-tierce (1)",
    ]


def test_niveau_1(triage, projet, ecrit):
    d = projet()
    ecrit(d, {"src/a.rs": "fn a() {}\nlet v = x.unwrap();\n"})
    assert lignes(triage(d, "--base", "HEAD")) == [
        "niveau 1 — relecture normale — passes adverses : 0",
        "  [1] panique (1)",
        "      src/a.rs:2  .unwrap()",
    ]


@pytest.mark.parametrize(
    "fichiers",
    [
        {"tests/t.rs": "Mutex\n"},
        {"src/a_test.go": "Mutex\n"},
        {"src/conftest.py": "Mutex\n"},
        {"docs/a.md": "Mutex\n"},
        {"src/a.rs": "fn a() {}\n// Mutex en commentaire\n"},
        {"src/a.rs": "fn a() {}\n#[cfg(test)]\nmod tests {\n  Mutex\n}\n"},
    ],
)
def test_ignores(triage, projet, ecrit, fichiers):
    d = projet()
    ecrit(d, fichiers)
    assert lignes(triage(d, "--base", "HEAD")) == [N0]


def test_fichier_non_suivi_numerote_depuis_1(triage, projet, ecrit):
    d = projet()
    ecrit(d, {"src/neuf.py": "x = 1\nexcept Exception:\n"})
    assert "      src/neuf.py:2  except Exception" in lignes(triage(d, "--base", "HEAD"))


def test_fichier_supprime(triage, projet, git):
    d = projet()
    git(d, "rm", "-q", "src/a.rs")
    assert lignes(triage(d, "--base", "HEAD")) == [N0]


def test_trois_occurrences_sauf_tout(triage, projet, ecrit):
    d = projet()
    ecrit(d, {"src/a.rs": "fn a() {}\n" + "x.unwrap();\n" * 5})
    court = lignes(triage(d, "--base", "HEAD"))
    assert "  [1] panique (5)" in court
    assert sum(1 for s in court if s.startswith("      src/a.rs:")) == 3
    tout = lignes(triage(d, "--base", "HEAD", "--tout"))
    assert sum(1 for s in tout if s.startswith("      src/a.rs:")) == 5


def test_zone_de_risque_du_manifeste(triage, projet, ecrit):
    m = {
        "zones_de_risque": [
            {"chemins": ["src/*"], "signaux": ["invariant"], "raison": "parce que"},
            {"chemins": ["src/*"], "niveau": 1, "raison": "sans signaux"},
            {"chemins": ["autre/*"], "signaux": ["jamais"]},
        ]
    }
    d = projet(manifeste=m)
    ecrit(d, {"src/a.rs": "fn a() {}\nlet x = 1;\n"})
    assert lignes(triage(d, "--base", "HEAD")) == [
        "niveau 2 — relecture normale, puis adverse — passes adverses : 2",
        "  [2] invariant (1)",
        "      src/a.rs  parce que",
        "  [1] zone (1)",
        "      src/a.rs  sans signaux",
    ]


def test_zone_sans_ligne_de_production(triage, projet, ecrit):
    d = projet(manifeste={"zones_de_risque": [{"chemins": ["src/*"], "signaux": ["invariant"]}]})
    ecrit(d, {"src/a.rs": "fn a() {}\n// commentaire\n"})
    assert lignes(triage(d, "--base", "HEAD")) == [N0]


def test_zone_invariant_et_temps_budget_3(triage, projet, ecrit):
    d = projet(manifeste={"zones_de_risque": [{"chemins": ["src/*"], "signaux": ["invariant"]}]})
    ecrit(d, {"src/a.rs": "fn a() {}\nsleep(1);\n"})
    assert lignes(triage(d, "--base", "HEAD"))[0].endswith("passes adverses : 3")


def test_base_par_defaut_origin_branche_du_manifeste(triage, projet, ecrit, git):
    d = projet(manifeste={"tests": {"branche_principale": "tronc"}})
    git(d, "update-ref", "refs/remotes/origin/tronc", "HEAD")
    ecrit(d, {"src/a.rs": "fn a() {}\nx.unwrap();\n"})
    assert lignes(triage(d))[0] == "niveau 1 — relecture normale — passes adverses : 0"


def test_sans_origin_exit_2(triage, projet):
    r = triage(projet())
    assert r.returncode == 2
    assert r.stderr.startswith("triage-risque: git merge-base origin/main HEAD : ")


def test_base_inconnue_exit_2(triage, projet):
    r = triage(projet(), "--base", "nulle-part")
    assert r.returncode == 2
    assert "Traceback" not in r.stderr
    erreur = r.stderr.strip().splitlines()
    assert len(erreur) == 1, r.stderr
    assert erreur[0].startswith("triage-risque: ") and "nulle-part" in erreur[0]
    assert r.stdout == ""


@pytest.fixture
def projet_zone_commitee(projet, ecrit, git):
    """Depot dont le 2e commit touche une zone de niveau 2 (Mutex)."""
    d = projet()
    git(d, "checkout", "-q", "-b", "lot")  # `main` reste le point de depart du lot
    ecrit(d, {"src/a.rs": "fn a() {}\nlet m = Mutex::new(0);\n"})
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "zone")
    return d


@pytest.mark.parametrize("base", ["src/a.rs", "--cached", "--", "nulle-part"])
def test_base_non_reference_exit_2(triage, projet_zone_commitee, base):
    # [G9] une base qui n'est pas une reference (fichier suivi, option, `--`,
    # inexistante) est une erreur d'entree : jamais un niveau 0 silencieux.
    r = triage(projet_zone_commitee, "--base", base)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "Traceback" not in r.stderr
    erreur = r.stderr.strip().splitlines()
    assert len(erreur) == 1, r.stderr
    assert erreur[0].startswith("triage-risque: ") and base in erreur[0]
    assert "niveau" not in r.stdout


@pytest.mark.parametrize("base", ["main", "HEAD~1"])
def test_base_valide_niveau_de_la_zone(triage, projet_zone_commitee, base):
    sortie = lignes(triage(projet_zone_commitee, "--base", base))
    assert sortie[0] == "niveau 2 — relecture normale, puis adverse — passes adverses : 2"


def test_manifeste_illisible_exit_2(triage, projet):
    r = triage(projet(manifeste="{oups"), "--base", "HEAD")
    assert r.returncode == 2
    assert r.stderr.startswith("triage-risque: ")
    assert r.stdout == ""


@pytest.mark.parametrize("texte", ["[]", "null", "3", '"x"'])
def test_manifeste_non_objet(triage, projet, texte):
    # [F2] convention d'erreur d'entree : code 2, une ligne, pas de trace.
    r = triage(projet(manifeste=texte), "--base", "HEAD")
    assert r.returncode == 2
    assert "Traceback" not in r.stderr
    assert len(r.stderr.strip().splitlines()) == 1
    assert r.stderr.startswith("triage-risque: manifeste illisible")
    assert r.stdout == ""


@pytest.mark.parametrize("args", [["--inconnu"], ["--base"]])
def test_usage_exit_2(triage, projet, args):
    r = triage(projet(), *args)
    assert r.returncode == 2
    assert r.stderr.startswith("    triage-risque.py [--base REV] [--tout]\n")
    assert r.stdout == ""


# ------------------------------------------------- [G2] noms que git met entre guillemets

N2 = "niveau 2 — relecture normale, puis adverse — passes adverses : 2"
ZONE = {"zones_de_risque": [{"chemins": ["src/*"], "signaux": ["invariant"], "raison": "sensible"}]}
NON_UTF8 = os.fsdecode(b"src/\xff.py")
NOMS = [
    pytest.param("src/é.py", id="non-ascii"),
    pytest.param("src/a b.py", id="espace"),
    pytest.param('src/a"b.py', id="guillemet"),
    pytest.param("src/a\\b.py", id="antislash"),
    pytest.param("src/a\nb.py", id="saut-de-ligne"),
    pytest.param("src/[ab].py", id="glob-classe"),
    pytest.param("src/*.py", id="glob-etoile"),
    pytest.param(NON_UTF8, id="non-utf8"),
]


def affiche(nom):
    """Ce que la sortie peut montrer du nom : l'octet invalide y est remplace."""
    return nom.encode("utf-8", "replace").decode()


def zone_touchee(r, nom):
    assert lignes(r)[0] == N2
    assert "  [2] invariant (1)" in r.stdout, r.stdout
    assert f"      {affiche(nom)}  sensible" in r.stdout, r.stdout


@pytest.mark.parametrize("quote_path", ["true", "false"])
@pytest.mark.parametrize("etat", ["suivi", "nouveau", "indexe"])
@pytest.mark.parametrize("nom", NOMS)
def test_nom_dans_une_zone_compte_au_niveau_2(triage, depot, ecrit, git, nom, etat, quote_path):
    f = {"src/a.py": "a = 1\n"}
    if etat == "suivi":
        f[nom] = "x = 1\n"
    d = depot(f, manifeste=ZONE)
    git(d, "config", "core.quotePath", quote_path)
    ecrit(d, {nom: "x = 1\ny = 2\n"})
    if etat == "indexe":
        git(d, "add", "-A")
    zone_touchee(triage(d, "--base", "HEAD"), nom)


@pytest.mark.parametrize("etat", ["suivi", "nouveau"])
@pytest.mark.parametrize("nom", ["src/latin.py", NON_UTF8], ids=["nom-ascii", "nom-non-utf8"])
def test_contenu_non_utf8_compte_et_garde_ses_lignes(triage, depot, ecrit, git, nom, etat):
    d = depot({nom: "x = 1\n"} if etat == "suivi" else {"src/a.py": "a\n"})
    ecrit(d, {nom: b"x = 1\nm = Mutex() # \xff\n"})
    r = triage(d, "--base", "HEAD")
    assert lignes(r)[0] == N2
    assert f"      {affiche(nom)}:2  Mutex" in r.stdout, r.stdout


@pytest.mark.parametrize("etat", ["indexe", "commite"])
@pytest.mark.parametrize(
    "origine, arrivee",
    [
        pytest.param("src/é.py", "src/ü.py", id="dans-la-zone"),
        pytest.param("hors/é.py", "src/é.py", id="vers-la-zone"),
        pytest.param("src/a.py", "src/b.py", id="ascii"),
    ],
)
def test_renommage_pur_compte(triage, depot, git, origine, arrivee, etat):
    d = depot({origine: "x = 1\ny = 2\nz = 3\n"}, manifeste=ZONE)
    base = git(d, "rev-parse", "HEAD")
    (d / arrivee).parent.mkdir(exist_ok=True)
    git(d, "mv", origine, arrivee)
    if etat == "commite":
        git(d, "commit", "-qm", "renommage")
    zone_touchee(triage(d, "--base", base), arrivee)


def test_nom_en_forme_de_motif_ne_ramasse_pas_ses_voisins(triage, depot, ecrit):
    # Lu comme un motif, `src/[ab].py` prendrait aussi les lignes de `src/a.py`.
    d = depot({"src/[ab].py": "x = 1\n", "src/a.py": "a = 1\n"})
    ecrit(d, {"src/[ab].py": "x = 1\ny = 2\n", "src/a.py": "a = 1\nm = Mutex()\n"})
    r = triage(d, "--base", "HEAD")
    assert "  [2] concurrence (1)" in r.stdout, r.stdout
    assert "      src/a.py:2  Mutex" in r.stdout, r.stdout


def test_suppression_ne_compte_pas(triage, depot, git):
    d = depot({"src/é.py": "x = 1\n"}, manifeste=ZONE)
    git(d, "rm", "-q", "src/é.py")
    assert lignes(triage(d, "--base", "HEAD")) == [N0]


def test_lignes_retirees_seules_ne_comptent_pas(triage, depot, ecrit):
    d = depot({"src/é.py": "x = 1\ny = 2\n"}, manifeste=ZONE)
    ecrit(d, {"src/é.py": "x = 1\n"})
    assert lignes(triage(d, "--base", "HEAD")) == [N0]


def test_ligne_ajoutee_qui_ressemble_a_un_en_tete(triage, depot, ecrit):
    # Dans le patch, elle commence par `+++ ` : ni un fichier, ni une ligne perdue.
    d = depot({"src/a.rs": "fn a() {}\n"})
    ecrit(d, {"src/a.rs": "fn a() {}\n++ b/Mutex\n"})
    assert "      src/a.rs:2  Mutex" in triage(d, "--base", "HEAD").stdout


def test_chemins_relus_depuis_un_sous_dossier(triage, depot, ecrit):
    # `-z` rend des chemins depuis la racine, le diff de chacun part du dossier courant.
    d = depot({"src/a.rs": "fn a() {}\n"})
    ecrit(d, {"src/a.rs": "fn a() {}\nlet m = Mutex::new(0);\n"})
    assert "      src/a.rs:2  Mutex" in triage(d / "src", "--base", "HEAD").stdout


# ------------------------------------------------- [H1-H3] environnement et diff non textuel


def test_h1_pathspecs_litteraux_dans_l_environnement(triage, depot, ecrit, monkeypatch):
    # GIT_LITERAL_PATHSPECS=1 casse `:(top,literal)` ; le chemin ne doit jamais se perdre.
    monkeypatch.setenv("GIT_LITERAL_PATHSPECS", "1")
    d = depot({"src/é.py": "x = 1\n", "src/a.py": "a = 1\n"}, manifeste=ZONE)
    ecrit(d, {"src/é.py": "x = 1\ny = 2\n"})
    zone_touchee(triage(d, "--base", "HEAD"), "src/é.py")


def test_h1_locale_latin1_nom_non_ascii(triage, depot, ecrit, monkeypatch):
    monkeypatch.setenv("LC_ALL", "en_US.ISO-8859-1")
    monkeypatch.setenv("LANG", "en_US.ISO-8859-1")
    d = depot({"src/é.py": "x = 1\n"}, manifeste=ZONE)
    ecrit(d, {"src/é.py": "x = 1\ny = 2\n"})
    r = triage(d, "--base", "HEAD")
    # Sous cette locale le tiret long de l'en-tete n'est pas encodable : on garde le niveau.
    assert r.returncode == 0, r.stderr
    assert "passes adverses : 2" in r.stdout, r.stdout
    assert "  [2] invariant (1)" in r.stdout, r.stdout
    assert "src/é.py  sensible" in r.stdout, r.stdout


def _zone_compte(r):
    assert lignes(r)[0] == N2, r.stdout
    assert "      src/f.py  sensible" in r.stdout, r.stdout


@pytest.mark.parametrize(
    "ancien, nouveau",
    [
        pytest.param(b"\x00\x01\x02\n", b"\x00\x01\x02\x03\n", id="binaire"),
        pytest.param("a\n".encode("utf-16"), "a\nb\n".encode("utf-16"), id="utf-16"),
    ],
)
def test_h2_fichier_suivi_non_textuel_dans_une_zone_compte(triage, depot, ecrit, ancien, nouveau):
    d = depot({"src/f.py": ancien}, manifeste=ZONE)
    ecrit(d, {"src/f.py": nouveau})
    _zone_compte(triage(d, "--base", "HEAD"))


@pytest.mark.parametrize("reglage", ["external", "attribut-diff", "textconv", "env"])
def test_h2_pilotes_de_diff_ne_font_pas_disparaitre_le_fichier(
    triage, depot, ecrit, git, tmp_path, monkeypatch, reglage
):
    outil = tmp_path / "muet.sh"
    outil.write_text("#!/bin/sh\nexit 0\n")
    outil.chmod(0o755)
    d = depot({"src/f.py": "a\n"}, manifeste=ZONE)
    if reglage == "external":
        git(d, "config", "diff.external", str(outil))
    elif reglage == "attribut-diff":
        (d / ".gitattributes").write_text("*.py -diff\n")
    elif reglage == "textconv":
        (d / ".gitattributes").write_text("*.py diff=muet\n")
        git(d, "config", "diff.muet.textconv", "true")
    else:
        monkeypatch.setenv("GIT_EXTERNAL_DIFF", str(outil))
    ecrit(d, {"src/f.py": "a\nb\n"})
    _zone_compte(triage(d, "--base", "HEAD"))


@pytest.fixture
def depot_sous_module(depot, git, tmp_path):
    """Depot avec `vendor/sub.py` (suffixe de code : sinon la zone ne compte pas un fichier non code) en sous-module ignore=all, dont le bump est commite."""

    def _f():
        sub = depot({"s.txt": "1\n"}, nom="amont")
        zone = {
            "zones_de_risque": [
                {"chemins": ["vendor/*"], "signaux": ["invariant"], "raison": "sensible"}
            ]
        }
        d = depot({"LISEZMOI": "x\n"}, manifeste=zone, nom="parent")
        git(
            d,
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            "-q",
            str(sub),
            "vendor/sub.py",
        )
        git(d, "config", "-f", ".gitmodules", "submodule.vendor/sub.py.ignore", "all")
        git(d, "config", "submodule.vendor/sub.py.ignore", "all")
        git(d, "add", "-A")
        git(d, "commit", "-qm", "ajout sous-module")
        git(d, "checkout", "-q", "-b", "lot")
        ecrire_sub = d / "vendor" / "sub.py"
        (ecrire_sub / "s.txt").write_text("1\n2\n")
        git(ecrire_sub, "commit", "-qam", "bump")
        # `git add` ignore un sous-module en ignore=all : on pose le gitlink a la main.
        sha = git(d / "vendor" / "sub.py", "rev-parse", "HEAD")
        git(d, "update-index", "--cacheinfo", f"160000,{sha},vendor/sub.py")
        git(d, "commit", "-qm", "bump du sous-module")
        return d

    return _f


def test_h3_bump_de_sous_module_ignore_all_compte_au_triage(triage, depot_sous_module):
    d = depot_sous_module()
    r = triage(d, "--base", "main")
    assert lignes(r)[0] == N2, r.stdout
    assert "      vendor/sub.py  sensible" in r.stdout, r.stdout
