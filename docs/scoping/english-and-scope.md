# Cadrage — atelier-claude : code en anglais, cadrage obligatoire (validé le 2026-12-08)

Status: validated

Démarré le 2026-12-08. Source : entrée « Code en anglais, et cadrage
obligatoire » de `RESTE_A_FAIRE.md`. Devient `docs/scoping/english-and-scope.md`
du dépôt une fois validé (le premier document au format qu'il institue).

## Décisions prises

### Tour 1 (2026-12-08)
- **Langue du code** : anglais par défaut pour tout code neuf de tout projet de
  l'atelier (identifiants, noms de fichiers, commentaires, docstrings, tests,
  messages de commit). **atelier-claude migre aussi son propre code** en
  anglais (lot dédié).
- **Cadrage** : nouvelle commande dédiée, **pensée en anglais** (nom, fichiers).
- **Contrainte** : **bloquante**, pas seulement écrite.
- **Seuil** : cadrage exigé pour tout nouveau projet et toute nouvelle fonction
  visible ou tout changement de portée qui n'est pas déjà un lot cadré.
  Dispensés : correctif, refactoring, reste déjà listé au suivi.

### Tour 2 (2026-12-08)
- **Prompts** (agents, commandes, skill, gabarit CLAUDE) : **dans la langue de
  l'utilisateur** — aujourd'hui le français ; ils ne passent pas en anglais.
  Les noms (fichiers, agents, commandes) passent en anglais.
- **Mécanisme bloquant** : porte `pre-commit` + déclaration. Sur une branche
  autre que la principale, le commit exige soit un cadrage validé
  (`docs/scoping/<feature>.md`, ligne `Status: validated`), soit une exemption
  déclarée et motivée (fix / refactor / reste listé) dans un fichier du lot,
  visible en relecture.
- **Nommage** : commande `/atelier-scope` ; document projet `docs/SCOPE.md` ;
  documents de fonction `docs/scoping/<feature>.md`. Contenu rédigé dans la
  langue de l'utilisateur.
- **Ordre** : lot 1 migration en anglais, lot 2 `/atelier-scope` + porte.
  Une session par lot.

### Tour 3 (2026-12-08)
- **Langue des prompts** : les prompts (agents, commandes, skill, gabarit
  CLAUDE) sont **réécrits en anglais**, en une seule version. Ce qui s'adresse
  à la personne (questions, comptes rendus, suivi, registres, cadrages) est
  **dans la langue qu'elle utilise pour communiquer**. Pas de clé de manifeste
  pour ça : c'est la langue de la conversation. Un sous-agent ne voit pas la
  conversation, donc l'orchestrateur lui transmet cette langue dans sa consigne.
  Les documents de suivi existants gardent la langue dans laquelle ils sont
  écrits.
- **Noms validés** : agents `implementer`, `tester`, `qa-runner`,
  `hostile-reviewer`, `domain-expert`, `scribe` ; commandes `/atelier-init`,
  `/atelier-batch` (ex-chantier), `/atelier-gates` (ex-portes),
  `/atelier-scope` ; skill `atelier`.
- **Manifeste** : clés en anglais, **avec lecture des anciennes clés** ;
  `/atelier-init` propose la migration aux projets déjà amorcés.
- **Découpage** : 1a code (outils, hooks, gabarits, tests, manifeste) ; 1b
  agents et commandes (renommage, prompts réécrits en anglais, règle de langue).
- **Vocabulaire** : « cadrage » / `scope` = l'échange avec la personne ; ce
  que l'orchestrateur écrit pour un agent = la « consigne » / `brief`.

## Plan de lots

**Lot 1a — migration du code** puis **lot 1b — agents, commandes, prompts**
(une session chacun, niveau de triage à lire) :
- renommer fichiers et identifiants de `outils/`, `hooks/`, `modeles/*.py|sh`,
  `tests/` ; liens `.githooks/` ; clés du manifeste si elles sont en français
  (`commandes`, `tests.complet`…) — **avec lecture de l'ancien nom** pour les
  projets déjà amorcés, ou migration documentée dans `/atelier-init` ;
- renommer agents et commandes, mettre à jour toutes les références ;
- (1b) prompts réécrits en anglais **sans déplacer leur sens** (relecture
  dédiée : comparer règle par règle) ; règle « code en anglais » dans
  `implementer`, `tester`, gabarit `CLAUDE-atelier.md`, skill `atelier` ;
  règle « parler à la personne dans sa langue » ;
- conserver les noms français des documents de suivi (`RESTE_A_FAIRE.md`,
  `DOMAINE.md`) : ce sont des documents pour la personne.

**Lot 2 — `/atelier-scope` et porte bloquante** :
- commande `/atelier-scope` : tours de questions menés par l'orchestrateur (un
  sous-agent ne peut pas interroger la personne), brouillon daté dans le
  registre, section « ce que ça implique » (coût, limites, alternatives),
  validation explicite, puis `docs/SCOPE.md` ou `docs/scoping/<feature>.md` ;
  `domain-expert` relit pour les contraintes ;
- `/atelier-init` et `/atelier-batch` refusent d'avancer sans cadrage validé ou
  exemption ;
- vérification dans `atelier-gate.sh` (pre-commit), avec bancs (refus sans
  marqueur, passe avec cadrage validé, passe avec exemption motivée, refus
  d'une exemption sans motif, branche principale non concernée).

## Ce que ça implique (franchise)
- **Le lot 1 est gros et risqué** : renommer les gabarits casse d'abord les
  portes de ce dépôt (liens `.githooks/`), et chaque projet déjà amorcé garde
  les anciens noms tant qu'on ne le recopie pas. Il faudra peut-être le
  découper (1a code/outils, 1b agents/commandes).
- **Le plugin installé** suit `main` : renommer des agents ou des commandes
  change ce que tapent les autres sessions dès le `git pull`.
- **La porte ne lit pas l'intention** : une exemption déclarée à tort passe.
  Elle reste visible, ce qui la rend relisible, sans la rendre impossible.
- Les projets déjà amorcés (dont sound-design-assistant, cadré à la main) ne
  sont pas couverts par la porte tant que leur gabarit n'est pas recopié.

## Questions ouvertes
Aucune. Validé par la personne le 2026-12-08.
