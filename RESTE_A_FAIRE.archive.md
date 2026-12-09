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

### En cours — archivé le 2026-11-06

- ~~Lot Garde — corrections de `hooks/garde_bash.py`~~ ✅ **fait** (2026-11-06) — PR #11, merge 2d200f4 sur main ; points 1-9 du Lot 2 et Incident vérifiés couverts au registre et dans le code (point 8 : `.githooks/atelier-tests.py` cherché à la racine du dépôt, `racine_de`) ; restes ouverts dans « Restes du lot Garde ». Entrée telle qu'elle était :

  > - **Lot Garde — corrections de `hooks/garde_bash.py`** (branche
  >   `lot2-garde-bash`, registre `~/projets/registres/atelier-claude-lot2-garde.md`).
  >   **État : commité sur la branche, PR à ouvrir, NON fusionné.** Porte pre-commit
  >   verte (594 bancs) ; relecture normale + 2 passes adverses (budget 2 tenu,
  >   classes C3 → C3 → C3, pas de C0-C2 ; arrêt décidé par la personne, pas de
  >   3e passe) ; 4 mutants ponctuels tués sur les correctifs PA2 (pas de passe de
  >   mutation complète : voir dette dans « Restes du lot Garde »). Reste pour
  >   clore : commit, validation, fusion, puis archiver cette entrée.
  >   Le banc `test_validite_de_trente_minutes` a reçu dix secondes de marge
  >   (commit c306f48), après un rouge au pre-push.
  >   Périmètre absorbé (anciennes entrées « Lot 2 » et « Incident du 2026-11-06 »,
  >   reprises ci-dessous sans perte ; vérifier au registre ce que le lot couvre
  >   point par point avant d'archiver) :
  >   - Ancien « Lot 2 » (relecture PR #4, 2026-11-04, aucun bloquant) :
  >     1. `tail -f` / `inotifywait` refusés même cités dans une chaîne ; idem pour
  >        la boucle d'attente ;
  >     2. branche `\[\s+-[ef]` morte (`\b` devant `[`) : `while [ -f x ]; do
  >        sleep 5; done` passait ;
  >     3. règle « suite nue » trop large (`pytest -k foo` refusé) et contournable
  >        (tout `|` ou `>` la lève) ; `uv run pytest` nu passait, idem `poetry run
  >        pytest`, `npx jest` ;
  >     4. corps de heredoc ignoré même quand il est exécuté (`bash <<EOF`) ;
  >     5. `sleep` vu seulement en début de ligne ; `1h`, `30s`, `&& sleep` passaient ;
  >     6. portée : tous les sous-agents de toutes les sessions, pas seulement
  >        `atelier:*` ;
  >     7. `endswith("testeur")` et dépendance silencieuse à `agent_type` /
  >        `agent_id` ;
  >     8. `.githooks/atelier-tests.py` cherché dans le cwd, pas à la racine du dépôt ;
  >     9. prose contradictoire sur qui lance suite complète et mutations
  >        (atelier-chantier.md:142 vs « portes : qa-runner, toujours » ;
  >        testeur.md:47 ; qa-runner.md:104-108). **Correction de l'affirmation
  >        antérieure : un sous-agent PEUT lancer en arrière-plan ; c'est une
  >        consigne de coût, pas une impossibilité.**
  >     Et la prose doit dire « garde-fou de dissuasion », pas « tenu
  >     mécaniquement ».
  >   - Ancien « Incident du 2026-11-06 : un sous-agent efface le dépôt »
  >     (justification : moins coûteux). Un sous-agent a passé la racine du dépôt
  >     (`$PWD`) à un script de repro de relecteur qui vide sa base
  >     (`shutil.rmtree`) : arbre et `.git` détruits, restauration snapper
  >     nécessaire. Pistes : que les scripts de repro des relecteurs refusent une
  >     base non vide ou hors scratchpad ; ou que `garde_bash.py` refuse à un
  >     sous-agent un argument égal à la racine du dépôt (piste retenue par le
  >     lot). Détail : section Incident du registre `atelier-claude-lot1-r6.md`.
  >   - Suite : « Restes du lot Garde » ci-dessous.

### En cours — archivé le 2026-11-07

- ~~**Lot Faux verts** (branche `lot3-faux-verts`, registre `~/projets/registres/atelier-claude-lot3-faux-verts.md`). Périmètre : F1-F7, T1, G1-G10, H1-H5. Relecture normale C3 ; passe adverse 1 C3 (passe 2 écartée par la personne le 2026-11-07) ; 6 mutants ponctuels tués sur H1-H3 ; pas de passe de mutation complète.~~ ✅ **fait** (2026-11-07) — fusionné (PR #12, merge `bcf39a2`), branche supprimée. Restes ouverts : voir « Restes du lot Faux verts ».

### À faire — Lot 4 — défauts révélés par la caractérisation du lot 0 — archivé le 2026-11-07

- ~~C3 `atelier-tests.py --depuis <ref inexistante>` → « RIEN A LANCER » (faux vert ; devrait échouer en erreur d'usage)~~ ✅ **fait** (2026-11-07) — lot Faux verts, PR #12
- ~~C3 `atelier-tests.py` et `triage-risque.py` : manifeste JSON valide mais non-objet (`[]`) → trace Python, exit 1 au lieu de 2~~ ✅ **fait** (2026-11-07) — lot Faux verts, PR #12
- ~~C3 `verifie_suivi.py` : fichier de suivi non UTF-8 → rappel entièrement muet (sans bloquer)~~ ✅ **fait** (2026-11-07) — lot Faux verts, PR #12
- ~~C3 `dossier-mutants.py` : survivants non UTF-8 ou `--contexte` sans valeur → trace, exit 1~~ ✅ **fait** (2026-11-07) — lot Faux verts, PR #12
- ~~C6 `atelier-gate.sh` : repli « (aucune) » jamais affiché (priorité `%` / `or`)~~ ✅ **fait** (2026-11-07) — lot Faux verts, PR #12
- ~~C3 `atelier-gate.sh` : SIGINT perdu au démarrage (`SystemExit(130)` avalé dans un rappel weakref de l'import Python ; la porte va jusqu'à `PASS` rc=0)~~ ✅ **fait** (2026-11-07) — lot Faux verts, PR #12 ; résidus PA1-1 / PA1-2 acceptés, voir « Restes du lot Faux verts »

### À faire — Lot 4 (ajout, constat A6 du lot R6) — archivé le 2026-11-07

- ~~`atelier-tests.py` (`fichiers_touches`) rend orphelin tout nom non ASCII (`git diff --name-only` sans `-z`, `core.quotePath`) ; escalade en COMPLET, porte comprise~~ ✅ **fait** (2026-11-07) — lot Faux verts (F7), PR #12

### Lot Finitions et entrées couvertes — archivé le 2026-11-07

_(section d'origine : À faire (Restes du lot 1b))_
- ~~CI : `test_ci_yml_inchange_par_rapport_a_main` se saute (clone
      superficiel) ; il ne comparerait réellement qu'avec `fetch-depth: 0` ou un
      `git fetch origin main` dans le workflow. *Pris par le lot Finitions (En cours),
      non fusionné : banc remplacé.*~~ ✅ **fait** (2026-11-07) — lot Finitions, PR #13, merge `42ec626`

_(section d'origine : En cours)_
- ~~**Lot Finitions** (branche `lot4-finitions`, registre
    `~/projets/registres/atelier-claude-lot4-finitions.md`). **État : commité,
    poussé, PR ouverte, en attente de fusion.** Relecture normale `opus`, R1-R4 corrigés ; pas de passe adverse
    (niveau 1, relevé par l'orchestrateur, le triage rendait 0). Couvre, à
    archiver à la fusion : `--durations`, « Incohérence » testeur, `pre-push`
    sur une suppression, « Contrôle d'une ligne du scribe », « Gabarit CI » et la
    ligne CI des Restes du lot 1b. Restes : voir « Restes du lot Finitions ».~~ ✅ **fait** (2026-11-07) — lot Finitions, PR #13, merge `42ec626`

_(section d'origine : À faire)_
- ~~**Incohérence** : `commands/atelier-chantier.md` (étape 3) donne `opus` comme
    défaut du testeur ; `SKILL.md` et `agents/testeur.md` disent `sonnet`.
    *Pris par le lot Finitions (En cours), non fusionné.*~~ ✅ **fait** (2026-11-07) — lot Finitions, PR #13, merge `42ec626`

_(section d'origine : À faire)_
- ~~**`pre-push` sur une suppression de branche** (justification : moins
    coûteux). `modeles/githooks/pre-push` ignore l'entrée standard que git lui
    passe et lance toute la suite même pour `git push origin --delete <branche>`
    (212 tests, 8 s, constaté le 2026-11-04 ; à nouveau le 2026-11-05 :
    `git push origin --delete lot1-suites` a lancé 680 tests en 107 s pour rien). Si toutes les lignes reçues ont un
    SHA local nul (`0000…`), sortir à 0 sans rien lancer. Recopier dans
    `.githooks/pre-push` de ce dépôt. *Pris par le lot Finitions (En cours), non
    fusionné.*~~ ✅ **fait** (2026-11-07) — lot Finitions, PR #13, merge `42ec626`

_(section d'origine : À faire)_
- ~~**Contrôle d'une ligne du scribe aveugle sur ce dépôt** (justification : un
    contrôle qui ne peut pas échouer coûte sans rien protéger). Les deux awk de
    `agents/scribe.md` filtrent les entrées `- [ ]` / `- [x]`, alors que
    `RESTE_A_FAIRE.md` écrit `- **…**` : ils rendent toujours une sortie vide,
    dérive ou non (constaté le 2026-11-05). Élargir le contrôle au format
    `- **…**`, ou dire dans `agents/scribe.md` à quel format il s'applique. *Pris par le lot
    Finitions (En cours), non fusionné.*~~ ✅ **fait** (2026-11-07) — lot Finitions, PR #13, merge `42ec626`

_(section d'origine : À faire)_
- ~~**Gabarit CI** : `modeles/github-workflows/ci.yml` n'installe pas `uv` pour
    les projets Python qui l'utilisent (ajouté à la main dans la CI de ce dépôt). *Pris par le lot Finitions (En cours),
    non fusionné.*~~ ✅ **fait** (2026-11-07) — lot Finitions, PR #13, merge `42ec626`

_(section d'origine : À faire (partie couverte de --durations : ce dépôt))_
- ~~**Manifestes : `--durations`** dans la commande de test, pour que les durées
    (R3, livrées par le lot 1a) rendent quelque chose. Ce dépôt compris :
    `.claude/project.json` (`tests.complet`, `tests.delta`) ne l'a pas encore.
    *Pris par le lot Finitions (En cours) : ce dépôt est couvert dans l'arbre de
    travail, non fusionné ; les manifestes des autres dépôts ne le sont pas.*~~ ✅ **fait** (2026-11-07) — lot Finitions, PR #13, merge `42ec626`

### En cours — archivé le 2026-12-08

- ~~**Code en anglais, et cadrage obligatoire** (2026-12-08, demande de~~
  ~~l'utilisateur). **État : lot 1a-1 fait et relu, portes vertes, en PR #16, PAS~~
  ~~fusionné ; lot 1a-2 fait et relu, portes vertes, PR #17 empilée sur #16, PAS~~
  ~~fusionné, plus bloqué (décision de la personne du 2026-12-08 : option 1) ; lot~~
  ~~1b fait et relu, PR #18 empilée sur #17, PAS fusionné ; lot 2 fait et relu~~
  ~~(S17, S18), plus bloqué, PR à ouvrir empilée sur #18, PAS fusionné. CI rouge~~
  ~~sur #16/#17/#18, corrigée dans les tests et remontée dans la pile : CI~~
  ~~relancée, résultat pas encore connu.** Rien du chantier n'est fusionné. Cadrage validé le 2026-12-08 :~~
  ~~`~/projets/registres/atelier-claude-cadrage-anglais-scope.md` (le détail y~~
  ~~vit ; il deviendra `docs/scoping/english-and-scope.md`). Lots, dans l'ordre,~~
  ~~une session chacun :~~
  - ~~**Lot 1a — migration du code en anglais**, scindé en deux par~~
    ~~l'orchestrateur :~~
    - ~~**1a-1 — `tools/` et `hooks/`** (registre~~
      ~~`atelier-claude-lot1a1-english-tools.md`) : fait, relu, portes vertes ;~~
      ~~branche `lot1a1-english-tools-hooks`, PR #16, **non fusionné** ;~~
    - ~~**1a-2 — `templates/` (gabarits), clés du manifeste en anglais (anciennes~~
      ~~clés toujours lues), sortie d'`atelier-tests.py` et de la porte en~~
      ~~anglais** (registre `atelier-claude-lot1a2-english-templates.md`) : fait,~~
      ~~relu, portes vertes ; branche `lot1a2-english-templates`, PR empilée sur~~
      ~~#16, **non fusionné** ; C0 de la passe hostile 1 (noms anglais de D2~~
      ~~déjà employés par un manifeste ancien) tranché par la personne le~~
      ~~2026-12-08 : option 1, noms anglais réservés, renommage à la migration~~
      ~~(0 sur 4 manifestes concernés), aucun code à changer ;~~
  - ~~**Lot 1b — agents et commandes** (registre~~
    ~~`atelier-claude-lot1b-english-prompts.md`) : fait et relu ; branche~~
    ~~`lot1b-english-prompts`, PR empilée sur #17 à ouvrir, **non fusionné**.~~
    ~~Renommage (`implementer`, `tester`, `hostile-reviewer`, `domain-expert`,~~
    ~~`/atelier-batch`, `/atelier-gates`), prompts réécrits en anglais sans~~
    ~~déplacer leur sens, règle « code en anglais par défaut », règle « parler à~~
    ~~la personne dans sa langue » ;~~
  - ~~**Lot 2 — `/atelier-scope`** (registre~~
    ~~`atelier-claude-lot2-scope.md`) : fait, relu, branche `lot2-atelier-scope`,~~
    ~~PR à ouvrir empilée sur #18, **non fusionné**. Livré :~~
    ~~`commands/atelier-scope.md`, `docs/scoping/english-and-scope.md`,~~
    ~~déclaration `.atelier/batches/<branche>.md`, vérification de cadrage à~~
    ~~`pre-commit` (lue dans l'index, fichiers ordinaires, exemptions~~
    ~~fix/refactor/listed avec motif ≥ 10 caractères). Règle de branche principale~~
    ~~simplifiée (S17, décision de la personne) : valeur exacte de~~
    ~~`tests.main_branch` (défaut `main`), refus explicites si le manifeste est~~
    ~~illisible ou non suivi ; correctifs J1–J6 de la passe hostile S17 (S18).~~
    ~~**Reste au choix de la personne** : une dernière passe adverse sur S18.~~
  - ~~Origine : sound-design-assistant amorcé sans cadrage (ni autres DAW ou~~
    ~~sorties audio, ni interface de réglage discutés).~~
  ✅ **fait** (2026-12-08) — lots 1a-1 (PR #16), 1a-2 (PR #17, via la branche empilée), 1b (PR #18), 2 (PR #19) ; branche empilée fusionnée dans `main` par la PR #21 (merge c244d02). Restes ouverts des lots : voir « Restes du lot 1a-1 / 1a-2 / 1b / 2 » dans RESTE_A_FAIRE.md.

### À faire — archivé le 2026-12-08

- ~~Dépôt public : présentation et protection (README anglais, LICENSE MIT « Copyright (c) 2026 Aschnt », job CI « Portes de qualite » → « Quality gates » dans `.github/workflows/ci.yml` et `templates/github-workflows/ci.yml`, `LICENSE` dans `tests.ignore`, description `pyproject.toml` en anglais, version 0.1.0 alignée sur `plugin.json`) ; protection de `main` basculée sur le check requis « Quality gates » avec `strict: true`~~ ✅ **fait** (2026-12-08) — PR #24 fusionnée (merge e987530), protection vérifiée par `gh api`. Le sous-point `commands/atelier-init.md` (chemin `~/projets/<nom>`) n'est pas clos : il reste ouvert sous « En cours ».

### En cours — archivé le 2026-12-08

- ~~**`/atelier-init` : chemin du projet indépendant de la machine** — livré sur la branche `atelier-init-path`, pas encore fusionné (PR à venir). Porte pré-commit PASS (1107 passed), triage niveau 0, pas de relecture. Livré : `commands/atelier-init.md` §1 + `argument-hint` (nom simple → dossier dans le répertoire courant ; chemin → tel quel), README l. 72, banc-garde `tests/templates/test_init_project_root.py`. Registre : `registres/atelier-claude-atelier-init-path.md`.~~ ✅ **fait** (2026-12-08) — fusionné dans `main` (PR #25, #26, #27 ; lot fusionné ; ses restes ouverts restent dans « Restes du lot … » du fichier actif)
- ~~**`bash_guard` : refuser le balayage de mutations à tout sous-agent** — livré sur la branche `guard-mutations-subagents` (empilée sur `atelier-init-path`), pas encore fusionné (PR à venir). Livré : refus pour tout sous-agent (plus seulement `agent_type`) ; liste blanche de lecture jugée sur le premier argument ; normalisation nom de base + `python -m` + `cargo +tc` ; décision « simplifier » de la personne (2026-12-08) ; 3 passes adverses (budget de 2 dépassé avec accord) ; porte verte. Restes : voir « Restes du lot guard-mutations-subagents ». Registre : `registres/atelier-claude-guard-mutations-subagents.md`.~~ ✅ **fait** (2026-12-08) — fusionné dans `main` (PR #25, #26, #27 ; lot fusionné ; ses restes ouverts restent dans « Restes du lot … » du fichier actif)
- ~~**Triage — faux positifs et PA1-4** — livré sur la branche `triage-false-positives` (empilée sur `guard-mutations-subagents`), pas encore fusionné (PR à venir). Livré : signal `memory` limité à Rust/C/C++/Go/C#/Swift ; zones allumées par tout changement (lignes retirées, non-code, supprimé, non suivi, mode) = PA1-4 corrigé ; diff lu par `split("\n")`, ligne commentaire écartée seulement si tous ses fragments le sont ; niveau 1 décidé par la personne ; portes vertes. Détection du « format seul » abandonnée (décision de la personne, 2026-12-08, après recherche : trois règles textuelles → trois C3 consécutifs ; exemption AST Python sans gain mesuré sur le lot 0) : voir « Triage — faux positif « format seul » ». Restes : voir « Restes du lot triage-false-positives ». Registre : `registres/atelier-claude-triage-false-positives.md`.~~ ✅ **fait** (2026-12-08) — fusionné dans `main` (PR #25, #26, #27 ; lot fusionné ; ses restes ouverts restent dans « Restes du lot … » du fichier actif)

<!-- atelier-fragment: atelier-tests-only 6e2a8924c9670f51184517c23dc5f0ce4e0f9d2a 2026-12-09 -->
### Audit du workflow — archive le 2026-12-09

- ~~**Lot A — suivi sans PR d'archivage** (fragments `.atelier/batches/<branche>.md`, consolidation au démarrage de `/atelier-batch`, `merge=union` sur l'archive, `hooks/tracking_check.py` lit les fragments, amendement conditionnel de `~/.claude/CLAUDE.md`)~~ ✅ **fait** (2026-12-09) — PR #30, branche `tracking-fragments`
- ~~**Lot B1 — `atelier-tests.py`** : option `--only <chemin>...`, journal par pid et verrou par mode, `tests.units` en liste. Registre : `registres/atelier-claude-atelier-tests-only.md`~~ ✅ **fait** (2026-12-09) — fusionné par la PR #31 sur décision de la personne, sans passe 4

### À faire — archive le 2026-12-09

- ~~**`atelier-tests.py` — courses concurrentes et filtre** : (1) C3, journal par pid + verrou par mode ; (2) filtre `--` / `--only`~~ ✅ **fait** (2026-12-09) — traité par le lot B1, PR #31 (acceptation de `--only` : lot B2)
