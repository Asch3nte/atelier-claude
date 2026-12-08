#!/usr/bin/env python3
"""Dossier de tri des mutants survivants : ce que le testeur chercherait, deja trouve.

    dossier-mutants.py MISSED [MOTIF...] [--contexte N] [--bancs N]

    MISSED   un fichier de survivants au format de cargo-mutants
             (`missed.txt`, `timeout.txt`) : `fichier:ligne:colonne: description`
    MOTIF    ne garde que les fichiers dont le chemin contient l'un des motifs
             (sous-chaine) ; aucun motif : tout le fichier

Lance depuis la racine du depot. Ecrit le dossier sur la sortie standard, en
Markdown : pour chaque survivant, la ligne mutee dans son contexte, la fonction
qui l'entoure, les bancs qui appellent deja cette fonction, et un pre-tri.

Pourquoi il existe. Mesure du 2026-09-25 (onkyo-console, lot de 14 survivants) :
le testeur a paye environ cinq tours par mutant, et la plupart servaient a
**chercher** — le code autour de la position, les montages des bancs voisins.
Chaque sortie d'outil reste dans son contexte et se relit a chaque tour
suivant ; ce que ce script extrait sans aucun jeton de modele, le testeur n'a
plus a le chercher. Il ne juge rien : le pre-tri est une piste, que le testeur
confirme ou refute en une ligne.

Rust seulement pour l'instant (forme de `fn`, modules de tests `mod tests`,
repertoire `tests/`). Code de sortie 0, ou 2 si MISSED est illisible.
"""

import os
import re
import sys

LIGNE = re.compile(r"^(?P<fichier>[^:]+):(?P<ligne>\d+):(?P<col>\d+): (?P<desc>.*)$")
FONCTION = re.compile(r"\bin (?P<nom>\S+)\s*$")
DEF_FN = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?fn\s+(?P<nom>\w+)"
)
MACRO_JOURNAL = re.compile(
    r"\b(?:tracing::)?(?:trace|debug|info|warn|error|eprintln|println)!\s*\("
)
MOD_TESTS = re.compile(r"^\s*mod\s+\w*(?:tests|bancs)\w*\s*\{")

# Ce que le pre-tri signale comme « equivalent probable » : un affichage, un
# journal. Le testeur le confirme en une ligne ou le refute ; rien n'est
# accepte sur la foi de ce motif.
AFFICHAGE = re.compile(r"(?:Display|Debug) for|::fmt\b|\bjournaliser\w*|\blog\w*\b")


TYPE_AFFICHE = re.compile(r"(?:Display|Debug) for (?P<type>[\w:]+)>")
MOD_DECL = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+(?P<nom>\w+)\s*;")
CFG_FEATURE = re.compile(r'feature\s*=\s*"(?P<f>[^"]+)"')


def fichiers_rs(racine="."):
    for dossier, sous, fichiers in os.walk(racine):
        sous[:] = [
            d
            for d in sous
            if d not in ("target", "node_modules", ".git") and not d.startswith("mutants.out")
        ]
        for f in fichiers:
            if f.endswith(".rs"):
                yield os.path.relpath(os.path.join(dossier, f), racine)


def features_requises(chemin):
    """Caracteristiques sous lesquelles ce fichier est compile : un
    `#![cfg(feature = ..)]` en tete, ou un `#[cfg(feature = ..)]` sur la ligne
    `mod <nom>;` qui le declare dans `lib.rs`/`main.rs`/`mod.rs`. Mesure du
    2026-09-25 : un testeur a mis plusieurs tours a decouvrir qu'un module de
    support de bancs ne se compilait que sous `--features bancs`, et
    cargo-mutants ne l'active pas sans `features` dans sa configuration."""
    requises = set()
    lignes = lire(chemin) or []
    for l in lignes[:30]:
        if l.strip().startswith("#![cfg") and CFG_FEATURE.search(l):
            requises.update(CFG_FEATURE.findall(l))
    nom = os.path.splitext(os.path.basename(chemin))[0]
    dossier = os.path.dirname(chemin)
    for parent in ("lib.rs", "main.rs", "mod.rs"):
        declarant = lire(os.path.join(dossier, parent))
        if not declarant:
            continue
        for i, l in enumerate(declarant):
            m = MOD_DECL.match(l)
            if m and m["nom"] == nom:
                for k in range(max(0, i - 4), i):
                    if declarant[k].strip().startswith("#[cfg") and CFG_FEATURE.search(
                        declarant[k]
                    ):
                        requises.update(CFG_FEATURE.findall(declarant[k]))
    return sorted(requises)


def lecteurs_hors_caisse(chemin, type_affiche, maximum):
    """Ou le type d'un `Display`/`Debug` mute est nomme hors de sa caisse. Un
    affichage n'est equivalent que si personne ne le lit ; le nom seul ne dit
    pas quel type (deux caisses peuvent porter un `Priorite`), d'ou la ligne
    `use` quand il y en a une : le testeur tranche d'un coup d'oeil."""
    nom = type_affiche.split("::")[-1]
    motif = re.compile(r"\b" + re.escape(nom) + r"\b")
    racine = racine_caisse(chemin)
    trouves = []
    for fichier in sorted(fichiers_rs()):
        if fichier.startswith(racine + "/") or fichier == chemin:
            continue
        lignes = lire(fichier) or []
        for i, l in enumerate(lignes):
            if motif.search(l):
                trouves.append((fichier, i + 1, l.strip()[:120]))
                break
        if len(trouves) >= maximum:
            break
    return trouves


# Cache de lecture global au processus (comportement historique du defaut mutable).
_CACHE_LECTURE = {}


def lire(chemin, cache=None):
    if cache is None:
        cache = _CACHE_LECTURE
    if chemin not in cache:
        try:
            # errors="replace" : un octet non UTF-8 dans une source ne coupe pas le dossier.
            with open(chemin, encoding="utf-8", errors="replace") as f:
                cache[chemin] = f.read().split("\n")
        except OSError:
            cache[chemin] = None
    return cache[chemin]


def nom_court(fonction):
    """`<impl Display for X>::fmt` → `fmt` ; `Regulateur::creneau` → `creneau`."""
    return re.split(r"::|>", fonction)[-1].strip() if fonction else None


def fonction_englobante(lignes, index):
    """Premiere ligne `fn` au-dessus de `index`, et la fin de son corps par
    comptage d'accolades. (debut, fin, nom), ou None."""
    for i in range(index, -1, -1):
        m = DEF_FN.match(lignes[i])
        if m:
            profondeur, vu = 0, False
            for j in range(i, len(lignes)):
                profondeur += lignes[j].count("{") - lignes[j].count("}")
                vu = vu or "{" in lignes[j]
                if vu and profondeur <= 0:
                    return i, j, m.group("nom")
            return i, len(lignes) - 1, m.group("nom")
    return None


def debut_des_tests(lignes):
    for i, l in enumerate(lignes):
        if MOD_TESTS.match(l):
            return i
    return len(lignes)


def racine_caisse(chemin):
    parties = chemin.split("/")
    return (
        "/".join(parties[: parties.index("src")]) if "src" in parties else os.path.dirname(chemin)
    )


def bancs_appelants(chemin, nom, maximum):
    """Bancs de la meme caisse qui appellent `nom(` : ceux du module de tests du
    fichier, puis ceux de `tests/`. (fichier, ligne, banc)."""
    if not nom:
        return []
    appel = re.compile(r"\b" + re.escape(nom) + r"\s*[(:<]")
    racine = racine_caisse(chemin)
    candidats = []
    for dossier, _, fichiers in os.walk(racine):
        if "/target" in dossier:
            continue
        for f in fichiers:
            if f.endswith(".rs"):
                candidats.append(os.path.join(dossier, f))
    trouves = []
    for fichier in sorted(candidats, key=lambda c: (c != chemin, c)):
        lignes = lire(fichier)
        if lignes is None:
            continue
        dans_tests = "/tests/" in fichier
        seuil = 0 if dans_tests else debut_des_tests(lignes)
        for i in range(seuil, len(lignes)):
            if appel.search(lignes[i]) and not DEF_FN.match(lignes[i]):
                englobe = fonction_englobante(lignes, i)
                banc = englobe[2] if englobe else "?"
                entree = (fichier, i + 1, banc)
                if all(t[2] != banc or t[0] != fichier for t in trouves):
                    trouves.append(entree)
                if len(trouves) >= maximum:
                    return trouves
    return trouves


def pre_tri(desc, lignes, index, englobe):
    if AFFICHAGE.search(desc):
        return "equivalent probable (affichage/journal)"
    if englobe:
        debut, fin, _ = englobe
        corps = lignes[debut + 1 : fin]
        utiles = [l for l in corps if l.strip() and not l.strip().startswith("//")]
        if utiles and all(
            MACRO_JOURNAL.search(l) or l.strip() in ("}", ");", ")") or l.strip().endswith(",")
            for l in utiles
        ):
            return "equivalent probable (fonction de journal seul)"
    # Une condition dont le bloc ne fait que journaliser : une fois les appels
    # de journal retires (du `macro!(` jusqu'au `);` qui le ferme), il ne doit
    # rien rester — ni valeur rendue, ni affectation, ni `else`.
    if re.search(r"\bif\b", lignes[index]):
        reste, dans_macro = [], False
        for l in (x.strip() for x in lignes[index + 1 : index + 30]):
            if not dans_macro and l.startswith("}"):
                if l != "}":
                    reste.append(l)  # `} else {` : le bloc a une autre branche
                break
            if not dans_macro and MACRO_JOURNAL.search(l):
                dans_macro = True
            if dans_macro:
                if l.endswith(");"):
                    dans_macro = False
                continue
            if l and not l.startswith("//"):
                reste.append(l)
        else:
            reste.append("bloc non referme")
        if not reste:
            return "equivalent probable (la condition ne garde qu'un journal)"
    return "a tuer"


def valeur_entiere(argv, i, minimum):
    """La valeur entiere de l'option `argv[i]`, au moins `minimum` ; erreur d'usage,
    code 2, sinon."""
    try:
        valeur = int(argv[i + 1])
    except (IndexError, ValueError):
        valeur = minimum - 1
    if valeur < minimum:
        print(f"dossier-mutants: {argv[i]} attend un entier >= {minimum}", file=sys.stderr)
        sys.exit(2)
    return valeur


def main(argv):
    contexte, maxi_bancs, motifs, source = 6, 6, [], None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--contexte":
            contexte, i = valeur_entiere(argv, i, 0), i + 2
            continue
        if a == "--bancs":
            maxi_bancs, i = valeur_entiere(argv, i, 1), i + 2
            continue
        if source is None:
            source = a
        else:
            motifs.append(a)
        i += 1
    if source is None:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        with open(source, encoding="utf-8") as f:
            entrees = [LIGNE.match(l.strip()) for l in f if l.strip()]
    except OSError as e:
        print(f"dossier-mutants: {e}", file=sys.stderr)
        return 2
    except UnicodeDecodeError:
        print(f"dossier-mutants: {source} : pas en UTF-8", file=sys.stderr)
        return 2
    entrees = [e for e in entrees if e and (not motifs or any(m in e["fichier"] for m in motifs))]

    comptes = {}
    print(f"# Dossier de tri — {len(entrees)} survivant(s)\n")
    fichier_courant = None
    for n, e in enumerate(entrees, 1):
        chemin, index = e["fichier"], int(e["ligne"]) - 1
        if chemin != fichier_courant:
            fichier_courant = chemin
            print(f"\n## {chemin}\n")
            requises = features_requises(chemin)
            if requises:
                drapeau = ",".join(requises)
                print(
                    f"> **Compile seulement avec `--features {drapeau}`** : lancer ses bancs par "
                    f"`atelier-tests.py delta -- --features {drapeau}`. cargo-mutants ne l'active pas "
                    f"sans `features` dans sa configuration : ses mutants y restent MISSED quel que soit le banc.\n"
                )
        lignes = lire(chemin)
        m = FONCTION.search(e["desc"])
        fonction = m["nom"] if m else None
        print(f"### M{n} — `{chemin}:{e['ligne']}:{e['col']}` — {e['desc']}\n")
        if lignes is None or index >= len(lignes):
            print(
                "_source illisible ou position hors fichier : le fichier a change depuis la passe._\n"
            )
            comptes["position perimee"] = comptes.get("position perimee", 0) + 1
            continue
        englobe = fonction_englobante(lignes, index)
        tri = pre_tri(e["desc"], lignes, index, englobe)
        affiche = TYPE_AFFICHE.search(e["desc"])
        lecteurs = lecteurs_hors_caisse(chemin, affiche["type"], 4) if affiche else []
        if lecteurs and tri.startswith("equivalent"):
            tri = "a verifier (affichage nomme hors caisse : lu par un appelant ?)"
        comptes[tri] = comptes.get(tri, 0) + 1
        print(f"- pre-tri : **{tri}**")
        if englobe:
            print(f"- fonction : `{englobe[2]}`, lignes {englobe[0] + 1}-{englobe[1] + 1}")
        a, b = max(0, index - contexte), min(len(lignes), index + contexte + 1)
        if englobe:
            a, b = max(a, englobe[0]), min(b, englobe[1] + 1)
        print("\n```rust")
        for k in range(a, b):
            marque = ">>" if k == index else "  "
            print(f"{marque}{k + 1:5} {lignes[k]}")
        print("```")
        if lecteurs:
            print("- type affiche, nomme hors de sa caisse (verifier lequel par la ligne `use`) :")
            for fichier, ligne, texte in lecteurs:
                print(f"  - {fichier}:{ligne} — `{texte}`")
        bancs = bancs_appelants(
            chemin, nom_court(fonction) or (englobe[2] if englobe else None), maxi_bancs
        )
        if bancs:
            print("- bancs qui l'appellent deja :")
            for fichier, ligne, banc in bancs:
                print(f"  - `{banc}` — {fichier}:{ligne}")
        else:
            print(
                "- bancs qui l'appellent deja : aucun trouve (appel indirect, ou fonction jamais exercee)"
            )
        print()
    print("\n## Pre-tri\n")
    for tri, c in sorted(comptes.items()):
        print(f"- {tri} : {c}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
