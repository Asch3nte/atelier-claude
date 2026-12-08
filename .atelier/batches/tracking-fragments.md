Scope: docs/scoping/workflow-audit.md
Register: ~/projets/registres/atelier-claude-tracking-fragments.md

Lot A de l'audit du workflow : suivi sans PR d'archivage (fragments par lot,
consolidation au démarrage de `/atelier-batch`, `merge=union` sur l'archive,
`hooks/tracking_check.py` lit les fragments, amendement conditionnel de
`~/.claude/CLAUDE.md`).

## State

Livré par la branche `tracking-fragments` ; l'entrée du lot dans
`RESTE_A_FAIRE.md` (« Audit du workflow ») est archivée par l'ancienne règle,
et ce fragment est consolidé (supprimé) au début du lot suivant.

## Residues

### Restes du lot tracking-fragments (registre `atelier-claude-tracking-fragments.md`)

- [ ] L'interface GitHub (merge, « Update branch ») applique-t-elle `merge=union` ? Non mesuré.
- [ ] Récupération par sha (`BASE_SHA`) sur GitHub et sémantique de `pull_request.base.sha` : non mesurées.
- [ ] Étape CI « Check the tracking fragments » testée seulement par le texte du yaml (shell non exécuté).
- [ ] Nouveaux bancs du lot non vérifiés par mutation.
- [ ] Hypothèse non vérifiée : détection de l'index temporaire (`git commit -- <chemins>`, `GIT_INDEX_FILE`) par la porte.
- [ ] Amendement de `~/.claude/CLAUDE.md` (texte dans le registre) : en attente de relecture par la personne, non appliqué.
- [ ] Doublons H2 déjà sur main : irréparables (archive en ajout seul), acceptés.
