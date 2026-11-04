#!/usr/bin/env python3
"""Garde des commandes d'un sous-agent.

Sur PreToolUse (Bash), dans un sous-agent seulement : refuse les trois formes de
commande qui ont fait l'essentiel du cout mesure des testeurs, en disant quoi
faire a la place. La consigne ecrite ne suffisait pas — un plafond ecrit ne tient
pas —, le garde la rend mecanique.

1. **Attendre.** Une boucle `sleep` qui guette un fichier ou un processus :
   le cache d'un sous-agent vit cinq minutes,
   et chaque reveil reecrit tout son contexte (25 $ sur 105 $ de testeurs mesures
   du 22 au 25 septembre). Un travail long se lance hors de l'agent.
2. **Balayer des mutations**, pour le testeur : c'est le mandat de la porte de
   mutation, pas le sien.
3. **Lancer une suite nue sans filtre**, quand le projet a `atelier-tests.py` :
   la sortie brute est relue a chaque tour qui suit.

Ne rend jamais d'autre decision que `deny`, et sort en 0 sur toute erreur : un
garde en panne ne doit pas bloquer le travail.
"""

import json
import os
import re
import sys

# Une attente se reconnait a une boucle qui guette une condition et dort : `until
# <condition>; do sleep`, ou une boucle dont le corps teste un fichier ou un
# processus avant de dormir. Les boucles de charge des harnais de concurrence,
# qui dorment sans rien guetter, ne sont pas des attentes.
ATTENTE = re.compile(
    r"\buntil\b[^\n]*?\bdo\s+sleep\b"
    r"|\b(pgrep|grep\s+-q\w*|test\s+-[ef]|\[\s+-[ef]|kill\s+-0)\b[^\n]*?\bsleep\s+\d+\s*;?\s*done\b"
    r"|^\s*sleep\s+(\d{3,}|[3-9]\d)\b"  # sleep nu d'une demi-minute ou plus
    r"|\btail\s+-f\b|\binotifywait\b",
    re.MULTILINE,
)
# Les deux suivants ne regardent qu'une position de commande — debut de ligne,
# apres `;`, `&&`, `|`, `(`, `do`, `then` —, pour ne pas prendre un motif cite
# dans un `grep` pour la commande elle-meme.
COMMANDE = r"(?:^|(?<!\\)[;&|(]|\b(?:do|then|else|timeout\s+\d+))\s*"
MUTATIONS = re.compile(COMMANDE + r"(cargo\s+mutants|mutmut|stryker|mutation-test)\b", re.MULTILINE)
SUITE_NUE = re.compile(
    COMMANDE + r"(cargo\s+(test|nextest)|pytest|go\s+test|npm\s+(run\s+)?test"
    r"|vitest|jest|python3?\s+-m\s+(unittest|pytest))\b",
    re.MULTILINE,
)
# Le corps d'un heredoc est du texte ou un script, pas des commandes du shell.
HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n.*?^\s*\1\s*$", re.DOTALL | re.MULTILINE)


def raison(commande, entree, cwd):
    agent = entree.get("agent_type") or ""
    commande = HEREDOC.sub("", commande)
    if ATTENTE.search(commande):
        return (
            "Garde atelier : un sous-agent n'attend pas. Le cache d'un sous-agent "
            "vit cinq minutes ; chaque reveil apres une attente reecrit tout ton "
            "contexte. Si la commande est courte, lance-la au premier plan, sans "
            "boucle d'attente. Si elle est longue (passe de "
            "mutation, suite complete, construction lente), ne l'attends pas : "
            "termine ton mandat en donnant la commande exacte et le fichier ou elle "
            "ecrira son verdict ; l'orchestrateur la lance en arriere-plan et confie "
            "le verdict a un agent neuf."
        )

    if agent.endswith("testeur") and MUTATIONS.search(commande):
        return (
            "Garde atelier : le testeur ne balaie pas de mutations. La passe de "
            "mutation est une porte du manifeste, lancee par qa-runner ou "
            "l'orchestrateur ; toi, tu ecris le banc qui tue un mutant nomme."
        )

    script = os.path.join(cwd, ".githooks", "atelier-tests.py")
    if (
        SUITE_NUE.search(commande)
        and "atelier-tests" not in commande
        and "|" not in commande
        and ">" not in commande
        and os.path.isfile(script)
    ):
        return (
            "Garde atelier : pas de suite de tests nue. Passe par "
            "`.githooks/atelier-tests.py delta -- <filtre>` : il rend le compte et "
            "les rouges, et verse le reste dans un journal. Pour un banc isole dont "
            "tu veux la sortie, filtre-la (`2>&1 | grep -E ...` ou `| tail -20`)."
        )
    return None


def main():
    try:
        entree = json.load(sys.stdin)
        if not entree.get("agent_id") or entree.get("tool_name") != "Bash":
            return  # fil principal : il a ses propres gardes
        commande = (entree.get("tool_input") or {}).get("command") or ""
        cwd = entree.get("cwd") or os.getcwd()
        motif = raison(commande, entree, cwd)
        if motif:
            json.dump(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": motif,
                    }
                },
                sys.stdout,
            )
    except Exception:  # noqa: BLE001, S110 — invariant « un hook ne plante jamais de façon bloquante » : toute entrée anormale = on laisse passer
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
