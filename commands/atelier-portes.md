---
description: "Execute une porte de qualite du projet et rapporte les resultats"
argument-hint: "[pre-commit|pre-push|ci]"
allowed-tools: ["Bash", "Read", "Glob", "Grep", "Task"]
---

# Executer une porte

Porte demandee : "$ARGUMENTS" — a defaut, `pre-commit`.

Delegue a l'agent `qa-runner`. Il lance `.githooks/atelier-gate.sh --verdict <porte>`
et rend des faits bruts.

Quand il a rendu :

- **PASS** — dis-le en une ligne, sans broder.
- **PASS (deja verte sur cet arbre il y a n min)** — dis-le comme tel : rien n'a
  ete relance, l'arbre est identique a celui d'un PASS recent. Propose
  `ATELIER_SANS_CACHE=1` si l'on veut relancer quand meme.
- **FAIL** — presente les echecs par ordre de gravite. Ne corrige rien sans
  qu'on te le demande : montre ce qui casse, propose la suite.
- **MANIFESTE INCOMPLET** — une porte reference une commande absente. C'est un
  defaut du manifeste, pas du code. Propose de completer `commandes`, ou de
  retirer l'etape de la porte.

Si le script repond `porte '--verdict' absente du manifeste`, le
`.githooks/atelier-gate.sh` du projet est anterieur a `--verdict` : propose de le
recopier depuis le gabarit `modeles/atelier-gate.sh` de l'atelier.

Si le projet n'a pas de manifeste, propose `/atelier-init` plutot que de deviner
les commandes.
