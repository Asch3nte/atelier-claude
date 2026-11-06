# Archive du suivi — atelier-claude

> Ajout seul, en fin de fichier. Ne se relit pas par défaut (grep si besoin).

### En cours — archivé le 2026-11-04

- ~~**Lot 0 — mise aux portes** (branche `amorcage-atelier`) : `ruff format`
  vert, `ruff check` à 0 (3 `noqa` BLE001/S110 dans les hooks, invariant « un
  hook ne plante jamais »), 212 tests de caractérisation. Commits 3bac5f1,
  6567c1c, c20e696 ; PR #5 fusionnée (53a2354), CI verte. Défauts révélés :
  lot 4. Registre : `~/projets/registres/atelier-claude-lot0.md`.~~
  ✅ **fait** (2026-11-04)

### En cours — archivé le 2026-11-04

- ~~**Lot 1a — plusieurs suites de tests par projet** (branche `lot1-suites`). Livré : forme `tests.suites.<nom>`, verdict par suite, `--suite`, lecteur `unittest`, durées R3. 23 constats relus (passe adverse ×2, budget tenu ; C0 corrigé). Registre : `~/projets/registres/atelier-claude-lot1a.md`. Les bancs ne sont pas vérifiés par mutation (voir « Dettes de testabilité » du registre).~~ ✅ **fait** (2026-11-04) — PR #8 fusionnée, merge `7b3d774` sur main.

### En cours — archivé le 2026-11-05

- ~~Lot 1b — porte en un appel (`atelier-gate.sh --verdict`, R1) + empreinte d'arbre pour pre-commit (R5)~~ ✅ **fait** (2026-11-05) — PR #9 fusionnée dans `main` (merge `19b1bae`), CI verte, branche `lot1b-verdict` supprimée. Relecture normale + 3 passes adverses (classes max C2 → C3 → C3), clé de manifeste facultative `empreinte_sans_index` (arbitrage A9). Registre : `~/projets/registres/atelier-claude-lot1b.md`. Restes ouverts : section « Restes du lot 1b ».

### En cours — archivé le 2026-11-06

- ~~Lot R6 — mutant ponctuel par script (`outils/mutant-ponctuel.py`, `tests/outils/test_mutant_ponctuel.py`, doc dans `skills/atelier/SKILL.md` et `docs/analyse-economies-tests.md`)~~ ✅ **fait** (2026-11-06) — PR #10 fusionnée dans `main` (merge `7440ab3`), CI verte, branche locale supprimée. Relecture normale + 2 passes adverses (budget 2 tenu ; classes C0 → C3), correctifs de la passe 2 appliqués sans 3e passe (décision de la personne). Registre : `~/projets/registres/atelier-claude-lot1-r6.md`. Restes ouverts : section « Restes du lot R6 ».
