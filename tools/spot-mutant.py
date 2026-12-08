#!/usr/bin/env python3
"""Mutant ponctuel : une ligne mutee, la suite de son unite, un verdict.

    mutant-ponctuel.py <fichier>:<ligne> '<remplacement>' [--suite NOM]
                       [--delai S] [--sans-temoin] [--sans-temoin-negatif]
                       [-- filtre...]

    <fichier>:<ligne>  la ligne a muter (1-indexee), chemin relatif au
                       repertoire courant, dans le depot
    <remplacement>     remplace la ligne entiere ; s'il ne commence pas par un
                       blanc, l'indentation de la ligne d'origine est gardee
    --suite NOM        forme a suites du manifeste : ne lance que cette suite
    --delai S          au-dela, le mutant est TUE par delai ; defaut : 10 fois
                       la duree du temoin, 60 s au moins (600 s sans temoin)
    --sans-temoin      saute le passage temoin, et le dit
    --sans-temoin-negatif  saute le temoin negatif apres un SURVIT, et le dit :
                       SURVIT non confirme (suites lint/grep/generique, qui
                       lisent la copie sans rougir sur un contenu illisible)
    -- filtre          ajoute a la commande de tests (un nom de banc)

Lance depuis n'importe ou dans un depot qui porte .claude/project.json et
.githooks/atelier-tests.py. Le depot n'est jamais modifie : tout se passe dans
une copie temporaire (fichiers suivis et non suivis non ignores, dans leur etat
du disque), supprimee dans tous les cas, interruption comprise. Toute ecriture
dans la copie passe par une seule garde, qui refuse (exit 2, avant d'ecrire)
d'ecrire au-dela d'un lien symbolique ou hors de la copie. La copie est
`git init`-ee pour que `atelier-tests.py delta` choisisse la suite comme la
porte ; elle recoit de l'origine `info/exclude` et `core.quotePath`. Les
verdicts sont rendus par une copie d'atelier-tests.py prise avant la
mutation, hors de l'arbre : muter le runner ne le fait pas juger son propre
mutant. Seule ecriture dans le depot : le journal
<git-dir>/atelier/mutant-ponctuel.<pid>.log (un par lancement : deux lancements
concurrents ne s'ecrasent pas ; les anciens ne sont pas purges), qui recoit la
sortie brute.

Le temoin. La copie porte deux commits : le premier sans le fichier cible, le
second avec, tel quel. Temoin et mutant lancent la meme commande,
`atelier-tests.py delta --depuis HEAD~1` ; c'est atelier-tests qui choisit la
suite, pas ce script. Les fichiers touches sont le fichier cible dans les deux
cas, a condition que la suite du temoin n'ait rien laisse que le retour au
commit temoin n'efface : ce n'est pas garanti, c'est verifie — la selection
(`--liste`) est prise avant chaque passage, et des selections differentes
s'arretent en exit 2. Un temoin rouge s'arrete la : un rouge preexistant
ferait un faux TUE. La cible relue dans la copie doit etre celle qui a ete
mutee : modifiee pendant la copie, exit 2.

Le temoin negatif, seulement apres un SURVIT : la cible de la copie remplacee
par une ligne de rebut que Python, JSON, TOML, INI et le shell refusent (verifie,
Python 3.14) mais que YAML accepte (verifie avec yaml.safe_load) et que les
formats de texte libre (Markdown, gabarits, CSV, .env) ne rejettent pas ; meme
selection. Une suite qui reste verte ne lit pas le fichier de la copie (elle
charge l'origine par un chemin absolu, une installation editable), n'y cherche
qu'un motif absent, ou le format de la cible accepte ce contenu : son SURVIT ne
prouve rien, exit 2. Rouge, il faut en plus qu'au moins un banc nomme (ligne
`✗`) tombe, sinon exit 2 : une etape qui lit la copie sans l'exercer
(`compileall`, lint) ferait rougir la suite sans qu'aucun banc utile ne lise la
cible. Un negatif rouge prouve qu'au moins un banc lit la copie, pas que les
bancs qui tueraient le mutant l'exercent ; la sortie nomme les bancs tombes.
Les entrees de PYTHONPATH qui menent sous l'origine sont renvoyees vers la
copie ; une installation non editable (code copie dans site-packages) reste hors
d'atteinte.

La commande de la suite (`--liste`, ligne `commande`) ne doit pas executer la
cible : premier mot d'un segment, argument d'un interpreteur (`uv run` /
`poetry run` sautes), ou cible a shebang / bit executable nommee dans la
commande ; un script ainsi lance serait l'enveloppe du verdict, muter
l'enveloppe change ce qui est juge, exit 2 (decoupage illisible : exit 2). Une
cible seulement lue (grep, lint) n'est pas refusee ; residu : cible lancee
indirectement (Makefile, tox.ini, conftest.py). Exit 2 aussi quand les comptes
du verdict se contredisent (PASS avec des echecs) ou que le mutant n'a plus de
compte reconnu alors que le temoin en avait un : un SURVIT ne s'etablit pas sur
un verdict illisible.

Pourquoi il existe. Verifier qu'un banc mord coutait une dizaine de tours de
qa-runner (muter, lancer, lire, restaurer). Ici c'est un appel, que
l'orchestrateur lance en arriere-plan sans payer de jeton pendant qu'il tourne.
Python surtout : pour Rust, `cargo mutants --file F --re MOTIF` couvre deja le
besoin.

Verdicts, premiere ligne de la sortie standard :
    TUE par N banc(s) : a, b, c         exit 0
    TUE (delai depasse : S s)           exit 0
    TUE (la suite ne se lance pas : …)  exit 0
    TUE (rouge sans banc nomme : …)     exit 0 (code 1 et ligne TESTS … : FAIL,
                                        forme de sortie sans noms)
    SURVIT                              exit 1 (temoin negatif rouge, banc nomme)
    RIEN A LANCER                       exit 2 (ni tue ni survivant)
    TEMOIN ROUGE / TEMOIN HORS DELAI    exit 2
    ERREUR — aucun verdict / aucun banc exit 2 (atelier-tests a plante, ou
                                        0 reussi et 0 echec, PASS ou FAIL : ni tue ni survivant)
    ERREUR — selections differentes    exit 2 (temoin et mutant, ou mutant et
                                        temoin negatif)
    ERREUR — temoin negatif vert / sans banc nomme / sans verdict
                                        exit 2 (le SURVIT n'est pas confirme)
    ERREUR — comptes incoherents        exit 2 (PASS avec echecs, ou compte du
                                        temoin reconnu et non celui du mutant)
Erreur d'usage, de manifeste ou d'environnement, cible dans la commande de la
suite, ecriture refusee par la garde, cible modifiee pendant la copie, et toute exception interne : exit 2,
sur stderr.
Interruption (SIGINT, SIGTERM, SIGHUP) : 128 + numero du signal.
"""

import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

PLANCHER_DELAI = 60
FACTEUR_DELAI = 10
# Sans temoin, rien a quoi mesurer la suite : un plafond large plutot que le
# plancher, qui ferait passer une suite lente pour un mutant TUE par delai.
DELAI_SANS_TEMOIN = 600
# `--liste` ne lance rien : quelques git diff et la lecture du manifeste.
DELAI_LISTE = 60
# Le contenu du temoin negatif : refuse par Python, JSON, TOML, INI et bash -n
# (verifie, Python 3.14) ; YAML l'accepte (yaml.safe_load, verifie) et les
# formats de texte libre aussi — la suite ne rougit que si elle lit la copie ET
# que son format le rejette.
TEMOIN_NEGATIF = b"<<<< mutant-ponctuel : temoin negatif >>>>\n"
# Le temps laisse au groupe pour sortir sur SIGTERM avant SIGKILL.
GRACE_SIGTERM = 3
MAX_NOMS = 10
SIGNAUX = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)

# Identite et reglages des commits de la copie, en ligne de commande : la
# configuration de l'usager n'est ni lue pour l'identite ni ecrite. Hooks
# coupes (un core.hooksPath global lancerait les portes de l'usager dans la
# copie), pas de signature, pas de conversion de fin de ligne.
GIT_COPIE = [
    "git",
    "-c",
    "user.name=mutant-ponctuel",
    "-c",
    "user.email=mutant-ponctuel@invalid",
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "core.autocrlf=false",
    "-c",
    "gc.auto=0",
    "--literal-pathspecs",
]

INTERPRETES = re.compile(r"(?:bash|sh|zsh|python[\d.]*|node|perl|ruby|source|\.)$")
SEPARATEURS = {"&&", "||", ";", "|", "&"}
TESTS_LANCES = re.compile(r"^TESTS \S+(?: \[[^\]]+\])? : (PASS|FAIL)\b")
RIEN_A_LANCER = re.compile(r"^TESTS \S+(?: \[[^\]]+\])? : RIEN A LANCER\b")
COMPTE_REUSSIS = re.compile(r" : (?:PASS|FAIL) — (\d+) reussis, (\d+) echec")
BANC = re.compile(r"^  ✗ (?P<nom>.+?)(?:  \[[^\]]*\])?$")
AUTRES = re.compile(r"^  … et (\d+) autre\(s\)")


class Refus(Exception):
    """Erreur d'usage, de manifeste ou d'environnement : exit 2."""


class Interruption(BaseException):
    """Un signal recu : remonte jusqu'au nettoyage, comme KeyboardInterrupt."""

    def __init__(self, numero):
        super().__init__(numero)
        self.numero = numero


def interrompre(numero, _cadre):
    raise Interruption(numero)


def git(*args, cwd=None):
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        raise Refus("git est introuvable") from None
    if r.returncode != 0:
        raise Refus(f"git {' '.join(args)} a echoue : {r.stderr.strip() or 'sans message'}")
    return r.stdout.strip()


def environnement_de_la_copie():
    """L'environnement des commandes lancees dans la copie, sans aucune variable
    GIT_*. Lance depuis un hook git, GIT_DIR ou GIT_INDEX_FILE designeraient le
    depot d'origine : un `git add` dans la copie ecrirait alors son index."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    # Sans cela, le .pyc du temoin (dans un __pycache__ ignore, donc survivant
    # a `clean -fd`) serait rejoue pour un mutant de meme taille ecrit dans la
    # meme seconde : meme cle de cache (mtime en s + taille). Source : repro du
    # registre atelier-claude-lot1-r6, constat 1 ; non relu dans CPython.
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def remapper_pythonpath(env, racine, copie):
    """Renvoie vers la copie chaque entree absolue de PYTHONPATH qui se resout
    sous l'origine : sinon la suite importerait le code de l'origine, et le
    temoin negatif (rouge par une etape qui lit la copie) confirmerait un faux
    SURVIT. Repro `f1_chaine.py banc` du registre atelier-claude-lot1-r6,
    constat B1. Une entree relative se resout deja depuis le cwd, la copie."""
    entrees = env.get("PYTHONPATH")
    if not entrees:
        return
    reel = os.path.realpath(racine)
    sortie = []
    for e in entrees.split(os.pathsep):
        if e and os.path.isabs(e):
            r = os.path.realpath(e)
            if os.path.commonpath([reel, r]) == reel:
                e = os.path.normpath(os.path.join(copie, os.path.relpath(r, reel)))
        sortie.append(e)
    env["PYTHONPATH"] = os.pathsep.join(sortie)


# ---------------------------------------------------------------- arguments


def lire_arguments(argv):
    """Rend (fichier, ligne, remplacement, suite, delai, sans_temoin,
    sans_negatif, filtre)."""
    positionnels, suite, delai, sans_temoin, sans_negatif, filtre = [], None, None, False, False, []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--":
            filtre = argv[i + 1 :]
            break
        if a in ("--suite", "--delai"):
            if i + 1 >= len(argv):
                raise Refus(f"{a} attend une valeur")
            valeur = argv[i + 1]
            if a == "--suite":
                suite = valeur
            else:
                try:
                    delai = float(valeur)
                except ValueError:
                    delai = -1.0
                if not delai > 0:
                    raise Refus(f"--delai attend un nombre de secondes positif, pas '{valeur}'")
            i += 1
        elif a == "--sans-temoin":
            sans_temoin = True
        elif a == "--sans-temoin-negatif":
            sans_negatif = True
        elif a in ("-h", "--aide", "--help"):
            raise Refus(__doc__.split("\n\n")[1])
        else:
            # Tout le reste est positionnel : un remplacement peut commencer
            # par un tiret (`-1`, `-x`).
            positionnels.append(a)
        i += 1
    if len(positionnels) != 2:
        raise Refus(
            "usage: mutant-ponctuel.py <fichier>:<ligne> '<remplacement>' "
            "[--suite NOM] [--delai S] [--sans-temoin] [--sans-temoin-negatif] [-- filtre...]"
        )
    position, remplacement = positionnels
    fichier, _, ligne = position.rpartition(":")
    if not fichier or not ligne.isdigit() or int(ligne) < 1:
        raise Refus(f"'{position}' : attendu <fichier>:<ligne>, ligne a partir de 1")
    return fichier, int(ligne), remplacement, suite, delai, sans_temoin, sans_negatif, filtre


# ---------------------------------------------------------------- mutation


def muter(contenu, numero, remplacement):
    """Rend (contenu mute, ligne d'origine, ligne mutee). Les lignes se
    decoupent sur \\n seul — `str.splitlines` couperait aussi sur \\x0c ou
    \\u2028, et la numerotation divergerait de celle des editeurs et des
    traces. Un \\r final (fin de ligne CRLF) est garde."""
    lignes = contenu.split("\n")
    nombre = len(lignes) - 1 if lignes[-1] == "" else len(lignes)
    if numero > nombre:
        raise Refus(f"ligne {numero} hors du fichier ({nombre} ligne(s))")
    origine = lignes[numero - 1]
    fin = "\r" if origine.endswith("\r") else ""
    origine = origine[: len(origine) - len(fin)]
    if remplacement[:1] in (" ", "\t"):
        mutee = remplacement
    else:
        mutee = re.match(r"[ \t]*", origine).group(0) + remplacement
    if mutee == origine:
        raise Refus(
            f"le remplacement est identique a la ligne {numero} : un mutant nul survit toujours"
        )
    lignes[numero - 1] = mutee + fin
    return "\n".join(lignes), origine, mutee


# ---------------------------------------------------------------- copie


def fichiers_du_depot(racine):
    """Suivis et non suivis non ignores, chemins relatifs a la racine. Un suivi
    efface du disque n'est pas rendu : la copie reproduit le disque."""
    r = subprocess.run(
        ["git", "-C", racine, "ls-files", "-z", "-co", "--exclude-standard"],
        capture_output=True,
        check=False,
    )
    if r.returncode != 0:
        raise Refus("git ls-files echoue : " + r.stderr.decode(errors="replace").strip())
    chemins = sorted({c for c in r.stdout.decode(errors="surrogateescape").split("\0") if c})
    return [c for c in chemins if os.path.lexists(os.path.join(racine, c))]


def garde(base, destination):
    """La seule porte de toute ecriture, creation ou suppression de ce script
    sous `base` (la copie, ou le dossier temporaire qui la contient) : rend
    `destination` si aucun de ses composants a partir de `base` — elle comprise
    — n'est un lien symbolique et si son parent resolu reste sous `base`
    resolu ; sinon Refus, avant que rien ne soit ecrit. Sans elle, un lien
    relatif recopie dans la copie (`vendor -> ../../../lib`) mene ailleurs que
    dans l'origine, et `makedirs`/`copy2` ecrivent a travers lui : repro
    `c0_lien.py` du registre atelier-claude-lot1-r6, constat A1, qui ecrasait
    un fichier de l'origine."""
    prefixe = base.rstrip(os.sep) + os.sep
    if not destination.startswith(prefixe):
        raise Refus(f"{destination} : ecriture refusee, hors de {base}")
    # Lexical, pas os.path.relpath : relpath normaliserait `a/../b` avant le
    # controle. La barre finale (`bac/`, depot imbrique liste par ls-files)
    # n'est pas un composant.
    parties = destination[len(prefixe) :].rstrip(os.sep).split(os.sep)
    if any(p in ("", os.curdir, os.pardir) for p in parties):
        raise Refus(f"{destination} : ecriture refusee, chemin non canonique")
    courant = base
    for partie in parties:
        courant = os.path.join(courant, partie)
        if os.path.islink(courant):
            raise Refus(
                f"{destination[len(prefixe) :]} : ecriture refusee, "
                f"{courant[len(prefixe) :]} est un lien symbolique — "
                "un dossier du depot remplace par un lien ? rien n'a ete ecrit"
            )
    reel = os.path.realpath(base)
    parent = os.path.realpath(os.path.dirname(destination.rstrip(os.sep)))
    if os.path.commonpath([reel, parent]) != reel:
        raise Refus(f"{destination} : ecriture refusee, le parent resolu sort de {base}")
    return destination


def copier(racine, fichiers, copie):
    """Recopie `fichiers` sous `copie`. Un lien reste un lien ; sa cible n'est
    jamais suivie a l'ecriture : chaque destination passe par `garde`, qui
    refuse d'ecrire au-dela d'un lien. Un repertoire liste (sous-module, depot
    imbrique) est recopie sans son .git."""
    for chemin in fichiers:
        source = os.path.join(racine, chemin)
        cible = garde(copie, os.path.join(copie, chemin))
        os.makedirs(os.path.dirname(cible) or copie, exist_ok=True)
        if os.path.islink(source):
            os.symlink(os.readlink(source), cible)
        elif os.path.isdir(source):
            shutil.copytree(source, cible, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        else:
            shutil.copy2(source, cible)


def git_copie(copie, env, *args, entree=None):
    r = subprocess.run(
        [*GIT_COPIE, *args],
        cwd=copie,
        env=env,
        input=entree,
        capture_output=True,
        check=False,
    )
    if r.returncode != 0:
        raise Refus(
            f"git {args[0]} dans la copie echoue : " + r.stderr.decode(errors="replace").strip()
        )
    return r.stdout.decode(errors="replace")


def preparer_copie(copie, env, fichiers, cible, branche, reglages):
    """Deux commits sur `branche` : sans la cible, puis avec. `git add -f` sur la
    liste exacte : un fichier suivi bien qu'ignore dans le depot d'origine doit
    l'etre aussi dans la copie. La copie recoit de l'origine ce qui change ce
    que le delta voit (constats A4 et A6 du registre) : ses exclusions
    personnelles (`info/exclude`, sinon un artefact de la suite ignore la
    seulement deviendrait un orphelin) et `core.quotePath` (sinon un nom non
    ASCII sort cite autrement que dans la porte)."""
    git_copie(copie, env, "init", "-q", "-b", branche)
    if reglages["quotepath"] is not None:
        git_copie(copie, env, "config", "core.quotePath", reglages["quotepath"])
    if reglages["exclude"] is not None:
        exclude = garde(copie, os.path.join(copie, ".git", "info", "exclude"))
        os.makedirs(os.path.dirname(exclude), exist_ok=True)
        with open(exclude, "wb") as f:
            f.write(reglages["exclude"])
    liste = "\0".join(fichiers).encode(errors="surrogateescape")
    git_copie(
        copie, env, "add", "-f", "--pathspec-from-file=-", "--pathspec-file-nul", entree=liste
    )
    git_copie(copie, env, "rm", "-q", "--cached", "--", cible)
    git_copie(copie, env, "commit", "-q", "--allow-empty", "--no-verify", "-m", "sans la cible")
    git_copie(copie, env, "add", "-f", "--", cible)
    git_copie(copie, env, "commit", "-q", "--allow-empty", "--no-verify", "-m", "temoin")


def remettre_au_temoin(copie, env):
    """Ce que la suite du temoin a laisse (fichier ecrit, fichier suivi modifie)
    changerait les fichiers touches vus par le delta du mutant : on revient au
    commit temoin. Rien a faire dans le cas courant, ou l'arbre est propre.
    `-unormal` : un `status.showUntrackedFiles=no` global cacherait les non
    suivis ; `-ff` : `clean -fd` saute un depot imbrique cree par la suite
    (constat A4 du registre, repro `e1_reste.py`). Ce qui resterait malgre
    tout est vu par la comparaison des selections (`comparer_selections`)."""
    if git_copie(copie, env, "status", "--porcelain", "-unormal").strip():
        git_copie(copie, env, "reset", "-q", "--hard", "HEAD")
        git_copie(copie, env, "clean", "-q", "-ffd")


def purger_bytecode(copie):
    """Supprime tout __pycache__ sous la copie (ceinture : `clean -fd` laisse
    ceux que git ignore, et `clean -x` detruirait le .venv de `uv run`). Ne
    descend pas dans les liens : un lien vers un dossier n'est jamais suivi."""
    for courant, dossiers, _ in os.walk(copie):
        if "__pycache__" in dossiers:
            dossiers.remove("__pycache__")
            chemin = os.path.join(courant, "__pycache__")
            if os.path.islink(chemin):
                continue
            if not supprimer(garde(copie, chemin)):
                raise Refus(
                    f"{chemin} : __pycache__ non supprime — un .pyc perime fausserait le verdict"
                )


def supprimer(dossier):
    """rmtree ne suit pas les liens : il les delie (shutil.py, 3.14,
    `_rmtree_safe_fd_step`, `entry.is_dir(follow_symlinks=False)` puis
    `os.unlink`). Un repertoire laisse sans droit d'ecriture par la suite
    bloquerait la suppression : on rend les droits, puis on retente. Rend
    True si le dossier n'existe plus."""
    try:
        shutil.rmtree(dossier)
    except FileNotFoundError:
        pass
    except OSError:
        # os.walk ne descend pas dans les liens (followlinks=False) : seuls de
        # vrais repertoires de la copie recoivent le chmod.
        for courant, _, _ in os.walk(dossier):
            try:
                os.chmod(courant, 0o700)
            except OSError:
                pass
        shutil.rmtree(dossier, ignore_errors=True)
    return not os.path.lexists(dossier)


# ---------------------------------------------------------------- execution


def tuer_groupe(groupe):
    """SIGTERM au groupe, puis SIGKILL a ce qui reste apres GRACE_SIGTERM."""
    try:
        os.killpg(groupe, signal.SIGTERM)
    except OSError:
        # ESRCH : plus personne dans le groupe, le cas courant apres une fin
        # normale.
        return
    limite = time.monotonic() + GRACE_SIGTERM
    while time.monotonic() < limite:
        try:
            os.killpg(groupe, 0)
        except OSError:
            return
        time.sleep(0.05)
    try:
        os.killpg(groupe, signal.SIGKILL)
    except OSError:
        pass


def lancer(commande, copie, env, delai, sortie):
    """Lance `commande` dans la copie, dans un groupe de processus a elle, sortie
    dans le fichier `sortie` (un fichier plutot qu'un tube : un petit-enfant qui
    survivrait en le tenant ouvert bloquerait la lecture). Le groupe est tue en
    sortant, quoi qu'il arrive : au delai, a l'interruption, et aussi apres une
    fin normale pour ce que la suite aurait laisse en arriere-plan. Un processus
    qui quitte le groupe (setsid) y echappe. Rend (code | None si delai, duree)."""
    debut = time.monotonic()
    with open(sortie, "w") as s:
        proc = subprocess.Popen(
            commande,
            cwd=copie,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=s,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    try:
        code = proc.wait(timeout=delai)
    except subprocess.TimeoutExpired:
        code = None
    finally:
        # Un second signal pendant la mise a mort laisserait le groupe vivant :
        # bloque le temps de la faire, rendu ensuite.
        masque = signal.pthread_sigmask(signal.SIG_BLOCK, SIGNAUX)
        tuer_groupe(proc.pid)
        proc.wait()
        signal.pthread_sigmask(signal.SIG_SETMASK, masque)
    return code, time.monotonic() - debut


def lire_verdict(sortie):
    """Ce que dit le verdict d'atelier-tests : lignes TESTS lancees, RIEN A
    LANCER, bancs rouges (lignes `✗`), et ce qui dit que la suite n'a pas tourne."""
    v = {"lancees": [], "rien": [], "bancs": [], "autres": 0, "lancement": [], "selections": []}
    lignes = sortie.splitlines()
    for k, l in enumerate(lignes):
        if TESTS_LANCES.match(l):
            v["lancees"].append(l)
        elif RIEN_A_LANCER.match(l):
            v["rien"].append(l)
        elif l.startswith("  ✗ ne compile pas"):
            suite = lignes[k + 1].strip() if k + 1 < len(lignes) else ""
            v["lancement"].append("ne compile pas" + (" : " + suite if suite else ""))
        elif BANC.match(l):
            v["bancs"].append(BANC.match(l).group("nom"))
        elif AUTRES.match(l):
            v["autres"] += int(AUTRES.match(l).group(1))
        elif l.startswith("  selection : "):
            v["selections"].append(l.strip())
    return v


def banc_rouge(verdict):
    """Une ligne `TESTS … : FAIL` figure au verdict."""
    return any(TESTS_LANCES.match(l).group(1) == "FAIL" for l in verdict["lancees"])


def aucun_banc_reussi(verdict):
    """Toutes les lignes TESTS donnent leur compte et il est nul, en reussis
    comme en echecs : aucun banc n'a tourne (filtre qui ne retient rien ; pytest
    et unittest sortent en 5 « no tests ran », que atelier-tests rend en FAIL
    a 0/0). Un compte non reconnu, un banc nomme ou une suite qui ne compile
    pas ne concluent pas."""
    if verdict["bancs"] or verdict["lancement"]:
        return False
    comptes = [COMPTE_REUSSIS.search(l) for l in verdict["lancees"]]
    return (
        bool(comptes)
        and all(comptes)
        and sum(int(c.group(1)) + int(c.group(2)) for c in comptes) == 0
    )


def comptes_reconnus(verdict):
    """Chaque ligne TESTS lancee donne son compte, et il y en a au moins une."""
    return bool(verdict["lancees"]) and all(COMPTE_REUSSIS.search(l) for l in verdict["lancees"])


def incoherence_des_comptes(temoin, mutant):
    """Pourquoi les comptes du mutant ne permettent pas un SURVIT, ou None :
    un PASS qui declare des echecs, ou un compte reconnu au temoin et plus au
    mutant (constat B2 du registre, repros `f3_enveloppe.py` et `f3b_muet.py` :
    un script-enveloppe muet rend PASS sans rien lancer)."""
    for l in mutant["lancees"]:
        c = COMPTE_REUSSIS.search(l)
        if TESTS_LANCES.match(l).group(1) == "PASS" and c and int(c.group(2)) > 0:
            return f"PASS qui declare des echecs ({l.strip()})"
    if temoin is not None and comptes_reconnus(temoin) and not comptes_reconnus(mutant):
        return "compte reconnu au temoin, non reconnu au mutant"
    return None


def lire_fichier(chemin):
    try:
        with open(chemin, errors="replace") as f:
            return f.read()
    except OSError as e:
        raise Refus(f"lecture impossible de {chemin} : {e.strerror or e}") from None


def passage(nom, commande, copie, env, delai, journal, travail):
    """Un passage d'atelier-tests dans la copie ; son verdict et les journaux
    bruts qu'il a ecrits (dans le .git de la copie, qui va disparaitre) sont
    recopies au journal. Rend (code | None, duree, verdict)."""
    interne = garde(copie, os.path.join(copie, ".git", "atelier"))
    shutil.rmtree(interne, ignore_errors=True)
    sortie = garde(travail, os.path.join(travail, f"sortie-{nom}.txt"))
    code, duree = lancer(commande, copie, env, delai, sortie)
    texte = lire_fichier(sortie)
    with open(journal, "a") as j:
        etat = "delai depasse" if code is None else f"code {code}"
        j.write(f"\n==== {nom} : {etat}, {duree:.1f}s\n$ {' '.join(commande)}\n{texte}")
        if os.path.isdir(interne):
            for f in sorted(os.listdir(interne)):
                j.write(f"\n---- {nom} : {f}\n")
                j.write(lire_fichier(os.path.join(interne, f)))
    return code, duree, lire_verdict(texte)


def commande_atelier(runner, arguments, liste=False):
    """La commande d'atelier-tests lancee dans la copie, identique pour tous
    les passages ; avec `liste`, ce qu'elle choisirait, sans rien lancer."""
    _, _, _, suite, _, _, _, filtre = arguments
    commande = [sys.executable, runner, "delta", "--depuis", "HEAD~1"]
    if liste:
        commande.append("--liste")
    if suite is not None:
        commande += ["--suite", suite]
    if filtre:
        commande += ["--", *filtre]
    return commande


def cible_executee(commandes, cible, copie):
    """Vrai si une ligne `commande` de `--liste` execute la cible (et non la
    lit comme donnee : grep, lint). Execution = la cible est (a) premier mot
    d'un segment (separateurs && || ; | &), (b) l'argument qui suit un
    interpreteur (`uv run` / `poetry run` se sautent), ou (c) apparait dans la
    commande alors qu'elle porte un shebang ou le bit executable. Decoupage par
    shlex (punctuation_chars) ; s'il echoue, vrai : cote sur, on refuse.
    Non verifie : les formes `bash -c '...'`, `env X=1 cible`, `xargs`."""
    chemin = os.path.join(copie, cible)
    try:
        with open(chemin, "rb") as f:
            lancable = f.read(2) == b"#!" or os.access(chemin, os.X_OK)
    except OSError:
        lancable = False

    def est_cible(mot):
        return os.path.normpath(mot) == cible or os.path.realpath(mot) == os.path.realpath(chemin)

    for ligne in commandes:
        commande = ligne.split(" : ", 1)[-1]
        try:
            lexeur = shlex.shlex(commande, posix=True, punctuation_chars=True)
            lexeur.whitespace_split = True
            mots = list(lexeur)
        except ValueError:
            return True
        segments, courant = [], []
        for m in mots:
            if m in SEPARATEURS:
                segments.append(courant)
                courant = []
            else:
                courant.append(m)
        segments.append(courant)
        for seg in segments:
            while seg and re.fullmatch(r"\w+=.*", seg[0]):
                seg = seg[1:]
            if seg[:2] in (["uv", "run"], ["poetry", "run"]):
                seg = seg[2:]
            if not seg:
                continue
            if est_cible(seg[0]):
                return True
            if INTERPRETES.match(os.path.basename(seg[0])):
                args = [a for a in seg[1:] if not a.startswith("-")]
                if args and est_cible(args[0]):
                    return True
        if lancable and any(est_cible(m) for m in mots):
            return True
    return False


def lister(nom, cible, arguments, runner, copie, env, journal, travail):
    """La selection que le delta ferait sur l'etat present de la copie
    (`--liste` : lignes commande / selection / RIEN A LANCER, rien de lance).
    Prise juste avant chaque passage plutot que lue dans sa sortie : le verdict
    n'imprime la selection qu'en fin de passage (modeles/atelier-tests.py:759-760),
    donc jamais pour un passage tue au delai. Rend le texte, ou Refus — aussi quand
    la commande de la suite execute la cible (constat B2 du registre, repro
    `f3_enveloppe.py`) : un script lance par la commande juge le mutant, le muter
    change le juge."""
    commande = commande_atelier(runner, arguments, liste=True)
    sortie = garde(travail, os.path.join(travail, f"liste-{nom}.txt"))
    code, duree = lancer(commande, copie, env, DELAI_LISTE, sortie)
    texte = lire_fichier(sortie)
    etat = "delai depasse" if code is None else f"code {code}"
    with open(journal, "a") as j:
        j.write(f"\n==== liste {nom} : {etat}, {duree:.1f}s\n$ {' '.join(commande)}\n{texte}")
    if code != 0:
        raise Refus(f"atelier-tests --liste echoue dans la copie ({nom}, {etat}) : voir le journal")
    if cible_executee([l for l in texte.splitlines() if l.startswith("commande")], cible, copie):
        raise Refus(
            f"{cible} est executee par la commande de la suite : la cible fait partie de la "
            "commande qui juge le mutant, ni TUÉ ni SURVIT (voir le journal)"
        )
    return texte


def prendre_runner(copie, travail):
    """Recopie atelier-tests.py (contenu au bout du lien `.githooks/`), avant
    toute mutation, hors de l'arbre de la copie : c'est cette copie qui rend
    les verdicts. Sinon, muter le runner (atelier-claude : `.githooks/` mene a
    `modeles/atelier-tests.py`) fait juger le mutant par lui-meme — constat A3
    du registre, repro `e4_runner.py`, faux SURVIT. Lance de la, il trouve le
    depot par son cwd : `git rev-parse --show-toplevel` (modeles/atelier-tests.py:876),
    aucun `__file__`, imports de la bibliotheque standard seule (l.46-54)."""
    source = os.path.join(copie, ".githooks", "atelier-tests.py")
    try:
        with open(source, "rb") as f:
            texte = f.read()
    except OSError as e:
        raise Refus(
            f".githooks/atelier-tests.py illisible dans la copie : {e.strerror or e}"
        ) from None
    runner = garde(travail, os.path.join(travail, "atelier-tests.py"))
    with open(runner, "wb") as f:
        f.write(texte)
    return runner


def ecrire_cible(copie, cible, contenu):
    """Ecrit la cible, puis avance son mtime de 2 s sur celui qu'elle avait : un
    .pyc ecrit hors de la copie (PYTHONPYCACHEPREFIX, etape `compileall`) ne
    garde que mtime entier + taille de la source, et un mutant de meme taille
    ecrit dans la meme seconde le reprendrait (constat B3 du registre, repro
    `f2b_compileall.py prefixe`). Le mtime ne revient jamais a celui d'un
    passage precedent : chaque ecriture ajoute 2 s."""
    chemin = garde(copie, os.path.join(copie, cible))
    avant = os.stat(chemin).st_mtime_ns
    with open(chemin, "wb") as f:
        f.write(contenu)
    os.utime(chemin, ns=(avant + 2_000_000_000, avant + 2_000_000_000))


# ---------------------------------------------------------------- rendu


def relayer(verdict):
    """Les lignes du verdict d'atelier-tests qui disent ce qui a tourne."""
    for l in verdict["lancees"] + verdict["rien"]:
        print("  " + l)
    for l in verdict["selections"]:
        print("    " + l)


def est_survivant(code, verdict):
    """Le cas, et le seul, ou `conclure_mutant` rend SURVIT."""
    return code == 0 and bool(verdict["lancees"]) and not aucun_banc_reussi(verdict)


def selections_differentes(temoin, mutant):
    """Ligne de tete et code quand les selections divergent : le mutant ne
    serait pas juge par la suite qui a valide le temoin (artefact du temoin
    devenu orphelin → escalade en COMPLET, constat A4 du registre)."""
    lignes_t, lignes_m = temoin.splitlines(), mutant.splitlines()
    print("ERREUR — sélections différentes entre témoin et mutant : ni TUÉ ni SURVIT")
    for l in [l for l in lignes_t if l not in lignes_m][:3]:
        print("  témoin : " + l.strip())
    for l in [l for l in lignes_m if l not in lignes_t][:3]:
        print("  mutant : " + l.strip())
    return 2


def conclure_mutant(code, verdict, delai):
    """Imprime la ligne de tete du mutant et rend le code de sortie."""
    if code is None:
        print(f"TUÉ (délai dépassé : {delai:g} s)")
        return 0
    if code == 2:
        print("ERREUR — atelier-tests refuse de lancer le mutant (manifeste ou usage)")
        return 2
    if code == 0 and not verdict["lancees"]:
        print("RIEN A LANCER — le delta ne rattache le fichier a aucune suite a lancer")
        print("  ni TUÉ ni SURVIT : aucun banc n'a ete lance contre ce mutant")
        relayer(verdict)
        return 2
    if code in (0, 1) and aucun_banc_reussi(verdict):
        print("ERREUR — aucun banc n'a tourné sur le mutant (0 réussi, 0 échec) : ni TUÉ ni SURVIT")
        relayer(verdict)
        return 2
    if est_survivant(code, verdict):
        print("SURVIT")
        relayer(verdict)
        return 1
    if code != 1:
        # Code < 0 (signal, OOM), 3… : atelier-tests a plante, il n'a rien dit
        # du mutant. Source du code 1 = rouge : modeles/atelier-tests.py:844.
        print(f"ERREUR — atelier-tests n'a rendu aucun verdict (code {code})")
        relayer(verdict)
        return 2
    if verdict["lancement"]:
        print("TUÉ (la suite ne se lance pas : " + "; ".join(verdict["lancement"]) + ")")
        relayer(verdict)
        return 0
    if not verdict["bancs"]:
        if not banc_rouge(verdict):
            print(f"ERREUR — atelier-tests n'a rendu aucun verdict (code {code})")
            relayer(verdict)
            return 2
        # Rouge que la forme de sortie ne sait pas detailler (`generique`, ou
        # une sortie non reconnue) : tue, mais sans pretendre savoir par quoi.
        print("TUÉ (rouge sans banc nommé : voir le journal)")
        relayer(verdict)
        return 0
    noms = verdict["bancs"][:MAX_NOMS]
    total = len(verdict["bancs"]) + verdict["autres"]
    suite = " …" if total > len(noms) else ""
    print(f"TUÉ par {total} banc(s) : " + ", ".join(noms) + suite)
    relayer(verdict)
    return 0


# ---------------------------------------------------------------- principal


def resoudre(racine, fichier, fichiers):
    """Le chemin du fichier cible relatif a la racine, ou Refus."""
    absolu = os.path.abspath(fichier)
    # Le dossier parent est resolu (racine git rendue sans lien), pas le
    # fichier : un fichier lien doit se voir comme lien.
    reel = os.path.join(os.path.realpath(os.path.dirname(absolu)), os.path.basename(absolu))
    relatif = os.path.relpath(reel, racine)
    if relatif == os.pardir or relatif.startswith(os.pardir + os.sep):
        raise Refus(f"{fichier} : hors du depot ({racine})")
    if not os.path.lexists(reel):
        raise Refus(f"{fichier} : fichier absent")
    if os.path.islink(reel):
        raise Refus(f"{fichier} : lien symbolique — muter sa cible")
    if not os.path.isfile(reel):
        raise Refus(f"{fichier} : pas un fichier ordinaire")
    if relatif not in fichiers:
        raise Refus(
            f"{fichier} : ignore par git — absent de la copie, aucun banc ne le verrait muter"
        )
    return relatif


def config_de_l_origine(racine, cle):
    """La valeur de `cle` vue depuis l'origine, ou None si elle n'est pas fixee."""
    try:
        r = subprocess.run(
            ["git", "-C", racine, "config", "--get", cle],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        raise Refus("git est introuvable") from None
    if r.returncode == 1:
        return None
    if r.returncode != 0:
        raise Refus(f"git config --get {cle} a echoue : {r.stderr.strip() or 'sans message'}")
    return r.stdout.strip()


def executer_mutant(racine, journal, arguments):
    fichier, numero, remplacement = arguments[:3]
    manifeste = os.path.join(racine, ".claude", "project.json")
    try:
        with open(manifeste) as f:
            conf = json.load(f)
    except FileNotFoundError:
        raise Refus(f"pas de manifeste ({manifeste})") from None
    except (ValueError, RecursionError) as e:
        raise Refus(f"manifeste illisible — {e}") from None
    if not os.path.exists(os.path.join(racine, ".githooks", "atelier-tests.py")):
        raise Refus("pas de .githooks/atelier-tests.py dans le depot (ou lien casse)")
    tests = conf.get("tests") if isinstance(conf, dict) else None
    branche = (tests or {}).get("branche_principale") or "main"
    if not isinstance(branche, str):
        raise Refus("tests.branche_principale n'est pas une chaine")

    fichiers = fichiers_du_depot(racine)
    cible = resoudre(racine, fichier, fichiers)
    with open(os.path.join(racine, cible), "rb") as f:
        brut = f.read()
    try:
        contenu = brut.decode("utf-8")
    except UnicodeDecodeError:
        raise Refus(f"{fichier} : pas en UTF-8") from None
    # Les refus de la mutation (bornes, mutant nul) tombent avant la copie.
    mute, origine, mutee = muter(contenu, numero, remplacement)
    exclude = os.path.join(racine, git("rev-parse", "--git-path", "info/exclude", cwd=racine))
    reglages = {"quotepath": config_de_l_origine(racine, "core.quotePath"), "exclude": None}
    if os.path.isfile(exclude):
        with open(exclude, "rb") as f:
            reglages["exclude"] = f.read()
    with open(journal, "w") as j:
        j.write(f"mutant-ponctuel {cible}:{numero}\n- {origine}\n+ {mutee}\n")
    code = jouer(racine, journal, fichiers, branche, cible, brut, mute, arguments, reglages)
    print(f"  mutation  : {cible}:{numero} : `{origine.strip()}` → `{mutee.strip()}`")
    return code


def jouer_temoin(commande, copie, env, delai, journal, travail):
    """Le passage temoin. Rend (code de sortie | None si vert, duree, verdict)."""
    code, duree, verdict = passage("temoin", commande, copie, env, delai, journal, travail)
    if code is None:
        print(f"TEMOIN HORS DELAI — la copie non mutee depasse {delai:g} s")
        return 2, duree, verdict
    if code == 2:
        print("ERREUR — atelier-tests refuse de lancer le temoin (manifeste ou usage)")
        return 2, duree, verdict
    if code == 0 and not verdict["lancees"]:
        print("RIEN A LANCER — le delta ne rattache le fichier a aucune suite a lancer")
        print("  ni TUÉ ni SURVIT : aucun banc ne serait lance contre ce mutant")
        relayer(verdict)
        return 2, duree, verdict
    if code in (0, 1) and aucun_banc_reussi(verdict):
        print("ERREUR — aucun banc n'a tourné sur le témoin (0 réussi, 0 échec) : ni TUÉ ni SURVIT")
        relayer(verdict)
        return 2, duree, verdict
    if code != 0:
        print("TEMOIN ROUGE — la suite echoue deja sans mutation : un TUÉ ne prouverait rien")
        for nom in verdict["bancs"][:MAX_NOMS]:
            print("  ✗ " + nom)
        for cause in verdict["lancement"]:
            print("  " + cause)
        relayer(verdict)
        return 2, duree, verdict
    return None, duree, verdict


def refus_negatif(etat):
    """La ligne de tete d'un temoin negatif qui ne confirme pas le SURVIT."""
    print(
        f"ERREUR — témoin négatif {etat} : la suite ne rejette pas la cible rendue illisible "
        "— elle ne lit pas le fichier de la copie (chemin absolu, installation éditable…), "
        "n'y cherche qu'un motif absent, ou le format de la cible accepte ce contenu (YAML, "
        "Markdown, gabarit, CSV, .env) ; si un banc tombe sans nom, seule une étape qui lit la "
        "copie sans l'exercer (compileall, lint) rougit ; ni TUÉ ni SURVIT"
    )


def jouer_negatif(cible, arguments, runner, copie, env, delai, journal, travail, selection_mutant):
    """Le temoin negatif, apres un SURVIT : la cible de la copie est remplacee
    par TEMOIN_NEGATIF, meme selection. Une suite qui reste verte ne lit pas le
    fichier de la copie (PYTHONPATH absolu, installation editable, profil de
    login relu par `bash -lc` : constat A2 du registre, repro `e2_srclayout.py`
    et `e2b.py`) et son SURVIT ne prouve rien. Rouge sans banc nomme (ligne `✗`)
    ne prouve rien non plus : une etape qui lit la copie sans l'exercer
    (`compileall`) suffit a rougir (constat B1 du registre, repro `f1_chaine.py
    chaine`). Rend (None, "N banc(s) : a, b") si au moins un banc nomme tombe
    (SURVIT confirme), sinon (2, None) apres avoir imprime la ligne de tete."""
    commande = commande_atelier(runner, arguments)
    remettre_au_temoin(copie, env)
    purger_bytecode(copie)
    ecrire_cible(copie, cible, TEMOIN_NEGATIF)
    selection = lister("negatif", cible, arguments, runner, copie, env, journal, travail)
    if selection != selection_mutant:
        print("ERREUR — sélections différentes entre mutant et témoin négatif : ni TUÉ ni SURVIT")
        return 2, None
    code, _, verdict = passage("negatif", commande, copie, env, delai, journal, travail)
    if code == 1 and verdict["bancs"]:
        noms = verdict["bancs"][:MAX_NOMS]
        total = len(verdict["bancs"]) + verdict["autres"]
        return None, f"{total} banc(s) : " + ", ".join(noms) + (" …" if total > len(noms) else "")
    if code == 1:
        refus_negatif("rouge sans banc nommé")
        relayer(verdict)
        return 2, None
    if code == 0:
        refus_negatif("vert")
        relayer(verdict)
        return 2, None
    etat = "délai dépassé" if code is None else f"code {code}"
    print(f"ERREUR — témoin négatif sans verdict ({etat}) : le SURVIT n'est pas confirmé")
    relayer(verdict)
    return 2, None


def jouer(racine, journal, fichiers, branche, cible, brut, mute, arguments, reglages):
    """Copie, temoin, mutant, temoin negatif si le mutant survit ; imprime la
    ligne de tete et rend le code."""
    _, _, _, _, delai, sans_temoin, sans_negatif, _ = arguments
    env = environnement_de_la_copie()
    # Signaux bloques le temps de creer le dossier et de le nommer : un signal
    # entre les deux laisserait un dossier que le `finally` ne connait pas.
    signal.pthread_sigmask(signal.SIG_BLOCK, SIGNAUX)
    travail = tempfile.mkdtemp(prefix="mutant-ponctuel-")
    copie = os.path.join(travail, "depot")
    try:
        signal.pthread_sigmask(signal.SIG_UNBLOCK, SIGNAUX)
        os.mkdir(garde(travail, copie))
        remapper_pythonpath(env, racine, copie)
        copier(racine, fichiers, copie)
        # La cible a ete lue et mutee avant la copie : une edition entre les
        # deux ferait tourner le temoin sur B et le mutant sur mutation(A)
        # (constat A5 du registre, repro `e3_toctou.py`). Identique, la
        # mutation calculee vaut pour le contenu de la copie.
        with open(garde(copie, os.path.join(copie, cible)), "rb") as f:
            if f.read() != brut:
                raise Refus(f"{cible} : modifie pendant la copie — relancer, edition finie")
        runner = prendre_runner(copie, travail)
        preparer_copie(copie, env, fichiers, cible, branche, reglages)
        commande = commande_atelier(runner, arguments)

        if sans_temoin:
            delai_mutant = delai or DELAI_SANS_TEMOIN
            selection_temoin, verdict_temoin = None, None
        else:
            selection_temoin = lister(
                "temoin", cible, arguments, runner, copie, env, journal, travail
            )
            arret, duree, verdict_temoin = jouer_temoin(
                commande, copie, env, delai or DELAI_SANS_TEMOIN, journal, travail
            )
            if arret is not None:
                return arret
            delai_mutant = delai or max(PLANCHER_DELAI, FACTEUR_DELAI * duree)
            remettre_au_temoin(copie, env)

        purger_bytecode(copie)
        ecrire_cible(copie, cible, mute.encode("utf-8"))
        selection_mutant = lister("mutant", cible, arguments, runner, copie, env, journal, travail)
        if selection_temoin is not None and selection_temoin != selection_mutant:
            return selections_differentes(selection_temoin, selection_mutant)
        code, _, verdict = passage("mutant", commande, copie, env, delai_mutant, journal, travail)
        survit = est_survivant(code, verdict)
        incoherence = incoherence_des_comptes(verdict_temoin, verdict) if survit else None
        if incoherence:
            print(f"ERREUR — comptes incohérents : {incoherence} ; ni TUÉ ni SURVIT")
            relayer(verdict)
            return 2
        bancs_negatif = None
        if survit and not sans_negatif:
            arret, bancs_negatif = jouer_negatif(
                cible,
                arguments,
                runner,
                copie,
                env,
                delai_mutant,
                journal,
                travail,
                selection_mutant,
            )
            if arret is not None:
                return arret
        resultat = conclure_mutant(code, verdict, delai_mutant)
        if survit and sans_negatif:
            print("  temoin negatif saute (--sans-temoin-negatif) : SURVIT non confirme,")
            print("    la suite lit peut-etre un autre fichier que celui de la copie")
        elif survit:
            print(f"  temoin negatif : rouge ({bancs_negatif}) — au moins un banc lit la copie ;")
            print("    cela ne prouve pas que les bancs qui tueraient ce mutant l'exercent")
        if sans_temoin:
            print("  temoin saute (--sans-temoin) : un rouge preexistant passerait pour TUÉ,")
            print("    et les selections du temoin et du mutant ne sont pas comparees")
        return resultat
    finally:
        # Un second signal pendant la suppression la laisserait a moitie faite :
        # bloque ici, il est rendu par `main` une fois la copie supprimee.
        signal.pthread_sigmask(signal.SIG_BLOCK, SIGNAUX)
        if not supprimer(travail):
            print(f"mutant-ponctuel: copie temporaire non supprimee : {travail}", file=sys.stderr)


def main(argv):
    try:
        arguments = lire_arguments(argv)
    except Refus as e:
        print(f"mutant-ponctuel: {e}", file=sys.stderr)
        return 2
    try:
        racine = git("rev-parse", "--show-toplevel")
        dossier_git = git("rev-parse", "--absolute-git-dir")
        dossier = os.path.join(dossier_git, "atelier")
        os.makedirs(dossier, exist_ok=True)
    except Refus as e:
        print(f"mutant-ponctuel: pas dans un depot git exploitable — {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"mutant-ponctuel: erreur interne : {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    # Un journal par lancement : le pid est unique parmi les lancements vivants
    # en meme temps (le cas du lancement en arriere-plan). Reutilise apres la
    # fin d'un ancien, le pid ecrase son journal : acceptable, non purge.
    journal = os.path.join(dossier, f"mutant-ponctuel.{os.getpid()}.log")

    anciens = {s: signal.getsignal(s) for s in SIGNAUX}
    for s in SIGNAUX:
        signal.signal(s, interrompre)
    try:
        code = executer_mutant(racine, journal, arguments)
    except Refus as e:
        print(f"mutant-ponctuel: {e}", file=sys.stderr)
        return 2
    except Interruption as e:
        print(f"mutant-ponctuel: interrompu (signal {e.numero})", file=sys.stderr)
        return 128 + e.numero
    except Exception as e:  # noqa: BLE001 — dernier filet, exit 2 et message
        # Sans cela, une exception non prevue sortirait en exit 1 : le code de
        # SURVIT, sans verdict (constat S1 du registre).
        print(f"mutant-ponctuel: erreur interne : {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    finally:
        # Gestionnaires d'origine d'abord : un signal resté en attente pendant
        # le nettoyage leur est rendu au deblocage, pas a `interrompre`.
        for s, ancien in anciens.items():
            signal.signal(s, ancien)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, SIGNAUX)
    print(f"  journal   : {journal}")
    if os.environ.get("CI"):
        # En CI, personne ne paie le contexte, et le journal meurt avec la
        # machine : on le deverse (meme regle qu'atelier-tests).
        print("---- journal complet ----")
        try:
            print(lire_fichier(journal))
        except Refus as e:
            print(f"mutant-ponctuel: {e}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
