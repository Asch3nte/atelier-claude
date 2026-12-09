# Reste à faire — atelier-claude

> Mis à jour le 2026-12-09
>
> Suivi actif = ce fichier + les fragments non consolidés
> `.atelier/batches/*.md` (sections `## State` / `## Residues`).
>
> Convention : ce fichier ne porte **que l'ouvert**. Une entrée terminée,
> **validée et fusionnée** part dans `RESTE_A_FAIRE.archive.md`, par ajout en
> fin de fichier (`cat >>`), rayée `~~texte~~ ✅ **fait** (AAAA-MM-JJ)` — et
> sort d'ici dans le même geste. L'archive ne se relit pas par défaut.
> Une entrée ne doit jamais décrire un état faux. Vérifier dans le code
> avant d'écrire ici — ce fichier peut être périmé.

## En cours

Rien en cours hors de l'audit du workflow (voir ci-dessous).

## Audit du workflow

Cadrage validé le 2026-12-08 et fusionné (PR #29) : `docs/scoping/workflow-audit.md`. Lots dans l'ordre
A → B1 → B2 → E → C → D → F, chacun sur sa branche depuis `main`, une session
par lot. Détail de chaque lot : voir le cadrage, rubrique « Plan de lots ».

- [ ] **Lot A — suivi sans PR d'archivage** (fragments
  `.atelier/batches/<branche>.md`, consolidation au démarrage de
  `/atelier-batch`, `merge=union` sur l'archive, `hooks/tracking_check.py` lit
  les fragments, amendement conditionnel de `~/.claude/CLAUDE.md`). Corrige
  aussi le faux positif du contrôle 1 du scribe sur les en-têtes « Restes du
  lot … » (marqueur de fusion dans un en-tête de restes).
  **État** : livré sur la branche `tracking-fragments`, pas encore fusionné (PR
  à venir). Registre : `registres/atelier-claude-tracking-fragments.md` ; restes
  du lot : fragment `.atelier/batches/tracking-fragments.md`.
- [ ] **Lot B1 — `atelier-tests.py`** : option `--only <chemin>...`, journal par
  pid, `tests.units` en liste. Couvre l'entrée « `atelier-tests.py` — courses
  concurrentes et filtre » (section « À faire »).
- [ ] **Lot B2 — carte et lenteurs** : carte `tests.units` fine, examen de
  `test_atelier_gate_fingerprint.py` et `test_spot_mutant.py`, règle
  d'autorisation de `atelier-tests.py` dans le gabarit de `/atelier-init`.
- [ ] **Lot E — nettoyage au début du lot** : **livré sur la branche
  `cleanup-at-start` (PR ouverte), NON FUSIONNÉ : attend la décision de la
  personne** (passe adverse 3 = C3 sur le thème « écriture hors du dépôt »,
  règle d'arrêt du recadrage : arrêt, pas de fusion nocturne). Registre
  `registres/atelier-claude-cleanup-at-start.md`. **Trois écarts au cadrage
  à valider par la personne** : harnais du scratchpad **listés**
  (`rm -r` suggéré), pas supprimés ; registres **listés** (`mv` suggéré), pas
  archivés ; **aucune suppression sur origin** (branches de lot fusionnées
  supprimées en local seulement, `-d` ; conseil « Automatically delete head
  branches »). Couvre l'item « journaux `spot-mutant.<pid>.log` jamais
  purgés » des restes du lot Garde.
- [ ] **Lot C — discipline de l'orchestrateur** : ligne normée par passe et
  détection de stagnation, avertissement au 2e lot, `git push` borné et
  vérifié, outils du dépôt (jamais les hooks) pour un lot sur le plugin.
- [ ] **Lot D — discipline des agents** : `bash_guard` refuse
  `run_in_background` aux sous-agents (mesurer d'abord l'entrée JSON du hook),
  chemin d'atteinte par classe, pas de copie de porte pendant une porte.
- [ ] **Lot F — mode autonome** : script pilote `claude -p` par lot, refus
  listés au cadrage, `--decide`, `--merge`, liste d'autorisations validée par
  la personne avant la première nuit.

## À faire

- [ ] **`atelier-tracking.py consolidate` écrit à travers des liens suivis**
  (Q1, passe 3 du lot E, C3 ; code du lot A déjà sur `main`,
  `templates/atelier-tracking.py`, ouvertures `open(path, "a")` de l'archive
  et `open(tmp, "w")` du fichier temporaire de `consolidate`). Démontré : un
  commit fusionné qui rend l'archive ou `RESTE_A_FAIRE.md.atelier-tmp` lien
  suivi vers HOME fait écrire / tronquer le fichier visé. Correctif : refuser
  archive et fichier actif liens ou hors `realpath(racine)`, temporaire créé
  en `O_CREAT|O_EXCL|O_NOFOLLOW`. Banc d'invariant avec lien suivi (C4) : les
  deux tests d'invariant de `tests/templates/test_atelier_cleanup.py` n'ont
  aucun lien suivi. Le repli `consolidate` seul l'expose aussi.
- [ ] **Deux lots parallèles consolident le même fragment** (constat de
  l'orchestrateur, C3, lot A) : la porte exige la consolidation au 1er commit
  de chaque lot partant de `main` ; B1 (`atelier-tests-only`, PR #31) et E
  (`cleanup-at-start`) consolident chacun `tracking-fragments.md`. Le second
  fusionné a un conflit sur `RESTE_A_FAIRE.md` (restes versés deux fois) :
  résoudre en gardant une seule copie. Le principe « un seul lot consolide un
  fragment » n'est pas tenu par des lots parallèles.

### Restes du lot tracking-fragments (registre `atelier-claude-tracking-fragments.md`)

- [ ] L'interface GitHub (merge, « Update branch ») applique-t-elle `merge=union` ? Non mesuré.
- [ ] Récupération par sha (`BASE_SHA`) sur GitHub et sémantique de `pull_request.base.sha` : non mesurées.
- [ ] Étape CI « Check the tracking fragments » testée seulement par le texte du yaml (shell non exécuté).
- [ ] Nouveaux bancs du lot non vérifiés par mutation.
- [ ] Hypothèse non vérifiée : détection de l'index temporaire (`git commit -- <chemins>`, `GIT_INDEX_FILE`) par la porte.
- [ ] Amendement de `~/.claude/CLAUDE.md` (texte dans le registre) : en attente de relecture par la personne, non appliqué.
- [ ] Doublons H2 déjà sur main : irréparables (archive en ajout seul), acceptés.

<!-- atelier:residues -->

- **Blocages d'orchestration — remèdes mécaniques** (proposés, à confirmer par
  la personne ; incident du 2026-12-08, registre
  `registres/atelier-claude-tracking-fragments.md`). Un tester a lancé le delta
  en arrière-plan (contre la règle) ; le code a changé pendant la course
  (verdict périmé) ; l'orchestrateur a attendu par `while pgrep -f … ; do sleep`
  dont le motif se reconnaissait lui-même (attente infinie, blocage récurrent).
  - B1 : verrou par mode + file d'attente dans `atelier-tests.py` ;
  - D : `bash_guard` refuse `run_in_background` d'une suite aux sous-agents ;
  - C : l'orchestrateur n'attend que des tâches suivies par le harnais ; garde
    contre `pgrep -f` + boucle `sleep` ;
  - observation : l'outil Bash bascule en arrière-plan les commandes > 180 s ;
    le delta de `tests/templates/` (≈ 4 min) y passe, même avec « premier
    plan » → cause à traiter par B2 (durée du delta).

- **`atelier-tests.py` — courses concurrentes et filtre** (constats hors lot
  `atelier-init-path`, 2026-12-08).
  1. (C3) Deux `atelier-tests.py delta` concurrents écrivent le même
     `.git/atelier/tests-delta.log`. Observé : la porte a rendu « ✓ test:delta …
     TESTS delta: PASS — 1106 passed, 1 failed » (verdict incohérent) pendant
     qu'un tester faisait tourner sa propre course en arrière-plan. Piste :
     journal par pid ou verrou par mode.
  2. (à vérifier) `atelier-tests.py delta -- <fichier>` ne restreint pas la
     course : > 120 s sur ce dépôt (unité `tests/templates/` entière ?), deux
     testers ont contourné par pytest direct.
  → lot B1 de l'audit du workflow (journal par pid, `--only`).
- **Triage — faux positif « format seul »** (justification : moins coûteux).
  Une zone de risque touchée par du seul reformatage monte au niveau 2 ; la
  personne abaisse le niveau, comme au lot 0 (2 passes adverses opus xhigh
  pour rien). Leçon : pas de règle textuelle (trois essais → trois C3
  consécutifs). Piste future, seulement si un lot de pur formatage revient :
  comparaison AST par langage, ou formateur du projet (voir le registre
  `registres/atelier-claude-triage-false-positives.md`). Contre-exemple utile
  au calibrage : sur le lot 1a, le niveau 2 prédit était juste (la passe
  adverse 1 a trouvé un C0).

- **Restes du lot triage-false-positives** (ouverts, laissés par le lot ; registre `registres/atelier-claude-triage-false-positives.md`) :
  - `mod tests {` seul changé dans un `.rs` de zone allume la zone (faux
    positif) ;
  - fichiers non suivis et `production_lines` découpent encore par
    `splitlines()`/mode texte (numéros de ligne décalés sur U+2028, `\x0c`,
    `\r` seul) ;
  - un fragment commençant par `*` est pris pour un commentaire quel que soit
    le langage (préexistant ; `// n\r*p = transmute(x);` manqué) ;
  - nouveaux bancs non vérifiés par mutation.

- **Restes du lot guard-mutations-subagents** (ouverts, laissés par le lot,
  populations résiduelles acceptées par la personne ; registre
  `atelier-claude-guard-mutations-subagents.md`).
  - Enveloppes : `uvx`, `uv tool run`, `pipx run`, `pdm run`, `hatch run`,
    `pnpm|yarn|npm exec stryker`, `npx @stryker-mutator/core`.
  - Chemins : `/usr/bin/env mutmut` ; `/usr/bin/env pytest` pour la suite nue ;
    `/path/uv run` ; `uv --directory . run` ; `cargo-mutants mutants` en binaire
    direct ; `rustup run stable cargo mutants` ; `cargo --locked|--offline|-q|--config mutants` ;
    `python .venv/bin/mutmut` ; `node node_modules/.bin/stryker`.
  - Formes python : `python3 -u -m`, `-mmutmut`, `mutmut.__main__`, `python3.13t`.
  - Chaînes non analysées : `env -S '…'`, `npx -c '…'` (ouvre aussi l'attente
    et la suite nue, PA3-3).
  - Contournements délibérés : `setsid`, `stdbuf`, `command`, `xargs`,
    `find -exec`, `watch`, `eval`, `| bash`, `$(…)`.
  - PA1-2 : littéraux de tableau et motifs `case` lus comme commandes → refus à
    tort (préexistant).
  - Piste non démontrée : le fil principal `claude --agent X` portant
    `agent_type` est désormais refusé ; `docs/DOMAINE.md` l. 30-32 le dit
    « supposé ».
  - Dette : les nouveaux bancs ne sont pas vérifiés par mutation.


- **Migration des 4 projets vers l'atelier anglais** : recopie des gabarits
  (hook et CI, ancien jeu gardé tant qu'on ne recopie pas), clés anglaises du
  manifeste (`tests.full`, `tests.delta`, `tests.main_branch` réel), et
  `--durations` dans la commande de test pour que les durées (R3) rendent
  quelque chose. Ce dépôt est couvert (lot Finitions, PR #13) ; restent les
  manifestes `.claude/project.json` des autres dépôts. Non commencé.
  **Attention (lot Dépôt public)** : recopier le nouveau gabarit CI renomme le
  check en « Quality gates » ; tout projet dont la protection de branche exige
  « Portes de qualite » doit basculer le check requis en même temps, sinon ses
  fusions se bloquent.

- **Restes du lot 1a-1** (ouverts, laissés par le lot ; registre
  `atelier-claude-lot1a1-english-tools.md`) :
  - `risk-triage.py` : `tests` non objet (`null`, liste) ou zone non objet →
    trace Python, exit 1 (la docstring promet 2) ;
  - `spot-mutant.py` : `tests` vrai mais non objet → `internal error:
    AttributeError` au lieu d'un message sur le manifeste ;
  - `mutant-dossier.py` : un banc écrit sur une ligne n'est jamais trouvé comme
    appelant ; `\blog\w*\b` classe « probable equivalent » toute description
    contenant `login`, `logique`, `logger` ;
  - `docs/analyse-economies-tests.md` cite encore les anciens chemins : rapport
    daté, laissé tel quel (à trancher) ;
  - `bash_guard.py` : `tester` ajouté au lot 1b (l'ancien nom `testeur` reste
    reconnu), lots fusionnés (PR #18, #21) ;
  - alias d'options : forme exacte seulement, pas de `--opt=valeur`
    (préexistant).

- **Restes du lot 1a-2** (ouverts, laissés par le lot ; registre
  `atelier-claude-lot1a2-english-templates.md`) :
  - préexistants, relevés par l'`implementer` : en forme à plat, un mode égal à
    une clé qui n'est pas un mode exécute la valeur de cette clé comme commande ;
    `tests` non objet → trace Python, exit 1 au lieu de 2 ; types non validés ;
    le compte de la sélection inclut les fichiers ignorés ;
  - le message de repli dit `tests.full` même quand le manifeste n'a que
    `complet` ;
  - F7 : la morsure du banc n'est vérifiée que pour `ROOT` (8 autres noms non
    vérifiés) ; les nouveaux bancs ne sont pas vérifiés par mutation ;
  - fichiers de cache, journal et verrou de la porte renommés `porte-*` →
    `gate-*` : un projet recopié perd son cache une fois.

- **Restes du lot 1b (anglais)** (ouverts, laissés par le lot ;
  registre `atelier-claude-lot1b-english-prompts.md`) :
  - dette K1 : les contrôles du scribe ne reconnaissent que des marqueurs
    français (radical « fusionn… », marqueur « fait » en gras avec coche) et le barré (deux tildes) ; à élargir pour les fichiers
    de suivi dans une autre langue ;
  - `docs/analyse-economies-tests.md` garde les anciens noms (rapport daté) ;
  - encore en français (le README le dit) : gabarits recopiés dans les projets
    (`templates/RESTE_A_FAIRE.md`, `templates/DOMAINE.md`) et `invariants` du
    manifeste de ce dépôt ;
  - les projets déjà amorcés gardent les anciens noms d'agents dans leur
    `CLAUDE.md` tant qu'on ne le recopie pas (`/atelier-init` le propose) ;
  - le plugin installé suit `main` : lots fusionnés (PR #18, #21), les autres sessions doivent
    employer les nouveaux noms d'agents et de commandes ;
  - plugin atelier non chargé dans la session du compte claude-agartha (agents
    et skill absents) : les lots de la nuit du 2026-12-08 ont délégué à
    `general-purpose` en lui faisant lire `agents/<nom>.md`.

- **Restes du lot 2 (cadrage)** (ouverts, laissés par le lot ;
  registre `atelier-claude-lot2-scope.md`) :
  - K5 (C5) : `git commit -a` avec déclaration supprimée de l'arbre : le conseil
    `git add` indexe la suppression ;
  - résidu H2 accepté : une valeur `tests.main_branch` commitée dans le
    manifeste exempte la branche visée (trace durable dans le commit) ;
  - J4 : la détermination de la branche principale par `/atelier-init` est de la
    prose, non testable par un banc ;
  - H5 : fusions, `cherry-pick`, `revert` n'appellent pas `pre-commit` ; dit
    dans la prose, la relecture de la PR vérifie la déclaration ;
  - les autres branches ouvertes de ce dépôt ont désormais besoin d'une
    déclaration (`.atelier/batches/<branche>.md`) pour commiter ;
  - hors lot : relecture automatique par `domain-expert`, porte de cadrage en
    CI.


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

- **Restes du lot R6** (ouverts, laissés par le lot ; registre
  `atelier-claude-lot1-r6.md`) :
  - B1 résidu : installation non éditable + étape de la suite qui lit la copie
    (le témoin négatif rougit sans que les bancs utiles exercent la copie) ;
  - B2 non couvert par `cible_executee` : `bash -c '…'`, `env X=1 cible`,
    `xargs`, exécution indirecte (Makefile, tox.ini, conftest.py) ;
  - A5 (course entre `copier` et la relecture de la cible) sans banc : il
    faudrait un point d'injection entre les deux ;
  - journaux `spot-mutant.<pid>.log` jamais purgés (`<git-dir>/atelier/`)
    → lot E de l'audit du workflow ;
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
  `~/projets/registres/atelier-claude-lot2-garde.md`).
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
    PA2 ; pas de passe de mutation complète sur `bash_guard.py`.
- **Laissés hors du lot 1a** (registre `atelier-claude-lot1a.md` ; reste de
  l'ancien « Lot 4 — défauts révélés par la caractérisation du lot 0 », dont
  le reste est parti avec le lot Faux verts, fusionné (PR #12)). Hors lot, ouverts :
  - `delta` blanc en forme à plat, non refusé (#14, décision de la personne) ;
  - `tests` répété au sommet, copie gardée à plat : forme à plat en silence
    (résidu de #13) ;
  - `FORCE_COLOR=1` colore le bilan unittest → compte faux (verdict juste) ;
    probablement aussi pytest, non mesuré ;
  - message « ni tests.X ni commande de repli » imprécis ;
  - nom de mode contenant `/` → dans le nom du journal ;
  - message d'exception commençant par un saut de ligne → détail `ValueError:`
    seul.
- **Restes du lot Faux verts** (ouverts, laissés par le lot ; registre
  `~/projets/registres/atelier-claude-lot3-faux-verts.md`) :
  - résidu accepté par la personne (2026-11-07) : PA1-1 (SIGINT absorbé par
    bash pendant un `$(...)` du démarrage de `atelier-gate.sh`, 73/27 947 sous
    6 fils, 0/3 224 à un fil) et PA1-2 (1/~72 000) : la porte va au bout,
    verdict vrai, interruption perdue ; piste `read < <(...)` + `wait $!`
    écartée ;
  - `Fatal Python error` dans le lecteur de la porte : non observé (1 500
    essais), non toléré par le banc ;
  - PA1-4 : traité sur la branche `triage-false-positives`, non fusionné
    (voir « En cours ») ;
  - triage : un bump de sous-module dans une zone reste niveau 0 (chemin sans
    extension de code) ;
  - PA1-7 (C6) : `diff.interHunkContext` fausse `fichier:ligne` ;
  - `risk-triage.py` lancé d'un sous-dossier rend niveau 0 (antérieur au
    lot) ;
  - gabarits : codes `A13` (`templates/atelier-gate.sh`), `adv1/corpus`,
    `registre #15` à `#22` (`templates/atelier-tests.py`) encore dans les
    commentaires ;
  - R6 (garde par valeur sur `--` ; `--end-of-options` demande git ≥ 2.24),
    S6, S9 ;
  - G4 : un projet sur `master` sans `tests.main_branch` (ex-`tests.branche_principale`) paie la suite
    complète à chaque delta ;
  - banc `spot-mutant` : le refus ne nomme pas le manifeste ; journal
    peut-être illisible après retrait de la copie ;
  - dette : bancs de signaux par copie dépendants des ancres du gabarit ; pas
    de passe de mutation complète.
- **Restes du lot Finitions** (ouverts, laissés par le lot ; registre
  `~/projets/registres/atelier-claude-lot4-finitions.md`) :
  - `pre-push` : le hook se bloque sur `read` si un lanceur manuel garde ouvert
    un tube sur l'entrée standard (git, lui, la ferme) ; non mesuré ;
  - les projets déjà amorcés gardent l'ancien hook et l'ancien gabarit CI tant
    qu'on ne les recopie pas ;
  - contrôle 1 du scribe : la négation de « fusionné » suivie de `main` crie à tort, le motif
    ne connaît pas la négation ;
  - contrôle 2 : bloc marqué `sh` mais `$'\t'` est un bashisme ; aucun mutant
    fin joué dessus ;
  - `commands/atelier-init.md` ne parle de `--durations` que pour `full` (ex-`complet`)
    (pas pour `delta`) ;
  - bancs K2 sautés si `gawk` manque, alors que les commandes appellent `awk` ;
    doublon C6 `test_hook_du_depot_identique_au_gabarit` ;
  - R2 : `enable-cache: false` sur `setup-uv` lu dans la source de l'action,
    non joué sur un runner.
- **Lot 3 — économies de jetons**, selon `docs/analyse-economies-tests.md`
  (mesure sur une seule session, 2026-10-02/03, lot Python sans Rust), par
  ordre gain/effort :
  - R4 le `tester` écrit sa section du registre ;
  - R2 fiche contrat/montage générée par script (−15 à 25 % du `tester`) ;
  - R9 bancs paramétrés / de propriété ; R10 préambule allégé ;
    R7 `cargo-nextest` ; R8 effort réduit du `tester` (A/B d'abord).
- **Délai des bancs d'alarme de `tests/hooks/`** (justification : moins
  coûteux). Le delta de `tests/hooks/` est passé de 16 s à environ 45 s : les
  bancs d'alarme attendent `DELAI = 4` s chacun. Piste : rendre le délai
  réglable (variable d'environnement lue par le hook) pour que ces bancs
  l'abaissent.
- **`hooks/bash_guard.py` devenu un analyseur de shell** (justification :
  épurer). Le fichier est passé de 116 à 577 lignes ; les classes de défauts
  n'ont pas décliné sur 3 relectures (C3 → C3 → C3). Le 2026-12-08, la
  personne a choisi « simplifier » pour la règle des mutations, après que les
  passes 1 et 2 ont toutes deux rendu C3 (pas de déclin). À réévaluer si un nouveau
  lot y rouvre des refus à tort : choisir alors entre simplifier (refuser
  moins, assumer le garde-fou de dissuasion) et continuer d'étendre.

## Bloqué
