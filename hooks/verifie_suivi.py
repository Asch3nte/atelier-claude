#!/usr/bin/env python3
"""Rappel de tenue du suivi.

Sur Stop : si des fichiers de code ont bouge dans un projet de l'atelier sans que
le fichier de suivi ait ete touche, emet un rappel. Affichage seul — ne bloque
jamais, ne rend aucune decision de permission, sort toujours en 0.
"""
import json
import os
import subprocess
import sys

SUIVI = ("RESTE_A_FAIRE.md", "TODO.md", "ROADMAP.md")
# Extensions et chemins qui ne constituent pas un changement de code.
IGNORES = (".md", ".txt", ".lock", ".log", ".json.lock")
DOSSIERS_IGNORES = ("docs/", ".github/", ".claude/", ".githooks/")


def git(*args, cwd):
    return subprocess.run(
        ("git",) + args, cwd=cwd, capture_output=True, text=True, timeout=5
    ).stdout


def main():
    try:
        json.load(sys.stdin)
    except Exception:
        pass

    try:
        cwd = os.getcwd()
        racine = git("rev-parse", "--show-toplevel", cwd=cwd).strip()
        if not racine:
            return  # pas un depot git

        # Projet de l'atelier seulement : sinon on n'a rien a dire.
        if not os.path.isfile(os.path.join(racine, ".claude", "project.json")):
            return

        fichier_suivi = next(
            (f for f in SUIVI if os.path.isfile(os.path.join(racine, f))), None
        )
        if not fichier_suivi:
            return

        statut = git("status", "--porcelain", cwd=racine)
        if not statut.strip():
            return

        code_modifie, suivi_touche = [], False
        for ligne in statut.splitlines():
            chemin = ligne[3:].strip().strip('"')
            if " -> " in chemin:
                chemin = chemin.split(" -> ", 1)[1]
            if chemin in SUIVI:
                suivi_touche = True
                continue
            if chemin.startswith(DOSSIERS_IGNORES) or chemin.endswith(IGNORES):
                continue
            code_modifie.append(chemin)

        if code_modifie and not suivi_touche:
            apercu = ", ".join(code_modifie[:3])
            if len(code_modifie) > 3:
                apercu += f" (+{len(code_modifie) - 3})"
            print(json.dumps({"systemMessage":
                f"atelier — {len(code_modifie)} fichier(s) de code modifie(s) "
                f"sans mise a jour de {fichier_suivi} : {apercu}. "
                f"Si un chantier a avance, change d'etat ou s'est termine, "
                f"le suivi doit le refleter (agent scribe)."}))
    except Exception:
        pass  # un rappel ne doit jamais gener le travail


if __name__ == "__main__":
    main()
    sys.exit(0)
