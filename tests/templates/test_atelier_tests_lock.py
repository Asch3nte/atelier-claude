"""Contract of templates/atelier-tests.py: one lock per mode, one log per run (B1).

The incident behind it: two `delta` runs at the same time wrote the same log,
and one read a verdict that was not its own. The contract (domain-expert
decisions of batch B1):

- a run that is going to execute a command takes an flock on
  `<git-dir>/atelier/tests-<mode>.lock` (mode normalised: `complet` -> `full`),
  one for the whole invocation, suites included;
- a second run of the same mode says so on stderr in one line (never `TESTS `
  at column 0: the gate relays those lines) and waits, at most
  ATELIER_TESTS_LOCK_TIMEOUT seconds; past it, exit 2 and nothing runs;
- `--list`, NOTHING TO RUN and manifest errors take no lock;
- each run writes `tests-<mode>[.<suite>].<pid>.log` and reads its verdict there;
  the CI dump is that file;
- under the lock, after its run, only the 10 most recent logs (mtime) of the
  same `<mode>[.<suite>]` are kept; never a purge by « dead pid ».

Synchronisation is done with witness files and bounded polling, never with a
fixed sleep that would make the test pass by luck: the runner of a run blocks
until the test creates its release file.
"""

import fcntl
import json
import os
import re
import subprocess
import sys
import time

import pytest

PYTEST_GREEN = "tests/test_a.py ...\n3 passed in 0.01s\n"
PYTEST_RED = (
    "tests/test_b.py:4: AssertionError\n"
    "FAILED tests/test_b.py::test_b - assert 1 == 2\n"
    "1 failed, 5 passed in 0.02s\n"
)

# The runner of the parallel tests. It appends to a sequence file outside the
# repository (inside, it would be an untracked orphan for the next selection),
# then blocks until its release file exists (bounded: 20 s, never forever).
RUNNER = """\
echo "start $TAG" >> "$SEQ"
for fd in /proc/$$/fd/*; do readlink "$fd"; done > "$SEQ.fds-$TAG" 2>/dev/null
i=0
while [ ! -f "$SEQ.release-$TAG" ] && [ $i -lt 400 ]; do i=$((i+1)); sleep 0.05; done
echo "RUN-MARK-$TAG"
cat "out-$TAG.txt"
echo "end $TAG" >> "$SEQ"
! grep -q FAILED "out-$TAG.txt"
"""

DEADLINE = 15.0


@pytest.fixture
def script(root):
    return root / "templates" / "atelier-tests.py"


def environment(**extra):
    e = dict(os.environ)
    e.pop("ATELIER_TESTS_LOCK_TIMEOUT", None)
    e.update({k: str(v) for k, v in extra.items()})
    return e


@pytest.fixture
def launch(script):
    def _launch(cwd, *args, **env):
        return subprocess.run(
            [sys.executable, str(script), *args],
            check=False,
            cwd=cwd,
            capture_output=True,
            text=True,
            env=environment(**env),
            timeout=60,
        )

    return _launch


@pytest.fixture
def flat(repo, write):
    """Flat-form repository whose delta and full run RUNNER; src/a.py touched."""

    def _flat():
        tests = {
            "full": "sh runner.sh",
            "delta": "sh runner.sh # {cibles}",
            "output": "pytest",
            "main_branch": "main",
            "units": {"src/": "tests/"},
            "ignore": ["out-*.txt", "runner.sh"],
        }
        d = repo(
            {
                "runner.sh": RUNNER,
                "out-a.txt": PYTEST_GREEN,
                "out-b.txt": PYTEST_RED,
                "src/a.py": "a\n",
            },
            manifest={"tests": tests},
        )
        write(d, {"src/a.py": "changed\n"})
        return d

    return _flat


@pytest.fixture
def witness(tmp_path):
    w = tmp_path / "witness"
    w.mkdir()
    return w / "seq"


class Run:
    """A run of the script in the background, outputs into files (no pipe that
    could fill up and block it)."""

    def __init__(self, script, cwd, seq, tag, *args, **env):
        self.seq, self.tag = seq, tag
        self.out = seq.with_name(f"stdout-{tag}")
        self.err = seq.with_name(f"stderr-{tag}")
        with open(self.out, "w") as o, open(self.err, "w") as e:
            self.proc = subprocess.Popen(
                [sys.executable, str(script), *args],
                cwd=cwd,
                stdout=o,
                stderr=e,
                stdin=subprocess.DEVNULL,
                env=environment(TAG=tag, SEQ=seq, **env),
            )

    def release(self):
        self.seq.with_name(f"{self.seq.name}.release-{self.tag}").touch()

    def finish(self):
        self.release()
        try:
            code = self.proc.wait(timeout=DEADLINE)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            raise
        return code, self.out.read_text(), self.err.read_text()

    def stop(self):
        self.release()
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()


def until(condition, what):
    """Bounded polling on a condition the test controls (a witness file)."""
    end = time.monotonic() + DEADLINE
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.02)
    pytest.fail(f"still waiting after {DEADLINE} s for: {what}")


def sequence(seq):
    return seq.read_text().splitlines() if seq.exists() else []


def started(seq, tag):
    return f"start {tag}" in sequence(seq)


def shown_log(d, stdout):
    paths = [lg[len("  log: ") :] for lg in stdout.splitlines() if lg.startswith("  log: ")]
    assert len(paths) == 1, stdout
    return d / paths[0]


def run_logs(d, prefix):
    folder = d / ".git" / "atelier"
    pattern = re.compile(re.escape(prefix) + r"\.\d+\.log")
    return sorted(p.name for p in folder.glob("*.log") if pattern.fullmatch(p.name))


def no_verdict_line(stderr):
    # The gate relays the script's lines: a `TESTS ` at column 0 on stderr
    # would be read as a verdict.
    return not any(line.startswith("TESTS ") for line in stderr.splitlines())


@pytest.fixture
def held(tmp_path):
    """held(path) -> holds an flock on `path` until the end of the test, the way
    another run of the script would."""
    fds = []

    def _held(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fds.append(fd)
        return fd

    yield _held
    for fd in fds:
        os.close(fd)


def lock_is_held(path):
    fd = os.open(path, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


# ---------------------------------------------------------------- two parallel runs


def test_second_delta_waits_and_each_verdict_reads_its_own_log(script, flat, witness):
    d = flat()
    a = Run(script, d, witness, "a", "delta", ATELIER_TESTS_LOCK_TIMEOUT=30)
    b = None
    try:
        until(lambda: started(witness, "a"), "run a starts its runner")
        b = Run(script, d, witness, "b", "delta", ATELIER_TESTS_LOCK_TIMEOUT=30)
        until(lambda: "already running" in b.err.read_text(), "run b says it waits")
        assert not started(witness, "b"), "run b executed while run a holds the lock"
        code_a, out_a, err_a = a.finish()
        code_b, out_b, err_b = b.finish()
    finally:
        a.stop()
        if b is not None:
            b.stop()

    # Serialised: b's runner started only after a's had ended.
    assert sequence(witness) == ["start a", "end a", "start b", "end b"]

    # The waiting line: one line, on stderr, naming the lock, never `TESTS `.
    assert err_a == ""
    assert len(err_b.splitlines()) == 1, err_b
    assert err_b.startswith("atelier-tests: ")
    assert ".git/atelier/tests-delta.lock" in err_b
    assert no_verdict_line(err_b)

    # Each verdict is its own run's: a green 3 passed, b red 1 failed.
    assert code_a == 0 and code_b == 1
    assert out_a.startswith("TESTS delta: PASS — 3 passed, 0 failed, 0 skipped")
    assert out_b.startswith("TESTS delta: FAIL — 5 passed, 1 failed, 0 skipped")
    log_a, log_b = shown_log(d, out_a), shown_log(d, out_b)
    assert log_a != log_b
    assert re.fullmatch(r"tests-delta\.\d+\.log", log_a.name)
    assert re.fullmatch(r"tests-delta\.\d+\.log", log_b.name)
    text_a, text_b = log_a.read_text(), log_b.read_text()
    assert "RUN-MARK-a" in text_a and "RUN-MARK-b" not in text_a
    assert "RUN-MARK-b" in text_b and "RUN-MARK-a" not in text_b
    assert log_a.name == f"tests-delta.{a.proc.pid}.log"
    assert log_b.name == f"tests-delta.{b.proc.pid}.log"


def test_busy_lock_with_timeout_zero_exits_2_and_runs_nothing(script, flat, witness):
    d = flat()
    a = Run(script, d, witness, "a", "delta", ATELIER_TESTS_LOCK_TIMEOUT=30)
    try:
        until(lambda: started(witness, "a"), "run a starts its runner")
        b = Run(script, d, witness, "b", "delta", ATELIER_TESTS_LOCK_TIMEOUT=0)
        code_b, out_b, err_b = b.finish()
        assert not started(witness, "b")
        logs_while_a_runs = run_logs(d, "tests-delta")
        code_a, out_a, _ = a.finish()
    finally:
        a.stop()

    assert code_b == 2
    assert out_b == ""
    assert no_verdict_line(err_b)
    assert all(line.startswith("atelier-tests: ") for line in err_b.splitlines())
    assert "tests-delta.lock" in err_b.splitlines()[-1]
    # Only a's log: b wrote none.
    assert logs_while_a_runs == [f"tests-delta.{a.proc.pid}.log"]
    assert sequence(witness) == ["start a", "end a"]
    assert code_a == 0 and out_a.startswith("TESTS delta: PASS")


def test_wait_is_bounded_by_the_timeout(script, flat, held, launch):
    d = flat()
    held(d / ".git" / "atelier" / "tests-delta.lock")
    start = time.monotonic()
    r = launch(d, "delta", ATELIER_TESTS_LOCK_TIMEOUT=1)
    elapsed = time.monotonic() - start
    assert r.returncode == 2
    assert r.stdout == ""
    assert "already running" in r.stderr
    assert no_verdict_line(r.stderr)
    assert 1.0 <= elapsed < 10, elapsed
    assert run_logs(d, "tests-delta") == []


@pytest.mark.parametrize("mode", ["full", "complet"])
def test_full_and_complet_share_one_lock(script, flat, held, launch, mode):
    d = flat()
    held(d / ".git" / "atelier" / "tests-full.lock")
    r = launch(d, mode, ATELIER_TESTS_LOCK_TIMEOUT=0)
    assert r.returncode == 2
    assert "tests-full.lock" in r.stderr
    assert not (d / ".git" / "atelier" / "tests-complet.lock").exists()


def test_another_mode_does_not_wait(script, flat, held, launch, witness):
    d = flat()
    held(d / ".git" / "atelier" / "tests-full.lock")
    witness.with_name("seq.release-a").touch()
    r = launch(d, "delta", ATELIER_TESTS_LOCK_TIMEOUT=0, TAG="a", SEQ=witness)
    assert r.returncode == 0, r.stderr
    assert r.stderr == ""
    assert r.stdout.startswith("TESTS delta: PASS")


def test_worktree_has_its_own_lock(script, flat, held, launch, git, witness, tmp_path):
    d = flat()
    wt = tmp_path / "wt"
    git(d, "worktree", "add", "-q", "-b", "side", str(wt))
    (wt / "src" / "a.py").write_text("changed in the worktree\n")
    held(d / ".git" / "atelier" / "tests-delta.lock")
    witness.with_name("seq.release-a").touch()
    r = launch(wt, "delta", ATELIER_TESTS_LOCK_TIMEOUT=0, TAG="a", SEQ=witness)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("TESTS delta: PASS")


# ---------------------------------------------------------------- when no lock is taken


def test_list_takes_no_lock(flat, held, launch):
    d = flat()
    held(d / ".git" / "atelier" / "tests-delta.lock")
    r = launch(d, "delta", "--list", ATELIER_TESTS_LOCK_TIMEOUT=0)
    assert r.returncode == 0
    assert r.stderr == ""
    assert r.stdout.startswith("command: sh runner.sh # tests/")


def test_nothing_to_run_takes_no_lock(flat, held, launch, git):
    d = flat()
    git(d, "checkout", "-q", "--", "src/a.py")
    held(d / ".git" / "atelier" / "tests-delta.lock")
    r = launch(d, "delta", ATELIER_TESTS_LOCK_TIMEOUT=0)
    assert r.returncode == 0
    assert r.stderr == ""
    assert r.stdout.startswith("TESTS delta: NOTHING TO RUN")


def test_manifest_error_takes_no_lock(flat, held, launch):
    d = flat()
    (d / ".claude" / "project.json").write_text("{not json")
    held(d / ".git" / "atelier" / "tests-delta.lock")
    r = launch(d, "delta", ATELIER_TESTS_LOCK_TIMEOUT=0)
    assert r.returncode == 2
    assert r.stderr.startswith("atelier-tests: unreadable manifest")
    assert "lock" not in r.stderr


# ---------------------------------------------------------------- suites form


@pytest.fixture
def suites(repo, write):
    def suite(name):
        return {
            "full": f"TAG={name} sh runner.sh",
            "output": "pytest",
            "units": {f"src_{name}/": f"tests_{name}/"},
        }

    tests = {
        "suites": {"A": suite("A"), "B": suite("B")},
        "ignore": ["out-*.txt", "runner.sh"],
        "main_branch": "main",
    }
    return repo(
        {
            "runner.sh": RUNNER,
            "out-A.txt": PYTEST_GREEN,
            "out-B.txt": PYTEST_GREEN,
            "src_A/a.py": "a\n",
        },
        manifest={"tests": tests},
    )


def test_suites_one_lock_held_across_the_whole_invocation(script, suites, witness):
    # Each suite's runner blocks on its own release file (TAG=A, TAG=B): the
    # test checks the lock while A runs, then while B runs.
    d = suites
    lock = d / ".git" / "atelier" / "tests-full.lock"
    run = Run(script, d, witness, "unused", "full", ATELIER_TESTS_LOCK_TIMEOUT=0)
    try:
        until(lambda: sequence(witness) == ["start A"], "suite A starts")
        assert lock_is_held(lock), "no lock during suite A"
        witness.with_name("seq.release-A").touch()
        until(lambda: sequence(witness) == ["start A", "end A", "start B"], "suite B starts")
        assert lock_is_held(lock), "lock released between suites"
        witness.with_name("seq.release-B").touch()
        code, out, err = run.finish()
    finally:
        run.stop()
    assert code == 0, out + err
    assert sequence(witness) == ["start A", "end A", "start B", "end B"]
    assert [p.name for p in sorted((d / ".git" / "atelier").glob("*.lock"))] == ["tests-full.lock"]
    assert not lock_is_held(lock)


def test_suites_busy_lock_exits_2_before_any_suite(suites, held, launch, witness):
    d = suites
    held(d / ".git" / "atelier" / "tests-full.lock")
    r = launch(d, "full", ATELIER_TESTS_LOCK_TIMEOUT=0, SEQ=witness)
    assert r.returncode == 2
    assert r.stdout == ""
    assert no_verdict_line(r.stderr)
    assert sequence(witness) == []


def test_suites_list_takes_no_lock(suites, held, launch):
    d = suites
    held(d / ".git" / "atelier" / "tests-full.lock")
    r = launch(d, "full", "--list", ATELIER_TESTS_LOCK_TIMEOUT=0)
    assert r.returncode == 0 and r.stderr == ""


def test_suites_nothing_to_run_takes_no_lock(suites, held, launch):
    d = suites
    held(d / ".git" / "atelier" / "tests-delta.lock")
    r = launch(d, "delta", ATELIER_TESTS_LOCK_TIMEOUT=0)
    assert r.returncode == 0 and r.stderr == ""
    assert r.stdout.count("NOTHING TO RUN") == 2


# ---------------------------------------------------------------- the runner and the lock


@pytest.mark.skipif(not os.path.isdir("/proc/self/fd"), reason="needs /proc")
def test_runner_does_not_inherit_the_lock_descriptor(script, flat, launch, witness):
    # A daemon started by the tests would otherwise keep the lock after the run.
    d = flat()
    witness.with_name("seq.release-a").touch()
    r = launch(d, "delta", ATELIER_TESTS_LOCK_TIMEOUT=0, TAG="a", SEQ=witness)
    assert r.returncode == 0, r.stderr
    fds = witness.with_name("seq.fds-a").read_text().splitlines()
    assert fds, "the runner listed no descriptor"
    assert not [f for f in fds if f.endswith(".lock")], fds


def test_unopenable_lock_runs_without_lock_and_says_so(flat, launch, witness):
    d = flat()
    (d / ".git" / "atelier" / "tests-delta.lock").mkdir(parents=True)
    witness.with_name("seq.release-a").touch()
    r = launch(d, "delta", ATELIER_TESTS_LOCK_TIMEOUT=0, TAG="a", SEQ=witness)
    assert r.returncode == 0
    assert r.stdout.startswith("TESTS delta: PASS")
    assert len(r.stderr.splitlines()) == 1
    assert r.stderr.startswith("atelier-tests: ") and "without lock" in r.stderr


def test_without_fcntl_no_lock_said_in_one_line(load, tmp_path, capsys):
    module = load("templates/atelier-tests.py", "atelier_tests_no_fcntl")
    module.fcntl = None
    assert module.take_lock(str(tmp_path), "delta", str(tmp_path)) == (False, False)
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1
    assert err.startswith("atelier-tests: ") and "without lock" in err
    assert not list(tmp_path.glob("*.lock"))


# 400 and 5,000 digits (register H4): an OverflowError on `monotonic() + timeout`
# and int()'s digit limit, each a trace and exit 1 before the fix.
@pytest.mark.parametrize(
    "value",
    ["\u00b2", "-1", "abc", "1.5", "", "9" * 400, "9" * 5000, "86401"],
    ids=lambda v: v if len(v) < 10 else f"{len(v)}-digits",
)
def test_invalid_timeout_falls_back_to_the_default_wait(script, flat, held, value):
    d = flat()
    lock = d / ".git" / "atelier" / "tests-delta.lock"
    held(lock)
    # The lock is busy: the wait line must show the default 600 s, no trace.
    # Killed right after the line, so the 600 s are never waited.
    proc = subprocess.Popen(
        [sys.executable, str(script), "delta"],
        cwd=d,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=environment(ATELIER_TESTS_LOCK_TIMEOUT=value),
    )
    try:
        line = proc.stderr.readline()
        assert "Traceback" not in line
        assert "waiting up to 600 s" in line, line
        assert no_verdict_line(line)
        assert proc.poll() is None
    finally:
        proc.kill()
        proc.wait()
        proc.stdout.close()
        proc.stderr.close()


def test_timeout_with_leading_zeros_is_read_as_its_value(script, flat, held):
    # Register H4: zeros are stripped before the length check; "0000005" is 5 s,
    # neither the default nor a trace.
    d = flat()
    held(d / ".git" / "atelier" / "tests-delta.lock")
    proc = subprocess.Popen(
        [sys.executable, str(script), "delta"],
        cwd=d,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=environment(ATELIER_TESTS_LOCK_TIMEOUT="0000005"),
    )
    try:
        line = proc.stderr.readline()
        assert "Traceback" not in line
        assert "waiting up to 5 s" in line, line
    finally:
        proc.kill()
        proc.wait()
        proc.stdout.close()
        proc.stderr.close()


@pytest.fixture
def module(load):
    return load("templates/atelier-tests.py", "atelier_tests_lock_unit")


class FlockStub:
    """Stands in for the module's fcntl: first call busy, then `error`."""

    LOCK_EX, LOCK_NB, LOCK_UN = 2, 4, 8

    def __init__(self, error):
        self.error, self.calls = error, 0

    def flock(self, fd, op):
        self.calls += 1
        if self.calls == 1:
            raise BlockingIOError(11, "busy")
        raise self.error


def test_other_oserror_while_waiting_runs_without_lock(module, tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("ATELIER_TESTS_LOCK_TIMEOUT", "5")
    stub = FlockStub(OSError(5, "Input/output error"))
    module.fcntl = stub
    assert module.take_lock(str(tmp_path), "delta", str(tmp_path)) == (False, False)
    assert stub.calls == 2
    lines = capsys.readouterr().err.splitlines()
    assert len([ln for ln in lines if "without lock" in ln]) == 1
    assert all(ln.startswith("atelier-tests: ") for ln in lines)


@pytest.mark.parametrize(("timeout", "advice"), [(91, True), (90, False), (5, False)])
def test_wait_line_names_the_maximum_and_advises_background_above_90(
    module, tmp_path, capsys, monkeypatch, timeout, advice
):
    monkeypatch.setenv("ATELIER_TESTS_LOCK_TIMEOUT", str(timeout))
    module.fcntl = FlockStub(OSError(5, "Input/output error"))
    module.take_lock(str(tmp_path), "delta", str(tmp_path))
    line = capsys.readouterr().err.splitlines()[0]
    assert f"up to {timeout} s" in line
    assert ("background" in line) is advice
    assert not line.startswith("TESTS ")


# ---------------------------------------------------------------- logs: one per run, purge


def old_logs(folder, prefix, count, newest_age=100):
    """`count` logs `<prefix>.<n>.log`, the first one the newest; mtimes spaced
    by 10 s so that the order does not depend on the clock's resolution."""
    folder.mkdir(parents=True, exist_ok=True)
    now = time.time()
    made = []
    for k in range(count):
        p = folder / f"{prefix}.{900000 + k}.log"
        p.write_text(f"old {prefix} {k}\n")
        t = now - newest_age - 10 * k
        os.utime(p, (t, t))
        made.append(p.name)
    return made


def test_purge_keeps_the_ten_most_recent_of_the_mode_only(flat, launch, witness):
    d = flat()
    folder = d / ".git" / "atelier"
    delta_logs = old_logs(folder, "tests-delta", 12)
    full_logs = old_logs(folder, "tests-full", 12)
    suite_logs = old_logs(folder, "tests-delta.A", 12)
    # A log whose pid is alive but which is old goes; never a purge by dead pid.
    alive = folder / f"tests-delta.{os.getpid()}.log"
    alive.write_text("old but alive\n")
    t = time.time() - 10_000
    os.utime(alive, (t, t))
    witness.with_name("seq.release-a").touch()

    r = launch(d, "delta", TAG="a", SEQ=witness)
    assert r.returncode == 0, r.stderr
    own = shown_log(d, r.stdout).name
    assert sorted(run_logs(d, "tests-delta")) == sorted([own, *delta_logs[:9]])
    assert not alive.exists()
    assert run_logs(d, "tests-full") == sorted(full_logs)
    assert run_logs(d, "tests-delta.A") == sorted(suite_logs)


def test_purge_below_ten_deletes_nothing(flat, launch, witness):
    d = flat()
    folder = d / ".git" / "atelier"
    made = old_logs(folder, "tests-delta", 9)
    witness.with_name("seq.release-a").touch()
    r = launch(d, "delta", TAG="a", SEQ=witness)
    assert r.returncode == 0, r.stderr
    assert sorted(run_logs(d, "tests-delta")) == sorted([shown_log(d, r.stdout).name, *made])


def test_suites_purge_per_suite(suites, launch, witness):
    d = suites
    folder = d / ".git" / "atelier"
    a_logs = old_logs(folder, "tests-full.A", 11)
    b_logs = old_logs(folder, "tests-full.B", 11)
    flat_logs = old_logs(folder, "tests-full", 11)
    witness.with_name("seq.release-A").touch()
    r = launch(d, "full", "--suite", "A", SEQ=witness)
    assert r.returncode == 0, r.stdout + r.stderr
    own = shown_log(d, r.stdout).name
    assert re.fullmatch(r"tests-full\.A\.\d+\.log", own)
    assert sorted(run_logs(d, "tests-full.A")) == sorted([own, *a_logs[:9]])
    assert run_logs(d, "tests-full.B") == sorted(b_logs)
    assert run_logs(d, "tests-full") == sorted(flat_logs)


def test_ci_dump_is_this_runs_log(flat, launch, witness):
    d = flat()
    folder = d / ".git" / "atelier"
    folder.mkdir(parents=True)
    # Another run's log, more recent than this one will be: never dumped.
    other = folder / "tests-delta.4242.log"
    other.write_text("$ other\nOTHER-RUN\n1 failed in 1s\n")
    t = time.time() + 1000
    os.utime(other, (t, t))
    witness.with_name("seq.release-b").touch()
    r = launch(d, "delta", CI="true", TAG="b", SEQ=witness)
    assert r.returncode == 1
    before, sep, after = r.stdout.partition("---- full log ----\n")
    assert sep
    assert "OTHER-RUN" not in r.stdout
    assert after.rstrip("\n") == shown_log(d, before).read_text().rstrip("\n")
    assert "RUN-MARK-b" in after


def test_purge_failure_says_one_line_and_leaves_verdict_and_exit(flat, launch, witness):
    d = flat()
    folder = d / ".git" / "atelier"
    for name in old_logs(folder, "tests-delta", 13):
        p = folder / name
        p.unlink()
        p.mkdir()  # os.remove fails on a directory
    witness.with_name("seq.release-a").touch()
    r = launch(d, "delta", TAG="a", SEQ=witness)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("TESTS delta: PASS")
    purge = [ln for ln in r.stderr.splitlines() if "not purged" in ln]
    assert len(purge) == 1, r.stderr
    assert no_verdict_line(r.stderr)
    assert "Traceback" not in r.stderr


# ---------------------------------------------------------------- adversarial pass 1: H1, H5


def test_waiting_delta_runs_the_selection_read_again_under_the_lock(script, repo, write, witness):
    """Register H1: a run that waited selects again once it holds the lock. A
    file renamed during the wait (manifest updated with it) must not make the
    waiting run execute the old, vanished target."""
    tests = {
        # Never expected: an escalation to full would be red, hence visible.
        "full": "echo FULL-RAN; exit 1",
        "delta": "sh {cibles}",
        "output": "pytest",
        "main_branch": "main",
        "units": {"src/": "tests/check.sh", "tests/": None, ".claude/": None},
        "ignore": ["out-*.txt"],
    }
    d = repo(
        {
            "tests/check.sh": RUNNER,
            "out-a.txt": PYTEST_GREEN,
            "out-b.txt": PYTEST_GREEN,
            "src/a.py": "a\n",
        },
        manifest={"tests": tests},
    )
    write(d, {"src/a.py": "changed\n"})
    a = Run(script, d, witness, "a", "delta", ATELIER_TESTS_LOCK_TIMEOUT=30)
    b = None
    try:
        until(lambda: started(witness, "a"), "run a starts its runner")
        b = Run(script, d, witness, "b", "delta", ATELIER_TESTS_LOCK_TIMEOUT=30)
        until(lambda: "already running" in b.err.read_text(), "run b says it waits")
        # The refactor lands while b waits: target renamed, manifest follows.
        os.rename(d / "tests" / "check.sh", d / "tests" / "check_a.sh")
        tests["units"]["src/"] = "tests/check_a.sh"
        write(d, {".claude/project.json": json.dumps({"tests": tests})})
        a.finish()
        code_b, out_b, err_b = b.finish()
    finally:
        a.stop()
        if b is not None:
            b.stop()

    assert code_b == 0, out_b + err_b
    assert out_b.startswith("TESTS delta: PASS — 3 passed, 0 failed, 0 skipped")
    log_b = shown_log(d, out_b).read_text()
    assert log_b.startswith("$ sh tests/check_a.sh\n"), log_b
    assert "RUN-MARK-b" in log_b
    assert sequence(witness) == ["start a", "end a", "start b", "end b"]


def test_run_without_lock_still_purges_to_ten_logs(flat, launch, witness):
    """Register recadrage 3: H5 (a) is gone; a run that could not take the lock
    purges too (the 10 most recent by mtime), its own log among them."""
    d = flat()
    folder = d / ".git" / "atelier"
    made = old_logs(folder, "tests-delta", 12)
    (folder / "tests-delta.lock").mkdir()
    witness.with_name("seq.release-a").touch()
    r = launch(d, "delta", TAG="a", SEQ=witness)
    assert r.returncode == 0, r.stderr
    assert "without lock" in r.stderr
    own = shown_log(d, r.stdout).name
    assert sorted(run_logs(d, "tests-delta")) == sorted([own, *made[:9]])


def test_many_runs_without_lock_keep_at_most_ten_logs(flat, launch, witness):
    d = flat()
    folder = d / ".git" / "atelier"
    (folder / "tests-delta.lock").mkdir(parents=True)
    for k in range(25):
        witness.with_name(f"seq.release-r{k}").touch()
        r = launch(d, "delta", TAG=f"r{k}", SEQ=witness)
        assert r.returncode == 0, r.stderr
        assert "without lock" in r.stderr
    assert len(run_logs(d, "tests-delta")) <= 10


LATE_FULL = """\
for fd in /proc/$$/fd/*; do readlink "$fd"; done > "$WIT/fds"
echo '....  [100%]'
echo 'FAILED tests/t.py::test_x - boom'
echo '1 failed, 3 passed in 0.05s'
rm -f "$WIT/late-ready"
(python3 "$WIT/late.py" $$ "$WIT/late-done" "$WIT/late-ready" &)
i=0
while [ ! -f "$WIT/late-ready" ] && [ $i -lt 400 ]; do i=$((i+1)); sleep 0.01; done
exit 1
"""

# Waits for the runner's pid to be gone (reaped by the script), then writes
# into the inherited stdout, i.e. into the log, as a leaked child would.
LATE_WRITER = """\
import os, sys
pid = int(sys.argv[1])
open(sys.argv[3], "w").close()  # polling: the runner may now exit
while True:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        break
for _ in range(30000):
    os.write(1, b"LATE\\n")
open(sys.argv[2], "w").close()
"""


def test_late_writer_after_runner_exit_leaves_counts_and_dump_right(repo, launch, tmp_path):
    """Register P2-2: a child leaked by the runner writes into the log after
    the runner is gone. The verdict is read through a descriptor of its own,
    so the late writes do not land over the head of the log, and that
    descriptor is not inherited by the runner."""
    wit = tmp_path / "late"
    wit.mkdir()
    (wit / "late.py").write_text(LATE_WRITER)
    d = repo(
        {"r.sh": LATE_FULL},
        manifest={"tests": {"full": "sh r.sh", "output": "pytest", "main_branch": "main"}},
    )
    for attempt in range(6):
        done = wit / "late-done"
        done.unlink(missing_ok=True)
        r = launch(d, "full", CI="1", WIT=wit)
        assert r.returncode == 1, r.stdout + r.stderr
        assert r.stdout.startswith("TESTS full: FAIL — 3 passed, 1 failed, 0 skipped"), r.stdout
        before, sep, after = r.stdout.partition("---- full log ----\n")
        assert sep, r.stdout
        assert after.startswith("$ sh r.sh\n"), f"attempt {attempt}: {after[:60]!r}"
        assert "1 failed, 3 passed in 0.05s" in after
        until(done.exists, "the leaked writer finishes")

    # fd 1 and 2 only: the read descriptor of the script is not the runner's.
    log = str(shown_log(d, before))
    held = (wit / "fds").read_text().splitlines()
    assert held.count(log) == 2, held


def test_log_deleted_during_the_run_verdict_still_read(script, flat, witness):
    """Register H5 (b): the verdict is read through the descriptor that wrote
    the log, so a purge by another run (here: by hand) does not cut it."""
    d = flat()
    folder = d / ".git" / "atelier"
    (folder / "tests-delta.lock").mkdir(parents=True)
    a = Run(script, d, witness, "a", "delta", ATELIER_TESTS_LOCK_TIMEOUT=0)
    try:
        until(lambda: started(witness, "a"), "run a starts its runner")
        logs = list(folder.glob("tests-delta.*.log"))
        assert len(logs) == 1, logs
        logs[0].unlink()
        code, out, err = a.finish()
    finally:
        a.stop()

    assert "Traceback" not in err
    assert code == 0, out + err
    assert out.startswith("TESTS delta: PASS — 3 passed, 0 failed, 0 skipped")


# ---------------------------------------------------------------- adversarial pass 3: P3-1, P3-3, P3-4


@pytest.mark.parametrize("length", [64, 65, 245, 300])
def test_long_mode_key_gets_a_bounded_lock_and_log_name(repo, launch, length):
    # P3-1: a mode key of 245+ bytes made the lock name exceed NAME_MAX.
    mode = "m" * length
    d = repo(
        {"x": "x\n"},
        manifest={
            "tests": {
                "full": "echo '3 passed in 0.1s'",
                mode: "echo '3 passed in 0.1s'",
                "output": "pytest",
            }
        },
    )
    r = launch(d, mode)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Traceback" not in r.stderr
    names = [p.name for p in (d / ".git" / "atelier").iterdir()]
    assert [n for n in names if n.endswith(".lock")] and [n for n in names if n.endswith(".log")]
    assert all(len(n.encode()) <= 120 for n in names), names


def test_two_long_modes_with_the_same_head_do_not_share_lock_or_logs(repo, launch):
    # Same first 300 bytes, different tail: a plain truncation would merge them.
    cmd = "echo '3 passed in 0.1s'"
    a, b = "m" * 300 + "a", "m" * 300 + "b"
    d = repo({"x": "x\n"}, manifest={"tests": {"full": cmd, a: cmd, b: cmd, "output": "pytest"}})
    for mode in (a, b):
        r = launch(d, mode)
        assert r.returncode == 0, r.stdout + r.stderr
    folder = d / ".git" / "atelier"
    assert len(list(folder.glob("*.lock"))) == 2
    assert len(list(folder.glob("*.log"))) == 2


@pytest.fixture
def vanishing(module, tmp_path):
    folder = tmp_path / "logs"
    old_logs(folder, "tests-full", 14)
    return folder


def test_purge_files_gone_before_remove_say_nothing(module, vanishing, capsys, monkeypatch):
    # P3-3: a concurrent purge deleted the file between listing and removal.
    real = os.remove
    own = vanishing / "tests-full.900000.log"

    def gone(path, *a, **k):
        real(path)
        raise FileNotFoundError(2, "No such file or directory", path)

    monkeypatch.setattr(os, "remove", gone)
    module.purge_logs(str(vanishing), "tests-full", str(own))
    monkeypatch.undo()
    assert "not purged" not in capsys.readouterr().err
    assert len(list(vanishing.glob("*.log"))) == 10


def test_purge_files_gone_before_stat_say_nothing(module, vanishing, capsys, monkeypatch):
    real = os.stat
    seen = []

    def gone(path, *a, **k):
        if str(path).endswith(".log") and len(seen) < 3:
            seen.append(path)
            os.remove(path)
        return real(path, *a, **k)

    monkeypatch.setattr(os, "stat", gone)
    module.purge_logs(str(vanishing), "tests-full", str(vanishing / "tests-full.900000.log"))
    monkeypatch.undo()
    assert seen
    assert "not purged" not in capsys.readouterr().err


def test_suites_form_keeps_ten_logs_per_suite(suites, launch, witness):
    # P3-4: the 10-log retention is per suite in the suites form, 20 in all.
    d = suites
    folder = d / ".git" / "atelier"
    old_logs(folder, "tests-full.A", 12)
    old_logs(folder, "tests-full.B", 12)
    witness.with_name("seq.release-A").touch()
    witness.with_name("seq.release-B").touch()
    r = launch(d, "full", SEQ=witness)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(run_logs(d, "tests-full.A")) == 10
    assert len(run_logs(d, "tests-full.B")) == 10
