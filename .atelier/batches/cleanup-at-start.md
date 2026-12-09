Scope: docs/scoping/workflow-audit.md
Register: ~/projets/registres/atelier-claude-cleanup-at-start.md

Lot E de l'audit du workflow : nettoyage au début du lot (`templates/atelier-cleanup.py` : fragments et restes via
`consolidate`, registres archivés, journaux morts, worktrees, branches à PR fusionnée, harnais du scratchpad).

## State

Lot E livré sur la branche `cleanup-at-start` (PR ouverte), **non fusionné : attend la décision de la personne** (passe
adverse 3 = C3 sur le thème « écriture hors du dépôt », arrêt). Trois écarts au cadrage à valider : harnais listés (pas
supprimés), registres listés (pas archivés), aucune suppression sur origin (branches locales seulement).

## Archive

## Residues

### Restes du lot cleanup-at-start (registre ~/projets/registres/atelier-claude-cleanup-at-start.md)

- [ ] H10 : remettre la purge des `tests-*.log` sans pid (nom courant sur `main` tant que B1 n'est pas fusionné) après B1.
- [ ] P7 : `worktree_paths` lit `--porcelain` sans `-z` : worktree au chemin contenant un retour ligne, fragment ignoré (n'affecte qu'un conseil ; `-z` exige git >= 2.36).
- [ ] Q1 (`consolidate` écrit à travers des liens suivis) : renvoyé au suivi, voir l'entrée « À faire » du fichier actif.
- [ ] Branche longue (`develop`, `release-*`) fusionnée par PR dont le fragment est ajouté : supprimée en local (`-d`, aucun commit perdu, restaurable depuis origin) ; effet sur les PR qui la ciblent non vérifié.
- [ ] Hooks git du dépôt (`.githooks/reference-transaction`) lancés par `update-ref` / `branch -d`, et `exec_module` des `.githooks/*.py` suivis : E exécute du code suivi (population P1-P2 acceptée).
- [ ] `git worktree prune` sur un dossier de worktree momentanément absent (volume démonté) efface son administration : sémantique git, non lancé.
- [ ] Dettes de testabilité : « processus démarré avant le merge » seulement par date de merge future ; garde `branch == main` locale inatteignable ; `consolidate` en échec après un `--dry-run` réussi provoqué par archive en lecture seule (banc sauté sous root) ; `PermissionError` = vivant non couvert.
- [ ] Bancs du lot non vérifiés par mutation ; `test:delta` non concluant (> 60 s).
- [ ] Passe 3 close sans passe 4 : correctifs Q2-Q4 non revus par un adversaire.
