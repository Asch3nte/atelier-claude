"""Contract K1 of the Finishing batch: `templates/githooks/pre-push`.

The real hook runs in a throwaway repository; `.githooks/atelier-gate.sh` is a
fake: it writes a witness file and returns a chosen code.
"""

import os
import pty
import subprocess

import pytest

Z40, Z64 = "0" * 40, "0" * 64
S1, S2 = "a" * 40, "b" * 40
S64 = "c" * 64
DELETED = f"(delete) {Z40} refs/heads/x {S1}"
UPD = f"refs/heads/m {S1} refs/heads/m {S2}"
MESSAGE = "pre-push gate skipped"


def _git(cwd, *args, env=None):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, env=env)


@pytest.fixture
def env_git(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    return dict(
        os.environ,
        HOME=str(home),
        GIT_CEILING_DIRECTORIES=str(tmp_path),
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@t",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@t",
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_SYSTEM="/dev/null",
    )


def _install(repo, root, code):
    hooks = repo / ".githooks"
    hooks.mkdir(exist_ok=True)
    hook = hooks / "pre-push"
    hook.write_bytes((root / "templates" / "githooks" / "pre-push").read_bytes())
    hook.chmod(0o755)
    gate = hooks / "atelier-gate.sh"
    gate.write_text(f'#!/usr/bin/env bash\necho "$@" > "{repo}/witness"\nexit {code}\n')
    gate.chmod(0o755)
    return hook


@pytest.fixture
def repo(tmp_path, root, env_git):
    d = tmp_path / "repo"
    d.mkdir()
    _git(d, "init", "-q", "-b", "main", env=env_git)
    _install(d, root, 0)
    return d


@pytest.fixture
def launch(repo, root, env_git):
    def _l(stdin_data, code=0):
        _install(repo, root, code)
        (repo / "witness").unlink(missing_ok=True)
        r = subprocess.run(
            [str(repo / ".githooks" / "pre-push"), "origin", "url"],
            cwd=repo,
            input=stdin_data.encode(),
            capture_output=True,
            check=False,
            env=env_git,
            timeout=30,
        )
        return r, (repo / "witness").exists()

    return _l


@pytest.mark.parametrize(
    "stdin_data",
    [
        DELETED + "\n",
        DELETED + "\n" + DELETED.replace("/x ", "/y ") + "\n",
        f"(delete) {Z64} refs/heads/x {S64}\n",
        DELETED,  # last line without a line ending
    ],
    ids=["one", "two", "sha-64", "no-line-ending"],
)
def test_deletion_only_skipped_gate(launch, stdin_data):
    r, runs = launch(stdin_data, code=7)
    assert r.returncode == 0
    assert not runs
    assert MESSAGE in (r.stdout + r.stderr).decode()


@pytest.mark.parametrize(
    "stdin_data",
    [
        "",
        UPD + "\n",
        DELETED + "\n" + UPD + "\n",
        UPD + "\n" + DELETED + "\n",
        UPD + "\n" + DELETED,
        DELETED + "\n" + UPD,
        f"(delete) {Z40} refs/heads/x\n",
        f"(delete) {'0' * 39} refs/heads/x {S1}\n",
        DELETED.replace(S1, S1[:12]) + "\n",  # abbreviated remote SHA: the gate runs
        DELETED + "\r\n",
        DELETED + "\n\n",
    ],
    ids=[
        "empty",
        "update",
        "mixed-del-update",
        "mixed-update-del",
        "mixed-update-del-no-end",
        "mixed-del-update-no-end",
        "three-fields",
        "null-sha-39",
        "abbreviated-remote-sha",
        "crlf",
        "empty-line",
    ],
)
def test_other_cases_run_gate(launch, stdin_data):
    r, runs = launch(stdin_data, code=0)
    assert runs
    assert r.returncode == 0
    assert MESSAGE not in (r.stdout + r.stderr).decode()


@pytest.mark.parametrize("subdir", [False, True], ids=["root", "subdir"])
def test_gitmodules_root_runs_gate_on_deletion_only(repo, root, env_git, subdir):
    (repo / ".gitmodules").write_text("")
    cwd = repo
    if subdir:
        cwd = repo / "a" / "b"
        cwd.mkdir(parents=True)
    _install(repo, root, 7)
    r = subprocess.run(
        [str(repo / ".githooks" / "pre-push"), "origin", "url"],
        cwd=cwd,
        input=(DELETED + "\n").encode(),
        capture_output=True,
        check=False,
        env=env_git,
        timeout=30,
    )
    assert (repo / "witness").exists()
    assert r.returncode == 7
    assert MESSAGE not in (r.stdout + r.stderr).decode()


def test_gate_receives_verdict_pre_push(launch, repo):
    launch(UPD + "\n")
    assert (repo / "witness").read_text().strip() == "--verdict pre-push"


@pytest.mark.parametrize("code", [1, 3, 42])
@pytest.mark.parametrize("stdin_data", ["", UPD + "\n", DELETED + "\n" + UPD + "\n"])
def test_gate_red_code_propagates(launch, stdin_data, code):
    r, runs = launch(stdin_data, code=code)
    assert runs
    assert r.returncode == code


def test_hook_of_repo_identical_to_template(root):
    a = root / ".githooks" / "pre-push"
    b = root / "templates" / "githooks" / "pre-push"
    assert a.read_bytes() == b.read_bytes()


def test_terminal_does_not_block_and_runs_gate(repo, root, env_git):
    _install(repo, root, 0)
    primary, follower = pty.openpty()
    try:
        r = subprocess.run(
            [str(repo / ".githooks" / "pre-push"), "origin", "url"],
            cwd=repo,
            stdin=follower,
            capture_output=True,
            check=False,
            env=env_git,
            timeout=15,  # a blocked `read` here would make it time out
        )
    finally:
        os.close(primary)
        os.close(follower)
    assert r.returncode == 0
    assert (repo / "witness").exists()


# ------------------------------------------------------------ end to end


@pytest.fixture
def pair(tmp_path, root, env_git):
    bare = tmp_path / "bare.git"
    subprocess.run(
        ["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True, env=env_git
    )
    cl = tmp_path / "cl"
    cl.mkdir()
    _git(cl, "init", "-q", "-b", "main", env=env_git)
    _git(cl, "remote", "add", "origin", str(bare))
    _git(cl, "commit", "-q", "--allow-empty", "-m", "one", env=env_git)
    _git(cl, "push", "-q", "origin", "main", "main:old", env=env_git)
    _install(cl, root, 0)
    _git(cl, "config", "core.hooksPath", ".githooks")
    (cl / "witness").unlink(missing_ok=True)
    return cl, bare


def test_e2e_push_delete_skipped_gate(pair, env_git):
    cl, _ = pair
    r = subprocess.run(
        ["git", "-C", str(cl), "push", "origin", "--delete", "old"],
        capture_output=True,
        check=False,
        env=env_git,
        timeout=60,
    )
    assert r.returncode == 0, r.stderr
    assert not (cl / "witness").exists()
    assert MESSAGE in (r.stdout + r.stderr).decode()


def test_e2e_push_mixed_runs_gate(pair, env_git):
    cl, bare = pair
    _git(cl, "commit", "-q", "--allow-empty", "-m", "two", env=env_git)
    r = subprocess.run(
        ["git", "-C", str(cl), "push", "origin", ":old", "main"],
        capture_output=True,
        check=False,
        env=env_git,
        timeout=60,
    )
    assert r.returncode == 0, r.stderr
    assert (cl / "witness").exists()
    refs = subprocess.run(
        ["git", "-C", str(bare), "branch", "--list"],
        capture_output=True,
        text=True,
        env=env_git,
        check=True,
    ).stdout
    assert "old" not in refs


def test_e2e_gate_red_blocks_push(pair, root, env_git):
    cl, _ = pair
    _install(cl, root, 5)
    _git(cl, "commit", "-q", "--allow-empty", "-m", "two", env=env_git)
    r = subprocess.run(
        ["git", "-C", str(cl), "push", "origin", "main"],
        capture_output=True,
        check=False,
        env=env_git,
        timeout=60,
    )
    assert r.returncode != 0


def test_e2e_prune_recurse_submodules_red_gate_does_not_advance_submodule(tmp_path, root, env_git):
    """R1: git removes the rejected (non-ff) refs from the hook's input but still
    pushes the submodules; with `--prune`, the input only holds deletions. The
    gate must run, and the remote submodule must not move."""
    env = dict(
        env_git,
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0="protocol.file.allow",
        GIT_CONFIG_VALUE_0="always",
    )

    def git(cwd, *args, check=True):
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            check=check,
            env=env,
            timeout=60,
        )

    bare_sub, bare = tmp_path / "sub_bare.git", tmp_path / "bare.git"
    for d in (bare_sub, bare):
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(d)], check=True, env=env)
    bootstrapped = tmp_path / "seed"
    bootstrapped.mkdir()
    git(bootstrapped, "init", "-q", "-b", "main")
    git(bootstrapped, "commit", "-q", "--allow-empty", "-m", "s1")
    git(bootstrapped, "push", "-q", str(bare_sub), "main")

    cl = tmp_path / "cl"
    cl.mkdir()
    git(cl, "init", "-q", "-b", "main")
    git(cl, "remote", "add", "origin", str(bare))
    git(cl, "submodule", "add", "-q", "-b", "main", str(bare_sub), "sm")
    git(cl, "commit", "-q", "-m", "one")
    git(cl, "push", "-q", "origin", "main", "main:old")

    # remote main moves ahead on its own: local main will be non-ff.
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(bare), str(other)], check=True, env=env)
    git(other, "commit", "-q", "--allow-empty", "-m", "remote")
    git(other, "push", "-q", "origin", "main")
    git(cl, "fetch", "-q", "origin")  # git rejects the non-ff upfront and drops it from the hook

    # local submodule commit, not pushed
    git(cl / "sm", "checkout", "-q", "-B", "main")
    git(cl / "sm", "commit", "-q", "--allow-empty", "-m", "s2")
    git(cl, "add", "sm")
    git(cl, "commit", "-q", "-m", "two")

    _install(cl, root, 5)
    git(cl, "config", "core.hooksPath", ".githooks")
    (cl / "witness").unlink(missing_ok=True)

    before = git(bare_sub, "rev-list", "--count", "main").stdout.strip()
    assert before == "1"
    r = git(
        cl,
        "push",
        "--prune",
        "--recurse-submodules=on-demand",
        "origin",
        "refs/heads/*:refs/heads/*",
        check=False,
    )
    assert (cl / "witness").exists(), r.stderr
    assert r.returncode != 0
    assert git(bare_sub, "rev-list", "--count", "main").stdout.strip() == before
