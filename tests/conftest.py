"""Shared fixtures of the atelier characterisation tests.

The scripts under test rely on git and on the current directory. Each test works
in a throwaway git repository under `tmp_path`, with a neutralised git
environment: git hooks (pre-commit) export GIT_DIR / GIT_INDEX_FILE, which would
point at the real repository instead of the throwaway one.
"""

import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch, tmp_path):
    for key in list(os.environ):
        if key.startswith("GIT_") or key == "CI":
            monkeypatch.delenv(key, raising=False)
    # [M1] run by a gate (pre-push), the suite inherits these variables: the
    # tests' gates would think they are nested (neither lock nor cache).
    for name in ("ATELIER_GATE_RUNNING", "ATELIER_PORTE_EN_COURS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "test")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "test@example.invalid")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "test")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "test@example.invalid")
    # The guards fall back on os.getcwd(): never the real repository.
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def root():
    return ROOT


@pytest.fixture
def load():
    """Imports a script by its path (dashed names cannot be imported)."""

    def _load(relative, name):
        spec = importlib.util.spec_from_file_location(name, ROOT / relative)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    return _load


def _git(path, *args):
    r = subprocess.run(["git", *args], check=False, cwd=path, capture_output=True, text=True)
    assert r.returncode == 0, f"git {args}: {r.stderr}"
    return r.stdout.strip()


@pytest.fixture
def git():
    return _git


@pytest.fixture
def repo(tmp_path):
    """Creates a throwaway git repository on `main`, with a first commit.

    repo(files={path: content}, manifest=dict|str|None) -> Path
    """

    def _repo(files=None, manifest=None, name="repo"):
        d = tmp_path / name
        d.mkdir()
        _git(d, "init", "-q", "-b", "main")
        if manifest is not None:
            (d / ".claude").mkdir()
            txt = manifest if isinstance(manifest, str) else json.dumps(manifest)
            (d / ".claude" / "project.json").write_text(txt)
        write_files(d, files or {"README": "throwaway repository\n"})
        _git(d, "add", "-A")
        _git(d, "commit", "-q", "-m", "initial")
        return d

    return _repo


def write_files(root, files):
    for path, content in files.items():
        p = Path(root) / path
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content)


@pytest.fixture
def write():
    return write_files
