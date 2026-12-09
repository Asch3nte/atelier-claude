Scope: docs/scoping/workflow-audit.md
Register: ~/projets/registres/atelier-claude-cleanup-at-start.md

Lot E de l'audit du workflow : nettoyage au début du lot (`templates/atelier-cleanup.py` : fragments et restes via
`consolidate`, registres listés, journaux morts, worktrees, branches à PR fusionnée).

## State

Lot E livré sur la PR #32 (branche `cleanup-at-start`). La personne a validé le 2026-12-09 les trois écarts au cadrage :
registres listés (`mv` suggéré), pas déplacés ; aucune suppression sur origin (branches de lot fusionnées supprimées en
local seulement, `-d`) ; harnais du scratchpad plus listés du tout (retirés, commit 81d7733 : le harnais de Claude Code et
le reboot s'en chargent). Réglage GitHub « Automatically delete head branches » activé. Couvre l'item « journaux
`spot-mutant.<pid>.log` jamais purgés » des restes du lot Garde.

## Archive

### Audit du workflow — archive le 2026-12-09

- ~~**Lot E — nettoyage au début du lot** : fragments et restes, registres, journaux `spot-mutant.<pid>.log` morts, worktrees absents, branches à PR fusionnée (`templates/atelier-cleanup.py`)~~ ✅ **fait** (2026-12-09) — PR #32

## Residues

### Restes du lot cleanup-at-start (registre ~/projets/registres/atelier-claude-cleanup-at-start.md)

- [ ] H10 : B1 est fusionné (noms `tests-<mode>.<pid>.log`, `tests-<mode>.<name>.<pid>.log`) mais `templates/atelier-cleanup.py` ne purge toujours aucun `tests-*.log` : `PID_LOG` ne couvre que `spot-mutant` / `mutant-ponctuel`, et le docstring dit « never a `tests-*.log` ». À faire maintenant : étendre la purge aux `tests-*.<pid>.log` de pid mort et vieux d'une heure.
- [ ] P7 : `worktree_paths` lit `--porcelain` sans `-z` : worktree au chemin contenant un retour ligne, fragment ignoré (n'affecte qu'un conseil ; `-z` exige git >= 2.36).
- [ ] Q1 (`consolidate` écrit à travers des liens suivis) : renvoyé au suivi, voir l'entrée « À faire » du fichier actif.
- [ ] Branche longue (`develop`, `release-*`) fusionnée par PR dont le fragment est ajouté : supprimée en local (`-d`, aucun commit perdu, restaurable depuis origin) ; effet sur les PR qui la ciblent non vérifié.
- [ ] Hooks git du dépôt (`.githooks/reference-transaction`) lancés par `update-ref` / `branch -d`, et `exec_module` des `.githooks/*.py` suivis : E exécute du code suivi (population P1-P2 acceptée).
- [ ] `git worktree prune` sur un dossier de worktree momentanément absent (volume démonté) efface son administration : sémantique git, non lancé.
- [ ] Dettes de testabilité : « processus démarré avant le merge » seulement par date de merge future ; garde `branch == main` locale inatteignable ; `consolidate` en échec après un `--dry-run` réussi provoqué par archive en lecture seule (banc sauté sous root) ; `PermissionError` = vivant non couvert.
- [ ] Bancs du lot non vérifiés par mutation ; `test:delta` non concluant (> 60 s).
- [ ] Passe 3 close sans passe 4 : correctifs Q2-Q4 non revus par un adversaire.
- [ ] Nouveau petit lot « registres à chemin calculé » (validé par la personne le 2026-12-09) : clé de manifeste type `registers_dir`, nom imposé `<name>-<branche>.md`, pour que `atelier-cleanup` archive les registres automatiquement et sûrement, sans commande manuelle.
