"""Caracterisation de modeles/atelier-gate.sh.

Contrat (invariant du manifeste) : une porte qui reference une commande absente
echoue en exit 2, jamais en silence ; une etape rouge rend non nul ; une porte
verte rend 0. Les commandes des portes sont des `true`/`false`/`echo`.
"""

import filecmp
import json
import subprocess

import pytest


@pytest.fixture
def gate(racine):
    return racine / "modeles" / "atelier-gate.sh"


def porte(gate, cwd, *args):
    return subprocess.run(
        ["bash", str(gate), *args], check=False, cwd=cwd, capture_output=True, text=True
    )


def manifeste(portes, commandes, cles=("portes", "commandes")):
    return json.dumps({cles[0]: portes, cles[1]: commandes})


def test_sans_argument(gate, depot):
    r = porte(gate, depot())
    assert r.returncode == 2
    assert r.stderr.startswith("usage: ")


def test_sans_manifeste(gate, depot):
    d = depot()
    r = porte(gate, d, "pre-commit")
    assert r.returncode == 2
    assert f"atelier: pas de manifeste ({d}/.claude/project.json) — projet non amorce." in r.stderr


def test_manifeste_illisible(gate, depot):
    r = porte(gate, depot(manifeste="{oups"), "pre-commit")
    assert r.returncode == 2
    assert r.stderr.startswith("atelier: manifeste illisible — ")


def test_porte_inconnue_liste_les_portes(gate, depot):
    d = depot(manifeste=manifeste({"b": [], "a": []}, {}))
    r = porte(gate, d, "zz")
    assert r.returncode == 2
    assert r.stderr == "atelier: porte 'zz' absente du manifeste. Portes connues : a, b\n"


@pytest.mark.parametrize("texte", [manifeste({}, {}), '{"commandes": {}}', "{}"])
@pytest.mark.parametrize("args", [["zz"], ["--verdict", "zz"]])
def test_porte_inconnue_sans_aucune_porte_dit_aucune(gate, depot, texte, args):
    # [F5] `%` lie avant `or` : sans parentheses, le repli ne sortait jamais.
    r = porte(gate, depot(manifeste=texte), *args)
    assert r.returncode == 2
    assert r.stderr == "atelier: porte 'zz' absente du manifeste. Portes connues : (aucune)\n"


@pytest.mark.parametrize("texte", ["[]", "null", "3", '"x"'])
@pytest.mark.parametrize("args", [["p"], ["--verdict", "p"]])
def test_manifeste_non_objet_refuse_sans_trace(gate, depot, texte, args):
    # [F2] verification demandee par le contrat : ni vert ni trace.
    r = porte(gate, depot(manifeste=texte), *args)
    assert r.returncode == 2
    assert r.stderr == "atelier: manifeste illisible — la racine n'est pas un objet\n"
    assert "PASS" not in r.stdout


def test_porte_vide(gate, depot):
    r = porte(gate, depot(manifeste=manifeste({"p": []}, {})), "p")
    assert r.returncode == 0
    assert r.stdout == "atelier: porte 'p' vide, rien a faire.\n"


def test_porte_verte(gate, depot):
    d = depot(manifeste=manifeste({"p": ["a", "b"]}, {"a": "true", "b": "echo dit-b"}))
    r = porte(gate, d, "p")
    assert r.returncode == 0
    lignes = r.stdout.splitlines()
    assert lignes[0] == "atelier: porte 'p'"
    assert lignes[1] == "  → a"
    assert lignes[2].startswith("  ✓ a (")
    assert "dit-b" in lignes
    assert lignes[-1] == "PORTE p : PASS"


def test_etape_rouge(gate, depot):
    d = depot(manifeste=manifeste({"p": ["a", "b"]}, {"a": "exit 3", "b": "true"}))
    r = porte(gate, d, "p")
    assert r.returncode == 1
    assert "  ✗ a — echec" in r.stderr
    assert r.stderr.rstrip().endswith("PORTE p : FAIL (1 etape(s))")
    # Les etapes suivantes tournent quand meme.
    assert "  ✓ b (" in r.stdout


def test_commande_absente_exit_2(gate, depot):
    d = depot(manifeste=manifeste({"p": ["a", "manque"]}, {"a": "true"}))
    r = porte(gate, d, "p")
    assert r.returncode == 2
    assert "  ~ manque : absente du manifeste (etape sautee)" in r.stdout
    assert "PORTE p : MANIFESTE INCOMPLET (1 etape(s) introuvable(s))" in r.stderr
    assert "PASS" not in r.stdout


def test_absente_et_rouge_rend_1(gate, depot):
    # Un echec reel prime sur le manifeste incomplet.
    d = depot(manifeste=manifeste({"p": ["a", "manque"]}, {"a": "false"}))
    r = porte(gate, d, "p")
    assert r.returncode == 1
    assert "PORTE p : FAIL (1 etape(s))" in r.stderr


def test_cles_anglaises_acceptees(gate, depot):
    d = depot(manifeste=manifeste({"p": ["a"]}, {"a": "true"}, cles=("gates", "commands")))
    r = porte(gate, d, "p")
    assert r.returncode == 0
    assert r.stdout.endswith("PORTE p : PASS\n")


def test_commande_lancee_a_la_racine(gate, depot):
    d = depot(manifeste=manifeste({"p": ["a"]}, {"a": "pwd > ou.txt"}))
    (d / "sous").mkdir()
    r = porte(gate, d / "sous", "p")
    assert r.returncode == 0
    assert (d / "ou.txt").read_text().strip() == str(d)


@pytest.mark.parametrize("nom", ["atelier-gate.sh", "atelier-tests.py"])
def test_copie_githooks_identique(racine, nom):
    # Contrainte du lot : .githooks/ porte une copie identique de modeles/.
    assert filecmp.cmp(racine / "modeles" / nom, racine / ".githooks" / nom, shallow=False)
