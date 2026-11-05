"""Contrat R1 du lot 1b : `atelier-gate.sh --verdict <porte>`.

Reference : registre `atelier-claude-lot1b.md`, §Contrat A (points 1-12), cas
limites §D, et les decisions « implementeur : » (position du bloc CI, nom de
porte assaini, rang de collision, `code` d'une etape tuee).
Les numeros entre crochets renvoient au contrat : [A4] = point 4, [D5] = cas 5.
"""

import json
import os
import re
import subprocess
import time
from pathlib import Path

import pytest
from aide_gate import GATE, nom_fixe_journaux

DUREE = r"\(\d+\.\ds"
VERTE = re.compile(r"^✓ (?P<cle>\S+) \((?P<duree>\d+\.\d)s\)$")
ROUGE = re.compile(
    r"^✗ (?P<cle>\S+) \((?P<duree>\d+\.\d)s, code (?P<code>\d+)\) — (?P<diag>.*) — journal : (?P<journal>\S.*)$"
)


def man(portes, commandes):
    return {"portes": portes, "commandes": commandes}


def rouge(stdout, cle):
    for ligne in stdout.splitlines():
        m = ROUGE.match(ligne)
        if m and m["cle"] == cle:
            return m
    raise AssertionError(f"pas de ligne rouge pour {cle!r} dans :\n{stdout}")


def sans_durees(texte):
    return re.sub(DUREE, "(Xs", texte)


# ------------------------------------------------------------------ [A1] appel


def test_deux_positions_de_verdict_donnent_la_meme_sortie(lancer_porte, depot):
    d = depot(manifeste=man({"p": ["v", "r"]}, {"v": "true", "r": "echo boum; exit 3"}))
    a = lancer_porte(d, "--verdict", "p")
    b = lancer_porte(d, "p", "--verdict")
    assert a.returncode == b.returncode == 1
    assert sans_durees(a.stdout) == sans_durees(b.stdout)
    assert a.stderr == b.stderr == ""


@pytest.mark.parametrize(
    "args",
    [
        ["--verdict"],
        ["--verdict", "p", "q"],
        ["--verdict", "--verdict"],
        ["--verdict", "-x"],
        ["-x", "--verdict"],
        ["p", "x", "--verdict"],
    ],
    ids=["seul", "deux-portes", "double", "option-apres", "option-avant", "trois-args"],
)
def test_verdict_mal_forme_usage_sur_stderr_exit_2(lancer_porte, depot, compteur, args):
    c = compteur()
    d = depot(manifeste=man({"p": ["a"], "q": ["a"]}, {"a": c.commande}))
    r = lancer_porte(d, *args)
    assert r.returncode == 2
    assert r.stderr.startswith("usage: ")
    assert r.stdout == ""
    assert c.valeur() == 0


# ------------------------------------------- [A3] erreurs avant execution


def _sans_python3(tmp_path):
    """PATH ou python3 manque mais ou bash, git et les outils de base restent."""
    b = tmp_path / "bin-sans-python"
    b.mkdir()
    for outil in ("bash", "git", "rm", "cat", "dirname", "mktemp", "env", "sed", "head"):
        for dossier in os.environ["PATH"].split(os.pathsep):
            cible = Path(dossier) / outil
            if cible.is_file() and os.access(cible, os.X_OK):
                (b / outil).symlink_to(cible)
                break
    return str(b)


@pytest.mark.parametrize("cas", ["sans-manifeste", "illisible", "porte-inconnue", "sans-python3"])
def test_erreur_avant_execution_meme_message_et_exit_2_dans_les_deux_modes(
    lancer_porte, depot, tmp_path, cas
):
    env = None
    if cas == "sans-manifeste":
        d = depot()
    elif cas == "illisible":
        d = depot(manifeste="{oups")
    elif cas == "porte-inconnue":
        d = depot(manifeste=man({"b": [], "a": []}, {}))
    else:
        d = depot(manifeste=man({"p": ["a"]}, {"a": "true"}))
        env = {"PATH": _sans_python3(tmp_path)}
    classique = lancer_porte(d, "p", env=env)
    verdict = lancer_porte(d, "--verdict", "p", env=env)
    assert classique.returncode == verdict.returncode == 2
    assert verdict.stderr == classique.stderr
    assert verdict.stderr.startswith("atelier: ")
    assert verdict.stdout == classique.stdout == ""


def test_porte_vide_en_verdict(lancer_porte, depot):
    r = lancer_porte(depot(manifeste=man({"p": []}, {})), "--verdict", "p")
    assert r.returncode == 0
    assert r.stdout == "atelier: porte 'p' vide, rien a faire.\n"


# ------------------------------------------------------- [A4] execution


@pytest.mark.parametrize("mode", ["classique", "verdict"])
def test_etape_qui_lit_stdin_n_avale_pas_les_suivantes(lancer_porte, depot, mode):
    # [D5] Sans stdin /dev/null, `cat` lisait le here-string des etapes : la porte
    # rendait PASS sans avoir lance `faux`.
    d = depot(manifeste=man({"p": ["lit", "faux"]}, {"lit": "cat >/dev/null", "faux": "false"}))
    args = ["p"] if mode == "classique" else ["--verdict", "p"]
    r = lancer_porte(d, *args)
    assert r.returncode == 1
    sortie = r.stdout + r.stderr
    assert "PORTE p : FAIL (1 etape(s))" in sortie
    assert "PASS" not in sortie
    if mode == "verdict":
        lignes = r.stdout.splitlines()
        assert VERTE.match(lignes[0])["cle"] == "lit"
        assert ROUGE.match(lignes[1])["cle"] == "faux"


@pytest.mark.parametrize("mode", ["classique", "verdict"])
def test_stdin_des_etapes_est_vide_meme_si_la_porte_en_recoit(lancer_porte, depot, mode):
    d = depot(manifeste=man({"p": ["lit"]}, {"lit": "cat > vu.txt"}))
    args = ["p"] if mode == "classique" else ["--verdict", "p"]
    r = lancer_porte(d, *args, entree="donnee-de-la-porte\n")
    assert r.returncode == 0
    assert (d / "vu.txt").read_text() == ""


def test_etapes_dans_l_ordre_depuis_la_racine_sans_arret_au_rouge(lancer_porte, depot):
    d = depot(
        manifeste=man(
            {"p": ["un", "deux", "trois"]},
            {
                "un": "pwd >> ordre.txt; false",
                "deux": "echo deux >> ordre.txt",
                "trois": "echo trois >> ordre.txt",
            },
        )
    )
    (d / "sous").mkdir()
    r = lancer_porte(d / "sous", "--verdict", "p")
    assert r.returncode == 1
    assert (d / "ordre.txt").read_text().splitlines() == [str(d), "deux", "trois"]
    assert [ligne[:1] for ligne in r.stdout.splitlines()[:3]] == ["✗", "✓", "✓"]


def test_sortie_des_etapes_au_journal_et_rien_sur_la_porte(lancer_porte, depot):
    # [D4]
    cmd = "echo SUR-STDOUT; echo SUR-STDERR >&2"
    d = depot(manifeste=man({"p": ["a"]}, {"a": cmd}))
    r = lancer_porte(d, "--verdict", "p")
    assert r.returncode == 0
    assert "SUR-STDOUT" not in r.stdout and "SUR-STDERR" not in r.stdout
    assert r.stderr == ""
    journal = (d / ".git" / "atelier" / "porte-p-a.log").read_text().splitlines()
    assert journal[0] == f"$ {cmd}"
    assert set(journal[1:]) == {"SUR-STDOUT", "SUR-STDERR"}


def test_bavardage_du_profil_login_ne_sort_pas_sur_la_porte(lancer_porte, depot, env_porte):
    # [C] pas de sortie brute : le profil `bash -l` parle, la porte se tait.
    Path(env_porte["HOME"], ".bash_profile").write_text("echo BAVARD-PROFIL; echo BAVARD-ERR >&2\n")
    d = depot(manifeste=man({"pre-commit": ["a"]}, {"a": "true"}))
    r = lancer_porte(d, "--verdict", "pre-commit")
    assert r.returncode == 0
    assert "BAVARD" not in r.stdout + r.stderr


# ----------------------------------------------------------- [A6] [A9] lignes


def test_lignes_verte_rouge_absente_et_finale_exactes_sur_stdout(lancer_porte, depot):
    # [D6]
    d = depot(manifeste=man({"p": ["v", "r", "m"]}, {"v": "true", "r": "echo boum; exit 3"}))
    r = lancer_porte(d, "--verdict", "p")
    assert r.returncode == 1
    assert r.stderr == ""
    lignes = r.stdout.splitlines()
    assert len(lignes) == 4
    assert VERTE.match(lignes[0])["cle"] == "v"
    m = ROUGE.match(lignes[1])
    assert (m["cle"], m["code"], m["diag"], m["journal"]) == (
        "r",
        "3",
        "boum",
        ".git/atelier/porte-p-r.log",
    )
    assert lignes[2] == "~ m : absente du manifeste (etape sautee)"
    assert lignes[3] == "PORTE p : FAIL (1 etape(s))"


def test_porte_verte_sans_en_tete_ligne_finale_pass(lancer_porte, depot):
    d = depot(manifeste=man({"p": ["a", "b"]}, {"a": "true", "b": "true"}))
    r = lancer_porte(d, "--verdict", "p")
    assert r.returncode == 0
    lignes = r.stdout.splitlines()
    assert [VERTE.match(x)["cle"] for x in lignes[:2]] == ["a", "b"]
    assert lignes[2:] == ["PORTE p : PASS"]
    assert not any(x.startswith("atelier: porte") for x in lignes)


def test_manifeste_incomplet_memes_chaines_que_le_mode_classique_mais_sur_stdout(
    lancer_porte, depot
):
    d = depot(manifeste=man({"p": ["v", "m"]}, {"v": "true"}))
    classique = lancer_porte(d, "p")
    r = lancer_porte(d, "--verdict", "p")
    assert r.returncode == classique.returncode == 2
    assert r.stderr == ""
    lignes = r.stdout.splitlines()
    assert lignes[1] == "~ m : absente du manifeste (etape sautee)"
    assert lignes[2] == "PORTE p : MANIFESTE INCOMPLET (1 etape(s) introuvable(s))"
    ajout = [x for x in classique.stderr.splitlines() if x.startswith("atelier: ajouter ces cles")]
    assert lignes[3:] == ajout and ajout


# ------------------------------------------------------------- [D7] codes

CODES = {
    "vert": ({"p": ["v"]}, {"v": "true"}, 0),
    "rouge-et-vert": ({"p": ["r", "v"]}, {"r": "false", "v": "true"}, 1),
    "rouge-et-absente": ({"p": ["r", "m"]}, {"r": "false"}, 1),
    "absente-seule": ({"p": ["v", "m"]}, {"v": "true"}, 2),
    "commande-introuvable-127": ({"p": ["x"]}, {"x": "commande-introuvable-atelier-xyz"}, 1),
    "deux-rouges": ({"p": ["r", "s"]}, {"r": "exit 4", "s": "exit 5"}, 1),
}


@pytest.mark.parametrize("cas", list(CODES))
def test_code_de_sortie_egal_au_mode_classique(lancer_porte, depot, cas):
    portes, cmds, attendu = CODES[cas]
    d = depot(manifeste=man(portes, cmds))
    v = lancer_porte(d, "--verdict", "p")
    c = lancer_porte(d, "p")
    assert v.returncode == attendu
    assert c.returncode == attendu
    if cas == "commande-introuvable-127":
        assert rouge(v.stdout, "x")["code"] == "127"
    if cas == "deux-rouges":
        assert v.stdout.splitlines()[-1] == "PORTE p : FAIL (2 etape(s))"


def test_etape_tuee_par_un_signal_code_128_plus_n(lancer_porte, depot):
    # Decision implementeur : `code <n>` d'une etape tuee = 128+n.
    d = depot(manifeste=man({"p": ["k"]}, {"k": "kill -TERM $$"}))
    r = lancer_porte(d, "--verdict", "p")
    assert r.returncode == 1
    assert rouge(r.stdout, "k")["code"] == "143"


# -------------------------------------------------------- [A8] [D8] diagnostic

DIAGNOSTICS = {
    "a-bloc-croix-et-suite-indentee": (
        "  ✗ test_banc\n      tests/f.py:12: assert 1 == 2\n",
        "test_banc — tests/f.py:12: assert 1 == 2",
    ),
    "a-croix-suite-non-indentee": ("✗ seul\nsuite au meme niveau\n", "seul"),
    "a-croix-suite-vide": ("✗ seul\n\n      loin\n", "seul"),
    "a-ne-compile-pas": ("  ✗ ne compile pas : src/x.rs\n", "ne compile pas : src/x.rs"),
    "a-prime-sur-error": ("error: avant\n✗ la croix\n", "la croix"),
    "b-fichier-ligne-colonne": (
        "debut\nsrc/f.c:12:5: attention ici\n",
        "src/f.c:12:5: attention ici",
    ),
    "b-module-not-found": (
        "Traceback (most recent call last):\n  File \"x.py\", line 1\nModuleNotFoundError: No module named 'x'\n",
        "ModuleNotFoundError: No module named 'x'",
    ),
    "b-gravite-insensible-a-la-casse-en-tete": ("rien\nFAILURE ici\n", "FAILURE ici"),
    "b-fatal": ("rien\nfatal: pas un depot\n", "fatal: pas un depot"),
    "b-panic-en-tete": ("rien\npanicked at x\n", "panicked at x"),
    # [M2] forme reelle de rustc >= 1.86 (identifiant de fil entre le nom et
    # `panicked`, A11) ; la forme sans identifiant reste reconnue.
    "b-panic-rust-thread": (
        "rien\nthread 'main' (692383) panicked at src/lib.rs:3:5:\n",
        "thread 'main' (692383) panicked at src/lib.rs:3:5:",
    ),
    "b-panic-rust-thread-sans-identifiant": (
        "rien\nthread 'main' panicked at src/lib.rs:3:5:\n",
        "thread 'main' panicked at src/lib.rs:3:5:",
    ),
    # Repro A11 : binaire qui ecrit une ligne puis panique (hors `cargo test`).
    "b-panic-rust-binaire-apres-une-ligne": (
        (
            "chargement de la configuration\n"
            "thread 'main' (692383) panicked at src/main.rs:4:14:\n"
            "index out of bounds: the len is 3 but the index is 7\n"
            "note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace\n"
        ),
        "thread 'main' (692383) panicked at src/main.rs:4:14:",
    ),
    "b-panic-rust-fil-de-banc": (
        "running 1 test\nthread 'tests::longueur' (595106) panicked at src/lib.rs:16:21:\n",
        "thread 'tests::longueur' (595106) panicked at src/lib.rs:16:21:",
    ),
    "b-erreur-francais-en-tete": ("rien\nErreur grave\n", "Erreur grave"),
    "c-premiere-non-vide-nettoyee": (
        "\n\n   premiere   ligne\tici  \nseconde\n",
        "premiere ligne ici",
    ),
    "c-ansi-retire": ("\x1b[31mrouge vif\x1b[0m\n", "rouge vif"),
    "b-ansi-retire": ("rien\n\x1b[1;31merror\x1b[0m: boum\n", "error: boum"),
    "d-seulement-des-lignes-tests": ("TESTS delta : FAIL — 1 rouge\n", "(aucune sortie)"),
}


@pytest.mark.parametrize("cas", list(DIAGNOSTICS))
def test_premier_diagnostic(lancer_porte, depot, cas):
    contenu, attendu = DIAGNOSTICS[cas]
    d = depot(
        manifeste=man({"p": ["e"]}, {"e": "cat sortie.txt; exit 1"}),
        fichiers={"sortie.txt": contenu},
    )
    r = lancer_porte(d, "--verdict", "p")
    assert r.returncode == 1
    assert rouge(r.stdout, "e")["diag"] == attendu


def test_diagnostic_journal_vide_aucune_sortie(lancer_porte, depot):
    d = depot(manifeste=man({"p": ["e"]}, {"e": "exit 1"}))
    assert rouge(lancer_porte(d, "--verdict", "p").stdout, "e")["diag"] == "(aucune sortie)"


def test_diagnostic_saute_la_ligne_dollar_meme_si_elle_contient_error(lancer_porte, depot):
    d = depot(manifeste=man({"p": ["e"]}, {"e": "echo bonjour; : error fail fatal; exit 1"}))
    assert rouge(lancer_porte(d, "--verdict", "p").stdout, "e")["diag"] == "bonjour"


def test_diagnostic_long_coupe_a_160_avec_points_de_suspension(lancer_porte, depot):
    texte = "error " + "x" * 494
    d = depot(
        manifeste=man({"p": ["e"]}, {"e": "cat sortie.txt; exit 1"}),
        fichiers={"sortie.txt": texte + "\n"},
    )
    diag = rouge(lancer_porte(d, "--verdict", "p").stdout, "e")["diag"]
    assert diag.endswith("…")
    assert len(diag) in (160, 161)
    assert texte.startswith(diag[:-1])


def test_diagnostic_long_coupe_apres_concatenation_du_cas_a(lancer_porte, depot):
    # Decision implementeur : la coupe s'applique au diagnostic final.
    contenu = "✗ " + "b" * 100 + "\n    " + "s" * 100 + "\n"
    d = depot(
        manifeste=man({"p": ["e"]}, {"e": "cat sortie.txt; exit 1"}),
        fichiers={"sortie.txt": contenu},
    )
    diag = rouge(lancer_porte(d, "--verdict", "p").stdout, "e")["diag"]
    complet = "b" * 100 + " — " + "s" * 100
    assert diag.endswith("…")
    assert len(diag) in (160, 161)
    assert complet.startswith(diag[:-1])


# ---------------------------------------------------- [A7] [D9] lignes par suite

SUITES = (
    "TESTS delta [a] : PASS — 3 tests\n"
    "  lents     : 1.0s test_x\n"
    "  journal   : .git/atelier/tests-delta.a.log\n"
    "TESTS delta [b] : FAIL — 1 rouge\n"
    "  ✗ test_b\n"
    "  selection : tests/b\n"
    "  journal   : .git/atelier/tests-delta.b.log\n"
    "⚠ 130.0s : le delai Bash est de 120 s\n"
    "  TESTS delta : PASS — indentee, pas en colonne 0\n"
    "TESTS de quoi sans deux-points\n"
)


def test_lignes_tests_recopiees_verbatim_dans_l_ordre_et_rien_d_autre(lancer_porte, depot):
    d = depot(
        manifeste=man({"p": ["t", "v"]}, {"t": "cat sortie.txt; exit 1", "v": "true"}),
        fichiers={"sortie.txt": SUITES},
    )
    r = lancer_porte(d, "--verdict", "p")
    lignes = r.stdout.splitlines()
    assert ROUGE.match(lignes[0])["cle"] == "t"
    assert lignes[1:3] == [
        "  TESTS delta [a] : PASS — 3 tests",
        "  TESTS delta [b] : FAIL — 1 rouge",
    ]
    assert VERTE.match(lignes[3])["cle"] == "v"
    assert lignes[4:] == ["PORTE p : FAIL (1 etape(s))"]


@pytest.mark.parametrize(
    "ligne",
    [
        "TESTS delta : PASS — 12 tests",
        "TESTS delta [a] : RIEN A LANCER — rien touche",
        "TESTS complet [b] : SANS OBJET — pas de cle 'complet' dans cette suite",
    ],
    ids=["a-plat", "rien-a-lancer_porte", "sans-objet"],
)
def test_une_ligne_tests_sous_une_etape_verte(lancer_porte, depot, ligne):
    d = depot(
        manifeste=man({"p": ["t"]}, {"t": "cat sortie.txt"}),
        fichiers={"sortie.txt": "bruit\n" + ligne + "\nfin\n"},
    )
    r = lancer_porte(d, "--verdict", "p")
    assert r.returncode == 0
    lignes = r.stdout.splitlines()
    assert VERTE.match(lignes[0])
    assert lignes[1:] == ["  " + ligne, "PORTE p : PASS"]


# ------------------------------------------------------- [A5] [D10] journaux


def test_nom_de_journal_assaini(lancer_porte, depot):
    d = depot(manifeste=man({"p": ["test:delta"]}, {"test:delta": "exit 1"}))
    r = lancer_porte(d, "--verdict", "p")
    assert rouge(r.stdout, "test:delta")["journal"] == ".git/atelier/porte-p-test_delta.log"
    assert (d / ".git" / "atelier" / "porte-p-test_delta.log").is_file()


def test_nom_de_porte_assaini_dans_le_journal(lancer_porte, depot):
    d = depot(manifeste=man({"p:q/r": ["a"]}, {"a": "exit 1"}))
    r = lancer_porte(d, "--verdict", "p:q/r")
    assert rouge(r.stdout, "a")["journal"] == ".git/atelier/porte-p_q_r-a.log"


@pytest.mark.parametrize(
    "cles,attendus",
    [
        (["a", "a"], ["porte-p-a.log", "porte-p-a-2.log"]),
        (["a:b", "a_b"], ["porte-p-a_b.log", "porte-p-a_b-2.log"]),
        (["m", "a", "a"], [None, "porte-p-a.log", "porte-p-a-3.log"]),
    ],
    ids=["cle-repetee", "collision-assainie", "rang-compte-l-absente"],
)
def test_collision_de_journal_suffixe_par_le_rang(lancer_porte, depot, cles, attendus):
    cmds = {k: f"echo sortie-{i}; exit 1" for i, k in enumerate(cles) if k != "m"}
    d = depot(manifeste=man({"p": cles}, cmds))
    r = lancer_porte(d, "--verdict", "p")
    vus = [m["journal"] for m in (ROUGE.match(x) for x in r.stdout.splitlines()) if m]
    assert vus == [".git/atelier/" + a for a in attendus if a]
    for a in attendus:
        if a:
            assert (d / ".git" / "atelier" / a).is_file()


def test_journal_ecrase_a_chaque_passage(lancer_porte, depot):
    d = depot(manifeste=man({"p": ["a"]}, {"a": "cat src.txt"}), fichiers={"src.txt": "premier\n"})
    lancer_porte(d, "--verdict", "p")
    (d / "src.txt").write_text("second\n")
    lancer_porte(d, "--verdict", "p")
    assert (d / ".git" / "atelier" / "porte-p-a.log").read_text() == "$ cat src.txt\nsecond\n"


def test_journal_cite_est_celui_de_l_etape(lancer_porte, depot):
    d = depot(
        manifeste=man({"p": ["a", "b"]}, {"a": "echo de-a; exit 1", "b": "echo de-b; exit 1"})
    )
    r = lancer_porte(d, "--verdict", "p")
    for cle in ("a", "b"):
        assert f"de-{cle}" in (d / rouge(r.stdout, cle)["journal"]).read_text()


# ---------------------------------------------------- [A5] [D11] worktree


def test_worktree_journaux_sous_son_git_dir_chemin_absolu(lancer_porte, depot, git, tmp_path):
    d = depot(manifeste=man({"p": ["a"]}, {"a": "exit 1"}))
    wt = tmp_path / "wt"
    git(d, "worktree", "add", "-q", str(wt), "-b", "wt")
    gd = Path(git(wt, "rev-parse", "--absolute-git-dir"))
    r = lancer_porte(wt, "--verdict", "p")
    journal = rouge(r.stdout, "a")["journal"]
    assert journal == str(gd / "atelier" / "porte-p-a.log")
    assert Path(journal).is_file()
    assert not (d / ".git" / "atelier" / "porte-p-a.log").exists()


# --------------------------------------------------- [A11] [D12] hors git


def test_hors_git_journaux_absolus_sous_un_temporaire(lancer_porte, tmp_path, env_porte):
    h = tmp_path / "horsgit"
    (h / ".claude").mkdir(parents=True)
    (h / ".claude" / "project.json").write_text(
        json.dumps(man({"p": ["a", "v"]}, {"a": "echo hors; exit 1", "v": "true"}))
    )
    r = lancer_porte(h, "--verdict", "p")
    assert r.returncode == 1
    journal = Path(rouge(r.stdout, "a")["journal"])
    assert journal.is_absolute()
    assert journal.is_file() and "hors" in journal.read_text()
    assert h not in journal.parents
    assert Path(env_porte["TMPDIR"]) in journal.parents
    assert not (h / ".git").exists()


# ---------------------------------------------------------- [A10] [D13] CI


def test_ci_deverse_le_journal_de_l_etape_rouge_apres_ses_lignes_tests(lancer_porte, depot):
    d = depot(
        manifeste=man({"p": ["r", "v"]}, {"r": "cat sortie.txt; exit 1", "v": "echo SORTIE-VERTE"}),
        fichiers={"sortie.txt": "SORTIE-ROUGE\nTESTS delta : FAIL — 1 rouge\n"},
    )
    r = lancer_porte(d, "--verdict", "p", env={"CI": "1"})
    assert r.returncode == 1
    lignes = r.stdout.splitlines()
    assert ROUGE.match(lignes[0])["cle"] == "r"
    assert lignes[1] == "  TESTS delta : FAIL — 1 rouge"
    assert lignes[2] == "---- journal complet [r] ----"
    journal = (d / ".git" / "atelier" / "porte-p-r.log").read_text().splitlines()
    assert lignes[3 : 3 + len(journal)] == journal
    assert journal[0] == "$ cat sortie.txt; exit 1"
    assert "SORTIE-VERTE" not in r.stdout
    assert "journal complet [v]" not in r.stdout
    assert lignes[-1] == "PORTE p : FAIL (1 etape(s))"


@pytest.mark.parametrize("ci", [None, ""], ids=["absente", "vide"])
def test_hors_ci_jamais_de_journal_deverse(lancer_porte, depot, ci):
    d = depot(manifeste=man({"p": ["r"]}, {"r": "echo SORTIE-ROUGE; exit 1"}))
    r = lancer_porte(d, "--verdict", "p", env={"CI": ci})
    assert "journal complet" not in r.stdout
    assert len(r.stdout.splitlines()) == 2


# -------------------------------------------------------------- [A12] hooks


@pytest.mark.parametrize("hook,porte", [("pre-commit", "pre-commit"), ("pre-push", "pre-push")])
def test_hooks_modeles_appellent_verdict(racine, hook, porte):
    texte = (racine / "modeles" / "githooks" / hook).read_text()
    assert re.search(rf"atelier-gate\.sh\"? --verdict {porte}\s*$", texte, re.MULTILINE)


@pytest.mark.parametrize("hook", ["pre-commit", "pre-push"])
def test_hooks_du_depot_identiques_aux_modeles(racine, hook):
    d, m = racine / ".githooks" / hook, racine / "modeles" / "githooks" / hook
    assert d.resolve() == m.resolve() or d.read_bytes() == m.read_bytes()


def test_ci_yml_inchange_par_rapport_a_main(racine):
    chemin = "modeles/github-workflows/ci.yml"
    # Clone superficiel (CI, fetch-depth 1) : `main` peut ne pas exister localement.
    ref = None
    for candidate in ("main", "origin/main"):
        v = subprocess.run(
            [
                "git",
                "-C",
                str(racine),
                "rev-parse",
                "--verify",
                "--quiet",
                f"{candidate}^{{commit}}",
            ],
            capture_output=True,
            check=False,
        )
        if v.returncode == 0:
            ref = candidate
            break
    if ref is None:
        pytest.skip("ni `main` ni `origin/main` n'est resoluble (clone superficiel)")
    r = subprocess.run(
        ["git", "-C", str(racine), "show", f"{ref}:{chemin}"], capture_output=True, check=False
    )
    assert r.returncode == 0
    assert (racine / chemin).read_bytes() == r.stdout


# =====================================================================
# Correctifs apres relecture (registre lot 1b, « Contrat des correctifs »)
# K1 = S1, K4 = S4/R1, K6 = R2, K7 = R4. Bancs ecrits depuis le contrat.
# =====================================================================

# ------------------------------------- [K1] [S1] manifeste de forme inattendue

FORMES_INATTENDUES = {
    "racine-liste": "[]",
    "racine-nombre": "3",
    "portes-liste": json.dumps({"portes": [], "commandes": {}}),
    "porte-null": json.dumps({"portes": {"p": None}, "commandes": {}}),
    "porte-nombre": json.dumps({"portes": {"p": 3}, "commandes": {}}),
    "commandes-liste": json.dumps({"portes": {"p": ["a"]}, "commandes": ["a"]}),
    # Variante partielle de S1 : avant correctif, seule `a` tournait, PASS exit 0.
    "etape-non-chaine": json.dumps(
        {"portes": {"p": ["a", ["b"], "c"]}, "commandes": {"a": "@A@", "b": "true", "c": "false"}}
    ),
}


@pytest.mark.parametrize("mode", ["classique", "verdict"])
@pytest.mark.parametrize("forme", list(FORMES_INATTENDUES))
def test_manifeste_de_forme_inattendue_illisible_exit_2_sans_etape(
    lancer_porte, depot, compteur, forme, mode
):
    c = compteur()
    texte = FORMES_INATTENDUES[forme].replace("@A@", c.commande)
    d = depot(manifeste=texte)
    args = ["p"] if mode == "classique" else ["--verdict", "p"]
    r = lancer_porte(d, *args)
    assert r.returncode == 2, r.stdout + r.stderr
    assert r.stderr.startswith("atelier: manifeste illisible — "), r.stderr
    assert "Traceback" not in r.stderr
    assert r.stdout == ""
    assert c.valeur() == 0


@pytest.mark.parametrize("mode", ["classique", "verdict"])
def test_porte_reellement_vide_reste_exit_0_dans_les_deux_modes(lancer_porte, depot, mode):
    d = depot(manifeste=man({"p": []}, {}))
    args = ["p"] if mode == "classique" else ["--verdict", "p"]
    r = lancer_porte(d, *args)
    assert r.returncode == 0
    assert "atelier: porte 'p' vide, rien a faire." in r.stdout + r.stderr


# ------------------------------- [K4] [S4] [R1] exception de la porte sur une etape

ERREUR_PORTE = (
    r"^✗ {cle} \(0\.0s, code -\) — erreur de la porte : {type}: .+ — journal : \(aucun\)$"
)


def _ligne_erreur_porte(stdout, cle, type_):
    motif = re.compile(ERREUR_PORTE.format(cle=re.escape(cle), type=type_))
    return [x for x in stdout.splitlines() if motif.match(x)]


@pytest.mark.parametrize("mode_echec", ["nom-trop-long", "journal-occupe-par-un-dossier"])
def test_journal_impossible_a_ouvrir_etape_en_echec_et_les_suivantes_tournent(
    lancer_porte, depot, compteur, mode_echec
):
    apres = compteur("apres")
    if mode_echec == "nom-trop-long":
        cle, type_ = "x" * 300, "OSError"
    else:
        cle, type_ = "b", "IsADirectoryError"
    d = depot(
        manifeste=man({"p": ["a", cle, "c"]}, {"a": "true", cle: "true", "c": apres.commande})
    )
    if mode_echec == "journal-occupe-par-un-dossier":
        (d / ".git" / "atelier" / "porte-p-b.log").mkdir(parents=True)
    r = lancer_porte(d, "--verdict", "p")
    assert "Traceback" not in r.stdout + r.stderr
    assert r.returncode == 1, r.stdout + r.stderr
    assert len(_ligne_erreur_porte(r.stdout, cle, type_)) == 1, r.stdout
    assert apres.valeur() == 1
    lignes = r.stdout.splitlines()
    assert VERTE.match(lignes[0])["cle"] == "a"
    assert VERTE.match(lignes[2])["cle"] == "c"
    assert lignes[-1] == "PORTE p : FAIL (1 etape(s))"


def test_erreur_de_la_porte_et_absente_fail_l_emporte_exit_1(lancer_porte, depot):
    cle = "x" * 300
    d = depot(manifeste=man({"p": [cle, "m"]}, {cle: "true"}))
    r = lancer_porte(d, "--verdict", "p")
    assert "Traceback" not in r.stdout + r.stderr
    assert r.returncode == 1
    assert _ligne_erreur_porte(r.stdout, cle, "OSError")
    assert "~ m : absente du manifeste (etape sautee)" in r.stdout.splitlines()
    assert r.stdout.splitlines()[-1].startswith("PORTE p : FAIL")


def test_hors_git_dossier_de_journaux_inutilisable_jamais_de_trace(
    lancer_porte, tmp_path, env_porte
):
    # [K4] [K5] [L1] le nom fixe des journaux hors git
    # (`$TMPDIR/atelier-porte-<uid>-<hash racine>`) occupe par un fichier : la porte
    # rend une ligne PORTE, jamais une trace.
    h = tmp_path / "horsgit"
    (h / ".claude").mkdir(parents=True)
    (h / ".claude" / "project.json").write_text(json.dumps(man({"p": ["a"]}, {"a": "true"})))
    nom_fixe_journaux(env_porte["TMPDIR"], h).write_text("occupe\n")
    r = lancer_porte(h, "--verdict", "p")
    assert "Traceback" not in r.stdout + r.stderr
    assert r.returncode in (0, 1)
    assert r.stdout.splitlines()[-1].startswith("PORTE p : ")


# ------------------------------------------- [K6] [R2] locale non UTF-8


def _locale_non_utf8():
    try:
        sortie = subprocess.run(
            ["locale", "-a"], capture_output=True, text=True, check=False
        ).stdout.split()
    except FileNotFoundError:
        return None
    for nom in sortie:
        if nom.lower().endswith((".iso88591", ".iso885915", ".iso88592")):
            enc = subprocess.run(
                ["python3", "-c", "import sys; print(sys.stdout.encoding)"],
                env=dict(
                    {
                        k: v
                        for k, v in os.environ.items()
                        if k not in ("PYTHONIOENCODING", "PYTHONUTF8")
                    },
                    LC_ALL=nom,
                ),
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
            if enc and "utf" not in enc.lower():
                return nom
    return None


@pytest.fixture
def lancer_en_latin(env_porte):
    loc = _locale_non_utf8()
    if loc is None:
        pytest.skip("aucune locale non UTF-8 installee (locale -a)")

    def _lancer(cwd, *args):
        e = dict(env_porte, LC_ALL=loc)
        e.pop("PYTHONIOENCODING", None)
        e.pop("PYTHONUTF8", None)
        r = subprocess.run(
            ["bash", str(GATE), *args],
            cwd=cwd,
            env=e,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=120,
        )
        # Decodage tolerant : le banc ne doit pas echouer sur l'encodage choisi par la porte.
        return (
            r.returncode,
            r.stdout.decode("utf-8", "replace"),
            r.stderr.decode("utf-8", "replace"),
        )

    return _lancer


def test_locale_non_utf8_pass_exit_0_et_json_ecrit(lancer_en_latin, depot):
    d = depot(manifeste={"portes": {"pre-commit": ["v"]}, "commandes": {"v": "true"}})
    code, out, err = lancer_en_latin(d, "--verdict", "pre-commit")
    assert "UnicodeEncodeError" not in err
    assert code == 0, out + err
    assert out.splitlines()[-1] == "PORTE pre-commit : PASS"
    cache = d / ".git" / "atelier" / "porte-pre-commit.json"
    assert cache.is_file()
    assert json.loads(cache.read_text())["verdict"] == "PASS"


def test_locale_non_utf8_fail_exit_1_toutes_les_lignes(lancer_en_latin, depot):
    d = depot(manifeste=man({"p": ["r", "v"]}, {"r": "echo boum; exit 1", "v": "true"}))
    code, out, err = lancer_en_latin(d, "--verdict", "p")
    assert "UnicodeEncodeError" not in err
    assert code == 1, out + err
    lignes = out.splitlines()
    assert len(lignes) == 3
    assert lignes[-1] == "PORTE p : FAIL (1 etape(s))"


# ------------------------------------------------- [K7] [R4] collision re-testee


@pytest.mark.parametrize(
    "cles",
    [
        ["a", "a-5", "c", "d", "a"],
        ["a", "a-3", "a", "a-3"],
        ["a", "a", "a-2", "a-2"],
    ],
    ids=["suffixe-egal-cle-anterieure", "suffixe-puis-cle-suffixee", "cle-egale-suffixe-anterieur"],
)
def test_deux_etapes_n_ecrivent_jamais_le_meme_journal(lancer_porte, depot, cles):
    # Cles distinctes = sorties distinctes : un journal ecrase par une autre cle se voit.
    cmds = {k: f"echo sortie-de-{k}; exit 1" for k in cles}
    d = depot(manifeste=man({"p": cles}, cmds))
    r = lancer_porte(d, "--verdict", "p")
    journaux = [m["journal"] for m in (ROUGE.match(x) for x in r.stdout.splitlines()) if m]
    assert len(journaux) == len(cles), r.stdout
    assert len(set(journaux)) == len(cles), journaux
    for cle, j in zip(cles, journaux):
        assert (d / j).read_text() == f"$ echo sortie-de-{cle}; exit 1\nsortie-de-{cle}\n"


# =====================================================================
# Correctifs apres adverse 1 (registre lot 1b, « Contrat des correctifs apres
# adverse 1 ») : L4 (transport des etapes), L5 (premier diagnostic sur le
# corpus reel), L6 (verrou : journaux). Constats sources A4, A8, A5, A6.
# =====================================================================

MODES = ["classique", "verdict"]


def _lancer_mode(lancer_porte, d, mode, porte="p"):
    return lancer_porte(d, porte) if mode == "classique" else lancer_porte(d, "--verdict", porte)


# ------------------------------------------- [L4] [A4] [A8] transport des etapes


@pytest.mark.parametrize("mode", MODES)
def test_commande_a_saut_de_ligne_s_execute_entiere_fail(lancer_porte, depot, mode):
    # Repro A4 : "true\nfalse" etait coupee en `t`=true et une etape `false` vide.
    d = depot(manifeste=man({"pre-commit": ["t"]}, {"t": "true\nfalse"}))
    r = _lancer_mode(lancer_porte, d, mode, "pre-commit")
    assert r.returncode == 1, r.stdout + r.stderr
    sortie = r.stdout + r.stderr
    assert "PORTE pre-commit : FAIL (1 etape(s))" in sortie.splitlines(), sortie
    if mode == "verdict":
        assert rouge(r.stdout, "t")["code"] == "1"
        assert not any(x.startswith("✓ ") for x in r.stdout.splitlines()), r.stdout
        assert not (d / ".git" / "atelier" / "porte-pre-commit.json").exists()


@pytest.mark.parametrize("mode", MODES)
def test_commande_a_saut_de_ligne_retour_chariot_et_tabulation_transportee_octet_pour_octet(
    lancer_porte, depot, tmp_path, mode
):
    sortie = tmp_path / "recu"
    d = depot(manifeste=man({"p": ["e"]}, {"e": f"printf '%s' 'a\tb\rc\nd' > '{sortie}'"}))
    r = _lancer_mode(lancer_porte, d, mode)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sortie.read_bytes() == b"a\tb\rc\nd"


CLES_ET_COMMANDES_INTERDITES = {
    "cle-tabulation": ("x\ttrue", "{c}"),
    "cle-saut-de-ligne": ("x\ny", "{c}"),
    "cle-retour-chariot": ("x\ry", "{c}"),
    "cle-octet-nul": ("x\0y", "{c}"),
    "commande-octet-nul": ("x", "{c}\0; true"),
    # [M3] A12 : la cle vide perdait sa cle au transport (la commande devenait la cle).
    "cle-vide": ("", "{c}"),
}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("cas", list(CLES_ET_COMMANDES_INTERDITES))
def test_cle_ou_commande_a_caractere_interdit_manifeste_illisible_exit_2(
    lancer_porte, depot, compteur, mode, cas
):
    c = compteur()
    cle, cmd = CLES_ET_COMMANDES_INTERDITES[cas]
    d = depot(manifeste=man({"p": ["v", cle]}, {"v": c.commande, cle: cmd.format(c=c.commande)}))
    r = _lancer_mode(lancer_porte, d, mode)
    assert r.returncode == 2, r.stdout + r.stderr
    assert r.stderr.startswith("atelier: manifeste illisible — "), r.stderr
    assert r.stdout == ""
    assert c.valeur() == 0


@pytest.mark.parametrize("mode", MODES)
def test_cle_vide_a_commande_rouge_jamais_de_pass_exit_2_sans_json(lancer_porte, depot, mode):
    # [M3] Repro A12 : `"":"false"` donnait `✓ false`, PASS, rc=0 et le JSON ecrit.
    d = depot(manifeste=man({"pre-commit": ["", "t"]}, {"": "false", "t": "true"}))
    r = _lancer_mode(lancer_porte, d, mode, "pre-commit")
    assert r.returncode == 2, r.stdout + r.stderr
    assert r.stderr.startswith("atelier: manifeste illisible — "), r.stderr
    assert "PASS" not in r.stdout + r.stderr
    assert not (d / ".git" / "atelier" / "porte-pre-commit.json").exists()


CLES_MARQUEURS = ["ABSENTE", "MANIFESTE_INVALIDE", "PORTE_INCONNUE", "PORTE_INCONNUE_ok"]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("cle", CLES_MARQUEURS)
def test_cle_homonyme_d_un_marqueur_interne_est_une_cle_normale(
    lancer_porte, depot, compteur, mode, cle
):
    # [M3] miroir A12 (E2) : ces cles imitaient les marqueurs du transport -> exit 2
    # « manifeste illisible — true » ou « Portes connues : true ».
    c = compteur()
    d = depot(manifeste=man({"p": [cle]}, {cle: c.commande + "; true"}))
    r = _lancer_mode(lancer_porte, d, mode)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stderr == "", r.stderr
    assert c.valeur() == 1
    assert "PORTE p : PASS" in r.stdout.splitlines(), r.stdout
    if mode == "verdict":
        assert VERTE.match(r.stdout.splitlines()[0])["cle"] == cle, r.stdout


@pytest.mark.parametrize("mode", MODES)
def test_cle_absente_litterale_executee_et_vraie_absente_toujours_signalee(
    lancer_porte, depot, compteur, mode
):
    # [M3] la cle `ABSENTE` tourne ; l'etape `manque`, reellement absente, reste
    # signalee (exit 2) : le marqueur interne ne se confond avec aucune des deux.
    c = compteur()
    d = depot(manifeste=man({"p": ["ABSENTE", "manque"]}, {"ABSENTE": c.commande}))
    r = _lancer_mode(lancer_porte, d, mode)
    assert r.returncode == 2, r.stdout + r.stderr
    assert c.valeur() == 1
    sortie = r.stdout + r.stderr
    assert "manque" in sortie and "absente" in sortie, sortie
    assert "manifeste illisible" not in sortie, sortie


@pytest.mark.parametrize("mode", MODES)
def test_manifeste_de_plus_de_128_kio_d_etapes_pas_d_e2big_code_selon_les_etapes(
    lancer_porte, depot, mode
):
    # A8 : plus de 128 Kio d'etapes au total (trois commandes de 50 000 octets,
    # chacune sous MAX_ARG_STRLEN : une commande seule au-dela ne passerait pas
    # `bash -lc`, et le contrat ne le demande pas) ; `manque` absente -> exit 2
    # (voir CODES « absente-seule »), comme avec des commandes courtes.
    cles = ["a", "b", "c"]
    d = depot(manifeste=man({"p": [*cles, "manque"]}, {k: "true #" + k * 50_000 for k in cles}))
    r = _lancer_mode(lancer_porte, d, mode)
    sortie = r.stdout + r.stderr
    assert "trop longue" not in sortie and "too long" not in sortie, sortie[:300]
    assert r.returncode == 2, sortie[:300]
    if mode == "verdict":
        for k in cles:
            assert any(x.startswith(f"✓ {k} (") for x in r.stdout.splitlines()), r.stdout[:300]


# ------------------------------------------------ [L5] [A5] diagnostic, corpus reel

# Sorties reelles (ruff, pytest, cargo, clippy) et recopiees (tsc, eslint, gcc,
# go test, journaux horodates) du corpus de la passe adverse 1, chemins de
# l'usager neutralises. L'attendu de chacune est celui de la regle de la passe
# adverse (`adv1/regle.py`), que le contrat L5 adopte.
# [M2] sauf les trois `cargo-test*` : la ligne de panique (`thread '<banc>' (<id>)
# panicked at <lieu>`, presente dans chaque sortie avant `error: test failed`)
# devient l'attendu, decision du registre apres l'adverse 2 (A11).
CORPUS = Path(__file__).parent / "donnees" / "diagnostic"
ATTENDUS = json.loads((CORPUS / "attendus.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("nom", sorted(ATTENDUS))
def test_premier_diagnostic_sur_sortie_reelle(lancer_porte, depot, nom):
    d = depot(
        manifeste=man({"p": ["e"]}, {"e": "cat sortie.txt; exit 1"}),
        fichiers={"sortie.txt": (CORPUS / f"{nom}.txt").read_text(encoding="utf-8")},
    )
    r = lancer_porte(d, "--verdict", "p")
    assert r.returncode == 1
    assert rouge(r.stdout, "e")["diag"] == ATTENDUS[nom]


# ------------------------------------------------- [L6] [A6] verrou : journaux


def test_deux_portes_concurrentes_chacune_affiche_sa_propre_ligne_tests(depot, env_porte, tmp_path):
    # Repro A6 : A (verte, lente) et B (rouge) concurrentes, meme porte, meme
    # worktree. A signale son debut, puis attend `go` (cree par l'etape de B) au
    # plus 4 s : sans verrou, B ecrase le journal de A pendant son attente ; avec
    # verrou, B attend A. L'issue correcte ne depend pas du delai.
    marque = tmp_path / "a-demarre"
    go = tmp_path / "go"
    cmd = (
        'echo "TESTS PASS : etape vue par $ROLE"; '
        f"if [ \"$ROLE\" = A ]; then : > '{marque}'; i=0; "
        f"while [ ! -e '{go}' ] && [ $i -lt 40 ]; do sleep 0.1; i=$((i+1)); done; exit 0; fi; "
        f": > '{go}'; exit 1"
    )
    d = depot(manifeste=man({"p": ["s"]}, {"s": cmd}))

    def porte(role):
        return subprocess.Popen(
            ["bash", str(GATE), "--verdict", "p"],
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
        fin = time.monotonic() + 20
        while not marque.exists():
            assert time.monotonic() < fin, "A n'a jamais demarre son etape"
            time.sleep(0.02)
        b = porte("B")
        sb, _ = b.communicate(timeout=60)
        sa, _ = a.communicate(timeout=60)
    finally:
        for p in (a, b):
            if p is not None and p.poll() is None:
                p.kill()
                p.wait()
    assert a.returncode == 0 and b.returncode == 1, sa + sb
    tests_a = [x for x in sa.splitlines() if x.startswith("  TESTS ")]
    tests_b = [x for x in sb.splitlines() if x.startswith("  TESTS ")]
    assert tests_a == ["  TESTS PASS : etape vue par A"], sa
    assert tests_b == ["  TESTS PASS : etape vue par B"], sb
    # Le journal cite par B est le sien.
    assert "etape vue par B" in (d / rouge(sb, "s")["journal"]).read_text()
