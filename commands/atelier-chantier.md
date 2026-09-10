---
description: "Pipeline complet sur un lot de travail : cadrage, code, tests, portes, relectures, suivi"
argument-hint: "<description du lot>"
allowed-tools: ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Task"]
---

# Chantier

Lot demande : "$ARGUMENTS"

Charge la skill `atelier` pour la convention, puis conduis le lot de bout en bout.
Tu orchestres — tu ne fais pas le travail des agents a leur place.

## Avant de commencer

Verifie que `.claude/project.json` existe. Sinon, propose `/atelier-init`.

**Cadre le lot.** S'il est trop gros pour tenir en une relecture, decoupe-le et
annonce le decoupage. Un lot qui touche quinze fichiers ne sera pas relu
serieusement — c'est ainsi que les defauts passent.

## L'ordre

1. **`expert-domaine`** — si le lot touche au coeur du domaine ou a un invariant.
   Sautable sur un lot purement technique ; dis-le quand tu le sautes.

2. **`implementeur`** — ecrit le code de production. Donne-lui le lot cadre, les
   invariants applicables et ce que l'expert a dit.

3. **`testeur`** — ecrit les tests. Donne-lui **le contrat attendu**, pas
   l'implementation : c'est ce qui empeche le test d'epouser le defaut.

4. **`qa-runner`** — porte `pre-commit`. Si elle echoue, retour a l'etape 2 avec
   les faits. Ne passe pas a la relecture sur du code qui ne compile pas.

5. **Relecture normale** — `pr-review-toolkit:code-reviewer`, et
   `pr-review-toolkit:silent-failure-hunter` si le lot touche a de la gestion
   d'erreur.

6. **`relecteur-hostile`** — apres la relecture normale, jamais avant : il
   cherche ce qu'elle a manque. Obligatoire sur du reseau, de la concurrence,
   des entrees externes, un protocole ou des ressources limitees.

7. **`claude-security`** — si le lot touche a une entree externe, a des secrets,
   a de l'authentification ou a du reseau.

8. **`scribe`** — met `RESTE_A_FAIRE.md` a jour. Une entree ne se raye qu'une
   fois le travail termine, valide **et** fusionne — donc pas encore ici si le
   lot n'est pas merge.

9. **Commit** — seulement si les portes passent et si les relectures n'ont rien
   laisse d'ouvert. Ne commite pas sans qu'on te le demande.

## Ce qui compte dans ton compte rendu

Ce qui a ete fait, ce que chaque relecture a trouve, **ce qui reste ouvert**, et
toute etape que tu as sautee avec sa raison. Une etape sautee en silence est le
seul vrai echec de ce pipeline.
