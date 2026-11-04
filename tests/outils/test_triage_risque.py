"""Caracterisation de outils/triage-risque.py.

Contrat : niveau 0/1/2 et budget de passes adverses (2, ou 3 si concurrence/temps
se combinent a entree-tierce/invariant) a partir des lignes ajoutees du code de
production (bancs, commentaires, non-code, module de tests ignores) et des
`zones_de_risque` du manifeste ; code 0, ou 2 si git ou le manifeste echouent.
"""

import json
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
    assert r.stderr.startswith("triage-risque: git diff -U0 --no-color nulle-part : ")


def test_manifeste_illisible_exit_2(triage, projet):
    r = triage(projet(manifeste="{oups"), "--base", "HEAD")
    assert r.returncode == 2
    assert r.stderr.startswith("triage-risque: ")
    assert r.stdout == ""


def test_manifeste_non_objet(triage, projet):
    # CARACTERISATION: comportement douteux — un manifeste JSON valide qui n'est pas
    # un objet fait planter par AttributeError (trace, code 1) au lieu du code 2
    # documente pour « le manifeste echoue ».
    r = triage(projet(manifeste=json.dumps([])), "--base", "HEAD")
    assert r.returncode == 1
    assert "AttributeError" in r.stderr


@pytest.mark.parametrize("args", [["--inconnu"], ["--base"]])
def test_usage_exit_2(triage, projet, args):
    r = triage(projet(), *args)
    assert r.returncode == 2
    assert r.stderr.startswith("    triage-risque.py [--base REV] [--tout]\n")
    assert r.stdout == ""
