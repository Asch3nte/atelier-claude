"""Contrats K3 (modele du testeur) et K5 (--durations) du lot Finitions."""

import json
import re


def _modele_ligne(texte, motif):
    """Le modele nomme dans la phrase qui suit/contient `motif`."""
    m = re.search(motif + r"[^\n]*", texte)
    assert m, motif
    return m.group(0)


def test_testeur_sonnet_par_defaut_partout(racine):
    chantier = (racine / "commands" / "atelier-chantier.md").read_text()
    skill = (racine / "skills" / "atelier" / "SKILL.md").read_text()
    agent = (racine / "agents" / "testeur.md").read_text()
    assert re.search(r"^model: sonnet$", agent.split("---")[1], re.MULTILINE)
    bloc = chantier[chantier.index("**`testeur`**") :].split("\n\n")[0]
    assert re.search(r"[Dd]efaut `sonnet`", bloc)
    assert "`opus`" in bloc  # opus sur echec constate
    assert "parallele" in bloc and "concurrent" in bloc  # l'exception parallele
    ligne = _modele_ligne(skill, r"\| `testeur` \|")
    assert "`sonnet`" in ligne
    assert "opus" in ligne  # l'exception parallele y figure aussi
    assert "parallele" in ligne and "concurrent" in ligne


def test_manifeste_donne_les_durees(racine):
    tests = json.loads((racine / ".claude" / "project.json").read_text())["tests"]
    assert "--durations" in tests["complet"]
    assert "--durations" in tests["delta"]
