"""Bench of `atelier-cleanup.py`: the cleanup at the start of a batch.

The contract is the domain expert's reframing of batch E (register of the
batch, "Recadrage", 2026-12-09): the cleanup writes only in the repository and
its git common dir. Registers and scratchpad folders are listed with the
command to run oneself (`shlex`-quoted), or "not proposed: <reason>"; merged
batch branches are deleted locally only, origin is never touched; processes
are listed, never signalled. Exit 1 for anything after an action began.

Each test builds a throwaway world in tmp_path, without network: a local bare
repository as `origin`, PR merges made with
`git merge --no-ff -m "Merge pull request #<n> from x/<b>"`, a fake HOME for
the registers, and the temporary root redirected by ATELIER_CLEANUP_TMP_ROOT.

Every process a test starts is a `sleep 917` owned by the `spawn` fixture,
which kills and reaps it whatever the outcome.
"""

import os
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
TEMPLATES = ROOT / "templates"
RESIDUES = "<!-- atelier:residues -->"
ACTIVE = f"# Tracking\n\n## Open\n\n{RESIDUES}\n\n- [ ] existing open entry\n"
ARCHIVE = "# Archive\n\n- ~~old~~ done\n"
SLEEP = "917"  # a distinctive duration: `pgrep -af "sleep 917"` finds any leak
PROJECT = "proj"
REG = "~/registres/proj-feat.md"  # where the registers of `proj` live


def dead_pid():
    """A pid no process can have: above the kernel's pid_max."""
    return int(Path("/proc/sys/kernel/pid_max").read_text()) + 1


def fingerprint(top):
    """Every entry under top (links not followed): kind, mode, mtime, bytes."""
    out = {}
    for folder, dirs, files in os.walk(top):
        for name in dirs + files:
            p = os.path.join(folder, name)
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                out[p] = ("link", os.readlink(p))
            elif stat.S_ISREG(st.st_mode):
                out[p] = ("file", st.st_mode, st.st_mtime_ns, Path(p).read_bytes())
            else:
                out[p] = ("dir", st.st_mode, st.st_mtime_ns)
    return out


def age(path, seconds):
    """Set the mtime (and atime) of path to `seconds` ago, link not followed."""
    t = time.time() - seconds
    os.utime(path, (t, t), follow_symlinks=False)


class World:
    """tmp_path/{home, cl (tmp root), origin.git, repo}; the repo is on `main`
    with one commit pushed to origin, the two atelier scripts in .githooks/.
    `home` names HOME's folder: a space, a quote or a line break in it reach
    the register paths through `~`."""

    def __init__(self, tmp_path, home="home"):
        self.tmp = tmp_path
        self.home = tmp_path / home
        self.tmp_root = tmp_path / "cl"
        self.bare = tmp_path / "origin.git"
        self.repo = tmp_path / "repo"
        self.home.mkdir()
        self.tmp_root.mkdir()
        env = dict(os.environ)
        for k in list(env):
            if k.startswith(("GIT_", "ATELIER_")):
                del env[k]
        env.pop("XDG_CONFIG_HOME", None)
        env.update(
            HOME=str(self.home),
            ATELIER_CLEANUP_TMP_ROOT=str(self.tmp_root),
            GIT_CEILING_DIRECTORIES=str(tmp_path),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
            GIT_AUTHOR_NAME="t",
            GIT_AUTHOR_EMAIL="t@example.invalid",
            GIT_COMMITTER_NAME="t",
            GIT_COMMITTER_EMAIL="t@example.invalid",
        )
        self.env = env
        self.git("init", "-q", "--bare", "-b", "main", str(self.bare), cwd=tmp_path)
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "project.json").write_text(f'{{"name": "{PROJECT}"}}\n')
        (self.repo / "RESTE_A_FAIRE.md").write_text(ACTIVE)
        (self.repo / "RESTE_A_FAIRE.archive.md").write_text(ARCHIVE)
        (self.repo / ".githooks").mkdir()
        for name in ("atelier-tracking.py", "atelier-cleanup.py"):
            shutil.copy(TEMPLATES / name, self.repo / ".githooks" / name)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "initial")
        self.initial = self.git("rev-parse", "HEAD")
        self.git("remote", "add", "origin", str(self.bare))
        self.git("push", "-q", "origin", "main")

    def git(self, *args, cwd=None, date=None):
        env = dict(self.env)
        if date is not None:
            env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = f"@{int(date)} +0000"
        r = subprocess.run(
            ["git", *args],
            cwd=cwd or self.repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert r.returncode == 0, f"git {args}: {r.stderr}"
        return r.stdout.strip()

    def bare_git(self, *args):
        return self.git("--git-dir", str(self.bare), *args, cwd=self.tmp)

    def has_ref(self, ref, bare=False):
        args = ("show-ref", "-q", "--verify", ref)
        cwd = self.tmp if bare else self.repo
        pre = ("--git-dir", str(self.bare)) if bare else ()
        r = subprocess.run(["git", *pre, *args], cwd=cwd, env=self.env, check=False)
        return r.returncode == 0

    def register(self, name="proj-feat.md", text="register\n", folder="registres"):
        path = self.home / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def fragment_text(self, register=None):
        line = f"Register: {register}\n" if register is not None else ""
        return (
            f"Scope: docs/x.md\n{line}\n## State\nshipped\n\n"
            "## Archive\n### Section — archivé le 2026-01-01\n"
            "- ~~entry~~ ✅ **fait** (2026-01-01)\n"
        )

    def branch(self, name, register=None, files=None, start="main", push=True, fragment=True):
        """A batch branch with one commit adding its fragment (citing `register`
        if given); fragment=False: a branch that is not an atelier batch."""
        self.git("switch", "-q", "-c", name, start)
        files = dict(files or {f"work-{name}.txt": f"{name}\n"})
        if fragment:
            files[f".atelier/batches/{name}.md"] = self.fragment_text(register)
        for path, text in files.items():
            p = self.repo / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"work on {name}")
        if push:
            self.git("push", "-q", "origin", name)
        return self.git("rev-parse", "HEAD")

    def merge(self, name, n=1, message=None, date=None):
        """Merge `name` into main as GitHub does (no fast-forward), push main."""
        self.git("switch", "-q", "main")
        msg = message or f"Merge pull request #{n} from x/{name}"
        self.git("merge", "-q", "--no-ff", "-m", msg, name, date=date)
        self.git("push", "-q", "origin", "main")

    def pr(self, name, n=1, register=None, date=None):
        tip = self.branch(name, register=register)
        self.merge(name, n=n, date=date)
        return tip

    def start(self, name="next", start="main"):
        """The new batch's branch, checked out."""
        self.git("switch", "-q", "-c", name, start)

    def run(self, *args):
        return subprocess.run(
            [sys.executable, str(self.repo / ".githooks" / "atelier-cleanup.py"), *args],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )


@pytest.fixture
def world(tmp_path, no_survivor):
    return World(tmp_path)


def survivors(top):
    """{pid: what} of the live processes whose cwd or argv lies under top."""
    top, found = str(top), {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or int(entry) == os.getpid():
            continue
        try:
            cwd = os.readlink(f"/proc/{entry}/cwd")
            argv = Path(f"/proc/{entry}/cmdline").read_bytes().split(b"\0")
        except OSError:
            continue  # gone, a zombie, or not ours
        args = [os.fsdecode(a) for a in argv if a]
        if cwd == top or cwd.startswith(top + "/") or any(top in a for a in args):
            found[int(entry)] = f"cwd {cwd}, argv {args}"
    return found


@pytest.fixture(autouse=True)
def no_survivor(tmp_path):
    """After each test (and after `spawn`'s teardown): no process left running
    from, or naming, the test's tmp_path. Any found is killed, then reported."""
    yield
    left = survivors(tmp_path)
    for pid in left:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    assert left == {}, f"processes survived the test: {left}"


@pytest.fixture
def spawn(no_survivor):
    """spawn(cwd, argv=None) -> Popen of `sleep 917` (or argv); every one is
    killed and reaped at teardown."""
    procs = []

    def _spawn(cwd, argv=None):
        p = subprocess.Popen(
            argv or ["sleep", SLEEP],
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs.append(p)
        return p

    try:
        yield _spawn
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
            p.wait(timeout=5)


def scratch(world, sid="sess1", sub="work", seconds=2000):
    """<tmp root>/s/<sid>/scratchpad/<sub>/note.txt, all aged by `seconds`."""
    pad = world.tmp_root / "s" / sid / "scratchpad"
    folder = pad / sub
    folder.mkdir(parents=True)
    (folder / "note.txt").write_text("scratch\n")
    for p in (folder / "note.txt", folder, pad):
        age(p, seconds)
    return folder


def batch_with_scratch(world, merge_date, folder):
    """Batch `feat` merged at merge_date; its register cites folder."""
    reg = world.register(text=f"# register\nscratch: {folder}\n")
    world.pr("feat", register=REG, date=merge_date)
    world.start()
    return reg


def out_lines(r):
    return r.stdout.splitlines()


def listed_lines(r, needle):
    return [ln for ln in out_lines(r) if needle in ln]


def archive_command(path):
    """The exact command the contract suggests to archive the register at path."""
    target = os.path.join(os.path.dirname(path), "archive", os.path.basename(path))
    return (
        f"mkdir -p -- {shlex.quote(os.path.dirname(target))} && "
        f"mv -n -- {shlex.quote(str(path))} {shlex.quote(target)}"
    )


def assert_no_command(r):
    """No command suggested anywhere in the output."""
    assert "mv -n" not in r.stdout and "rm -r" not in r.stdout, r.stdout


def assert_lines_not_forged(r):
    """Every line of the output is the script's own: none starts elsewhere."""
    for ln in out_lines(r):
        assert ln.startswith(("atelier-cleanup: ", "  ")), f"forged line {ln!r}:\n{r.stdout}"


# -- 0. the central invariant: only the repository and its common dir change ------


def test_invariant_a_real_pass_writes_only_in_the_repository_and_its_common_dir(world, spawn):
    # A complete world: two merged batches with a register each (one in a
    # hostile place, ~/.ssh), the registers citing a scratchpad folder, a
    # process working in it, old dead logs, a worktree whose folder is gone,
    # the merged batch branches present locally and on origin.
    folder = scratch(world)
    holder = spawn(folder)
    reg = world.register(text=f"# register\nscratch: {folder}\n")
    ssh = world.register(name="id_x", text=f"KEY\nscratch: `{folder}`\n", folder=".ssh")
    feat_tip = world.pr("feat", n=1, register=REG)
    develop_tip = world.pr("develop", n=2, register="~/.ssh/id_x")
    world.start()
    logs = world.repo / ".git" / "atelier"
    logs.mkdir()
    log = logs / f"spot-mutant.{dead_pid()}.log"
    log.write_text("x")
    age(log, 7200)
    world.git("worktree", "add", "-q", str(world.tmp / "gone"), "-b", "gonebr")
    shutil.rmtree(world.tmp / "gone")
    before = fingerprint(world.tmp)
    outside = {str(p): fingerprint(p) for p in (world.home, world.tmp_root, world.bare)}

    r = world.run()

    after = fingerprint(world.tmp)
    assert {str(p): fingerprint(p) for p in (world.home, world.tmp_root, world.bare)} == outside
    changed = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
    assert [p for p in changed if not under_path(p, world.repo)] == [], changed
    assert holder.poll() is None, "a process was signalled"
    # The pass did its work: the invariant is not met by doing nothing.
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (world.repo / ".atelier" / "batches" / "feat.md").exists()
    assert not (world.repo / ".atelier" / "batches" / "develop.md").exists()
    assert not log.exists()
    assert not (world.repo / ".git" / "worktrees" / "gone").exists()
    assert not world.has_ref("refs/heads/feat")
    assert not world.has_ref("refs/heads/develop")
    assert world.bare_git("rev-parse", "refs/heads/feat") == feat_tip
    assert world.bare_git("rev-parse", "refs/heads/develop") == develop_tip
    assert reg.read_text() == f"# register\nscratch: {folder}\n"
    assert ssh.read_text() == f"KEY\nscratch: `{folder}`\n"


def under_path(p, top):
    top = str(top)
    return p == top or p.startswith(top + os.sep)


# -- 1. --dry-run writes nothing -----------------------------------------------


def test_dry_run_changes_nothing_byte_for_byte(world, spawn):
    folder = scratch(world)
    holder = spawn(folder)
    reg = batch_with_scratch(world, time.time() + 1000, folder)
    logs = world.repo / ".git" / "atelier"
    logs.mkdir()
    (logs / f"spot-mutant.{dead_pid()}.log").write_text("x")
    age(logs / f"spot-mutant.{dead_pid()}.log", 7200)
    world.git("worktree", "add", "-q", str(world.tmp / "gone"), "-b", "gonebr")
    shutil.rmtree(world.tmp / "gone")
    before = fingerprint(world.tmp)

    r = world.run("--dry-run")

    assert fingerprint(world.tmp) == before
    assert holder.poll() is None, "dry run signalled a process"
    assert r.returncode == 0, r.stdout + r.stderr
    # The plan is shown in full: the run above had something to refrain from.
    for expected in (
        "consolidate .atelier/batches/feat.md",
        archive_command(str(reg)),
        "delete log",
        "prune worktree entry",
        "delete branch feat",
        "origin/feat (merged by PR #1)",
        f"pid {holder.pid},",
        f"rm -r -- {shlex.quote(str(folder))}",
    ):
        assert expected in r.stdout, f"{expected!r} missing from the plan:\n{r.stdout}"


# -- 2. consolidate is the first action; the listing comes before it ---------------


def _world_where_consolidate_fails(world):
    """A dead old log and a stale worktree entry planned; the archive read-only
    so the real consolidate fails (the dry run only reads it)."""
    logs = world.repo / ".git" / "atelier"
    logs.mkdir()
    log = logs / f"spot-mutant.{dead_pid()}.log"
    log.write_text("x")
    age(log, 7200)
    world.git("worktree", "add", "-q", str(world.tmp / "gone"), "-b", "gonebr")
    shutil.rmtree(world.tmp / "gone")
    archive = world.repo / "RESTE_A_FAIRE.archive.md"
    archive.chmod(0o444)
    return archive


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes through a read-only mode")
def test_consolidate_failing_as_first_action_exit_2_nothing_else_register_already_listed(world):
    reg = world.register(text="the register\n")
    world.pr("feat", register=REG)
    world.start()
    archive = _world_where_consolidate_fails(world)
    outside = [world.home, world.tmp_root, world.bare, world.repo / ".git" / "atelier"]
    before = {str(p): fingerprint(p) for p in outside}
    refs = world.git("for-each-ref")

    try:
        r = world.run()
    finally:
        archive.chmod(0o644)

    assert r.returncode == 2, r.stdout + r.stderr
    assert "consolidate failed" in r.stdout, "exit 2 came before the real consolidate"
    assert {str(p): fingerprint(p) for p in outside} == before
    assert world.git("for-each-ref") == refs
    assert (world.repo / ".git" / "worktrees" / "gone").exists(), (
        "worktree entry pruned after consolidate failed"
    )
    # The register was listed with the plan, before consolidate ran (and failed).
    lines = out_lines(r)
    listed = [i for i, ln in enumerate(lines) if archive_command(str(reg)) in ln]
    failed = [i for i, ln in enumerate(lines) if "consolidate failed" in ln]
    assert listed and listed[0] < failed[0], r.stdout


def test_register_listed_with_the_plan_although_consolidate_deletes_its_fragment(world):
    reg = world.register(text="the register\n")
    world.pr("feat", register=REG)
    world.start()

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert not (world.repo / ".atelier" / "batches" / "feat.md").exists()
    lines = out_lines(r)
    listed = [i for i, ln in enumerate(lines) if archive_command(str(reg)) in ln]
    done = [i for i, ln in enumerate(lines) if "done, " in ln]
    plan = [i for i, ln in enumerate(lines) if "consolidate .atelier/batches/feat.md" in ln]
    assert listed and plan and done and plan[0] < listed[0] < done[0], r.stdout


# -- 3. branches: local only, origin never touched --------------------------------


def test_batch_branch_merged_by_pr_deleted_locally_origin_intact_github_line(world):
    tip = world.pr("feat")
    world.start()

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert not world.has_ref("refs/heads/feat")
    assert world.bare_git("rev-parse", "refs/heads/feat") == tip
    assert world.has_ref("refs/heads/main", bare=True)
    github = listed_lines(r, "origin/feat (merged by PR #1)")
    assert len(github) == 1 and "Automatically delete head branches" in github[0], r.stdout


def test_develop_with_a_fragment_deleted_locally_origin_intact_unmerged_branch_kept(world):
    feat = world.pr("feat", n=1)
    develop = world.pr("develop", n=2)
    wip = world.branch("wip")  # pushed, never merged
    world.start()
    bare_before = fingerprint(world.bare)

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert not world.has_ref("refs/heads/feat")
    assert not world.has_ref("refs/heads/develop")
    assert world.git("rev-parse", "refs/heads/wip") == wip
    assert fingerprint(world.bare) == bare_before
    assert world.bare_git("rev-parse", "refs/heads/develop") == develop
    assert world.bare_git("rev-parse", "refs/heads/feat") == feat
    for name, n in (("feat", 1), ("develop", 2)):
        github = listed_lines(r, f"origin/{name} (merged by PR #{n})")
        assert len(github) == 1 and "Automatically delete head branches" in github[0], r.stdout
    assert not listed_lines(r, "origin/wip"), r.stdout


def test_origin_unreachable_changes_nothing_no_network_used(world):
    tip = world.pr("feat")
    world.start()
    world.git("remote", "set-url", "origin", str(world.tmp / "nowhere.git"))

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert not world.has_ref("refs/heads/feat")
    assert world.bare_git("rev-parse", "refs/heads/feat") == tip
    assert not (world.tmp / "nowhere.git").exists()


def _squash(world):
    world.branch("feat")
    world.git("switch", "-q", "main")
    world.git("merge", "-q", "--squash", "feat")
    world.git("commit", "-q", "-m", "Merge pull request #1 from x/feat")
    world.git("push", "-q", "origin", "main")


def _commit_after_merge(world):
    world.pr("feat")
    world.git("switch", "-q", "feat")
    (world.repo / "late.txt").write_text("late\n")
    world.git("add", "-A")
    world.git("commit", "-q", "-m", "late commit")
    world.git("push", "-q", "origin", "feat")


def _message_not_a_pr(world):
    world.branch("feat")
    world.merge("feat", message="Merge branch 'feat'")


def _message_pr_of_another_branch(world):
    world.branch("feat")
    world.merge("feat", message="Merge pull request #1 from x/other")


def _never_merged(world):
    world.branch("feat")
    world.git("switch", "-q", "main")


def _pr_without_fragment(world):
    world.branch("feat", fragment=False)
    world.merge("feat")


def _pr_adding_the_fragment_of_another_branch(world):
    world.branch("feat", fragment=False, files={".atelier/batches/other.md": world.fragment_text()})
    world.merge("feat")


@pytest.mark.parametrize(
    "setup",
    [
        _squash,
        _commit_after_merge,
        _message_not_a_pr,
        _message_pr_of_another_branch,
        _never_merged,
        _pr_without_fragment,
        _pr_adding_the_fragment_of_another_branch,
    ],
)
def test_branch_not_recognised_as_merged_is_kept_locally_and_on_origin(world, setup):
    setup(world)
    world.start()

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert world.has_ref("refs/heads/feat")
    assert world.has_ref("refs/heads/feat", bare=True)


def test_develop_merged_by_pr_without_fragment_kept_locally_and_on_origin(world):
    tip = world.branch("develop", fragment=False)
    world.merge("develop")
    world.start()

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert world.git("rev-parse", "refs/heads/develop") == tip
    assert world.bare_git("rev-parse", "refs/heads/develop") == tip
    assert "develop" not in r.stdout, r.stdout


def test_current_branch_merged_by_pr_is_kept(world):
    world.pr("feat")
    world.git("switch", "-q", "feat")

    r = world.run()

    assert world.has_ref("refs/heads/feat")
    assert r.returncode == 1, r.stdout + r.stderr


def test_branch_checked_out_in_a_worktree_is_kept(world):
    world.pr("feat")
    world.start()
    world.git("worktree", "add", "-q", str(world.tmp / "wt"), "feat")

    r = world.run()

    assert world.has_ref("refs/heads/feat")
    assert r.returncode == 1, r.stdout + r.stderr


def test_main_never_deleted_even_when_a_pr_merge_names_it(world):
    # origin/main lags at S, and main holds "Merge pull request #9 from x/main"
    # whose second parent is S: main's own name must never be deleted.
    tree = world.git("rev-parse", "HEAD^{tree}")
    side = world.git("commit-tree", tree, "-p", world.initial, "-m", "side")
    merge = world.git(
        "commit-tree",
        tree,
        "-p",
        world.initial,
        "-p",
        side,
        "-m",
        "Merge pull request #9 from x/main",
    )
    world.git("push", "-q", "--force", "origin", f"{side}:refs/heads/main")
    world.git("update-ref", "refs/heads/main", merge)
    world.start()

    r = world.run()

    assert world.has_ref("refs/heads/main", bare=True)
    assert world.has_ref("refs/heads/main")
    assert "origin/main" not in r.stdout
    assert r.returncode == 0, r.stdout + r.stderr


# Moves a planned branch's tip between the plan and the action: right after the
# real `consolidate` (the first action), as a person committing on it would.
MOVE_TIP = r"""
import importlib.util, subprocess, sys
spec = importlib.util.spec_from_file_location("cleanup", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
moves = [a.split("=") for a in sys.argv[2:]]
real_run = subprocess.run
def run(argv, *a, **k):
    r = real_run(argv, *a, **k)
    if "consolidate" in argv and "--dry-run" not in argv:
        for branch, sha in moves:
            real_run(["git", "update-ref", f"refs/heads/{branch}", sha], check=True)
    return r
subprocess.run = run
sys.exit(m.main([]))
"""


def run_with_moved_tips(world, *branches):
    """Run the real pass with each branch's tip advanced, between plan and
    action, onto a new commit outside `main`; returns (result, {branch: new tip})."""
    moves = {}
    for b in branches:
        moves[b] = world.git("commit-tree", f"{b}^{{tree}}", "-p", b, "-m", "after the plan")
    wrapper = world.tmp / "move_tip.py"
    wrapper.write_text(MOVE_TIP)
    r = subprocess.run(
        [
            sys.executable,
            str(wrapper),
            str(world.repo / ".githooks" / "atelier-cleanup.py"),
            *[f"{b}={sha}" for b, sha in moves.items()],
        ],
        cwd=world.repo,
        env=world.env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    return r, moves


def test_branch_whose_tip_moved_between_plan_and_action_is_kept_never_forced(world):
    world.pr("feat")
    world.start()

    r, moves = run_with_moved_tips(world, "feat")

    assert world.git("rev-parse", "refs/heads/feat") == moves["feat"]
    assert r.returncode == 1, r.stdout + r.stderr
    assert "git refused to delete branch feat (PR #1)" in r.stdout, r.stdout


def test_branch_whose_tip_did_not_move_is_deleted_by_the_same_path(world):
    world.pr("feat")
    world.start()

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert not world.has_ref("refs/heads/feat")


def test_tag_named_like_the_deleted_branch_is_left_intact(world):
    world.pr("feat")
    world.start()
    world.git("tag", "feat", world.initial)
    world.git("push", "-q", "origin", "refs/tags/feat")

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert not world.has_ref("refs/heads/feat")
    assert world.has_ref("refs/heads/feat", bare=True)
    assert world.has_ref("refs/tags/feat", bare=True)
    assert world.has_ref("refs/tags/feat")


# -- 4. registers: listed with the command to run oneself, never moved ------------


@pytest.mark.parametrize("home", ["home", "h o'me $(x)"])
def test_register_listed_with_its_exact_quoted_command_and_left_in_place(
    tmp_path, no_survivor, home
):
    world = World(tmp_path, home=home)
    reg = world.register(text="the register\n")
    world.pr("feat", register=REG)
    world.start()
    before = fingerprint(world.home)

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert fingerprint(world.home) == before
    expected = (
        f"atelier-cleanup: register {reg} of .atelier/batches/feat.md, "
        f"to archive yourself: {archive_command(str(reg))}"
    )
    assert expected in out_lines(r), r.stdout
    assert shlex.split(archive_command(str(reg)).split(" && ")[1])[3:] == [
        str(reg),
        str(reg.parent / "archive" / reg.name),
    ]


@pytest.mark.parametrize("home", ["home", "h o'me $(x)"])
def test_register_line_with_other_words_is_ambiguous_no_mv_nothing_moved(
    tmp_path, no_survivor, home
):
    world = World(tmp_path, home=home)
    reg = world.register(text="the register\n")
    world.pr("feat", register=REG + " (renamed later)")
    world.start()
    before = fingerprint(world.home)

    r = world.run()

    assert fingerprint(world.home) == before
    assert reg.exists()
    assert_no_command(r)
    assert_lines_not_forged(r)
    lines = listed_lines(r, "of .atelier/batches/feat.md")
    assert len(lines) == 1 and "not proposed: ambiguous Register line" in lines[0], r.stdout


def _relative(world):
    world.register()
    return "registres/proj-feat.md", "registres/proj-feat.md", "not an absolute path"


def _absent(world):
    return REG, str(world.home / "registres" / "proj-feat.md"), "not found"


def _a_folder(world):
    (world.home / "registres" / "proj-feat.md").mkdir(parents=True)
    return REG, str(world.home / "registres" / "proj-feat.md"), "not a regular file"


def _escape_character(world):
    world.register(name="proj\x1bfeat.md")
    shown = str(world.home / "registres" / "proj\\x1bfeat.md")
    return "~/registres/proj\x1bfeat.md", shown, "a non-printable character"


def _link_in_a_component(world):
    # T-E1: ~/registres is a link; the real path is elsewhere.
    (world.home / "elsewhere").mkdir()
    (world.home / "elsewhere" / "proj-feat.md").write_text("register\n")
    (world.home / "registres").symlink_to(world.home / "elsewhere")
    return REG, str(world.home / "registres" / "proj-feat.md"), "reached through a link"


def _the_register_is_a_link(world):
    real = world.register(name="real.md")
    (world.home / "registres" / "proj-feat.md").symlink_to(real)
    return REG, str(world.home / "registres" / "proj-feat.md"), "reached through a link"


def _inside_the_repository(world):
    path = world.repo / "notes" / "proj-feat.md"
    with open(world.repo / ".git" / "info" / "exclude", "a") as f:
        f.write("notes/\n")  # untracked, kept out of the batch's `git add -A`
    path.parent.mkdir()
    path.write_text("register\n")  # untracked
    return str(path), str(path), "belongs to the repository"


def _inside_another_worktree(world):
    wt = world.tmp / "wt"
    world.git("worktree", "add", "-q", "--detach", str(wt), "main")
    (wt / "proj-feat.md").write_text("register\n")
    return str(wt / "proj-feat.md"), str(wt / "proj-feat.md"), "belongs to the repository"


def _target_exists(world):
    world.register()
    world.register(text="an older one\n", folder="registres/archive")
    return REG, str(world.home / "registres" / "proj-feat.md"), "exists"


@pytest.mark.parametrize(
    "setup",
    [
        _relative,
        _absent,
        _a_folder,
        _escape_character,
        _link_in_a_component,
        _the_register_is_a_link,
        _inside_the_repository,
        _inside_another_worktree,
        _target_exists,
    ],
)
def test_register_not_proposed_with_its_reason_no_command_nothing_moved(world, setup):
    spec, shown, reason = setup(world)
    world.git("switch", "-q", "main")
    world.pr("feat", register=spec)
    world.start()
    before = fingerprint(world.tmp)

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    head = f"atelier-cleanup: register {shown} of .atelier/batches/feat.md — not proposed: "
    lines = [ln for ln in out_lines(r) if ln.startswith(head)]
    assert len(lines) == 1 and reason in lines[0], r.stdout
    assert_no_command(r)
    assert_lines_not_forged(r)
    after = fingerprint(world.tmp)
    changed = [p for p in set(before) | set(after) if before.get(p) != after.get(p)]
    assert [p for p in changed if not under_path(p, world.repo)] == [], changed


def test_register_with_a_line_break_through_home_not_proposed_no_forged_line(tmp_path, no_survivor):
    world = World(tmp_path, home="ho\nme")
    world.register()
    world.pr("feat", register=REG)
    world.start()
    before = fingerprint(world.home)

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert listed_lines(r, "not proposed: a non-printable character"), r.stdout
    assert_no_command(r)
    assert_lines_not_forged(r)
    assert fingerprint(world.home) == before


def test_hostile_register_pointing_in_home_is_only_listed_home_byte_for_byte(world):
    key = world.register(name="id_x", text="KEY\n", folder=".ssh")
    world.pr("feat", register="~/.ssh/id_x")
    world.start()
    before = fingerprint(world.home)

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert fingerprint(world.home) == before
    assert key.read_text() == "KEY\n"
    assert listed_lines(r, archive_command(str(key))), r.stdout


# -- 5. logs ----------------------------------------------------------------------


def test_logs_removed_only_when_dead_and_old_never_locks_gate_or_tests_logs(world):
    world.start()
    world.git("worktree", "add", "-q", str(world.tmp / "wt"), "-b", "wtbr")
    common = world.repo / ".git" / "atelier"
    in_wt = world.repo / ".git" / "worktrees" / "wt" / "atelier"
    dead, alive = dead_pid(), os.getpid()
    removed = [
        common / f"spot-mutant.{dead}.log",
        common / f"mutant-ponctuel.{dead}.log",
        common / "mutant-ponctuel.log",
        common / "porte-pre-commit.log",
        common / "porte-pre-commit.json",
        in_wt / f"spot-mutant.{dead}.log",
        in_wt / "porte-pre-push.log",
    ]
    kept_old = [
        common / f"spot-mutant.{alive}.log",
        common / f"tests-delta.{dead}.log",
        # The current names on main while batch B1 is not merged: never touched.
        common / "tests-delta.log",
        common / "tests-complet.log",
        in_wt / "tests-full.log",
        common / "gate-pre-commit.json",
        common / "gate-pre-push.log",
        common / "gate.lock",
        common / "tests.lock",
        in_wt / "gate.lock",
        in_wt / f"tests-full.{dead}.log",
    ]
    kept_recent = [in_wt / f"mutant-ponctuel.{dead}.log", in_wt / "tests-delta.log"]
    for p in removed + kept_old + kept_recent:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("log\n")
    for p in removed + kept_old:
        age(p, 7200)
    for p in kept_recent:
        age(p, 1800)

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert [str(p) for p in removed if p.exists()] == []
    assert [str(p) for p in kept_old + kept_recent if not p.exists()] == []


# -- 6. scratchpad folders and processes: listed, never acted on ------------------


def test_scratch_folder_of_a_consolidated_register_listed_with_exact_rm_never_removed(world):
    pad = world.tmp_root / "s" / "sess1" / "scratchpad"
    cited, uncited = pad / "run 2'x", pad / "run"
    for d in (cited, uncited):
        d.mkdir(parents=True)
        (d / "note.txt").write_text("x\n")
    reg = world.register(text=f"# register\nscratch: `{cited}`\n")
    world.pr("feat", register=REG)
    world.start()
    before = fingerprint(world.tmp_root)

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert fingerprint(world.tmp_root) == before, "something under the tmp root changed"
    lines = listed_lines(r, f"scratchpad folder {cited}, cited by the register {reg}")
    assert len(lines) == 1, r.stdout
    assert lines[0].endswith(f"rm -r -- {shlex.quote(str(cited))}"), r.stdout
    assert shlex.split(lines[0].rsplit(": ", 1)[1]) == ["rm", "-r", "--", str(cited)]
    assert not listed_lines(r, f"rm -r -- {uncited}\n"), r.stdout
    assert not [ln for ln in out_lines(r) if ln.endswith(f"rm -r -- {uncited}")], r.stdout


def _scratch_through_a_link(world):
    real = world.tmp / "elsewhere"
    (real / "scratchpad" / "work").mkdir(parents=True)
    (real / "scratchpad" / "work" / "note.txt").write_text("keep\n")
    (world.tmp_root / "s").mkdir()
    (world.tmp_root / "s" / "sess1").symlink_to(real)
    folder = world.tmp_root / "s" / "sess1" / "scratchpad" / "work"
    return str(folder), str(folder), "reached through a link"


def _scratch_escape_character(world):
    folder = scratch(world, sub="wo\x1brk")
    return f"`{folder}`", str(folder).replace("\x1b", "\\x1b"), "a non-printable character"


def _scratch_inside_a_worktree(world):
    pad = world.tmp_root / "s" / "sess1" / "scratchpad"
    pad.mkdir(parents=True)
    world.git("worktree", "add", "-q", "--detach", str(pad / "wt"), "main")
    return str(pad / "wt"), str(pad / "wt"), "belongs to the repository"


def _scratch_holding_a_worktree(world):
    folder = scratch(world)
    world.git("worktree", "add", "-q", "--detach", str(folder / "wt"), "main")
    return str(folder), str(folder), "holds "


def _scratch_bare_citation_followed_by_a_space(world):
    pad = world.tmp_root / "s" / "sess1" / "scratchpad"
    for sub in ("run", "run 2"):
        (pad / sub).mkdir(parents=True)
    return f"{pad / 'run'} 2/ was the run", str(pad / "run"), "ambiguous citation"


@pytest.mark.parametrize(
    "setup",
    [
        _scratch_through_a_link,
        _scratch_escape_character,
        _scratch_inside_a_worktree,
        _scratch_holding_a_worktree,
        _scratch_bare_citation_followed_by_a_space,
    ],
)
def test_scratch_folder_not_proposed_with_its_reason_no_rm_nothing_removed(world, setup):
    citation, shown, reason = setup(world)
    reg = world.register(text=f"# register\nscratch: {citation}\n")
    world.pr("feat", register=REG)
    world.start()
    before = fingerprint(world.tmp)

    r = world.run()

    head = (
        f"atelier-cleanup: scratchpad folder {shown}, cited by the register {reg} — not proposed: "
    )
    lines = [ln for ln in out_lines(r) if ln.startswith(head)]
    assert len(lines) == 1 and reason in lines[0], r.stdout
    assert "rm -r" not in r.stdout, r.stdout
    assert_lines_not_forged(r)
    after = fingerprint(world.tmp)
    changed = [p for p in set(before) | set(after) if before.get(p) != after.get(p)]
    assert [p for p in changed if not under_path(p, world.repo)] == [], changed


def test_scratch_folder_of_a_register_not_consolidated_here_not_listed(world):
    folder = scratch(world)
    world.register(name="proj-other.md", text=f"# other\nscratch: {folder}\n")
    world.branch("other", register="~/registres/proj-other.md", push=False)  # not merged
    world.git("switch", "-q", "main")
    world.register(text="# register, citing nothing\n")
    world.pr("feat", register=REG)
    world.start()

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert str(folder) not in r.stdout, r.stdout
    assert (folder / "note.txt").exists()


def test_process_with_its_cwd_in_a_cited_folder_listed_alive_folder_listed_with_rm(world, spawn):
    folder = scratch(world)
    holder = spawn(folder)
    batch_with_scratch(world, time.time() + 1000, folder)
    before = fingerprint(world.tmp_root)

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    assert holder.poll() is None, "a process was signalled"
    assert fingerprint(world.tmp_root) == before
    assert [ln for ln in listed_lines(r, f"pid {holder.pid},") if "left running" in ln], r.stdout
    assert listed_lines(r, f"rm -r -- {shlex.quote(str(folder))}"), r.stdout


def test_other_process_under_the_tmp_root_only_listed(world, spawn):
    other = world.tmp_root / "s" / "sess2"
    other.mkdir(parents=True)
    bystander = spawn(other)
    world.start()

    r = world.run()

    assert bystander.poll() is None, "a process holding no eligible folder was signalled"
    assert f"pid {bystander.pid}" in r.stdout
    assert other.is_dir()
    assert r.returncode == 0, r.stdout + r.stderr


def test_process_only_naming_the_folder_listed_never_signalled_folder_kept(world, spawn):
    folder = scratch(world)
    # cwd outside, the folder only an argument (like tail/grep).
    reader = spawn(
        world.tmp, [sys.executable, "-c", f"import time; time.sleep({SLEEP})", str(folder)]
    )
    batch_with_scratch(world, time.time() + 1000, folder)

    r = world.run()

    assert reader.poll() is None, "a process only naming the folder was signalled"
    assert (folder / "note.txt").exists()
    assert f"pid {reader.pid}" in r.stdout, r.stdout
    assert r.returncode == 0, r.stdout + r.stderr


# -- 7. worktrees -----------------------------------------------------------------


def test_worktree_whose_folder_is_gone_is_pruned(world):
    world.git("worktree", "add", "-q", str(world.tmp / "gone"), "-b", "gonebr")
    world.git("worktree", "add", "-q", str(world.tmp / "alive"), "-b", "alivebr")
    shutil.rmtree(world.tmp / "gone")
    world.start()

    r = world.run()

    assert r.returncode == 0, r.stdout + r.stderr
    entries = sorted(p.name for p in (world.repo / ".git" / "worktrees").iterdir())
    assert entries == ["alive"]


# -- 8. exit contract --------------------------------------------------------------

# Loads the script and strikes once, right after a given action: a signal sent
# to itself (as Ctrl-C, `kill`, a closed terminal), its standard output closed
# by the reader, or an unexpected exception.
INJECT = r"""
import importlib.util, os, signal, subprocess, sys
spec = importlib.util.spec_from_file_location("cleanup", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
what, when = sys.argv[2], sys.argv[3]

def strike():
    if what == "closed":
        r, w = os.pipe()
        os.close(r)
        os.dup2(w, 1)
        os.close(w)
    elif what == "error":
        raise RuntimeError("injected")
    else:
        os.kill(os.getpid(), getattr(signal, what))

if when == "consolidate":
    real_run = subprocess.run
    def run(argv, *a, **k):
        r = real_run(argv, *a, **k)
        if "consolidate" in argv and "--dry-run" not in argv:
            strike()
        return r
    subprocess.run = run
elif when == "log":
    real_unlink = os.unlink
    def unlink(p, *a, **k):
        real_unlink(p, *a, **k)
        strike()
    os.unlink = unlink
elif when == "summary":
    real_say = m.say
    def say(line):
        if line.startswith("done,"):
            strike()
        real_say(line)
    m.say = say
sys.exit(m.main([]))
"""


def run_injected(world, what, when):
    wrapper = world.tmp / "inject.py"
    wrapper.write_text(INJECT)
    return subprocess.run(
        [
            sys.executable,
            str(wrapper),
            str(world.repo / ".githooks" / "atelier-cleanup.py"),
            what,
            when,
        ],
        cwd=world.repo,
        env=world.env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


@pytest.mark.parametrize("when", ["consolidate", "log", "summary"])
@pytest.mark.parametrize("what", ["SIGINT", "SIGTERM", "SIGHUP", "closed", "error"])
def test_p4_signal_closed_output_or_error_after_an_action_exit_1(world, what, when):
    world.pr("feat")
    world.start()
    log = world.repo / ".git" / "atelier" / f"spot-mutant.{dead_pid()}.log"
    log.parent.mkdir()
    log.write_text("x")
    age(log, 7200)

    r = run_injected(world, what, when)

    assert r.returncode == 1, r.stdout + r.stderr
    assert "Traceback" not in r.stderr, r.stderr
    assert not (world.repo / ".atelier" / "batches" / "feat.md").exists(), "consolidate not run"
    if what != "closed" and when != "summary":
        assert world.has_ref("refs/heads/feat"), "an action ran after the interruption"


def test_unexpected_exception_during_actions_named_in_one_line_with_summary(world):
    world.pr("feat")
    world.start()
    log = world.repo / ".git" / "atelier" / f"spot-mutant.{dead_pid()}.log"
    log.parent.mkdir()
    log.write_text("x")
    age(log, 7200)

    r = run_injected(world, "error", "log")

    assert r.returncode == 1, r.stdout + r.stderr
    assert "RuntimeError: injected" in r.stdout, r.stdout
    assert "done, " in r.stdout, r.stdout


def _closed_pipe_run(world, args, stderr_too):
    reader, writer = os.pipe()
    os.close(reader)  # `| true` that already exited: every write fails
    try:
        return subprocess.run(
            [sys.executable, str(world.repo / ".githooks" / "atelier-cleanup.py"), *args],
            cwd=world.repo,
            env=world.env,
            stdin=subprocess.DEVNULL,
            stdout=writer,
            stderr=writer if stderr_too else subprocess.PIPE,
            text=True,
            check=False,
            timeout=30,
        )
    finally:
        os.close(writer)


@pytest.mark.parametrize("args", [["--bogus"], []])
def test_p8_both_outputs_to_a_closed_pipe_exit_2_never_120(world, args):
    # `atelier-cleanup.py 2>&1 | true`: the usage error on stderr, or the plan
    # on stdout, meets a reader gone before any action: exit 2, nothing done.
    world.pr("feat")
    world.start()
    before = fingerprint(world.tmp)

    r = _closed_pipe_run(world, args, stderr_too=True)

    assert r.returncode == 2
    assert fingerprint(world.tmp) == before, "an action ran though the output was closed"


def test_h12_stdout_closed_during_the_plan_exit_2_nothing_done(world):
    world.register(text="the register\n")
    world.pr("feat", register=REG)
    world.start()
    log = world.repo / ".git" / "atelier" / f"spot-mutant.{dead_pid()}.log"
    log.parent.mkdir()
    log.write_text("x")
    age(log, 7200)
    before = fingerprint(world.tmp)

    r = _closed_pipe_run(world, [], stderr_too=False)

    assert r.returncode == 2, r.stderr
    assert "Traceback" not in r.stderr, r.stderr
    assert fingerprint(world.tmp) == before, "an action was run after the plan was cut"


@pytest.mark.parametrize("dry_run", [True, False])
def test_line_of_consolidate_not_understood_refused_and_stderr_relayed(world, dry_run):
    tracking = world.repo / ".githooks" / "atelier-tracking.py"
    text = tracking.read_text()
    guard = 'if __name__ == "__main__":\n'
    assert guard in text
    tracking.write_text(
        text.replace(
            guard,
            guard + "    print('atelier-tracking: a line nobody knows', flush=True)\n"
            "    print('a warning of consolidate', file=sys.stderr, flush=True)\n",
        )
    )
    world.git("commit", "-q", "-am", "tracking that talks more")
    world.git("push", "-q", "origin", "main")
    world.pr("feat")
    world.start()

    r = world.run("--dry-run") if dry_run else world.run()

    assert r.returncode == 1, r.stdout + r.stderr
    assert "not understood: atelier-tracking: a line nobody knows" in r.stdout, r.stdout
    assert "a warning of consolidate" in r.stdout, r.stdout


def test_summary_counts_done_failed_and_refused_apart(world):
    world.pr("feat", n=1)  # its tip moves after the plan: failed
    world.pr("w", n=2)
    world.start()
    world.git("worktree", "add", "-q", str(world.tmp / "wt"), "w")  # checked out: refused
    log = world.repo / ".git" / "atelier" / f"spot-mutant.{dead_pid()}.log"
    log.parent.mkdir()
    log.write_text("x")
    age(log, 7200)

    r, _ = run_with_moved_tips(world, "feat")

    assert r.returncode == 1, r.stdout + r.stderr
    assert world.has_ref("refs/heads/feat") and world.has_ref("refs/heads/w")
    assert not log.exists()
    summary = listed_lines(r, "done, ")
    assert len(summary) == 1 and summary[0].endswith("; 1 failed, 1 refused"), r.stdout
    assert " of " in summary[0], r.stdout


# -- Q2: a bare citation glued to other characters is never read as a shorter one --


# `.` and `:` inside a bare name are part of it (a valid folder name): they are
# covered between backquotes below, where a trailing one must not be stripped.
GLUED = [
    ("(", "x(2)"),
    ("[", "y[1]"),
    ("'", "q'1"),
    ("\u00a0", "z\u00a0old"),  # no-break space
    ("\u2003", "e\u2003old"),  # em space
]


@pytest.mark.parametrize("glue,cited", GLUED, ids=[repr(g) for g, _ in GLUED])
def test_bare_citation_glued_to_other_characters_proposes_no_command(world, glue, cited):
    pad = world.tmp_root / "s" / "sess1" / "scratchpad"
    head = cited.split(glue)[0]
    for sub in (head, cited):  # the sibling that is a prefix of the citation, and the cited one
        (pad / sub).mkdir(parents=True)
        (pad / sub / "live.txt").write_text("x\n")
    reg = world.register(text=f"# register\nscratch: {pad}/{cited}\n")
    world.pr("feat", register=REG)
    world.start()
    before = fingerprint(world.tmp_root)

    r = world.run()

    assert "rm -r" not in r.stdout, r.stdout
    assert_lines_not_forged(r)
    assert fingerprint(world.tmp_root) == before
    assert reg.exists()


@pytest.mark.parametrize("name", ["v.", "c:", "w,", "p;"])
def test_citation_between_backquotes_names_the_exact_folder_nothing_stripped(world, name):
    pad = world.tmp_root / "s" / "sess1" / "scratchpad"
    sibling = name[:-1]
    for sub in (name, sibling):
        (pad / sub).mkdir(parents=True)
        (pad / sub / "live.txt").write_text("x\n")
    world.register(text=f"# register\nscratch: `{pad / name}`\n")
    world.pr("feat", register=REG)
    world.start()

    r = world.run()

    commands = [ln for ln in out_lines(r) if "rm -r --" in ln]
    assert len(commands) == 1, r.stdout
    assert shlex.split(commands[0].rsplit(": ", 1)[1]) == ["rm", "-r", "--", str(pad / name)]


# -- Q3: a second signal right behind the first never turns exit 2 into -15 -------

WAIT_FOR_SIGNALS = r"""
import importlib.util, sys, time
spec = importlib.util.spec_from_file_location("cleanup", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
def cleanup(*a, **k):
    sys.stdout.write("ready\n")
    sys.stdout.flush()
    time.sleep(30)
m.cleanup = cleanup
sys.exit(m.main([]))
"""


def test_two_close_sigterms_before_any_action_exit_2_twenty_times(world):
    wrapper = world.tmp / "wait.py"
    wrapper.write_text(WAIT_FOR_SIGNALS)
    codes = []
    for gap in [0.001 + 0.0006 * i for i in range(20)]:
        p = subprocess.Popen(
            [sys.executable, str(wrapper), str(world.repo / ".githooks" / "atelier-cleanup.py")],
            cwd=world.repo,
            env=world.env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            assert p.stdout.readline() == "ready\n"
            os.kill(p.pid, signal.SIGTERM)
            time.sleep(gap)
            try:
                os.kill(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            p.communicate(timeout=20)
            codes.append(p.returncode)
        finally:
            if p.poll() is None:
                p.kill()
                p.communicate()
    assert codes == [2] * 20, codes
