#!/usr/bin/env python3
"""Executeur de tests de l'atelier : la suite tourne, seul le verdict revient.

    usage: atelier-tests.py <mode> [--depuis REF] [--liste] [-- args...]

    mode    delta, ou toute cle-commande de la section `tests` du manifeste
            (complet, rapide...). `delta` ne lance que les unites touchees
            depuis la branche principale.
    --depuis REF   base du delta (defaut : merge-base avec tests.branche_principale)
    --liste        dit ce que delta lancerait, sans rien lancer
    -- args        ajoutes tels quels a la commande (un filtre de nom de banc)

Pourquoi il existe. Un agent paie chaque ligne de sortie d'outil a chaque tour
qui suit : 1 000 lignes de `test ... ok` produites au dixieme tour d'un lot de
quatre-vingts sont relues soixante-dix fois. Filtrer a la main dans chaque
commande marche tant que l'agent n'oublie pas le filtre ; ici, la sortie brute
va dans un journal hors du depot, et seuls le compte, les bancs rouges et leur
`fichier:ligne` remontent. Le detail d'un echec se redemande au journal, cible.

Stack-agnostique comme atelier-gate.sh : il ne connait aucune commande, il les
lit dans .claude/project.json, section `tests`. Il ne connait que des formes de
sortie (`tests.sortie`) : cargo, pytest, go, et une forme generique.

Codes de sortie : 0 vert (ou rien a lancer), 1 rouge, 2 manifeste ou usage.
"""

import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import time

MAX_ECHECS_DETAILLES = 10
MAX_LIGNES_PAR_ECHEC = 5
MAX_LARGEUR = 200


def sortir(message, code=2):
    print("atelier-tests: " + message, file=sys.stderr)
    sys.exit(code)


def git(*args):
    r = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else None


def couper(ligne):
    ligne = ligne.rstrip()
    return ligne if len(ligne) <= MAX_LARGEUR else ligne[: MAX_LARGEUR - 1] + "…"


# ---------------------------------------------------------------- selection


def correspond(chemin, motif):
    """Un motif finissant par / est un prefixe de repertoire, sinon un glob
    teste sur le chemin complet et sur le nom seul (`*.md` attrape docs/a.md)."""
    if motif.endswith("/"):
        return chemin.startswith(motif)
    return fnmatch.fnmatch(chemin, motif) or fnmatch.fnmatch(os.path.basename(chemin), motif)


def fichiers_touches(base):
    """Tout ce qui differe de `base` dans l'arbre de travail — commits de la
    branche, index et modifications non indexees — plus les non suivis. Le lot
    en cours n'est souvent pas encore commite : l'ignorer viderait le delta."""
    suivis = git("diff", "--name-only", base) or ""
    nouveaux = git("ls-files", "--others", "--exclude-standard") or ""
    return sorted({f for f in (suivis + "\n" + nouveaux).splitlines() if f})


def base_du_delta(conf, depuis):
    if depuis:
        return depuis, depuis
    branche = conf.get("branche_principale", "main")
    for ref in (branche, "origin/" + branche):
        mb = git("merge-base", "HEAD", ref)
        if mb:
            # Sur la branche principale elle-meme, merge-base == HEAD : le delta
            # est alors ce qui n'est pas encore commite, ce qui est le bon sens.
            return mb, f"{ref}@{mb[:7]}"
    return "HEAD", f"HEAD (branche '{branche}' introuvable)"


def selectionner(conf, depuis):
    """Rend (commande | None, description, raison_d_escalade | None)."""
    base, nom_base = base_du_delta(conf, depuis)
    touches = fichiers_touches(base)
    if not touches:
        return None, f"aucun fichier modifie depuis {nom_base}", None

    ignorer = conf.get("ignorer", [])
    tout_si = conf.get("tout_si", [])
    unites = conf.get("unites", {})

    cibles, sans_tests, orphelins, retenus = [], [], [], []
    for f in touches:
        if any(correspond(f, m) for m in ignorer):
            continue
        declencheur = next((m for m in tout_si if correspond(f, m)), None)
        if declencheur:
            return None, nom_base, f"{f} touche (tout_si : {declencheur})"
        # Le prefixe le plus long gagne : crates/x/tests/ peut viser plus fin
        # que crates/x/.
        prefixes = sorted((p for p in unites if f.startswith(p)), key=len, reverse=True)
        if not prefixes:
            orphelins.append(f)
            continue
        retenus.append(f)
        cible = unites[prefixes[0]]
        if cible is None:
            sans_tests.append(prefixes[0])
        elif cible not in cibles:
            cibles.append(cible)

    if orphelins:
        # Du cote sur : un fichier que le manifeste ne rattache a rien peut
        # concerner n'importe qui. Le dire ici, c'est ce qui fera completer
        # `unites` ou `ignorer` au lieu de payer la suite entiere en silence.
        extrait = ", ".join(orphelins[:5]) + (" …" if len(orphelins) > 5 else "")
        return None, nom_base, "fichier(s) rattache(s) a aucune unite : " + extrait

    desc = f"{len(touches)} fichier(s) depuis {nom_base}"
    if sans_tests:
        desc += " ; sans tests declares : " + ", ".join(sorted(set(sans_tests)))
    if not cibles:
        return None, desc, None

    modele = conf.get("delta")
    if not modele:
        return None, desc, "tests.delta absent du manifeste"
    commande = modele.replace("{cibles}", " ".join(cibles)).replace(
        "{fichiers}", " ".join(shlex.quote(f) for f in retenus)
    )
    return commande, desc + " → " + " ".join(cibles), None


# ---------------------------------------------------------------- lecture des sorties


def lire_cargo(lignes):
    total = {"reussis": 0, "echecs": 0, "ignores": 0}
    vus = False
    echecs, details, binaire, binaire_de = [], {}, "", {}
    compilation = []
    courant = None
    i = 0
    while i < len(lignes):
        l = lignes[i]
        m = re.match(r"\s*Running (.+?) \(.*/deps/([A-Za-z0-9_]+)-[0-9a-f]+", l)
        if m:
            binaire = f"{m.group(2)}, {m.group(1)}"
        elif re.match(r"\s*Doc-tests (\S+)", l):
            binaire = "doc-tests " + l.split()[-1]
        m = re.match(r"test result: \w+\. (\d+) passed; (\d+) failed; (\d+) ignored", l)
        if m:
            vus = True
            total["reussis"] += int(m.group(1))
            total["echecs"] += int(m.group(2))
            total["ignores"] += int(m.group(3))
        m = re.match(r"test (.+?) \.\.\. FAILED$", l)
        if m and m.group(1) not in binaire_de:
            echecs.append(m.group(1))
            binaire_de[m.group(1)] = binaire
        m = re.match(r"---- (.+?) stdout ----$", l)
        if m:
            courant = m.group(1)
            details[courant] = []
        elif courant is not None:
            # Rust recent intercale l'identifiant du thread : 'nom' (12345) panicked.
            p = re.match(r"thread '.*'(?: \(\d+\))? panicked at (.+):$", l)
            if l == "failures:" or l.startswith("test result:"):
                courant = None
            elif p:
                details[courant].append(p.group(1))
            elif l.strip() and not l.startswith("note: run with"):
                details[courant].append(l)
        # Erreur de compilation : la seule utile est la premiere, avec son lieu.
        # « error: test failed » et « error: N targets failed » sont le bilan de
        # cargo, pas une erreur de code.
        if re.match(r"error(\[E\d+\])?: ", l) and not re.match(
            r"error: (test failed|\d+ targets? failed|could not compile)", l
        ):
            lieu = ""
            for suivante in lignes[i + 1 : i + 4]:
                s = re.match(r"\s*--> (.+)", suivante)
                if s:
                    lieu = s.group(1)
                    break
            compilation.append((l, lieu))
        i += 1
    return (
        total if vus else None,
        [(n, binaire_de.get(n, ""), details.get(n, [])) for n in echecs],
        compilation,
    )


def lire_pytest(lignes):
    total = None
    for l in reversed(lignes):
        # `-q` rend le bilan nu, sans les === qui l'encadrent sinon.
        m = re.match(r"=*\s*(\d+ \w+.*?) in [\d.]+s", l)
        if m:
            total = {"reussis": 0, "echecs": 0, "ignores": 0}
            for n, quoi in re.findall(r"(\d+) (\w+)", m.group(1)):
                if quoi == "passed":
                    total["reussis"] += int(n)
                elif quoi in ("failed", "error", "errors"):
                    total["echecs"] += int(n)
                elif quoi in ("skipped", "xfailed", "deselected"):
                    total["ignores"] += int(n)
            break
    lieux = [l.strip() for l in lignes if re.match(r"^\S+\.py:\d+: \w", l)]
    echecs = []
    for l in lignes:
        m = re.match(r"(FAILED|ERROR) (\S+)(?: - (.*))?", l)
        if m:
            echecs.append((m.group(2), "", [m.group(3)] if m.group(3) else []))
    # Les lieux sortent dans l'ordre des echecs : les apparier est le mieux
    # qu'on puisse faire sans relancer, et la sortie dit que c'est un appariement.
    for k, (nom, b, d) in enumerate(echecs):
        if k < len(lieux):
            d.insert(0, lieux[k])
    return total, echecs, []


def lire_go(lignes):
    echecs, courant = [], None
    for l in lignes:
        m = re.match(r"\s*--- FAIL: (\S+)", l)
        if m:
            courant = (m.group(1), "", [])
            echecs.append(courant)
        elif courant and re.match(r"\s+\S+_test\.go:\d+: ", l):
            courant[2].append(l.strip())
    ok = sum(1 for l in lignes if re.match(r"ok\s+\S+", l))
    ko = sum(1 for l in lignes if re.match(r"FAIL\s+\S+", l))
    total = {"reussis": ok, "echecs": ko, "ignores": 0, "unite": "paquet(s)"} if ok or ko else None
    compilation = [(l, "") for l in lignes if re.match(r"\S+\.go:\d+:\d+: ", l)]
    return total, echecs, compilation


def lire_generique(lignes):
    motif = re.compile(r"(FAIL|Error|error|panic|assert|✗|✕)")
    vues = []
    for l in lignes:
        if motif.search(l) and l.strip() not in vues:
            vues.append(l.strip())
    return None, [("", "", vues[:20])] if vues else [], []


LECTEURS = {"cargo": lire_cargo, "pytest": lire_pytest, "go": lire_go, "generique": lire_generique}


# ---------------------------------------------------------------- execution


def main(argv):
    depuis, liste, extra, args = None, False, [], []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--":
            extra = argv[i + 1 :]
            break
        if a == "--depuis":
            if i + 1 >= len(argv):
                sortir("--depuis attend une reference git")
            depuis = argv[i + 1]
            i += 1
        elif a == "--liste":
            liste = True
        else:
            args.append(a)
        i += 1
    if len(args) != 1:
        sortir("usage: atelier-tests.py <delta|complet|...> [--depuis REF] [--liste] [-- args]")
    mode = args[0]

    racine = git("rev-parse", "--show-toplevel") or os.getcwd()
    os.chdir(racine)
    manifeste = os.path.join(racine, ".claude", "project.json")
    try:
        with open(manifeste) as fm:
            m = json.load(fm)
    except FileNotFoundError:
        sortir(f"pas de manifeste ({manifeste}) — projet non amorce, lancer /atelier-init.")
    except ValueError as e:
        sortir(f"manifeste illisible — {e}")
    conf = m.get("tests") or {}

    def commande_du_mode(nom):
        c = conf.get(nom)
        if isinstance(c, str) and c:
            return c
        # Manifeste d'avant la section `tests` : on retombe sur `commandes`, sauf
        # si elle pointe sur ce script, ce qui ferait boucler.
        repli = {"complet": "test", "rapide": "test:rapide"}.get(nom)
        c = (m.get("commandes") or {}).get(repli or "")
        if c and "atelier-tests" not in c:
            return c
        sortir(f"mode '{nom}' : ni tests.{nom} ni commande de repli dans le manifeste.")

    selection = ""
    if mode == "delta":
        commande, selection, escalade = selectionner(conf, depuis)
        if escalade:
            selection = "delta → COMPLET : " + escalade
            commande = commande_du_mode("complet")
        elif commande is None:
            print("TESTS delta : RIEN A LANCER — " + selection)
            return 0
    else:
        commande = commande_du_mode(mode)

    if extra:
        commande += " " + " ".join(shlex.quote(a) for a in extra)
    if liste:
        print("commande  : " + commande)
        if selection:
            print("selection : " + selection)
        return 0

    dossier = os.path.join(
        git("rev-parse", "--absolute-git-dir") or os.path.join(racine, ".git"), "atelier"
    )
    os.makedirs(dossier, exist_ok=True)
    journal = os.path.join(dossier, f"tests-{mode}.log")
    debut = time.time()
    with open(journal, "w") as j:
        j.write(f"$ {commande}\n")
        j.flush()
        # Shell login, pour la meme raison qu'atelier-gate.sh : rustup, nvm,
        # pyenv s'installent dans le profil, qu'un shell non login ne lit pas.
        code = subprocess.run(
            ["bash", "-lc", commande], stdout=j, stderr=subprocess.STDOUT, check=False
        ).returncode
    duree = time.time() - debut
    with open(journal, errors="replace") as relecture:
        lignes = relecture.read().splitlines()

    forme = conf.get("sortie", "generique")
    total, echecs, compilation = LECTEURS.get(forme, lire_generique)(lignes)

    unite = (total or {}).get("unite", "tests")
    if total:
        compte = (
            f"{total['reussis']} reussis, {total['echecs']} echec(s), {total['ignores']} ignore(s)"
        )
        if unite != "tests":
            compte += " — " + unite
    else:
        compte = f"compte non reconnu (sortie '{forme}')"
    verdict = "PASS" if code == 0 else "FAIL"
    print(f"TESTS {mode} : {verdict} — {compte} ({duree:.1f}s)")

    if code != 0:
        if compilation and not (total and total["reussis"]):
            print("  ✗ ne compile pas :")
            for err, lieu in compilation[:3]:
                print("      " + couper(err) + ("  @ " + lieu if lieu else ""))
        for nom, binaire, detail in echecs[:MAX_ECHECS_DETAILLES]:
            if nom:
                print("  ✗ " + couper(nom + ("  [" + binaire + "]" if binaire else "")))
            for d in detail[:MAX_LIGNES_PAR_ECHEC]:
                print("      " + couper(d))
        if len(echecs) > MAX_ECHECS_DETAILLES:
            print(f"  … et {len(echecs) - MAX_ECHECS_DETAILLES} autre(s) — voir le journal")
        if not echecs and not compilation:
            # Rouge sans echec reconnu : un code de sortie ne ment pas, la
            # lecture si. On montre la fin du journal plutot que rien.
            print("  sortie non reconnue — fin du journal :")
            for l in [l for l in lignes if l.strip()][-12:]:
                print("      " + couper(l))
    if selection:
        print("  selection : " + selection)
    print("  journal   : " + os.path.relpath(journal, racine))
    if code != 0 and os.environ.get("CI"):
        # En CI, personne ne paie le contexte, et le journal meurt avec la
        # machine : on le deverse.
        print("---- journal complet ----")
        print("\n".join(lignes))
    return 1 if code != 0 else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
