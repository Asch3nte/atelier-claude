"""Contract 5 of lot A: check 1 of `agents/scribe.md` on the residues format.

Residues go under a heading `### Restes du lot <branche> (registre …)`. The
heading closes the previous entry (the awk empties its buffer on `^#`), and an open
entry under it that says « fusionné dans main » is still reported; the heading is not.
Tracking text stays in French, as in test_scribe_checks.py.
"""

import os
import re
import shutil
import subprocess

import pytest

pytestmark = pytest.mark.skipif(shutil.which("gawk") is None, reason="gawk missing: tests skipped")

HEADING = "### Restes du lot tracking-fragments (registre ~/projets/registres/x.md)"


@pytest.fixture
def check1(root):
    txt = (root / "agents" / "scribe.md").read_text()
    blocks = re.findall(r"```sh\n(.*?)```", txt, re.DOTALL)
    c1 = [b for b in blocks if "OPEN BUT SAID DONE" in b]
    assert len(c1) == 1
    return c1[0]


def run(check1, tmp_path, text, **env):
    f = tmp_path / "SUIVI.md"
    f.write_text(text)
    return subprocess.run(
        ["bash", "-c", check1.replace("<fichier>", str(f))],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        env=dict(os.environ, **env),
    )


@pytest.mark.parametrize("loc", [{}, {"LC_ALL": "C"}], ids=["locale", "C"])
def test_open_entry_under_residues_heading_saying_merged_is_flagged(check1, tmp_path, loc):
    r = run(check1, tmp_path, f"# Suivi\n\n{HEADING}\n- [ ] reste\n  fusionné dans main\n", **loc)
    assert "OPEN BUT SAID DONE, line 4" in r.stdout, r.stdout + r.stderr


def test_heading_itself_is_not_flagged(check1, tmp_path):
    r = run(check1, tmp_path, f"# Suivi\n\n{HEADING}\n- [ ] reste ordinaire\n")
    assert r.stdout == "" and r.returncode == 0, r.stderr


def test_heading_saying_merged_does_not_taint_the_entry_before_it(check1, tmp_path):
    # the heading empties the buffer: a previous open entry is judged alone
    text = f"- [ ] ancien reste\n{HEADING}\n- [ ] reste ordinaire\n"
    assert run(check1, tmp_path, text).stdout == ""


def test_previous_entry_text_does_not_leak_through_the_heading(check1, tmp_path):
    text = f"- [ ] ancien reste\n  fusionné dans main\n{HEADING}\n- [ ] reste ordinaire\n"
    out = run(check1, tmp_path, text).stdout
    assert (
        out == "OPEN BUT SAID DONE, line 1\n"
    )  # the old entry only, not the one under the heading
