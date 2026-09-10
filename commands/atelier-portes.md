---
description: "Execute une porte de qualite du projet et rapporte les resultats"
argument-hint: "[pre-commit|pre-push|ci]"
allowed-tools: ["Bash", "Read", "Glob", "Grep", "Task"]
---

# Executer une porte

Porte demandee : "$ARGUMENTS" — a defaut, `pre-commit`.

Delegue a l'agent `qa-runner`. Il lit `.claude/project.json`, execute les etapes
de la porte et rend des faits bruts.

Quand il a rendu :

- **PASS** — dis-le en une ligne, sans broder.
- **FAIL** — presente les echecs par ordre de gravite. Ne corrige rien sans
  qu'on te le demande : montre ce qui casse, propose la suite.
- **MANIFESTE INCOMPLET** — une porte reference une commande absente. C'est un
  defaut du manifeste, pas du code. Propose de completer `commandes`, ou de
  retirer l'etape de la porte.

Si le projet n'a pas de manifeste, propose `/atelier-init` plutot que de deviner
les commandes.
