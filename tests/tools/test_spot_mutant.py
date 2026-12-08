"""Contract tests of tools/spot-mutant.py.

Contract: register lot1-r6, section "Contract" (points 1-8), accepted deviations
of the "Triage" and "Control decision". One line mutated in a temporary copy of
the repo, its unit's suite run by `atelier-tests.py delta`, a verdict at the top
of stdout (KILLED exit 0, SURVIVED exit 1, NOTHING TO RUN / red control /
refusal exit 2, interruption 128+n). The original repo is never modified.

Rig: a throwaway repo under tmp_path, with its manifest, a copy of
atelier-tests.py under templates/ and the link .githooks/atelier-tests.py ->
../templates/...
(the relative link exercises the "links as links" copy). The suite is unittest
run by python3 (not uv). The repo carries a dirty state (staged then re-modified
change, unstaged change, untracked file) so that the invariant "no file, no git
status, no index" has something to lose.

Each run (`run`) itself checks, afterwards: original repo identical outside
<git-dir>/atelier/, TMPDIR (pointed into the rig) empty, HOME (the rig's, gitconfig
without identity and useConfigOnly) unchanged. The script receives a HOME and a
TMPDIR of the rig: it touches neither the home directory nor /tmp.

By default the rig's atelier-tests.py is the former French one (frozen in
tests/tools/data/atelier_tests_fr_e90a56c.py.txt, the last French template): a project that has
not refreshed its copy still prints the French output, and the verdict reader must
read both forms (register lot 1a-1, D4). The English template (lot 1a-2) is run end
to end by the "English atelier-tests.py" section, and the "D4" section pins the
argument spellings with a stub.
"""

import json
import os
import re
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "spot-mutant.py"
TEMPLATE = ROOT / "templates" / "atelier-tests.py"
# Last French template (commit e90a56c, before lot 1a-2 translated it), frozen as
# test data: reading it from git history would break on a shallow clone (CI).
FRENCH_TEMPLATE = (Path(__file__).parent / "data" / "atelier_tests_fr_e90a56c.py.txt").read_text()
ENGLISH_TEMPLATE = TEMPLATE.read_text()
RUNNERS = {"french": FRENCH_TEMPLATE, "english": ENGLISH_TEMPLATE}

UNITTEST = "python3 -m unittest discover -s tests -t ."
IGNORE = ["*.md", "docs/", ".claude/", ".githooks/", "templates/", ".gitignore"]

CALC = """\
def add(a, b):
    return a + b


def sub(a, b):
    return a - b
"""
# Uncommitted addition: line 10 exists only on disk.
CALC_DIRTY = (
    CALC
    + """

def mul(a, b):
    return a * b
"""
)

TEST_CALC = """\
import unittest

from lib.calc import add, sub


class T(unittest.TestCase):
    def test_add(self):
        self.assertEqual(add(2, 3), 5)

    def test_add_zero(self):
        self.assertEqual(add(0, 4), 4)

    def test_sub(self):
        self.assertEqual(sub(5, 3), 2)
"""

# Untracked: the only one to call mul.
TEST_MUL = """\
import unittest

from lib.calc import mul


class M(unittest.TestCase):
    def test_mul(self):
        self.assertEqual(mul(2, 3), 6)
"""

# CRLF data, line 2 indented by 4 spaces, no final line ending.
DATA = b"alpha\r\n    beta\r\nend"
TEST_DATA = """\
import unittest
from pathlib import Path


class D(unittest.TestCase):
    def test_shape(self):
        data = Path("lib/data.txt").read_bytes()
        self.assertEqual(data.count(b"\\n"), 2)
        self.assertEqual(data.count(b"\\r\\n"), 2)
        self.assertFalse(data.endswith(b"\\n"))
        rows = data.split(b"\\r\\n")
        self.assertTrue(rows[1].startswith(b"    "))
        self.assertFalse(rows[1].startswith(b"     "))
        self.assertNotIn(b"forbidden", data)
"""


def flat_manifest(full=UNITTEST, delta=UNITTEST):
    return {
        "tests": {
            "complet": full,
            "delta": delta,
            "sortie": "unittest",
            "branche_principale": "main",
            "unites": {"lib/": "tests/", "tests/": "tests/"},
            "ignorer": IGNORE,
        }
    }


GEN = "python3 -c \"import sys; sys.exit('forbidden' in open('lib/calc.py').read())\""

SUITES_MANIFEST = {
    "tests": {
        "suites": {
            "py": {
                "complet": UNITTEST,
                "delta": UNITTEST,
                "sortie": "unittest",
                "unites": {"lib/": "tests/", "tests/": "tests/"},
            },
            "gen": {
                "complet": GEN,
                "delta": GEN,
                "sortie": "generique",
                "unites": {"lib/": "lib/"},
            },
        },
        "branche_principale": "main",
        "ignorer": IGNORE,
    }
}


def _git(d, *args):
    r = subprocess.run(["git", *args], cwd=d, capture_output=True, text=True, check=False)
    assert r.returncode == 0, f"git {args}: {r.stderr}"
    return r.stdout


def _write(d, files):
    for path, content in files.items():
        p = Path(d) / path
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content)


# ------------------------------------------------------------ invariant


def fingerprint(d):
    """Observable state of the original repo: every file (bytes) or link
    (target), .git included except <git-dir>/atelier/ (log tolerated) and the
    raw index (git refreshes it by itself: it is compared by its content,
    `ls-files --stage`), plus git status and the staged diff."""
    status = _git(d, "status", "--porcelain=v1", "-uall")
    files = {}
    for root, dirs, names in os.walk(d):
        rel = os.path.relpath(root, d)
        if rel == os.path.join(".git", "atelier"):
            dirs[:] = []
            continue
        for n in list(dirs):
            p = os.path.join(root, n)
            if os.path.islink(p):
                files[os.path.relpath(p, d)] = ("link", os.readlink(p))
                dirs.remove(n)
        for n in names:
            p = os.path.join(root, n)
            r = os.path.relpath(p, d)
            if r == os.path.join(".git", "index"):
                continue
            if os.path.islink(p):
                files[r] = ("link", os.readlink(p))
            else:
                files[r] = Path(p).read_bytes()
    return {
        "status": status,
        "index": _git(d, "ls-files", "--stage"),
        "cached": _git(d, "diff", "--cached"),
        "files": files,
    }


def content_of(d):
    return {
        os.path.relpath(os.path.join(r, n), d): Path(r, n).read_bytes()
        for r, _, ns in os.walk(d)
        for n in ns
    }


def alive(pid):
    """A zombie is no longer a running process."""
    try:
        state = Path(f"/proc/{pid}/stat").read_text()
    except (FileNotFoundError, ProcessLookupError):
        return False
    return state.rsplit(")", 1)[1].split()[0] != "Z"


def wait_for(condition, limit):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


class Rig:
    def __init__(self, base, manifest, extra_files=None, dirty=True, runner="french"):
        self.base = base
        self.repo = base / "repo"
        self.tmp = base / "tmpdir"
        self.home = base / "home"
        self.tmp.mkdir()
        self.home.mkdir()
        # Without identity and useConfigOnly: a commit of the copy that read
        # the user's identity would fail; and it must write nothing there.
        (self.home / ".gitconfig").write_text("[user]\n\tuseConfigOnly = true\n")
        d = self.repo
        d.mkdir()
        _git(d, "init", "-q", "-b", "main")
        files = {
            ".claude/project.json": json.dumps(manifest),
            "templates/atelier-tests.py": RUNNERS[runner],
            "lib/__init__.py": "",
            "lib/calc.py": CALC,
            "lib/data.txt": DATA,
            "lib/latin.py": b"x = '\xe9t\xe9'\n",
            "tests/__init__.py": "",
            "tests/test_calc.py": TEST_CALC,
            "tests/test_data.py": TEST_DATA,
            "docs/a.txt": "a note\n",
            "README.md": "v1\n",
            ".gitignore": "secret.py\n__pycache__/\n",
            "lib/secret.py": "x = 1\n",
        }
        files.update(extra_files or {})
        _write(d, files)
        (d / ".githooks").mkdir()
        os.symlink("../templates/atelier-tests.py", d / ".githooks" / "atelier-tests.py")
        os.symlink("calc.py", d / "lib" / "link.py")
        _git(d, "add", "-A")
        _git(d, "commit", "-q", "-m", "initial")
        if dirty:
            (d / "README.md").write_text("v2\n")
            _git(d, "add", "README.md")
            (d / "README.md").write_text("v3\n")
            (d / "lib" / "calc.py").write_text(CALC_DIRTY)
            (d / "tests" / "test_mul.py").write_text(TEST_MUL)
        self.ref = fingerprint(d)
        self.ref_home = content_of(self.home)

    def env(self, **extra):
        e = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("GIT_")
            # An inherited PYTHONDONTWRITEBYTECODE would void the bytecode test.
            and k not in ("CI", "EMAIL", "ATELIER_PORTE_EN_COURS", "PYTHONDONTWRITEBYTECODE")
        }
        e.update(
            HOME=str(self.home), TMPDIR=str(self.tmp), XDG_CONFIG_HOME=str(self.home / ".config")
        )
        e.update(extra)
        return e

    def check_invariants(self):
        assert fingerprint(self.repo) == self.ref, "the original repo was modified"
        assert os.listdir(self.tmp) == [], f"leftovers in TMPDIR: {os.listdir(self.tmp)}"
        assert content_of(self.home) == self.ref_home, "HOME modified"

    def run(self, *args, cwd=None, env=None, timeout=60):
        r = subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=cwd or self.repo,
            env=env or self.env(),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        self.check_invariants()
        return r

    def popen(self, *args):
        # Own session: the rig can kill whatever remains if an assertion falls
        # before the end.
        return subprocess.Popen(
            [sys.executable, str(SCRIPT), *args],
            cwd=self.repo,
            env=self.env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )


@pytest.fixture
def rig(tmp_path):
    def _rig(manifest=None, files=None, dirty=True, runner="french"):
        return Rig(tmp_path, manifest or flat_manifest(), files, dirty, runner)

    return _rig


def head(r):
    lines = r.stdout.splitlines()
    return lines[0] if lines else ""


RE_KILLED = re.compile(r"^KILLED by (\d+) test\(s\): (.+)$")


def killing_tests(r):
    m = RE_KILLED.match(head(r))
    assert m, f"expected head 'KILLED by N test(s): ...', got {r.stdout!r} / {r.stderr!r}"
    names = [n.strip() for n in m.group(2).split(",")]
    assert int(m.group(1)) == len(names)
    return {n.rsplit(".", 1)[-1] for n in names}


def neither_killed_nor_survived(r):
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert not head(r).startswith(("KILLED", "SURVIVED")), r.stdout


# ------------------------------------------------------------ [F2] non-object manifest


@pytest.mark.parametrize("text", ["[]", "null", "3", '"x"'])
def test_non_object_manifest_no_verdict_no_traceback(tmp_path, text):
    # Check required by the contract: neither green nor a traceback. Outside the
    # `rig` fixture, which replaces a false value by the default manifest.
    m = Rig(tmp_path, json.loads(text))
    r = m.run("lib/calc.py:2", "return a * b * 1")
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert "Traceback" not in r.stdout + r.stderr
    assert not head(r).startswith(("KILLED", "SURVIVED")), r.stdout
    # [R7] the refusal is spoken: one line with its reason, not a mute code.
    refusal = r.stderr.strip().splitlines()
    assert len(refusal) == 1, r.stderr
    assert refusal[0].removeprefix("spot-mutant: ").strip() not in ("", refusal[0]), r.stderr


# ------------------------------------------------------------ verdicts


def test_killed_by_two_named_tests(rig):
    m = rig()
    r = m.run("lib/calc.py:2", "return a * b * 1")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add", "test_add_zero"}


def test_killed_by_a_single_test(rig):
    m = rig()
    r = m.run("lib/calc.py:2", "return 5")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add_zero"}


def test_survived_exit_1_states_the_selection_and_logs_outside_stdout(rig):
    m = rig()
    r = m.run("lib/calc.py:2", "return b + a")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert head(r).startswith("SURVIVED")
    # The selection run: the tests/ unit of the file lib/calc.py.
    assert "tests/" in r.stdout
    # Log: one per run, under the original git-dir, cited, with the raw
    # output; stdout without raw output.
    log = cited_log(m, r)
    assert "Ran " in log.read_text()
    assert "Ran " not in r.stdout


def cited_log(m, r):
    """The log cited in the output: <git-dir>/atelier/spot-mutant.<pid>.log."""
    cited = re.findall(r"(\S*spot-mutant\.\d+\.log)", r.stdout + r.stderr)
    assert cited, f"log not cited: {r.stdout!r} / {r.stderr!r}"
    log = Path(cited[-1])
    if not log.is_absolute():
        log = m.repo / log
    assert log.parent.resolve() == (m.repo / ".git" / "atelier").resolve(), log
    assert log.is_file(), log
    return log


def test_two_runs_two_logs(rig):
    """R3: two runs (concurrent in the background, the normal case) do not
    overwrite each other; each log carries its own pass."""
    m = rig()
    r1 = m.run("lib/calc.py:2", "return a * b * 1")
    r2 = m.run("lib/calc.py:2", "return a * b * 2")
    assert (r1.returncode, r2.returncode) == (0, 0), (r1.stdout, r2.stdout)
    j1, j2 = cited_log(m, r1), cited_log(m, r2)
    assert j1 != j2
    t1, t2 = j1.read_text(), j2.read_text()
    assert "a * b * 1" in t1 and "a * b * 2" not in t1
    assert "a * b * 2" in t2 and "a * b * 1" not in t2
    for t in (t1, t2):
        assert "==== control" in t and "==== mutant" in t and "Ran " in t


def test_the_copy_carries_the_state_of_the_disk(rig):
    """Line 10 (mul) exists only in the uncommitted change, and only the
    untracked test tests/test_mul.py calls it."""
    m = rig()
    r = m.run("lib/calc.py:10", "return a + b + 0")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_mul"}


def test_same_size_mutant_is_not_masked_by_bytecode(rig):
    """Register finding #1. `__pycache__/` is ignored by git (the case of almost
    every Python project): the .pyc written by the control stays in the copy. A
    same-size mutant written in the same second has the same cache key (mtime in
    seconds + size): Python replays the control's bytecode and the mutant
    "survives" wrongly. The collision depends on the second the write falls in:
    several tries. On correct code the test is green for sure; on the defect it
    goes red with high probability (not for sure)."""
    m = rig()
    for replacement in ["return a * b", "return a - b", "return a % b"] * 2:
        r = m.run("lib/calc.py:2", replacement)
        assert r.returncode == 0, (replacement, r.stdout, r.stderr)
        assert killing_tests(r) == {"test_add", "test_add_zero"}


TEST_COMPILE = """\
import importlib.util
import py_compile
import unittest


class C(unittest.TestCase):
    def test_compile(self):
        # A .pyc that never checks its source: replayed as long as it exists.
        source = "lib/calc.py"
        py_compile.compile(
            source,
            cfile=importlib.util.cache_from_source(source),
            invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
            doraise=True,
        )
"""


def test_bytecode_written_by_the_control_suite_does_not_mask_the_mutant(rig):
    """Finding 1, "purge" defence isolated and deterministic: the suite itself
    writes a .pyc (py_compile, which PYTHONDONTWRITEBYTECODE does not stop) in a
    __pycache__ ignored by git, in unchecked-hash mode (never compared to the
    source). If the copy keeps it until the mutant, Python replays it for sure
    and the mutant "survives"."""
    m = rig(files={"tests/test_compile.py": TEST_COMPILE})
    r = m.run("lib/calc.py:2", "return a * b")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add", "test_add_zero"}


TEST_TRAP = """\
import os
import unittest


class P(unittest.TestCase):
    def test_trap(self):
        # A __pycache__ in a folder the suite leaves read-only: it can no
        # longer be removed from its parent.
        os.makedirs("lib/sub/__pycache__", exist_ok=True)
        open("lib/sub/__pycache__/x.pyc", "wb").close()
        os.chmod("lib/sub", 0o555)
"""


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores permissions")
def test_unremovable_pycache_exit_2(rig):
    """S5: a __pycache__ the copy cannot purge before the mutant would leave a
    stale .pyc: neither KILLED nor SURVIVED, exit 2, and say so. The copy is
    cleaned all the same (checked by `run`)."""
    m = rig(files={"tests/test_trap.py": TEST_TRAP})
    r = m.run("lib/calc.py:2", "return a * b * 1")
    neither_killed_nor_survived(r)
    assert "__pycache__" in r.stdout + r.stderr, (r.stdout, r.stderr)


def test_replacement_starting_with_a_dash(rig):
    m = rig()
    r = m.run("lib/calc.py:2", "-a + b")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add", "test_add_zero"}


TEST_RED = """\
import unittest


class R(unittest.TestCase):
    def test_already_red(self):
        self.fail("pre-existing red")
"""


def test_red_control_exit_2_without_verdict(rig):
    m = rig(files={"tests/test_red.py": TEST_RED})
    r = m.run("lib/calc.py:2", "return b + a")
    neither_killed_nor_survived(r)
    assert re.search(r"CONTROL RED", r.stdout + r.stderr), r.stdout + r.stderr


def test_no_control_skips_the_control_and_says_so(rig):
    """Without the control, the pre-existing red is no longer filtered: the
    (equivalent) mutant is reported KILLED by the already red test. It is the
    caller's choice, and the output must say the control was skipped."""
    m = rig(files={"tests/test_red.py": TEST_RED})
    r = m.run("lib/calc.py:2", "return b + a", "--no-control", "--timeout", "30")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_already_red"}
    assert "control skipped (--no-control)" in r.stdout, r.stdout
    # A4: without the control, the selections are not compared — the output says so.
    assert "selections of control and mutant are not compared" in r.stdout, r.stdout


def test_nothing_to_run_exit_2(rig):
    m = rig()
    r = m.run("docs/a.txt:1", "another note")
    neither_killed_nor_survived(r)
    assert head(r).startswith("NOTHING TO RUN"), r.stdout + r.stderr


# ------------------------------------------------------------ refusals


@pytest.mark.parametrize(
    "args",
    [
        pytest.param([], id="no-argument"),
        pytest.param(["lib/calc.py:0", "x = 1"], id="line-0"),
        pytest.param(["lib/calc.py:-1", "x = 1"], id="negative-line"),
        pytest.param(["lib/calc.py:abc", "x = 1"], id="non-numeric-line"),
        pytest.param(["lib/calc.py", "x = 1"], id="no-line"),
        # CALC_DIRTY: 10 lines, ending with \n; the 11th does not exist.
        pytest.param(["lib/calc.py:11", "x = 1"], id="line-after-the-last"),
        pytest.param(["lib/calc.py:2", "    return a + b"], id="null-mutant"),
        pytest.param(["lib/calc.py:2", "return a + b"], id="null-mutant-by-indentation"),
        pytest.param(["lib/absent.py:1", "x = 1"], id="missing-file"),
        pytest.param(["../elsewhere.py:1", "x = 2"], id="outside-repo"),
        pytest.param(["lib/link.py:2", "return 0"], id="symbolic-link"),
        pytest.param(["lib/latin.py:1", "x = 1"], id="non-utf8"),
        pytest.param(["lib/secret.py:1", "x = 2"], id="git-ignored"),
        pytest.param(["lib/calc.py:2", "return 0", "--timeout", "0"], id="zero-timeout"),
        pytest.param(["lib/calc.py:2", "return 0", "--timeout"], id="timeout-without-value"),
    ],
)
def test_refusal_exit_2(rig, args):
    m = rig()
    (m.base / "elsewhere.py").write_text("x = 1\n")
    r = m.run(*args)
    neither_killed_nor_survived(r)
    assert (m.base / "elsewhere.py").read_text() == "x = 1\n"


def test_outside_a_git_repo(rig):
    m = rig()
    outside = m.base / "outside"
    outside.mkdir()
    (outside / "f.py").write_text("x = 1\n")
    r = m.run("f.py:1", "x = 2", cwd=outside, env=m.env(LC_ALL="C", LANGUAGE="C"))
    neither_killed_nor_survived(r)
    assert (outside / "f.py").read_text() == "x = 1\n"
    # S4: git's message comes up (otherwise a safe.directory or a broken git
    # would pass for "not in a repository").
    assert "not a git repository" in r.stderr, r.stderr


def test_git_not_found_exit_2_and_says_so(rig):
    """S4: PATH without git (the script is launched by its absolute path)."""
    m = rig()
    empty = m.base / "empty-path"
    empty.mkdir()
    r = m.run("lib/calc.py:2", "return a * b * 1", env=m.env(PATH=str(empty)))
    neither_killed_nor_survived(r)
    assert re.search(r"\bgit not found", r.stderr), r.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores permissions")
def test_read_only_target_file_internal_error_exit_2(rig):
    """S1: the copy keeps mode 0444 (copy2); writing the mutant fails. It is
    not a SURVIVED (exit 1): exit 2, internal error stated."""
    m = rig()
    target = m.repo / "lib" / "calc.py"
    os.chmod(target, 0o444)
    m.ref = fingerprint(m.repo)
    try:
        r = m.run("lib/calc.py:2", "return a * b * 1")
        neither_killed_nor_survived(r)
        assert "internal error" in r.stderr, (r.stdout, r.stderr)
        assert stat.S_IMODE(os.stat(target).st_mode) == 0o444
    finally:
        os.chmod(target, 0o644)


def test_repo_without_atelier_tests(rig):
    m = rig()
    os.unlink(m.repo / ".githooks" / "atelier-tests.py")
    m.ref = fingerprint(m.repo)
    r = m.run("lib/calc.py:2", "return a * b * 1")
    neither_killed_nor_survived(r)


# ------------------------------------------------------------ absent verdict


def manifest_mutable_runner():
    """templates/ tied to tests/: mutating atelier-tests.py itself runs the tests/
    suite through this mutated runner (.githooks/atelier-tests.py points to it)."""
    m = flat_manifest()
    m["tests"]["ignorer"] = [i for i in IGNORE if i != "templates/"]
    m["tests"]["unites"]["templates/"] = "tests/"
    return m


@pytest.mark.parametrize(
    "replacement, code",
    [
        # R1: atelier-tests no longer imports, exit 1 without verdict.
        pytest.param("def x(", 1, id="runner-syntaxerror"),
        # Code < 0: the runner dies of a signal.
        pytest.param("import os, signal; os.kill(os.getpid(), signal.SIGKILL)", -9, id="signal"),
    ],
)
def test_runner_without_verdict_is_never_killed(rig, replacement, code):
    """A3 (orchestrator's decision on deviation A2): mutating the runner never
    produces a false KILLED or SURVIVED. The verdict is rendered by an unmutated
    runner: the mutant (runner that no longer imports, or that kills itself —
    `code` is what it would have returned) therefore passes green, the rig's
    suite not reading templates/. Negative control green -> exit 2; without the
    negative control, SURVIVED rightly (no test reads the runner), and never
    "returned no verdict (code N)"."""
    m = rig(manifest=manifest_mutable_runner())
    r = m.run("templates/atelier-tests.py:1", replacement, "--timeout", "30")
    neither_killed_nor_survived(r)
    assert head(r).startswith("ERROR — negative control green"), (r.stdout, r.stderr)
    assert f"returned no verdict (code {code})" not in r.stdout
    r = m.run(
        "templates/atelier-tests.py:1", replacement, "--timeout", "30", "--no-negative-control"
    )
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert head(r) == "SURVIVED", r.stdout


TEST_SKIPPED = """\
import unittest


class S(unittest.TestCase):
    @unittest.skip("skipped")
    def test_skipped(self):
        pass
"""


@pytest.mark.parametrize("no_control", [False, True], ids=["control", "no-control"])
def test_zero_passed_tests_is_not_a_survived(rig, no_control):
    """R6: PASS with 0 passed (the filter keeps only a skipped test): nothing
    was tried. At the control as at the mutant: exit 2, neither SURVIVED nor KILLED."""
    m = rig(files={"tests/test_skipped.py": TEST_SKIPPED})
    options = ["--no-control", "--timeout", "30"] if no_control else []
    r = m.run("lib/calc.py:2", "return a * b * 1", *options, "--", "-k", "test_skipped")
    neither_killed_nor_survived(r)
    assert "no test ran" in head(r), r.stdout


@pytest.mark.parametrize("no_control", [False, True], ids=["control", "no-control"])
def test_filter_that_keeps_no_test_exit_2(rig, no_control):
    """R6: filter with no test kept. unittest >= 3.12 then exits 5
    ("NO TESTS RAN"), which atelier-tests reports FAIL at 0 failures: it is
    not a killed mutant. exit 2, neither SURVIVED nor KILLED."""
    m = rig()
    options = ["--no-control", "--timeout", "30"] if no_control else []
    r = m.run("lib/calc.py:2", "return a * b * 1", *options, "--", "-k", "none_matches")
    neither_killed_nor_survived(r)


# ------------------------------------------------------------ mutation


@pytest.mark.parametrize(
    "line, replacement, expected",
    [
        # Without leading blank: the original indentation (4 spaces) stays, CRLF stays.
        pytest.param(2, "gamma", 1, id="indentation-kept"),
        # Leading blank: the replacement carries its own indentation.
        pytest.param(2, "  gamma", 0, id="replacement-indentation"),
        pytest.param(1, "alpha2", 1, id="crlf-kept"),
        # Last line without line ending: none appears.
        pytest.param(3, "end2", 1, id="no-line-ending-added"),
        # The mutation is indeed applied to this file.
        pytest.param(2, "forbidden", 0, id="mutation-applied"),
    ],
)
def test_shape_of_the_mutated_line(rig, line, replacement, expected):
    m = rig()
    r = m.run(f"lib/data.txt:{line}", replacement)
    assert r.returncode == expected, (r.stdout, r.stderr)
    if expected == 0:
        assert killing_tests(r) == {"test_shape"}
    else:
        assert head(r).startswith("SURVIVED")


def test_indentation_kept_on_code(rig):
    """Without the kept indentation, `return b + a` in column 0 would no longer
    import and the (equivalent) mutant would be KILLED."""
    m = rig()
    r = m.run("lib/calc.py:2", "return b + a")
    assert r.returncode == 1, (r.stdout, r.stderr)


# ------------------------------------------------------------ selection


def test_filter_passed_to_the_command(rig):
    m = rig()
    r = m.run("lib/calc.py:2", "return a * b * 1", "--", "-k", "test_sub")
    assert r.returncode == 1, (r.stdout, r.stderr)
    r = m.run("lib/calc.py:2", "return a * b * 1", "--", "-k", "test_add_zero")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add_zero"}


TEST_TRACE = """\
import unittest
from pathlib import Path


class Tr(unittest.TestCase):
    def test_trace(self):
        Path("trace.txt").write_text("written by the suite")
"""


def test_what_the_control_suite_writes_does_not_escalate_the_mutant(rig):
    """The control's suite writes trace.txt at the root, tied to no unit. If it
    stayed in the copy at the mutant's pass, the delta would escalate to full —
    here an always-red command — and the equivalent mutant would be a false
    KILLED."""
    red = "python3 -c \"import sys; print('FULL'); sys.exit(3)\""
    m = rig(
        manifest=flat_manifest(full=red),
        files={"tests/test_trace.py": TEST_TRACE},
    )
    r = m.run("lib/calc.py:2", "return b + a")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert head(r).startswith("SURVIVED")


def _section(log, name):
    """The lines of the atelier-tests output of the pass `name` in the log."""
    text = log.read_text()
    start = text.index(f"==== {name}")
    end = text.find("\n==== ", start + 1)
    return text[start : end if end != -1 else len(text)].splitlines()


def _selection(lines):
    """What the delta chose: label of the TESTS lines (without the verdict)
    and `selection:` lines (the French `selection :` is read as well)."""
    tests = [re.split(r" ?: ", l, maxsplit=1)[0] for l in lines if l.startswith("TESTS ")]
    selections = [l.strip() for l in lines if re.match(r"\s*selection ?:", l)]
    return tests, selections


@pytest.mark.parametrize("manifest", [flat_manifest(), SUITES_MANIFEST], ids=["flat", "suites"])
def test_control_and_mutant_run_the_same_selection(rig, manifest):
    """Contract 5: the suite run at the control is the one run at the mutant.
    Read in the log, where atelier-tests says what it ran at each pass."""
    m = rig(manifest=manifest)
    r = m.run("lib/calc.py:2", "return a * b * 1")
    assert r.returncode == 0, (r.stdout, r.stderr)
    log = cited_log(m, r)
    control = _selection(_section(log, "control"))
    mutant = _selection(_section(log, "mutant"))
    assert control[0], f"the control ran nothing: {control}"
    assert control == mutant


def test_suites_chosen_suite(rig):
    m = rig(manifest=SUITES_MANIFEST)
    r = m.run("lib/calc.py:2", "return a * b * 1", "--suite", "py")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add", "test_add_zero"}
    # The gen suite only reads the word forbidden: it lets a * b through, and
    # also the unreadable content of the negative control (deviation A2): exit 2
    # by default, SURVIVED only if the user skips the negative control, and says so.
    r = m.run("lib/calc.py:2", "return a * b * 1", "--suite", "gen")
    neither_killed_nor_survived(r)
    assert head(r).startswith("ERROR — negative control green"), r.stdout
    r = m.run("lib/calc.py:2", "return a * b * 1", "--suite", "gen", "--no-negative-control")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert head(r) == "SURVIVED", r.stdout
    assert "gen" in r.stdout
    assert "negative control skipped" in r.stdout, r.stdout
    assert "SURVIVED unconfirmed" in r.stdout, r.stdout


def test_suites_all_without_option(rig):
    m = rig(manifest=SUITES_MANIFEST)
    r = m.run("lib/calc.py:2", "return a * b * 1")
    assert r.returncode == 0, (r.stdout, r.stderr)
    # py kills the mutant, gen lets it through: both ran.
    assert killing_tests(r) == {"test_add", "test_add_zero"}
    assert re.search(r"^\s*TESTS delta \[py\] ?: FAIL", r.stdout, re.MULTILINE), r.stdout
    assert re.search(r"^\s*TESTS delta \[gen\] ?: PASS", r.stdout, re.MULTILINE), r.stdout


def test_generic_suite_red_without_named_test(rig):
    m = rig(manifest=SUITES_MANIFEST)
    r = m.run("lib/calc.py:2", "return a + b  # forbidden", "--suite", "gen")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert head(r) == "KILLED (red without a named test: see the log)", r.stdout


def test_unknown_suite_without_control_is_not_a_kill(rig):
    """Manifest error (atelier-tests exits 2): not a red of the mutant."""
    m = rig(manifest=SUITES_MANIFEST)
    r = m.run(
        "lib/calc.py:2", "return a * b * 1", "--suite", "nowhere", "--no-control", "--timeout", "30"
    )
    neither_killed_nor_survived(r)


@pytest.mark.parametrize("subdir, target", [("lib", "calc.py:2"), ("tests", "../lib/calc.py:2")])
def test_run_from_a_subfolder(rig, subdir, target):
    m = rig()
    r = m.run(target, "return a * b * 1", cwd=m.repo / subdir)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add", "test_add_zero"}


def test_git_dir_and_git_index_file_inherited_from_a_hook(rig):
    """Launched from a git hook, the script inherits GIT_DIR / GIT_INDEX_FILE
    that point to the origin: the copy's git commands must not follow them
    (the invariant is checked by `run`)."""
    m = rig()
    env = m.env(
        GIT_DIR=str(m.repo / ".git"),
        GIT_INDEX_FILE=str(m.repo / ".git" / "index"),
        GIT_WORK_TREE=str(m.repo),
    )
    r = m.run("lib/calc.py:2", "return a * b * 1", env=env)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add", "test_add_zero"}


# ------------------------------------------------------------ timeout and interruption


def sleeping_mutant(pidfile):
    return (
        f"__import__('pathlib').Path({str(pidfile)!r}).write_text(str(__import__('os').getpid()));"
        " __import__('time').sleep(60)"
    )


def test_timeout_exceeded_kills_and_leaves_no_process(rig):
    m = rig()
    pidfile = m.base / "pid"
    start = time.monotonic()
    r = m.run("lib/calc.py:2", sleeping_mutant(pidfile), "--timeout", "4")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert re.match(r"^KILLED \(timeout exceeded", head(r)), r.stdout
    assert time.monotonic() - start < 40
    pid = int(pidfile.read_text())
    assert wait_for(lambda: not alive(pid), 5), f"the test {pid} outlives the timeout"


TEST_SLOW = """\
import os
import time
import unittest
from pathlib import Path


class L(unittest.TestCase):
    def test_slow(self):
        Path({pid!r}).write_text(str(os.getpid()))
        time.sleep(60)
"""


def test_control_timed_out_exit_2_without_process(rig, tmp_path):
    pidfile = tmp_path / "pid"
    m = rig(files={"tests/test_slow.py": TEST_SLOW.format(pid=str(pidfile))})
    r = m.run("lib/calc.py:2", "return a * b * 1", "--timeout", "2")
    neither_killed_nor_survived(r)
    assert re.search(r"CONTROL TIMED OUT", r.stdout + r.stderr), r.stdout + r.stderr
    pid = int(pidfile.read_text())
    assert wait_for(lambda: not alive(pid), 5), f"the test {pid} outlives the control's timeout"


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT], ids=["SIGTERM", "SIGINT"])
def test_interruption_cleans_everything(rig, sig):
    m = rig()
    pidfile = m.base / "pid"
    p = m.popen("lib/calc.py:2", sleeping_mutant(pidfile), "--timeout", "50")
    try:
        assert wait_for(pidfile.exists, 30), "the mutant never started"
        assert wait_for(lambda: pidfile.read_text().strip() != "", 2)
        pid = int(pidfile.read_text())
        os.kill(p.pid, sig)
        p.wait(timeout=20)
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
        p.stdout.close()
        p.stderr.close()
    assert p.returncode == 128 + sig, p.returncode
    assert wait_for(lambda: not alive(pid), 5), f"the test {pid} outlives the interruption"
    m.check_invariants()


# ------------------------------------------------------------ adversarial pass 1 (A1-A6)
# Register lot1-r6, "Adversarial pass 1" and "Decisions — correction lot 2".
# Reviewer repros carried over as tests; each run also checks the invariant and
# the cleanup (`Rig.run`).


def _origin_intact(*files):
    return {f: f.read_bytes() for f in files}


@pytest.mark.parametrize("form", ["relative", "absolute"])
def test_a1_tracked_dir_replaced_by_a_link_refusal_without_writing(tmp_path, form):
    """A1 (C0): a tracked directory replaced on disk by a link. Relative
    (`vendor -> ../../../lib`) with TMPDIR inside the repo, it leads, from the
    copy, into <origin>/lib; absolute, it leads there directly. Expected: refusal
    exit 2 before any write, origin and outside intact, TMPDIR empty."""
    base = tmp_path / "a" / "b" / "c"
    base.mkdir(parents=True)
    m = Rig(
        base,
        flat_manifest(),
        {".gitignore": "secret.py\n__pycache__/\n.tmp/\n", "vendor/calc.py": "# VENDOR\n"},
    )
    d = m.repo
    outside = tmp_path / "a" / "lib" / "calc.py"
    outside.parent.mkdir()
    outside.write_text("# OUTSIDE\n")
    for f in (d / "vendor").iterdir():
        f.unlink()
    (d / "vendor").rmdir()
    if form == "relative":
        # From the origin: tmp_path/a/lib; from the copy
        # (<d>/.tmp/spot-mutant-X/repo/vendor): <d>/lib.
        os.symlink("../../../lib", d / "vendor")
    else:
        os.symlink(str(d / "lib"), d / "vendor")
    m.tmp = d / ".tmp"
    m.tmp.mkdir()
    m.ref = fingerprint(d)
    witnesses = _origin_intact(outside, d / "lib" / "calc.py")
    r = m.run("lib/calc.py:2", "return a * b", "--timeout", "30")
    neither_killed_nor_survived(r)
    assert "vendor" in r.stderr and "symbolic link" in r.stderr, r.stderr
    assert _origin_intact(*witnesses) == witnesses


def _src_rig(rig, delta=UNITTEST):
    """src/ layout: the suite imports `lib` only through PYTHONPATH."""
    m = rig(
        manifest={
            "tests": dict(
                flat_manifest(delta=delta)["tests"],
                unites={"src/": "tests/", "tests/": "tests/"},
            )
        },
        dirty=False,
    )
    d = m.repo
    (d / "src").mkdir()
    _git(d, "mv", "lib", "src/lib")
    _git(d, "rm", "-q", "tests/test_data.py")
    _git(d, "commit", "-q", "-m", "src")
    m.ref = fingerprint(d)
    return m


def _code_outside_origin(tmp_path):
    """A copy of the code outside the origin: a PYTHONPATH to it is not
    remappable, the copy's suite loads there a code the mutant does not touch."""
    ext = tmp_path / "ext" / "lib"
    ext.mkdir(parents=True)
    (ext / "__init__.py").write_text("")
    (ext / "calc.py").write_text(CALC)
    return str(ext.parent)


MUTANT_SRC = ("src/lib/calc.py:2", "return a - b", "--timeout", "30")


def test_a2_absolute_pythonpath_to_the_origin_is_remapped_the_mutant_is_killed(rig):
    """A2/B1a: absolute PYTHONPATH to <origin>/src (direnv). Remapped to the
    copy, the suite loads the mutated code: test_add kills the mutant. Before
    the remapping: false SURVIVED or exit 2."""
    m = _src_rig(rig)
    r = m.run(*MUTANT_SRC, env=m.env(PYTHONPATH=str(m.repo / "src")))
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "test_add" in killing_tests(r)


def test_a2_pythonpath_outside_origin_negative_control_green_exit_2(rig, tmp_path):
    """A2: PYTHONPATH to a copy of the code outside the origin (not remappable) —
    the suite does not read the copy's file, the mutant (that test_add kills)
    passes green. Expected: never SURVIVED; exit 2 "negative control green"."""
    m = _src_rig(rig)
    r = m.run(*MUTANT_SRC, env=m.env(PYTHONPATH=_code_outside_origin(tmp_path)))
    neither_killed_nor_survived(r)
    assert head(r).startswith("ERROR — negative control green"), (r.stdout, r.stderr)


def test_b1b_red_negative_without_any_named_test_exit_2(rig, tmp_path):
    """B1b: a step that reads the copy without exercising it (compileall) makes
    the negative go red before the tests, while the tests load code outside the
    copy and let the mutant through. Red without a named test: exit 2, never a
    "confirmed" SURVIVED."""
    m = _src_rig(rig, delta="python3 -m compileall -q src/lib/calc.py && " + UNITTEST)
    r = m.run(*MUTANT_SRC, env=m.env(PYTHONPATH=_code_outside_origin(tmp_path)))
    neither_killed_nor_survived(r)
    assert head(r).startswith("ERROR — negative control red without a named test"), (
        r.stdout,
        r.stderr,
    )


def test_b1b_same_rig_without_pythonpath_outside_origin_the_mutant_is_killed(rig):
    """Counter-test of B1b: the same command, but the tests load the copy —
    KILLED by test_add (no excessive refusal)."""
    m = _src_rig(rig, delta="python3 -m compileall -q src/lib/calc.py && " + UNITTEST)
    r = m.run(*MUTANT_SRC, env=m.env(PYTHONPATH=str(m.repo / "src")))
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "test_add" in killing_tests(r)


def test_a2_legitimate_survived_is_confirmed_by_the_negative_control(rig):
    """A2: an equivalent mutant survives; the negative control goes red and the
    output says so ("negative control: red")."""
    m = rig()
    r = m.run("lib/calc.py:2", "return b + a", "--timeout", "30")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert head(r) == "SURVIVED", r.stdout
    assert re.search(r"^\s*negative control: red", r.stdout, re.MULTILINE), r.stdout


def test_b1c_survived_output_lists_the_tests_that_fell_at_the_negative(rig):
    """B1c: `negative control: red (N test(s): a, b)` — N equal to the number of
    names listed, these names being tests of the rig."""
    m = rig()
    r = m.run("lib/calc.py:2", "return b + a", "--timeout", "30")
    assert r.returncode == 1, (r.stdout, r.stderr)
    line = re.search(r"negative control: red \((\d+) test\(s\): ([^)]+)\)", r.stdout)
    assert line, r.stdout
    names = [n.strip() for n in line.group(2).split(",")]
    assert int(line.group(1)) == len(names) >= 1, r.stdout
    known = {"test_add", "test_add_zero", "test_sub", "test_shape", "test_mul", "test_calc"}
    assert {n.rsplit(".", 1)[-1] for n in names} <= known, names


TEST_RUNNER = """\
import json
import os
import subprocess
import sys
import tempfile
import unittest

RUNNER = os.path.join(os.path.dirname(__file__), "..", "templates", "atelier-tests.py")


class Run(unittest.TestCase):
    def test_red_suite_returns_1(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            os.makedirs(os.path.join(d, ".claude"))
            with open(os.path.join(d, ".claude", "project.json"), "w") as f:
                json.dump({"tests": {"complet": "false"}}, f)
            r = subprocess.run([sys.executable, RUNNER, "complet"], cwd=d, capture_output=True)
            self.assertEqual(r.returncode, 1)
"""


def _template_line(text, runner="french"):
    lines = RUNNERS[runner].splitlines()
    assert lines.count(text) == 1, text
    return lines.index(text) + 1


@pytest.mark.parametrize(
    "line, replacement",
    [
        # The final exit code returned as 0: FAIL printed, code 0.
        ("    return 1 if code != 0 else 0", "return 0"),
        # The reviewer's mirror: PASS printed despite the failure, code 0, neither FAIL nor ✗.
        ("        ).returncode", ").returncode * 0"),
    ],
    ids=["return-0", "returncode-0"],
)
@pytest.mark.parametrize("runner", list(RUNNERS))
def test_a3_mutated_runner_judged_by_an_intact_runner(rig, line, replacement, runner):
    """A3: the target is the runner (`.githooks/` -> templates/atelier-tests.py) and
    a test of the rig exercises it. The mutant makes the runner return 0 on a red
    suite: the test kills it. Judged by itself, it returned SURVIVED; expected:
    KILLED by this test, exit 0."""
    m = rig(
        manifest=manifest_mutable_runner(),
        files={"tests/test_runner.py": TEST_RUNNER},
        runner=runner,
    )
    target = f"templates/atelier-tests.py:{_template_line(line, runner)}"
    r = m.run(target, replacement, "--timeout", "30")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_red_suite_returns_1"}


TEST_ARTIFACT = """\
import subprocess
import unittest

from lib.calc import add


class T(unittest.TestCase):
    def test_add(self):
        self.assertEqual(add(2, 3), 5)

    def test_writes(self):
        {write}
"""

WRITES = {
    # Untracked, ignored in the origin by info/exclude alone; global status
    # .showUntrackedFiles=no hides it from `status --porcelain`.
    "showuntracked": "open('report.xml', 'w').write('x')",
    # Nested repo: `clean -fd` skips it.
    "nested-repo": (
        "subprocess.run(['git', 'init', '-q', 'bin'], check=True); open('bin/f', 'w').write('x')"
    ),
}

TEST_KNOWN_RED_OUTSIDE_UNIT = """\
import unittest


class R(unittest.TestCase):
    def test_known_red(self):
        self.fail("pre-existing red outside the unit")
"""


def _artifact_rig(rig, write):
    """Delta per unit, full on the whole repo with a pre-existing red outside
    the unit: an escalation to FULL at the mutant alone would make a false KILLED."""
    man = flat_manifest(
        full="python3 -m unittest discover -s . -t .",
        delta="python3 -m unittest discover -s {cibles} -t .",
    )
    return rig(
        manifest=man,
        files={
            "tests/test_calc.py": TEST_ARTIFACT.format(write=write),
            "others/__init__.py": "",
            "others/test_red.py": TEST_KNOWN_RED_OUTSIDE_UNIT,
        },
        dirty=False,
    )


@pytest.mark.parametrize("exclude", [True, False], ids=["exclude", "without-exclude"])
@pytest.mark.parametrize("artifact", sorted(WRITES))
def test_a4_control_artifact_does_not_make_a_false_kill(rig, artifact, exclude):
    """A4: the artifact left by the control's suite does not enter the mutant's
    selection. Equivalent mutant: SURVIVED exit 1, never KILLED by the red
    outside the unit. With `info/exclude` in the origin (the reviewer's repro),
    and without: the artifact is then ignored nowhere, and only the return to
    the control (`-unormal`, `clean -ffd`) removes it before the mutant's
    selection."""
    m = _artifact_rig(rig, WRITES[artifact])
    if exclude:
        (m.repo / ".git" / "info" / "exclude").write_text("report.xml\nbin/\n")
    if artifact == "showuntracked":
        with open(m.home / ".gitconfig", "a") as f:
            f.write("[status]\n\tshowUntrackedFiles = no\n")
        m.ref_home = content_of(m.home)
    m.ref = fingerprint(m.repo)
    r = m.run("lib/calc.py:2", "return b + a", "--timeout", "30")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert head(r) == "SURVIVED", r.stdout


def test_a4_artifact_that_the_return_to_control_does_not_undo_exit_2(rig):
    """A4, the comparison of selections: the control's suite commits a file tied
    to no unit; `reset --hard` does not undo it, the mutant's delta escalates to
    FULL (red outside the unit). Expected: exit 2 "different selections", never KILLED."""
    write = (
        "open('trace.txt', 'w').write('x'); "
        "subprocess.run(['git', 'add', 'trace.txt'], check=True); "
        "subprocess.run(['git', '-c', 'user.name=x', '-c', 'user.email=x@x', 'commit', '-q', "
        "'--no-verify', '-m', 'trace'], check=True)"
    )
    m = _artifact_rig(rig, write)
    r = m.run("lib/calc.py:2", "return b + a", "--timeout", "30")
    neither_killed_nor_survived(r)
    assert (
        head(r)
        == "ERROR — different selections between control and mutant: neither KILLED nor SURVIVED"
    ), (r.stdout, r.stderr)


TEST_CAFE = """\
import unittest

from lib.café import add


class Cafe(unittest.TestCase):
    def test_add_cafe(self):
        self.assertEqual(add(2, 3), 5)
"""


def test_a6_origin_quotepath_same_selection_as_the_gate(rig):
    """A6: `core.quotePath=false` in the repo's config, target with a non-ASCII
    name. The copy's selection is that of the origin's gate (not a FULL
    escalation on a quoted name)."""
    m = rig(dirty=False, files={"lib/café.py": CALC, "tests/test_cafe.py": TEST_CAFE})
    d = m.repo
    _git(d, "config", "core.quotePath", "false")
    (d / "lib" / "café.py").write_text(CALC + "\n# dirty\n")
    gate = subprocess.run(
        [sys.executable, ".githooks/atelier-tests.py", "delta", "--liste"],
        cwd=d,
        env=m.env(),
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    ).stdout

    # The reference ("depuis main@…" / "since main@…" / "depuis HEAD~1") differs by construction.
    def _sel(text):
        return [
            re.sub(r"(?:depuis|since) \S+", "since REF", l.strip())
            for l in text.splitlines()
            if l.strip().startswith("selection")
        ]

    gate_selection = _sel(gate)
    assert gate_selection, gate
    m.ref = fingerprint(d)
    r = m.run("lib/café.py:2", "return a * b", "--timeout", "30")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add_cafe"}
    selection = _sel(r.stdout)
    assert selection == gate_selection, (selection, gate)
    assert "COMPLET" not in r.stdout and "FULL" not in r.stdout, r.stdout


# ------------------------------------------------------------ B2: executed target

RUN_SCRIPT = "#!/bin/sh\npython3 -m unittest discover -s tests -t .\nrc=$?\nexit $rc\n"
PY_SCRIPT = "import sys\nsys.exit(0)\n"


def _b2_rig(rig, delta, files, exec_bit=None, runner="french"):
    m = rig(
        runner=runner,
        manifest={
            "tests": dict(
                flat_manifest(full=delta, delta=delta)["tests"],
                unites={"lib/": "tests/", "scripts/": "tests/", "tests/": "tests/"},
            )
        },
        files=files,
    )
    if exec_bit:
        os.chmod(m.repo / exec_bit, 0o755)
        m.ref = fingerprint(m.repo)
    return m


@pytest.mark.parametrize(
    "delta, target",
    [
        ("bash scripts/run.sh", "scripts/run.sh"),
        ("python3 scripts/x.py", "scripts/x.py"),
        ("uv run python scripts/x.py", "scripts/x.py"),
        ("true && python3 scripts/x.py", "scripts/x.py"),
        ("true ; ./scripts/run.sh", "scripts/run.sh"),
    ],
)
def test_b2_target_executed_by_the_suite_command_exit_2(rig, delta, target):
    """B2: the script the suite command executes itself renders the verdict
    (`bash scripts/run.sh` that ends with `exit $rc`): mutating it changes the
    judge. Neither KILLED nor SURVIVED; exit 2 that names the reason. Without
    shebang or executable bit: only the position in the command decides."""
    without_shebang = RUN_SCRIPT.split("\n", 1)[1]
    m = _b2_rig(rig, delta, {"scripts/run.sh": without_shebang, "scripts/x.py": PY_SCRIPT})
    new = "exit 0" if target.endswith(".sh") else "sys.exit(1)"
    line = 3 if target.endswith(".sh") else 2
    r = m.run(f"{target}:{line}", new, "--timeout", "30")
    neither_killed_nor_survived(r)
    assert "is executed by the suite command" in r.stderr, (r.stdout, r.stderr)


@pytest.mark.parametrize("mark", ["shebang", "bit"])
def test_b2_launchable_target_cited_in_the_command_exit_2(rig, mark):
    """B2(c): a target that carries a shebang or the executable bit and that the
    command cites (here as an argument of grep) is refused, even read as data."""
    content = "#!/bin/sh\nexit 0\n" if mark == "shebang" else "exit 0\n"
    delta = "grep -q exit scripts/run.sh && " + UNITTEST
    m = _b2_rig(
        rig,
        delta,
        {"scripts/run.sh": content},
        exec_bit="scripts/run.sh" if mark == "bit" else None,
    )
    r = m.run(
        "scripts/run.sh:2" if mark == "shebang" else "scripts/run.sh:1", "exit 1", "--timeout", "30"
    )
    neither_killed_nor_survived(r)
    assert "is executed by the suite command" in r.stderr, (r.stdout, r.stderr)


def test_b2_target_read_as_data_by_grep_is_not_refused(rig):
    """B2: the file that `grep` examines (no shebang, no executable bit, not in
    command position) gives a legitimate verdict — reading is not a refusal.
    The mutant that removes the pattern makes grep go red: no exit 2."""
    delta = "grep -q alpha scripts/rules.txt && " + UNITTEST
    m = _b2_rig(rig, delta, {"scripts/rules.txt": "alpha\nbeta\n"})
    r = m.run("scripts/rules.txt:1", "omega", "--timeout", "30")
    assert "is executed by the suite command" not in r.stderr, (r.stdout, r.stderr)
    assert r.returncode in (0, 1), (r.returncode, r.stdout, r.stderr)
    assert head(r).startswith(("KILLED", "SURVIVED")), (r.stdout, r.stderr)


def test_b2_command_that_shlex_cannot_split_exit_2(rig):
    """B2: a command whose quotes do not close cannot be read — safe side, we
    refuse (the target may hide in it)."""
    delta = UNITTEST + ' && echo "end'
    m = _b2_rig(rig, delta, {})
    r = m.run("lib/calc.py:2", "return a - b", "--timeout", "30")
    neither_killed_nor_survived(r)
    assert "is executed by the suite command" in r.stderr, (r.stdout, r.stderr)


# ------------------------------------------------------------ inconsistent counts

TEST_HALT = """\
import os
import unittest
from pathlib import Path


class Halt(unittest.TestCase):
    def test_halt(self):
        if "stop" in Path("lib/rule.txt").read_text():
            os._exit(0)  # the suite stops at 0 without summarising anything
"""

TEST_NO_DECLARED_FAILURE = """\
import unittest
from pathlib import Path


class Red(unittest.TestCase):
    def test_rule(self):
        self.assertNotIn("stop", Path("lib/rule.txt").read_text())
"""


def test_counts_pass_that_declares_failures_exit_2(rig):
    """Inconsistent counts: the command returns 0 (`; true`) while the suite's
    log counts a failure — `PASS — N reussis, 1 echec(s)`. Never SURVIVED with a
    failure displayed."""
    delta = UNITTEST + " ; true"
    m = _b2_rig(
        rig, delta, {"lib/rule.txt": "ok\n", "tests/test_rule.py": TEST_NO_DECLARED_FAILURE}
    )
    r = m.run("lib/rule.txt:1", "stop", "--timeout", "30")
    neither_killed_nor_survived(r)
    assert head(r).startswith("ERROR — inconsistent counts"), (r.stdout, r.stderr)
    assert "PASS that declares failures" in r.stdout, r.stdout


def test_counts_recognised_at_control_and_not_at_mutant_exit_2(rig):
    """Inconsistent counts: the control has a count (`N reussis`), the mutant
    makes the suite exit 0 without a summary (PASS "count not recognised") — a
    SURVIVED is not established on a suite that did not say what it ran."""
    m = _b2_rig(rig, UNITTEST, {"lib/rule.txt": "ok\n", "tests/test_halt.py": TEST_HALT})
    r = m.run("lib/rule.txt:1", "stop", "--timeout", "30")
    neither_killed_nor_survived(r)
    assert head(r).startswith("ERROR — inconsistent counts"), (r.stdout, r.stderr)
    assert "not recognised for the mutant" in r.stdout, r.stdout


# ------------------------------------------------------------ B3: mutant mtime

# In the future: the mutant written "now" would have another second anyway;
# only an mtime derived from the copied target's (advanced) exceeds T.
CONTROL_MTIME = int(time.time()) + 86400
TEST_MTIME = f"""\
import os
import unittest
from pathlib import Path


class Mtime(unittest.TestCase):
    def test_mutant_mtime(self):
        if "b + a" in Path("lib/calc.py").read_text():
            st = os.stat("lib/calc.py").st_mtime
            self.assertNotEqual(int(st), {CONTROL_MTIME})
            self.assertGreater(st, {CONTROL_MTIME})
"""


def test_b3_mutant_mtime_is_not_in_the_second_of_the_target(rig):
    """B3: a .pyc outside the copy keeps only integer mtime + size; a same-size
    mutant written in the target's second would take it over. The real defect
    (same second as the write) depends on the clock: not testable without luck,
    debt. This test pins the mechanism: the origin's target has a future mtime T
    (copy2 keeps it); the mutant must derive from it (second different from T,
    and after T). Without the advance: it carries "now", the test falls, KILLED
    instead of SURVIVED. Pins "after T", more than the contract ("different second")."""
    m = rig(files={"tests/test_mtime.py": TEST_MTIME})
    os.utime(m.repo / "lib" / "calc.py", (CONTROL_MTIME, CONTROL_MTIME))
    m.ref = fingerprint(m.repo)
    r = m.run("lib/calc.py:2", "return b + a", "--timeout", "30")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert head(r) == "SURVIVED", r.stdout


# ------------------------------------------------------------ English atelier-tests.py
# Lot 1a-2 (register F6): spot-mutant against the real templates/atelier-tests.py,
# which prints the D3 output and the D3b `--list` lines. The manifests carry the
# former keys (read as fallback, D2) or the new ones (`english_keys`).

ENGLISH_KEYS = {
    "complet": "full",
    "sortie": "output",
    "unites": "units",
    "ignorer": "ignore",
    "branche_principale": "main_branch",
}


def english_keys(manifest):
    """The same manifest, every former `tests` key under its new name (D2)."""

    def convert(table):
        return {
            ENGLISH_KEYS.get(k, k): (
                {n: convert(suite) for n, suite in val.items()} if k == "suites" else val
            )
            for k, val in table.items()
        }

    return {"tests": convert(manifest["tests"])}


MANIFESTS = {
    "former-keys": flat_manifest(),
    "new-keys": english_keys(flat_manifest()),
}


@pytest.mark.parametrize("keys", list(MANIFESTS))
def test_english_runner_killed_by_two_named_tests(rig, keys):
    m = rig(manifest=MANIFESTS[keys], runner="english")
    r = m.run("lib/calc.py:2", "return a * b * 1")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add", "test_add_zero"}


def test_english_runner_killed_by_a_single_test(rig):
    m = rig(runner="english")
    r = m.run("lib/calc.py:2", "return 5")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add_zero"}


@pytest.mark.parametrize("keys", list(MANIFESTS))
def test_english_runner_survived_log_carries_the_d3_output(rig, keys):
    m = rig(manifest=MANIFESTS[keys], runner="english")
    r = m.run("lib/calc.py:2", "return b + a")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert head(r).startswith("SURVIVED")
    assert "tests/" in r.stdout
    log = cited_log(m, r)
    mutant = _section(log, "mutant")
    assert any(
        re.match(r"^TESTS delta: PASS — \d+ passed, 0 failed, \d+ skipped \(", line)
        for line in mutant
    ), mutant
    assert any(line.startswith("  selection: ") for line in mutant), mutant
    assert not any("reussis" in line or "selection :" in line for line in mutant), mutant


@pytest.mark.parametrize(
    "manifest",
    [flat_manifest(), SUITES_MANIFEST, english_keys(SUITES_MANIFEST)],
    ids=["flat", "suites", "suites-new-keys"],
)
def test_english_runner_control_and_mutant_run_the_same_selection(rig, manifest):
    m = rig(manifest=manifest, runner="english")
    r = m.run("lib/calc.py:2", "return a * b * 1")
    assert r.returncode == 0, (r.stdout, r.stderr)
    log = cited_log(m, r)
    control = _selection(_section(log, "control"))
    mutant = _selection(_section(log, "mutant"))
    assert control[0], f"the control ran nothing: {control}"
    assert control[1], f"no `selection:` line read: {control}"
    assert control == mutant


@pytest.mark.parametrize("keys", ["former-keys", "new-keys"])
def test_english_runner_suites_all_without_option_d3_lines(rig, keys):
    manifest = SUITES_MANIFEST if keys == "former-keys" else english_keys(SUITES_MANIFEST)
    m = rig(manifest=manifest, runner="english")
    r = m.run("lib/calc.py:2", "return a * b * 1")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add", "test_add_zero"}
    assert re.search(r"^\s*TESTS delta \[py\]: FAIL — ", r.stdout, re.MULTILINE), r.stdout
    assert re.search(r"^\s*TESTS delta \[gen\]: PASS", r.stdout, re.MULTILINE), r.stdout


def test_english_runner_generic_suite_red_without_named_test(rig):
    m = rig(manifest=SUITES_MANIFEST, runner="english")
    r = m.run("lib/calc.py:2", "return a + b  # forbidden", "--suite", "gen")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert head(r) == "KILLED (red without a named test: see the log)", r.stdout


def test_english_runner_list_prints_d3b_command_lines(rig):
    """What spot-mutant reads: the real English `--liste` (former spelling, D4)
    prints `command: …` in column 0 — the form COMMAND_LINE must recognise."""
    m = rig(runner="english", dirty=False)
    (m.repo / "lib" / "calc.py").write_text(CALC + "\n# dirty\n")
    out = subprocess.run(
        [sys.executable, ".githooks/atelier-tests.py", "delta", "--liste"],
        cwd=m.repo,
        env=m.env(),
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    ).stdout.splitlines()
    assert f"command: {UNITTEST}" in out, out
    assert any(line.startswith("selection: ") for line in out), out


@pytest.mark.parametrize(
    "delta, target",
    [
        ("python3 scripts/x.py", "scripts/x.py"),
        ("true && python3 scripts/x.py", "scripts/x.py"),
    ],
)
def test_english_runner_target_executed_by_the_command_exit_2(rig, delta, target):
    """B2 through the real English `--liste`: the `command:` line is read."""
    m = _b2_rig(rig, delta, {"scripts/x.py": PY_SCRIPT}, runner="english")
    r = m.run(f"{target}:2", "sys.exit(1)", "--timeout", "30")
    neither_killed_nor_survived(r)
    assert "is executed by the suite command" in r.stderr, (r.stdout, r.stderr)


def test_english_runner_target_read_as_data_is_not_refused(rig):
    delta = "grep -q alpha scripts/rules.txt && " + UNITTEST
    m = _b2_rig(rig, delta, {"scripts/rules.txt": "alpha\nbeta\n"}, runner="english")
    r = m.run("scripts/rules.txt:1", "omega", "--timeout", "30")
    assert "is executed by the suite command" not in r.stderr, (r.stdout, r.stderr)
    assert head(r).startswith(("KILLED", "SURVIVED")), (r.stdout, r.stderr)


def test_english_runner_conflicting_keys_is_not_a_verdict(rig):
    """F2: a new key next to its former name makes atelier-tests exit 2 — never
    a red of the mutant."""
    manifest = flat_manifest()
    manifest["tests"]["full"] = UNITTEST
    m = rig(manifest=manifest, runner="english")
    r = m.run("lib/calc.py:2", "return a * b * 1", "--no-control", "--timeout", "30")
    neither_killed_nor_survived(r)


# ------------------------------------------------------------ [D4] both atelier-tests outputs
# The project's atelier-tests.py may be the former (French) copy or the English
# one (register D3). The tests above run the former French one by default; here
# a stub prints the D3 output form under the runner's control, and records the
# arguments it receives (D4: only `--depuis` / `--liste` are understood by both).

STUB_ENGLISH = r"""
import json
import os
import sys

args = sys.argv[1:]
log = os.environ.get("STUB_ARGV_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps(args) + "\n")
mode = os.environ.get("STUB_MODE", "")
SELECTION = "  selection: 1 file(s) since main@abc1234 → tests/"

if "--liste" in args:
    print(SELECTION)
    if mode == "exec":
        print("command [delta]: python3 lib/calc.py")
    elif mode == "exec-french":
        print("commande  [delta] : python3 lib/calc.py")
    elif mode == "data":
        print("command [delta]: grep -q add lib/calc.py")
    else:
        print("command [delta]: true")
    sys.exit(0)

text = open("lib/calc.py", errors="replace").read()
DASH = "—"
RED = "✗"
MORE = "…"


def red(names, more=0, count=None):
    total = len(names)
    print(f"TESTS delta: FAIL {DASH} 1 passed, {count or total} failed, 0 skipped (0.1s)")
    for n in names:
        print(f"  {RED} {n}  [tests.test_calc]")
        print("      tests/test_calc.py:8")
    if more:
        print(f"  {MORE} and {more} more {DASH} see the log")
    print(SELECTION)
    sys.exit(1)


if mode == "nothing":
    print(f"TESTS delta: NOTHING TO RUN {DASH} the delta ties no file to a suite")
    sys.exit(0)
if mode == "red":
    red(["test_already_red"])
if "COMPILEFAIL" in text:
    print(f"TESTS delta: FAIL {DASH} 0 passed, 0 failed, 0 skipped (0.0s)")
    print(f"  {RED} does not compile:")
    print("      error: expected expression")
    print(SELECTION)
    sys.exit(1)
if "PASSFAIL" in text:
    print(f"TESTS delta: PASS {DASH} 3 passed, 1 failed, 0 skipped (0.1s)")
    print(SELECTION)
    sys.exit(0)
if "ZERO" in text:
    print(f"TESTS delta: FAIL {DASH} 0 passed, 0 failed, 0 skipped (0.0s)")
    print(SELECTION)
    sys.exit(1)
if "KILLME" in text or "negative control" in text:
    red(["test_add", "test_add_zero"], more=3, count=5)
print(f"TESTS delta: PASS {DASH} 3 passed, 0 failed, 0 skipped (0.1s)")
print(SELECTION)
sys.exit(0)
"""


@pytest.fixture
def english_rig(rig, tmp_path):
    """A rig whose atelier-tests.py is the English stub; `argv` is the list of
    the argument lists the stub received, read after the run."""
    m = rig(files={"templates/atelier-tests.py": STUB_ENGLISH})
    argv_log = tmp_path / "stub-argv.log"

    def run(*args, mode="", **kw):
        env = m.env(STUB_ARGV_LOG=str(argv_log), STUB_MODE=mode)
        return m.run(*args, env=env, **kw)

    def argv():
        if not argv_log.exists():
            return []
        return [json.loads(l) for l in argv_log.read_text().splitlines()]

    m.run_stub = run
    m.argv = argv
    return m


def test_d4_english_output_killed_names_and_more(english_rig):
    r = english_rig.run_stub("lib/calc.py:2", "return 0  # KILLME")
    assert r.returncode == 0, (r.stdout, r.stderr)
    # 2 named tests + "… and 3 more": 5 in all, the names listed, then the ellipsis.
    assert head(r) == "KILLED by 5 test(s): test_add, test_add_zero …", r.stdout


def test_d4_english_output_survived_and_negative_control_red(english_rig):
    r = english_rig.run_stub("lib/calc.py:2", "return b + a")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert head(r) == "SURVIVED", r.stdout
    assert re.search(
        r"negative control: red \(5 test\(s\): test_add, test_add_zero …\)", r.stdout
    ), r.stdout


def test_d4_english_nothing_to_run(english_rig):
    r = english_rig.run_stub("lib/calc.py:2", "return b + a", mode="nothing")
    neither_killed_nor_survived(r)
    assert head(r).startswith("NOTHING TO RUN"), r.stdout + r.stderr


def test_d4_english_red_control(english_rig):
    r = english_rig.run_stub("lib/calc.py:2", "return b + a", mode="red")
    neither_killed_nor_survived(r)
    assert "CONTROL RED" in r.stdout + r.stderr, r.stdout + r.stderr


def test_d4_english_does_not_compile_is_a_kill(english_rig):
    r = english_rig.run_stub("lib/calc.py:2", "return 0  # COMPILEFAIL")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert head(r).startswith("KILLED (the suite does not start: does not compile"), r.stdout


def test_d4_english_pass_that_declares_failures_exit_2(english_rig):
    r = english_rig.run_stub("lib/calc.py:2", "return 0  # PASSFAIL")
    neither_killed_nor_survived(r)
    assert head(r).startswith("ERROR — inconsistent counts"), (r.stdout, r.stderr)
    assert "PASS that declares failures" in r.stdout, r.stdout


def test_d4_english_zero_tests_is_not_a_verdict(english_rig):
    r = english_rig.run_stub("lib/calc.py:2", "return 0  # ZERO")
    neither_killed_nor_survived(r)
    assert "no test ran" in head(r), r.stdout


def test_d4_english_no_control_still_reads_the_english_output(english_rig):
    r = english_rig.run_stub("lib/calc.py:2", "return 0  # KILLME", "--no-control")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert head(r).startswith("KILLED by 5 test(s)"), r.stdout


def test_d4_only_depuis_and_liste_are_passed_to_atelier_tests(english_rig):
    """The only spellings both the French and the English atelier-tests.py
    understand: `--depuis` / `--liste`, never `--since` / `--list` / `full`."""
    r = english_rig.run_stub("lib/calc.py:2", "return b + a", "--suite", "py", "--", "-k", "x")
    assert r.returncode == 1, (r.stdout, r.stderr)
    calls = english_rig.argv()
    assert calls, "the stub was never called"
    listing = [a for a in calls if "--liste" in a]
    running = [a for a in calls if "--liste" not in a]
    assert listing and running
    for a in calls:
        assert a[0] == "delta", a
        assert a[a.index("--depuis") + 1] == "HEAD~1", a
        assert a[a.index("--suite") + 1] == "py", a
        assert a[a.index("--") + 1 :] == ["-k", "x"], a
        for forbidden in ("--since", "--list", "full", "complet"):
            assert forbidden not in a, a


@pytest.mark.parametrize("mode", ["exec", "exec-french"])
def test_d4_command_line_of_the_listing_english_and_french_form(english_rig, mode):
    """The `command` line of `--liste` is read in both forms: a target executed
    by it is refused."""
    r = english_rig.run_stub("lib/calc.py:2", "return b + a", mode=mode)
    neither_killed_nor_survived(r)
    assert "is executed by the suite command" in r.stderr, (r.stdout, r.stderr)


def test_d4_command_line_english_form_reading_the_target_as_data_is_not_refused(english_rig):
    r = english_rig.run_stub("lib/calc.py:2", "return b + a", mode="data")
    assert "is executed by the suite command" not in r.stderr, (r.stdout, r.stderr)
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert head(r) == "SURVIVED", r.stdout


# ------------------------------------------------------------ former CLI options still accepted


def test_former_option_delai_is_an_alias_of_timeout(rig):
    m = rig()
    r = m.run("lib/calc.py:2", sleeping_mutant(m.base / "pid"), "--delai", "4")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert re.match(r"^KILLED \(timeout exceeded", head(r)), r.stdout


def test_former_option_sans_temoin_is_an_alias_of_no_control(rig):
    m = rig(files={"tests/test_red.py": TEST_RED})
    r = m.run("lib/calc.py:2", "return b + a", "--sans-temoin", "--timeout", "30")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_already_red"}
    assert "control skipped" in r.stdout, r.stdout


def test_former_option_sans_temoin_negatif_is_an_alias_of_no_negative_control(rig):
    m = rig()
    r = m.run("lib/calc.py:2", "return b + a", "--sans-temoin-negatif", "--timeout", "30")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert head(r) == "SURVIVED", r.stdout
    assert "negative control skipped" in r.stdout, r.stdout
    assert "SURVIVED unconfirmed" in r.stdout, r.stdout


@pytest.mark.parametrize("option", ["--timeout", "--delai"])
def test_invalid_timeout_message_names_the_typed_option(rig, option):
    m = rig()
    r = m.run("lib/calc.py:2", "return 0", option, "x")
    neither_killed_nor_survived(r)
    assert f"{option} expects a positive number of seconds, not 'x'" in r.stderr, r.stderr


@pytest.mark.parametrize("option", ["--help", "-h", "--aide"])
def test_help_options_all_accepted(rig, option):
    m = rig()
    r = m.run(option)
    out = r.stdout + r.stderr
    assert "spot-mutant.py" in out, (r.returncode, out)
    assert "Traceback" not in out
    assert r.returncode in (0, 2), r.returncode


def test_help_former_and_new_spellings_print_the_same_usage(rig):
    m = rig()
    assert m.run("--aide").stdout == m.run("--help").stdout == m.run("-h").stdout


# ------------------------------------------------------------ [D2] tests.main_branch


def test_d2_main_branch_new_key_is_accepted(rig):
    manifest = flat_manifest()
    manifest["tests"]["main_branch"] = manifest["tests"].pop("branche_principale")
    m = rig(manifest=manifest)
    r = m.run("lib/calc.py:2", "return a * b * 1")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert killing_tests(r) == {"test_add", "test_add_zero"}


def test_d2_main_branch_both_spellings_is_a_manifest_error(rig):
    manifest = flat_manifest()
    manifest["tests"]["main_branch"] = "main"
    m = rig(manifest=manifest)
    r = m.run("lib/calc.py:2", "return a * b * 1")
    neither_killed_nor_survived(r)
    assert "manifest error" in r.stderr, r.stderr
    assert "main_branch" in r.stderr and "branche_principale" in r.stderr, r.stderr
