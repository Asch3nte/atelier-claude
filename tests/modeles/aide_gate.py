"""Montages des bancs du lot 1b : `atelier-gate.sh --verdict` (R1) et l'empreinte
de la porte pre-commit (R5).

Chaque appel de la porte tourne avec un HOME et un TMPDIR propres au banc : le
`bash -lc` des etapes ne lit pas le profil de l'usager, et les temporaires de la
porte (journaux hors git, copie d'index) restent sous `tmp_path`, ou un banc peut
verifier qu'il n'en reste rien.
"""

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent.parent
GATE = RACINE / "modeles" / "atelier-gate.sh"


def nom_fixe_journaux(tmpdir, racine):
    """Nom fixe du dossier de repli des journaux [L1, adverse 1] :
    `${TMPDIR}/atelier-porte-<uid>-<8 hex du sha256 de la racine absolue>`."""
    h = hashlib.sha256(str(Path(racine).resolve()).encode()).hexdigest()[:8]
    return Path(tmpdir) / f"atelier-porte-{os.getuid()}-{h}"


def json_cache(depot):
    return Path(depot) / ".git" / "atelier" / "porte-pre-commit.json"


def empreinte_contrat(depot, env, fmt=1):
    """Empreinte calculee selon le contrat (registre lot 1b, point 15, et L2 apres
    l'adverse 1 : `index=` puis `ref=` apres `head=`), hors porte.

    `index=` : write-tree de la copie de l'index reel **avant** `add -A` (`aucun`
    sans index) ; `ref=` : `git symbolic-ref -q HEAD`, ou `detachee`. `fmt` : la
    valeur `format` (1, ou 2 au choix de l'implementeur, L2), lue dans le JSON.

    Le contrat fixe les etiquettes et leur ordre ; la mise en texte (une ligne
    `cle=valeur` par etiquette, terminee par un saut de ligne) n'y est pas
    ecrite et a ete relevee sur le gabarit. Le banc
    `test_json_porte_l_empreinte_composee_selon_le_contrat` la garde.
    """
    depot = Path(depot)

    def git(*args, e=None):
        return subprocess.run(
            ["git", *args], cwd=depot, env=e or env, capture_output=True, text=True, check=False
        )

    git_dir = git("rev-parse", "--absolute-git-dir").stdout.strip()
    with tempfile.TemporaryDirectory(dir=env["TMPDIR"]) as tmp:
        copie = Path(tmp) / "index"
        reel = Path(git_dir) / "index"
        index = "aucun"
        e = dict(env, GIT_INDEX_FILE=str(copie))
        if reel.exists():
            copie.write_bytes(reel.read_bytes())
            r = git("write-tree", e=e)
            assert r.returncode == 0, r.stderr
            index = r.stdout.strip()
        assert git("add", "-A", e=e).returncode == 0
        arbre = git("write-tree", e=e).stdout.strip()
    r = git("rev-parse", "-q", "--verify", "HEAD")
    head = r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "aucun"
    r = git("symbolic-ref", "-q", "HEAD")
    ref = r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "detachee"
    brut = (depot / ".claude" / "project.json").read_bytes()
    manif = hashlib.sha256(brut).hexdigest()
    try:
        donnees = json.loads(brut)
    except ValueError:
        donnees = None
    sans_index = isinstance(donnees, dict) and donnees.get("empreinte_sans_index") is True
    versions = []
    for c in ("rustc -V", "python3 -V", "node -v"):
        v = subprocess.run(
            ["bash", "-lc", c + " 2>&1 </dev/null"],
            cwd=depot,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        sortie = v.stdout.splitlines()
        versions.append(sortie[0] if v.returncode == 0 and v.stdout.strip() else "absent")
    rustc, python3, node = versions
    texte = (
        f"format={fmt}\narbre={arbre}\nhead={head}\n"
        + ("" if sans_index else f"index={index}\n")
        + f"ref={ref}\n"
        f"manifeste={manif}\n"
        f"rustc={rustc}\npython3={python3}\nnode={node}\n"
    )
    return hashlib.sha256(texte.encode()).hexdigest()


def forger_cache(depot, empreinte, date, **autres):
    p = json_cache(depot)
    p.parent.mkdir(parents=True, exist_ok=True)
    d = {"format": 1, "empreinte": empreinte, "verdict": "PASS", "date": date}
    d.update(autres)
    p.write_text(json.dumps(d))
    return p
