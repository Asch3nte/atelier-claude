"""Bancs de hooks/garde_bash.py (PreToolUse Bash), ecrits depuis le contrat.

Source : registre atelier-claude-lot2-garde.md (Contrat, Amendements, Populations
residuelles). Le garde est un garde-fou de dissuasion, pas un bac a sable.

Montage : chaque banc envoie du JSON au hook (jamais une commande executee).
HOME du hook est un dossier temporaire (jamais le vrai) ; les jetons `@D@`
(racine du depot), `@H@` (HOME), `@S@` (dossier neuf hors depot, tenant lieu de
scratchpad) et `@T@` (ancetre commun) sont substitues avant l'envoi.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

DEBUT_ATTENTE = "Garde atelier : un sous-agent n'attend pas."
DEBUT_MUTATION = "Garde atelier : le testeur ne balaie pas de mutations."
DEBUT_SUITE = "Garde atelier : pas de suite de tests nue."
DEBUT_RACINE = "Garde atelier : cette commande vise la racine du depot"
LONGUEUR_MAX = 200_000


# ---------------------------------------------------------------- montage


def _depot(base, nom, *, git="dossier", manifeste=True, atelier_tests=True):
    d = base / nom
    d.mkdir(parents=True)
    if git == "dossier":
        (d / ".git").mkdir()
    elif git == "fichier":  # worktree
        (d / ".git").write_text("gitdir: /ailleurs/.git/worktrees/x\n")
    if manifeste:
        (d / ".claude").mkdir()
        (d / ".claude" / "project.json").write_text("{}")
    if atelier_tests:
        (d / ".githooks").mkdir()
        (d / ".githooks" / "atelier-tests.py").write_text("")
    (d / "sous" / "profond").mkdir(parents=True)
    return d


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    return h


@pytest.fixture
def scratch(tmp_path):
    s = tmp_path / "scratch"
    s.mkdir()
    return s


@pytest.fixture
def depot(tmp_path, home, scratch):
    return _depot(tmp_path, "depot")


@pytest.fixture
def depot_shm():
    """Depot hors de `/tmp` (la racine visee par `cd` y est ignoree) : sous `/dev/shm`."""
    if not (os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK | os.X_OK)):
        pytest.skip("/dev/shm absent ou non accessible en ecriture")
    base = Path(tempfile.mkdtemp(prefix="garde-", dir="/dev/shm"))
    try:
        yield _depot(base, "depot")
    finally:
        shutil.rmtree(base, ignore_errors=True)


@pytest.fixture
def worktree(tmp_path, home, scratch):
    return _depot(tmp_path, "worktree", git="fichier")


@pytest.fixture
def depot_hors_atelier(tmp_path, home, scratch):
    return _depot(tmp_path, "hors", manifeste=False)


@pytest.fixture
def garde(racine, tmp_path, home, scratch):
    script = racine / "hooks" / "garde_bash.py"

    def _garde(entree, cwd=None, env=None, *, brut=False):
        if isinstance(entree, bytes):
            donnees = entree
        else:
            e = json.loads(json.dumps(entree))
            if isinstance(e, dict) and isinstance(e.get("tool_input"), dict):
                c = e["tool_input"].get("command")
                if isinstance(c, str):
                    for k, v in (
                        (
                            "@D@",
                            str(
                                cwd_racine(
                                    Path(e["cwd"])
                                    if isinstance(e.get("cwd"), str) and e["cwd"]
                                    else cwd
                                )
                            ),
                        ),
                        ("@H@", str(home)),
                        ("@S@", str(scratch)),
                        ("@T@", str(tmp_path)),
                    ):
                        c = c.replace(k, v)
                    e["tool_input"]["command"] = c
            donnees = json.dumps(e).encode()
        environnement = dict(os.environ, HOME=str(home))
        for k, v in (env or {}).items():
            if v is None:
                environnement.pop(k, None)
            else:
                environnement[k] = v
        r = subprocess.run(
            [sys.executable, str(script)],
            check=False,
            input=donnees,
            capture_output=True,
            cwd=cwd or tmp_path,
            env=environnement,
            timeout=30,
        )
        # L'invariant, garde a chaque appel : jamais bloquant, jamais de trace.
        assert r.returncode == 0
        assert r.stderr == b""
        sortie = r.stdout.decode()
        if not sortie:
            return None
        decision = json.loads(sortie)["hookSpecificOutput"]
        assert decision["hookEventName"] == "PreToolUse"
        assert decision["permissionDecision"] == "deny"
        return decision["permissionDecisionReason"]

    # `@D@` designe la racine du depot du banc : on la retrouve depuis cwd.
    def cwd_racine(cwd):
        p = cwd or tmp_path
        while p != p.parent:
            if (p / ".git").exists():
                return p
            p = p.parent
        return tmp_path / "depot"

    return _garde


def sous_agent(commande, agent_type="general-purpose", cwd=None):
    e = {
        "agent_id": "a1",
        "agent_type": agent_type,
        "tool_name": "Bash",
        "tool_input": {"command": commande},
    }
    if cwd is not None:
        e["cwd"] = str(cwd)
    return e


def session(commande, cwd=None):
    e = sous_agent(commande, cwd=cwd)
    del e["agent_id"], e["agent_type"]
    return e


# ---------------------------------------------------------------- portee


@pytest.mark.parametrize("cle", ["agent_id", "agent_type"])
def test_une_seule_cle_suffit_pour_etre_sous_agent(garde, depot, cle):
    e = session("sleep 600", cwd=depot)
    e[cle] = "x"
    assert garde(e).startswith(DEBUT_ATTENTE)


@pytest.mark.parametrize(
    "commande",
    [
        "sleep 600",
        "tail -f x",
        "pytest -q",
        "cargo mutants",
        "rm -rf .",
        "rm -rf $HOME",
        "python3 @S@/s.py .",
    ],
)
def test_session_principale_jamais_refusee(garde, depot, commande):
    assert garde(session(commande, cwd=depot)) is None


def test_session_principale_testeur_non_applique_sans_cle(garde, depot):
    # Ni agent_id ni agent_type : pas de mutation refusee non plus.
    assert garde(session("cargo mutants", cwd=depot)) is None


def test_autre_outil_ignore(garde, depot):
    e = sous_agent("sleep 600", cwd=depot)
    e["tool_name"] = "Read"
    assert garde(e) is None


def test_p1_exige_le_manifeste_a_la_racine(garde, depot_hors_atelier):
    d = depot_hors_atelier
    for c in ("sleep 600", "tail -f x", "pytest -q"):
        assert garde(sous_agent(c, cwd=d)) is None
    assert garde(sous_agent("cargo mutants", "testeur", cwd=d)) is None


def test_p1_manifeste_dans_un_sous_dossier_ne_compte_pas(garde, depot_hors_atelier):
    s = depot_hors_atelier / "sous"
    (s / ".claude").mkdir()
    (s / ".claude" / "project.json").write_text("{}")
    assert garde(sous_agent("sleep 600", cwd=s)) is None


def test_p1_sans_racine_git_ne_s_applique_pas(garde, tmp_path):
    d = tmp_path / "sansgit"
    (d / ".claude").mkdir(parents=True)
    (d / ".claude" / "project.json").write_text("{}")
    assert garde(sous_agent("sleep 600", cwd=d)) is None


def test_p2_s_applique_hors_atelier(garde, depot_hors_atelier):
    d = depot_hors_atelier
    assert garde(sous_agent("rm -rf .", cwd=d)).startswith(DEBUT_RACINE)


def test_p2_sans_depot_se_limite_a_home_et_ancetres(garde, home):
    cwd = home / "travail"
    cwd.mkdir()
    for c in ("rm -rf ..", "rm -rf $HOME", "rm -rf @H@", "rm -rf @T@", "rm -rf ../.."):
        assert garde(sous_agent(c, cwd=cwd)).startswith(DEBUT_RACINE), c
    # Pas de depot : le dossier courant n'est pas une racine.
    assert garde(sous_agent("rm -rf .", cwd=cwd)) is None
    assert garde(sous_agent("rm -rf travail", cwd=home)) is None


@pytest.mark.parametrize("sous", ["", "sous", "sous/profond"])
@pytest.mark.parametrize("quel", ["depot", "worktree"])
def test_racine_trouvee_depuis_un_sous_dossier_et_dans_un_worktree(garde, request, quel, sous):
    d = request.getfixturevalue(quel)
    cwd = d / sous if sous else d
    assert garde(sous_agent("sleep 600", cwd=cwd)).startswith(DEBUT_ATTENTE)
    assert garde(sous_agent("pytest -q", cwd=cwd)).startswith(DEBUT_SUITE)
    assert garde(sous_agent("rm -rf @D@", cwd=cwd)).startswith(DEBUT_RACINE)


def test_cwd_absent_retombe_sur_le_repertoire_courant(garde, depot):
    assert garde(sous_agent("pytest -q"), cwd=depot).startswith(DEBUT_SUITE)


def test_cwd_inexistant_pas_de_refus(garde, tmp_path):
    assert garde(sous_agent("sleep 600", cwd=tmp_path / "nope")) is None


# ---------------------------------------------------------------- testeur


@pytest.mark.parametrize("agent_type", ["testeur", "atelier:testeur", "x:y:testeur"])
def test_testeur_exact(garde, depot, agent_type):
    r = garde(sous_agent("cargo mutants --file src/a.rs", agent_type, depot))
    assert r.startswith(DEBUT_MUTATION)


@pytest.mark.parametrize(
    "agent_type",
    ["mon-testeur", "testeur-x", "atelier:mon-testeur", "testeurs", "Testeur", "", "qa-runner"],
)
def test_pas_testeur(garde, depot, agent_type):
    assert garde(sous_agent("cargo mutants", agent_type, depot)) is None


def test_agent_type_absent_pas_de_mutation(garde, depot):
    e = sous_agent("cargo mutants", cwd=depot)
    del e["agent_type"]
    assert garde(e) is None


@pytest.mark.parametrize(
    "commande",
    [
        "cargo mutants --file src/a.rs",
        "cd x && mutmut run",
        "timeout 60 stryker run",
        "ls | cargo mutants",
    ],
)
def test_testeur_ne_balaie_pas(garde, depot, commande):
    assert garde(sous_agent(commande, "atelier:testeur", depot)).startswith(DEBUT_MUTATION)


@pytest.mark.parametrize(
    "commande",
    [
        'grep -n "cargo mutants" doc.md',
        "echo 'mutmut run'",
        "cat <<'EOF' > n.md\ncargo mutants\nEOF",
    ],
)
def test_motif_de_mutation_cite_n_est_pas_une_commande(garde, depot, commande):
    assert garde(sous_agent(commande, "testeur", depot)) is None


# ---------------------------------------------------------------- attente


@pytest.mark.parametrize(
    "commande",
    [
        "until [ -f fini ]; do sleep 5; done",
        "while [ -f x ]; do sleep 5; done",
        "while [ -e x ]; do sleep 5; done",
        "while [ -d x ]; do sleep 5; done",
        "until [ -s x ]; do sleep 5; done",
        "until grep -q ok log; do sleep 2; done",
        "while pgrep cargo; do sleep 10; done",
        "while test -e x; do echo; sleep 3; done",
        "while kill -0 123; do sleep 1; done",
        "for i in 1 2 3; do grep -q x f; sleep 1; done",
        "tail -f journal.log",
        "tail -F journal.log",
        "tail -n 5 -f journal.log",
        "inotifywait -e close_write f",
        "ls && tail -f x",
        "ls; tail -f x",
        "cat x | tail -f",
        "ls | inotifywait f",
        "ls && inotifywait f",
    ],
)
def test_attente_refusee(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)).startswith(DEBUT_ATTENTE)


@pytest.mark.parametrize(
    "commande",
    [
        "while true; do charge; sleep 1; done",
        "for i in 1 2 3; do charge; sleep 1; done",
        "tail -n 20 journal.log",
        "tail journal.log",
        "echo inotifywait",
        "ls tail",
        "echo ok",
    ],
)
def test_pas_une_attente(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None


@pytest.mark.parametrize(
    "duree",
    [
        "30",
        "31",
        "600",
        "30s",
        "1m",
        "1h",
        "0.5h",
        "1d",
        "0.5m",
        "0.01d",
        "15 15",
        "10 10 10",
        "1m 1s",
        "29 1",
        "0.01h 1m",
    ],
)
def test_sleep_long_refuse(garde, depot, duree):
    assert garde(sous_agent(f"sleep {duree}", cwd=depot)).startswith(DEBUT_ATTENTE)


@pytest.mark.parametrize(
    "duree", ["0", "1", "5", "29", "29.9", "29s", "0.4m", "0.001h", "10 10", "5 5 5"]
)
def test_sleep_court_passe(garde, depot, duree):
    assert garde(sous_agent(f"sleep {duree}", cwd=depot)) is None


@pytest.mark.parametrize(
    "commande",
    [
        "a && sleep 40",
        "a; sleep 40",
        "a || sleep 40",
        "a\nsleep 40",
        "echo x | sleep 40",
        "(sleep 40)",
        "{ sleep 40; }",
        "echo 'a' && sleep 40",
        "cd x && sleep 40",
    ],
)
def test_sleep_en_position_de_commande_partout(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)).startswith(DEBUT_ATTENTE)


@pytest.mark.parametrize(
    "commande", ["a && sleep 5", "a; sleep 29", "echo sleep 40", "ls sleep 40", "cat sleep"]
)
def test_sleep_pas_en_position_ou_court(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None


# ---------------------------------------------------------------- guillemets, heredocs, shells


@pytest.mark.parametrize(
    "commande",
    [
        'echo "tail -f x"',
        'git commit -m "sleep 60"',
        "grep 'while true' f",
        "echo 'sleep 60'",
        'echo "until [ -f x ]; do sleep 5; done"',
        "echo 'inotifywait f'",
        'echo "it\'s sleep 60"',
        'echo "pytest"',
        "echo 'rm -rf .'",
        'echo "rm -rf $PWD"',
    ],
)
def test_texte_entre_guillemets_n_est_pas_une_commande(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None


@pytest.mark.parametrize(
    "commande",
    [
        'echo "a" && sleep 60',
        "echo 'a'; tail -f x",
        'echo "a b" | tail -f',
        "echo 'x'\nsleep 60",
    ],
)
def test_commande_apres_un_guillemet_reste_analysee(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)).startswith(DEBUT_ATTENTE)


@pytest.mark.parametrize(
    "commande",
    [
        "cat > f.sh <<'EOF'\nuntil [ -f x ]; do sleep 5; done\nEOF\nbash -n f.sh",
        "cat > f <<EOF\nsleep 60\nEOF",
        'cat > f <<"EOF"\nsleep 60\ntail -f x\nEOF',
        "cat > f <<-EOF\n\tsleep 60\n\tEOF",
        "cat <<EOF\nrm -rf .\nEOF",
        "cat <<EOF\npytest -q\nEOF",
        "tee f <<'FIN'\ntail -f x\nFIN",
    ],
)
def test_corps_de_heredoc_n_est_pas_une_commande(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None


@pytest.mark.parametrize(
    "commande",
    [
        "bash <<EOF\nsleep 60\nEOF",
        "sh <<'EOF'\nsleep 60\nEOF",
        "zsh <<EOF\ntail -f x\nEOF",
        "bash -s <<EOF\nsleep 60\nEOF",
        "bash <<-EOF\n\tsleep 60\n\tEOF",
        "bash <<EOF\nls\nsleep 60\nEOF",
    ],
)
def test_heredoc_vers_un_shell_est_analyse(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)).startswith(DEBUT_ATTENTE)


def test_heredoc_vers_un_shell_inoffensif_passe(garde, depot):
    assert garde(sous_agent("bash <<EOF\necho ok\nEOF", cwd=depot)) is None


def test_commande_apres_heredoc_analysee(garde, depot):
    c = "cat <<EOF\nx\nEOF\nsleep 60"
    assert garde(sous_agent(c, cwd=depot)).startswith(DEBUT_ATTENTE)


@pytest.mark.parametrize(
    "commande",
    [
        "bash -c 'sleep 60'",
        'sh -c "sleep 60"',
        "bash -c 'tail -f x'",
        "bash -c 'ls && sleep 60'",
        "sh -c 'until [ -f x ]; do sleep 5; done'",
    ],
)
def test_bash_c_est_analyse(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)).startswith(DEBUT_ATTENTE)


def test_bash_c_suite_nue_analysee(garde, depot):
    assert garde(sous_agent("bash -c 'pytest -q'", cwd=depot)).startswith(DEBUT_SUITE)


@pytest.mark.parametrize(
    "commande",
    ["bash -c 'echo hi'", "sh -c 'sleep 5'", "bash -c \"echo 'sleep 60'\"", "bash script.sh"],
)
def test_bash_c_inoffensif_passe(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None


# ---------------------------------------------------------------- suite nue


@pytest.mark.parametrize(
    "commande",
    [
        "pytest -q",
        "pytest",
        "pytest -x",
        "cargo test",
        "cargo nextest run",
        "go test ./...",
        "npm test",
        "npm run test",
        "python -m unittest",
        "python3 -m pytest",
        "python -m pytest -q",
        "uv run pytest",
        "uv run pytest -q",
        "poetry run pytest",
        "npx jest",
        "npx vitest",
        "cd src && vitest",
        "cd src && pytest -q",
        "ls; pytest -q",
        "pytest -q 2>&1 | tail -5",
        "pytest | tail",
        "pytest > x",
        "cargo test > sortie.txt",
        "cargo test 2>&1 | grep FAIL",
    ],
)
def test_suite_nue_refusee(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)).startswith(DEBUT_SUITE)


@pytest.mark.parametrize(
    "commande",
    [
        "pytest tests/a.py",
        "pytest -q tests/a.py",
        "pytest -k foo",
        "pytest -q -k foo",
        "pytest a::b",
        "pytest .",
        "pytest tests",
        "python3 -m pytest .",
        "python3 -m pytest tests",
        "python -m pytest tests/a.py",
        "uv run pytest tests/a.py",
        "uv run pytest -k x",
        "poetry run pytest tests",
        "cargo test nom",
        "cargo test -p x",
        "npx jest fichier",
        "pytest tests/a.py 2>&1 | tail -5",
        "pytest -k foo > sortie.txt",
        "python3 .githooks/atelier-tests.py delta",
        "python3 .githooks/atelier-tests.py delta -- -k pytest",
        "grep -rn pytest docs/",
        "echo cargo test",
        "ls tests",
    ],
)
def test_suite_avec_cible_ou_autre_commande_passe(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None


def test_suite_nue_exige_atelier_tests_a_la_racine(garde, tmp_path, home, scratch):
    d = _depot(tmp_path, "sans", atelier_tests=False)
    assert garde(sous_agent("pytest -q", cwd=d)) is None


def test_suite_nue_cherche_atelier_tests_a_la_racine_pas_dans_cwd(garde, tmp_path, home, scratch):
    d = _depot(tmp_path, "sans", atelier_tests=False)
    (d / "sous" / ".githooks").mkdir()
    (d / "sous" / ".githooks" / "atelier-tests.py").write_text("")
    assert garde(sous_agent("pytest -q", cwd=d / "sous")) is None


def test_suite_nue_refusee_depuis_sous_dossier(garde, depot):
    # atelier-tests.py est a la racine, pas dans cwd.
    assert garde(sous_agent("pytest -q", cwd=depot / "sous")).startswith(DEBUT_SUITE)


def test_suite_nue_p1_exige_manifeste(garde, depot_hors_atelier):
    assert garde(sous_agent("pytest -q", cwd=depot_hors_atelier)) is None


def test_suite_nue_permise_sans_depot(garde, tmp_path):
    assert garde(sous_agent("pytest -q", cwd=tmp_path)) is None


# ---------------------------------------------------------------- R-RACINE (a) : rm


@pytest.mark.parametrize(
    "commande",
    [
        "rm -rf .",
        "rm -r .",
        "rm -R .",
        "rm -fr .",
        "rm -Rf .",
        "rm --recursive .",
        "rm --recursive --force .",
        "rm -rf ./",
        "rm -rf ..",
        "rm -rf ../..",
        "rm -rf @D@",
        "rm -rf @D@/",
        'rm -rf "@D@"',
        "rm -rf @D@/.",
        "rm -rf @D@/sous/..",
        "rm -rf ~",
        "rm -rf ~/",
        "rm -rf $HOME",
        "rm -rf ${HOME}",
        'rm -rf "$HOME"',
        "rm -rf @H@",
        "rm -rf @T@",
        "rm -rf /",
        "rm -rf $PWD",
        "rm -rf ${PWD}",
        'rm -rf "$PWD"',
        "rm -rf $(pwd)",
        "rm -rf `pwd`",
        "rm -rf $(git rev-parse --show-toplevel)",
        "rm -rf .git",
        "rm -rf @D@/.git",
        "rm -rf ./.git",
        "rm -rf build .",
        "rm -rf build @D@",
        "ls && rm -rf .",
        "ls; rm -rf $PWD",
        "rm -v -rf .",
    ],
)
def test_rm_recursif_vers_la_racine_refuse(garde, depot, commande):
    r = garde(sous_agent(commande, cwd=depot))
    assert r is not None and r.startswith(DEBUT_RACINE), commande
    assert "scratchpad" in r


@pytest.mark.parametrize(
    "commande",
    [
        "rm -rf .. ",
        "rm -rf ../depot",
        "rm -rf $PWD/..",
    ],
)
def test_rm_depuis_un_sous_dossier_refuse(garde, depot, commande):
    # depuis depot/sous : `..` est la racine ; `../depot` n'existe pas mais
    # `../../depot` oui -- seuls `..` et `$PWD/..` visent la racine.
    r = garde(sous_agent(commande, cwd=depot / "sous"))
    if commande == "rm -rf ../depot":
        assert r is None
    else:
        assert r.startswith(DEBUT_RACINE)


def test_rm_ancetre_depuis_sous_dossier(garde, depot):
    assert garde(sous_agent("rm -rf ../..", cwd=depot / "sous")).startswith(DEBUT_RACINE)
    assert garde(sous_agent("rm -rf ../../..", cwd=depot / "sous" / "profond")).startswith(
        DEBUT_RACINE
    )


@pytest.mark.parametrize("commande", ["rm -rf ..", "rm -rf ../", "rm -rf @D@"])
def test_rm_racine_dans_un_worktree(garde, worktree, commande):
    cwd = worktree / "sous" if commande.startswith("rm -rf ..") else worktree
    assert garde(sous_agent(commande, cwd=cwd)).startswith(DEBUT_RACINE)


@pytest.mark.parametrize(
    "commande",
    [
        "rm -rf build",
        "rm -rf ./build",
        "rm -rf sous",
        "rm -rf sous/profond",
        "rm -rf @D@/build",
        "rm -rf @D@/sous",
        "rm -rf /tmp/xyz",
        "rm -rf @S@/neuf",
        "rm -rf @H@/neuf",
        "rm -f fichier",
        "rm fichier",
        "rm -f .",
        "rm -d vide",
        "rm -rf build tmp cache",
        "rm -rf $PWD/build",
        "rm -rf ${PWD}/build",
        "rm -rf $(pwd)/build",
    ],
)
def test_rm_hors_racine_ou_non_recursif_passe(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


def test_rm_non_recursif_sur_la_racine_passe(garde, depot):
    # `rm .` sans -r echoue de lui-meme : pas une atteinte.
    assert garde(sous_agent("rm .", cwd=depot)) is None


@pytest.mark.parametrize(
    "commande",
    [
        "cd @D@ && rm -rf .",
        "cd @D@ && rm -rf $PWD",
        "cd sous && rm -rf ..",
        "cd @D@/sous && rm -rf ..",
        "cd .. && rm -rf depot",
    ],
)
def test_cd_puis_rm_resolu_depuis_le_cd(garde, depot_shm, scratch, commande):
    # Le `cd D &&` donne la base de resolution ; cwd peut etre ailleurs. Depot hors /tmp.
    cwd = scratch if commande.startswith("cd @D@ ") else depot_shm
    commande = commande.replace("@D@", str(depot_shm))
    r = garde(sous_agent(commande, cwd=cwd), env={"TMPDIR": None})
    assert r is not None and r.startswith(DEBUT_RACINE), commande


def test_cd_vers_un_dossier_neuf_rend_le_point_inoffensif(garde, depot, scratch):
    # cwd est la racine, mais `cd @S@ &&` : `.` designe le scratchpad.
    assert garde(sous_agent("cd @S@ && rm -rf .", cwd=depot)) is None
    assert garde(sous_agent("cd @S@ && rm -rf neuf", cwd=depot)) is None


# ---------------------------------------------------------------- R-RACINE (b) : script hors depot

INTERPRETES = [
    "python3",
    "python",
    "python3.12",
    "bash",
    "sh",
    "zsh",
    "node",
    "perl",
    "ruby",
    "uv run python3",
]


@pytest.mark.parametrize("interprete", INTERPRETES)
def test_script_hors_depot_avec_racine_en_argument_refuse(garde, depot, interprete):
    r = garde(sous_agent(f"{interprete} @S@/s.x .", cwd=depot))
    assert r is not None and r.startswith(DEBUT_RACINE), interprete
    assert "scratchpad" in r


@pytest.mark.parametrize(
    "arg",
    [
        ".",
        "./",
        "..",
        "@D@",
        "@D@/",
        '"@D@"',
        "@D@/sous/..",
        "~",
        "~/",
        "$PWD",
        "${PWD}",
        '"$PWD"',
        "$(pwd)",
        "`pwd`",
        "$HOME",
        "${HOME}",
        '"$HOME"',
        "@H@",
        "@T@",
        "$(git rev-parse --show-toplevel)",
        "--flag .",
        "autre .",
        "x @D@",
    ],
)
def test_script_hors_depot_toutes_les_formes_d_argument(garde, depot, arg):
    r = garde(sous_agent(f"python3 @S@/s.py {arg}", cwd=depot))
    assert r is not None and r.startswith(DEBUT_RACINE), arg


def test_script_hors_depot_argument_ancetre_depuis_sous_dossier(garde, depot):
    r = garde(sous_agent("python3 @S@/s.py ..", cwd=depot / "sous"))
    assert r.startswith(DEBUT_RACINE)


@pytest.mark.parametrize(
    "commande",
    [
        "@S@/s.sh .",
        "@S@/s.sh $PWD",
        "@H@/s.sh .",
        "@H@/projets/s.sh ~",
        "/tmp/s.sh .",
        "/tmp/s.sh $PWD",
        "@H@/.localx/o .",
        "/usrx/o .",
    ],
)
def test_execution_directe_hors_depot_non_systeme_refusee(garde, depot, commande):
    r = garde(sous_agent(commande, cwd=depot))
    assert r is not None and r.startswith(DEBUT_RACINE), commande


@pytest.mark.parametrize(
    "commande",
    [
        "python3 outils/x.py .",
        "python3 ./outils/x.py .",
        "python3 @D@/outils/x.py .",
        "python3 @D@/outils/x.py $PWD",
        "bash @D@/s.sh ..",
        "python3 -m pytest .",
        "python3 -m pytest tests",
        "ls $PWD",
        "ls .",
        "git -C $PWD status",
        "git -C . status",
        "grep -r x .",
        "cat $HOME/x",
        "python3 @S@/s.py @S@/neuf",
        "python3 @S@/s.py sous",
        "python3 @S@/s.py ./sous",
        "python3 @S@/s.py @D@/sous",
        "python3 @S@/s.py $PWD/sous",
        "python3 @S@/s.py $HOME/neuf",
        "python3 /tmp/s.py /tmp/neuf",
        "bash @S@/s.sh x.txt",
        "uv run python3 @S@/s.py @S@/neuf",
        "node @S@/s.js",
        "python3 @S@/s.py",
    ],
)
def test_r_racine_ne_refuse_pas(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


@pytest.mark.parametrize(
    "commande",
    [
        "cd @D@ && python3 @S@/s.py .",
        "cd @D@ && python3 @S@/s.py $PWD",
        "cd @D@/sous && python3 @S@/s.py ..",
        "cd @D@ && bash @S@/s.sh .",
    ],
)
def test_cd_puis_script_resolu_depuis_le_cd(garde, depot_shm, scratch, commande):
    commande = commande.replace("@D@", str(depot_shm))
    r = garde(sous_agent(commande, cwd=scratch), env={"TMPDIR": None})
    assert r is not None and r.startswith(DEBUT_RACINE), commande


def test_cd_vers_un_dossier_neuf_script_inoffensif(garde, depot, scratch):
    assert garde(sous_agent("cd @S@ && python3 @S@/s.py .", cwd=depot)) is None


# ---- amendement : exécutables système exclus de (b)


@pytest.mark.parametrize(
    "commande",
    [
        "/usr/bin/git -C . status",
        "/usr/bin/git -C $PWD status",
        "/usr/bin/env python3 -m x .",
        "/usr/bin/env python3 -m x $PWD",
        "/usr/local/bin/outil .",
        "/usr/lib/x/outil .",
        "/bin/ls .",
        "/bin/ls $PWD",
        "/sbin/outil .",
        "/opt/x/bin/outil .",
        "/opt/outil $PWD",
        "~/.local/bin/outil .",
        "$HOME/.local/bin/outil .",
        "@H@/.local/bin/outil .",
        "~/.cargo/bin/outil .",
        "$HOME/.cargo/bin/outil $PWD",
        "@H@/.cargo/bin/cargo .",
        "ls && /usr/bin/git -C . status",
    ],
)
def test_executable_systeme_jamais_refuse(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


@pytest.mark.parametrize(
    "commande",
    [
        "python3 @S@/s.py .",
        "@S@/x.sh .",
        "@H@/x.sh .",
        "/tmp/x.sh .",
        "~/x.sh .",
        "/usr/bin/python3 /tmp/s.py $PWD",
        "/usr/bin/env python3 /tmp/s.py $PWD",
    ],
)
def test_script_ailleurs_reste_refuse_malgre_l_amendement(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)).startswith(DEBUT_RACINE)


# ---- commande illisible


@pytest.mark.parametrize(
    "commande", ['rm -rf . "abc', "rm -rf $PWD 'abc", 'python3 @S@/s.py . "abc']
)
def test_illisible_r_racine_ne_refuse_pas(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None


@pytest.mark.parametrize(
    "commande",
    ['sleep 600 && echo "abc', "tail -f x 'abc", 'pytest -q "abc'],
)
def test_illisible_mots_avant_le_guillemet_analyses(garde, depot, commande):
    r = garde(sous_agent(commande, cwd=depot))
    assert r is not None and r.startswith((DEBUT_ATTENTE, DEBUT_SUITE))


def test_illisible_testeur_mots_avant_le_guillemet(garde, depot):
    r = garde(sous_agent('cargo mutants "abc', "testeur", depot))
    assert r.startswith(DEBUT_MUTATION)


# ---------------------------------------------------------------- invariant : jamais bloquant


@pytest.mark.parametrize(
    "entree",
    [
        b"",
        b"{",
        b"null",
        b"[]",
        b'"texte"',
        b"42",
        b"\xff\xfe\x00",
        b'{"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "\xff\xfe"}}',
        {},
        {"agent_id": "a"},
        {"agent_id": "a", "tool_name": "Bash"},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": None},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": "sleep 600"},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": ["sleep 600"]},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": None}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": 42}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": ["sleep 600"]}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": {"a": 1}}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "pytest"}, "cwd": 7},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "pytest"}, "cwd": None},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "pytest"}, "cwd": ["x"]},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "pytest"}, "cwd": ""},
        {"agent_id": "a", "tool_name": 7, "tool_input": {"command": "sleep 600"}},
        {"agent_id": 7, "tool_name": "Bash", "tool_input": {"command": "sleep 600"}},
        {
            "agent_id": "a",
            "agent_type": 5,
            "tool_name": "Bash",
            "tool_input": {"command": "cargo mutants"},
        },
        {
            "agent_id": "a",
            "agent_type": None,
            "tool_name": "Bash",
            "tool_input": {"command": "cargo mutants"},
        },
        {"agent_id": ["x"], "tool_name": "Bash", "tool_input": {"command": "x" * 200_000}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": 'echo "abc'}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "echo 'abc"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "bash -c 'abc"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "cat <<EOF\nabc"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "bash <<"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "rm -rf"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "python3"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "\x00"}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "$("}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "cd"}},
    ],
)
def test_jamais_bloquant(garde, entree):
    # Les assertions d'invariant sont dans le montage `garde` (code 0, stderr vide,
    # sortie vide ou refus bien forme) ; aucune entree ici ne merite un refus.
    assert garde(entree) is None


def test_cwd_inexistant_dans_un_depot_jamais_bloquant(garde, depot):
    for c in ("sleep 600", "rm -rf .", "pytest -q"):
        garde(sous_agent(c, cwd=depot / "inexistant" / "profond"))  # invariant seul


def test_cwd_fichier_jamais_bloquant(garde, depot):
    garde(sous_agent("sleep 600", cwd=depot / ".githooks" / "atelier-tests.py"))


@pytest.mark.parametrize("variable", ["HOME", "PATH"])
def test_environnement_appauvri_jamais_bloquant(garde, depot, variable):
    garde(sous_agent("rm -rf ~", cwd=depot), env={variable: None})
    garde(sous_agent("rm -rf $HOME", cwd=depot), env={variable: ""})


def test_longueur_max_au_dela_pas_d_analyse(garde, depot):
    c = "sleep 600 && echo " + "a" * (LONGUEUR_MAX + 10)
    assert len(c) > LONGUEUR_MAX
    assert garde(sous_agent(c, cwd=depot)) is None


def test_longueur_max_a_la_limite_analysee(garde, depot):
    base = "sleep 600 && echo "
    c = base + "a" * (LONGUEUR_MAX - len(base))
    assert len(c) == LONGUEUR_MAX
    assert garde(sous_agent(c, cwd=depot)).startswith(DEBUT_ATTENTE)


def test_longueur_max_guillemet_non_ferme_jamais_bloquant(garde, depot):
    garde(sous_agent('echo "' + "a" * (LONGUEUR_MAX + 10), cwd=depot))
    garde(sous_agent("echo '" + "a" * (LONGUEUR_MAX - 100), cwd=depot))


# ------------------------------------------------- regressions du lot Garde
# Source : table « Constats » du registre (A/F5, F1 a F7).


@pytest.mark.parametrize(
    "commande",
    [
        "python3 -W ignore @S@/s.py .",
        "python3 -X dev @S@/s.py $PWD",
        "bash -o pipefail @S@/s.sh .",
        "python3 -B @S@/s.py .",
    ],
)
def test_f5_option_a_valeur_avant_le_script_refuse(garde, depot, commande):
    r = garde(sous_agent(commande, cwd=depot))
    assert r is not None and r.startswith(DEBUT_RACINE), commande


@pytest.mark.parametrize(
    "commande",
    ["python3 -c 'x' .", "python3 -m pytest .", "python3 -mfoo ."],
)
def test_f5_sans_script_ne_refuse_pas(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


@pytest.mark.parametrize(
    ("commande", "debut"),
    [
        ("timeout -s KILL 10 pytest", DEBUT_SUITE),
        ("timeout -k 5 10 sleep 60", DEBUT_ATTENTE),
        ("sudo -u root rm -rf .", DEBUT_RACINE),
        ("env -u X pytest", DEBUT_SUITE),
    ],
)
def test_f3_valeur_d_option_du_prefixe_pas_prise_pour_la_commande(garde, depot, commande, debut):
    r = garde(sous_agent(commande, cwd=depot))
    assert r is not None and r.startswith(debut), commande


@pytest.mark.parametrize("suite", ["123", "abc", "", ""])
def test_f2_mot_a_marqueur_prive_reste_refuse(garde, depot, suite):
    r = garde(sous_agent(f"{suite} && sleep 60", cwd=depot))
    assert r is not None and r.startswith(DEBUT_ATTENTE), suite


def test_f2_heredocs_imbriques_a_l_exces_jamais_bloquant(garde, depot):
    n = 1500
    ouverture = "".join(f"bash <<E{i}\n" for i in range(n))
    fermeture = "".join(f"E{i}\n" for i in reversed(range(n)))
    imbrique = ouverture + fermeture
    assert garde(sous_agent(imbrique, cwd=depot)) is None
    r = garde(sous_agent("sleep 60\n" + imbrique, cwd=depot))
    assert r is not None and r.startswith(DEBUT_ATTENTE)


def test_f1_milliers_de_cd_sortie_0_sans_trace_sous_la_borne(garde, depot):
    # Contrat : l'alarme tient le delai (4 s, sous les 5 s du hook). Au-dela, tout passe :
    # sortie 0, rien sur stdout ni stderr (`garde` l'exige). Marge large pour la charge.
    c = "cd sub; " * 2000 + "sleep 60"
    debut = time.monotonic()
    garde(sous_agent(c, cwd=depot))  # refus ou non : seul compte l'invariant, verifie dedans
    duree = time.monotonic() - debut
    assert duree < 15, duree


def test_f1_cd_nombreux_il_n_y_a_plus_de_plafond(garde, depot):
    # Plus de plafond de `cd` : 100 niveaux se suivent, la base reste connue.
    cds = "cd sub; " * 100
    r = garde(sous_agent(cds + "rm -rf $HOME", cwd=depot))
    assert r is not None and r.startswith(DEBUT_RACINE)
    r = garde(sous_agent(cds + "sleep 60", cwd=depot))
    assert r is not None and r.startswith(DEBUT_ATTENTE)


@pytest.mark.parametrize(
    "commande",
    [
        ".venv/bin/python -m pytest -q",
        "/usr/bin/python3 -m pytest -q",
        ".venv/bin/pytest -q",
        "uv run --with x pytest",
    ],
)
def test_f4_lanceur_par_chemin_ou_option_longue_est_une_suite_nue(garde, depot, commande):
    r = garde(sous_agent(commande, cwd=depot))
    assert r is not None and r.startswith(DEBUT_SUITE), commande


@pytest.mark.parametrize(
    "commande",
    [
        "case x in x) sleep 60;; esac",
        "f() { sleep 60; }; f",
        "cat < <(sleep 60)",
    ],
)
def test_f6_parenthese_fermante_ne_rend_pas_muet(garde, depot, commande):
    r = garde(sous_agent(commande, cwd=depot))
    assert r is not None and r.startswith(DEBUT_ATTENTE), commande


@pytest.mark.parametrize(
    "commande",
    [
        "echo $(( 1 << 2 ))\nsleep 60",
        "x=$((1<<2))\nsleep 60",
        "echo '$((' ; sleep 60; echo '))'",
    ],
)
def test_f7_arithmetique_pas_prise_pour_un_heredoc(garde, depot, commande):
    r = garde(sous_agent(commande, cwd=depot))
    assert r is not None and r.startswith(DEBUT_ATTENTE), commande


def test_f6_cible_de_redirection_substituee_n_ouvre_pas_une_commande(garde, depot):
    assert garde(sous_agent("echo x > $(echo f) pytest -q", cwd=depot)) is None


# ---------------------------------------------------------------- passe adverse 1
# Contrat : registre atelier-claude-lot2-garde.md, « Decision de la personne
# (2026-11-06) » et « Residus apres les correctifs de la passe 1 ».


def _refus_racine(r, commande):
    assert r is not None and r.startswith(DEBUT_RACINE), commande


def _hors_tmp(tmp_path):
    """Saute le banc si le dossier temporaire du banc n'est pas sous `/tmp`."""
    if not str(tmp_path.resolve()).startswith("/tmp/"):
        pytest.skip("le banc suppose un dossier temporaire sous /tmp")


# ---- PA1-1 : les options qui ne lancent rien


@pytest.mark.parametrize(
    "commande",
    [
        "cargo test --no-run --message-format=json",
        "cargo test --no-run --message-format=json | jq -r .executable",
        "pytest --collect-only -q",
        "pytest --collect-only -q | tail -5",
        "pytest --collect-only -q > f",
        "pytest --co",
        "pytest --version",
        "pytest --help",
        "pytest -h",
        "pytest --fixtures",
        "pytest --markers",
        "cargo test --help",
        "cargo test -- --list",
        "go test -c",
        "npx jest --version",
        "npx jest --listTests",
        "uv run pytest --collect-only -q",
    ],
)
def test_pa1_1_option_qui_ne_lance_rien_passe(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


@pytest.mark.parametrize(
    "commande",
    [
        "pytest --collect-only -q; pytest -q",
        "cargo test --no-run && cargo test",
        "pytest --version && pytest",
        "pytest -q",
        "cargo test",
    ],
)
def test_pa1_1_la_suite_nue_reste_refusee(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)).startswith(DEBUT_SUITE), commande


# ---- PA1-2 : P1 jugee sur le dossier de chaque commande


@pytest.mark.parametrize(
    "commande",
    [
        "cd @S@ && pytest -q",
        "cd @S@ && pytest -q 2>&1 | tail -5",
        "cd @S@ && cargo test",
        'cd "$X" && pytest -q',
    ],
)
def test_pa1_2_p1_ne_s_applique_pas_hors_depot_atelier(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


@pytest.mark.parametrize(
    ("commande", "debut", "agent"),
    [
        ("cd @DEPOT@ && pytest -q", DEBUT_SUITE, "general-purpose"),
        ("cd @DEPOT@ && pytest -q 2>&1 | tail -5", DEBUT_SUITE, "general-purpose"),
        ("cd @DEPOT@ && sleep 60", DEBUT_ATTENTE, "general-purpose"),
        ("cd @DEPOT@ && until [ -f x ]; do sleep 5; done", DEBUT_ATTENTE, "general-purpose"),
        ("cd @DEPOT@ && tail -f l", DEBUT_ATTENTE, "general-purpose"),
        ("cd @DEPOT@ && uv run mutmut run", DEBUT_MUTATION, "testeur"),
        ("cd @DEPOT@/sous && sleep 60", DEBUT_ATTENTE, "general-purpose"),
    ],
)
def test_pa1_2_p1_s_applique_au_depot_vise_par_cd(garde, depot_shm, home, commande, debut, agent):
    c = commande.replace("@DEPOT@", str(depot_shm))
    r = garde(sous_agent(c, agent_type=agent, cwd=home), env={"TMPDIR": None})
    assert r is not None and r.startswith(debut), c


def test_pa1_2_cd_puis_retour_hors_depot_suite_nue_ne_s_applique_plus(garde, depot, scratch):
    assert garde(sous_agent("cd sous && cd @S@ && pytest -q", cwd=depot)) is None


def test_pa1_2_cd_puis_retour_hors_depot_l_attente_reste_refusee(garde, depot, scratch):
    # PA2-2 : l'attente se juge sur le dossier de depart OU celui du `cd`.
    r = garde(sous_agent("cd sous && cd @S@ && sleep 60", cwd=depot))
    assert r is not None and r.startswith(DEBUT_ATTENTE)


# ---- PA1-3 : le corps de `"$(cat <<'EOF' ... EOF\n)"` n'est pas une commande


@pytest.mark.parametrize(
    "corps",
    [
        'fix: reconnait "a; sleep 60; b"',
        'la regle "uv sync && pytest -q"',
        'cite "x | tail -f log"',
        'ecran 27"\nsleep 60\npytest -q',
        "ligne\nsleep 60\nsuite",
    ],
)
def test_pa1_3_corps_de_message_n_est_pas_une_commande(garde, depot, corps):
    c = f"git commit -m \"$(cat <<'EOF'\n{corps}\nEOF\n)\""
    assert garde(sous_agent(c, cwd=depot)) is None, c


def test_pa1_3_commande_apres_le_message_reste_analysee(garde, depot):
    c = 'git commit -m "$(cat <<\'EOF\'\nfix "a"\nEOF\n)" && sleep 60'
    assert garde(sous_agent(c, cwd=depot)).startswith(DEBUT_ATTENTE)


# ---- PA1-4 : une chaine vide n'est pas une cible


@pytest.mark.parametrize(
    "commande",
    [
        'python3 @S@/s.py ""',
        "python3 @S@/s.py --nom ''",
        'bash @S@/s.sh ""',
        'rm -rf ""',
    ],
)
def test_pa1_4_chaine_vide_pas_une_cible(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


def test_pa1_4_chaine_vide_ne_masque_pas_une_vraie_cible(garde, depot):
    _refus_racine(garde(sous_agent('rm -rf "" .', cwd=depot)), "rm -rf '' .")
    _refus_racine(garde(sous_agent('python3 @S@/s.py "" .', cwd=depot)), "script '' .")


# ---- PA1-5 : un executable d'un dossier `bin` n'est pas un script de repro


@pytest.mark.parametrize(
    "commande",
    [
        "@S@/v/bin/pip install -e .",
        "@S@/v/bin/ruff check .",
        "@H@/.virtualenvs/p/bin/pip install -e .",
        "@H@/go/bin/golangci-lint run .",
        "@H@/.bun/bin/bun test .",
        "/snap/bin/x .",
        "/nix/store/abc-x/bin/x .",
        "@S@/rig/bin/wipe.sh .",
    ],
)
def test_pa1_5_executable_d_un_dossier_bin_passe(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


def test_pa1_5_lien_sortant_venv_et_target_passent(garde, depot, scratch):
    (scratch / "venvx" / "bin").mkdir(parents=True)
    (scratch / "targetx" / "debug").mkdir(parents=True)
    (depot / ".venv").symlink_to(scratch / "venvx")
    (depot / "target").symlink_to(scratch / "targetx")
    for c in (".venv/bin/ruff check .", "./target/debug/app .", "target/debug/app $PWD"):
        assert garde(sous_agent(c, cwd=depot)) is None, c


def test_pa1_5_script_par_interprete_juge_sur_le_chemin_reel(garde, depot, scratch):
    (depot / "scratchpad").symlink_to(scratch)
    for c in (
        "python3 scratchpad/x.py $PWD",
        "bash scratchpad/s.sh .",
        "python3 ./scratchpad/x.py .",
    ):
        _refus_racine(garde(sous_agent(c, cwd=depot)), c)


def test_pa1_5_script_par_interprete_dans_le_depot_reel_passe(garde, depot):
    (depot / "scratchpad").mkdir()
    assert garde(sous_agent("python3 scratchpad/x.py $PWD", cwd=depot)) is None


def test_pa1_5_script_hors_depot_hors_bin_reste_refuse(garde, depot):
    for c in ("@S@/rig/wipe.sh .", "python3 @S@/rig/bin/s.py ."):
        _refus_racine(garde(sous_agent(c, cwd=depot)), c)


# ---- PA1-6 : `pushd` comme `cd`, `popd` rend la base inconnue


@pytest.mark.parametrize(
    "commande",
    [
        "pushd @S@ && rm -rf . ; popd",
        "pushd @S@ >/dev/null && python3 @S@/s.py . ; popd",
    ],
)
def test_pa1_6_pushd_hors_depot_rend_le_point_inoffensif(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


@pytest.mark.parametrize(
    "commande",
    [
        "pushd @DEPOT@ && rm -rf . ; popd",
        "pushd @DEPOT@; python3 @S@/s.py .; popd",
    ],
)
def test_pa1_6_pushd_vers_le_depot_refuse(garde, depot_shm, scratch, commande):
    c = commande.replace("@DEPOT@", str(depot_shm))
    _refus_racine(garde(sous_agent(c, cwd=scratch), env={"TMPDIR": None}), c)


@pytest.mark.parametrize(
    "commande",
    ["pushd; rm -rf .", "pushd @DEPOT@; popd; rm -rf .", "popd; rm -rf ."],
)
def test_pa1_6_pile_non_suivie_base_inconnue_passe(garde, depot_shm, commande):
    c = commande.replace("@DEPOT@", str(depot_shm))
    assert garde(sous_agent(c, cwd=depot_shm), env={"TMPDIR": None}) is None, c


# ---- PA1-7 : la racine visee par `cd` est ignoree sous le dossier temporaire


@pytest.mark.parametrize(
    "commande",
    [
        "cd @S@/fixture && python3 @S@/s.py .",
        "cd @S@/fixture && rm -rf .git",
        "cd @S@/fixture && rm -rf .",
        "pushd @S@/fixture && rm -rf . ; popd",
    ],
)
def test_pa1_7_banc_jetable_sous_tmp_passe(garde, depot, scratch, tmp_path, commande):
    _hors_tmp(tmp_path)
    (scratch / "fixture" / ".git").mkdir(parents=True)
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


def test_pa1_7_vrai_depot_sous_tmp_vise_par_cd_passe(garde, depot, scratch, tmp_path):
    _hors_tmp(tmp_path)
    assert garde(sous_agent("cd @D@ && rm -rf .", cwd=scratch)) is None


def test_pa1_7_tmpdir_est_aussi_ignore(garde, depot_shm, scratch):
    # Le dossier temporaire est `/tmp` ou `$TMPDIR` : un depot sous `$TMPDIR` passe de meme.
    c = f"cd {depot_shm} && rm -rf ."
    assert garde(sous_agent(c, cwd=scratch), env={"TMPDIR": "/dev/shm"}) is None


# ---- PA1-8 : l'alarme borne l'analyse


@pytest.mark.parametrize(
    "commande",
    [
        "cd a;" * 64 + "rm -r b;" * 24000,
        "cd a;" * 64 + "/a .;" * 39000,
        "! " * 99995,
        "a= " * 66663,
    ],
    ids=["cd-rm", "cd-script", "points-exclamation", "affectations"],
)
def test_pa1_8_entree_lourde_sort_en_0_sans_sortie_sous_6_s(garde, depot, commande):
    assert len(commande) <= LONGUEUR_MAX
    debut = time.monotonic()
    r = garde(sous_agent(commande + " sleep 60", cwd=depot))  # rc 0, stderr vide : dans `garde`
    duree = time.monotonic() - debut
    assert r is None
    assert duree < 6, duree


# ---- variables suivies


@pytest.mark.parametrize(
    "commande",
    [
        'S=@S@; python3 $S/x.py "$PWD"',
        'S=@S@; python3 ${S}/x.py "$PWD"',
        'R=$PWD; python3 @S@/s.py "$R"',
        "R=$PWD; python3 @S@/s.py $R",
        "D=$PWD; rm -rf $D",
        'D=$PWD; rm -rf "$D"',
        "D=$PWD; rm -rf ${D}",
        "A=$PWD; B=$A; rm -rf $B",
        "D=$PWD && rm -rf $D",
    ],
)
def test_variable_qui_vaut_la_racine_refusee(garde, depot, commande):
    _refus_racine(garde(sous_agent(commande, cwd=depot)), commande)


@pytest.mark.parametrize(
    "commande",
    [
        "D=@S@/neuf; rm -rf $D",
        'S=@S@; python3 $S/x.py "$S/neuf"',
        "R=$HOME/neuf; rm -rf $R",
        'rm -rf "$VIDE"',
        "rm -rf $INCONNUE",
        "D=$PWD; ls $D",
        "D=$PWD; rm $D",
        "D=sous; rm -rf $D",
    ],
)
def test_variable_hors_racine_ne_refuse_pas(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


def test_variable_croissance_exponentielle_bornee(garde, depot):
    c = (
        "A=xxxxxxxxxx; "
        + "".join(
            f"{b}=${a}${a}; "
            for a, b in zip("ABCDEFGHIJKLMNOPQRSTUVWXY", "BCDEFGHIJKLMNOPQRSTUVWXYZ")
        )
        + "sleep 60"
    )
    debut = time.monotonic()
    r = garde(sous_agent(c, cwd=depot))
    assert time.monotonic() - debut < 6
    assert r is not None and r.startswith(DEBUT_ATTENTE)


# ---- CALCULE : formes qui valent la racine


@pytest.mark.parametrize(
    "commande",
    [
        'rm -rf "$(pwd)"',
        'rm -rf "$(pwd -P)"',
        "rm -rf $(pwd -P)",
        "rm -rf $(pwd -L)",
        'rm -rf "$(realpath .)"',
        'rm -rf "$(git rev-parse --show-toplevel 2>/dev/null)"',
        'rm -rf "$(git rev-parse --show-toplevel)"',
        "rm -rf `pwd -P`",
        'python3 @S@/s.py "$(pwd -P)"',
        'python3 @S@/s.py "$(realpath .)"',
        'python3 @S@/s.py "$(git rev-parse --show-toplevel 2>/dev/null)"',
    ],
)
def test_calcule_valant_la_racine_refuse(garde, depot, commande):
    _refus_racine(garde(sous_agent(commande, cwd=depot)), commande)


def test_calcule_depuis_un_sous_dossier_vise_la_racine_pour_toplevel(garde, depot):
    c = 'rm -rf "$(git rev-parse --show-toplevel)"'
    _refus_racine(garde(sous_agent(c, cwd=depot / "sous")), c)


@pytest.mark.parametrize(
    "commande",
    [
        'python3 @S@/s.py "$(realpath @S@/neuf)"',
        'rm -rf "$(realpath @S@/neuf)"',
    ],
)
def test_calcule_d_un_autre_dossier_ne_refuse_pas(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


# ---- PA2-1 : un argument `a=b` n'est pas une affectation


@pytest.mark.parametrize(
    "commande",
    [
        'echo "PWD=$PWD HOME=$HOME"; python3 @S@/s.py "$PWD"',
        'echo "PWD=$PWD"; rm -rf "$PWD"',
        'R=$PWD; echo "R=$R (racine)"; python3 @S@/s.py "$R"',
        "if true; then R=$PWD; fi; rm -rf $R",
        "export R=$PWD; rm -rf $R",
        "declare -r R=$PWD; rm -rf $R",
    ],
)
def test_pa2_1_argument_en_a_egal_b_n_efface_pas_le_suivi(garde, depot, commande):
    r = garde(sous_agent(commande, cwd=depot))
    assert r is not None and r.startswith(DEBUT_RACINE), commande


def test_pa2_1_argument_en_a_egal_b_n_affecte_rien(garde, depot):
    assert garde(sous_agent('echo D=.; rm -rf "$D"', cwd=depot)) is None


# ---- PA2-2 : attente et mutations jugees sur le depart OU le `cd`


@pytest.mark.parametrize(
    ("commande", "debut"),
    [
        ("cd @S@ && until [ -f verdict ]; do sleep 5; done", DEBUT_ATTENTE),
        ("cd @S@ && tail -f sortie.log", DEBUT_ATTENTE),
        ("cd @S@ && uv run mutmut run", DEBUT_MUTATION),
        ("cd @S@ && sleep 40", DEBUT_ATTENTE),
    ],
)
def test_pa2_2_testeur_cd_banc_attente_et_mutation_refusees(garde, depot, scratch, commande, debut):
    r = garde(sous_agent(commande, "testeur", depot))
    assert r is not None and r.startswith(debut), commande


def test_pa2_2_testeur_cd_banc_suite_nue_passe(garde, depot, scratch):
    assert garde(sous_agent("cd @S@ && pytest -q", "testeur", depot)) is None


# ---- PA2-3 : `-c` ne leve pas le refus de unittest


def test_pa2_3_unittest_c_est_une_suite_nue(garde, depot):
    r = garde(sous_agent("python3 -m unittest -c", cwd=depot))
    assert r is not None and r.startswith(DEBUT_SUITE)


def test_pa2_3_go_test_c_passe(garde, depot):
    assert garde(sous_agent("go test -c", cwd=depot)) is None


# ---- PA2-4 : ~/.local/bin et ~/.cargo/bin sous interpreteur


@pytest.mark.parametrize(
    "commande",
    [
        "python3 ~/.local/bin/outil .",
        "bash ~/.local/bin/outil .",
        "python3 ~/.cargo/bin/outil .",
    ],
)
def test_pa2_4_interpreteur_sur_bin_utilisateur_passe(garde, depot, commande):
    assert garde(sous_agent(commande, cwd=depot)) is None, commande


def test_pa2_4_interpreteur_sur_script_tmp_reste_refuse(garde, depot):
    r = garde(sous_agent("python3 /tmp/x/s.py .", cwd=depot))
    assert r is not None and r.startswith(DEBUT_RACINE)
