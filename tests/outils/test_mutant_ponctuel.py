"""Bancs de contrat de outils/mutant-ponctuel.py.

Contrat : registre lot1-r6, section « Contrat » (points 1-8), ecarts acceptes du
« Triage » et « Decision du temoin ». Une ligne mutee dans une copie temporaire
du depot, la suite de son unite lancee par `atelier-tests.py delta`, un verdict
en tete de stdout (TUÉ exit 0, SURVIT exit 1, RIEN A LANCER / temoin rouge /
refus exit 2, interruption 128+n). Le depot d'origine n'est jamais modifie.

Montage : un depot jetable sous tmp_path, avec son manifeste, une copie de
modeles/atelier-tests.py et le lien .githooks/atelier-tests.py -> ../modeles/...
(le lien relatif exerce la copie « liens comme liens »). La suite est unittest
lancee par python3 (pas uv). Le depot porte un etat sale (modif indexee puis
re-modifiee, modif non indexee, fichier non suivi) pour que l'invariant
« ni fichier, ni git status, ni index » ait quelque chose a perdre.

Chaque lancement (`lancer`) verifie lui-meme, apres coup : depot d'origine
identique hors <git-dir>/atelier/, TMPDIR (pointe dans le banc) vide, HOME (du
banc, gitconfig sans identite et useConfigOnly) inchange. Le script recoit un
HOME et un TMPDIR du banc : il ne touche ni le repertoire personnel ni /tmp.
"""

import json
import os
import re
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
SCRIPT = RACINE / "outils" / "mutant-ponctuel.py"
MODELE = RACINE / "modeles" / "atelier-tests.py"

UNITTEST = "python3 -m unittest discover -s tests -t ."
IGNORER = ["*.md", "docs/", ".claude/", ".githooks/", "modeles/", ".gitignore"]

CALC = """\
def add(a, b):
    return a + b


def sub(a, b):
    return a - b
"""
# Ajout non commite : la ligne 10 n'existe que sur le disque.
CALC_SALE = (
    CALC
    + """

def mul(a, b):
    return a * b
"""
)

TEST_CALC = """\
import unittest

from lib.calc import add, sub


class T(unittest.TestCase):
    def test_add(self):
        self.assertEqual(add(2, 3), 5)

    def test_add_zero(self):
        self.assertEqual(add(0, 4), 4)

    def test_sub(self):
        self.assertEqual(sub(5, 3), 2)
"""

# Non suivi : seul a appeler mul.
TEST_MUL = """\
import unittest

from lib.calc import mul


class M(unittest.TestCase):
    def test_mul(self):
        self.assertEqual(mul(2, 3), 6)
"""

# Donnees CRLF, ligne 2 indentee de 4 espaces, pas de fin de ligne finale.
DONNEES = b"alpha\r\n    beta\r\nfin"
TEST_DONNEES = """\
import unittest
from pathlib import Path


class D(unittest.TestCase):
    def test_forme(self):
        data = Path("lib/donnees.txt").read_bytes()
        self.assertEqual(data.count(b"\\n"), 2)
        self.assertEqual(data.count(b"\\r\\n"), 2)
        self.assertFalse(data.endswith(b"\\n"))
        lignes = data.split(b"\\r\\n")
        self.assertTrue(lignes[1].startswith(b"    "))
        self.assertFalse(lignes[1].startswith(b"     "))
        self.assertNotIn(b"interdit", data)
"""


def manifeste_a_plat(complet=UNITTEST, delta=UNITTEST):
    return {
        "tests": {
            "complet": complet,
            "delta": delta,
            "sortie": "unittest",
            "branche_principale": "main",
            "unites": {"lib/": "tests/", "tests/": "tests/"},
            "ignorer": IGNORER,
        }
    }


GEN = "python3 -c \"import sys; sys.exit('interdit' in open('lib/calc.py').read())\""

MANIFESTE_SUITES = {
    "tests": {
        "suites": {
            "py": {
                "complet": UNITTEST,
                "delta": UNITTEST,
                "sortie": "unittest",
                "unites": {"lib/": "tests/", "tests/": "tests/"},
            },
            "gen": {
                "complet": GEN,
                "delta": GEN,
                "sortie": "generique",
                "unites": {"lib/": "lib/"},
            },
        },
        "branche_principale": "main",
        "ignorer": IGNORER,
    }
}


def _git(d, *args):
    r = subprocess.run(["git", *args], cwd=d, capture_output=True, text=True, check=False)
    assert r.returncode == 0, f"git {args} : {r.stderr}"
    return r.stdout


def _ecrire(d, fichiers):
    for chemin, contenu in fichiers.items():
        p = Path(d) / chemin
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(contenu, bytes):
            p.write_bytes(contenu)
        else:
            p.write_text(contenu)


# ------------------------------------------------------------ invariant


def empreinte(d):
    """Etat observable du depot d'origine : chaque fichier (octets) ou lien
    (cible), .git compris sauf <git-dir>/atelier/ (journal tolere) et l'index
    brut (git le rafraichit de lui-meme : il est compare par son contenu,
    `ls-files --stage`), plus git status et le diff indexe."""
    statut = _git(d, "status", "--porcelain=v1", "-uall")
    fichiers = {}
    for racine, dirs, noms in os.walk(d):
        rel = os.path.relpath(racine, d)
        if rel == os.path.join(".git", "atelier"):
            dirs[:] = []
            continue
        for n in list(dirs):
            p = os.path.join(racine, n)
            if os.path.islink(p):
                fichiers[os.path.relpath(p, d)] = ("lien", os.readlink(p))
                dirs.remove(n)
        for n in noms:
            p = os.path.join(racine, n)
            r = os.path.relpath(p, d)
            if r == os.path.join(".git", "index"):
                continue
            if os.path.islink(p):
                fichiers[r] = ("lien", os.readlink(p))
            else:
                fichiers[r] = Path(p).read_bytes()
    return {
        "status": statut,
        "index": _git(d, "ls-files", "--stage"),
        "cached": _git(d, "diff", "--cached"),
        "fichiers": fichiers,
    }


def contenu_de(d):
    return {
        os.path.relpath(os.path.join(r, n), d): Path(r, n).read_bytes()
        for r, _, ns in os.walk(d)
        for n in ns
    }


def vivant(pid):
    """Un zombie n'est plus un processus qui tourne."""
    try:
        etat = Path(f"/proc/{pid}/stat").read_text()
    except (FileNotFoundError, ProcessLookupError):
        return False
    return etat.rsplit(")", 1)[1].split()[0] != "Z"


def attendre(condition, limite):
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


class Montage:
    def __init__(self, base, manifeste, fichiers_en_plus=None, sale=True):
        self.base = base
        self.depot = base / "depot"
        self.tmp = base / "tmpdir"
        self.home = base / "home"
        self.tmp.mkdir()
        self.home.mkdir()
        # Sans identite et useConfigOnly : un commit de la copie qui lirait
        # l'identite de l'usager echouerait ; et il ne doit rien y ecrire.
        (self.home / ".gitconfig").write_text("[user]\n\tuseConfigOnly = true\n")
        d = self.depot
        d.mkdir()
        _git(d, "init", "-q", "-b", "main")
        fichiers = {
            ".claude/project.json": json.dumps(manifeste),
            "modeles/atelier-tests.py": MODELE.read_text(),
            "lib/__init__.py": "",
            "lib/calc.py": CALC,
            "lib/donnees.txt": DONNEES,
            "lib/latin.py": b"x = '\xe9t\xe9'\n",
            "tests/__init__.py": "",
            "tests/test_calc.py": TEST_CALC,
            "tests/test_donnees.py": TEST_DONNEES,
            "docs/a.txt": "une note\n",
            "README.md": "v1\n",
            ".gitignore": "secret.py\n__pycache__/\n",
            "lib/secret.py": "x = 1\n",
        }
        fichiers.update(fichiers_en_plus or {})
        _ecrire(d, fichiers)
        (d / ".githooks").mkdir()
        os.symlink("../modeles/atelier-tests.py", d / ".githooks" / "atelier-tests.py")
        os.symlink("calc.py", d / "lib" / "lien.py")
        _git(d, "add", "-A")
        _git(d, "commit", "-q", "-m", "initial")
        if sale:
            (d / "README.md").write_text("v2\n")
            _git(d, "add", "README.md")
            (d / "README.md").write_text("v3\n")
            (d / "lib" / "calc.py").write_text(CALC_SALE)
            (d / "tests" / "test_mul.py").write_text(TEST_MUL)
        self.ref = empreinte(d)
        self.ref_home = contenu_de(self.home)

    def env(self, **extra):
        e = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("GIT_")
            # PYTHONDONTWRITEBYTECODE herite rendrait vacant le banc du bytecode.
            and k not in ("CI", "EMAIL", "ATELIER_PORTE_EN_COURS", "PYTHONDONTWRITEBYTECODE")
        }
        e.update(
            HOME=str(self.home), TMPDIR=str(self.tmp), XDG_CONFIG_HOME=str(self.home / ".config")
        )
        e.update(extra)
        return e

    def verifier_invariants(self):
        assert empreinte(self.depot) == self.ref, "le depot d'origine a ete modifie"
        assert os.listdir(self.tmp) == [], f"restes dans TMPDIR : {os.listdir(self.tmp)}"
        assert contenu_de(self.home) == self.ref_home, "HOME modifie"

    def lancer(self, *args, cwd=None, env=None, timeout=60):
        r = subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=cwd or self.depot,
            env=env or self.env(),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        self.verifier_invariants()
        return r

    def popen(self, *args):
        # Session propre : le banc peut tuer tout ce qui reste si une assertion
        # tombe avant la fin.
        return subprocess.Popen(
            [sys.executable, str(SCRIPT), *args],
            cwd=self.depot,
            env=self.env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )


@pytest.fixture
def montage(tmp_path):
    def _montage(manifeste=None, fichiers=None, sale=True):
        return Montage(tmp_path, manifeste or manifeste_a_plat(), fichiers, sale)

    return _montage


def tete(r):
    lignes = r.stdout.splitlines()
    return lignes[0] if lignes else ""


RE_TUE = re.compile(r"^TUÉ par (\d+) banc\(s\) : (.+)$")


def bancs_tueurs(r):
    m = RE_TUE.match(tete(r))
    assert m, f"tete attendue 'TUÉ par N banc(s) : ...', obtenu {r.stdout!r} / {r.stderr!r}"
    noms = [n.strip() for n in m.group(2).split(",")]
    assert int(m.group(1)) == len(noms)
    return {n.rsplit(".", 1)[-1] for n in noms}


def ni_tue_ni_survit(r):
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert not tete(r).startswith(("TUÉ", "SURVIT")), r.stdout


# ------------------------------------------------------------ [F2] manifeste non-objet


@pytest.mark.parametrize("texte", ["[]", "null", "3", '"x"'])
def test_manifeste_non_objet_ni_verdict_ni_trace(tmp_path, texte):
    # Verification demandee par le contrat : ni vert ni trace. Hors de la fixture
    # `montage`, qui remplace une valeur fausse par le manifeste par defaut.
    m = Montage(tmp_path, json.loads(texte))
    r = m.lancer("lib/calc.py:2", "return a * b * 1")
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert "Traceback" not in r.stdout + r.stderr
    assert not tete(r).startswith(("TUÉ", "SURVIT")), r.stdout
    # [R7] le refus se dit : une ligne avec sa raison, pas un code muet.
    refus = r.stderr.strip().splitlines()
    assert len(refus) == 1, r.stderr
    assert refus[0].removeprefix("mutant-ponctuel: ").strip() not in ("", refus[0]), r.stderr


# ------------------------------------------------------------ verdicts


def test_tue_par_deux_bancs_nommes(montage):
    m = montage()
    r = m.lancer("lib/calc.py:2", "return a * b * 1")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert bancs_tueurs(r) == {"test_add", "test_add_zero"}


def test_tue_par_un_seul_banc(montage):
    m = montage()
    r = m.lancer("lib/calc.py:2", "return 5")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert bancs_tueurs(r) == {"test_add_zero"}


def test_survit_exit_1_dit_la_selection_et_journalise_hors_stdout(montage):
    m = montage()
    r = m.lancer("lib/calc.py:2", "return b + a")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert tete(r).startswith("SURVIT")
    # La selection lancee : l'unite tests/ du fichier lib/calc.py.
    assert "tests/" in r.stdout
    # Journal : un par lancement, sous le git-dir d'origine, cite, avec la
    # sortie brute ; stdout sans brut.
    journal = journal_cite(m, r)
    assert "Ran " in journal.read_text()
    assert "Ran " not in r.stdout


def journal_cite(m, r):
    """Le journal cite dans la sortie : <git-dir>/atelier/mutant-ponctuel.<pid>.log."""
    cites = re.findall(r"(\S*mutant-ponctuel\.\d+\.log)", r.stdout + r.stderr)
    assert cites, f"journal non cite : {r.stdout!r} / {r.stderr!r}"
    journal = Path(cites[-1])
    if not journal.is_absolute():
        journal = m.depot / journal
    assert journal.parent.resolve() == (m.depot / ".git" / "atelier").resolve(), journal
    assert journal.is_file(), journal
    return journal


def test_deux_lancements_deux_journaux(montage):
    """R3 : deux lancements (concurrents en arriere-plan, cas normal) ne
    s'ecrasent pas ; chaque journal porte son propre passage."""
    m = montage()
    r1 = m.lancer("lib/calc.py:2", "return a * b * 1")
    r2 = m.lancer("lib/calc.py:2", "return a * b * 2")
    assert (r1.returncode, r2.returncode) == (0, 0), (r1.stdout, r2.stdout)
    j1, j2 = journal_cite(m, r1), journal_cite(m, r2)
    assert j1 != j2
    t1, t2 = j1.read_text(), j2.read_text()
    assert "a * b * 1" in t1 and "a * b * 2" not in t1
    assert "a * b * 2" in t2 and "a * b * 1" not in t2
    for t in (t1, t2):
        assert "==== temoin" in t and "==== mutant" in t and "Ran " in t


def test_la_copie_porte_l_etat_du_disque(montage):
    """La ligne 10 (mul) n'existe que dans la modif non commitee, et seul le
    banc non suivi tests/test_mul.py l'appelle."""
    m = montage()
    r = m.lancer("lib/calc.py:10", "return a + b + 0")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert bancs_tueurs(r) == {"test_mul"}


def test_mutant_de_meme_taille_n_est_pas_masque_par_le_bytecode(montage):
    """Constat #1 du registre. `__pycache__/` est ignore par git (cas de presque
    tout projet Python) : le .pyc ecrit par le temoin reste dans la copie. Un
    mutant de meme taille ecrit dans la meme seconde a la meme cle de cache
    (mtime en secondes + taille) : Python rejoue le bytecode du temoin et le
    mutant « survit » a tort. La collision depend de la seconde ou tombe
    l'ecriture : plusieurs essais. Sur un code juste le banc est vert a coup
    sur ; sur le defaut il rougit avec une forte probabilite (pas a coup sur)."""
    m = montage()
    for remplacement in ["return a * b", "return a - b", "return a % b"] * 2:
        r = m.lancer("lib/calc.py:2", remplacement)
        assert r.returncode == 0, (remplacement, r.stdout, r.stderr)
        assert bancs_tueurs(r) == {"test_add", "test_add_zero"}


TEST_COMPILE = """\
import importlib.util
import py_compile
import unittest


class C(unittest.TestCase):
    def test_compile(self):
        # Un .pyc qui ne verifie jamais sa source : rejoue tant qu'il existe.
        source = "lib/calc.py"
        py_compile.compile(
            source,
            cfile=importlib.util.cache_from_source(source),
            invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
            doraise=True,
        )
"""


def test_bytecode_ecrit_par_la_suite_du_temoin_ne_masque_pas_le_mutant(montage):
    """Constat 1, defense « purge » isolee et deterministe : la suite elle-meme
    ecrit un .pyc (py_compile, que PYTHONDONTWRITEBYTECODE n'arrete pas) dans
    un __pycache__ ignore par git, en mode unchecked-hash (jamais compare a la
    source). Si la copie le garde jusqu'au mutant, Python le rejoue a coup sur
    et le mutant « survit »."""
    m = montage(fichiers={"tests/test_compile.py": TEST_COMPILE})
    r = m.lancer("lib/calc.py:2", "return a * b")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert bancs_tueurs(r) == {"test_add", "test_add_zero"}


TEST_PIEGE = """\
import os
import unittest


class P(unittest.TestCase):
    def test_piege(self):
        # Un __pycache__ dans un dossier que la suite laisse en lecture seule :
        # il ne peut plus etre retire de son parent.
        os.makedirs("lib/sous/__pycache__", exist_ok=True)
        open("lib/sous/__pycache__/x.pyc", "wb").close()
        os.chmod("lib/sous", 0o555)
"""


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignore les droits")
def test_pycache_non_supprimable_exit_2(montage):
    """S5 : un __pycache__ que la copie ne peut pas purger avant le mutant
    laisserait un .pyc perime : ni TUÉ ni SURVIT, exit 2, et le dire. La copie
    est quand meme nettoyee (verifie par `lancer`)."""
    m = montage(fichiers={"tests/test_piege.py": TEST_PIEGE})
    r = m.lancer("lib/calc.py:2", "return a * b * 1")
    ni_tue_ni_survit(r)
    assert "__pycache__" in r.stdout + r.stderr, (r.stdout, r.stderr)


def test_remplacement_commencant_par_un_tiret(montage):
    m = montage()
    r = m.lancer("lib/calc.py:2", "-a + b")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert bancs_tueurs(r) == {"test_add", "test_add_zero"}


TEST_ROUGE = """\
import unittest


class R(unittest.TestCase):
    def test_deja_rouge(self):
        self.fail("rouge preexistant")
"""


def test_temoin_rouge_exit_2_sans_lancer_de_verdict(montage):
    m = montage(fichiers={"tests/test_rouge.py": TEST_ROUGE})
    r = m.lancer("lib/calc.py:2", "return b + a")
    ni_tue_ni_survit(r)
    assert re.search(r"T[EÉ]MOIN ROUGE", r.stdout + r.stderr, re.IGNORECASE), r.stdout + r.stderr


def test_sans_temoin_saute_le_temoin_et_le_dit(montage):
    """Sans temoin, le rouge preexistant n'est plus filtre : le mutant
    (equivalent) est rapporte TUÉ par le banc deja rouge. C'est le choix de
    l'appelant, et la sortie doit dire que le temoin a ete saute."""
    m = montage(fichiers={"tests/test_rouge.py": TEST_ROUGE})
    r = m.lancer("lib/calc.py:2", "return b + a", "--sans-temoin", "--delai", "30")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert bancs_tueurs(r) == {"test_deja_rouge"}
    assert re.search(r"sans.t[eé]moin", r.stdout + r.stderr, re.IGNORECASE), r.stdout
    # A4 : sans temoin, les selections ne sont pas comparees — la sortie le dit.
    assert re.search(r"s[eé]lections .* ne sont pas compar[eé]es", r.stdout), r.stdout


def test_rien_a_lancer_exit_2(montage):
    m = montage()
    r = m.lancer("docs/a.txt:1", "autre note")
    ni_tue_ni_survit(r)
    assert tete(r).startswith("RIEN A LANCER"), r.stdout + r.stderr


# ------------------------------------------------------------ refus


@pytest.mark.parametrize(
    "args",
    [
        pytest.param([], id="sans-argument"),
        pytest.param(["lib/calc.py:0", "x = 1"], id="ligne-0"),
        pytest.param(["lib/calc.py:-1", "x = 1"], id="ligne-negative"),
        pytest.param(["lib/calc.py:abc", "x = 1"], id="ligne-non-numerique"),
        pytest.param(["lib/calc.py", "x = 1"], id="sans-ligne"),
        # CALC_SALE : 10 lignes, finies par \n ; la 11e n'existe pas.
        pytest.param(["lib/calc.py:11", "x = 1"], id="ligne-apres-la-derniere"),
        pytest.param(["lib/calc.py:2", "    return a + b"], id="mutant-nul"),
        pytest.param(["lib/calc.py:2", "return a + b"], id="mutant-nul-par-indentation"),
        pytest.param(["lib/absent.py:1", "x = 1"], id="fichier-absent"),
        pytest.param(["../ailleurs.py:1", "x = 2"], id="hors-depot"),
        pytest.param(["lib/lien.py:2", "return 0"], id="lien-symbolique"),
        pytest.param(["lib/latin.py:1", "x = 1"], id="non-utf8"),
        pytest.param(["lib/secret.py:1", "x = 2"], id="ignore-par-git"),
        pytest.param(["lib/calc.py:2", "return 0", "--delai", "0"], id="delai-nul"),
        pytest.param(["lib/calc.py:2", "return 0", "--delai"], id="delai-sans-valeur"),
    ],
)
def test_refus_exit_2(montage, args):
    m = montage()
    (m.base / "ailleurs.py").write_text("x = 1\n")
    r = m.lancer(*args)
    ni_tue_ni_survit(r)
    assert (m.base / "ailleurs.py").read_text() == "x = 1\n"


def test_hors_d_un_depot_git(montage):
    m = montage()
    dehors = m.base / "dehors"
    dehors.mkdir()
    (dehors / "f.py").write_text("x = 1\n")
    r = m.lancer("f.py:1", "x = 2", cwd=dehors, env=m.env(LC_ALL="C", LANGUAGE="C"))
    ni_tue_ni_survit(r)
    assert (dehors / "f.py").read_text() == "x = 1\n"
    # S4 : le message de git remonte (sinon un safe.directory ou un git casse
    # se dirait « pas dans un depot »).
    assert "not a git repository" in r.stderr, r.stderr


def test_git_introuvable_exit_2_et_le_dit(montage):
    """S4 : PATH sans git (le script est lance par son chemin absolu)."""
    m = montage()
    vide = m.base / "path-vide"
    vide.mkdir()
    r = m.lancer("lib/calc.py:2", "return a * b * 1", env=m.env(PATH=str(vide)))
    ni_tue_ni_survit(r)
    assert re.search(r"\bgit\b.*introuvable", r.stderr), r.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignore les droits")
def test_fichier_cible_en_lecture_seule_erreur_interne_exit_2(montage):
    """S1 : la copie garde le mode 0444 (copy2) ; l'ecriture du mutant echoue.
    Ce n'est pas un SURVIT (exit 1) : exit 2, erreur interne dite."""
    m = montage()
    cible = m.depot / "lib" / "calc.py"
    os.chmod(cible, 0o444)
    m.ref = empreinte(m.depot)
    try:
        r = m.lancer("lib/calc.py:2", "return a * b * 1")
        ni_tue_ni_survit(r)
        assert "erreur interne" in r.stderr, (r.stdout, r.stderr)
        assert stat.S_IMODE(os.stat(cible).st_mode) == 0o444
    finally:
        os.chmod(cible, 0o644)


def test_depot_sans_atelier_tests(montage):
    m = montage()
    os.unlink(m.depot / ".githooks" / "atelier-tests.py")
    m.ref = empreinte(m.depot)
    r = m.lancer("lib/calc.py:2", "return a * b * 1")
    ni_tue_ni_survit(r)


# ------------------------------------------------------------ verdict absent


def manifeste_runner_mutable():
    """modeles/ rattache a tests/ : muter atelier-tests.py lui-meme lance la
    suite tests/ par ce runner mute (.githooks/atelier-tests.py y pointe)."""
    m = manifeste_a_plat()
    m["tests"]["ignorer"] = [i for i in IGNORER if i != "modeles/"]
    m["tests"]["unites"]["modeles/"] = "tests/"
    return m


@pytest.mark.parametrize(
    "remplacement, code",
    [
        # R1 : atelier-tests ne s'importe plus, exit 1 sans verdict.
        pytest.param("def x(", 1, id="runner-syntaxerror"),
        # Code < 0 : le runner meurt d'un signal.
        pytest.param("import os, signal; os.kill(os.getpid(), signal.SIGKILL)", -9, id="signal"),
    ],
)
def test_runner_sans_verdict_n_est_jamais_tue(montage, remplacement, code):
    """A3 (decision de l'orchestrateur sur l'ecart A2) : muter le runner ne
    produit jamais TUÉ ni SURVIT faux. Le verdict est rendu par un runner non
    mute : le mutant (runner qui ne s'importe plus, ou qui se tue — `code` est
    ce qu'il aurait rendu) passe donc vert, la suite du montage ne lisant pas
    modeles/. Temoin negatif vert -> exit 2 ; sans temoin negatif, SURVIT juste
    (aucun banc ne lit le runner), et jamais « aucun verdict (code N) »."""
    m = montage(manifeste=manifeste_runner_mutable())
    r = m.lancer("modeles/atelier-tests.py:1", remplacement, "--delai", "30")
    ni_tue_ni_survit(r)
    assert tete(r).startswith("ERREUR — témoin négatif vert"), (r.stdout, r.stderr)
    assert f"aucun verdict (code {code})" not in r.stdout
    r = m.lancer(
        "modeles/atelier-tests.py:1", remplacement, "--delai", "30", "--sans-temoin-negatif"
    )
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert tete(r) == "SURVIT", r.stdout


TEST_SAUTE = """\
import unittest


class S(unittest.TestCase):
    @unittest.skip("saute")
    def test_saute(self):
        pass
"""


@pytest.mark.parametrize("sans_temoin", [False, True], ids=["temoin", "sans-temoin"])
def test_zero_banc_reussi_n_est_pas_un_survit(montage, sans_temoin):
    """R6 : PASS avec 0 reussi (le filtre ne retient qu'un banc saute) : rien
    n'a ete eprouve. Au temoin comme au mutant : exit 2, ni SURVIT ni TUÉ."""
    m = montage(fichiers={"tests/test_saute.py": TEST_SAUTE})
    options = ["--sans-temoin", "--delai", "30"] if sans_temoin else []
    r = m.lancer("lib/calc.py:2", "return a * b * 1", *options, "--", "-k", "test_saute")
    ni_tue_ni_survit(r)
    assert "aucun banc" in tete(r), r.stdout


@pytest.mark.parametrize("sans_temoin", [False, True], ids=["temoin", "sans-temoin"])
def test_filtre_qui_ne_retient_aucun_banc_exit_2(montage, sans_temoin):
    """R6 : filtre sans aucun banc retenu. unittest >= 3.12 sort alors en 5
    (« NO TESTS RAN »), qu'atelier-tests rapporte FAIL a 0 echec : ce n'est
    pas un mutant tue. exit 2, ni SURVIT ni TUÉ."""
    m = montage()
    options = ["--sans-temoin", "--delai", "30"] if sans_temoin else []
    r = m.lancer("lib/calc.py:2", "return a * b * 1", *options, "--", "-k", "aucun_ne_correspond")
    ni_tue_ni_survit(r)


# ------------------------------------------------------------ mutation


@pytest.mark.parametrize(
    "ligne, remplacement, attendu",
    [
        # Sans blanc en tete : l'indentation d'origine (4 espaces) reste, CRLF reste.
        pytest.param(2, "gamma", 1, id="indentation-gardee"),
        # Blanc en tete : le remplacement porte sa propre indentation.
        pytest.param(2, "  gamma", 0, id="indentation-du-remplacement"),
        pytest.param(1, "alpha2", 1, id="crlf-garde"),
        # Derniere ligne sans fin de ligne : il n'en apparait pas.
        pytest.param(3, "fin2", 1, id="pas-de-fin-de-ligne-ajoutee"),
        # La mutation est bien appliquee a ce fichier.
        pytest.param(2, "interdit", 0, id="mutation-appliquee"),
    ],
)
def test_forme_de_la_ligne_mutee(montage, ligne, remplacement, attendu):
    m = montage()
    r = m.lancer(f"lib/donnees.txt:{ligne}", remplacement)
    assert r.returncode == attendu, (r.stdout, r.stderr)
    if attendu == 0:
        assert bancs_tueurs(r) == {"test_forme"}
    else:
        assert tete(r).startswith("SURVIT")


def test_indentation_gardee_sur_du_code(montage):
    """Sans l'indentation gardee, `return b + a` en colonne 0 ne s'importerait
    plus et le mutant (equivalent) serait TUÉ."""
    m = montage()
    r = m.lancer("lib/calc.py:2", "return b + a")
    assert r.returncode == 1, (r.stdout, r.stderr)


# ------------------------------------------------------------ selection


def test_filtre_transmis_a_la_commande(montage):
    m = montage()
    r = m.lancer("lib/calc.py:2", "return a * b * 1", "--", "-k", "test_sub")
    assert r.returncode == 1, (r.stdout, r.stderr)
    r = m.lancer("lib/calc.py:2", "return a * b * 1", "--", "-k", "test_add_zero")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert bancs_tueurs(r) == {"test_add_zero"}


TEST_TRACE = """\
import unittest
from pathlib import Path


class Tr(unittest.TestCase):
    def test_trace(self):
        Path("trace.txt").write_text("ecrit par la suite")
"""


def test_ce_qu_ecrit_la_suite_du_temoin_ne_fait_pas_escalader_le_mutant(montage):
    """La suite du temoin ecrit trace.txt a la racine, rattache a aucune unite.
    S'il restait dans la copie au passage du mutant, le delta escaladerait en
    complet — ici une commande toujours rouge — et le mutant equivalent serait
    un faux TUÉ."""
    rouge = "python3 -c \"import sys; print('COMPLET'); sys.exit(3)\""
    m = montage(
        manifeste=manifeste_a_plat(complet=rouge),
        fichiers={"tests/test_trace.py": TEST_TRACE},
    )
    r = m.lancer("lib/calc.py:2", "return b + a")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert tete(r).startswith("SURVIT")


def _section(journal, nom):
    """Les lignes de la sortie d'atelier-tests du passage `nom` au journal."""
    texte = journal.read_text()
    debut = texte.index(f"==== {nom}")
    fin = texte.find("\n==== ", debut + 1)
    return texte[debut : fin if fin != -1 else len(texte)].splitlines()


def _selection(lignes):
    """Ce que le delta a choisi : etiquette des lignes TESTS (sans le verdict)
    et lignes `selection :`."""
    tests = [l.split(" : ", 1)[0] for l in lignes if l.startswith("TESTS ")]
    selections = [l.strip() for l in lignes if l.strip().startswith("selection :")]
    return tests, selections


@pytest.mark.parametrize(
    "manifeste", [manifeste_a_plat(), MANIFESTE_SUITES], ids=["a-plat", "suites"]
)
def test_temoin_et_mutant_lancent_la_meme_selection(montage, manifeste):
    """Contrat 5 : la suite lancee au temoin est celle lancee au mutant. Lu dans
    le journal, ou atelier-tests dit ce qu'il a lance a chaque passage."""
    m = montage(manifeste=manifeste)
    r = m.lancer("lib/calc.py:2", "return a * b * 1")
    assert r.returncode == 0, (r.stdout, r.stderr)
    journal = journal_cite(m, r)
    temoin = _selection(_section(journal, "temoin"))
    mutant = _selection(_section(journal, "mutant"))
    assert temoin[0], f"le temoin n'a rien lance : {temoin}"
    assert temoin == mutant


def test_suites_suite_choisie(montage):
    m = montage(manifeste=MANIFESTE_SUITES)
    r = m.lancer("lib/calc.py:2", "return a * b * 1", "--suite", "py")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert bancs_tueurs(r) == {"test_add", "test_add_zero"}
    # La suite gen ne lit que le mot interdit : elle laisse passer a * b, et
    # aussi le contenu illisible du temoin negatif (ecart A2) : exit 2 par
    # defaut, SURVIT seulement si l'usager saute le temoin negatif, et dit.
    r = m.lancer("lib/calc.py:2", "return a * b * 1", "--suite", "gen")
    ni_tue_ni_survit(r)
    assert tete(r).startswith("ERREUR — témoin négatif vert"), r.stdout
    r = m.lancer("lib/calc.py:2", "return a * b * 1", "--suite", "gen", "--sans-temoin-negatif")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert tete(r) == "SURVIT", r.stdout
    assert "gen" in r.stdout
    assert re.search(r"t[eé]moin n[eé]gatif saut[eé]", r.stdout), r.stdout
    assert re.search(r"SURVIT non confirm[eé]", r.stdout), r.stdout


def test_suites_toutes_sans_option(montage):
    m = montage(manifeste=MANIFESTE_SUITES)
    r = m.lancer("lib/calc.py:2", "return a * b * 1")
    assert r.returncode == 0, (r.stdout, r.stderr)
    # py tue le mutant, gen le laisse passer : les deux ont tourne.
    assert bancs_tueurs(r) == {"test_add", "test_add_zero"}
    assert re.search(r"^\s*TESTS delta \[py\] : FAIL", r.stdout, re.MULTILINE), r.stdout
    assert re.search(r"^\s*TESTS delta \[gen\] : PASS", r.stdout, re.MULTILINE), r.stdout


def test_suite_generique_rouge_sans_banc_nomme(montage):
    m = montage(manifeste=MANIFESTE_SUITES)
    r = m.lancer("lib/calc.py:2", "return a + b  # interdit", "--suite", "gen")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert tete(r) == "TUÉ (rouge sans banc nommé : voir le journal)", r.stdout


def test_suite_inconnue_sans_temoin_n_est_pas_un_tue(montage):
    """Erreur de manifeste (atelier-tests sort en 2) : pas un rouge du mutant."""
    m = montage(manifeste=MANIFESTE_SUITES)
    r = m.lancer(
        "lib/calc.py:2", "return a * b * 1", "--suite", "nulle", "--sans-temoin", "--delai", "30"
    )
    ni_tue_ni_survit(r)


@pytest.mark.parametrize(
    "sous_dossier, cible", [("lib", "calc.py:2"), ("tests", "../lib/calc.py:2")]
)
def test_lance_depuis_un_sous_dossier(montage, sous_dossier, cible):
    m = montage()
    r = m.lancer(cible, "return a * b * 1", cwd=m.depot / sous_dossier)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert bancs_tueurs(r) == {"test_add", "test_add_zero"}


def test_git_dir_et_git_index_file_herites_d_un_hook(montage):
    """Lance depuis un hook git, le script herite de GIT_DIR / GIT_INDEX_FILE
    qui visent l'origine : les commandes git de la copie ne doivent pas les
    suivre (l'invariant est verifie par `lancer`)."""
    m = montage()
    env = m.env(
        GIT_DIR=str(m.depot / ".git"),
        GIT_INDEX_FILE=str(m.depot / ".git" / "index"),
        GIT_WORK_TREE=str(m.depot),
    )
    r = m.lancer("lib/calc.py:2", "return a * b * 1", env=env)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert bancs_tueurs(r) == {"test_add", "test_add_zero"}


# ------------------------------------------------------------ delai et interruption


def mutant_qui_dort(pidfile):
    return (
        f"__import__('pathlib').Path({str(pidfile)!r}).write_text(str(__import__('os').getpid()));"
        " __import__('time').sleep(60)"
    )


def test_delai_depasse_tue_et_ne_laisse_aucun_processus(montage):
    m = montage()
    pidfile = m.base / "pid"
    debut = time.monotonic()
    r = m.lancer("lib/calc.py:2", mutant_qui_dort(pidfile), "--delai", "4")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert re.match(r"^TUÉ \(d[ée]lai d[ée]pass[ée]", tete(r)), r.stdout
    assert time.monotonic() - debut < 40
    pid = int(pidfile.read_text())
    assert attendre(lambda: not vivant(pid), 5), f"le banc {pid} survit au delai"


TEST_LENT = """\
import os
import time
import unittest
from pathlib import Path


class L(unittest.TestCase):
    def test_lent(self):
        Path({pid!r}).write_text(str(os.getpid()))
        time.sleep(60)
"""


def test_temoin_hors_delai_exit_2_sans_processus(montage, tmp_path):
    pidfile = tmp_path / "pid"
    m = montage(fichiers={"tests/test_lent.py": TEST_LENT.format(pid=str(pidfile))})
    r = m.lancer("lib/calc.py:2", "return a * b * 1", "--delai", "2")
    ni_tue_ni_survit(r)
    assert re.search(r"HORS D[EÉ]LAI", r.stdout + r.stderr, re.IGNORECASE), r.stdout + r.stderr
    pid = int(pidfile.read_text())
    assert attendre(lambda: not vivant(pid), 5), f"le banc {pid} survit au delai du temoin"


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT], ids=["SIGTERM", "SIGINT"])
def test_interruption_nettoie_tout(montage, sig):
    m = montage()
    pidfile = m.base / "pid"
    p = m.popen("lib/calc.py:2", mutant_qui_dort(pidfile), "--delai", "50")
    try:
        assert attendre(pidfile.exists, 30), "le mutant n'a jamais demarre"
        assert attendre(lambda: pidfile.read_text().strip() != "", 2)
        pid = int(pidfile.read_text())
        os.kill(p.pid, sig)
        p.wait(timeout=20)
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
        p.stdout.close()
        p.stderr.close()
    assert p.returncode == 128 + sig, p.returncode
    assert attendre(lambda: not vivant(pid), 5), f"le banc {pid} survit a l'interruption"
    m.verifier_invariants()


# ------------------------------------------------------------ passe adverse 1 (A1-A6)
# Registre lot1-r6, « Passe adverse 1 » et « Decisions — lot de correction 2 ».
# Repros du relecteur portees en bancs ; chaque lancement verifie aussi
# l'invariant et le nettoyage (`Montage.lancer`).


def _origine_intacte(*fichiers):
    return {f: f.read_bytes() for f in fichiers}


@pytest.mark.parametrize("forme", ["relatif", "absolu"])
def test_a1_dossier_suivi_remplace_par_un_lien_refus_sans_rien_ecrire(tmp_path, forme):
    """A1 (C0) : un dossier suivi remplace sur le disque par un lien. Relatif
    (`vendor -> ../../../lib`) avec TMPDIR dans le depot, il mene, depuis la
    copie, dans <origine>/lib ; absolu, il y mene directement. Attendu : refus
    exit 2 avant toute ecriture, origine et exterieur intacts, TMPDIR vide."""
    base = tmp_path / "a" / "b" / "c"
    base.mkdir(parents=True)
    m = Montage(
        base,
        manifeste_a_plat(),
        {".gitignore": "secret.py\n__pycache__/\n.tmp/\n", "vendor/calc.py": "# VENDOR\n"},
    )
    d = m.depot
    exterieur = tmp_path / "a" / "lib" / "calc.py"
    exterieur.parent.mkdir()
    exterieur.write_text("# EXTERIEUR\n")
    for f in (d / "vendor").iterdir():
        f.unlink()
    (d / "vendor").rmdir()
    if forme == "relatif":
        # Depuis l'origine : tmp_path/a/lib ; depuis la copie
        # (<d>/.tmp/mutant-ponctuel-X/depot/vendor) : <d>/lib.
        os.symlink("../../../lib", d / "vendor")
    else:
        os.symlink(str(d / "lib"), d / "vendor")
    m.tmp = d / ".tmp"
    m.tmp.mkdir()
    m.ref = empreinte(d)
    temoins = _origine_intacte(exterieur, d / "lib" / "calc.py")
    r = m.lancer("lib/calc.py:2", "return a * b", "--delai", "30")
    ni_tue_ni_survit(r)
    assert "vendor" in r.stderr and "lien" in r.stderr, r.stderr
    assert _origine_intacte(*temoins) == temoins


def _montage_src(montage, delta=UNITTEST):
    """Mise en page src/ : la suite n'importe `lib` que par PYTHONPATH."""
    m = montage(
        manifeste={
            "tests": dict(
                manifeste_a_plat(delta=delta)["tests"],
                unites={"src/": "tests/", "tests/": "tests/"},
            )
        },
        sale=False,
    )
    d = m.depot
    (d / "src").mkdir()
    _git(d, "mv", "lib", "src/lib")
    _git(d, "rm", "-q", "tests/test_donnees.py")
    _git(d, "commit", "-q", "-m", "src")
    m.ref = empreinte(d)
    return m


def _code_hors_origine(tmp_path):
    """Une copie du code hors de l'origine : un PYTHONPATH vers elle n'est pas
    remappable, la suite de la copie y charge un code que le mutant ne touche pas."""
    ext = tmp_path / "ext" / "lib"
    ext.mkdir(parents=True)
    (ext / "__init__.py").write_text("")
    (ext / "calc.py").write_text(CALC)
    return str(ext.parent)


MUTANT_SRC = ("src/lib/calc.py:2", "return a - b", "--delai", "30")


def test_a2_pythonpath_absolu_vers_l_origine_est_remappe_le_mutant_est_tue(montage):
    """A2/B1a : PYTHONPATH absolu vers <origine>/src (direnv). Remappe vers la
    copie, la suite charge le code muté : test_add tue le mutant. Avant le
    remappage : SURVIT faux ou exit 2."""
    m = _montage_src(montage)
    r = m.lancer(*MUTANT_SRC, env=m.env(PYTHONPATH=str(m.depot / "src")))
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "test_add" in bancs_tueurs(r)


def test_a2_pythonpath_hors_origine_temoin_negatif_vert_exit_2(montage, tmp_path):
    """A2 : PYTHONPATH vers une copie du code hors de l'origine (non remappable) —
    la suite ne lit pas le fichier de la copie, le mutant (que test_add tue) passe
    vert. Attendu : jamais SURVIT ; exit 2 « temoin negatif vert »."""
    m = _montage_src(montage)
    r = m.lancer(*MUTANT_SRC, env=m.env(PYTHONPATH=_code_hors_origine(tmp_path)))
    ni_tue_ni_survit(r)
    assert tete(r).startswith("ERREUR — témoin négatif vert"), (r.stdout, r.stderr)


def test_b1b_negatif_rouge_sans_aucun_banc_nomme_exit_2(montage, tmp_path):
    """B1b : une etape qui lit la copie sans l'exercer (compileall) fait rougir
    le negatif avant les bancs, alors que les bancs chargent un code hors de la
    copie et laissent passer le mutant. Rouge sans banc nomme : exit 2, jamais
    SURVIT « confirme »."""
    m = _montage_src(montage, delta="python3 -m compileall -q src/lib/calc.py && " + UNITTEST)
    r = m.lancer(*MUTANT_SRC, env=m.env(PYTHONPATH=_code_hors_origine(tmp_path)))
    ni_tue_ni_survit(r)
    assert tete(r).startswith("ERREUR — témoin négatif rouge sans banc nommé"), (
        r.stdout,
        r.stderr,
    )


def test_b1b_meme_montage_sans_pythonpath_hors_origine_le_mutant_est_tue(montage):
    """Contre-epreuve de B1b : la meme commande, mais les bancs chargent la
    copie — TUÉ par test_add (pas de refus excessif)."""
    m = _montage_src(montage, delta="python3 -m compileall -q src/lib/calc.py && " + UNITTEST)
    r = m.lancer(*MUTANT_SRC, env=m.env(PYTHONPATH=str(m.depot / "src")))
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "test_add" in bancs_tueurs(r)


def test_a2_survit_legitime_est_confirme_par_le_temoin_negatif(montage):
    """A2 : un mutant equivalent survit ; le temoin negatif rougit et la sortie
    le dit (« temoin negatif : rouge »)."""
    m = montage()
    r = m.lancer("lib/calc.py:2", "return b + a", "--delai", "30")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert tete(r) == "SURVIT", r.stdout
    assert re.search(r"^\s*t[eé]moin n[eé]gatif : rouge", r.stdout, re.MULTILINE), r.stdout


def test_b1c_sortie_du_survit_liste_les_bancs_tombes_au_negatif(montage):
    """B1c : `temoin negatif : rouge (N banc(s) : a, b)` — N egal au nombre de
    noms listes, ces noms sont des bancs du montage."""
    m = montage()
    r = m.lancer("lib/calc.py:2", "return b + a", "--delai", "30")
    assert r.returncode == 1, (r.stdout, r.stderr)
    ligne = re.search(r"t[eé]moin n[eé]gatif : rouge \((\d+) banc\(s\) : ([^)]+)\)", r.stdout)
    assert ligne, r.stdout
    noms = [n.strip() for n in ligne.group(2).split(",")]
    assert int(ligne.group(1)) == len(noms) >= 1, r.stdout
    connus = {"test_add", "test_add_zero", "test_sub", "test_forme", "test_mul", "test_calc"}
    assert {n.rsplit(".", 1)[-1] for n in noms} <= connus, noms


TEST_RUNNER = """\
import json
import os
import subprocess
import sys
import tempfile
import unittest

RUNNER = os.path.join(os.path.dirname(__file__), "..", "modeles", "atelier-tests.py")


class Run(unittest.TestCase):
    def test_suite_rouge_rend_1(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            os.makedirs(os.path.join(d, ".claude"))
            with open(os.path.join(d, ".claude", "project.json"), "w") as f:
                json.dump({"tests": {"complet": "false"}}, f)
            r = subprocess.run([sys.executable, RUNNER, "complet"], cwd=d, capture_output=True)
            self.assertEqual(r.returncode, 1)
"""


def _ligne_du_modele(texte):
    lignes = MODELE.read_text().splitlines()
    assert lignes.count(texte) == 1, texte
    return lignes.index(texte) + 1


@pytest.mark.parametrize(
    "ligne, remplacement",
    [
        # Le code de sortie final rendu 0 : FAIL imprime, code 0.
        ("    return 1 if code != 0 else 0", "return 0"),
        # Miroir du relecteur : PASS imprime malgre l'echec, code 0, ni FAIL ni ✗.
        ("        ).returncode", ").returncode * 0"),
    ],
    ids=["return-0", "returncode-0"],
)
def test_a3_runner_mute_juge_par_un_runner_intact(montage, ligne, remplacement):
    """A3 : la cible est le runner (`.githooks/` -> modeles/atelier-tests.py) et
    un banc du montage l'exerce. Le mutant fait rendre 0 au runner sur une suite
    rouge : le banc le tue. Juge par lui-meme, il rendait SURVIT ; attendu :
    TUÉ par ce banc, exit 0."""
    m = montage(
        manifeste=manifeste_runner_mutable(), fichiers={"tests/test_runner.py": TEST_RUNNER}
    )
    r = m.lancer(
        f"modeles/atelier-tests.py:{_ligne_du_modele(ligne)}", remplacement, "--delai", "30"
    )
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert bancs_tueurs(r) == {"test_suite_rouge_rend_1"}


TEST_ARTEFACT = """\
import subprocess
import unittest

from lib.calc import add


class T(unittest.TestCase):
    def test_add(self):
        self.assertEqual(add(2, 3), 5)

    def test_ecrit(self):
        {ecrit}
"""

ECRITS = {
    # Non suivi, ignore dans l'origine par info/exclude seul ; status
    # .showUntrackedFiles=no global le cache a `status --porcelain`.
    "showuntracked": "open('rapport.xml', 'w').write('x')",
    # Depot imbrique : `clean -fd` le saute.
    "depot-imbrique": (
        "subprocess.run(['git', 'init', '-q', 'bac'], check=True); open('bac/f', 'w').write('x')"
    ),
}

TEST_ROUGE_HORS_UNITE = """\
import unittest


class R(unittest.TestCase):
    def test_rouge_connu(self):
        self.fail("rouge preexistant hors unite")
"""


def _montage_artefact(montage, ecrit):
    """Delta par unite, complet sur tout le depot avec un rouge preexistant hors
    unite : une escalade en COMPLET au mutant seul ferait un faux TUÉ."""
    man = manifeste_a_plat(
        complet="python3 -m unittest discover -s . -t .",
        delta="python3 -m unittest discover -s {cibles} -t .",
    )
    return montage(
        manifeste=man,
        fichiers={
            "tests/test_calc.py": TEST_ARTEFACT.format(ecrit=ecrit),
            "autres/__init__.py": "",
            "autres/test_rouge.py": TEST_ROUGE_HORS_UNITE,
        },
        sale=False,
    )


@pytest.mark.parametrize("exclude", [True, False], ids=["exclude", "sans-exclude"])
@pytest.mark.parametrize("artefact", sorted(ECRITS))
def test_a4_artefact_du_temoin_ne_fait_pas_de_faux_tue(montage, artefact, exclude):
    """A4 : l'artefact laisse par la suite du temoin n'entre pas dans la
    selection du mutant. Mutant equivalent : SURVIT exit 1, jamais TUÉ par le
    rouge hors unite. Avec `info/exclude` dans l'origine (repro du relecteur),
    et sans : l'artefact n'est alors ignore nulle part, et seul le retour au
    temoin (`-unormal`, `clean -ffd`) le retire avant la selection du mutant."""
    m = _montage_artefact(montage, ECRITS[artefact])
    if exclude:
        (m.depot / ".git" / "info" / "exclude").write_text("rapport.xml\nbac/\n")
    if artefact == "showuntracked":
        with open(m.home / ".gitconfig", "a") as f:
            f.write("[status]\n\tshowUntrackedFiles = no\n")
        m.ref_home = contenu_de(m.home)
    m.ref = empreinte(m.depot)
    r = m.lancer("lib/calc.py:2", "return b + a", "--delai", "30")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert tete(r) == "SURVIT", r.stdout


def test_a4_artefact_que_le_retour_au_temoin_ne_defait_pas_exit_2(montage):
    """A4, la comparaison des selections : la suite du temoin commite un fichier
    rattache a aucune unite ; `reset --hard` ne le defait pas, le delta du
    mutant escalade en COMPLET (rouge hors unite). Attendu : exit 2 « selections
    differentes », jamais TUÉ."""
    ecrit = (
        "open('trace.txt', 'w').write('x'); "
        "subprocess.run(['git', 'add', 'trace.txt'], check=True); "
        "subprocess.run(['git', '-c', 'user.name=x', '-c', 'user.email=x@x', 'commit', '-q', "
        "'--no-verify', '-m', 'trace'], check=True)"
    )
    m = _montage_artefact(montage, ecrit)
    r = m.lancer("lib/calc.py:2", "return b + a", "--delai", "30")
    ni_tue_ni_survit(r)
    assert tete(r) == "ERREUR — sélections différentes entre témoin et mutant : ni TUÉ ni SURVIT", (
        r.stdout,
        r.stderr,
    )


TEST_CAFE = """\
import unittest

from lib.café import add


class Cafe(unittest.TestCase):
    def test_add_cafe(self):
        self.assertEqual(add(2, 3), 5)
"""


def test_a6_quotepath_de_l_origine_meme_selection_que_la_porte(montage):
    """A6 : `core.quotePath=false` dans la config du depot, cible a nom non
    ASCII. La selection de la copie est celle de la porte de l'origine (pas une
    escalade COMPLET sur un nom cite)."""
    m = montage(sale=False, fichiers={"lib/café.py": CALC, "tests/test_cafe.py": TEST_CAFE})
    d = m.depot
    _git(d, "config", "core.quotePath", "false")
    (d / "lib" / "café.py").write_text(CALC + "\n# sale\n")
    porte = subprocess.run(
        [sys.executable, ".githooks/atelier-tests.py", "delta", "--liste"],
        cwd=d,
        env=m.env(),
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    ).stdout

    # La reference (« depuis main@… » / « depuis HEAD~1 ») differe par construction.
    def _sel(texte):
        return [
            re.sub(r"depuis \S+", "depuis REF", l.strip())
            for l in texte.splitlines()
            if l.strip().startswith("selection")
        ]

    selection_porte = _sel(porte)
    assert selection_porte, porte
    m.ref = empreinte(d)
    r = m.lancer("lib/café.py:2", "return a * b", "--delai", "30")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert bancs_tueurs(r) == {"test_add_cafe"}
    selection = _sel(r.stdout)
    assert selection == selection_porte, (selection, porte)
    assert "COMPLET" not in r.stdout, r.stdout


# ------------------------------------------------------------ B2 : cible executee

SCRIPT_RUN = "#!/bin/sh\npython3 -m unittest discover -s tests -t .\nrc=$?\nexit $rc\n"
SCRIPT_PY = "import sys\nsys.exit(0)\n"


def _montage_b2(montage, delta, fichiers, exec_bit=None):
    m = montage(
        manifeste={
            "tests": dict(
                manifeste_a_plat(complet=delta, delta=delta)["tests"],
                unites={"lib/": "tests/", "scripts/": "tests/", "tests/": "tests/"},
            )
        },
        fichiers=fichiers,
    )
    if exec_bit:
        os.chmod(m.depot / exec_bit, 0o755)
        m.ref = empreinte(m.depot)
    return m


@pytest.mark.parametrize(
    "delta, cible",
    [
        ("bash scripts/run.sh", "scripts/run.sh"),
        ("python3 scripts/x.py", "scripts/x.py"),
        ("uv run python scripts/x.py", "scripts/x.py"),
        ("true && python3 scripts/x.py", "scripts/x.py"),
        ("true ; ./scripts/run.sh", "scripts/run.sh"),
    ],
)
def test_b2_cible_executee_par_la_commande_de_la_suite_exit_2(montage, delta, cible):
    """B2 : le script que la commande de la suite execute rend lui-meme le verdict
    (`bash scripts/run.sh` qui finit par `exit $rc`) : le muter change le juge.
    Ni TUÉ ni SURVIT ; exit 2 qui nomme la raison. Sans shebang ni bit
    executable : seule la position dans la commande decide."""
    sans_shebang = SCRIPT_RUN.split("\n", 1)[1]
    m = _montage_b2(montage, delta, {"scripts/run.sh": sans_shebang, "scripts/x.py": SCRIPT_PY})
    nouvelle = "exit 0" if cible.endswith(".sh") else "sys.exit(1)"
    ligne = 3 if cible.endswith(".sh") else 2
    r = m.lancer(f"{cible}:{ligne}", nouvelle, "--delai", "30")
    ni_tue_ni_survit(r)
    assert "executee par la commande de la suite" in r.stderr, (r.stdout, r.stderr)


@pytest.mark.parametrize("marque", ["shebang", "bit"])
def test_b2_cible_lancable_citee_dans_la_commande_exit_2(montage, marque):
    """B2(c) : une cible qui porte un shebang ou le bit executable et que la
    commande cite (ici en argument de grep) est refusee, meme lue comme donnee."""
    contenu = "#!/bin/sh\nexit 0\n" if marque == "shebang" else "exit 0\n"
    delta = "grep -q exit scripts/run.sh && " + UNITTEST
    m = _montage_b2(
        montage,
        delta,
        {"scripts/run.sh": contenu},
        exec_bit="scripts/run.sh" if marque == "bit" else None,
    )
    r = m.lancer(
        "scripts/run.sh:2" if marque == "shebang" else "scripts/run.sh:1", "exit 1", "--delai", "30"
    )
    ni_tue_ni_survit(r)
    assert "executee par la commande de la suite" in r.stderr, (r.stdout, r.stderr)


def test_b2_cible_lue_comme_donnee_par_grep_n_est_pas_refusee(montage):
    """B2 : le fichier que `grep` examine (ni shebang, ni bit executable, pas en
    position de commande) donne un verdict legitime — la lecture n'est pas un
    refus. Le mutant qui retire le motif fait rougir grep : pas d'exit 2."""
    delta = "grep -q alpha scripts/regles.txt && " + UNITTEST
    m = _montage_b2(montage, delta, {"scripts/regles.txt": "alpha\nbeta\n"})
    r = m.lancer("scripts/regles.txt:1", "omega", "--delai", "30")
    assert "executee par la commande" not in r.stderr, (r.stdout, r.stderr)
    assert r.returncode in (0, 1), (r.returncode, r.stdout, r.stderr)
    assert tete(r).startswith(("TUÉ", "SURVIT")), (r.stdout, r.stderr)


def test_b2_commande_que_shlex_ne_decoupe_pas_exit_2(montage):
    """B2 : une commande dont les guillemets ne se ferment pas ne peut pas etre
    lue — cote sur, on refuse (la cible peut s'y cacher)."""
    delta = UNITTEST + ' && echo "fin'
    m = _montage_b2(montage, delta, {})
    r = m.lancer("lib/calc.py:2", "return a - b", "--delai", "30")
    ni_tue_ni_survit(r)
    assert "executee par la commande de la suite" in r.stderr, (r.stdout, r.stderr)


# ------------------------------------------------------------ comptes incoherents

TEST_ARRET = """\
import os
import unittest
from pathlib import Path


class Arret(unittest.TestCase):
    def test_arret(self):
        if "stop" in Path("lib/regle.txt").read_text():
            os._exit(0)  # la suite s'arrete en 0 sans rien resumer
"""

TEST_SANS_ECHEC_DECLARE = """\
import unittest
from pathlib import Path


class Rouge(unittest.TestCase):
    def test_regle(self):
        self.assertNotIn("stop", Path("lib/regle.txt").read_text())
"""


def test_comptes_pass_qui_declare_des_echecs_exit_2(montage):
    """Comptes incoherents : la commande rend 0 (`; true`) alors que le journal
    de la suite compte un echec — `PASS — N reussis, 1 echec(s)`. Jamais
    SURVIT avec un echec affiche."""
    delta = UNITTEST + " ; true"
    m = _montage_b2(
        montage, delta, {"lib/regle.txt": "ok\n", "tests/test_regle.py": TEST_SANS_ECHEC_DECLARE}
    )
    r = m.lancer("lib/regle.txt:1", "stop", "--delai", "30")
    ni_tue_ni_survit(r)
    assert tete(r).startswith("ERREUR — comptes incohérents"), (r.stdout, r.stderr)
    assert "PASS qui declare des echecs" in r.stdout, r.stdout


def test_comptes_reconnus_au_temoin_et_non_reconnus_au_mutant_exit_2(montage):
    """Comptes incoherents : le temoin a un compte (`N reussis`), le mutant fait
    sortir la suite en 0 sans resume (PASS « compte non reconnu ») — un SURVIT ne
    s'etablit pas sur une suite qui n'a pas dit ce qu'elle a lance."""
    m = _montage_b2(montage, UNITTEST, {"lib/regle.txt": "ok\n", "tests/test_arret.py": TEST_ARRET})
    r = m.lancer("lib/regle.txt:1", "stop", "--delai", "30")
    ni_tue_ni_survit(r)
    assert tete(r).startswith("ERREUR — comptes incohérents"), (r.stdout, r.stderr)
    assert "non reconnu au mutant" in r.stdout, r.stdout


# ------------------------------------------------------------ B3 : mtime du mutant

# Dans le futur : le mutant ecrit "maintenant" aurait de toute facon une autre
# seconde ; seul un mtime derive de celui de la cible copiee (avance) depasse T.
MTIME_TEMOIN = int(time.time()) + 86400
TEST_MTIME = f"""\
import os
import unittest
from pathlib import Path


class Mtime(unittest.TestCase):
    def test_mtime_du_mutant(self):
        if "b + a" in Path("lib/calc.py").read_text():
            st = os.stat("lib/calc.py").st_mtime
            self.assertNotEqual(int(st), {MTIME_TEMOIN})
            self.assertGreater(st, {MTIME_TEMOIN})
"""


def test_b3_mtime_du_mutant_n_est_pas_dans_la_seconde_de_la_cible(montage):
    """B3 : un .pyc hors de la copie ne garde que mtime entier + taille ; un
    mutant de meme taille ecrit dans la seconde de la cible le reprendrait.
    Le vrai defaut (meme seconde que l'ecriture) depend de l'horloge : non
    testable sans chance, dette. Ce banc epingle le mecanisme : la cible de
    l'origine a un mtime T futur (copy2 le garde) ; le mutant doit en deriver
    (seconde differente de T, et apres T). Sans l'avance : il porte « maintenant »,
    le banc tombe, TUÉ au lieu de SURVIT. Epingle « apres T », plus que le
    contrat (« seconde differente »)."""
    m = montage(fichiers={"tests/test_mtime.py": TEST_MTIME})
    os.utime(m.depot / "lib" / "calc.py", (MTIME_TEMOIN, MTIME_TEMOIN))
    m.ref = empreinte(m.depot)
    r = m.lancer("lib/calc.py:2", "return b + a", "--delai", "30")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert tete(r) == "SURVIT", r.stdout
