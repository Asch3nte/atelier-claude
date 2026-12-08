"""Helpers of the gate tests: `atelier-gate.sh --verdict` (R1) and the fingerprint
of the pre-commit gate (R5).

Each gate call runs with a HOME and a TMPDIR of its own: the steps' `bash -lc`
does not read the user's profile, and the gate's temporaries (logs outside git,
index copy) stay under `tmp_path`, where a test can check that none is left.
"""

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
GATE = ROOT / "templates" / "atelier-gate.sh"


def fixed_log_dir(tmpdir, root):
    """Fixed name of the logs' fallback directory [L1, adversarial 1]:
    `${TMPDIR}/atelier-gate-<uid>-<8 hex of the sha256 of the absolute root>`."""
    h = hashlib.sha256(str(Path(root).resolve()).encode()).hexdigest()[:8]
    return Path(tmpdir) / f"atelier-gate-{os.getuid()}-{h}"


def json_cache(repo):
    return Path(repo) / ".git" / "atelier" / "gate-pre-commit.json"


def contract_fingerprint(repo, env, fmt=1):
    """Fingerprint computed per the contract (batch 1b register, item 15, and L2
    after adversarial 1: `index=` then `ref=` after `head=`), outside the gate.

    `index=`: write-tree of the copy of the real index **before** `add -A` (`none`
    without an index); `ref=`: `git symbolic-ref -q HEAD`, or `detached`. `fmt`: the
    `format` value (1, or 2 at the implementer's choice, L2), read from the JSON.

    The contract fixes the labels and their order; the rendering as text (one
    `key=value` line per label, ended by a line break) is not written there and
    was read off the template. The test
    `test_json_gate_fingerprint_composed_per_contract` guards it. Labels are the
    English ones of batch 1a-2 (`tree=`, `manifest=`, `none`, `detached`).
    """
    repo = Path(repo)

    def git(*args, e=None):
        return subprocess.run(
            ["git", *args], cwd=repo, env=e or env, capture_output=True, text=True, check=False
        )

    git_dir = git("rev-parse", "--absolute-git-dir").stdout.strip()
    with tempfile.TemporaryDirectory(dir=env["TMPDIR"]) as tmp:
        copy = Path(tmp) / "index"
        real = Path(git_dir) / "index"
        index = "none"
        e = dict(env, GIT_INDEX_FILE=str(copy))
        if real.exists():
            copy.write_bytes(real.read_bytes())
            r = git("write-tree", e=e)
            assert r.returncode == 0, r.stderr
            index = r.stdout.strip()
        assert git("add", "-A", e=e).returncode == 0
        tree = git("write-tree", e=e).stdout.strip()
    r = git("rev-parse", "-q", "--verify", "HEAD")
    head = r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "none"
    r = git("symbolic-ref", "-q", "HEAD")
    ref = r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "detached"
    raw = (repo / ".claude" / "project.json").read_bytes()
    manif = hashlib.sha256(raw).hexdigest()
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if isinstance(data, dict):
        # D2: the new key is read first, the former one when the new one is absent.
        key = (
            "fingerprint_without_index"
            if "fingerprint_without_index" in data
            else "empreinte_sans_index"
        )
        without_index = data.get(key) is True
    else:
        without_index = False
    versions = []
    for c in ("rustc -V", "python3 -V", "node -v"):
        v = subprocess.run(
            ["bash", "-lc", c + " 2>&1 </dev/null"],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        output = v.stdout.splitlines()
        versions.append(output[0] if v.returncode == 0 and v.stdout.strip() else "absent")
    rustc, python3, node = versions
    txt = (
        f"format={fmt}\ntree={tree}\nhead={head}\n"
        + ("" if without_index else f"index={index}\n")
        + f"ref={ref}\n"
        f"manifest={manif}\n"
        f"rustc={rustc}\npython3={python3}\nnode={node}\n"
    )
    return hashlib.sha256(txt.encode()).hexdigest()


def forge_cache(repo, fingerprint, date, **others):
    p = json_cache(repo)
    p.parent.mkdir(parents=True, exist_ok=True)
    d = {"format": 1, "fingerprint": fingerprint, "verdict": "PASS", "date": date}
    d.update(others)
    p.write_text(json.dumps(d))
    return p


def declare_exemption(repo, branch, text="Exempt: fix — fixture of the bench, no scope needed\n"):
    """Writes and stages `.atelier/batches/<branch>.md` (the scope check reads the
    index): a valid exemption by default."""
    p = Path(repo) / ".atelier" / "batches" / f"{branch}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    subprocess.run(["git", "add", str(p)], cwd=repo, check=True, capture_output=True)
    return p
