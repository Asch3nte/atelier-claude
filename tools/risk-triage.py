#!/usr/bin/env python3
"""Triage du risque d'un lot : ce qu'il vaut en passes adverses, et pourquoi.

    triage-risque.py [--base REV] [--tout]

    --base REV   le point de comparaison ; defaut : la base commune avec
                 origin/<tests.branche_principale du manifeste, sinon main>. Le diff va de la jusqu'a l'arbre de travail,
                 fichiers non suivis compris.
    --tout       liste toutes les occurrences au lieu de trois par signal

Lance depuis la racine du depot. Rend un niveau, le budget de passes adverses
qui en decoule, et les raisons, chacune avec `fichier:ligne` :

    niveau 2  relecture normale, puis passes adverses (budget 2 ou 3)
    niveau 1  relecture normale, aucune passe adverse
    niveau 0  les portes seules

Pourquoi il existe. Sur onkyo-console, toutes les passes adverses qui ont
trouve du C0-C2 portaient sur du code ou **un tiers choisit la valeur qui
arrive**, ou qui **attend, partage ou consomme** une ressource : la tolerie
(places gelees par un `Pong`), le coffre (temporaire detruit par une seconde
instance), l'appairage (message non sollicite), le transport (une valeur de
configuration qui franchit la cadence de 50 ms). Aucune n'a ete predite par la
taille du diff. Ce script fait ce tri sans jeton de modele, pour que le budget
annonce se lise au lieu de s'estimer.

Deux sources de signaux :

- les **motifs lexicaux** ci-dessous, sur les lignes ajoutees du code de
  production (les bancs, la doc et les fichiers de verrou sont ignores) ;
- la cle `zones_de_risque` du manifeste, qui dit ce que la lexie ne voit pas :
  qu'une fonction pure est appelee par le decodeur sur des octets du pair.
  **Le signal se juge sur le code atteint, pas sur le fichier modifie** — c'est
  la zone qui le porte.

Il ne juge rien d'autre qu'un plancher. L'orchestrateur peut relever le niveau
en disant pourquoi ; il ne le baisse jamais en silence. Un faux negatif constate
(un C0-C2 trouve sur un lot classe 0 ou 1) se corrige ici ou dans le manifeste,
pas au cas par cas. Code de sortie 0, ou 2 si git ou le manifeste echouent.
"""

import fnmatch
import json
import os
import re
import subprocess
import sys

# Niveau 2 : ce qui a produit du C0-C2 en passe adverse. Chaque signal se
# justifie par un defaut reel dans la docstring ci-dessus ou dans la skill.
SIGNAUX_2 = {
    "entree-tierce": r"TcpStream|TcpListener|UdpSocket|WebSocket|tungstenite|"
    r"read_exact|read_to_end|read_buf|\brecv(?:_from)?\s*\(|from_utf8|"
    r"\bDeserialize\b|serde_json::from|toml::from|env::var|env::args|"
    r"#\[tauri::command\]|\binvoke\s*\(|\bfetch\s*\(|innerHTML|outerHTML|"
    r"dangerouslySetInnerHTML|\beval\s*\(|new Function\s*\(",
    "temps": r"select!|\btimeout(?:_at)?\s*\(|\bsleep(?:_until)?\s*\(|"
    r"\binterval(?:_at)?\s*\(|\bInstant\b|\bdeadline\b|echeance|"
    r"setTimeout|setInterval|\bretry\b",
    "concurrence": r"\bspawn(?:_blocking)?\s*\(|\bMutex\b|\bRwLock\b|\bArc\s*<|"
    r"\bmpsc\b|\bbroadcast\b|\boneshot\b|\bwatch::|\bAtomic[A-Z]\w*|"
    r"\bthread::|\bNotify\b|\bSemaphore\b|\bWorker\s*\(",
    "ressource": r"with_capacity|\breserve\s*\(|VecDeque|\bchannel\s*\(|"
    r"\bbounded\s*\(|\bextend_from_slice\s*\(|\brepeat\s*\(",
    "etat-externe": r"fs::rename|\brename\s*\(|remove_file|remove_dir|"
    r"create_dir|set_permissions|OpenOptions|\btempfile\b|temp_dir|"
    r"symlink|\bflock\b|tokio::fs|std::fs",
    "memoire": r"\bunsafe\b|transmute|from_raw_parts|\bextern\s+\"C\"",
}

# Niveau 1 : ce qui produit surtout du C3, que la relecture normale et le test
# de mutation rattrapent sans passe adverse.
SIGNAUX_1 = {
    "silence": r"let\s+_\s*=|\.ok\(\)|unwrap_or_default|\bunwrap_or\s*\(|"
    r"catch\s*(?:\(\s*\w*\s*\))?\s*\{\s*\}|\bexcept\s*:|except Exception|"
    r"\.catch\(\s*\(\s*\)\s*=>",
    "conversion": r"\bas\s+[ui](?:8|16|32|64|128|size)\b|\bas\s+f(?:32|64)\b|"
    r"\bparseInt\s*\(|\bparseFloat\s*\(",
    "panique": r"\.unwrap\(\)|\.expect\s*\(|\bpanic!|\bunreachable!|\btodo!",
    "plateforme": r"#\[cfg\((?:not\()?(?:windows|unix|target_os)",
    "journal": r"\b(?:warn|error|info)!\s*\(",
}

# Deux signaux de niveau 2 qui se combinent valent trois passes : la
# concurrence ou le temps sous une entree tierce ou un invariant. C'est le lot
# qui a saigne le plus longtemps (sous-lot b : defauts 5 et 6, vus seulement
# par un banc multi-fils en temps reel).
AGGRAVANTS_A = {"concurrence", "temps"}
AGGRAVANTS_B = {"entree-tierce", "invariant"}

CODE = re.compile(
    r"\.(?:rs|py|ts|tsx|js|jsx|mjs|cjs|go|c|h|cc|cpp|hpp|java|kt|swift|dart|"
    r"cs|rb|php|sh|ps1|sql|vue|svelte|html)$"
)
BANCS = re.compile(
    r"(?:^|/)(?:tests?|bancs?|benches|__tests__|spec)/|_test\.|\.test\.|"
    r"\.spec\.|(?:^|/)test_[^/]*$|(?:^|/)conftest\.py$"
)
# Un module de bancs en ligne (`mod tests {`) : tout ce qui suit dans le fichier
# est ignore. Suppose la convention Rust du module de tests en fin de fichier.
MOD_TESTS = re.compile(r"^\s*(?:#\[cfg\(test\)\]|mod\s+\w*(?:tests|bancs)\w*\s*\{)")
COMMENTAIRE = re.compile(r"^\s*(?://|#(?!\[)|\*|/\*)")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def git(*args):
    r = subprocess.run(
        ["git", *args],
        capture_output=True,
        check=False,
    )
    # fsdecode : un nom non UTF-8 survit en surrogateescape et reste ouvrable.
    r.stdout, r.stderr = os.fsdecode(r.stdout), os.fsdecode(r.stderr)
    if r.returncode != 0:
        erreur = r.stderr.strip().split("\n")[
            0
        ]  # la premiere ligne dit la cause, le reste est de l'aide
        raise RuntimeError(f"git {' '.join(args)} : {erreur or f'code {r.returncode}'}")
    return r.stdout


def lignes_ajoutees(base):
    """{fichier: [(numero, texte)]} des lignes ajoutees depuis `base`. Les chemins
    viennent de `-z` : l'en-tete `+++` du patch reste cite meme avec `-z` (mesure,
    git 2.55), d'ou un diff par fichier. Un renomme y compte comme un fichier neuf."""
    ajouts = {}
    # `--end-of-options` et `--` forcent `base` a etre une revision : sans eux, un nom
    # de fichier passe pour un chemin et `--cached` pour une option (mesure : niveau 0).
    suivis = git(
        "diff",
        "--name-only",
        "--no-renames",
        "--diff-filter=d",
        "--ignore-submodules=none",
        "-z",
        "--end-of-options",
        base,
        "--",
    )
    racine = git("rev-parse", "--show-toplevel").rstrip("\n")
    for chemin in filter(None, suivis.split("\0")):
        ajouts[chemin], numero = [], 0
        # `-C racine` : `-z` rend des chemins depuis la racine, un pathspec part du dossier
        # courant. `--literal-pathspecs` : le nom n'est pas un motif (un chemin qui ne
        # correspondrait a rien rendrait un diff vide, donc niveau 0). Ni diff externe ni
        # textconv, `--text` : un binaire ou de l'UTF-16 donne quand meme ses lignes.
        for l in git(
            "--literal-pathspecs",
            "-C",
            racine,
            "diff",
            "-U0",
            "--no-color",
            "--no-ext-diff",
            "--no-textconv",
            "--text",
            "--ignore-submodules=none",
            "--end-of-options",
            base,
            "--",
            chemin,
        ).splitlines():
            if m := HUNK.match(l):
                numero = int(m.group(1))
            elif numero and l.startswith("+"):  # numero nul : encore dans l'en-tete
                ajouts[chemin].append((numero, l[1:]))
                numero += 1
    for chemin in filter(None, git("ls-files", "-z", "--others", "--exclude-standard").split("\0")):
        try:
            with open(chemin, encoding="utf-8", errors="replace") as f:
                ajouts[chemin] = list(enumerate(f.read().splitlines(), 1))
        except OSError:
            continue
    return ajouts


def lignes_de_production(chemin, ajouts):
    """Les lignes ajoutees qui ne sont ni bancs, ni commentaire."""
    if not CODE.search(chemin) or BANCS.search(chemin):
        return []
    debut_tests = None
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            for n, l in enumerate(f, 1):
                if MOD_TESTS.match(l):
                    debut_tests = n
                    break
    except OSError:
        pass
    return [
        (n, t)
        for n, t in ajouts
        if (debut_tests is None or n < debut_tests) and not COMMENTAIRE.match(t)
    ]


def manifeste(chemin=".claude/project.json"):
    try:
        with open(chemin, encoding="utf-8") as f:
            projet = json.load(f)
    except FileNotFoundError:
        return {}
    if not isinstance(projet, dict):
        print("triage-risque: manifeste illisible — la racine n'est pas un objet", file=sys.stderr)
        sys.exit(2)
    return projet


def main(argv):
    base, tout = None, False
    i = 0
    while i < len(argv):
        if argv[i] == "--base" and i + 1 < len(argv):
            base, i = argv[i + 1], i + 2
        elif argv[i] == "--tout":
            tout, i = True, i + 1
        else:
            print(__doc__.split("\n\n")[1], file=sys.stderr)
            return 2
    if base == "--":  # separateur de chemins : `diff -- --` reussit et rend un delta vide
        raise RuntimeError("base '--' : pas une revision")
    projet = manifeste()
    if base is None:
        branche = projet.get("tests", {}).get("branche_principale") or "main"
        base = git("merge-base", f"origin/{branche}", "HEAD").strip()

    ajouts = lignes_ajoutees(base)
    zones_projet = projet.get("zones_de_risque", [])
    constats = {}  # signal -> [(niveau, "fichier:ligne", extrait)]

    def noter(signal, niveau, lieu, extrait):
        constats.setdefault(signal, []).append((niveau, lieu, extrait))

    motifs = [(s, 2, re.compile(m)) for s, m in SIGNAUX_2.items()]
    motifs += [(s, 1, re.compile(m)) for s, m in SIGNAUX_1.items()]
    for chemin in sorted(ajouts):
        prod = lignes_de_production(chemin, ajouts[chemin])
        for zone in zones_projet:
            if prod and any(fnmatch.fnmatch(chemin, g) for g in zone.get("chemins", [])):
                for signal in zone.get("signaux", ["zone"]):
                    noter(signal, zone.get("niveau", 2), chemin, zone.get("raison", ""))
        for n, texte in prod:
            for signal, niveau, motif in motifs:
                if m := motif.search(texte):
                    noter(signal, niveau, f"{chemin}:{n}", m.group(0))

    niveau = max((n for c in constats.values() for n, _, _ in c), default=0)
    presents = {s for s, c in constats.items() if any(n == 2 for n, _, _ in c)}
    if niveau == 2:
        budget = 3 if presents & AGGRAVANTS_A and presents & AGGRAVANTS_B else 2
    else:
        budget = 0
    suite = {0: "les portes seules", 1: "relecture normale", 2: "relecture normale, puis adverse"}
    print(f"niveau {niveau} — {suite[niveau]} — passes adverses : {budget}")
    for signal in sorted(constats, key=lambda s: (-max(n for n, _, _ in constats[s]), s)):
        occ = constats[signal]
        print(f"  [{max(n for n, _, _ in occ)}] {signal} ({len(occ)})")
        for _, lieu, extrait in occ if tout else occ[:3]:
            print(f"      {lieu}  {extrait}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # un nom non UTF-8 ne fait pas planter un print
    try:
        sys.exit(main(sys.argv[1:]))
    except (RuntimeError, json.JSONDecodeError) as e:
        print(f"triage-risque: {e}", file=sys.stderr)
        sys.exit(2)
