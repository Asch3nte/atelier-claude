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
`modeles/CLAUDE-atelier.md`.

## Le manifeste

Tout projet de l'atelier porte un `.claude/project.json`. **C'est la seule source
de verite sur les commandes du projet.** Aucun agent ne doit deviner la stack,
inferer un gestionnaire de paquets, ni coder en dur `cargo test` ou `pytest`.

```json
{
  "nom": "onkyo-console",
  "stack": ["rust", "typescript"],
  "racine_tests": "src-tauri/tests",
  "commandes": {
    "install":     "npm ci && cargo fetch",
    "format":      "cargo fmt --all && npx prettier --write .",
    "format:check":"cargo fmt --all -- --check && npx prettier --check .",
    "lint":        "cargo clippy --all-targets -- -D warnings && npx eslint .",
    "test:delta":  "python3 .githooks/atelier-tests.py delta",
    "test":        "python3 .githooks/atelier-tests.py complet",
    "couverture":  "cargo llvm-cov --summary-only",
    "build":       "npm run tauri build",
    "run":         "npm run tauri dev"
  },
  "portes": {
    "pre-commit": ["format:check", "lint", "test:delta"],
    "pre-push":   ["test"],
    "ci":         ["format:check", "lint", "test", "couverture"]
  },
  "tests": {
    "complet": "cargo test --workspace --no-fail-fast",
    "delta":   "cargo test --no-fail-fast {cibles}",
    "sortie":  "cargo",
    "unites": {
      "crates/onkyo-protocole/": "-p onkyo-protocole",
      "crates/onkyo-client/":    "-p onkyo-client",
      "src-tauri/":              "-p onkyo-console",
      "src/":                    null
    },
    "tout_si": ["Cargo.toml", "Cargo.lock"],
    "ignorer": ["*.md", "docs/", ".claude/", ".githooks/", ".github/"]
  },
  "domaine": "docs/DOMAINE.md",
  "invariants": [
    "Une seule connexion eISCP pour tout le processus",
    "Au moins 50 ms entre deux trames envoyees a l'ampli"
  ]
}
```

### Regles de lecture

- Une cle de `commandes` absente signifie **que cette etape n'existe pas** sur ce
  projet. Ne pas la remplacer par une valeur devinee : la sauter et le dire.
- Une porte ne nomme que des cles de `commandes`. Une porte qui reference une cle
  absente est une erreur de manifeste, pas une invitation a improviser.
- `invariants` sont des contraintes **non negociables**, generalement decouvertes
  a la dure. Les violer est un defaut de correction, pas une question de style.
- `domaine` pointe vers le document qui porte la connaissance metier. C'est la
  matiere de l'agent `expert-domaine`.
- `tests` porte les commandes **nues** de la suite et la carte des unites ;
  `commandes.test` et `commandes["test:delta"]` passent par le script qui la lit.
  Voir « Les tests » ci-dessous.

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
TESTS delta : FAIL — 212 reussis, 2 echec(s), 0 ignore(s) (1.6s)
  ✗ essai::un_banc_rouge  [onkyo_protocole, unittests src/lib.rs]
      crates/onkyo-protocole/src/lib.rs:138:26
      assertion `left == right` failed: le compte est faux
  selection : 4 fichier(s) depuis main@0385a60 → -p onkyo-protocole
  journal   : .git/atelier/tests-delta.log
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
| `complet`, `rapide`, … | commandes nues ; `atelier-tests.py <cle>` lance la cle de ce nom |
| `delta` | gabarit ; `{cibles}` recoit les cibles des unites touchees, `{fichiers}` les fichiers eux-memes (pour `jest --findRelatedTests`, `vitest related`) |
| `sortie` | forme a lire : `cargo`, `pytest`, `go`, `generique` |
| `unites` | prefixe de chemin → cible ; le plus long gagne. `null` : unite sans tests, dite comme telle |
| `tout_si` | fichiers dont la modification concerne tout le monde — le delta devient complet |
| `ignorer` | fichiers qui ne demandent aucun test |
| `branche_principale` | base du delta, `main` par defaut |

**Un fichier touche que rien ne rattache fait basculer le delta en complet**, et
le script le dit. C'est volontaire : le cote sur, et un message qui fait completer
la carte au lieu de payer la suite en silence.

### Quelle suite, quand

| Qui | Lance | Pourquoi pas plus |
|---|---|---|
| `implementeur`, `testeur` en boucle | `delta`, filtre au besoin (`-- <nom>`) | le reste du projet n'a pas bouge |
| porte `pre-commit` | `delta` | idem, et elle tourne a chaque commit |
| porte `pre-push`, CI | `complet` | **le jalon** : une fois par lot pousse |
| orchestrateur, hors jalon | `complet`, avec sa raison | lot qui change le comportement d'une interface consommee ailleurs |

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
| `testeur` | ecrit les tests, ne touche pas a l'implementation — qui a ecrit un defaut ecrit un test qui passe malgre lui | `opus` |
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
5. relecture normale, puis `relecteur-hostile`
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

### Une echelle qui ne decline pas est un signal d'erreur, pas de recidive

C'est ce que « maximum N passes » rate entierement. Si la passe suivante rend la
**meme classe** que la precedente, cela ne veut pas dire « continue » : cela veut
dire que **le correctif attaque le mauvais niveau**. La reponse est de remonter a
la personne, pas de reboucler. Le bouclage a classe constante est le mode d'echec
couteux de ce mode de travail — il ressemble a de la rigueur et n'en est pas.

### Le budget de passes s'annonce avant, pas apres

L'orchestrateur declare, **avant de commencer**, ce que le lot vaut en passes
adverses, d'apres ce qu'il touche : concurrence sous invariant, trois ; entree
externe, deux ; presentation qu'une porte compile et qu'un oeil relit, zero. Le
depassement s'annonce a la personne, exactement comme une porte sautee.

Une personne a qui l'on donne un nombre au depart ne decouvre pas le cout a la
fin. C'est la seule facon de rendre un desaccord sur le budget possible **avant**
qu'il soit depense.

## Le registre du lot

Un lot conduit par plusieurs agents perd ce que chacun a trouve, sauf si
l'orchestrateur le reporte a la main dans chaque cadrage. Il le fait mal, et il
est le seul a le porter.

**Un fichier par lot, hors du depot, que chaque agent complete et que chaque
cadrage cite au lieu de le reraconter.** Il porte :

- les constats, **avec leur classe** ;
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
`atelier-tests.py delta --liste` donne les paquets concernes. Isoler neuf cents
bancs pour un lot qui en touche soixante, c'est la meme erreur que relancer la
suite a chaque iteration, multipliee par le nombre de bancs.

## Ce qui n'est jamais une economie

Sauter un mandat, reduire un rapport, se passer d'une relecture, ou faire soi-meme
ce qui revient a un agent. Le cout d'un defaut trouve trois lots plus tard depasse
de loin celui d'un agent de plus — ce depot en a la trace : trois fois le meme
defaut par la meme asymetrie, et chaque tour l'a rendu plus cher a corriger.
