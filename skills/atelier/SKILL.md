---
name: atelier
description: Convention de l'atelier — le manifeste .claude/project.json, les portes de qualite et le roster d'agents. A charger avant de deleguer du travail a un agent de l'atelier, avant d'executer une porte, ou quand il faut savoir quelles commandes ce projet utilise pour builder, tester ou linter.
---

# Convention de l'atelier

## Le manifeste

Tout projet de l'atelier porte un `.claude/project.json`. **C'est la seule source
de verite sur les commandes du projet.** Aucun agent ne doit deviner la stack,
inferer un gestionnaire de paquets, ni coder en dur `cargo test` ou `pytest`.

```json
{
  "nom": "onkyo-console",
  "stack": ["rust", "typescript"],
  "racine_tests": "src-tauri/tests",
  "commandes": {
    "install":     "npm ci && cargo fetch",
    "format":      "cargo fmt --all && npx prettier --write .",
    "format:check":"cargo fmt --all -- --check && npx prettier --check .",
    "lint":        "cargo clippy --all-targets -- -D warnings && npx eslint .",
    "test:rapide": "cargo test --lib",
    "test":        "cargo test --all-features",
    "couverture":  "cargo llvm-cov --summary-only",
    "build":       "npm run tauri build",
    "run":         "npm run tauri dev"
  },
  "portes": {
    "pre-commit": ["format:check", "lint", "test:rapide"],
    "pre-push":   ["test"],
    "ci":         ["format:check", "lint", "test", "couverture"]
  },
  "domaine": "docs/DOMAINE.md",
  "invariants": [
    "Une seule connexion eISCP pour tout le processus",
    "Au moins 50 ms entre deux trames envoyees a l'ampli"
  ]
}
```

### Regles de lecture

- Une cle de `commandes` absente signifie **que cette etape n'existe pas** sur ce
  projet. Ne pas la remplacer par une valeur devinee : la sauter et le dire.
- Une porte ne nomme que des cles de `commandes`. Une porte qui reference une cle
  absente est une erreur de manifeste, pas une invitation a improviser.
- `invariants` sont des contraintes **non negociables**, generalement decouvertes
  a la dure. Les violer est un defaut de correction, pas une question de style.
- `domaine` pointe vers le document qui porte la connaissance metier. C'est la
  matiere de l'agent `expert-domaine`.

### Amorcage

Si `.claude/project.json` est absent, le projet n'est pas amorce : proposer
`/atelier-init` plutot que de deviner. Ne jamais fabriquer un manifeste en
silence — ses valeurs doivent etre vues et validees par une personne.

## Les portes de qualite

| Porte | Declencheur | Vitesse attendue | Ce qu'elle protege |
|---|---|---|---|
| `pre-commit` | hook git local | quelques secondes | l'historique reste lisible et compilable |
| `pre-push` | hook git local | moins d'une minute | rien de casse n'atteint le distant |
| `ci` | GitHub Actions | sans limite | la branche principale, en environnement propre |

Une porte qui echoue **arrete le travail**. On ne contourne pas une porte : on
corrige, ou on modifie sciemment le manifeste et on le dit.

## Le roster

Deleguer au bon agent, un seul mandat chacun :

- **`implementeur`** — ecrit le code de production. Ne touche pas aux tests.
- **`testeur`** — ecrit les tests. Ne touche pas a l'implementation. Cette
  separation est deliberee : qui a ecrit un defaut ecrit un test qui passe malgre lui.
- **`qa-runner`** — execute les portes et rapporte des faits bruts. Ne juge pas,
  ne corrige pas, ne propose pas.
- **`relecteur-hostile`** — attaque le code. Toute conclusion doit venir avec une
  entree concrete qui casse. Sans reproduction, pas de finding.
- **`expert-domaine`** — porte les invariants et le savoir metier.
- **`scribe`** — tient les fichiers de suivi a jour.

Relecture normale : `pr-review-toolkit`. Securite : `claude-security`.

## Ordre d'un chantier

1. `expert-domaine` cadre les contraintes applicables au lot
2. `implementeur` ecrit le code
3. `testeur` ecrit les tests, **sans voir** l'implementation quand c'est possible
4. `qa-runner` execute `pre-commit`
5. relecture normale, puis `relecteur-hostile`
6. `claude-security` si le lot touche a une entree externe, a du reseau ou a des secrets
7. `scribe` met le suivi a jour
8. commit

Sauter une etape est un choix a annoncer, pas un oubli a constater apres coup.
