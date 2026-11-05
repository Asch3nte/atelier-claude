# Reste à faire — atelier-claude

> Mis à jour le 2026-11-05
>
> Convention : ce fichier ne porte **que l'ouvert**. Une entrée terminée,
> **validée et fusionnée** part dans `RESTE_A_FAIRE.archive.md`, par ajout en
> fin de fichier (`cat >>`), rayée `~~texte~~ ✅ **fait** (AAAA-MM-JJ)` — et
> sort d'ici dans le même geste. L'archive ne se relit pas par défaut.
> Une entrée ne doit jamais décrire un état faux. Vérifier dans le code
> avant d'écrire ici — ce fichier peut être périmé.

## En cours

- **Lot 1b — porte en un appel (`atelier-gate.sh --verdict`, R1) + empreinte
  d'arbre pour pre-commit (R5)** (branche `lot1b-verdict`). État : **PR #9
  ouverte, en attente de fusion** (commit `f14a843`, poussé ; portes pre-commit
  et pre-push vertes, 680 réussis) — reste ici jusqu'à la fusion. Code et bancs
  écrits ; relecture
  normale + 3 passes adverses (budget 3 tenu ; classes max C2 → C3 → C3 ;
  clôture sans 4e passe décidée par la personne) ; clé de manifeste facultative
  `empreinte_sans_index` ajoutée (arbitrage A9 de la personne). Registre :
  `~/projets/registres/atelier-claude-lot1b.md`. Restes ouverts : voir
  « Restes du lot 1b » ci-dessous.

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

- **Lot 1 (reste) — suites de tests.** 1a est fusionné, 1b : PR #9 ouverte, en attente de fusion.
  Reste : **R6**, puis **R7** (nextest + suite doc-tests ; lecteur nextest
  absent). Amorçage de `~/projets/sophia` (manifeste cible) : n'attend plus
  rien. Leviers R6, R7 décrits ci-dessous.

- **Lot 2 — corrections de `hooks/garde_bash.py`** (relecture PR #4, 2026-11-04,
  aucun bloquant) :
  1. `tail -f` / `inotifywait` refusés même cités dans une chaîne (l. 34) ;
     idem pour la boucle d'attente (l. 32) ;
  2. branche `\[\s+-[ef]` morte (`\b` devant `[`, l. 32) — confirmé :
     `while [ -f x ]; do sleep 5; done` passe effectivement ;
  3. règle « suite nue » trop large (`pytest -k foo` refusé) et contournable
     (tout `|` ou `>` la lève) (l. 75-82) ; `uv run pytest` nu passe (alors que
     c'est la commande de test du manifeste de ce dépôt), idem `poetry run
     pytest`, `npx jest` ;
  4. corps de heredoc ignoré même quand il est exécuté (`bash <<EOF`) (l. 49-55) ;
  5. `sleep` vu seulement en début de ligne ; `1h`, `30s`, `&& sleep` passent (l. 33) ;
  6. portée : tous les sous-agents de toutes les sessions, pas seulement
     `atelier:*` (l. 95) ;
  7. `endswith("testeur")` et dépendance silencieuse à `agent_type` / `agent_id` (l. 68, 95) ;
  8. `.githooks/atelier-tests.py` cherché dans le cwd, pas à la racine du dépôt (l. 75) ;
  9. prose contradictoire sur qui lance suite complète et mutations
     (atelier-chantier.md:142 vs « portes : qa-runner, toujours » ;
     testeur.md:47 ; qa-runner.md:104-108) — un sous-agent ne peut pas lancer
     en arrière-plan.
  Et la prose doit dire « garde-fou de dissuasion », pas « tenu mécaniquement ».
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
  - R6 mutant ponctuel par script ; R9 bancs paramétrés / de propriété ; R10 préambule allégé ;
    R7 `cargo-nextest` ; R8 effort réduit du testeur (A/B d'abord).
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
