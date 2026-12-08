# Domaine — atelier-claude

Ce document porte la connaissance métier du projet : ce qu'il faut savoir pour
prendre une décision de conception correcte, et **pourquoi**.

C'est la matière de l'agent `domain-expert`. La convention complète et les
mesures de coût vivent dans `skills/atelier/SKILL.md` ; ce document ne les
recopie pas.

## Statut des affirmations

Chaque fait porte l'un de ces trois statuts, jamais mélangés :

- **Mesuré** — vérifié sur le système réel, avec la date et la méthode.
- **Documenté** — affirmé par une source citée, non vérifié ici.
- **Supposé** — déduit, plausible, non établi.

## Invariants

| Invariant | Statut | Origine |
|---|---|---|
| Les scripts de `templates/`, `hooks/` et `tools/` n'utilisent que la bibliothèque standard | Documenté | Ils sont copiés dans des projets (Rust, Node, Flutter…) qui n'ont ni Python de projet ni dépendances : un `import` tiers casse les portes de tous les projets |
| Un manifeste existant reste valide | Documenté | Chaque projet (onkyo-console, top-top-vengeance, vege-garden-manager, sophia…) porte une copie figée des scripts et un manifeste ; une rupture de format les casse tous à la copie suivante |
| Une porte qui référence une commande absente échoue (exit 2) | Documenté | Une porte qui passe en silence est pire qu'une porte absente : elle donne une fausse assurance |
| Un hook ne plante jamais de façon bloquante | Mesuré (2026-11-04, relecture PR #4 : 8 entrées malformées) | Un hook PreToolUse qui plante ou refuse à tort bloque le travail de tous les agents de toutes les sessions |
| `atelier-tests.py` ne déverse pas la sortie brute hors CI | Mesuré (SKILL.md, « Les tests ») | Le coût en jetons dépend de ce qui remonte, pas du nombre de tests |

## Contraintes externes

- **Hooks Claude Code** : un hook `PreToolUse` reçoit un JSON sur stdin ; les
  champs `agent_type` et `agent_id` dépendent de la version de Claude Code
  (Supposé : à vérifier sur la version utilisée, cf. relecture PR #4 point 7).
- **Rétention des transcriptions** : Claude Code purge les sessions au-delà de
  `cleanupPeriodDays` (30 jours par défaut). Mesuré 2026-11-04 : les sessions de
  septembre d'onkyo-console avaient disparu, ce qui limite toute mesure de coût
  rétrospective.

## Suivi par fragments (lot A de l'audit du workflow)

Hypothèses de conception de `templates/atelier-tracking.py` et du contrôle de
fragments de la porte, **toutes Supposées** tant qu'aucune mesure ne les établit :

- **« Fusionné » = le chemin du fragment existe dans l'arbre de la branche
  principale** (`git cat-file -e <main>:.atelier/batches/<nom>.md`). Supposé :
  résiste au squash et au rebase, puisqu'il ne dépend pas de l'ascendance.
- **`merge=union` sur `RESTE_A_FAIRE.archive.md` concatène les ajouts de deux
  lots concurrents** au lieu d'un conflit. Documenté (gitattributes(5)), non
  mesuré ici ; d'où le repère `<!-- atelier-fragment: <nom> <blob> <date> -->`
  et le refus des doublons par `check`. Ouvert : l'interface GitHub (merge,
  « Update branch ») applique-t-elle les pilotes de fusion de `.gitattributes` ?
- **Une branche qui reprend le nom d'un lot fusionné** hérite de son fragment
  (même blob) : faille préexistante du contrôle de cadrage, Supposée ; la porte
  la refuse au 1er commit.
- **La branche principale locale est à jour** quand le lot démarre : le
  « fusionné » se lit sur `refs/heads/<main>` (à défaut `origin/<main>`) ; une
  branche locale en retard laisse passer des fragments fusionnés depuis. Supposé.
- **La CI ne contrôle pas « fusionné non consolidé »** : sur le commit de fusion
  d'une PR, tout fragment fusionné après le départ de la branche serait signalé
  alors que la branche ne l'a jamais porté (reproduit sur dépôt jetable, passe
  adverse 1). Seule la porte locale l'impose (1er commit du lot) ; `--no-verify`
  se voit en revue ; l'effet d'un oubli : le lot suivant consolide. La CI
  vérifie l'archive (ajout seul, octets des blobs commités, doublons) contre la
  base réelle de la PR (`--base <sha de base de l'évènement>`, récupéré par fetch).
- **Limite connue : un doublon ou une réécriture arrivés sur main même** (fusion
  locale, ou fusion GitHub sur une CI de PR périmée) ne sont vus par aucun
  contrôle : sur main la base de `check` est HEAD. Accepté ; seule une CI de PR
  rejouée avant la fusion les arrête.
- **Un fragment fusionné dont la copie diffère de main** est consolidé d'après
  la version de main et la copie est SUPPRIMÉE : lien, ou fichier dont le
  contenu est commité dans HEAD (récupérable par git). Une copie qui diffère
  aussi de HEAD (édition non commitée) est refusée (exit 2, rien d'écrit) :
  « commit or restore it ». Seul un contrôle de nom refuse : un caractère de
  contrôle (Cc) ; un nom avec espace insécable, Cf ou U+2028 est consolidable
  (le repère admet tout sauf un saut de ligne). Les « restes déjà présents »
  d'une relance se reconnaissent par lignes entières identiques, jamais par
  sous-chaîne ; les commandes imprimées par l'outil et la porte valent depuis
  un sous-dossier (préfixe `cd <racine> &&`). Un
  octet non UTF-8 dans l'archive ou le fichier actif ne bloque rien (lu en
  `surrogateescape`, réécrit à l'identique).

## Pièges connus

- **Deux clones divergents** (constaté 2026-11-04) : le plugin installé portait
  une PR non mergée depuis 5 semaines pendant que le clone de développement
  restait sur une branche déjà fusionnée. Règle : on développe dans
  `~/projets/atelier-claude`, le plugin installé ne fait que suivre `main`.
