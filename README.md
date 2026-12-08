# Atelier

Structure de developpement reutilisable pour Claude Code : un roster d'agents
specialises, des portes de qualite adossees a git, et un amorcage de projet
qui fonctionne sur n'importe quelle stack.

## Le principe

**L'atelier est le defaut, pas une option.** Dans un projet qui porte
`.claude/project.json`, l'agent principal orchestre et ne produit pas : le code
par `implementer`, les tests par `tester`, les portes par `qa-runner`, le
suivi par `scribe`. La seule sortie est une demande explicite en debut de
session (« travail simple, pas d'atelier »).

Cette regle vit dans le `CLAUDE.md` de chaque projet — voir
`templates/CLAUDE-atelier.md`, que `/atelier-init` y insere — parce que c'est le
seul fichier toujours charge. Ecrite uniquement dans une commande, elle n'est
lue qu'une fois la commande invoquee : trop tard pour dire qu'il fallait
l'invoquer. Le cas s'est produit.

Deux moities et une cle de voute.

- **Moitie portable** — ce plugin. Charge dans tous les projets, sans installation.
- **Moitie projet** — ce que `/atelier-init` depose dans un depot : CI, hooks git,
  squelette de tests, `RESTE_A_FAIRE.md`.
- **Cle de voute** — `.claude/project.json`, le manifeste. Il declare la stack et
  **les commandes de ce projet**. Aucun agent ne connait `cargo` ou `pytest` :
  ils connaissent `commands.test`. C'est tout le mecanisme d'adaptabilite.

## Roster

| Agent | Mandat | Defaut |
|---|---|---|
| `implementer` | Ecrit le code de production, contre le manifeste et les invariants | `opus` |
| `tester` | Ecrit **uniquement** les tests, jamais l'implementation | `sonnet` |
| `qa-runner` | Execute les portes, rapporte des faits, aucune opinion | `haiku` |
| `hostile-reviewer` | Attaque le code, doit produire une entree qui casse | `opus` / `xhigh` |
| `domain-expert` | Porte les invariants metier du projet | `opus` |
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
- `/atelier-batch` — pipeline complet sur un lot de travail
- `/atelier-gates` — execute les portes de qualite maintenant
- `/atelier-scope` — cadre avec la personne un projet neuf ou une fonction nouvelle, avant tout code

## Les portes

| Porte | Quand | Contenu |
|---|---|---|
| `pre-commit` | hook git local | format, lint, tests du **delta** |
| `pre-push` | hook git local | suite de tests complete — le jalon |
| `ci` | GitHub Actions | suite complete, relecture hostile, scan securite |

Les tests passent par `atelier-tests.py`, depose a cote des portes. **Il
execute la suite et ne rend que le verdict** — le compte, les bancs rouges avec
leur `fichier:ligne`, le chemin du journal —, parce qu'un agent paie chaque ligne
de sortie a chaque tour qui suit. Et dans la boucle, il ne lance que le
**delta** : les unites que le lot touche, d'apres la carte `tests.units` du
manifeste. La suite complete est un jalon, au `pre-push` et en CI.

Voir `skills/atelier/SKILL.md` pour la convention complete du manifeste.

## Ou part le cout

Mesure sur douze sessions d'un depot reel : le prix d'un travail est **tours ×
taille du contexte**, pas la taille des rapports. Les trois postes qui comptaient :
les **agents relances** apres leur rapport (30 %), l'**orchestrateur** qui
travaillait lui-meme et portait plusieurs lots dans une session (39 %), et les
**lectures une par une** des agents. Les regles qui en decoulent — agent neuf
plutot que relance, une session par lot, lectures regroupees, carte de lecture
au registre, suivi actif sans l'historique — sont dans `skills/atelier/SKILL.md`.

**Le cout d'un test n'est pas son execution, c'est l'agent qui le regarde
tourner.** Mesure du 22 au 25 septembre : l'agent `tester` était le premier poste (105 $),
dont un quart en reecritures de cache — des boucles `sleep` qui guettaient un
balayage de mutations, chaque reveil apres cinq minutes reecrivant tout le
contexte. Un agent n'attend donc plus : le travail long est lance en arriere-plan
par l'orchestrateur, sans cout pendant qu'il tourne, et son verdict va a un agent
neuf. Le hook `PreToolUse` `bash_guard.py` en est le garde-fou de dissuasion : il
refuse les formes connues, un agent qui veut le contourner y arrive.

Le suivi ne garde que l'ouvert : ce qui est fait et fusionne part dans
`RESTE_A_FAIRE.archive.md`, **par ajout seul**, et l'archive ne se relit pas par
defaut. Le hook `Stop` rappelle les entrees rayees restees dans le fichier actif.

## Quand on arrete de relire

Le compte de passes ne mesure rien : « deux relectures au maximum » s'arrete trop
tot sur un lot qui saigne et trop tard sur un lot propre. Ce qui se mesure est la
**classe** du constat le plus grave de la derniere passe, definie par **qui peut
l'atteindre** — C0 viole un invariant, C1 est atteignable sans identifiant, C2
avec un identifiant, C3 est un defaut non atteignable par un tiers, C4 un trou de
couverture, C5 une affirmation fausse, C6 une convention.

C0-C2 appellent une passe de plus, **portee au delta du correctif**. C4-C6 non :
on corrige et on clot. Et une classe qui **ne decline pas** d'une passe a l'autre
n'appelle pas une passe de plus — elle dit que le correctif attaque le mauvais
niveau, et cela se remonte a la personne.

Deux regles completent l'echelle, et ce sont elles qui font le rendement : la
**regle du miroir** — tout correctif qui restreint une population en laisse une
residuelle, que la relecture doit attaquer dans la **meme** passe — et le
**registre du lot**, qui porte d'un agent a l'autre ce qui a ete attaque sans
casser, pour que la passe suivante verifie au lieu de chercher.

Detail complet dans `skills/atelier/SKILL.md`.
