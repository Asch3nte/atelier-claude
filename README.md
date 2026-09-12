# Atelier

Structure de developpement reutilisable pour Claude Code : un roster d'agents
specialises, des portes de qualite adossees a git, et un amorcage de projet
qui fonctionne sur n'importe quelle stack.

## Le principe

**L'atelier est le defaut, pas une option.** Dans un projet qui porte
`.claude/project.json`, l'agent principal orchestre et ne produit pas : le code
par `implementeur`, les tests par `testeur`, les portes par `qa-runner`, le
suivi par `scribe`. La seule sortie est une demande explicite en debut de
session (« travail simple, pas d'atelier »).

Cette regle vit dans le `CLAUDE.md` de chaque projet — voir
`modeles/CLAUDE-atelier.md`, que `/atelier-init` y insere — parce que c'est le
seul fichier toujours charge. Ecrite uniquement dans une commande, elle n'est
lue qu'une fois la commande invoquee : trop tard pour dire qu'il fallait
l'invoquer. Le cas s'est produit.

Deux moities et une cle de voute.

- **Moitie portable** — ce plugin. Charge dans tous les projets, sans installation.
- **Moitie projet** — ce que `/atelier-init` depose dans un depot : CI, hooks git,
  squelette de tests, `RESTE_A_FAIRE.md`.
- **Cle de voute** — `.claude/project.json`, le manifeste. Il declare la stack et
  **les commandes de ce projet**. Aucun agent ne connait `cargo` ou `pytest` :
  ils connaissent `commandes.test`. C'est tout le mecanisme d'adaptabilite.

## Roster

| Agent | Mandat | Defaut |
|---|---|---|
| `implementeur` | Ecrit le code de production, contre le manifeste et les invariants | `opus` |
| `testeur` | Ecrit **uniquement** les tests, jamais l'implementation | `opus` |
| `qa-runner` | Execute les portes, rapporte des faits, aucune opinion | `haiku` |
| `relecteur-hostile` | Attaque le code, doit produire une entree qui casse | `opus` / `xhigh` |
| `expert-domaine` | Porte les invariants metier du projet | `opus` |
| `scribe` | Tient les fichiers de suivi a jour | `sonnet` |

**La colonne `Defaut` est un defaut, pas une affectation.** Le modele se choisit
**a chaque appel** par qui orchestre, la question etant « si cet agent se trompe,
qu'est-ce qui le rattrape, et quand ? ». L'effort, lui, appartient au mandat et
se declare en frontmatter — il n'est pas reglable par tache. La regle complete,
l'ordre d'escalade et le cas `fable` sont dans `skills/atelier/SKILL.md`.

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
