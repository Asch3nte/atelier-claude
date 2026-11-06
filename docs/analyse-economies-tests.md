# Economies de jetons sur les tests de l'atelier : diagnostic et leviers

Analyse faite le 2026-11-04, en lecture seule, sur le plugin installé (branche
`testeur-quasi-gratuit`, PR #4, installée le 2026-09-27) et sur les
transcriptions d'onkyo-console. Scripts de mesure :
`/tmp/claude-1000/-home-aschnt/5a5c2b50-01ef-46a2-b947-335cdebc3b78/scratchpad/mesure.py`
et `.../scratchpad/principal.py`.

## 0. En bref

- **Les optimisations déjà en place ont fonctionné.** Un mandat de testeur est
  passé de 77 tours et 3,8 $ en septembre à **16 tours et environ 0,6 $** en
  octobre. Aucune attente, aucune relance, aucune suite complète lancée par un
  sous-agent. L'orchestrateur ne lance plus aucun test lui-même.
- **Sur la seule session mesurable postérieure au 22 septembre, les tests ne
  sont plus le premier poste.** Testeur et qa-runner font environ 28 % du coût
  des sous-agents et environ 13 % de la session. L'implémenteur (39 %) et la
  relecture (27 %) passent devant. L'impression que les tests coûtent le plus
  vient des mesures de septembre, et ces transcriptions ont été purgées.
- **Le coût restant d'un testeur se répartit en quatre parts.** Environ 40 %
  vient de ce qu'il écrit et de son raisonnement. Environ 20 % vient de la
  lecture de l'implémentation et du montage des bancs. Environ 15–18 % vient du
  préambule fixe (un peu plus de 15k jetons relus à chaque tour). Le reste vient
  des tours passés à accélérer des bancs lents. Les sorties de tests sont
  devenues négligeables (environ 1,2k jetons par mandat).
- **Quatre leviers neufs valent d'être faits** :
  1. une porte qui s'exécute en un seul appel et rend un verdict (le qa-runner
     passe de 9–18 tours à 2–3) ;
  2. une fiche de contrat et de montage générée par script, qui remplace la
     lecture de l'implémentation ;
  3. le temps des bancs remonté dans le verdict ;
  4. le testeur qui écrit lui-même sa section du registre, pour que
     l'orchestrateur ne la recopie plus à 0,15 $ le tour.
  Les autres pistes demandées sont soit faibles, soit rejetées avec leurs
  raisons (section 3).

## 1. Matériau, et ce qu'il permet de dire

| Source | Contenu | Date |
|---|---|---|
| `claude-aschnt/.../onkyo-console/e28bba98…jsonl` + 17 sous-agents | lot « Zone 2 », sous-lot A : script Python `outils/audit/mesure-zone-2.py` et ses bancs `unittest` | 2–3 et 7 oct. 2026 |
| `claude-agartha/.../onkyo-console/536f81b7…jsonl` | session de 14 tours, sans sous-agent | 27 oct. |
| `144b84fa…jsonl` | vide (aucun tour) | 27 oct. |

Limites, à garder en tête pour chaque chiffre qui suit :

- **L'échantillon est petit** : 3 mandats de testeur, 3 passages de qa-runner,
  une seule session. Les transcriptions de septembre, sur lesquelles reposent
  les mesures de `SKILL.md`, n'existent plus. La purge automatique de Claude
  Code (30 jours par défaut, réglage `cleanupPeriodDays`) les a très
  probablement emportées.
- **La session est postérieure au 22 septembre et elle utilisait toutes les
  optimisations.** Le plugin a été installé le 27 septembre : `garde_bash.py`,
  delta, verdict résumé, testeur en `sonnet`, règles de relance et d'attente.
- **Le lot est en Python** (`outils/audit`, `unittest`), pas en Rust. Les
  postes coûteux de septembre ne sont donc pas exercés ici : tri de mutants
  `cargo-mutants`, passes d'isolement, bancs concurrents. Ce qui suit vaut
  mesure pour Python, et extrapolation pour Rust.
- **Le champ `usage.output_tokens` des transcriptions est tronqué.** Il garde la
  valeur du début du flux : 178 jetons « écrits » par un testeur qui a écrit
  un fichier de bancs entier. Le raisonnement (*thinking*) est masqué. La
  sortie a donc été recalée sur l'entrée `cost-state` de la session principale
  (Sonnet : 80 066 jetons de sortie et 21 412 de raisonnement ; Haiku : 13 386
  et 6 393). Elle a été répartie au prorata du texte visible produit par chaque
  agent. Tous les montants sont calculés au tarif API public, et ce sont des
  **estimations**.

## 2. Diagnostic chiffré

### 2.1 Vue d'ensemble de la session (sous-agents, côté entrée)

| Type | Mandats | Tours | Coût entrée + cache | Part |
|---|---|---|---|---|
| implementeur | 4 | 45 | 2,20 $ | 39 % |
| code-reviewer (opus) | 2 | 19 | 1,55 $ | 27 % |
| **testeur** (sonnet) | 3 | 37 | **1,03 $** | 18 % |
| scribe | 3 | 17 | 0,42 $ | 7 % |
| expert-domaine | 1 | 6 | 0,35 $ | 6 % |
| **qa-runner** (haiku) | 3 | 37 | **0,13 $** | 2 % |

Il faut ajouter la sortie, mal comptée par `usage`. Une fois recalée, elle
porte le testeur à **environ 1,7 $ pour 3 mandats (≈ 0,57 $ l'un)** et le
qa-runner à **environ 0,23 $ (≈ 0,08 $ le passage)**. L'orchestrateur coûte
environ 8,75 $ (62 tours en opus, 125k de contexte en moyenne, 172k au
maximum). **Les tests (testeur + qa-runner) pèsent environ 1,9 $ sur environ
15 $**.

### 2.2 Le testeur, mandat par mandat

| Mandat | Tours | Contexte 1er → dernier tour | Écriture de cache | Lecture de cache | Coût entrée | Texte visible écrit | Résultats d'outils |
|---|---|---|---|---|---|---|---|
| Bancs du script (T1) | 16 | 15k → 75k | 74,6k | 826k | 0,53 $ | 34k car. | 69k car. |
| Bancs des correctifs R1-R8 (T2) | 16 | 15k → 55k | 52,6k | 626k | 0,39 $ | 23k car. | 50k car. |
| Bancs règle tout connu (T3) | 5 | 15k → 27k | 24,4k | 81k | 0,12 $ | 6k car. | 19k car. |

Ce qui se lit dans ces chiffres :

- **Aucune expiration de cache.** Pas une pause de plus de 4,5 minutes entre
  deux tours, et l'écriture de cache est égale à la taille finale du contexte.
  La règle « un agent n'attend pas » est tenue.
- **Sur des mandats courts, l'écriture de cache pèse plus que sa relecture.**
  Pour T1, l'écriture coûte 0,28 $ et la relecture 0,25 $. Ce qui compte est
  donc **la taille de ce qui entre dans le contexte**, plus que le nombre de
  tours. C'est l'inverse du régime de septembre, où 77 tours faisaient de la
  relecture le poste principal.
- **Décomposition de T1** (relectures estimées comme taille × tours
  restants) :

  | Part | Jetons | Ce que c'est |
  |---|---|---|
  | Préambule | ≈ 15k, ≈ 29 % des relectures | système, outils, `testeur.md` (≈ 3,5k), CLAUDE.md global et projet + mémoire (≈ 3k), instructions MCP Claude Docs (≈ 0,6k), consigne (≈ 1k) |
  | Lectures | ≈ 20k, ≈ 30 % des relectures, entrées aux tours 2 à 6 | registre 5,4k car. ; **implémentation 35k car.**, dont `sed -n 300,894p mesure-zone-2.py` à lui seul 22,7k car. ; **montage des bancs voisins ≈ 25k car.** (`FauxAmpli`, `test_mesure_entree_mode.py`) |
  | Sortie et raisonnement | ≈ 40 % du coût total | le fichier de bancs écrit par heredoc, des scripts de remplacement ; le raisonnement fait plus de la moitié des jetons de sortie (80k jetons de sortie Sonnet pour ≈ 112k caractères visibles) |
  | Résultats de tests | ≈ 5k car. par mandat, ≈ 1,2k jetons | négligeables : déjà filtrés par `grep` |

- **Des lectures se répètent d'un agent à l'autre.** `class FauxAmpli -A45` est
  lu par T1 et par T2. `test_mesure_zone_2.py:1-140` est lu par T2 et par T3.
  Les zones de `mesure-zone-2.py` sont lues par les trois. On estime
  ≈ 15k caractères relus en double sur le lot.
- **Des tours servent à accélérer les bancs.** Le premier passage de T1 met
  **107 s pour 38 bancs**, juste sous le délai de 120 s de l'outil Bash. T1
  passe alors 5 de ses 16 tours (8 à 13, à 70–75k de contexte) à rogner des
  temporisations et des boucles : 107 s, puis 20 s, puis 14,7 s, puis 12,2 s.
  Cela fait environ 25 % de ses tours, ≈ 0,15–0,2 $ avec la sortie.
- **Un tour, un appel** dans 15 cas sur 16. Les lectures, elles, sont déjà
  groupées en commandes `sed` multiples. Le regroupement ne laisse plus grand
  chose à gagner.
- **Les testeurs ne passent pas par `atelier-tests.py`.** Le delta répond
  `RIEN A LANCER — sans tests declares : outils/`, parce que le manifeste
  porte `"outils/": null`. L'orchestrateur demande donc `python3 -m unittest`
  en clair. `garde_bash.py` ne s'est jamais déclenché : une commande filtrée
  par `|` lui échappe, ce qui est voulu.

### 2.3 Le qa-runner

| Passage | Tours | Contexte | Coût entrée | Appels |
|---|---|---|---|---|
| Porte pre-commit, sous-lot A | 9 | 11k → 16k | 0,03 $ | 1 `Read` du manifeste, 7 `Bash` |
| Porte après correctifs | 10 | 11k → 18k | 0,04 $ | idem, plus 1 test isolé |
| Porte + mutant manuel | 18 | 11k → 23k | 0,06 $ | 7 étapes, puis 9 tours pour **un** mutant (copie, grep, `sed -i`, deux lancements, `rm`) |

- **Une étape de la porte par tour, sur 100 % des tours.** Le qa-runner
  n'appelle pas `atelier-gate.sh`. Il relit `project.json` (3,5k car.), puis
  lance `prettier`, `fmt`, `tsc`, `clippy`, `atelier-tests delta`,
  `test:outils` et `npm test`, un tour chacun.
- **Le temps de mur de la porte : environ 2,5 min, dont 110 s pour la suite
  Python entière** (`test:outils` : 272 bancs `outils/mutation` en 45 s, puis
  136 bancs `outils/audit` en 63 s). Le lot ne touchait pas `outils/mutation`.
  Le delta cargo, lui, a duré 0,04 s (« rien à lancer »).
- **Le mutant manuel est la forme la plus chère au bit utile** : 9 tours pour
  une ligne de verdict (« 27 bancs rouges »).

### 2.4 L'orchestrateur, côté tests

- **Aucun test ni aucune porte lancés par lui-même.** La règle est tenue.
- **Ce que lui coûte une délégation.** Son tour coûte 0,14 $ en moyenne. Une
  délégation demande au moins un tour de lancement, un tour de lecture, et
  souvent un `cat >> registre` qui **recopie le rapport** de l'agent dans le
  registre (4 fois dans la session). Cela fait **≈ 0,3–0,4 $ par délégation,
  soit 4 à 8 fois le coût d'un passage de qa-runner** (0,05–0,08 $).

### 2.5 Le cache entre agents

Au premier tour, le préfixe partagé entre deux agents n'est que de
**2 883 jetons** (le seul `cache_read`). Chaque agent réécrit 9 à 12k jetons de
préambule qui lui sont propres. Dans cette session, deux agents du même type
n'ont jamais été lancés à moins de 5 minutes d'intervalle : aucun partage de
cache n'était donc possible, quel que soit l'ordre du préambule.

## 3. Leviers

Les leviers déjà dans `SKILL.md` ne sont pas reproposés : verdict résumé,
delta, règle de relance, orchestrateur qui ne travaille pas lui-même, travail
long hors de l'agent, carte de lecture, dossier de mutants, regroupement des
lectures.

Notation du gain : **T** = jetons, **M** = temps de mur. Le temps de mur ne se
transforme en jetons que dans trois cas : au-delà de 5 min (le cache expire), au
delà de 120 s (le délai Bash coupe la commande et l'agent la relance), ou quand
l'agent passe des tours à accélérer un banc.

### Leviers retenus

#### R1. La porte en un appel, avec verdict — `atelier-gate.sh --verdict`
- **Mécanisme.** Chaque étape écrit sa sortie dans
  `.git/atelier/porte-<nom>-<cle>.log`, et une seule ligne remonte par étape :
  `✓ lint (0,3s)` ou `✗ lint — <premier diagnostic> — journal : …`. Le
  qa-runner lance une commande, lit le verdict, va chercher dans le journal
  seulement en cas d'échec, puis rend son rapport.
- **Gain.** Le qa-runner passe de 9–18 tours à 2–4. La lecture du manifeste
  disparaît, et avec elle 7 à 13 tours. C'est ≈ –60 à 75 % de son coût, soit
  ≈ 0,04–0,05 $ par passage. Mesure : section 2.3, une étape par tour sur 37
  tours sur 37. Petit en dollars, mais c'est le **prérequis de R5** et il
  raccourcit le mur de quelques secondes par tour.
- **Coût.** Faible : une quarantaine de lignes dans `atelier-gate.sh`, plus le
  passage de `qa-runner.md` à « lance `atelier-gate.sh --verdict <porte>` ».
- **Risque qualité.** Nul : mêmes commandes, même ordre, et les lignes
  d'erreur réelles restent dans le journal. Une étape qui a échoué doit
  remonter son premier diagnostic, sans quoi le qa-runner retomberait dans la
  relance.
- **Python + Rust.** Oui, le levier ne dépend pas de la pile.
- **Interaction multi-suites.** Forte. Les étapes de test appellent
  `atelier-tests.py` ; la porte doit afficher une ligne par **suite**
  (`TESTS delta [cargo] : PASS …`, `[unittest] : PASS …`) et non une ligne par
  commande. Le format des lignes de verdict est à figer ensemble.

#### R2. Une fiche de contrat et de montage, générée par script — `outils/fiche-bancs.py`
- **Mécanisme.** Un script sans modèle lit la carte de lecture du registre (ou
  une liste de fichiers) et produit deux choses :
  - **la surface** du code à tester : signatures, docstrings et constantes des
    fonctions publiques ;
  - **le montage des bancs voisins** : classes de faux (`FauxAmpli`), fixtures
    et helpers, avec leur signature et leur première ligne de doc, plus les
    patrons de repatch des délais.

  L'orchestrateur la joint au registre ; le testeur lit le corps d'une fonction
  seulement s'il en a besoin, et le dit. C'est la généralisation de
  `dossier-mutants.py` au cas courant.
- **Gain.** T1 a lu ≈ 35k caractères d'implémentation et ≈ 25k de montage. Une
  fiche de 6–8k caractères en remplace l'essentiel : ≈ 12–14k jetons de moins
  à l'écriture du cache (0,05 $), autant de moins relus sur une douzaine de
  tours (0,05 $), et 2–3 tours de lecture en moins. **≈ 0,1–0,15 $ par mandat,
  soit 15–25 %.** Les relectures en double d'un agent à l'autre (section 2.2)
  disparaissent aussi.
- **Coût.** Moyen. Python : `ast`, une centaine de lignes. Rust : des
  expressions régulières sur `pub fn`, `impl`, `mod tests`, `tests/common`.
  `rustdoc --output-format json` est trop instable pour s'en servir.
- **Risque qualité.** **Positif** : c'est la consigne « teste le contrat, pas
  la mécanique » rendue mécanique. Le risque inverse existe : un testeur privé
  de la mécanique rate une frontière que seul le code révèle. Garde-fou : la
  lecture ciblée reste permise, et la porte de mutation rattrape les bancs
  vacants là où elle existe.
- **Python + Rust.** Oui ; le plus rentable en Python, où le montage des bancs
  (faux pairs, délais) se relit le plus.
- **Interaction multi-suites.** Faible. Le script choisit son extracteur selon
  le langage du fichier, ce qui revient à la même table d'aiguillage
  (préfixe → langage) que les suites ; autant la partager.

#### R3. Le temps des bancs remonté dans le verdict
- **Mécanisme.** `atelier-tests.py` ajoute au verdict les 3 bancs les plus
  lents dès que la suite dépasse un seuil (30 s par exemple), et une alerte
  au-delà de 90 s : « le délai Bash est de 120 s ; lance en arrière-plan ou
  rends la commande ». En Python, `unittest --durations N` (3.12+) ou
  `pytest --durations`. En Rust, `cargo nextest` (`slow-timeout`) ; libtest
  n'expose pas de durée par test en version stable.
- **Gain.** T1 a passé environ 5 tours sur 16 (≈ 0,15–0,2 $) à chercher par
  `--durations` puis par essais ce qui ralentissait. Le verdict lui aurait
  nommé les bancs lents du premier coup : on peut espérer 2 à 3 tours de moins
  quand une suite est lente. Le risque de délai dépassé (107 s, section 2.2)
  est signalé avant d'arriver.
- **Coût.** Faible, une vingtaine de lignes par lecteur de sortie.
- **Risque qualité.** Positif : un banc lent est presque toujours un banc qui
  dépend de l'horloge réelle, donc fragile (`testeur.md`, « Les tests
  fragiles »).
- **Python + Rust.** Oui ; en Rust, seulement avec nextest (R7).
- **Interaction multi-suites.** Directe : chaque lecteur rend ses durées.
  ⚠ Il **manque un lecteur `unittest`** : `lire_pytest` ne reconnaît pas
  `Ran N tests in Xs` / `FAILED (failures=N)`, et les bancs Python
  d'onkyo-console sont en `unittest`. Ce lecteur est à écrire dans
  l'extension multi-suites, sans quoi le verdict Python tomberait en
  « compte non reconnu ».

#### R4. L'agent écrit sa section du registre, l'orchestrateur ne la recopie plus
- **Mécanisme.** La consigne du testeur, et celle du qa-runner pour les
  constats, dit : « ajoute ton rendu au registre, section
  `## Testeur <sous-lot> — rendu <date>`, au format X ; ton rapport final ne
  porte que le verdict et les rouges ». T1 écrivait déjà ses dettes au
  registre de lui-même. L'orchestrateur lit la ligne de verdict, et le
  registre seulement quand il cadre l'agent suivant.
- **Gain.** Sur la session, 4 tours d'orchestrateur `cat >> registre` en opus,
  à 125–170k de contexte, soit ≈ 0,15 $ par tour en lecture, plus la sortie
  opus du texte recopié (1 à 1,5k jetons à 25 $/M). **≈ 0,15–0,2 $ par
  délégation**, c'est-à-dire plus qu'un mandat de qa-runner entier.
- **Coût.** Très faible : du texte dans les consignes de l'orchestrateur et
  des agents (`atelier-chantier.md`, `testeur.md`, `implementeur.md`).
- **Risque qualité.** Faible. Le registre est rédigé par l'agent qui sait ;
  le format imposé évite la dérive. Une exception, dite dans la consigne :
  les **décisions** (classement d'un constat, budget) restent à
  l'orchestrateur.
- **Python + Rust.** Oui, le levier ne dépend pas de la pile.
- **Interaction multi-suites.** Aucune.

#### R5. Ne pas refaire une porte verte sur un arbre identique — l'empreinte
- **Mécanisme.** `atelier-gate.sh --verdict` écrit à la fin une empreinte dans
  `.git/atelier/porte-<nom>.json` : `{empreinte, verdict, date}`. L'empreinte
  combine
  - l'arbre de travail **y compris les fichiers non suivis** :
    `GIT_INDEX_FILE=$(mktemp) git add -A && git write-tree` ;
  - le hash du manifeste ;
  - `rustc -V`, `python3 -V` et `node -v`.

  À l'appel suivant de la même porte, si l'empreinte est identique et le
  verdict PASS : `PORTE pre-commit : PASS (déjà verte sur cet arbre il y a 4
  min)`, sans rien relancer. L'empreinte contient aussi l'index et la
  branche : le hook `pre-commit` ne saute donc après un passage du qa-runner
  (arbre non indexé, puis `git add -A && git commit`) que si le manifeste porte
  `"empreinte_sans_index": true`, qui retire `index=` du texte haché. Sans la
  clé, seule la reprise du même commit saute.
- **Gain.** En jetons, presque nul ici : aucun agent n'a relancé une porte sur
  un arbre identique. En temps de mur, **≈ 2,5 min par commit** qui suit un
  passage du qa-runner (110 s de suite Python, plus le reste).
- **Coût.** Faible une fois R1 fait (20 à 30 lignes).
- **Risque qualité.** Réel, donc à borner :
  - un banc qui dépend de ce que l'arbre ne contient pas (`target/`, fichiers
    ignorés, variables d'environnement, réseau) ou un banc instable dont le
    vert est accidentel. Réponse : **jamais en `pre-push` ni en CI** ;
    seulement pour `pre-commit`, avec une durée de validité courte (30 min) ;
    `ATELIER_SANS_CACHE=1` pour forcer.
  - un PASS mis en cache ne doit jamais masquer un **manifeste incomplet** :
    le code de sortie 2 n'est jamais mis en cache.
- **Python + Rust.** Oui.
- **Interaction multi-suites.** C'est le même mécanisme que R6 à la maille
  « suite » ; si on fait R6, autant écrire une seule fonction d'empreinte
  paramétrée par un ensemble de chemins.

#### R6. Un banc de mutant ponctuel par script — `outils/mutant-ponctuel.py`
- **Réalisé** (2026-11-05). La question multi-suites s'est réglée sans
  toucher à `atelier-tests.py` : la copie est `git init`-ée (un commit sans le
  fichier cible, un avec), et témoin comme mutant lancent
  `atelier-tests.py delta --depuis HEAD~1`, qui choisit la suite comme la
  porte.
- **Mécanisme.**
  `mutant-ponctuel.py <fichier>:<ligne> '<remplacement>' [--suite NOM]
  [--delai S] [--sans-temoin] [-- filtre]` copie le dépôt entier (fichiers
  suivis et non suivis non ignorés) dans un répertoire temporaire, applique la
  mutation, lance le témoin puis le mutant par une copie non mutée
  d'`atelier-tests.py` et supprime la copie ; un survivant passe encore un
  témoin négatif (cible remplacée par une ligne de rebut : au moins un banc nommé doit tomber ; cela prouve qu'un banc lit la copie, pas que les bancs utiles l'exercent). Il rend
  `TUÉ par N banc(s) : a, b, c` (exit 0), `SURVIT` (exit 1), ou exit 2 quand
  il ne peut conclure (témoin rouge, rien à lancer, atelier-tests sans
  verdict, 0 banc réussi, sélections différentes entre témoin et mutant,
  témoin négatif vert ou sans banc nommé, cible figurant dans la commande de la suite, comptes incohérents, écriture refusée au-delà d'un lien, cible modifiée
  pendant la copie). La sortie brute va à
  `<git-dir>/atelier/mutant-ponctuel.<pid>.log`. Rust :
  `cargo mutants --file <f> --re <motif>` couvre déjà le besoin. Python :
  rien dans le dépôt ; c'est là que le script sert.
- **Gain.** 9 tours de qa-runner deviennent un appel ; mieux, l'orchestrateur
  le lance en arrière-plan et ne paie aucun jeton pendant qu'il tourne
  (≈ 0,05 $ et un tour d'orchestrateur par mutant). Rare dans la session
  mesurée (1 occurrence), mais c'est la seule « porte de mutation » qu'a le
  code Python d'onkyo-console.
- **Coût.** Un script d'environ 900 lignes (copie, nettoyage sous signaux,
  délai, témoin) : bien plus que l'estimation initiale de 80.
- **Risque qualité.** Positif : la vérification qu'un banc mord devient assez
  bon marché pour être faite plus souvent.
- **Python + Rust.** Surtout Python.
- **Interaction multi-suites.** Réglée sans `--racine` : voir la puce
  Réalisé. `--suite NOM` restreint à une suite d'une forme à suites.

### Leviers de qualité ou de temps, gain en jetons secondaire

#### R7. `cargo-nextest` pour la suite Rust
- **Mécanisme.** `tests.complet` / `tests.delta` passent à
  `cargo nextest run`, sortie lue en JSON (`--message-format libtest-json`) ou
  en JUnit plutôt qu'en texte libre.
- **Gains.**
  1. Chaque banc tourne dans son processus : la **passe d'isolement** du
     protocole en trois passes est gratuite (aujourd'hui une boucle
     `cargo test --exact`).
  2. Le filtre `-E 'rdeps(onkyo-protocole)'` lance aussi les crates
     **consommatrices** : il ferme le trou nommé dans `SKILL.md` (« une
     rupture de comportement chez un consommateur est rattrapée au jalon »)
     pour un surcoût de temps modéré.
  3. Une durée par banc (R3).
  4. Un lecteur de sortie plus robuste que `lire_cargo`.

  En jetons : quelques tours de moins par mandat Rust qui fait une passe
  d'isolement (non mesuré ici, faute de lot Rust).
- **Coût.** Moyen : installer l'outil sur la CI et en local, et réécrire le
  lecteur. ⚠ nextest **ne lance pas les doc-tests** : il faut une suite
  `cargo test --doc` à part.
- **Risque qualité.** Positif (rdeps), à une condition : que les doc-tests
  restent lancés.
- **Interaction multi-suites.** Forte : les doc-tests deviennent une suite de
  plus, et c'est l'argument le plus net pour que l'extension accepte
  **plusieurs suites dans le même langage**, pas seulement une par langage.

#### R8. Un testeur à effort réduit, en seconde définition
- **Mécanisme.** L'effort se déclare dans le frontmatter, pas à l'appel. On
  crée donc `testeur` (effort par défaut) et `testeur-cadre` (`effort: medium`).
  L'orchestrateur choisit l'un ou l'autre selon la question qui tranche : « si
  ce testeur se trompe, qu'est-ce qui le rattrape ? ».
- **Gain.** Le raisonnement fait plus de la moitié de la sortie Sonnet, et la
  sortie environ 40 % du coût d'un testeur. Une baisse d'un tiers du
  raisonnement donnerait **≈ 7–10 %** du mandat. Ce n'est pas mesuré
  directement : le *thinking* est masqué. Il faut d'abord une mesure A/B sur
  4 à 6 mandats.
- **Coût.** Faible : un fichier d'agent de plus (le corps peut être le même).
- **Risque qualité.** Réel. Le banc vacant (C4) n'est rattrapé que par une
  porte de mutation, qui **n'existe pas pour Python** sur onkyo-console.
  À réserver aux bancs de contrat déjà écrit (régression, mutant nommé, lot
  mécanique), et à écarter du code concurrent ou temporel.
- **Python + Rust.** Plus sûr en Rust, où la porte de mutation existe.
- **Interaction multi-suites.** Aucune.

#### R9. Bancs paramétrés et de propriété plutôt que des listes de cas
- **Mécanisme.** La consigne de l'orchestrateur et `testeur.md` demandent un
  banc paramétré (`subTest`, `pytest.mark.parametrize`, `rstest`) ou de
  propriété (`hypothesis`, `proptest`) avec un **oracle écrit indépendamment**
  dès qu'un contrat s'énonce comme une règle sur un domaine. La consigne de T1
  le demandait déjà pour la règle du volume (paires 00..FF).
- **Gain.** Sur la sortie, qui fait environ 40 % du coût : une table de 20 cas
  écrits un par un coûte 3 à 5 fois plus de jetons qu'une propriété et son
  oracle. Sur un mandat dont un tiers des bancs s'y prête, **≈ 5–10 %**.
  L'essentiel du gain est ailleurs : la couverture devient exhaustive.
- **Coût.** Nul en code ; une règle dans `testeur.md`. Une dépendance de test
  (`hypothesis`, `proptest`) si on veut des générateurs.
- **Risque qualité.** L'oracle qui recopie l'implémentation reproduit son
  défaut. Il faut exiger qu'il soit écrit depuis le contrat, ce qui va avec R2.
  Il faut aussi borner le nombre d'exemples (temps, voir R3).
- **Python + Rust.** Oui.
- **Interaction multi-suites.** Aucune.

#### R10. Alléger le préambule fixe
- **Mécanisme.**
  - La section « Économie de contexte » (≈ 1,3k jetons) est recopiée dans les
    six agents : la ramener à 5 lignes plus un renvoi à la skill pour les
    agents courts.
  - Sortir de `testeur.md` le récit « Lancer un banc, et pas autre chose »,
    propre à Rust, pour le mettre dans un fichier lu à la demande.
  - Vérifier si les instructions MCP (Claude Docs, ≈ 0,6k) peuvent être
    retirées des sous-agents.
- **Gain.** Environ 1,5 à 2,5k jetons de moins à chaque tour : ≈ 3–5 % d'un
  testeur, ≈ 10–15 % d'un qa-runner, dont le contexte ne dépasse pas 11 à
  23k.
- **Coût.** Faible, mais **un texte de consigne qu'on raccourcit peut perdre
  une règle payée cher.** Ne retirer que des doublons.
- **Risque qualité.** Faible si l'on ne retire que des doublons.
- **Python + Rust.** Oui, le levier ne dépend pas de la pile.
- **Interaction multi-suites.** Aucune.

### Pistes évaluées et rejetées (ou reportées)

| Piste | Verdict | Raison, chiffrée |
|---|---|---|
| **pytest-testmon** (sélection par couverture, plus fine que l'unité) | **reportée** | Gain en jetons nul : le verdict est déjà résumé. Gain en temps ≈ 40 s par passage sur `outils/audit`, que le delta par unité (extension multi-suites) obtient déjà en grande partie. Les bancs Python d'onkyo-console sont en `unittest`, et les scripts d'audit se chargent par `spec_from_file_location` ou se lancent en sous-processus, deux cas où le suivi par couverture rate des dépendances. À revoir si une unité Python dépasse 2 min. |
| **Couverture → bancs touchés en Rust** | **rejetée** | Rien de mûr : une carte par banc via `llvm-cov` est lente et fragile, et le gain en jetons est nul. `nextest` + `rdeps` (R7) va dans l'autre sens (élargir aux consommateurs), qui est le vrai trou de qualité. |
| **Cache des résultats par unité** (ne pas relancer ce qui n'a pas changé) | **retenue sous forme R5** (arbre entier), **reportée à la maille de l'unité** | À la maille de l'unité, il faut la fermeture des dépendances (`cargo metadata` en Rust, graphe d'imports en Python) ; sans elle, une unité dont une dépendance a changé est sautée à tort. Le delta fait déjà l'essentiel. Gain : temps seulement. |
| **Écrire les tests depuis un contrat plutôt qu'en lisant l'implémentation** | **retenue (R2)** | C'est déjà la consigne. Ce qui manque est **l'outil** qui la rend moins chère que la lecture : mesure, 35k caractères d'implémentation lus par T1 malgré un contrat de 6 points dans la consigne. |
| **Tests générés par script** plutôt que par le modèle | **rejetée en général**, gardée pour deux cas | Un générateur à partir d'une table réinvente la paramétrisation (R9), qui reste dans le langage et dans la relecture. À garder : le dossier de mutants (existant) et le banc de mutant ponctuel (R6). |
| **Modèle du testeur** | **pas de changement** | Le testeur est en `sonnet` (`SKILL.md`). `haiku` : plafond de 200k de contexte, pas d'effort réglable, et le banc vacant n'est rattrapé qu'où une porte de mutation existe. ⚠ **Incohérence à corriger** : `commands/atelier-chantier.md`, étape 3, dit « Défaut `opus` » pour le testeur, `SKILL.md` et `testeur.md` disent `sonnet`. Un orchestrateur qui suivrait la commande paierait environ 1,7 fois le prix. |
| **Découper le mandat du testeur** | **rejetée comme règle générale** | À 16 tours (15k → 75k), deux demi-mandats de 8 tours économisent ≈ 0,13 $ de relecture mais repaient le préambule et le montage (≈ 23k écrits deux fois, ≈ 0,09 $) : net ≈ 0,04 $, ~5 %. Ce n'est rentable qu'au-delà d'environ 30 tours, le régime de septembre. Seuil à écrire : « un mandat qui dépasse 30 tours se découpe par contrat ». |
| **Compaction / taille maximale de contexte d'un sous-agent** | **rejetée** | Contexte maximal mesuré de 75k pour un testeur et 23k pour un qa-runner : la compaction ne se déclenche jamais. Elle coûte un appel de résumé sur tout le contexte, perd du détail, et Claude Code n'a pas de réglage fiable par agent. |
| **Prompt caching / ordre stable du préambule** | **rejetée** | Préfixe commun mesuré : 2 883 jetons. Deux agents du même type à moins de 5 min d'écart : jamais dans la session. Ordonner le préambule ne gagne rien si le cache a expiré entre deux lancements. Le seul cas utile : plusieurs testeurs **lancés ensemble** sur des contrats distincts. ≈ 0,04 $ par testeur supplémentaire, à ne pas organiser pour cela seul. |
| **Outils MCP dédiés** (réponses structurées) | **rejetée au profit de scripts** | Un serveur MCP ajoute ses schémas et ses instructions au contexte de **chaque** tour de **chaque** agent ; mesure, les seules instructions Claude Docs font ≈ 0,6k jetons dans un sous-agent qui ne s'en sert pas. Un script lancé par Bash ne coûte rien tant qu'on ne l'appelle pas. Mêmes réponses compactes : R1, R2, R6. |
| **L'orchestrateur lance lui-même la porte en verdict, au lieu du qa-runner** | **rejetée** | Le tour d'orchestrateur coûte le même prix qu'il lance un agent ou une commande ; on ne gagne que le coût du qa-runner (0,05–0,08 $). La règle actuelle protège aussi d'un orchestrateur qui « regarde » le journal : c'est R4 qui réduit le coût de la délégation. |

## 4. Classement et ordre d'implémentation

Gain par rapport au coût total des tests sur la session mesurée (≈ 1,9 $ pour
3 testeurs et 3 qa-runners, plus ≈ 2 $ de tours d'orchestrateur pour les
déléguer).

| Rang | Levier | Gain estimé | Coût | Risque qualité | Lien avec le multi-suites |
|---|---|---|---|---|---|
| 1 | **R4** l'agent écrit sa section du registre | 0,15–0,2 $ par délégation (orchestrateur) | très faible | faible | aucun |
| 2 | **R1** porte en un appel, avec verdict | –60 à 75 % du qa-runner ; prérequis de R5 | faible | nul | **fort** (une ligne par suite) |
| 3 | **R3** temps des bancs dans le verdict + lecteur `unittest` | 2–3 tours par mandat quand la suite est lente | faible | positif | **direct** (un lecteur par suite) |
| 4 | **R2** fiche de contrat et de montage | 15–25 % du testeur | moyen | positif | faible (aiguillage par langage) |
| 5 | Corriger « testeur : défaut `opus` » dans `atelier-chantier.md` | évite un ×1,7 accidentel | nul | nul | aucun |
| 6 | **R6** mutant ponctuel par script (fait) | 9 tours → 0 par mutant | faible | positif | moyen (suite de l'unité) |
| 7 | **R5** empreinte d'arbre pour `pre-commit` | ≈ 2,5 min de mur par commit, jetons ≈ 0 | faible après R1 | à borner | moyen (même empreinte) |
| 8 | **R9** bancs paramétrés et de propriété | 5–10 % de la sortie | nul | positif si l'oracle est indépendant | aucun |
| 9 | **R10** alléger le préambule | 3–5 % du testeur, 10–15 % du qa-runner | faible | faible si l'on ne retire que des doublons | aucun |
| 10 | **R7** `cargo-nextest` | isolement gratuit, consommateurs testés (qualité) | moyen | positif si les doc-tests sont gardés | **fort** (doc-tests = suite de plus) |
| 11 | **R8** testeur à effort réduit | 7–10 %, **à mesurer d'abord** | faible | réel sans porte de mutation | aucun |

**Ordre proposé :**

1. **Tout de suite, sans code** : R4, la correction de `atelier-chantier.md`,
   R9 (règle dans `testeur.md`) et le seuil de découpage à 30 tours.
2. **Avec l'extension multi-suites, dans la même PR** :
   - le lecteur `unittest` et les durées (R3) ;
   - le format d'une ligne de verdict par suite, réutilisé par R1 ;
   - la carte `unites` qui rattache `outils/audit/` et `outils/mutation/` à
     leur suite Python : cela retire la suite Python entière (110 s) de
     chaque `pre-commit` qui ne la touche pas, et fait passer les testeurs
     par `atelier-tests.py` ;
   - prévoir **plusieurs suites par langage** pour accueillir les doc-tests
     si R7 suit.
3. **Ensuite** : R1, puis R5 dessus (même fichier, même format).
4. **Puis** R2 (`fiche-bancs.py`, Python d'abord) et R6.
5. **À la demande** : R7 quand un lot Rust remet les passes d'isolement en
   jeu ; R8 après une mesure A/B ; R10 à la prochaine révision des
   définitions d'agents.

**À faire en parallèle, parce que tout le reste en dépend : garder les
transcriptions.** Les mesures de septembre ont disparu, et la présente analyse
repose sur une seule session Python. Il faudrait :

- relever `cleanupPeriodDays` dans les réglages du compte ;
- ou copier les JSONL d'un lot dans un dossier de mesures à sa clôture.

C'est ce qui permettra de vérifier sur un lot Rust si les tests sont encore
le premier poste, et de mesurer R2, R3 et R8 avant et après.
