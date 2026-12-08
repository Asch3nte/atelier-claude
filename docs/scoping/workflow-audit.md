# Cadrage — audit du workflow de l'atelier

Status: validated

Branche : `audit-workflow`. Registre (brouillon daté, mesures, diagnostic, carte de lecture) :
`~/projets/registres/atelier-claude-audit-workflow.md`. Graines :
`~/projets/registres/atelier-claude-audit-workflow-graines.md`.

Cette branche ne livre que ce cadrage. Chaque lot ci-dessous est un lot à part : sa branche depuis
`main` (pas d'empilement), une session.

## Décisions (validées le 2026-12-08)

- Périmètre : tout ce que les graines relèvent — suivi, tests, propreté, discipline de
  l'orchestrateur et des agents — plus un mode autonome.
- Preuves : les graines, plus des mesures ciblées (durée par fichier de test, mécanismes lus dans le
  code). Pas d'analyse des transcriptions.
- Remèdes **mécaniques d'abord** (hook, script, porte) ; du texte seulement là où rien ne vérifie.
- **Échelle qui ne décroît pas** : il y a stagnation quand la classe la plus grave d'une passe C0–C3
  est égale ou plus grave que celle de la passe précédente. À la 1re stagnation, un domain-expert
  neuf lit la chaîne des constats, nomme le niveau mal compris et propose un contrat recadré, sans
  rien corriger. Le lot reprend sans arrêt, et la personne en est informée. Arrêt chez la personne
  dans deux cas : le recadrage sort du cadrage validé, ou une 2e stagnation survient. L'expert ne
  consomme pas le budget de passes ; un dépassement après recadrage s'annonce.
- **Propreté** : tout ce qui ne servira plus est archivé, ou supprimé s'il est vraiment inutile.
  Nettoyage au début du lot suivant.
- **Une session par lot** : `/atelier-batch` avertit au 2e lot d'une même session ; la personne
  décide.
- **Mode autonome** (la nuit, sans personne). Aux points d'arrêt, le lot est garé (branche poussée,
  PR brouillon, question au registre) et l'on passe au lot indépendant suivant. Option : laisser
  l'orchestrateur trancher lui-même. Fin de lot : PR prête, sans merge ; option : merge si CI verte.
  Enchaînement par un script pilote, une session neuve par lot.
- Le suivi sans PR d'archivage (lot A) a été décidé avant ce cadrage : archivage au début du lot
  suivant, fragments par lot, `merge=union` sur l'archive, amendement de `~/.claude/CLAUDE.md`.

## Plan de lots

Ordre : **A → B1 → B2 → E → C → D → F**.

### A — Suivi sans PR d'archivage

- Le fragment `.atelier/batches/<branche>.md` porte la déclaration, l'état, les résidus du lot et
  une clé `Register: <chemin>`.
- Le suivi actif devient « fichier actif + fragments non consolidés », et l'en-tête l'annonce. La PR
  du lot met déjà l'entrée dans un état vrai, avant comme après le merge.
- **Déclenchement de la consolidation** : au démarrage de `/atelier-batch` et au 1er commit du lot
  suivant.
- **Contre les doublons** dus à `merge=union` sur l'archive :
  - seuls les fragments de branches fusionnées dans `main` sont consolidés ;
  - un seul lot consolide un fragment donné : celui qui le supprime.
- `hooks/tracking_check.py` lit aussi les fragments. Une déclaration existante reste valide.
- Le faux positif du contrôle 1 du scribe (« … fusionné dans main » dans un en-tête de restes) est
  corrigé.
- L'amendement de `~/.claude/CLAUDE.md` est **conditionnel** : il vaut pour les dépôts équipés de
  fragments, et l'ancienne règle vaut ailleurs. La personne le relit, faute de porte.
- Le lot A est archivé par l'ancienne règle ; son fragment est le premier consolidé.
- Environ 12 fichiers. Triage attendu : 2, parce que le lot touche les hooks.

### B1 — `atelier-tests.py`

- `--` reste un filtre passé tel quel, parce que cargo et go en dépendent.
- Nouvelle option `--only <chemin>...` : le delta est calculé comme si seuls ces fichiers avaient
  changé, en passant par `units`, `all_if` et `ignore`. Elle ne dépend pas du runner.
  - Un chemin orphelin donne un exit 2, jamais un élargissement en full.
  - En forme suites, l'option route vers la suite qui lie le chemin.
  - `--list` affiche le résultat.
- Le journal est propre à chaque course (pid), et le verdict est lu dans ce journal.
- `tests.units` accepte une liste comme valeur, et une chaîne reste valide. Un ancien script qui lit
  une liste échoue en le disant (exit 2).
- Acceptation : `delta --only templates/atelier-tests.py --list` ne cite que les 5 fichiers
  `test_atelier_tests_*`, soit environ 23 s au lieu de 175 s.

### B2 — Carte et lenteurs

- Une carte `tests.units` fine pour ce dépôt.
- Examen des deux fichiers les plus lents : `test_atelier_gate_fingerprint.py` (99 s) et
  `test_spot_mutant.py` (83 s).
- Une règle d'autorisation pour `atelier-tests.py` dans le gabarit de `/atelier-init`, **après**
  avoir mesuré ce que refuse le classifieur d'autorisation.

### E — Nettoyage au début du lot

Le script n'utilise que la bibliothèque standard, puisqu'il est copié dans les projets. Il affiche
ce qu'il va faire, puis agit :

- fragments et restes, par le mécanisme de A ;
- registres cités par un fragment fusionné : archivés, **jamais supprimés** ;
- journaux `spot-mutant.<pid>.log` dont le pid est mort ;
- worktrees dont le dossier est absent (`prune`) ;
- branches dont la PR est fusionnée, locales et distantes, dès le nettoyage suivant : les merges
  sont des merge commits et GitHub garde la PR (`refs/pull/<n>/head`, bouton « Restore branch »),
  donc rien ne se perd ;
- harnais du scratchpad et caches posés par l'atelier.

### C — Discipline de l'orchestrateur

1. **Une ligne normée par passe** au registre : `Passe <n> · <relecteur> · C<k> · <date>`. Une ligne
   `Recadrage · domain-expert · <date>` marque le recadrage. Un outil détecte la stagnation.
   `SKILL.md` (§ « A scale that does not decline ») et `commands/atelier-batch.md` (§ 6) sont
   réécrits selon la décision ci-dessus.
2. **Avertissement au 2e lot** : un hook retient l'identifiant de session, et `/atelier-batch`
   avertit.
3. **`git push`** : borné dans le temps, et son résultat est vérifié.
4. **Lot sur le plugin lui-même** : les outils (`risk-triage`, `spot-mutant`, `mutant-dossier`)
   sont pris dans le dépôt, **jamais les hooks**.

### D — Discipline des agents

1. `bash_guard` refuse `run_in_background` aux sous-agents. Il faut d'abord mesurer l'entrée JSON
   réelle que reçoit le hook.
2. Chaque classe est justifiée par un chemin d'atteinte, dans le même format que C(1).
3. Pas de copie de porte lancée pendant une porte.

### F — Mode autonome

- **Le script pilote** lance une session `claude -p` par lot. La file de lots est tenue au suivi,
  avec les dépendances : on ne lance pas un lot qui dépend d'un lot garé.
- **Il refuse :**
  - toute exemption « pas d'atelier » ;
  - tout lot dont la déclaration et le `Status: validated` n'étaient pas sur `main` avant le
    lancement ;
  - toute exemption à écrire ;
  - tout lot qui touche `~/.claude/` ou des fichiers hors du dépôt.
- **`--decide`** ne permet jamais de baisser le niveau, de dépasser le budget, de passer outre une
  2e stagnation ou une sortie du cadrage, ni d'écrire une exemption.
- **`--merge`** exige que la relecture adverse soit faite au niveau 2, puis enchaîne
  `git pull --ff-only` du plugin installé.
- **Autorisations** : le lot s'ouvre sur une session `-p` lancée sur un lot jetable, en mode par
  défaut avec la liste d'autorisation du projet. Chaque refus est journalisé, et on en tire la liste
  minimale. La personne valide cette liste avant toute première nuit.

## Ce que ça implique

- **Coût.** Sept lots, une session chacun. Le triage attendu est de 2 pour A, B1, E, C, D et F :
  ils touchent des hooks, des fichiers partagés entre instances, des suppressions ou des sessions
  sans personne. Presque tous passent donc en relecture adverse ; B2 seul est probablement au
  niveau 0 ou 1.
- **Mesures préalables.** D(1) attend la mesure de l'entrée JSON du hook, B2 celle des refus du
  classifieur.
- **Limites :**
  - le classifieur d'autorisation du harnais nous échappe : on ne peut que déclarer des règles ;
  - le scratchpad est géré par le harnais ;
  - les hooks dissuadent, ils ne servent pas de bac à sable ;
  - aucune porte ne couvre l'amendement de `~/.claude/CLAUDE.md`.
- **Risques :**
  - C réécrit la règle « stagnation → la personne » de la convention ;
  - avec `--merge`, la CI devient la seule défense de `main` ;
  - un nettoyage mal borné supprimerait du travail ;
  - l'amendement global touche tous les dépôts, d'où sa forme conditionnelle.
- **Écartés :**
  - l'analyse des transcriptions, trop coûteuse ;
  - les règles textuelles seules, qui n'ont pas tenu ;
  - le refus du 2e lot de session, qui hache le travail ;
  - la tâche planifiée dans le cloud pour F, qui n'a pas accès au poste.

## Questions ouvertes

Aucune.
