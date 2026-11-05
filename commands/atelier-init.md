---
description: "Amorce un projet pour l'atelier : manifeste, portes git, CI, suivi, depot GitHub"
argument-hint: "[nom-du-projet]"
allowed-tools: ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Task"]
---

# Amorcer un projet

Projet demande : "$ARGUMENTS"

Charge d'abord la skill `atelier` : elle porte la convention du manifeste, que
tu dois respecter a la lettre ici.

Les gabarits sont dans `${CLAUDE_PLUGIN_ROOT}/modeles/`.

## 1. Situer le projet

- Si un nom est donne en argument et que `~/projets/<nom>` n'existe pas, c'est un
  nouveau projet : cree le dossier.
- Sans argument, amorce le depot courant.
- Si `.claude/project.json` existe deja : **ne recouvre rien**. Affiche le
  manifeste actuel, dis ce qui manque par rapport aux gabarits, et propose des
  ajouts cible par cible. Un manifeste sans section `tests` se migre ainsi :
  la commande actuelle de `commandes.test` devient `tests.complet`, et
  `commandes.test` passe par `atelier-tests.py complet` ; `test:delta` remplace
  `test:rapide` dans la porte `pre-commit`.

`git init` si le dossier n'est pas encore un depot.

## 2. Etablir le manifeste — l'etape qui compte

Detecte la stack a partir de ce qui est present : `Cargo.toml`, `package.json`,
`pyproject.toml`, `pubspec.yaml`, `go.mod`, `CMakeLists.txt`, `*.csproj`…

Pour chaque cle de `commandes`, propose la commande **reelle** de ce projet, en
te fondant sur ce que tu as trouve : les scripts declares dans `package.json`,
les outils presents dans les fichiers de configuration, les dependances de dev.

Puis **montre le manifeste propose a la personne et fais-le valider avant
d'ecrire**. La convention l'exige : un manifeste ne se fabrique jamais en
silence, parce que tout le reste de l'atelier lui fera confiance aveuglement.

Laisse vide toute cle dont tu ne connais pas la commande, et **retire-la des
portes** — une porte qui reference une cle absente bloque volontairement.

**Remplis la section `tests`** — c'est elle qui decide de ce que coute chaque
iteration d'un lot (convention dans la skill, « Les tests ») :

- `complet` : la commande nue de toute la suite. Sur cargo, ajoute
  `--no-fail-fast` : sans lui, le premier binaire rouge masque tous les autres.
- `sortie` : `cargo`, `pytest`, `go`, `unittest`, sinon `generique`. Pour
  pytest et unittest, mets l'option de durees dans `complet`
  (`--durations=5`, `--durations 5`) : une suite de 30 s ou plus citera ses
  bancs les plus lents. Pour go, `go test -v` (sans `-v`, pas de durees).
- `unites` : la carte chemin → cible, **derivee du projet, pas devinee**.
  Rust : `cargo metadata --format-version 1 --no-deps`, un paquet par
  repertoire, cible `-p <nom>`. Python : un paquet source vers son repertoire de
  tests. JS/TS : si le lanceur sait trouver seul les tests lies
  (`jest --findRelatedTests`, `vitest related`), mets `{fichiers}` dans `delta`
  et une seule unite `""` → `""`. Un repertoire sans tests se declare `null`.
- `tout_si` : ce qui touche tout le monde — manifestes de dependances, verrous,
  configuration commune de compilation.
- `delta` : le gabarit, par exemple `cargo test --no-fail-fast {cibles}`.

Deux lanceurs aux sorties differentes (pytest et unittest, cargo et vitest) :
declare-les chacun sous `tests.suites` — forme decrite dans la skill, « La
section `tests` du manifeste ». Sinon, reste a plat.

Puis verifie la carte : `python3 .githooks/atelier-tests.py delta --liste` apres
avoir touche un fichier de chaque unite. **Un fichier « rattache a aucune
unite » fait basculer tout delta en suite complete** : une carte trouee annule
l'economie sans le dire ailleurs que la.

Demande aussi les `invariants` connus : les contraintes non negociables du
projet. S'il n'y en a pas encore, laisse la liste vide, elle se remplira.

Et les `zones_de_risque` : les chemins que **atteint** une entree tierce, qui
portent un invariant ou une machine a etats de protocole — ce que le triage
lexical ne voit pas (skill `atelier`, « Le budget de passes se lit »). Vide au
depart si rien n'est encore connu ; chaque faux negatif du triage en ajoute une.

## 3. Deposer la structure

Depuis `${CLAUDE_PLUGIN_ROOT}/modeles/` :

| Source | Destination |
|---|---|
| `project.json` | `.claude/project.json` (rempli a l'etape 2) |
| `atelier-gate.sh` | `.githooks/atelier-gate.sh` (executable) |
| `atelier-tests.py` | `.githooks/atelier-tests.py` (executable) |
| `githooks/pre-commit` | `.githooks/pre-commit` (executable) |
| `githooks/pre-push` | `.githooks/pre-push` (executable) |
| `github-workflows/ci.yml` | `.github/workflows/ci.yml` |
| `RESTE_A_FAIRE.md` | `RESTE_A_FAIRE.md` |
| `DOMAINE.md` | `docs/DOMAINE.md` |

Remplace `NOM_DU_PROJET` et `AAAA-MM-JJ` par les vraies valeurs.

Puis `git config core.hooksPath .githooks` — les portes sont ainsi versionnees
avec le depot, contrairement a `.git/hooks` que personne ne recupere au clone.

Ajoute un `.gitignore` adapte a la stack s'il n'y en a pas.

## 4. Le CLAUDE.md du projet

Cree-le s'il manque, avec au minimum : ce que fait le projet, la stack, le
renvoi vers `.claude/project.json` pour les commandes, et le renvoi vers
`docs/DOMAINE.md`. Ne recopie pas les commandes dans le CLAUDE.md — elles
divergeraient du manifeste.

**Puis insere `${CLAUDE_PLUGIN_ROOT}/modeles/CLAUDE-atelier.md` tel quel**, en
retirant le commentaire d'en-tete. Ce n'est pas une garniture : `CLAUDE.md` est
le seul fichier **toujours charge**, donc le seul endroit ou la regle « l'atelier
est le defaut » soit lue avant qu'on ait besoin d'elle. Ecrite ailleurs — dans
une commande, dans cette skill — elle n'est lue qu'une fois la commande
invoquee, c'est-a-dire trop tard pour dire qu'il fallait l'invoquer.

**Ce piege a ete constate, pas redoute.** Sur onkyo-console, le CLAUDE.md ne
portait qu'un renvoi — « ce projet utilise l'atelier, voir `/atelier-chantier` »
— et la regle d'orchestration ne vivait que dans la commande. Un lot entier
(diagnostic, correctif, tests, portes, suivi) a ete conduit sans un seul agent :
le renvoi se lisait comme un outil disponible, pas comme une obligation. Un
renvoi ne contraint pas ; ne le remplace pas par un resume, insere le bloc.

Si le CLAUDE.md existe deja et porte un renvoi de ce genre, **remplace-le** par
le bloc plutot que d'ajouter a cote : deux formulations de la meme regle, l'une
molle et l'autre ferme, se lisent comme une seule regle molle.

## 5. Verifier avant de livrer

Fais reellement tourner `./.githooks/atelier-gate.sh --verdict pre-commit`, puis
`python3 .githooks/atelier-tests.py complet` une fois : si la premiere ligne dit
« compte non reconnu », la `sortie` choisie ne lit pas ce lanceur — corrige-la. S'il echoue
parce que le projet est vide, c'est normal — dis-le. S'il echoue parce qu'une
commande du manifeste est fausse, **corrige le manifeste maintenant** : c'est le
seul moment ou l'erreur est bon marche.

## 6. Le depot distant

Premier commit, puis propose la creation du depot GitHub :

```
gh repo create <nom> --private --source=. --remote=origin --push
```

Demande confirmation avant de creer quoi que ce soit de distant, et confirme la
visibilite : publier un depot est difficile a defaire.

## 7. Rendre compte

Ce qui a ete cree, le manifeste retenu, le resultat de la porte, l'URL du depot,
et ce qui reste a completer — typiquement les cles de `commandes` laissees vides.
