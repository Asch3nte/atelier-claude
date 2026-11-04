"""Caracterisation de hooks/garde_bash.py (PreToolUse Bash).

Contrat : dans un sous-agent seulement, refuse l'attente, le balayage de
mutations par le testeur, la suite nue quand le projet a atelier-tests.py ; ne
rend jamais d'autre decision que `deny` ; invariant du manifeste : ne plante
jamais de facon bloquante, quelle que soit l'entree (code 0, rien sur stderr).
"""

import json
import subprocess
import sys

import pytest

DEBUT_ATTENTE = "Garde atelier : un sous-agent n'attend pas."
DEBUT_MUTATION = "Garde atelier : le testeur ne balaie pas de mutations."
DEBUT_SUITE = "Garde atelier : pas de suite de tests nue."


@pytest.fixture
def projet_atelier(tmp_path):
    d = tmp_path / "projet"
    (d / ".githooks").mkdir(parents=True)
    (d / ".githooks" / "atelier-tests.py").write_text("")
    return d


@pytest.fixture
def garde(racine, tmp_path):
    script = racine / "hooks" / "garde_bash.py"

    def _garde(entree, cwd=None):
        donnees = entree if isinstance(entree, bytes) else json.dumps(entree).encode()
        r = subprocess.run(
            [sys.executable, str(script)],
            check=False,
            input=donnees,
            capture_output=True,
            cwd=cwd or tmp_path,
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


# ---------------------------------------------------------------- attente


@pytest.mark.parametrize(
    "commande",
    [
        "until [ -f fini ]; do sleep 5; done",
        "until grep -q ok log; do sleep 2; done",
        "while pgrep cargo; do sleep 10; done",
        "while test -e x; do echo; sleep 3; done",
        "while kill -0 123; do sleep 1; done",
        "sleep 30",
        "sleep 600",
        "  sleep 45 && ls",
        "tail -f journal.log",
        "inotifywait -e close_write f",
    ],
)
def test_attente_refusee(garde, commande):
    assert garde(sous_agent(commande)).startswith(DEBUT_ATTENTE)


@pytest.mark.parametrize(
    "commande",
    [
        "sleep 5",
        "sleep 29",
        "for i in 1 2 3; do charge; sleep 1; done",
        "tail -n 20 journal.log",
        "echo 'sleep 60'",
        "cat > f.sh <<'EOF'\nuntil [ -f x ]; do sleep 5; done\nEOF\nbash -n f.sh",
    ],
)
def test_pas_une_attente(garde, commande):
    assert garde(sous_agent(commande)) is None


# ---------------------------------------------------------------- mutations


@pytest.mark.parametrize(
    "commande", ["cargo mutants --file src/a.rs", "cd x && mutmut run", "timeout 60 stryker run"]
)
def test_testeur_ne_balaie_pas(garde, commande):
    assert garde(sous_agent(commande, "atelier:testeur")).startswith(DEBUT_MUTATION)


def test_mutations_permises_hors_testeur(garde):
    assert garde(sous_agent("cargo mutants", "atelier:qa-runner")) is None


def test_motif_de_mutation_cite_n_est_pas_une_commande(garde):
    assert garde(sous_agent('grep -n "cargo mutants" doc.md', "testeur")) is None


# ---------------------------------------------------------------- suite nue


@pytest.mark.parametrize(
    "commande",
    [
        "pytest -q",
        "cargo test",
        "cargo nextest run",
        "go test ./...",
        "npm test",
        "npm run test",
        "python3 -m pytest tests",
        "python -m unittest",
        "cd src && vitest",
    ],
)
def test_suite_nue_refusee(garde, projet_atelier, commande):
    assert garde(sous_agent(commande, cwd=projet_atelier)).startswith(DEBUT_SUITE)


@pytest.mark.parametrize(
    "commande",
    [
        "pytest -q 2>&1 | tail -5",
        "cargo test > sortie.txt",
        "python3 .githooks/atelier-tests.py delta -- -k pytest",
        "grep -rn pytest docs/",
    ],
)
def test_suite_filtree_permise(garde, projet_atelier, commande):
    assert garde(sous_agent(commande, cwd=projet_atelier)) is None


def test_crochet_de_test_ne_compte_pas_comme_attente(garde):
    # CARACTERISATION: comportement douteux — la branche `\[\s+-[ef]` du motif
    # d'attente est precedee de `\b`, qui exige un caractere de mot avant `[` :
    # `while [ -f x ]; do sleep 5; done` (forme la plus courante) passe le garde,
    # alors que `while test -f x; ...` est refusee.
    assert garde(sous_agent("while [ -f x ]; do sleep 5; done")) is None


def test_uv_run_pytest_passe(garde, projet_atelier):
    # CARACTERISATION: comportement douteux — `uv run pytest` (la commande meme
    # de ce manifeste) n'est pas en position de commande pour le motif, donc la
    # suite nue passe ; idem `npx jest`, `poetry run pytest`.
    assert garde(sous_agent("uv run pytest -q", cwd=projet_atelier)) is None


def test_suite_nue_permise_sans_atelier_tests(garde, tmp_path):
    assert garde(sous_agent("pytest -q", cwd=tmp_path)) is None


def test_cwd_absent_retombe_sur_le_repertoire_courant(garde, projet_atelier):
    assert garde(sous_agent("pytest -q"), cwd=projet_atelier).startswith(DEBUT_SUITE)


# ---------------------------------------------------------------- portee


def test_fil_principal_jamais_garde(garde):
    e = sous_agent("sleep 600")
    del e["agent_id"]
    assert garde(e) is None


def test_autre_outil_ignore(garde):
    e = sous_agent("sleep 600")
    e["tool_name"] = "Read"
    assert garde(e) is None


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
        {"agent_id": "a", "tool_name": "Bash"},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": None},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": "sleep 600"},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": ["sleep 600"]},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": 42}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": ["sleep 600"]}},
        {"agent_id": "a", "tool_name": "Bash", "tool_input": {"command": "pytest"}, "cwd": 7},
        {
            "agent_id": "a",
            "agent_type": 5,
            "tool_name": "Bash",
            "tool_input": {"command": "cargo mutants"},
        },
        {"agent_id": ["x"], "tool_name": "Bash", "tool_input": {"command": "x" * 200_000}},
    ],
)
def test_jamais_bloquant(garde, entree):
    # Les assertions d'invariant sont dans le montage `garde` (code 0, stderr vide,
    # sortie vide ou refus bien forme) ; aucune entree ici ne merite un refus.
    assert garde(entree) is None
