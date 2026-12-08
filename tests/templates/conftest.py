"""Fixtures of the gate tests (`--verdict` and fingerprint): see gate_helpers.py."""

import os
import subprocess

import pytest
from gate_helpers import GATE


@pytest.fixture
def gate_env(tmp_path):
    """Environment of a gate call: isolated HOME and TMPDIR, CI removed."""
    home = tmp_path / "home"
    tmpd = tmp_path / "tmpd"
    home.mkdir(exist_ok=True)
    tmpd.mkdir(exist_ok=True)
    env = dict(os.environ, HOME=str(home), TMPDIR=str(tmpd), GIT_CEILING_DIRECTORIES=str(tmp_path))
    env.pop("CI", None)
    # [M1] a test run under a gate (pre-push running the tests) must not see its
    # gates treated as nested gates; nor inherit a cache or lock setting. Both
    # spellings (current and former name) of each variable are removed.
    for name in (
        "ATELIER_NO_CACHE",
        "ATELIER_SANS_CACHE",
        "ATELIER_GATE_RUNNING",
        "ATELIER_PORTE_EN_COURS",
        "ATELIER_LOCK_TIMEOUT",
        "ATELIER_VERROU_DELAI",
    ):
        env.pop(name, None)
    return env


@pytest.fixture
def run_gate(gate_env):
    """run_gate(cwd, *args, env={...}, stdin_data=None) -> CompletedProcess.

    `env` completes the isolated environment; a None value removes the variable.
    """

    def _launch(cwd, *args, env=None, stdin_data=None):
        e = dict(gate_env)
        for k, v in (env or {}).items():
            if v is None:
                e.pop(k, None)
            else:
                e[k] = v
        return subprocess.run(
            ["bash", str(GATE), *args],
            check=False,
            cwd=cwd,
            env=e,
            input=stdin_data,
            stdin=None if stdin_data is not None else subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=120,
        )

    return _launch


@pytest.fixture
def counter(tmp_path):
    """Counter outside any work tree: (command that increments it, reading)."""

    class Counter:
        def __init__(self, name="counter"):
            self.path = tmp_path / name
            self.command = f"echo x >> '{self.path}'"

        def value(self):
            return len(self.path.read_text().splitlines()) if self.path.exists() else 0

    return Counter


@pytest.fixture
def restored_perms():
    """Applies chmods and undoes them on teardown, even if the test fails."""
    applied = []

    def _chmod(path, mode):
        applied.append((path, path.stat().st_mode & 0o777))
        path.chmod(mode)

    yield _chmod
    for path, mode in reversed(applied):
        if path.exists():
            path.chmod(mode)
