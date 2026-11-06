# Reste à faire — atelier-claude

> Mis à jour le 2026-11-06
>
> Convention : ce fichier ne porte **que l'ouvert**. Une entrée terminée,
> **validée et fusionnée** part dans `RESTE_A_FAIRE.archive.md`, par ajout en
> fin de fichier (`cat >>`), rayée `~~texte~~ ✅ **fait** (AAAA-MM-JJ)` — et
> sort d'ici dans le même geste. L'archive ne se relit pas par défaut.
> Une entrée ne doit jamais décrire un état faux. Vérifier dans le code
> avant d'écrire ici — ce fichier peut être périmé.

## En cours

- **Lot Garde — corrections de `hooks/garde_bash.py`** (branche
  `lot2-garde-bash`, registre `~/projets/registres/atelier-claude-lot2-garde.md`).
  **État : commité sur la branche, PR à ouvrir, NON fusionné.** Porte pre-commit
  verte (594 bancs) ; relecture normale + 2 passes adverses (budget 2 tenu,
  classes C3 → C3 → C3, pas de C0-C2 ; arrêt décidé par la personne, pas de
  3e passe) ; 4 mutants ponctuels tués sur les correctifs PA2 (pas de passe de
  mutation complète : voir dette dans « Restes du lot Garde »). Reste pour
  clore : commit, validation, fusion, puis archiver cette entrée.
  Le banc `test_validite_de_trente_minutes` a reçu dix secondes de marge
  (commit c306f48), après un rouge au pre-push.
  Périmètre absorbé (anciennes entrées « Lot 2 » et « Incident du 2026-11-06 »,
  reprises ci-dessous sans perte ; vérifier au registre ce que le lot couvre
  point par point avant d'archiver) :
  - Ancien « Lot 2 » (relecture PR #4, 2026-11-04, aucun bloquant) :
    1. `tail -f` / `inotifywait` refusés même cités dans une chaîne ; idem pour
       la boucle d'attente ;
    2. branche `\[\s+-[ef]` morte (`\b` devant `[`) : `while [ -f x ]; do
       sleep 5; done` passait ;
    3. règle « suite nue » trop large (`pytest -k foo` refusé) et contournable
       (tout `|` ou `>` la lève) ; `uv run pytest` nu passait, idem `poetry run
       pytest`, `npx jest` ;
    4. corps de heredoc ignoré même quand il est exécuté (`bash <<EOF`) ;
    5. `sleep` vu seulement en début de ligne ; `1h`, `30s`, `&& sleep` passaient ;
    6. portée : tous les sous-agents de toutes les sessions, pas seulement
       `atelier:*` ;
    7. `endswith("testeur")` et dépendance silencieuse à `agent_type` /
       `agent_id` ;
    8. `.githooks/atelier-tests.py` cherché dans le cwd, pas à la racine du dépôt ;
    9. prose contradictoire sur qui lance suite complète et mutations
       (atelier-chantier.md:142 vs « portes : qa-runner, toujours » ;
       testeur.md:47 ; qa-runner.md:104-108). **Correction de l'affirmation
       antérieure : un sous-agent PEUT lancer en arrière-plan ; c'est une
       consigne de coût, pas une impossibilité.**
    Et la prose doit dire « garde-fou de dissuasion », pas « tenu
    mécaniquement ».
  - Ancien « Incident du 2026-11-06 : un sous-agent efface le dépôt »
    (justification : moins coûteux). Un sous-agent a passé la racine du dépôt
    (`$PWD`) à un script de repro de relecteur qui vide sa base
    (`shutil.rmtree`) : arbre et `.git` détruits, restauration snapper
    nécessaire. Pistes : que les scripts de repro des relecteurs refusent une
    base non vide ou hors scratchpad ; ou que `garde_bash.py` refuse à un
    sous-agent un argument égal à la racine du dépôt (piste retenue par le
    lot). Détail : section Incident du registre `atelier-claude-lot1-r6.md`.
  - Suite : « Restes du lot Garde » ci-dessous.

## À faire

- **Manifestes : `--durations`** dans la commande de test, pour que les durées
  (R3, livrées par le lot 1a) rendent quelque chose. Ce dépôt compris :
  `.claude/project.json` (`tests.complet`, `tests.delta`) ne l'a pas encore.

- **Restes du lot 1b** (ouverts, laissés par le lot ; registre
  `atelier-claude-lot1b.md`) :
  - A14 : le diagnostic nomme un banc vert `#[should_panic]` sous
    `cargo test -- --nocapture` / `--show-output` (verdict juste, diagnostic faux) ;
  - A7 : `exec zsh -l` dans le profil de l'usager → faux PASS sur toutes les
    portes (préexistant au lot) ;
  - SIGTERM sur la porte tue `bash -lc` mais laisse orphelin son enfant
    (`sleep` survit) ; tuer le groupe de processus = choix de conception ;
  - `atelier-tests.py` : journaux affichés par `relpath` (`../..` en worktree)
    et crée `./.git/atelier` hors dépôt ;
  - dossiers `mkdtemp` de repli (L1, et porte imbriquée) jamais supprimés ;
  - A13 résiduel : étape qui commite sous conteneur / espace de pid séparé
    (non jouable par un banc) ; sous `env -i` l'attente du verrou tombe à 600 s ;
  - résidu P1 : trace sur SIGINT avant la première instruction du heredoc
    (code 130 juste, non fermable en Python sans contredire P2) ;
  - dette : bancs du lot 1b non vérifiés par mutation (aucune porte de
    mutation pour le bash).
  - CI : `test_ci_yml_inchange_par_rapport_a_main` se saute (clone
    superficiel) ; il ne comparerait réellement qu'avec `fetch-depth: 0` ou un
    `git fetch origin main` dans le workflow.

- **`main` non protégée sur GitHub** : dépôt privé, compte gratuit —
  protection de branche et rulesets refusés (403). Config prête, à appliquer
  si passage à Pro ou dépôt public : PR obligatoire, check « Portes de qualite »
  strict, pas de force-push ni suppression, `enforce_admins`.

- **Restes du lot R6** (ouverts, laissés par le lot ; registre
  `atelier-claude-lot1-r6.md`) :
  - B1 résidu : installation non éditable + étape de la suite qui lit la copie
    (le témoin négatif rougit sans que les bancs utiles exercent la copie) ;
  - B2 non couvert par `cible_executee` : `bash -c '…'`, `env X=1 cible`,
    `xargs`, exécution indirecte (Makefile, tox.ini, conftest.py) ;
  - A5 (course entre `copier` et la relecture de la cible) sans banc : il
    faudrait un point d'injection entre les deux ;
  - journaux `mutant-ponctuel.<pid>.log` jamais purgés (`<git-dir>/atelier/`) ;
  - dépôt imbriqué non suivi dans l'origine → `FileExistsError` dans `copier`
    → exit 2 « erreur interne » (préexistant, côté sûr) ;
  - messages de sortie sans accents (`temoin negatif : rouge`…), alors que la
    ligne de tête est accentuée (T2-1, C6) ; bancs tolérants `[eé]` ;
  - durée du fichier de bancs : ~56 s à 70 cas, plus depuis (130 cas) ; le
    témoin négatif ajoute un passage par SURVIT ;
  - résidus signaux annoncés : `setsid` échappe au groupe, signal pendant
    `Popen` avant nommage de `proc`, fenêtre `finally`→blocage.

- **Lot 1 (reste) — suites de tests.** 1a, 1b et R6 sont fusionnés. Reste : **R7** (nextest +
  suite doc-tests ; lecteur nextest absent). Amorçage de `~/projets/sophia` (manifeste cible) :
  n'attend plus rien. Levier R7 décrit ci-dessous.

- **Restes du lot Garde** (ouverts, laissés par le lot ; registre
  `~/projets/registres/atelier-claude-lot2-garde.md`). Rien n'est fusionné :
  à rouvrir après la fusion du lot.
  - **PA2-5 (C3)** : refus à tort du suivi hors travail ordinaire (nom déjà
    affecté à la racine puis réaffecté : `d=.; for d in build dist; ...`,
    `unset`, `+=`, `bash -c`).
  - **PA2-6 (C3)** : `CITE` ne couvre que `"$(` collé et sans `"` avant `<<` ;
    `git commit -m "$(cat <<'EOF' ... "a; sleep 60; b" ... EOF)"` refusé à tort.
  - **PA2-7 (C5)** : docstring « sortie en 0 sur toute erreur ou au bout de
    `DELAI` » inexacte (stdout fermé ou `/dev/full` sur un refus : rc=120 ;
    `SIGALRM` après remise du gestionnaire par défaut : rc=-14).
  - **PA1-9 (C3)** : `$`, `?`, `*` ou `` ` `` dans le chemin du dépôt
    (`rm -rf $PWD` passe) ; tester `mot` avant la substitution dans `resoudre`.
  - Populations résiduelles, une ligne chacune :
    - script non suivi dans le dépôt qui reçoit `.` ;
    - `uv run --directory` ;
    - `BASE=$PWD python3 s.py` ;
    - `R=$PWD; cd X; rm -rf $R` ;
    - `./scratchpad/x .` par lien sortant ;
    - dépôt voisin visé par `rm -rf` ;
    - réaction de Claude Code à l'expiration d'un hook : non mesurée.
  - **Dette** : seuls 4 mutants ponctuels ont été lancés sur les correctifs
    PA2 ; pas de passe de mutation complète sur `garde_bash.py`.
- **Lot 4 — défauts révélés par la caractérisation du lot 0** (bugs figés tels
  quels par des bancs `# CARACTERISATION:` qui rougiront à la correction ; les
  réécrire alors vers le comportement correct) :
  - C3 `atelier-tests.py --depuis <ref inexistante>` → « RIEN A LANCER » (faux
    vert ; devrait échouer en erreur d'usage) ;
  - C3 `atelier-tests.py` et `triage-risque.py` : manifeste JSON valide mais
    non-objet (`[]`) → trace Python, exit 1 au lieu de 2 ;
  - C3 `verifie_suivi.py` : fichier de suivi non UTF-8 → rappel entièrement
    muet (sans bloquer) ;
  - C3 `dossier-mutants.py` : survivants non UTF-8 ou `--contexte` sans valeur
    → trace, exit 1 ;
  - C6 `atelier-gate.sh` : repli « (aucune) » jamais affiché (priorité `%` / `or`).
  - C3 `atelier-gate.sh` : SIGINT perdu au démarrage. Le `SystemExit(130)` levé
    par le gestionnaire de signal tombe dans un rappel weakref de l'import
    Python (`Exception ignored while calling weakref callback`), il est avalé,
    et la porte continue jusqu'à `PASS` rc=0 au lieu de sortir en 130. Fenêtre
    de quelques ms ; `test_sigint_au_groupe_au_demarrage_jamais_de_code_1_ni_trace_hors_residu_accepte`
    rougit par intermittence (3/15 instants au pre-push du lot Garde,
    2026-11-06), bloquant le push. Préexistant : `modeles/atelier-gate.sh` non
    touché par le lot. Piste : le gestionnaire pose un drapeau et la sortie se
    décide hors du rappel.
  - Laissés hors du lot 1a (registre `atelier-claude-lot1a.md`) :
    - `delta` blanc en forme à plat, non refusé (#14, décision de la personne) ;
    - `tests` répété au sommet, copie gardée à plat : forme à plat en silence
      (résidu de #13) ;
    - `FORCE_COLOR=1` colore le bilan unittest → compte faux (verdict juste) ;
      probablement aussi pytest, non mesuré ;
    - message « ni tests.X ni commande de repli » imprécis ;
    - nom de mode contenant `/` → dans le nom du journal ;
    - message d'exception commençant par un saut de ligne → détail `ValueError:`
      seul.
- **Triage — faux positifs** (justification : moins coûteux). Sur le lot 0, une
  zone de risque touchée par du seul format/lint est montée au niveau 2
  (2 passes adverses opus xhigh), abaissé à 1 par la personne. Piste :
  `triage-risque.py` ignore les lignes dont seul le formatage change (ou les
  compare à leur forme normalisée). Aussi : le mot `unsafe` dans une regex de
  `outils/dossier-mutants.py` (l. 34) déclenche le signal `memoire` (faux
  positif lexical). Contre-exemple utile au calibrage : sur le lot 1a, le
  niveau 2 prédit était juste (la passe adverse 1 a trouvé un C0).
- **Lot 3 — économies de jetons**, selon `docs/analyse-economies-tests.md`
  (mesure sur une seule session, 2026-10-02/03, lot Python sans Rust), par
  ordre gain/effort :
  - R4 le testeur écrit sa section du registre ;
  - R2 fiche contrat/montage générée par script (−15 à 25 % du testeur) ;
  - R9 bancs paramétrés / de propriété ; R10 préambule allégé ;
    R7 `cargo-nextest` ; R8 effort réduit du testeur (A/B d'abord).
- **Lot 4 (ajout, constat A6 du lot R6)** : `atelier-tests.py`
  (`fichiers_touches`) rend orphelin tout nom non ASCII — `git diff
  --name-only` sans `-z`, et `core.quotePath` par défaut. Escalade en
  COMPLET, porte comprise.
- **Délai des bancs d'alarme de `tests/hooks/`** (justification : moins
  coûteux). Le delta de `tests/hooks/` est passé de 16 s à environ 45 s : les
  bancs d'alarme attendent `DELAI = 4` s chacun. Piste : rendre le délai
  réglable (variable d'environnement lue par le hook) pour que ces bancs
  l'abaissent.
- **`hooks/garde_bash.py` devenu un analyseur de shell** (justification :
  épurer). Le fichier est passé de 116 à 573 lignes ; les classes de défauts
  n'ont pas décliné sur 3 relectures (C3 → C3 → C3). À réévaluer si un nouveau
  lot y rouvre des refus à tort : choisir alors entre simplifier (refuser
  moins, assumer le garde-fou de dissuasion) et continuer d'étendre.
- **Incohérence** : `commands/atelier-chantier.md` (étape 3) donne `opus` comme
  défaut du testeur ; `SKILL.md` et `agents/testeur.md` disent `sonnet`.
- **`pre-push` sur une suppression de branche** (justification : moins
  coûteux). `modeles/githooks/pre-push` ignore l'entrée standard que git lui
  passe et lance toute la suite même pour `git push origin --delete <branche>`
  (212 tests, 8 s, constaté le 2026-11-04 ; à nouveau le 2026-11-05 :
  `git push origin --delete lot1-suites` a lancé 680 tests en 107 s pour rien). Si toutes les lignes reçues ont un
  SHA local nul (`0000…`), sortir à 0 sans rien lancer. Recopier dans
  `.githooks/pre-push` de ce dépôt.
- **Contrôle d'une ligne du scribe aveugle sur ce dépôt** (justification : un
  contrôle qui ne peut pas échouer coûte sans rien protéger). Les deux awk de
  `agents/scribe.md` filtrent les entrées `- [ ]` / `- [x]`, alors que
  `RESTE_A_FAIRE.md` écrit `- **…**` : ils rendent toujours une sortie vide,
  dérive ou non (constaté le 2026-11-05). Élargir le contrôle au format
  `- **…**`, ou dire dans `agents/scribe.md` à quel format il s'applique.
- **Gabarit CI** : `modeles/github-workflows/ci.yml` n'installe pas `uv` pour
  les projets Python qui l'utilisent (ajouté à la main dans la CI de ce dépôt).

## Bloqué
