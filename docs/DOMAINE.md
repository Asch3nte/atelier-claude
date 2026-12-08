# Domaine — atelier-claude

Ce document porte la connaissance métier du projet : ce qu'il faut savoir pour
prendre une décision de conception correcte, et **pourquoi**.

C'est la matière de l'agent `expert-domaine`. La convention complète et les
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

## Pièges connus

- **Deux clones divergents** (constaté 2026-11-04) : le plugin installé portait
  une PR non mergée depuis 5 semaines pendant que le clone de développement
  restait sur une branche déjà fusionnée. Règle : on développe dans
  `~/projets/atelier-claude`, le plugin installé ne fait que suivre `main`.
