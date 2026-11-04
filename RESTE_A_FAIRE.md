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

- **Lot 0 — mise aux portes** (branche `amorcage-atelier`). Le dépôt vient
  d'être amorcé ; ses propres portes ne passent pas encore :
  - `ruff format` : 6 fichiers à reformater (commit dédié, sans changement de fond) ;
  - `ruff check` : 52 constats sur le code existant (30 × UP031 formatage `%`,
    6 × PLW1510, 4 × SIM115, 3 × BLE001, 3 × S110, …) — certains sont
    volontaires (hooks qui avalent toute exception : invariant « un hook ne
    plante jamais ») et se marquent `noqa` avec raison plutôt que corrigés ;
  - aucun test : écrire des tests de caractérisation de `atelier-tests.py`,
    `atelier-gate.sh`, `hooks/*.py` et `outils/*.py` **avant** toute
    modification de fond.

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
  2. branche `\[\s+-[ef]` morte (`\b` devant `[`, l. 32) ;
  3. règle « suite nue » trop large (`pytest -k foo` refusé) et contournable
     (tout `|` ou `>` la lève) (l. 75-82) ;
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
