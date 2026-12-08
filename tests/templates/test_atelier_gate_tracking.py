"""Contract of the pre-commit gate's fragment check (lot A, register « CONTRAT DU LOT »,
point 3): at the first commit of a batch, an equipped repository (the tool
`.githooks/atelier-tracking.py` is present) refuses an index that holds a fragment
already merged in main; it never consolidates by itself.
"""

import json

import pytest
from gate_helpers import declare_exemption
from tracking_helpers import arch_block, fragment, make_repo

EXEMPT = "Exempt: fix — fixture of the bench, no scope needed"
OLD = fragment("old", scope=EXEMPT, archive=arch_block("old"))
BRANCH = "batch"


def manifest(counter):
    return json.dumps(
        {
            "gates": {"pre-commit": ["count"], "pre-push": ["count"], "ci": ["count"]},
            "commands": {"count": counter.command},
        }
    )


@pytest.fixture
def batch(tmp_path, git, counter):
    def _batch(fragments=None, equipped=True, branch=BRANCH):
        c = counter()
        d = make_repo(
            tmp_path,
            git,
            {"old": OLD} if fragments is None else fragments,
            manifest=manifest(c),
            equipped=equipped,
            branch=branch,
        )
        return d, c

    return _batch


def gate(run_gate, d):
    return run_gate(d, "pre-commit")


def test_first_commit_with_merged_fragment_in_index_is_refused(run_gate, batch):
    d, c = batch()
    declare_exemption(d, BRANCH, EXEMPT + "\n")
    r = gate(run_gate, d)
    assert r.returncode == 1, r.stdout + r.stderr
    out = r.stdout + r.stderr
    assert "✗ tracking" in out
    assert "python3 .githooks/atelier-tracking.py consolidate" in out  # the exact command
    assert ".atelier/batches/old.md" in out
    assert c.value() == 0  # refused before any step runs


def test_gate_refusal_does_not_consolidate(run_gate, batch):
    d, _ = batch()
    declare_exemption(d, BRANCH, EXEMPT + "\n")
    before = (d / "RESTE_A_FAIRE.archive.md").read_text()
    gate(run_gate, d)
    assert (d / ".atelier" / "batches" / "old.md").exists()
    assert (d / "RESTE_A_FAIRE.archive.md").read_text() == before


def test_first_commit_after_consolidation_passes(run_gate, batch, git):
    d, c = batch()
    git(d, "rm", "-q", ".atelier/batches/old.md")
    declare_exemption(d, BRANCH, EXEMPT + "\n")
    r = gate(run_gate, d)
    assert r.returncode == 0, r.stdout + r.stderr
    assert c.value() == 1


def test_main_own_fragment_in_index_is_never_a_hit(run_gate, batch):
    d, _ = batch({"main": fragment("main", scope=EXEMPT)})
    declare_exemption(d, BRANCH, EXEMPT + "\n")
    r = gate(run_gate, d)
    assert r.returncode == 0, r.stdout + r.stderr


def test_branch_reusing_a_merged_name_with_main_blob_is_refused(run_gate, batch):
    d, c = batch({BRANCH: fragment(BRANCH, scope=EXEMPT)})
    git_status = (d / ".atelier" / "batches" / f"{BRANCH}.md").exists()
    assert git_status  # inherited from main, identical blob
    r = gate(run_gate, d)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "✗ tracking" in r.stdout + r.stderr
    assert c.value() == 0


def test_branch_reusing_a_merged_name_with_new_declaration_passes(run_gate, batch):
    d, _ = batch({BRANCH: fragment(BRANCH, scope=EXEMPT)})
    declare_exemption(d, BRANCH, "Exempt: refactor — a brand new declaration here\n")
    r = gate(run_gate, d)
    assert r.returncode == 0, r.stdout + r.stderr


def test_second_commit_of_the_batch_is_not_refused(run_gate, batch, git):
    d, _ = batch()
    git(d, "rm", "-q", ".atelier/batches/old.md")
    declare_exemption(d, BRANCH, EXEMPT + "\n")
    git(d, "commit", "-q", "-m", "first commit of the batch")
    # a merged fragment comes back into the index (e.g. a merge of main): not the first commit
    git(d, "checkout", "-q", "main", "--", ".atelier/batches/old.md")
    (d / "x.txt").write_text("x\n")
    git(d, "add", "x.txt")
    r = gate(run_gate, d)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "tracking" not in (r.stdout + r.stderr).replace("tracking-fragments", "")


def test_not_equipped_info_line_at_first_commit(run_gate, batch):
    d, _ = batch(equipped=False)
    declare_exemption(d, BRANCH, EXEMPT + "\n")
    r = gate(run_gate, d)
    assert r.returncode == 0, r.stdout + r.stderr  # the merged fragment is not refused
    assert "~ tracking:" in r.stdout + r.stderr


def test_not_equipped_no_info_line_after_the_first_commit(run_gate, batch, git):
    d, _ = batch(equipped=False)
    declare_exemption(d, BRANCH, EXEMPT + "\n")
    git(d, "commit", "-q", "-m", "first")
    (d / "x.txt").write_text("x\n")
    git(d, "add", "x.txt")
    r = gate(run_gate, d)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "~ tracking:" not in r.stdout + r.stderr


def test_equipped_with_dangling_link_exits_2(run_gate, batch):
    d, c = batch()
    tool = d / ".githooks" / "atelier-tracking.py"
    tool.unlink()
    tool.symlink_to(d / "missing-target.py")
    declare_exemption(d, BRANCH, EXEMPT + "\n")
    r = gate(run_gate, d)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "atelier-tracking.py" in r.stderr
    assert c.value() == 0


@pytest.mark.parametrize(
    "text",
    [
        EXEMPT + "\n",
        "Scope: docs/scoping/feature.md\n\nfree text, no sections\n",
        EXEMPT + "\nRegister: ~/reg/x.md\n\n## State\nshipped\n\n## Residues\n- [ ] r\n",
    ],
    ids=["exempt-only", "declaration-with-prose", "exempt-with-sections"],
)
def test_existing_declarations_stay_valid(run_gate, batch, git, text):
    d, _ = batch({})
    (d / "docs" / "scoping").mkdir(parents=True)
    (d / "docs" / "scoping" / "feature.md").write_text("# F\nStatus: validated\n")
    git(d, "add", "-A")
    declare_exemption(d, BRANCH, text)
    r = gate(run_gate, d)
    assert r.returncode == 0, r.stdout + r.stderr


def test_on_main_no_fragment_check(run_gate, batch):
    d, _ = batch(branch=None)
    r = gate(run_gate, d)
    assert "✗ tracking" not in r.stdout + r.stderr


def test_already_consolidated_but_not_staged_gives_the_git_add_command(run_gate, batch, git):
    # H7: "run consolidate" would be a dead end ("nothing to consolidate").
    from tracking_helpers import run_tool

    d, c = batch()
    declare_exemption(d, BRANCH, EXEMPT + "\n")
    assert run_tool(d, "consolidate").returncode == 0  # worktree done, index untouched
    r = gate(run_gate, d)
    assert r.returncode == 1, r.stdout + r.stderr
    out = r.stdout + r.stderr
    assert "git add -A -- .atelier/batches/old.md" in out
    assert c.value() == 0


# ------------------------------------------------------------ P2-4: messages that loop


def test_temporary_index_commit_with_paths_gets_a_message_that_does_not_loop(
    run_gate, batch, git, tmp_path
):
    # `git commit -- <paths>` builds a temporary index from HEAD: the staged deletion is
    # not in it, and "git add -A -- <fragment>" would fail (pathspec did not match).
    import os
    import subprocess

    from tracking_helpers import run_tool

    d, c = batch()
    declare_exemption(d, BRANCH, EXEMPT + "\n")
    assert run_tool(d, "consolidate").returncode == 0
    git(d, "add", "-A")
    tmp_index = tmp_path / "tmp-index"
    env = {**os.environ, "GIT_INDEX_FILE": str(tmp_index)}
    subprocess.run(["git", "read-tree", "HEAD"], cwd=d, env=env, check=True)
    # the paths of `git commit -- <paths>`: the declaration, but not the staged deletion
    subprocess.run(
        ["git", "add", "--", f".atelier/batches/{BRANCH}.md"], cwd=d, env=env, check=True
    )
    r = run_gate(d, "pre-commit", env={"GIT_INDEX_FILE": str(tmp_index)})
    assert r.returncode == 1, r.stdout + r.stderr
    out = r.stdout + r.stderr
    assert "temporary index" in out
    assert "commit without paths" in out
    assert 'git add -A -- .atelier/batches/old.md"' not in out  # the command that fails
    assert c.value() == 0


def test_reused_name_with_unstaged_declaration_says_git_add_not_consolidate(run_gate, batch):
    d, c = batch({BRANCH: fragment(BRANCH, scope=EXEMPT)})
    (d / ".atelier" / "batches" / f"{BRANCH}.md").write_text(
        "Exempt: refactor — a brand new declaration here\n"
    )  # written, not staged
    r = gate(run_gate, d)
    assert r.returncode == 1, r.stdout + r.stderr
    out = r.stdout + r.stderr
    assert f"git add -- .atelier/batches/{BRANCH}.md" in out
    assert "consolidate" not in out.split("✗ tracking", 1)[1].splitlines()[0]
    assert c.value() == 0


def test_gate_commands_printed_from_a_subfolder_start_with_cd_root(run_gate, batch):
    d, _ = batch()
    declare_exemption(d, BRANCH, EXEMPT + "\n")
    (d / "sub").mkdir()
    r = run_gate(d / "sub", "pre-commit")
    assert r.returncode == 1, r.stdout + r.stderr
    out = r.stdout + r.stderr
    assert f"cd {d.resolve()} && python3 .githooks/atelier-tracking.py consolidate" in out or (
        f"cd {d} && python3 .githooks/atelier-tracking.py consolidate" in out
    )
