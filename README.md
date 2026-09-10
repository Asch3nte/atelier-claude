# Atelier

Structure de developpement reutilisable pour Claude Code : un roster d'agents
specialises, des portes de qualite adossees a git, et un amorcage de projet
qui fonctionne sur n'importe quelle stack.

## Le principe

Deux moities et une cle de voute.

- **Moitie portable** — ce plugin. Charge dans tous les projets, sans installation.
- **Moitie projet** — ce que `/atelier-init` depose dans un depot : CI, hooks git,
  squelette de tests, `RESTE_A_FAIRE.md`.
- **Cle de voute** — `.claude/project.json`, le manifeste. Il declare la stack et
  **les commandes de ce projet**. Aucun agent ne connait `cargo` ou `pytest` :
  ils connaissent `commandes.test`. C'est tout le mecanisme d'adaptabilite.

## Roster

| Agent | Mandat |
|---|---|
| `implementeur` | Ecrit le code de production, contre le manifeste et les invariants |
| `testeur` | Ecrit **uniquement** les tests, jamais l'implementation |
| `qa-runner` | Execute les portes, rapporte des faits, aucune opinion |
| `relecteur-hostile` | Attaque le code, doit produire une entree qui casse |
| `expert-domaine` | Porte les invariants metier du projet |
| `scribe` | Tient les fichiers de suivi a jour |

La relecture normale et la securite sont deleguees aux plugins officiels
`pr-review-toolkit` et `claude-security`, deja rodes.

## Commandes

- `/atelier-init` — amorce un projet : manifeste, CI, hooks git, suivi, depot GitHub
- `/atelier-chantier` — pipeline complet sur un lot de travail
- `/atelier-portes` — execute les portes de qualite maintenant

## Les portes

| Porte | Quand | Contenu |
|---|---|---|
| `pre-commit` | hook git local | format, lint, tests rapides |
| `pre-push` | hook git local | suite de tests complete |
| `ci` | GitHub Actions | suite complete, relecture hostile, scan securite |

Voir `skills/atelier/SKILL.md` pour la convention complete du manifeste.
