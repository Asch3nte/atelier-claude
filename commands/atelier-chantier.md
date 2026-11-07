---
description: "Pipeline complet sur un lot de travail : cadrage, code, tests, portes, relectures, suivi"
argument-hint: "<description du lot>"
allowed-tools: ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Task"]
---

# Chantier

Lot demande : "$ARGUMENTS"

Charge la skill `atelier` pour la convention, puis conduis le lot de bout en bout.
Tu orchestres — tu ne fais pas le travail des agents a leur place.

## Avant de commencer

Verifie que `.claude/project.json` existe. Sinon, propose `/atelier-init`.

**Cadre le lot.** S'il est trop gros pour tenir en une relecture, decoupe-le et
annonce le decoupage. Un lot qui touche quinze fichiers ne sera pas relu
serieusement — c'est ainsi que les defauts passent.

**Annonce le budget de passes adverses avant de commencer** — lu, pas estime :
`python3 "${CLAUDE_PLUGIN_ROOT}/outils/triage-risque.py"` rend le niveau du lot
(0 : les portes seules ; 1 : relecture normale ; 2 : relecture normale puis
adverse, budget 2 ou 3) et ses raisons. Relance-le sur le diff reel apres
l'etape 2 : le cadrage predit, le code tranche. Tu peux relever le niveau en
disant pourquoi, jamais le baisser sans la personne. Le depassement s'annonce
comme une porte sautee. Une personne a qui l'on donne un nombre au depart ne
decouvre pas le cout a la fin. La grille et ses raisons : skill `atelier`,
« Le budget de passes se lit ».

**Ouvre le registre du lot** — un fichier hors du depot que chaque agent complete
et que chaque cadrage cite au lieu de le reraconter : les constats avec leur
classe, ce qui a ete attaque sans casser, les affirmations refutees, les
populations residuelles, les dettes de testabilite. C'est ce qui evite qu'un agent
redecouvre ce qu'un autre a deja etabli, et c'est toi qui le portes.
Il porte aussi la **carte de lecture** : fichiers et symboles du lot, une ligne
de role chacun. Chaque cadrage la cite — c'est ce qui fait qu'un agent lit
vingt fois au lieu d'explorer quatre-vingts.

## Le modele, a chaque appel

**C'est toi qui choisis le modele de chaque agent, pas son frontmatter.** Le
frontmatter porte le defaut du mandat ; toi seul connais la tache. La skill
`atelier` porte la regle — la question qui tranche est « si cet agent se trompe,
qu'est-ce qui le rattrape, et quand ? », et l'effort, lui, n'est **pas** reglable
a l'appel.

Annonce le modele retenu pour chaque agent, et **la raison des qu'elle s'ecarte
du defaut**. Un ecart silencieux est aussi opaque qu'une etape sautee en silence.

## L'ordre

1. **`expert-domaine`** — si le lot touche au coeur du domaine ou a un invariant.
   Sautable sur un lot purement technique ; dis-le quand tu le sautes.
   Defaut `opus` : son verdict n'est rattrape par aucune porte.

2. **`implementeur`** — ecrit le code de production. Donne-lui le lot cadre, les
   invariants applicables et ce que l'expert a dit.
   Defaut `opus`. `sonnet` suffit quand le lot est **mecanique et deja cadre**
   (renommage, portage d'un motif existant, cablage sans decision).

3. **`testeur`** — ecrit les tests. Donne-lui **le contrat attendu**, pas
   l'implementation : c'est ce qui empeche le test d'epouser le defaut.
   Defaut `sonnet`, `opus` sur echec constate. Ne descends pas sous `opus` sur
   une suite **parallele** ou sur du code concurrent : c'est la que les tests
   faux sont les plus couteux, parce qu'ils passent.

4. **`qa-runner`** — porte `pre-commit`. Si elle echoue, retour a l'etape 2 avec
   les faits. Ne passe pas a la relecture sur du code qui ne compile pas.
   Ses tests sont ceux du **delta** : les unites que le lot touche, pas le
   projet. La suite complete est un **jalon** — voir plus bas.
   Defaut `haiku`, et il n'y a pas de raison d'en changer : il execute des
   commandes du manifeste et recopie des sorties.

5. **Relecture normale** — **sautee au niveau 0** : les portes de l'etape 4
   suffisent, et le compte rendu le dit. Sinon `pr-review-toolkit:code-reviewer`, et
   `pr-review-toolkit:silent-failure-hunter` si le lot touche a de la gestion
   d'erreur.
   Defaut `sonnet` : ce qu'elle manque, la relecture hostile qui suit est la pour
   le trouver — c'est exactement le cas « quelque chose le rattrape ». Mesure :
   ~0,9 $ l'appel contre ~1,7 $ en `opus`, pour une relecture qui n'est pas la
   derniere ligne de defense. `opus` quand aucune passe hostile ne suivra.

6. **`relecteur-hostile`** — apres la relecture normale, jamais avant : il
   cherche ce qu'elle a manque. **Au niveau 2 du triage seulement**, dans le
   budget annonce — c'est la que les passes ont trouve du C0-C2 : reseau,
   concurrence, temps, entrees externes, protocole, ressources limitees.
   Defaut `opus` en effort `xhigh`. `fable` seulement apres un premier passage
   qui n'a rien trouve sur du code que tu soupconnes encore — et en allegeant sa
   consigne, ses listes ordonnees lui nuisent. Voir la skill `atelier`.

   **Combien de passes ?** Pas un nombre fixe, et pas « tant qu'on trouve » : la
   **classe** du constat le plus grave de la derniere passe. C0-C2, une passe de
   plus, portee au **delta du correctif** et non au lot entier ; C3, une passe sur
   le delta seul ; C4-C6, on corrige et on clot sans passe adverse. L'echelle est
   dans la skill `atelier`.
   **Si la classe ne decline pas d'une passe a l'autre, ne reboucle pas.** Ce
   n'est pas que le code resiste, c'est que le correctif attaque le mauvais
   niveau — et cela se remonte a la personne, pas a un agent de plus.

7. **`claude-security`** — si le lot touche a une entree externe, a des secrets,
   a de l'authentification ou a du reseau.

8. **`scribe`** — met `RESTE_A_FAIRE.md` a jour. Une entree ne s'archive
   qu'une fois le travail termine, valide **et** fusionne — donc pas encore ici
   si le lot n'est pas merge. Archiver, c'est la sortir du fichier actif vers
   `RESTE_A_FAIRE.archive.md`, par ajout seul ; l'archive ne se relit pas.
   Defaut `sonnet`. Monte a `opus` quand trancher ce qui est reellement fait
   demande de **lire le code** — un lot dont tu ne sais pas dire toi-meme ce qui
   a fusionne.
   **Mais ne monte pas le modele pour corriger un suivi qui a derive** : c'est le
   reflexe naturel et il vise a cote. Le mode de panne mesure de ce mandat est
   **mecanique** — l'etat ecrit dans le corps de l'entree et jamais dans son
   marqueur — et un modele plus cher ne le corrige pas. Ce qui le corrige est le
   controle d'une ligne que porte la definition du `scribe`. **Exige-le au
   rapport** : il doit ressortir vide, et son silence est ce qui te dit que le
   fichier est juste.
   Corollaire a connaitre : la regle « monte quand ca a diverge » ne peut pas se
   declencher toute seule, puisqu'il faut avoir audite le fichier pour savoir
   qu'il a diverge. **L'audit ne se delegue pas au `scribe`** — qui a ecrit une
   entree fausse la relit sans la voir. Quand le doute porte sur la fiabilite du
   suivi lui-meme, c'est un regard exterieur qu'il faut, en lecture seule.

9. **Commit** — seulement si les portes passent et si les relectures n'ont rien
   laisse d'ouvert. Ne commite pas sans qu'on te le demande.

## Relancer un agent, ou en ouvrir un neuf

**Par defaut, un agent neuf.** Un agent qui a rendu son rapport porte tout son
mandat dans son contexte ; le relancer, c'est repayer ce contexte a chaque tour
de la suite — et, passe cinq minutes, le reecrire en entier d'abord. Mesure faite :
une relance de testeur coutait plus que son premier mandat entier.

Relance (`SendMessage`) seulement si les trois tiennent : **moins de cinq minutes**
depuis son rapport, une suite **courte** — une dizaine de tours —, et le **meme**
travail. Jamais pour un lot nouveau, jamais pour « tester les correctifs de la
relecture » des heures plus tard : agent neuf, registre a jour, carte de lecture.

## Le travail long ne s'attend pas dans un agent

Les portes et le delta vont a `qa-runner`, suite complete de porte comprise. Le
travail long hors porte — passe de mutation, suite complete hors porte, balayage —,
**tu le lances toi-meme en arriere-plan** (`run_in_background`), un tour, et tu ne
lis que le verdict qu'il ecrit. Pendant qu'il tourne, rien ne se paie ; le harnais
te previent a la fin. Le verdict part ensuite a un agent **neuf**. Un sous-agent qui guette
un travail long paie une reecriture de tout son contexte a chaque reveil — le
hook `garde_bash.py` le lui refuse.

Et **n'envoie pas de changement de contrat a un agent en plein travail** :
laisse-le rendre ou arrete-le, mets le contrat a jour au registre, agent neuf.

## Ce que tu ne fais pas toi-meme

Ton contexte est le plus gros du chantier, donc chacun de tes tours est le plus
cher. Mesure faite : des orchestrateurs ont lance eux-memes des dizaines de
passages de tests, de portes et de lectures de code, chacun au prix de tout leur
contexte.

- **Portes et tests : `qa-runner`, toujours** — y compris pour verifier le vert
  qu'annonce un agent. C'est son mandat, en `haiku` : un passage complet y coute
  moins qu'un seul de tes tours.
- **Tu localises, tu ne lis pas** : `grep -n`, `git diff --stat`, `git log
  --oneline` suffisent a cadrer. Juger un corps de fonction revient a un agent.
- **Un rapport se lit une fois** ; ce qui en compte va au registre.

## La suite complete est un jalon

Dans la boucle — implementeur, testeur, porte `pre-commit` —, on ne lance que le
**delta** : les unites que le lot touche, par `atelier-tests.py delta`. La suite
complete tourne a la porte `pre-push` et en CI, donc **une fois par lot pousse**,
pas une fois par iteration. Ne la demande pas a un agent « pour etre sur » :
c'est le reflexe que cette regle retire, et le `pre-push` la lancera de toute
facon.

Demande-la avant le push dans deux cas seulement, et dis pourquoi :

- le testeur signale que le lot change le **comportement** d'une interface que
  d'autres unites consomment — une rupture de signature, `lint` l'a deja
  attrapee ; un changement de sens, seuls les bancs des consommateurs le voient ;
- tu t'appretes a conduire plusieurs lots empiles sans pousser entre eux.

Si le delta s'escalade tout seul en `COMPLET` a chaque lot, c'est que
`tests.unites` du manifeste est incomplete : fais-la completer, sinon l'economie
n'existe que sur le papier.

## Ce qui compte dans ton compte rendu

Ce qui a ete fait, ce que chaque relecture a trouve, **ce qui reste ouvert**, et
toute etape que tu as sautee avec sa raison. Une etape sautee en silence est le
seul vrai echec de ce pipeline.

**Et quand le lot est fusionne, termine par l'invitation a ouvrir une session
neuve (`/clear`) pour le lot suivant.** Tout ce qui doit survivre est dans le suivi
et le registre ; le reste du contexte, le lot suivant le paierait a chaque tour.
Mesure faite : des sessions portees sur plusieurs lots ont atteint 963k de
contexte, et chaque retour apres une pause d'une heure y coutait plus de 4 $
avant le moindre travail.
