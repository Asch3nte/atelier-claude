---
name: atelier
description: Convention de l'atelier — le manifeste .claude/project.json, les portes de qualite et le roster d'agents. A charger avant de deleguer du travail a un agent de l'atelier, avant d'executer une porte, ou quand il faut savoir quelles commandes ce projet utilise pour builder, tester ou linter.
---

# Convention de l'atelier

## L'atelier est le defaut

Dans un projet qui porte `.claude/project.json`, **l'atelier s'applique sans
qu'on le demande**. Ce n'est pas un outil qu'on propose, c'est la facon dont le
travail se fait ici.

L'agent principal **orchestre et ne produit pas** : `implementeur` ecrit le code,
`testeur` les tests, `qa-runner` execute les portes, `scribe` tient le suivi,
`relecteur-hostile` attaque avant tout merge qui compte. **Faire soi-meme ce qui
revient a un agent est une entorse, meme quand le resultat est bon** — la
separation des mandats protege d'un angle mort, pas d'une incompetence, et un
resultat correct obtenu hors mandat n'a simplement pas rencontre l'angle mort
cette fois-ci.

**La seule sortie est une demande explicite en debut de session** — par exemple
« travail simple, pas d'atelier ». Ni l'urgence, ni la petitesse du lot, ni une
limite d'usage qui vient de tomber, ni l'echec d'un agent ne l'ouvrent : ce sont
les raisons qu'on se donne. Si l'une parait decisive, elle se dit a la personne,
et c'est elle qui tranche.

**Cette regle est repetee dans le `CLAUDE.md` de chaque projet, et c'est
volontaire.** Une regle qui ne vit que dans cette skill n'est lue qu'une fois la
skill chargee — donc trop tard pour dire qu'il fallait la charger. Voir
`templates/CLAUDE-atelier.md`.

## Le manifeste

Tout projet de l'atelier porte un `.claude/project.json`. **C'est la seule source
de verite sur les commandes du projet.** Aucun agent ne doit deviner la stack,
inferer un gestionnaire de paquets, ni coder en dur `cargo test` ou `pytest`.

```json
{
  "name": "onkyo-console",
  "stack": ["rust", "typescript"],
  "tests_root": "src-tauri/tests",
  "commands": {
    "install":     "npm ci && cargo fetch",
    "format":      "cargo fmt --all && npx prettier --write .",
    "format:check":"cargo fmt --all -- --check && npx prettier --check .",
    "lint":        "cargo clippy --all-targets -- -D warnings && npx eslint .",
    "test:delta":  "python3 .githooks/atelier-tests.py delta",
    "test":        "python3 .githooks/atelier-tests.py full",
    "couverture":  "cargo llvm-cov --summary-only",
    "build":       "npm run tauri build",
    "run":         "npm run tauri dev"
  },
  "gates": {
    "pre-commit": ["format:check", "lint", "test:delta"],
    "pre-push":   ["test"],
    "ci":         ["format:check", "lint", "test", "couverture"]
  },
  "tests": {
    "full":    "cargo test --workspace --no-fail-fast",
    "delta":   "cargo test --no-fail-fast {cibles}",
    "output":  "cargo",
    "units": {
      "crates/onkyo-protocole/": "-p onkyo-protocole",
      "crates/onkyo-client/":    "-p onkyo-client",
      "src-tauri/":              "-p onkyo-console",
      "src/":                    null
    },
    "all_if": ["Cargo.toml", "Cargo.lock"],
    "ignore": ["*.md", "docs/", ".claude/", ".githooks/", ".github/"]
  },
  "domain": "docs/DOMAINE.md",
  "invariants": [
    "Une seule connexion eISCP pour tout le processus",
    "Au moins 50 ms entre deux trames envoyees a l'ampli"
  ],
  "risk_zones": [
    { "paths": ["src-tauri/src/transport/*"],
      "signals": ["third-party-input", "invariant"],
      "reason": "octets de l'ampli ; cadence de 50 ms" },
    { "paths": ["crates/onkyo-client/src/conduite.rs"],
      "signals": ["protocol"],
      "reason": "phases de l'appairage : message non sollicite" }
  ]
}
```

### Regles de lecture

- Une cle de `commands` absente signifie **que cette etape n'existe pas** sur ce
  projet. Ne pas la remplacer par une valeur devinee : la sauter et le dire.
- Une porte ne nomme que des cles de `commands`. Une porte qui reference une cle
  absente est une erreur de manifeste, pas une invitation a improviser.
- `invariants` sont des contraintes **non negociables**, generalement decouvertes
  a la dure. Les violer est un defaut de correction, pas une question de style.
- `fingerprint_without_index` (facultative, booleen) : `true` retire l'index de
  l'empreinte de la porte pre-commit, donc le cache sert apres un `git add -A`.
  Ne la mettre que si **aucune** etape de pre-commit ne lit l'index
  (lint-staged, framework pre-commit, `git diff --cached`). Autre valeur = absente.
- `domain` pointe vers le document qui porte la connaissance metier. C'est la
  matiere de l'agent `expert-domaine`.
- `tests` porte les commandes **nues** de la suite et la carte des unites ;
  `commands.test` et `commands["test:delta"]` passent par le script qui la lit.
  Voir « Les tests » ci-dessous.
- `risk_zones` dit ce qu'aucun motif lexical ne voit : que ce code est
  **atteint** par une entree tierce, porte un invariant ou une machine a etats
  de protocole. Chaque zone : `paths` (globs), `signals`, `reason`, et
  `level` (defaut 2). Absente, le triage ne lit que la lexie. Voir « Le budget
  de passes se lit ».
- Anciennes cles francaises (`commandes`, `portes`, `tests.complet`,
  `zones_de_risque`…) : encore lues quand la cle anglaise est absente ; les deux
  a la fois sont une erreur de manifeste (sortie 2). Les noms anglais (`full`,
  `output`, `units`, `all_if`, `ignore`, `main_branch` et les cles de tete) sont
  reserves : un mode ou une cle libre de ce nom dans un manifeste ancien change
  de sens et doit etre renomme a la migration.

### Amorcage

Si `.claude/project.json` est absent, le projet n'est pas amorce : proposer
`/atelier-init` plutot que de deviner. Ne jamais fabriquer un manifeste en
silence — ses valeurs doivent etre vues et validees par une personne.

## Les portes de qualite

| Porte | Declencheur | Vitesse attendue | Ce qu'elle protege |
|---|---|---|---|
| `pre-commit` | hook git local | quelques secondes | l'historique reste lisible et compilable ; tests du **delta** |
| `pre-push` | hook git local | moins d'une minute | rien de casse n'atteint le distant ; **suite complete** |
| `ci` | GitHub Actions | sans limite | la branche principale, en environnement propre |

Une porte qui echoue **arrete le travail**. On ne contourne pas une porte : on
corrige, ou on modifie sciemment le manifeste et on le dit.

## Les tests : le verdict, pas le flot

Deux couts distincts, et deux reponses distinctes.

**Le cout en jetons ne depend pas du nombre de tests, seulement de ce qui en
remonte.** Neuf cents tests verts qui rendent une ligne coutent moins que dix
qui deversent leur trace. D'ou `.githooks/atelier-tests.py` : la sortie brute va
dans un journal (`.git/atelier/tests-<mode>.log`, hors de l'arbre suivi), et seul
remonte

```
TESTS delta: FAIL — 212 passed, 2 failed, 0 skipped (1.6s)
  ✗ essai::un_banc_rouge  [onkyo_protocole, unittests src/lib.rs]
      crates/onkyo-protocole/src/lib.rs:138:26
      assertion `left == right` failed: le compte est faux
  selection: 4 file(s) since main@0385a60 → -p onkyo-protocole
  log: .git/atelier/tests-delta.log
```

Le vert tient en trois lignes. Le detail d'un echec se relit **cible**, par
`grep` dans le journal — jamais en relancant. En CI (`CI` defini), le journal est
deverse en cas d'echec : personne n'y paie de contexte, et il meurt avec la
machine.

**Le cout en temps, lui, depend du nombre de tests** — et chaque minute d'attente
est une minute ou l'agent tient son contexte ouvert. D'ou le **delta** : les
fichiers touches depuis la branche principale (commits du lot, modifications non
commitees, fichiers nouveaux) sont rattaches a des unites, et seules ces unites
tournent. Sur onkyo-console : 49 s pour la suite, 1,4 a 7 s pour un paquet.

### La section `tests` du manifeste

| Cle | Role |
|---|---|
| `full`, `rapide`, … | commandes nues ; `atelier-tests.py <cle>` lance la cle de ce nom |
| `delta` | gabarit ; `{cibles}` recoit les cibles des unites touchees, `{fichiers}` les fichiers eux-memes (pour `jest --findRelatedTests`, `vitest related`) |
| `output` | forme a lire : `cargo`, `pytest`, `go`, `unittest`, `generic` |
| `units` | prefixe de chemin → cible ; le plus long gagne. `null` : unite sans tests, dite comme telle |
| `all_if` | fichiers dont la modification concerne tout le monde — le delta devient complet |
| `ignore` | fichiers qui ne demandent aucun test |
| `main_branch` | base du delta, `main` par defaut |

**Un fichier touche que rien ne rattache fait basculer le delta en complet**, et
le script le dit. C'est volontaire : le cote sur, et un message qui fait completer
la carte au lieu de payer la suite en silence.

**Plusieurs lanceurs : la forme a suites.** Un projet qui a deux suites de
natures differentes (pytest et unittest, cargo et vitest) les declare chacune
sous `tests.suites` :

```json
"tests": {
  "main_branch": "main",
  "ignore": ["*.md", "docs/"],
  "all_if": ["pyproject.toml"],
  "suites": {
    "api":  { "full": "uv run pytest -q --durations=5", "delta": "uv run pytest -q {cibles}",
              "output": "pytest", "units": { "src/api/": "tests/api/" } },
    "core": { "full": "python3 -m unittest --durations 5", "output": "unittest",
              "units": { "src/core/": null }, "all_if": ["src/core/conf.py"] }
  }
}
```

La forme se lit a la **presence** de `suites`, pas a leur nombre. A cote de
`suites`, seuls `ignore`, `all_if` (toutes les suites passent en complet) et
`main_branch` ; tout le reste se declare dans une suite : `full`
(obligatoire), `delta`, `output`, `units`, `all_if` (cette suite seule en
complet) et les autres modes (`rapide`…). Un manifeste mal forme sort en 2 avant
que rien ne tourne. Les suites tournent l'une apres l'autre, dans l'ordre du
manifeste, **sans arret au premier rouge** ; chacune rend son bloc
`TESTS <mode> [<nom>]: …` et son journal `tests-<mode>.<nom>.log`. Le delta
rattache chaque fichier aux suites dont les unites le couvrent : une suite que
rien ne touche dit `NOTHING TO RUN`, un fichier qu'aucune suite ne rattache fait
tout passer en complet. Un mode qu'une suite n'a pas y est `NOT APPLICABLE` (vert).
`--suite <nom>` restreint a une suite ; `-- args` l'exige des que plusieurs
suites tourneraient. La forme a plat reste valide, sortie inchangee.

**Les durees.** Une suite de 30 s ou plus cite ses trois bancs les plus lents
(`slowest: …`), meme verte — **si la commande du manifeste les demande** :
`--durations=N` pour pytest, `--durations N` pour unittest (3.12+) ; go :
avec `-v`. Le script n'ajoute jamais l'option ; sans elle, la ligne dit
« durations unavailable ». Une invocation de plus de 90 s se signale en
derniere ligne (`⚠`) : le delai de l'outil Bash est de 120 s, le prochain
passage doit partir en arriere-plan.

### Quelle suite, quand

| Qui | Lance | Pourquoi pas plus |
|---|---|---|
| `implementeur`, `testeur` en boucle | `delta`, filtre au besoin (`-- <nom>`) | le reste du projet n'a pas bouge |
| porte `pre-commit` | `delta` | idem, et elle tourne a chaque commit |
| porte `pre-push`, CI | `full` | **le jalon** : une fois par lot pousse |
| orchestrateur, hors jalon | `full`, avec sa raison | lot qui change le comportement d'une interface consommee ailleurs |

Ce que le delta laisse passer est borne : une rupture de **signature** chez un
consommateur est rattrapee sur-le-champ par `lint` ou `build`, qui compilent
tout ; une rupture de **comportement** chez un consommateur l'est au jalon. Au
pire, un aller-retour de plus en fin de lot — contre la suite entiere a chaque
iteration.

## Le roster

Deleguer au bon agent, un seul mandat chacun :

| Agent | Mandat | Defaut |
|---|---|---|
| `implementeur` | ecrit le code de production, ne touche pas aux tests | `opus` |
| `testeur` | ecrit les tests, ne touche pas a l'implementation — qui a ecrit un defaut ecrit un test qui passe malgre lui | `sonnet` — la porte de mutation rattrape un banc vacant ; `opus` sur echec constate ; jamais sous `opus` sur une suite parallele ou du code concurrent |
| `qa-runner` | execute les portes, rapporte des faits bruts, ne juge ni ne corrige | `haiku` |
| `relecteur-hostile` | attaque le code ; sans reproduction, pas de finding | `opus`, effort `xhigh` |
| `expert-domaine` | porte les invariants et le savoir metier | `opus` |
| `scribe` | tient les fichiers de suivi a jour | `sonnet` |

Relecture normale : `pr-review-toolkit`, en `sonnet` par defaut — la relecture
hostile qui la suit rattrape ce qu'elle manque ; `opus` quand aucune ne suivra.
Securite : `claude-security`.

## Choisir le modele et l'effort

Deleguer, c'est aussi choisir a quel prix le travail est fait. Le tableau
ci-dessus donne le **defaut par mandat** ; l'orchestrateur le remplace **a
l'appel** quand la tache s'ecarte du cas courant. Un defaut qu'on ne remet jamais
en cause coute des deux cotes : trop petit, le travail est faux et on le paie en
aval ; trop gros, on paie une reflexion que la tache ne demandait pas.

### Les deux leviers, et ce que chacun permet reellement

- **Le modele se choisit a chaque appel** — parametre `model` de l'outil d'agent
  (`haiku`, `sonnet`, `opus`, `fable`). Il l'emporte sur le `model` du
  frontmatter. **C'est le seul levier que l'orchestrateur pilote par tache.**
- **L'effort se declare dans le frontmatter de l'agent**, pas a l'appel. Il fait
  donc partie du **mandat**, pas de la commande : `relecteur-hostile` cherche en
  `xhigh` par nature, et non parce que ce lot-ci serait difficile. N'ecris jamais
  une regle qui suppose qu'on le regle par tache — ce levier n'existe pas ici.
- **Haiku 4.5 ne prend pas `effort`** : l'API le rejette. Un agent dont le defaut
  est `haiku` ne doit pas en porter, et l'y basculer a l'appel n'a de sens que si
  sa definition n'en declare pas. Haiku plafonne aussi a 200K de contexte, la ou
  les trois autres tiennent 1M — un agent qui doit lire large n'y tient pas.

### La question qui tranche

Pas « est-ce difficile ? » — tout parait difficile vu de pres — mais :
**si cet agent se trompe, qu'est-ce qui le rattrape, et quand ?**

- Une porte le rattrape tout de suite, et sa sortie se verifie d'un coup d'oeil
  → le petit modele suffit.
- Rien ne le rattrape avant la relecture, ou l'erreur s'ecrit dans un fichier que
  personne ne relira avant six mois → il faut du jugement.

C'est ce qui explique que `qa-runner` tienne en `haiku` bien qu'il touche a tout :
il execute des commandes du manifeste et recopie des sorties ; une erreur se voit
a la ligne suivante. Et c'est ce qui interdit `haiku` au `scribe` : personne ne
relit un fichier de suivi, et une entree fausse y survit des mois.

| Modele | Cout au jeton | Ce qu'il achete |
|---|---|---|
| `haiku` | x1 | mecanique, borne, verifiable d'un coup d'oeil. Ni `effort`, ni large contexte |
| `sonnet` | x2 | du vrai travail, de perimetre borne, qu'une porte rattrape |
| `opus` | x5 | le jugement — ce qui se paie cher si c'est faux |
| `fable` | x10 | l'escalade, jamais le defaut |

### Escalader, et dans quel ordre

**Une escalade se decide sur un echec constate, pas sur une intuition.** Un agent
qui rend un travail insuffisant ne se relance pas au meme niveau : on monte d'un
cran, et la raison va au compte rendu — c'est elle qui corrigera le defaut la
prochaine fois.

L'ordre inverse compte autant. Sur les modeles recents, un **effort plus bas tient
souvent ce qu'un modele de generation precedente tenait au maximum** : descendre
le modele avant de descendre l'effort est donc le mauvais ordre, et c'est celui
qu'on prend spontanement parce que le prix se lit sur le modele.

**`fable` est un cas a part, et cher a deux titres.** Il vaut deux `opus` au
jeton, et il se prompte differemment : les consignes tres prescriptives — les
listes ordonnees « cherche ici en premier » de ce roster en sont — **degradent**
sa sortie au lieu de la guider. L'y basculer sans alleger la consigne, c'est
payer le double pour un resultat plus etroit. Reserve-le au travail long et
reellement ouvert, et dis-le quand tu le prends.

### Ce qui n'est pas une raison de monter

La taille du diff, l'anciennete du fichier, le fait que le lot « touche au
coeur ». Ce qui compte est le **rattrapage**, pas l'importance ressentie. Un
correctif d'une ligne dans un chemin de concurrence merite `opus` ; une
refonte de trois cents lignes de presentation que la porte compile et que l'oeil
relit, non.

## Ordre d'un chantier

1. `expert-domaine` cadre les contraintes applicables au lot
2. `implementeur` ecrit le code
3. `testeur` ecrit les tests, **sans voir** l'implementation quand c'est possible
4. `qa-runner` execute `pre-commit`
5. relecture normale, puis `relecteur-hostile` — selon le niveau du triage :
   au niveau 0, ni l'une ni l'autre ; au niveau 1, la relecture normale seule
6. `claude-security` si le lot touche a une entree externe, a du reseau ou a des secrets
7. `scribe` met le suivi a jour
8. commit

Sauter une etape est un choix a annoncer, pas un oubli a constater apres coup.

## L'echelle de consequence, et quand on arrete

Le compte de passes ne mesure rien. « Une relecture, deux au maximum » s'arrete
trop tot sur un lot qui saigne et trop tard sur un lot propre, parce qu'il compte
les passes au lieu de regarder ce qu'elles trouvent.

**Ce qui se mesure, c'est la classe de ce qu'on trouve, et elle se definit par qui
peut l'atteindre** — pas par la gravite ressentie, qui ne se compare pas d'un
agent a l'autre.

| Classe | Ce que c'est |
|---|---|
| **C0** | viole un invariant du manifeste |
| **C1** | atteignable par un tiers **sans identifiant** |
| **C2** | atteignable avec un identifiant ou un privilege |
| **C3** | defaut de correction non atteignable par un tiers — mauvais compte, mauvais code de sortie |
| **C4** | trou de couverture : la production est juste, la garde manque |
| **C5** | affirmation fausse — prose de mecanisme, nom de banc qui promet plus qu'il ne prouve |
| **C6** | convention, style, nommage |

Chaque constat sort **avec sa classe**, et la classe se justifie par un chemin
d'atteinte, jamais par un adjectif.

### La regle d'arret

Elle porte sur la classe du constat le plus grave de la **derniere** passe :

- **C0-C2** → une passe adverse de plus est **obligatoire**, portee au delta du
  correctif et non au lot entier ;
- **C3** → une passe de plus, delta seul ;
- **C4-C6** → on corrige, et on clot. **Aucune passe adverse.**

### La machine passe avant la passe adverse

La regle d'arret clot sans passe adverse sur C4-C6. Elle laisse un angle mort en
amont : on paie une passe adverse pour **decouvrir** un C4, on le classe, on
clot — la passe est deja depensee. Ce qui manque n'est pas un seuil de gravite,
c'est un **ordre de passage** :

> **Une passe adverse ne se paie que pour ce qu'aucune machine ne sait trouver.**
> Avant de la lancer, nommer la classe visee. Si une porte rend cette classe, la
> porte passe d'abord, et la passe adverse ne voit que le residu.

| Classe | Ce qu'une porte trouve mecaniquement | Ce qui reste a une passe adverse |
|---|---|---|
| **C0** | tout — **a condition que l'invariant soit ecrit en banc executable** : garde de graphe de dependances, garde de surface publique | l'invariant qu'on n'a pas encore su ecrire |
| **C1-C2** | fuzzing des entrees externes ; audit des dependances — avis de securite, versions dupliquees | la **logique d'autorisation** : qui a droit a quoi. Aucun fuzzer ne la connait |
| **C3** | tests de propriete sur les invariants algebriques ; detection d'UB sur l'`unsafe` ; permutation d'entrelacement sur la concurrence | le mauvais compte que personne n'a su specifier |
| **C4** | **test de mutation** — c'est sa definition meme | rien |
| **C5** | le test de mutation attrape le banc vacant | **la prose de mecanisme** : le seul C5 qui reste humain |
| **C6** | lint et formatage, integralement | rien |

Deux consequences se lisent dans ce tableau. Une passe adverse lancee sur un lot
dont **aucune** de ces portes n'existe encore va trouver du C4-C6 et le facturer
au prix d'une relecture : la porte se construit **avant**. Et une passe adverse
dont le constat le plus grave est C6 n'a pas echoue — elle a ete **mal ordonnee**,
et c'est l'orchestrateur que ca met en cause, pas le relecteur.

Ces portes ne se devinent pas : elles se nomment dans le manifeste, cle
`commands`, comme toutes les autres. Une porte qui n'y est pas n'existe pas.
Et une porte lente — le test de mutation l'est toujours — se declare **a la
demande**, jamais en `pre-commit` : une porte qu'on finit par contourner parce
qu'elle fait attendre ne protege plus rien.

### Une echelle qui ne decline pas est un signal d'erreur, pas de recidive

C'est ce que « maximum N passes » rate entierement. Si la passe suivante rend la
**meme classe** que la precedente, cela ne veut pas dire « continue » : cela veut
dire que **le correctif attaque le mauvais niveau**. La reponse est de remonter a
la personne, pas de reboucler. Le bouclage a classe constante est le mode d'echec
couteux de ce mode de travail — il ressemble a de la rigueur et n'en est pas.

### Le budget de passes se lit, il ne s'estime pas

L'orchestrateur declare, **avant de commencer**, ce que le lot vaut en passes
adverses. Il ne l'estime pas a l'oeil : il le lit.

```
python3 "${CLAUDE_PLUGIN_ROOT}/tools/risk-triage.py"
```

Le script croise les lignes ajoutees du code de production avec des motifs
lexicaux et avec la cle `risk_zones` du manifeste, et rend un niveau, un
budget et ses raisons, chacune avec `fichier:ligne` :

| Niveau | Ce qui suit | Budget adverse |
|---|---|---|
| **2** | relecture normale, puis passes adverses | **3** si concurrence ou temps **sous** entree tierce ou invariant ; **2** sinon |
| **1** | relecture normale seule | 0 |
| **0** | **les portes seules** — format, lint, typage, tests | 0 |

**La question qui trie : qui choisit la valeur qui arrive dans ce code, et que
fait-il en l'attendant ?** Sur onkyo-console, toutes les passes adverses qui ont
rendu du C0-C2 portaient sur l'un de ces signaux — jamais sur la taille du diff :

| Signal | Niveau | Le defaut qui l'a paye |
|---|---|---|
| `third-party-input` — octets du reseau, fichier, env, commande IPC, chaine du pair rendue dans le DOM | 2 | facteur 5 de `from_utf8_lossy` ; appairage dicte par un imposteur |
| `time` — echeance, `select!`, `sleep`, retry | 2 | echeance remise a zero a chaque annulation ; sonde jamais choisie |
| `concurrency` — `spawn`, verrous, canaux, atomiques | 2 | defauts 5 et 6 du sous-lot (b), vus par un seul banc multi-fils |
| `resource` — file, tampon, place, consommee au rythme d'un tiers | 2 | seize places gelees par un `Pong` toutes les trente secondes |
| `external-state` — fichiers, renommages, permissions, deux instances | 2 | temporaire du coffre detruit par une seconde instance |
| `memory` — `unsafe`, FFI | 2 | (pas encore paye ici ; C3 que seul l'UB revele) |
| `invariant`, `protocol` — **zones du manifeste seulement** | 2 | `\r` de configuration : deux trames a intervalle nul |
| `silence`, `conversion`, `panic`, `platform`, `logging` | 1 | du C3, que la relecture normale et le test de mutation rattrapent |

Trois regles de lecture :

- **Le signal se juge sur le code atteint, pas sur le fichier modifie.** Une
  ligne changee dans une fonction pure appelee par le decodeur sur des octets du
  pair est de niveau 2. La lexie ne le voit pas : c'est la zone du manifeste qui
  le porte. Une machine a etats de protocole est dans le meme cas — l'appairage
  (trois C1) ne sort qu'a 2 passes sans sa zone.
- **Le niveau est un plancher.** L'orchestrateur peut le relever en disant
  pourquoi ; il ne le baisse jamais en silence. Le baisser se demande a la
  personne, comme une porte sautee. Le depassement du budget s'annonce de meme.
- **La presentation vaut zero** — les portes compilent, typent et testent, et
  c'est tout. Ce zero est une hypothese : aucun lot d'interface n'a encore ete
  relu en adverse. La seule porte de risque d'une interface est une chaine
  choisie par un tiers qui atteint le DOM ou une commande IPC ; le script la
  classe en `third-party-input`.

**Le calibrage se fait par le registre.** Chaque lot y note le niveau predit a
cote de la classe la plus grave trouvee. Un C0-C2 sur un lot classe 0 ou 1 est
un **faux negatif** : il se corrige en ajoutant une zone au manifeste ou un
motif au script — jamais au cas par cas. Une passe adverse de niveau 2 qui ne
rend que du C6, deux lots de suite sur la meme zone, est un **faux positif** :
la zone se reexamine.

Une personne a qui l'on donne un nombre au depart ne decouvre pas le cout a la
fin. C'est la seule facon de rendre un desaccord sur le budget possible **avant**
qu'il soit depense.

## Le registre du lot

Un lot conduit par plusieurs agents perd ce que chacun a trouve, sauf si
l'orchestrateur le reporte a la main dans chaque cadrage. Il le fait mal, et il
est le seul a le porter.

**Un fichier par lot, hors du depot, que chaque agent complete et que chaque
cadrage cite au lieu de le reraconter.** Il porte :

- le **niveau predit par le triage** et la classe la plus grave trouvee — c'est
  le calibrage du triage ;
- les constats, **avec leur classe** et, a cote d'elle, **le nom de la porte qui
  l'aurait trouve — ou `aucune`**. C'est ce qui rend l'atelier capable de se
  corriger seul : au bout de quelques lots, la colonne `aucune` **est** la liste
  des portes a construire, et la colonne remplie est la preuve chiffree qu'une
  passe adverse a ete gaspillee. Elle ne coute rien — la classe est deja ecrite,
  on ajoute un nom ;
- **ce qui a ete attaque sans casser** — c'est ce qui autorise la passe suivante a
  ne pas y revenir, et c'est la moitie du rendement d'une relecture ;
- les affirmations refutees, avec leur mesure ;
- les **populations residuelles** laissees par chaque correctif ;
- les dettes de testabilite, et les bancs vacants connus.
- **la carte de lecture** : les fichiers et les symboles que le lot touche, avec
  `fichier:symbole` et une ligne de role chacun. Le premier agent qui a explore
  l'ecrit ; les suivants la lisent au lieu de reexplorer. Mesure : un agent sans
  carte fait vingt-cinq lectures a l'aveugle, chacune un tour au prix de tout
  son contexte.

Cout : une lecture de fichier. Ce qu'il achete : aucun agent ne redecouvre, aucun
ne reattaque ce qui a deja tenu, et une passe qui aurait du chercher se contente
de verifier. C'est le levier qui rend une passe plus riche **sans l'allonger**.

## Le cout d'un chantier, et ou il se trouve

**Mesure faite sur douze sessions d'un depot reel** (onkyo-console, tarif API
public) : 207 sous-agents pour 819 $, et 520 $ d'orchestrateur en plus. Le poste
n'est ni dans les rapports ni dans les sorties d'outils, deja filtrees : **62 %
du cout est la relecture du contexte a chaque tour, 35 % sa reecriture quand le
cache expire.** Le prix d'un travail est donc **tours × taille du contexte**, et
chaque levier ci-dessous agit sur l'un ou l'autre.

Deux faits de fonctionnement a connaitre :

- **le cache d'un sous-agent vit cinq minutes, celui de la session principale une
  heure.** Passe ce delai sans tour, le tour suivant reecrit tout le contexte a
  1,25 fois (2 fois pour l'heure) le prix d'entree, au lieu de le relire a 0,1 ;
- **un tour d'orchestrateur est le plus cher du chantier** : a 500k de contexte,
  il coute cinq fois un tour d'agent a 100k.

Les leviers, par effet mesure :

**1. Ne pas relancer un agent qui a rendu — 30 % de la facture mesuree.** Voir
« Relancer un agent ou en ouvrir un neuf » : une relance de testeur a coute en
moyenne plus que son premier mandat entier.

**2. L'orchestrateur ne travaille pas lui-meme, et ne vit pas plus d'un lot —
39 %.** Voir « Ce que coute l'orchestrateur ».

**3. Le nombre de tours.** Mesure : 77 tours par testeur, 57 par implementeur, un
seul appel d'outil par tour dans plus de 90 % des cas. Un lot bien cadre en
demande une vingtaine. Deux causes, deux remedes : les lectures une par une — les
agents portent la regle de les regrouper — et l'exploration a l'aveugle — c'est la
**carte de lecture** du registre qui la supprime.

**4. La taille des sorties d'outils** — multipliee par le nombre de tours
restants. Aucune commande ne deverse sa sortie brute, et les tests passent par
`atelier-tests.py`. Ce levier est tenu : mesure, un agent recoit de 25k a 40k
jetons de sorties sur tout son mandat.

**5. Les consignes de l'orchestrateur.** Une consigne precise ecrite en un tour
coute moins que dix tours d'exploration d'un agent, donc **ne l'amaigris pas au
detriment de la precision**. En revanche, **pointe les fichiers plutot que de
recopier leur contenu**, et ne redonne pas a un agent ce qu'il va lire de toute
facon.

## Relancer un agent ou en ouvrir un neuf

Relancer un agent qui a rendu son rapport (`SendMessage`) parait economique : il
« sait deja ». Mesure faite, c'est le poste le plus cher de l'atelier. Sur le meme
depot, 45 relances de testeurs ont coute 261 $ — 5,8 $ chacune, **plus que le
premier mandat entier de ces memes agents (3,8 $)**. Le testeur y etait repris
avec 277k de contexte en moyenne, souvent des heures apres son rapport, parfois
pour un lot nouveau :

- son cache avait expire : le premier tour reecrit 277k ;
- chaque tour suivant relit ces 277k, dont l'essentiel parle du travail d'avant ;
- un agent neuf part de 11k et lit ce dont il a besoin.

**La regle :**

- **Relance** seulement si les trois tiennent : moins de cinq minutes depuis son
  rapport (cache encore chaud), une suite courte — une dizaine de tours — et le
  **meme** travail (une precision, une question sur son rapport).
- **Sinon, un agent neuf**, cadre par le registre du lot : ce qu'il faut savoir
  du travail precedent y est, en quelques centaines de lignes au lieu de 277k.
- **Jamais de relance pour un lot nouveau.** C'est la que la facture explose : le
  contexte du lot precedent est integralement repaye a chaque tour du suivant.

Un correctif apres relecture, sur le meme lot, des heures plus tard, releve du
second cas : agent neuf, registre a jour, carte de lecture.

## Un agent n'attend pas : le travail long tourne hors de lui

**Mesure du 22 au 25 septembre** (onkyo-console, 24 mandats de testeur, 105 $ —
le premier poste de l'atelier) : **25 $ de reecriture de cache** chez trois
testeurs, qui avaient lance un balayage de mutations puis l'avaient guette par
des boucles `until grep -q …; do sleep`. Chaque reveil tombait apres le delai de
cinq minutes et reecrivait 100k a 200k de contexte ; un seul de ces mandats a
coute 17,7 $. Le cout d'un test n'est jamais son execution — une machine le fait
pour rien —, c'est **l'agent qui le regarde tourner**.

La regle, avec le hook `bash_guard.py` pour garde-fou de dissuasion — il refuse les
formes connues, un agent qui veut le contourner y arrive :

- **un sous-agent ne lance que ce qui rend son verdict en quelques minutes** —
  bancs du delta, banc isole, passe bornee ;
- **les portes et le delta vont a `qa-runner`**, suite complete de porte comprise ;
- **le travail long hors porte** — passe de mutation, suite complete hors porte,
  balayage — **se lance par l'orchestrateur, en arriere-plan**
  (`run_in_background`), jamais par un sous-agent, que le reveil paierait d'une
  reecriture de contexte : il ne coute aucun jeton pendant qu'il tourne, et le
  harnais previent quand il se termine. Il ecrit
  un **verdict** (compte, rouges, survivants), pas un flot, dans un fichier ;
- **le verdict va a un agent neuf**, avec la carte de lecture — `mutant-dossier.py`
  pour des survivants —, jamais a l'agent qui a lance le travail et l'attendait.

Le garde refuse, dans un sous-agent d'un depot qui porte `.claude/project.json` :
une boucle qui guette une condition en dormant, un `sleep` d'une demi-minute ou
plus, `tail -f`, `inotifywait` ; au testeur, un balayage de mutations ; et, si le
depot a `atelier-tests.py`, une suite lancee nue sans cible ni filtre. Dans tout
depot, il refuse aussi un `rm` recursif sur la racine du depot, un de ses
ancetres, son `.git` ou `$HOME`, et un script hors du depot qui recoit l'un de ces
dossiers (sauf `.git`) en argument. Il dit a l'agent quoi faire a la place.

**Ne pas nourrir un mandat en cours.** Meme mesure : le testeur a 17,7 $ a recu
cinq messages de l'orchestrateur pendant son travail (« le contrat a change »,
« E1 et E2 sont corriges »), chacun apres une attente, chacun sur un contexte
deja lourd de ce qui ne tenait plus. Quand le contrat bouge sous un agent,
**laisse-le rendre ou arrete-le**, stabilise le contrat au registre, et ouvre un
agent neuf — meme regle que la relance.

## Ce que coute l'orchestrateur

L'orchestrateur a pese 39 % de la facture mesuree : des sessions de 430k a 963k de
contexte, dont une a 206 $ a elle seule, avec vingt expirations de cache d'une
heure — chacune a plus de 4 $, a 963k.

**Il ne fait pas le travail des agents, meme « pour verifier ».** Mesure : 87
`cargo test`, 71 portes et 204 lectures de code lancees par l'orchestrateur
lui-meme, chaque fois un tour au prix de tout son contexte. Un passage de
`qa-runner` en `haiku` coute de l'ordre de 0,03 $ ; un tour d'orchestrateur a
500k, 0,25 $. Donc :

- **les portes et les tests se deleguent toujours a `qa-runner`** — y compris la
  verification qu'un agent n'a pas menti sur son vert ;
- **l'orchestrateur localise, il ne lit pas** : `grep -n`, `git diff --stat`,
  `git log --oneline` pour cadrer ; lire des corps de fonction pour juger du code
  est le travail d'un agent ;
- **les rapports se lisent une fois**, et ce qui en compte va au registre — pas
  une seconde lecture de la sortie de l'agent.

**Une session par lot.** L'etat qui doit survivre au lot vit dans le suivi et
dans le registre, pas dans le contexte de la session. Quand un lot est fusionne,
le compte rendu se termine par l'invitation a ouvrir une session neuve
(`/clear`) pour le suivant — l'orchestrateur ne peut pas vider son propre
contexte, la personne si. Meme regle au retour d'une longue pause sur une
session deja lourde : le premier message paierait la reecriture de tout.

## La verification par concentration et isolement, sans la payer au prix fort

Le protocole en trois passes (concentration, `--test-threads 1`, isolement banc
par banc) a trouve trois bancs vacants dans ce depot, chacun revele par un mode
different. **Il ne se supprime pas** — mais il s'execute en **une** commande par
passe, pas une par banc :

```sh
# isolement : chaque banc seul, une seule sortie, silencieuse si tout passe
cargo test -p <paquet> --lib -- --list 2>/dev/null | sed -n 's/: test$//p' \
  | while read -r b; do
      cargo test -p <paquet> --lib "$b" -- --exact >/dev/null 2>&1 \
        || echo "ROUGE ISOLE : $b"
    done
```

Une boucle qui n'affiche que les rouges coute quelques centaines de jetons ; la
meme verification en soixante-treize appels d'outil en coute cent fois plus, pour
la meme information.

Et elle se porte **aux unites du delta**, pas au projet :
`atelier-tests.py delta --list` donne les paquets concernes. Isoler neuf cents
bancs pour un lot qui en touche soixante, c'est la meme erreur que relancer la
suite a chaque iteration, multipliee par le nombre de bancs.

### Trier les survivants d'une passe de mutation

Une passe complete rend des dizaines de survivants. Les trier coute des jetons de
testeur, et ces jetons partent a **chercher** : mesure du 2026-09-25, cinq tours
par mutant, la plupart pour retrouver le code autour de la position et le montage
des bancs voisins. Quatre regles :

1. **Le dossier se prepare par script, pas par l'agent.**
   `tools/mutant-dossier.py <missed.txt> <motif>...` extrait pour chaque
   survivant la ligne mutee dans sa fonction, les bancs qui appellent deja cette
   fonction et un **pre-tri** (« probable equivalent » pour un affichage, un
   journal, une condition qui ne garde qu'un journal ; « needs check » pour un
   affichage dont le type est nomme dans une autre caisse ; « must kill » sinon),
   plus les caracteristiques sous lesquelles le fichier seul se compile. Zero
   jeton de modele. L'orchestrateur le joint a la consigne ; le testeur ne refait
   pas la recherche.
2. **Un lot par unite, de vingt a trente survivants.** Le testeur apprend une
   fois les conventions de bancs de l'unite (verrous, faux pairs, temps virtuel).
   Plus petit, on repaie cet apprentissage ; plus gros, le contexte enfle et
   chaque tour relit tout. **Un seul agent pour toute la passe est la pire
   forme** : le cout croit comme tours x contexte.
3. **Trois issues, jamais une quatrieme** : tue (un banc), equivalent (l'argument
   cite la ligne qui rend la difference inobservable — « peu probable » n'en est
   pas un), doute sur la production (rapporte, pas corrige).
4. **La machine verifie, pas l'agent.** Une passe **bornee** aux fichiers du lot
   (quelques minutes, zero jeton) confirme les kills ; **une** passe complete a
   la fin, seule sur la machine — la charge d'agents concurrents fait echouer des
   bancs temporels et fabrique de faux CAUGHT —, est la seule qui fonde les
   acceptations.

**Un mutant isole se verifie par script, pas par un agent.** Savoir si un banc
mord sur une ligne precise — un survivant a confirmer, du Python sans passe de
mutation — coutait une dizaine de tours de qa-runner (muter, lancer, lire,
restaurer). `tools/spot-mutant.py <fichier>:<ligne> '<remplacement>'
[--suite NOM] [-- filtre]` le fait dans une copie temporaire du depot, jamais
dans le depot : temoin d'abord (la meme suite sur la copie non mutee doit etre
verte), puis le mutant, la suite etant choisie par le delta d'`atelier-tests.py`
comme a la porte, et le verdict rendu par une copie non mutee
d'`atelier-tests.py`. Un `SURVIVED` n'est rendu qu'apres un **temoin negatif** :
la cible remplacee par une ligne de rebut (que Python, JSON, TOML, INI et le
shell refusent, mais pas YAML ni les formats de texte libre) doit faire tomber
au moins un banc nomme (sinon la suite ne lit pas le fichier de la copie —
chemin absolu, installation editable —, n'y cherche qu'un motif absent, ou le
format accepte ce contenu) ; il prouve qu'un banc lit la copie, pas que les
bancs utiles l'exercent. Les entrees de PYTHONPATH sous l'origine sont
renvoyees vers la copie. `--no-negative-control` le saute et le dit (`SURVIVED` non
confirme : pour lint, grep, forme `generic`). Une cible qui figure dans la
commande de la suite (script lance par elle) est refusee, exit 2. Il rend une
ligne : `KILLED by N test(s): …` ou `KILLED (…)` (exit 0), `SURVIVED` (exit 1), ou
`NOTHING TO RUN` / `CONTROL RED` / `ERROR` (exit 2, ni l'un ni l'autre :
atelier-tests sans verdict, 0 banc reussi ni echoue, selections differentes
entre temoin et mutant, comptes incoherents, cible executee par la commande de la suite (script-enveloppe), temoin negatif vert, sans banc nomme ou sans verdict, erreur
interne) ; aussi exit 2, sur stderr : une ecriture que la garde refuse (un
dossier du depot remplace par un lien) ou une cible modifiee pendant la
copie — relancer une fois l'edition finie. La sortie brute va a `<git-dir>/atelier/spot-mutant.<pid>.log`
(un journal par lancement, non purge ; `<git-dir>` = `.git`, ou le dossier du
worktree).
**L'orchestrateur le lance en arriere-plan** (`run_in_background`) — il dure ce
que durent deux passages de la suite, trois pour un survivant — et le
verdict va a l'agent neuf qui en a besoin. Rust : `cargo mutants --file <f> --re <motif>` couvre deja le besoin.

**Un plafond d'appels ecrit dans la consigne ne tient pas**, et le compte que
l'agent en rend n'est pas fiable (annonce « ~25 », mesure 69). Le cout se lit
dans la notification de fin de l'agent, pas dans son rapport. Ce qui le fait
baisser, c'est de retirer a l'agent ce qu'il aurait a chercher.

## Ce qui n'est jamais une economie

Sauter un mandat, reduire un rapport, se passer d'une relecture, ou faire soi-meme
ce qui revient a un agent. Le cout d'un defaut trouve trois lots plus tard depasse
de loin celui d'un agent de plus — ce depot en a la trace : trois fois le meme
defaut par la meme asymetrie, et chaque tour l'a rendu plus cher a corriger.
