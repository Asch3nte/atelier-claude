Scope: docs/scoping/workflow-audit.md
Register: ~/projets/registres/atelier-claude-atelier-tests-only.md

Lot B1 de l'audit du workflow : `atelier-tests.py` — option `--only <chemin>...`,
journal propre à chaque course (pid) et verrou par mode, `tests.units` en liste.

## State

Livré par la PR #31 ; fusion validée par la personne le 2026-12-09 (après le
jugement de conception du domain-expert : fusionner tel quel, sans passe 4).
Consolidé au début du lot suivant.

## Archive

### Audit du workflow — archive le 2026-12-09

- ~~**Lot A — suivi sans PR d'archivage** (fragments `.atelier/batches/<branche>.md`, consolidation au démarrage de `/atelier-batch`, `merge=union` sur l'archive, `hooks/tracking_check.py` lit les fragments, amendement conditionnel de `~/.claude/CLAUDE.md`)~~ ✅ **fait** (2026-12-09) — PR #30, branche `tracking-fragments`
- ~~**Lot B1 — `atelier-tests.py`** : option `--only <chemin>...`, journal par pid et verrou par mode, `tests.units` en liste. Registre : `registres/atelier-claude-atelier-tests-only.md`~~ ✅ **fait** (2026-12-09) — fusionné par la PR #31 sur décision de la personne, sans passe 4

### À faire — archive le 2026-12-09

- ~~**`atelier-tests.py` — courses concurrentes et filtre** : (1) C3, journal par pid + verrou par mode ; (2) filtre `--` / `--only`~~ ✅ **fait** (2026-12-09) — traité par le lot B1, PR #31 (acceptation de `--only` : lot B2)

## Residues

### Restes du lot atelier-tests-only (registre `registres/atelier-claude-atelier-tests-only.md`)
- [ ] H1 : `OSError` pendant l'attente du verrou, course sans verrou sur sélection périmée (raisonné, non reproduit).
- [ ] H2 : pas d'ordre d'arrivée sur le verrou (flock ; tickets écartés).
- [ ] P2-2 : écritures tardives d'un descendant du runner hors de `lines` (comme `main`).
- [ ] P2-3 : la ligne `log:` d'une course voisine peut pendre (purge sans verrou).
- [ ] Valeur de `units` invalide sélectionnée + escalade (orphelin, `all_if`) : FULL sans signal, comme `main`.
- [ ] Anciens `tests-<mode>.log` des copies précédentes jamais purgés.
- [ ] `agents/tester.md` (l. 95-105) ne parle pas de `--only`.
- [ ] Cause de l'incident du 2026-12-08 supposée, non reproduite (le banc prouve la sérialisation).
- [ ] Différentiel `select` limité à la forme plate ; proposition `docs/DOMAINE.md` : invariant 2 « gardé par le banc différentiel (forme plate) ».
- [ ] Passe 3, résidus : purge sans verrou entre `open(log, "w")` et `open(log)` (µs, ≥ 11 courses) ; fichier de verrou supprimé pendant la détention.
- [ ] Dettes de testabilité : sans `fcntl` testé en processus seulement ; fd du verrou via `/proc` (Linux seul) ; ancien script + liste hors de portée ; relais porte ↔ ligne d'attente non vérifié de bout en bout ; `bash -lc` lit le profil réel (antérieur au lot).
- [ ] Bancs P3 absents : borne de `file_part` (P3-1), permutation des chemins `--only` (P3-2), entrelacement de purge (P3-3).
- [ ] Simplification à prévoir : la purge des journaux passe dans `atelier-cleanup.py` ; garder le descripteur de lecture distinct.
- [ ] Attente du verrou jusqu'à 600 s, supérieure aux 120 s de Bash.
- [ ] Contrat n°5 tenu en forme suites seulement ; forme plate : exit 1.
- [ ] Banc différentiel figé : à réexaminer à la prochaine modification de `select`.
- [ ] Leçon de cadrage : quand `main` sait déjà faire, une extension de format coûte plus qu'elle ne rapporte.
