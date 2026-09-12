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
  ajouts cible par cible.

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

Demande aussi les `invariants` connus : les contraintes non negociables du
projet. S'il n'y en a pas encore, laisse la liste vide, elle se remplira.

## 3. Deposer la structure

Depuis `${CLAUDE_PLUGIN_ROOT}/modeles/` :

| Source | Destination |
|---|---|
| `project.json` | `.claude/project.json` (rempli a l'etape 2) |
| `atelier-gate.sh` | `.githooks/atelier-gate.sh` (executable) |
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

Fais reellement tourner `./.githooks/atelier-gate.sh pre-commit`. S'il echoue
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
