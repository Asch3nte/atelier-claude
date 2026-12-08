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
        ("git",) + args,
        cwd=cwd,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=5,
        check=False,
    ).stdout


def main():
    try:
        json.load(sys.stdin)
    except Exception:  # noqa: BLE001, S110 — invariant « un hook ne plante jamais de façon bloquante » : entrée illisible = rien à signaler
        pass

    try:
        cwd = os.getcwd()
        racine = git("rev-parse", "--show-toplevel", cwd=cwd).strip()
        if not racine:
            return  # pas un depot git

        # Projet de l'atelier seulement : sinon on n'a rien a dire.
        if not os.path.isfile(os.path.join(racine, ".claude", "project.json")):
            return

        fichier_suivi = next((f for f in SUIVI if os.path.isfile(os.path.join(racine, f))), None)
        if not fichier_suivi:
            return

        # Une entree rayee n'a rien a faire dans le fichier actif : elle part a
        # l'archive, par ajout seul. Compte mecanique, sans lire l'archive.
        messages = []
        try:
            # errors="replace" : le compte ne regarde que de l'ASCII, et un octet non
            # UTF-8 ne doit pas eteindre tout le rappel.
            with open(os.path.join(racine, fichier_suivi), encoding="utf-8", errors="replace") as f:
                rayees = sum(1 for l in f if l.startswith("- ") and "~~" in l)
        except OSError:
            rayees = 0
        if rayees:
            archive = fichier_suivi[:-3] + ".archive.md"
            messages.append(
                f"{rayees} entree(s) rayee(s) encore dans {fichier_suivi} : "
                f"elles vont dans {archive}, par ajout seul (agent scribe)."
            )

        statut = git("status", "--porcelain", cwd=racine)
        if not statut.strip():
            if messages:
                print(json.dumps({"systemMessage": "atelier — " + " ".join(messages)}))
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
            messages.insert(
                0,
                f"{len(code_modifie)} fichier(s) de code modifie(s) "
                f"sans mise a jour de {fichier_suivi} : {apercu}. "
                f"Si un chantier a avance, change d'etat ou s'est termine, "
                f"le suivi doit le refleter (agent scribe).",
            )
        if messages:
            print(json.dumps({"systemMessage": "atelier — " + " ".join(messages)}))
    except Exception:  # noqa: BLE001, S110 — invariant « un hook ne plante jamais de façon bloquante »
        pass  # un rappel ne doit jamais gener le travail


if __name__ == "__main__":
    main()
    sys.exit(0)
