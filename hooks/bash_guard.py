#!/usr/bin/env python3
"""Garde des commandes d'un sous-agent (PreToolUse, Bash).

Perimetre : une entree qui porte `agent_id` ou `agent_type`. Garde-fou de dissuasion,
pas un bac a sable : il refuse en disant quoi faire, et qui veut le contourner y arrive.

Dans tout depot, viser la racine : `rm` recursif sur la racine du depot, un ancetre,
son `.git` ou `$HOME` ; script hors du depot qui recoit l'un d'eux (sauf `.git`).
Si la racine du depot ou tourne la commande porte `.claude/project.json` : attendre
(boucle qui guette en dormant, `sleep` de 30 s ou plus, `tail -f`, `inotifywait`) ;
balayer des mutations, pour le testeur (sans `agent_type`, la regle ne s'applique pas) ;
lancer une suite nue quand ce depot a `.githooks/atelier-tests.py`.

Invariant : aucun sous-processus, aucune autre decision que `deny`, et sortie en 0 sur
toute erreur ou au bout de `DELAI` : un garde en panne ne bloque pas le travail.
"""

import json
import os
import re
import shlex
import signal
import sys

# Secondes d'analyse, sous les 5 s de hooks.json. C'est l'alarme qui tient ce delai :
# sans elle, mesure, 190 Ko de `cd a;` et `rm -r b;` prennent 18 s.
DELAI = 4
# shlex est quadratique : mesure, 0,9 s a 200 000 caracteres, 52 s a 2 000 000. Au-dela,
# pas d'analyse, plutot que de consommer le delai pour rien.
LONGUEUR_MAX = 200_000
PROFONDEUR_MAX = 8  # heredocs et `bash -c` imbriques
VALEUR_MAX = 1000  # d'une variable suivie : `B=$A$A` doublerait a chaque affectation
PONCTUATION = "();<>|&\n"
# shlex rend `";"` et `;` a l'identique : la ponctuation citee se cache le temps du
# decoupage, sinon `echo '&&' sleep 40` ferait deux commandes.
PROTEGE = {ord(c): 0xE000 + ord(c) for c in PONCTUATION}
RESTAURE = {v: k for k, v in PROTEGE.items()}
# `LEXEME` fermerait la chaine au premier `"` du corps, et le corps deviendrait commandes.
CITE = re.compile(
    r"""\"\$\([^\n"]*<<-?[ \t]*['"]?([^\s'"]+)['"]?[^\n]*\n(?:.*?\n)?\s*\1\n\s*\)\"""",
    re.DOTALL,
)
ARITHMETIQUE = re.compile(r"""\$\(\([^()'"]*(?:\([^()'"]*\)[^()'"]*)*\)\)""")
LEXEME = re.compile(
    r"""'[^']*'|"(?:[^"\\]|\\.)*"|\\.|\n"""
    r"""|(?<![^\s;&|()])(?:\#[^\n]*|\d+(?=[<>]))"""
    r"""|<<<|<<(-?)[ \t]*(?:'([^'\n]*)'|"([^"\n]*)"|\\?([^\s;&|()<>'"]+))""",
    re.DOTALL,
)
CALCULE = re.compile(
    r"(?:\$\(|`)\s*(?:(pwd(?:\s+-[LP])?|realpath\s+\.)"
    r"|git\s+rev-parse\s+--show-toplevel(?:\s+2>\s*/dev/null)?)\s*[)`]"
)
VARIABLE = re.compile(r"~(?=/|$)|\$\{?(PWD|HOME|TOPLEVEL)\}?(?!\w)")
NOM = re.compile(r"\$\{?(\w+)\}?")

MOTS_CLES = {"if", "then", "elif", "else", "do", "{", "!"}
ENVELOPPES = {"env", "time", "nohup", "nice", "sudo", "timeout", "exec", "npx"}
# Options dont la valeur est le mot suivant, lues au `--help` de chacun (python `-Q`, zsh
# et ruby : non verifie). Sans elles, `timeout -s KILL 10 pytest` lancerait `KILL`.
A_VALEUR = {
    "python": "WXQ",
    "bash": "oO",
    "sh": "oO",
    "zsh": "oO",
    "node": "rC",
    "perl": "I",
    "ruby": "IrCE",
    "env": "uCS",
    "time": "fo",
    "nice": "n",
    "sudo": "CDghpRrtTUu",
    "timeout": "sk",
    "exec": "a",
    "npx": "pw",
    "uv": "wp",
}
A_VALEUR_LONGUES = {
    *("--signal", "--kill-after", "--unset", "--chdir", "--adjustment", "--user", "--group"),
    *("--format", "--output", "--package", "--with", "--python", "--project", "--directory"),
    *("--rcfile", "--init-file", "--require", "--import"),
}
EN_LIGNE = {"python": "cm", "node": "ep", "perl": "eE", "ruby": "e"}  # sinon `-c`
ASSIGNATION = re.compile(r"(\w+)=(.*)", re.DOTALL)
SHELLS = {"bash", "sh", "zsh"}
INTERPRETE = re.compile(r"python[\d.]*|bash|sh|zsh|node|perl|ruby")
RECURSIF = re.compile(r"-[a-zA-Z]*[rR][a-zA-Z]*|--recursive")

DUREE = re.compile(r"(inf(?:inity)?|\d+\.?\d*(?:e\d+)?|\.\d+)([smhd]?)", re.IGNORECASE)
UNITES = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
SUIVI = re.compile(r"-[a-zA-Z0-9]*[fF]|--follow(=.*)?")

MUTATIONS = {"mutmut", "stryker", "mutation-test"}
LANCEURS = (
    ["cargo", "test"],
    ["cargo", "nextest"],
    ["go", "test"],
    ["npm", "run", "test"],
    ["npm", "test"],
    ["pytest"],
    ["unittest"],
    ["vitest"],
    ["jest"],
)
# Des mots qui suivent un lanceur sans rien restreindre : `./...` est tout l'arbre.
SANS_CIBLE = {"./...", "run", "discover"}
FILTRE = re.compile(r"-[kmpt]|-run|--(package|test|bin|lib|testNamePattern|testPathPattern)(=|$)")
# Lu au `--help` pour pytest et `--no-run` ; `go test -c`, `-- --list`, jest : non verifie.
# `-c` n'y est pas : pour unittest il vaut `--catch` (unittest/main.py, non relu ici,
# registre PA2-3) et lance toute la suite ; `go test -c` est traite a part.
# Le `-c <fichier>` de pytest passait deja : le fichier se lit comme une cible.
NE_LANCE_RIEN = {
    *("--help", "-h", "--version", "-V", "--list", "--no-run"),
    *("--collect-only", "--co", "--fixtures", "--markers", "--setup-plan"),
    *("--listTests", "--showConfig"),
}


def lire_corps(texte, pos, fin, tiret):
    """Rend le corps d'un heredoc qui commence a `pos`, et ce qui le suit."""
    debut = pos
    while pos < len(texte):
        bout = texte.find("\n", pos)
        bout = len(texte) if bout < 0 else bout
        ligne = texte[pos:bout]
        if (ligne.lstrip("\t") if tiret else ligne) == fin:
            return texte[debut:pos], bout + 1
        pos = bout + 1
    return texte[debut:], len(texte)


def preparer(commande):
    """Rend le texte a donner a shlex, les corps de heredoc retires, et leur marque.

    La marque, absente de la commande, remplace `<<EOF` : suivie du numero du corps.
    """
    commande = CITE.sub("x", commande)
    commande = CALCULE.sub(lambda m: "$PWD" if m[1] else "$TOPLEVEL", commande)
    commande = ARITHMETIQUE.sub("0", commande)
    presents = set(commande)
    marque = next(c for c in map(chr, range(0xE100, 0x110000)) if c not in presents)
    morceaux, corps, ouverts, pos = [], [], [], 0
    while m := LEXEME.search(commande, pos):
        morceaux.append(commande[pos : m.start()])
        pos = m.end()
        lexeme = m[0]
        if (m.lastindex or 0) > 1:
            morceaux.append(f" {marque}{len(corps) + len(ouverts)} ")
            ouverts.append((m[m.lastindex], bool(m[1])))
        elif lexeme == "\n":
            morceaux.append(lexeme)
            for fin, tiret in ouverts:
                texte, pos = lire_corps(commande, pos, fin, tiret)
                corps.append(texte)
            ouverts.clear()
        elif lexeme == "<<<":
            morceaux.append(lexeme)
        elif lexeme[0] in "'\"\\" and lexeme != "\\\n":
            morceaux.append(lexeme.translate(PROTEGE))
    morceaux.append(commande[pos:])
    return "".join(morceaux), corps + [""] * len(ouverts), marque


def decouper(commande):
    """Rend (segments, corps de heredoc, marque, lisible).

    Un segment est une liste de mots sans redirections, ou `(` et `)` pour une
    frontiere de sous-shell. Illisible (guillemet non ferme) : on rend ce qui
    precede, et `lisible` vaut faux.
    """
    texte, corps, marque = preparer(commande)
    lex = shlex.shlex(texte, posix=True, punctuation_chars=PONCTUATION)
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    segments, mots, redirige, muet, lisible = [], [], False, False, True
    dollar, parentheses = False, []  # par `(` ouverte : vient-elle d'un `$(`
    try:
        for mot in lex:
            if mot and set(mot) <= set(PONCTUATION):
                if ("<" in mot or ">" in mot) and not mot.endswith("("):
                    redirige = True
                    continue
                segments.append(mots)
                segments.extend(c for c in mot if c in "()")
                mots, redirige = [], False
                for signe in mot:
                    # Apres `$(...)`, la commande continue : ses mots sont des arguments.
                    muet = signe == ")" and bool(parentheses) and parentheses.pop()
                    if signe == "(":
                        parentheses.append(dollar)
                    dollar = False
                continue
            dollar = mot.endswith("$")
            if redirige:
                redirige = False
            elif not muet:
                mots.append(mot.translate(RESTAURE))
    except ValueError:
        lisible = False
    segments.append(mots)
    return segments, corps, marque, lisible


def option(mot, lettres):
    """Rend (lettre, valeur collee) de la premiere de `lettres` dans `mot` : `-euo` -> o.

    La lettre vaut `-` pour une option longue a valeur, et "" si `mot` n'en porte aucune.
    """
    if mot in A_VALEUR_LONGUES:
        return "-", ""
    if mot.startswith("-") and not mot.startswith("--"):
        for i, lettre in enumerate(mot[1:], 2):
            if lettre in lettres:
                return lettre, mot[i:]
    return "", ""


def sans_prefixes(mots):
    """Rend (mots de boucle rencontres, commande) : `timeout 60 pytest` lance pytest."""
    boucles = []
    while mots:
        tete = mots[0]
        if tete == "for":
            return [*boucles, tete], []
        if tete in ("while", "until", "done"):
            boucles.append(tete)
            mots = mots[1:]
        elif tete in MOTS_CLES or ASSIGNATION.match(tete):
            mots = mots[1:]
        elif tete in ENVELOPPES or mots[:2] in (["uv", "run"], ["poetry", "run"]):
            mots = mots[1 if tete in ENVELOPPES else 2 :]
            while mots and (mots[0].startswith("-") or DUREE.fullmatch(mots[0])):
                lettre, collee = option(mots[0], A_VALEUR.get(tete, ""))
                mots = mots[2 if lettre and not collee else 1 :]
        else:
            break
    return boucles, mots


def interprete(mots):
    """Rend (chaine, script, arguments) d'une commande : `bash -c`, fichier lance.

    Le script vaut None pour une commande cherchee dans le PATH, pour `python3 -m`,
    pour un code passe en ligne (`-c`, `-e`) et pour un script lu sur l'entree.
    """
    nom = os.path.basename(mots[0])
    if not INTERPRETE.fullmatch(nom):
        return None, (mots[0] if "/" in mots[0] else None), mots[1:]
    famille = nom.rstrip("0123456789.")
    en_ligne = EN_LIGNE.get(famille, "c")
    i = 1
    while i < len(mots) and mots[i] != "-":
        mot = mots[i]
        i += 1
        if not mot.startswith("-"):
            return None, mot, mots[i:]
        lettre, collee = option(mot, en_ligne + A_VALEUR[famille])
        if lettre and lettre in en_ligne:
            return collee or (mots[i] if i < len(mots) else ""), None, []
        if lettre and not collee:
            i += 1
    return None, None, []


def resoudre(mot, base, suivre=True):
    """Rend le chemin d'un mot, liens suivis si `suivre`, None si le shell seul le connait.

    Une chaine vide n'est pas une cible : `join(base, "")` vaudrait `base`.
    """
    if not mot:
        return None
    if m := VARIABLE.match(mot):
        depart = {
            "PWD": base,
            "TOPLEVEL": base and racine_de(base),
        }.get(m[1], os.path.expanduser("~"))
        if depart is None:
            return None
        mot = depart + mot[m.end() :]
    if base is None and not os.path.isabs(mot):
        return None
    if any(c in mot for c in "$`*?"):
        return None
    chemin = os.path.join(base or "/", mot)
    return os.path.realpath(chemin) if suivre else os.path.normpath(chemin)


def commandes(texte, base, profondeur=0):
    """Rend chaque commande simple de `texte` : (mots, dossier ou elle tourne, lisible).

    Les mots de boucle sortent comme des commandes d'un seul mot. `base` vaut None
    apres un changement de dossier qu'on ne sait pas suivre.
    """
    segments, corps, marque, lisible = decouper(texte)
    sous_shells, connues = [], {}
    for segment in segments:
        if segment == "(":
            sous_shells.append(base)
            continue
        if segment == ")":
            base = sous_shells.pop() if sous_shells else base
            continue
        segment = [NOM.sub(lambda v: connues.get(v[1], v[0]), mot) for mot in segment]
        reste = segment
        while reste and reste[0] in MOTS_CLES:
            reste = reste[1:]
        if reste[:1] and reste[0] in ("export", "readonly", "declare", "typeset", "local"):
            reste = [m for m in reste[1:] if not m.startswith("-")]
        affectations = [ASSIGNATION.fullmatch(m) for m in reste]
        if affectations and all(affectations):
            connues.update(m.groups() for m in affectations if len(m[2]) <= VALEUR_MAX)
        flux = [corps[int(m[1:])] for m in segment if m.startswith(marque)]
        boucles, mots = sans_prefixes([m for m in segment if not m.startswith(marque)])
        for mot_cle in boucles:
            yield [mot_cle], base, lisible
        if not mots:
            continue
        yield mots, base, lisible
        if mots[0] in ("cd", "pushd", "popd"):
            # `popd` et `pushd` seul rendent un dossier de la pile, qu'on ne tient pas.
            dossier = mots[-1] if mots[1:] else "~" if mots[0] == "cd" else "-"
            base = None if mots[0] == "popd" or dossier == "-" else resoudre(dossier, base)
        elif os.path.basename(mots[0]) in SHELLS and profondeur < PROFONDEUR_MAX:
            chaine, script, _ = interprete(mots)
            if chaine is not None:
                yield from commandes(chaine, base, profondeur + 1)
            elif "-s" in mots or script is None:
                for texte_lu in flux:
                    yield from commandes(texte_lu, base, profondeur + 1)


def racine_de(dossier):
    """Rend le premier ancetre (compris) qui porte `.git`, dossier ou fichier."""
    while not os.path.exists(os.path.join(dossier, ".git")):
        parent = os.path.dirname(dossier)
        if parent == dossier:
            return None
        dossier = parent
    return dossier


def racine_atelier(base):
    """Rend la racine du depot de `base` si elle porte le manifeste, sinon None."""
    racine = base and racine_de(base)
    if racine and os.path.isfile(os.path.join(racine, ".claude", "project.json")):
        return racine
    return None


def lignee(chemin):
    """Rend `chemin` et tous ses ancetres."""
    chemins = {chemin}
    while chemin != os.path.dirname(chemin):
        chemin = os.path.dirname(chemin)
        chemins.add(chemin)
    return chemins


def cibles_rm(mots):
    """Rend les cibles d'un `rm` recursif, rien s'il ne l'est pas."""
    fin = mots.index("--") if "--" in mots else len(mots)
    options = mots[1:fin]
    if not any(RECURSIF.fullmatch(mot) for mot in options):
        return []
    return [mot for mot in options if not mot.startswith("-")] + mots[fin + 1 :]


def est_systeme(chemin):
    """Dit si `chemin` est un executable systeme, pas un script."""
    dossiers = (
        "/usr",
        "/bin",
        "/sbin",
        "/opt",
        *map(os.path.expanduser, ("~/.local/bin", "~/.cargo/bin")),
    )
    return any(chemin.startswith(d + os.sep) for d in dossiers)


def temporaire(chemin):
    """Dit si `chemin` est sous `/tmp` ou `$TMPDIR`."""
    dossiers = ("/tmp", os.environ.get("TMPDIR") or "/tmp")
    return any((chemin + os.sep).startswith(os.path.realpath(d) + os.sep) for d in dossiers)


def vise_la_racine(mots, base, cwd):
    if "/" in mots[0] and os.path.basename(mots[0]) in ENVELOPPES:
        # `/usr/bin/env python3 s.py` : c'est la commande enveloppee qui compte.
        mots = sans_prefixes([os.path.basename(mots[0]), *mots[1:]])[1] or mots
    est_rm = os.path.basename(mots[0]) == "rm"
    _, script, arguments = interprete(mots)
    if not est_rm and script is None:
        return False
    racines = {racine_de(cwd)}
    if base and not temporaire(base):  # sous le dossier temporaire : un banc jetable
        racines.add(racine_de(base))
    racines.discard(None)
    hauts = lignee(os.path.realpath(os.path.expanduser("~")))
    for racine in racines:
        hauts |= lignee(racine)
    if est_rm:
        interdits = hauts | {os.path.join(racine, ".git") for racine in racines}
        return any(resoudre(mot, base) in interdits for mot in cibles_rm(mots))
    chemin = resoudre(script, base)
    if chemin is None or est_systeme(chemin):
        return False
    direct = script == mots[0]
    lexical = resoudre(script, base, suivre=False)
    # Execution directe : jugee sur le chemin ecrit, `.venv` peut pointer hors du depot.
    # Sous un interpreteur : jugee sur le chemin reel, un lien sortant n'y change rien.
    juges = (chemin, lexical) if direct else (chemin,)
    if any(c.startswith(racine + os.sep) for c in juges for racine in racines):
        return False
    if script == mots[0] and os.path.basename(os.path.dirname(lexical)) == "bin":
        return False  # un outil, meme hors depot : `~/go/bin/x .`, `/tmp/v/bin/pip`
    return any(resoudre(mot, base) in hauts for mot in arguments)


def secondes(arguments):
    """Rend la duree d'un `sleep` : GNU additionne ses arguments."""
    total = 0
    for mot in arguments:
        if m := DUREE.fullmatch(mot):
            total += float(m[1]) * UNITES[m[2].lower()]
    return total


def guette(mots):
    """Dit si la commande interroge l'etat d'un fichier ou d'un processus."""
    tete, arguments = mots[0], mots[1:]
    if tete in ("[", "[[", "test"):
        return any(re.fullmatch(r"-[defs]", mot) for mot in arguments)
    if tete == "grep":
        return any(re.fullmatch(r"-[a-zA-Z]*q[a-zA-Z]*", mot) for mot in arguments)
    return tete == "pgrep" or (tete == "kill" and "-0" in arguments)


def attend(suite):
    """Dit si la suite de commandes attend.

    Une boucle qui dort sans rien guetter n'attend pas : c'est la boucle de charge
    d'un harnais de concurrence. Un `until` guette par construction.
    """
    boucles = []  # par boucle ouverte : [guette, dort]
    for mots, _ in suite:
        tete = mots[0]
        if tete in ("while", "until", "for"):
            boucles.append([tete == "until", False])
        elif tete == "done":
            if boucles and all(boucles.pop()):
                return True
        elif tete == "inotifywait" or (
            tete == "tail" and any(SUIVI.fullmatch(mot) for mot in mots[1:])
        ):
            return True
        elif tete == "sleep":
            if secondes(mots[1:]) >= 30:
                return True
            for boucle in boucles:
                boucle[1] = True
        elif guette(mots):
            for boucle in boucles:
                boucle[0] = True
    return any(all(boucle) for boucle in boucles)


def balaie(mots):
    return mots[0] in MUTATIONS or mots[:2] == ["cargo", "mutants"]


def suite_nue(mots):
    mots = [os.path.basename(mots[0]), *mots[1:]]
    if INTERPRETE.fullmatch(mots[0]) and mots[1:2] == ["-m"]:
        mots = mots[2:]
    for lanceur in LANCEURS:
        if mots[: len(lanceur)] == lanceur:
            arguments = mots[len(lanceur) :]
            if lanceur == ["go", "test"] and "-c" in arguments:
                return False
            return not NE_LANCE_RIEN.intersection(arguments) and not any(
                FILTRE.match(mot) or not (mot.startswith("-") or mot.isdigit() or mot in SANS_CIBLE)
                for mot in arguments
            )
    return False


def raison(commande, entree, cwd):
    if len(commande) > LONGUEUR_MAX or not os.path.isdir(cwd):
        return None
    cwd = os.path.realpath(cwd)
    suite = list(commandes(commande, cwd))

    if any(lisible and vise_la_racine(mots, base, cwd) for mots, base, lisible in suite):
        return (
            "Garde atelier : cette commande vise la racine du depot, un de ses "
            "ancetres, son `.git` ou `$HOME`. Un dossier passe a effacer ou a un "
            "script de repro peut etre vide sans recours : passe un dossier neuf "
            "sous le scratchpad, ou laisse le script creer sa propre base "
            "(`tempfile.mkdtemp`)."
        )

    # Le reste se juge la ou tourne chaque commande : base inconnue, rien ne s'applique.
    # Attente et mutations : le depart ou la base suffit (PA2-2). Suite nue : la base seule.
    depart = racine_atelier(cwd)
    agent_suite = [(mots, 1) for mots, base, _ in suite if depart or racine_atelier(base)]
    suite = [(mots, r) for mots, base, _ in suite if (r := racine_atelier(base))]

    if attend(agent_suite):
        return (
            "Garde atelier : un sous-agent n'attend pas. Le cache d'un sous-agent "
            "vit cinq minutes ; chaque reveil apres une attente reecrit tout ton "
            "contexte. Si la commande est courte, lance-la au premier plan, sans "
            "boucle d'attente. Si elle est longue (passe de mutation, suite complete "
            "hors porte, construction lente), ne l'attends pas : "
            "termine ton mandat en donnant la commande exacte et le fichier ou elle "
            "ecrira son verdict ; l'orchestrateur la lance en arriere-plan et confie "
            "le verdict a un agent neuf."
        )

    agent = entree.get("agent_type")
    testeur = isinstance(agent, str) and (agent == "testeur" or agent.endswith(":testeur"))
    if testeur and any(balaie(mots) for mots, _ in agent_suite):
        return (
            "Garde atelier : le testeur ne balaie pas de mutations. La passe de "
            "mutation est un travail long, lance par l'orchestrateur en "
            "arriere-plan ; toi, tu ecris le banc qui tue un mutant nomme."
        )

    if any(
        suite_nue(mots) and os.path.isfile(os.path.join(racine, ".githooks", "atelier-tests.py"))
        for mots, racine in suite
    ):
        return (
            "Garde atelier : pas de suite de tests nue. Passe par "
            "`.githooks/atelier-tests.py delta -- <filtre>` : il rend le compte et "
            "les rouges, et verse le reste dans un journal. Pour un banc isole, "
            "nomme-le (`pytest tests/a.py`, `pytest -k nom`) et filtre sa sortie "
            "(`2>&1 | grep -E ...` ou `| tail -20`)."
        )
    return None


def main():
    try:
        if hasattr(signal, "SIGALRM"):
            signal.signal(signal.SIGALRM, lambda *_: os._exit(0))
            signal.alarm(DELAI)
        entree = json.load(sys.stdin)
        sous_agent = entree.get("agent_id") or entree.get("agent_type")
        if not sous_agent or entree.get("tool_name") != "Bash":
            return  # fil principal : il a ses propres gardes
        commande = (entree.get("tool_input") or {}).get("command") or ""
        cwd = entree.get("cwd") or os.getcwd()
        motif = raison(commande, entree, cwd)
        if motif:
            json.dump(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": motif,
                    }
                },
                sys.stdout,
            )
    except Exception:  # noqa: BLE001, S110 — invariant « un hook ne plante jamais de façon bloquante » : toute entrée anormale = on laisse passer
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
