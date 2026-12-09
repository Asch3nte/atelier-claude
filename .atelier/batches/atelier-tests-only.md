Scope: docs/scoping/workflow-audit.md
Register: ~/projets/registres/atelier-claude-atelier-tests-only.md

Lot B1 de l'audit du workflow : `atelier-tests.py` — option `--only <chemin>...`,
journal propre à chaque course (pid) et verrou par mode, `tests.units` en liste.

## State

Livré sur la branche `atelier-tests-only`, PR ouverte, **non fusionné : attend
la décision de la personne** (passe adverse 3 = C0 de fuzz P3-1 ; règle du
recadrage : pas de passe 4 sans elle ; fusion, ou passe 4 sur le delta P3).
Correctifs P3-1 à P3-4 appliqués ; bancs P3-1 (borne), P3-2 (permutation),
P3-3 (entrelacement) absents au dernier relevé du registre.

## Archive

### Audit du workflow — archive le 2026-12-09

- ~~**Lot A — suivi sans PR d'archivage** (fragments `.atelier/batches/<branche>.md`, consolidation au démarrage de `/atelier-batch`, `merge=union` sur l'archive, `hooks/tracking_check.py` lit les fragments, amendement conditionnel de `~/.claude/CLAUDE.md`)~~ ✅ **fait** (2026-12-09) — PR #30, branche `tracking-fragments`

## Residues

### Restes du lot atelier-tests-only (registre `registres/atelier-claude-atelier-tests-only.md`)
- [ ] Décision de la personne : fusionner le lot B1, ou passe 4 sur le delta P3 (P3-1 C0 de fuzz).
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
