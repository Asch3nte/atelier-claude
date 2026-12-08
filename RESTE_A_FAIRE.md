# Reste à faire — atelier-claude

> Mis à jour le 2026-12-08
>
> Convention : ce fichier ne porte **que l'ouvert**. Une entrée terminée,
> **validée et fusionnée** part dans `RESTE_A_FAIRE.archive.md`, par ajout en
> fin de fichier (`cat >>`), rayée `~~texte~~ ✅ **fait** (AAAA-MM-JJ)` — et
> sort d'ici dans le même geste. L'archive ne se relit pas par défaut.
> Une entrée ne doit jamais décrire un état faux. Vérifier dans le code
> avant d'écrire ici — ce fichier peut être périmé.

## En cours

- **Code en anglais, et cadrage obligatoire** (2026-12-08, demande de
  l'utilisateur). **État : lot 1a-1 fait et relu, portes vertes, en PR #16, PAS
  fusionné ; lot 1a-2 fait et relu, portes vertes, PR #17 empilée sur #16, PAS
  fusionné, BLOQUÉ sur une décision de la personne (ci-dessous) ; lot 1b fait et
  relu, PR #18 empilée sur #17, PAS fusionné ; lot 2 fait mais BLOQUÉ sur une
  décision de la personne (ci-dessous), PR à ouvrir empilée sur #18, PAS
  fusionné.** Rien du chantier n'est fusionné. Cadrage validé le 2026-12-08 :
  `~/projets/registres/atelier-claude-cadrage-anglais-scope.md` (le détail y
  vit ; il deviendra `docs/scoping/english-and-scope.md`). Lots, dans l'ordre,
  une session chacun :
  - **Lot 1a — migration du code en anglais**, scindé en deux par
    l'orchestrateur :
    - **1a-1 — `tools/` et `hooks/`** (registre
      `atelier-claude-lot1a1-english-tools.md`) : fait, relu, portes vertes ;
      branche `lot1a1-english-tools-hooks`, PR #16, **non fusionné** ;
    - **1a-2 — `templates/` (gabarits), clés du manifeste en anglais (anciennes
      clés toujours lues), sortie d'`atelier-tests.py` et de la porte en
      anglais** (registre `atelier-claude-lot1a2-english-templates.md`) : fait,
      relu, portes vertes ; branche `lot1a2-english-templates`, PR empilée sur
      #16 à ouvrir, **non fusionné, bloqué sur la décision de la personne**
      (registre, section « Décision ouverte pour la personne ») : C0 de la passe
      hostile 1, les noms anglais de D2 déjà employés comme mode ou clé libre
      d'un manifeste ancien. Option 1 (recommandée) : noms anglais réservés,
      renommage à la migration (population mesurée : 0 sur 4 manifestes).
      Option 2 : détection d'époque (`commandes`/`portes` = lecture à l'ancienne
      en bloc, `commands`/`gates` = à la nouvelle, les deux = erreur), au prix
      d'un lot de correctif et d'une passe adverse ;
  - **Lot 1b — agents et commandes** (registre
    `atelier-claude-lot1b-english-prompts.md`) : fait et relu ; branche
    `lot1b-english-prompts`, PR empilée sur #17 à ouvrir, **non fusionné**.
    Renommage (`implementer`, `tester`, `hostile-reviewer`, `domain-expert`,
    `/atelier-batch`, `/atelier-gates`), prompts réécrits en anglais sans
    déplacer leur sens, règle « code en anglais par défaut », règle « parler à
    la personne dans sa langue » ;
  - **Lot 2 — `/atelier-scope`** (registre
    `atelier-claude-lot2-scope.md`) : fait, relu, branche `lot2-atelier-scope`,
    PR à ouvrir empilée sur #18, **non fusionné, BLOQUÉ sur une décision de la
    personne**. Livré : `commands/atelier-scope.md`,
    `docs/scoping/english-and-scope.md`, déclaration
    `.atelier/batches/<branche>.md`, vérification de cadrage à `pre-commit`
    (lue dans l'index, fichiers ordinaires, exemptions fix/refactor/listed avec
    motif ≥ 10 caractères). Deux passes adverses ont trouvé C3 toutes deux
    (la classe ne décline pas) : arrêt selon la règle. **À décider** : les
    heuristiques de branche principale de S11 (retrait du préfixe
    `<remote>/`, repli `main`/`master`) produisent K1/K2. Proposition
    (registre, « Clôture ») : valeur exacte de `tests.main_branch`,
    `/atelier-init` écrit la vraie branche principale, refus explicite si le
    manifeste est illisible ou non suivi ; puis une passe adverse sur ce delta.
  - Origine : sound-design-assistant amorcé sans cadrage (ni autres DAW ou
    sorties audio, ni interface de réglage discutés).

- **Restes du lot 1a-1** (ouverts, laissés par le lot, non fusionné ; registre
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
    reconnu), non fusionné ;
  - alias d'options : forme exacte seulement, pas de `--opt=valeur`
    (préexistant).

- **Restes du lot 1a-2** (ouverts, laissés par le lot, non fusionné ; registre
  `atelier-claude-lot1a2-english-templates.md`) :
  - préexistants, relevés par l'`implementer` : en forme à plat, un mode égal à
    une clé qui n'est pas un mode exécute la valeur de cette clé comme commande ;
    `tests` non objet → trace Python, exit 1 au lieu de 2 ; types non validés ;
    le compte de la sélection inclut les fichiers ignorés ;
  - le message de repli dit `tests.full` même quand le manifeste n'a que
    `complet` ;
  - nom du job CI « Portes de qualite » gardé en français : la config de
    protection de branche préparée le nomme, à renommer ensemble (décision de la
    personne) ;
  - F7 : la morsure du banc n'est vérifiée que pour `ROOT` (8 autres noms non
    vérifiés) ; les nouveaux bancs ne sont pas vérifiés par mutation ;
  - fichiers de cache, journal et verrou de la porte renommés `porte-*` →
    `gate-*` : un projet recopié perd son cache une fois.

- **Restes du lot 1b (anglais)** (ouverts, laissés par le lot, non fusionné ;
  registre `atelier-claude-lot1b-english-prompts.md`) :
  - dette K1 : les contrôles du scribe ne reconnaissent que des marqueurs
    français (`fusionn…`, `✅ **fait**`) et `~~` ; à élargir pour les fichiers
    de suivi dans une autre langue ;
  - `docs/analyse-economies-tests.md` garde les anciens noms (rapport daté) ;
  - les projets déjà amorcés gardent les anciens noms d'agents dans leur
    `CLAUDE.md` tant qu'on ne le recopie pas (`/atelier-init` le propose) ;
  - le plugin installé suit `main` : après fusion, les autres sessions doivent
    employer les nouveaux noms d'agents et de commandes ;
  - C3 préexistant (passe hostile G4) : un tester délégué à un agent
    `general-purpose` (cas réel : plugin non chargé dans la session, 4
    délégations observées) échappe au refus du balayage de mutations, car
    `hooks/bash_guard.py` ne lit que `agent_type` ; correctif possible, à
    trancher par la personne : refuser le balayage à tout sous-agent dans un
    dépôt atelier (les portes qui appellent mutmut depuis un script restent
    permises) ;
  - plugin atelier non chargé dans la session du compte claude-agartha (agents
    et skill absents) : les lots de la nuit du 2026-12-08 ont délégué à
    `general-purpose` en lui faisant lire `agents/<nom>.md`.

- **Restes du lot 2 (cadrage)** (ouverts, laissés par le lot, non fusionné ;
  registre `atelier-claude-lot2-scope.md`) :
  - K1 (C3) : préfixe `<remote>/` retiré même si `refs/heads/<valeur>` existe
    (la vraie branche principale est refusée, des branches tierces exemptées) ;
  - K2 (C5) : repli `main`/`master` quand la branche configurée n'est pas
    locale, même si elle existe en suivi distant (contournement par le nom) ;
  - K3 (C3/C5) : manifeste retiré de l'index → l'arbre décide, `main_branch`
    modifiable sans trace durable ;
  - K4 (C3) : manifeste d'index lien symbolique ou JSON invalide → défaut
    `main` sans consulter l'arbre (refus à tort, message faux) ;
  - K5 (C5) : `git commit -a` avec déclaration supprimée de l'arbre : le conseil
    `git add` indexe la suppression ;
  - K6 (C4) : JSON très imbriqué dans le manifeste d'index → `RecursionError`,
    exit 2 au lieu du défaut `main` promis par S12 ;
  - H5 : fusions, `cherry-pick`, `revert` n'appellent pas `pre-commit` ; dit
    dans la prose, la relecture de la PR vérifie la déclaration ;
  - `/atelier-init` n'écrit pas la vraie branche principale dans le manifeste
    (cause de H1) ;
  - les autres branches ouvertes de ce dépôt ont désormais besoin d'une
    déclaration (`.atelier/batches/<branche>.md`) pour commiter ;
  - hors lot : relecture automatique par `domain-expert`, porte de cadrage en
    CI.

## À faire

- **Manifestes : `--durations`** dans la commande de test, pour que les durées
  (R3, livrées par le lot 1a) rendent quelque chose. Ce dépôt est couvert (lot
  Finitions, PR #13) ; restent les manifestes `.claude/project.json`
  (`tests.full` (ex-`tests.complet`), `tests.delta`) des autres dépôts.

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
  - journaux `spot-mutant.<pid>.log` jamais purgés (`<git-dir>/atelier/`) ;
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
  `~/projets/registres/atelier-claude-lot2-garde.md`). Lot fusionné
  (PR #11, merge 2d200f4, 2026-11-06).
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
- **Restes du lot Faux verts** (lot fusionné, PR #12 ; ouverts, laissés par le lot ; registre
  `~/projets/registres/atelier-claude-lot3-faux-verts.md`) :
  - résidu accepté par la personne (2026-11-07) : PA1-1 (SIGINT absorbé par
    bash pendant un `$(...)` du démarrage de `atelier-gate.sh`, 73/27 947 sous
    6 fils, 0/3 224 à un fil) et PA1-2 (1/~72 000) : la porte va au bout,
    verdict vrai, interruption perdue ; piste `read < <(...)` + `wait $!`
    écartée ;
  - `Fatal Python error` dans le lecteur de la porte : non observé (1 500
    essais), non toléré par le banc ;
  - PA1-4 : une zone de `risk-triage.py` ne s'allume que sur des lignes de
    code ajoutées (`hooks/hooks.json`, lignes retirées, fichier supprimé →
    niveau 0). À trancher avec « Triage — faux positifs » ;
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
- **Restes du lot Finitions** (lot fusionné, PR #13 ; ouverts, laissés par le lot ; registre
  `~/projets/registres/atelier-claude-lot4-finitions.md`) :
  - `pre-push` : le hook se bloque sur `read` si un lanceur manuel garde ouvert
    un tube sur l'entrée standard (git, lui, la ferme) ; non mesuré ;
  - les projets déjà amorcés gardent l'ancien hook et l'ancien gabarit CI tant
    qu'on ne les recopie pas ;
  - contrôle 1 du scribe : « non fusionné dans `main` » crie à tort, le motif
    ne connaît pas la négation ;
  - contrôle 2 : bloc marqué `sh` mais `$'\t'` est un bashisme ; aucun mutant
    fin joué dessus ;
  - `commands/atelier-init.md` ne parle de `--durations` que pour `full` (ex-`complet`)
    (pas pour `delta`) ;
  - bancs K2 sautés si `gawk` manque, alors que les commandes appellent `awk` ;
    doublon C6 `test_hook_du_depot_identique_au_gabarit` ;
  - R2 : `enable-cache: false` sur `setup-uv` lu dans la source de l'action,
    non joué sur un runner.
- **Triage — faux positifs** (justification : moins coûteux). Sur le lot 0, une
  zone de risque touchée par du seul format/lint est montée au niveau 2
  (2 passes adverses opus xhigh), abaissé à 1 par la personne. Piste :
  `risk-triage.py` ignore les lignes dont seul le formatage change (ou les
  compare à leur forme normalisée). Aussi : le mot `unsafe` dans une regex de
  `tools/mutant-dossier.py` (`DEF_FN`) déclenche le signal `memory` (faux
  positif lexical). Contre-exemple utile au calibrage : sur le lot 1a, le
  niveau 2 prédit était juste (la passe adverse 1 a trouvé un C0).
  Voir aussi PA1-4 dans « Restes du lot Faux verts » (zone non allumée sur
  lignes retirées ou non-code), même fonction.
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
  n'ont pas décliné sur 3 relectures (C3 → C3 → C3). À réévaluer si un nouveau
  lot y rouvre des refus à tort : choisir alors entre simplifier (refuser
  moins, assumer le garde-fou de dissuasion) et continuer d'étendre.

## Bloqué
