# Reste à faire — atelier-claude

> Mis à jour le 2026-11-04
>
> Convention : ce fichier ne porte **que l'ouvert**. Une entrée terminée,
> **validée et fusionnée** part dans `RESTE_A_FAIRE.archive.md`, par ajout en
> fin de fichier (`cat >>`), rayée `~~texte~~ ✅ **fait** (AAAA-MM-JJ)` — et
> sort d'ici dans le même geste. L'archive ne se relit pas par défaut.
> Une entrée ne doit jamais décrire un état faux. Vérifier dans le code
> avant d'écrire ici — ce fichier peut être périmé.

## En cours

- [ ] **Lot 0 — mise aux portes** (branche `amorcage-atelier`) — **fait dans
  l'arbre, NON commité, NON poussé, NON fusionné**. Format fait (`ruff format
  --check` vert), lint à 0 constat (3 `noqa` BLE001/S110 dans les hooks, pour
  l'invariant « un hook ne plante jamais »), 212 tests de caractérisation
  écrits et verts à la porte pre-commit. **Reste : commit, push (porte
  pre-push), PR, merge** ; archiver alors cette entrée. Défauts révélés :
  voir « Lot 4 ». Registre : `~/projets/registres/atelier-claude-lot0.md`.

## À faire

- **Lot 1 — plusieurs suites de tests par projet.** `atelier-tests.py` n'accepte
  qu'une `sortie` et un gabarit `delta` : impossible pour un projet Python + Rust
  (Sophia). Forme cible : `tests.suites.<nom>` avec `sortie`, `complet`, `delta`,
  `unites`, `tout_si` par suite ; une ligne de verdict par suite ; plusieurs
  suites possibles dans un même langage. **Rétrocompatible** avec les manifestes
  à suite unique. À concevoir avec les leviers R1, R3, R5, R6, R7 ci-dessous.
  Manifeste cible : `~/projets/sophia` (non encore amorcé, en attente de ce lot).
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
- **Triage — faux positifs** (justification : moins coûteux). Sur le lot 0, une
  zone de risque touchée par du seul format/lint est montée au niveau 2
  (2 passes adverses opus xhigh), abaissé à 1 par la personne. Piste :
  `triage-risque.py` ignore les lignes dont seul le formatage change (ou les
  compare à leur forme normalisée). Aussi : le mot `unsafe` dans une regex de
  `outils/dossier-mutants.py` (l. 34) déclenche le signal `memoire` (faux
  positif lexical).
- **Lot 3 — économies de jetons**, selon `docs/analyse-economies-tests.md`
  (mesure sur une seule session, 2026-10-02/03, lot Python sans Rust), par
  ordre gain/effort :
  - R4 le testeur écrit sa section du registre ;
  - R1 une porte en un seul appel, verdict unique (qa-runner : −60 à 75 %) ;
  - R3 durées des bancs dans le verdict + lecteur `unittest` ;
  - R2 fiche contrat/montage générée par script (−15 à 25 % du testeur) ;
  - R6 mutant ponctuel par script ; R5 porte verte non relancée sur arbre
    identique ; R9 bancs paramétrés / de propriété ; R10 préambule allégé ;
    R7 `cargo-nextest` ; R8 effort réduit du testeur (A/B d'abord).
- **Incohérence** : `commands/atelier-chantier.md` (étape 3) donne `opus` comme
  défaut du testeur ; `SKILL.md` et `agents/testeur.md` disent `sonnet`.
- **Gabarit CI** : `modeles/github-workflows/ci.yml` n'installe pas `uv` pour
  les projets Python qui l'utilisent (ajouté à la main dans la CI de ce dépôt).

## Bloqué
