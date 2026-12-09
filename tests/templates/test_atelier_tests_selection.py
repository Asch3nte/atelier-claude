"""Characterisation of templates/atelier-tests.py: delta selection and matching.

Contract: the delta starts from the main branch (merge-base), counts commits,
index, changes and untracked files; each file is tied to the unit of the longest
prefix; `null` = no tests; `all_if` and an orphan file escalate to full; `ignore`
discards.

`CONF` uses the English keys (D2); the CLI tests below keep a manifest with the
former French keys (`complet`, `unites`, `branche_principale`): an existing
manifest stays valid.
"""

import re
import subprocess
import sys

import pytest

CONF = {
    "delta": "pytest -q {cibles}",
    "main_branch": "main",
    "units": {"src/": "tests/", "src/x/": "tests/x/", "docs2/": None},
    "all_if": ["pyproject.toml"],
    "ignore": ["*.md", "agents/"],
}


@pytest.fixture
def at(load):
    return load("templates/atelier-tests.py", "atelier_tests_sel")


@pytest.fixture
def in_repo(repo, monkeypatch):
    def _f(files=None):
        d = repo(files or {"src/a.py": "a\n", "src/x/b.py": "b\n", "README": "x\n"})
        monkeypatch.chdir(d)
        return d

    return _f


# ---------------------------------------------------------------- matches


@pytest.mark.parametrize(
    "path,pattern,expected",
    [
        ("agents/a.md", "agents/", True),
        ("x/agents/a.md", "agents/", False),  # directory prefix, not a substring
        ("docs/sub/a.md", "*.md", True),  # glob also tried on the bare name
        ("docs/a.txt", "docs/*.txt", True),
        ("a.txt", "docs/*.txt", False),
        ("pyproject.toml", "pyproject.toml", True),
        ("sub/pyproject.toml", "pyproject.toml", True),  # bare name
    ],
)
def test_matches(at, path, pattern, expected):
    assert at.matches(path, pattern) is expected


# ---------------------------------------------------------------- select


def test_nothing_changed_nothing_to_run(at, in_repo):
    in_repo()
    command, desc, escalation = at.select(CONF, None)
    assert command is None and escalation is None
    assert re.fullmatch(r"no file changed since main@[0-9a-f]{7}", desc)


def test_uncommitted_change_targets_its_unit(at, in_repo, write):
    d = in_repo()
    write(d, {"src/a.py": "changed\n"})
    command, desc, escalation = at.select(CONF, None)
    assert escalation is None
    assert command == "pytest -q tests/"
    assert re.fullmatch(r"1 file\(s\) since main@[0-9a-f]{7} → tests/", desc)


def test_branch_commits_count(at, in_repo, write, git):
    d = in_repo()
    git(d, "checkout", "-q", "-b", "batch")
    write(d, {"src/a.py": "committed on the branch\n"})
    git(d, "commit", "-qam", "batch")
    command, _, escalation = at.select(CONF, None)
    assert escalation is None and command == "pytest -q tests/"


def test_untracked_file_counts(at, in_repo, write):
    d = in_repo()
    write(d, {"src/new.py": "n\n"})
    assert at.select(CONF, None)[0] == "pytest -q tests/"


def test_longest_prefix_wins(at, in_repo, write):
    d = in_repo()
    write(d, {"src/x/b.py": "changed\n"})
    command, desc, _ = at.select(CONF, None)
    assert command == "pytest -q tests/x/"
    assert desc.endswith("→ tests/x/")


def test_targets_deduplicated_in_order(at, in_repo, write):
    d = in_repo({"src/a.py": "a\n", "src/c.py": "c\n", "src/x/b.py": "b\n"})
    write(d, {"src/a.py": "1\n", "src/c.py": "2\n", "src/x/b.py": "3\n"})
    command, desc, _ = at.select(CONF, None)
    assert command == "pytest -q tests/ tests/x/"
    assert desc.startswith("3 file(s) since ")


def test_null_unit_says_no_tests_and_runs_nothing(at, in_repo, write):
    d = in_repo()
    write(d, {"docs2/a.txt": "x\n"})
    command, desc, escalation = at.select(CONF, None)
    assert command is None and escalation is None
    assert desc.endswith("; no tests declared: docs2/")


def test_null_unit_with_another_target(at, in_repo, write):
    d = in_repo()
    write(d, {"docs2/a.txt": "x\n", "src/a.py": "m\n"})
    command, desc, _ = at.select(CONF, None)
    assert command == "pytest -q tests/"
    assert "no tests declared: docs2/ → tests/" in desc


def test_all_if_escalation(at, in_repo, write):
    d = in_repo()
    write(d, {"pyproject.toml": "[x]\n", "src/a.py": "m\n"})
    command, desc, escalation = at.select(CONF, None)
    assert command is None
    assert escalation == "pyproject.toml touched (all_if: pyproject.toml)"
    # B1: the origin of the files is part of the description (`since <base>`
    # or `given by --only`); never shown on escalation, where the reason is.
    assert re.fullmatch(r"since main@[0-9a-f]{7}", desc)


def test_orphan_escalation(at, in_repo, write):
    d = in_repo()
    write(d, {"elsewhere.py": "x\n", "src/a.py": "m\n"})
    command, _, escalation = at.select(CONF, None)
    assert command is None
    assert escalation == "file(s) tied to no unit: elsewhere.py"


def test_more_than_five_orphans_truncated(at, in_repo, write):
    d = in_repo()
    write(d, {f"o{i}.py": "x\n" for i in range(7)})
    escalation = at.select(CONF, None)[2]
    assert escalation == ("file(s) tied to no unit: o0.py, o1.py, o2.py, o3.py, o4.py …")


def test_ignore_discarded_glob_and_prefix(at, in_repo, write):
    d = in_repo()
    write(d, {"docs/sub/a.md": "x\n", "agents/z.txt": "y\n"})
    command, desc, escalation = at.select(CONF, None)
    # Ignored, they are neither orphans nor targets; they stay in the count.
    assert command is None and escalation is None
    assert desc.startswith("2 file(s) since main@")


def test_ignore_applies_before_all_if(at, in_repo, write):
    d = in_repo()
    conf = dict(CONF, all_if=["*.md"])
    write(d, {"note.md": "x\n"})
    assert at.select(conf, None)[2] is None


def test_delta_missing_escalation(at, in_repo, write):
    d = in_repo()
    write(d, {"src/a.py": "m\n"})
    conf = {k: v for k, v in CONF.items() if k != "delta"}
    assert at.select(conf, None)[2] == "tests.delta missing from the manifest"


def test_files_template_quotes_paths(at, in_repo, write):
    d = in_repo()
    write(d, {"src/a b.py": "x\n", "src/a.py": "m\n", "note.md": "ignore\n"})
    conf = dict(CONF, delta="lint {fichiers} -- {cibles}")
    assert at.select(conf, None)[0] == "lint 'src/a b.py' src/a.py -- tests/"


def test_since_explicit(at, in_repo, write, git):
    d = in_repo()
    first = git(d, "rev-parse", "HEAD")
    write(d, {"src/a.py": "m\n"})
    git(d, "commit", "-qam", "two")
    command, desc, _ = at.select(CONF, first)
    assert command == "pytest -q tests/"
    assert desc.startswith(f"1 file(s) since {first} ")


def test_nonexistent_since_refused_instead_of_losing_commits(at, in_repo, write, git, capsys):
    # [F1] a failing `git diff` returned « no file changed »: a false green.
    d = in_repo()
    git(d, "checkout", "-q", "-b", "batch")
    write(d, {"src/a.py": "m\n"})
    git(d, "commit", "-qam", "batch")
    with pytest.raises(SystemExit) as e:
        at.select(CONF, "nonexistent-ref")
    assert e.value.code == 2
    assert "nonexistent-ref" in capsys.readouterr().err


# ---------------------------------------------- [G4] no merge-base: escalation to full


@pytest.fixture
def cli(root):
    script = root / "templates" / "atelier-tests.py"

    def _cli(cwd, *args):
        return subprocess.run(
            [sys.executable, str(script), *args],
            check=False,
            cwd=cwd,
            capture_output=True,
            text=True,
        )

    return _cli


def flat_tests(branch="trunk", **kw):
    """Full and delta each leave their mark: one sees which one ran. Former keys."""
    conf = {
        "complet": "touch complet.txt",
        "delta": "touch delta.txt # {cibles}",
        "branche_principale": branch,
        "unites": {"src/": "tests/"},
    }
    conf.update(kw)
    return {k: v for k, v in conf.items() if v is not None}


def suites_tests(branch="trunk"):
    def s(name):
        return {
            "complet": f"touch complet-{name}.txt",
            "delta": f"touch delta-{name}.txt # {{cibles}}",
            "unites": {"src/": "tests/"},
        }

    return {"suites": {"A": s("A"), "B": s("B")}, "branche_principale": branch}


def brings(d, state, write, git):
    """`committed` and `clean` leave the tree clean: no file betrays the batch."""
    if state == "clean":
        return
    git(d, "checkout", "-q", "-b", "batch")
    write(d, {"src/a.py": "m\n"})
    if state == "committed":
        git(d, "commit", "-qam", "batch")


BATCH_STATES = ["clean", "changed", "committed"]


@pytest.mark.parametrize("state", BATCH_STATES)
def test_main_branch_not_found(cli, repo, write, git, state):
    # Starting from HEAD forgot the batch's commits: « nothing to run » on a committed batch.
    d = repo({"src/a.py": "a\n"}, manifest={"tests": flat_tests()})
    brings(d, state, write, git)
    r = cli(d, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "delta → FULL" in r.stdout and "'trunk'" in r.stdout, r.stdout
    assert "NOTHING TO RUN" not in r.stdout
    assert (d / "complet.txt").exists()
    assert not (d / "delta.txt").exists()


def test_main_branch_not_found_list(cli, repo, write, git):
    d = repo({"src/a.py": "a\n"}, manifest={"tests": flat_tests()})
    brings(d, "committed", write, git)
    r = cli(d, "delta", "--liste")
    assert r.returncode == 0, r.stderr
    command, selection = r.stdout.splitlines()
    assert command == "command: touch complet.txt"
    assert selection.startswith("selection: delta → FULL: ") and "'trunk'" in selection
    assert not (d / "complet.txt").exists()


@pytest.mark.parametrize("state", BATCH_STATES)
def test_main_branch_not_found_suites_form(cli, repo, write, git, state):
    d = repo({"src/a.py": "a\n"}, manifest={"tests": suites_tests()})
    brings(d, state, write, git)
    r = cli(d, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("delta → FULL") == 2, r.stdout
    assert r.stdout.count("'trunk'") == 2, r.stdout
    assert "NOTHING TO RUN" not in r.stdout
    for name in "AB":
        assert (d / f"complet-{name}.txt").exists()
        assert not (d / f"delta-{name}.txt").exists()


def test_main_branch_not_found_one_suite_requested(cli, repo, write, git):
    d = repo({"src/a.py": "a\n"}, manifest={"tests": suites_tests()})
    brings(d, "committed", write, git)
    r = cli(d, "delta", "--suite", "A")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "delta → FULL" in r.stdout and "'trunk'" in r.stdout, r.stdout
    assert (d / "complet-A.txt").exists()
    assert not (d / "complet-B.txt").exists()


@pytest.fixture
def shallow_clone(repo, write, git, tmp_path):
    """CI clone: only the batch's tip, whose parents are missing. `with_origin` adds
    main's tip: the reference exists, and merge-base fails all the same."""

    def _clone(tests, with_origin):
        o = repo({"src/a.py": "a\n"}, manifest={"tests": tests}, name="origin")
        git(o, "checkout", "-q", "-b", "batch")
        write(o, {"src/a.py": "m\n"})
        git(o, "commit", "-qam", "batch")
        c = tmp_path / "clone"
        url = f"file://{o}"
        git(tmp_path, "clone", "-q", "--depth", "1", "--branch", "batch", url, str(c))
        if with_origin:
            git(c, "fetch", "-q", "--depth", "1", "origin", "main:refs/remotes/origin/main")
        return c

    return _clone


@pytest.mark.parametrize("with_origin", [True, False], ids=["origin-no-ancestor", "origin-missing"])
def test_shallow_clone_escalation(cli, shallow_clone, with_origin):
    c = shallow_clone(flat_tests(branch="main"), with_origin)
    r = cli(c, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "delta → FULL" in r.stdout and "'main'" in r.stdout, r.stdout
    assert "NOTHING TO RUN" not in r.stdout
    assert (c / "complet.txt").exists()


@pytest.mark.parametrize("with_origin", [True, False], ids=["origin-no-ancestor", "origin-missing"])
def test_shallow_clone_suites_form_escalation(cli, shallow_clone, with_origin):
    c = shallow_clone(suites_tests(branch="main"), with_origin)
    r = cli(c, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("delta → FULL") == 2, r.stdout
    assert r.stdout.count("'main'") == 2, r.stdout
    assert (c / "complet-A.txt").exists() and (c / "complet-B.txt").exists()


def test_escalation_takes_full_fallback(cli, repo, write, git):
    m = {"tests": flat_tests(complet=None), "commandes": {"test": "touch fallback.txt"}}
    d = repo({"src/a.py": "a\n"}, manifest=m)
    brings(d, "committed", write, git)
    r = cli(d, "delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "delta → FULL" in r.stdout and "'trunk'" in r.stdout, r.stdout
    assert (d / "fallback.txt").exists()


@pytest.mark.parametrize("listing", [[], ["--liste"]], ids=["run", "list"])
@pytest.mark.parametrize(
    "commands",
    [{}, {"test": "python3 .githooks/atelier-tests.py complet"}],
    ids=["no-fallback", "looping-fallback"],
)
def test_escalation_without_full_nor_fallback_exit_2(cli, repo, write, git, commands, listing):
    m = {"tests": flat_tests(complet=None), "commandes": commands}
    d = repo({"src/a.py": "a\n"}, manifest=m)
    brings(d, "committed", write, git)
    r = cli(d, "delta", *listing)
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert "Traceback" not in r.stderr
    assert len(r.stderr.strip().splitlines()) == 1, r.stderr
    assert "full" in r.stderr
    assert "NOTHING TO RUN" not in r.stdout
    assert not (d / "delta.txt").exists()


def test_explicit_since_without_main_branch_does_not_escalate(cli, repo, write, git):
    # The base is given: the missing main branch does not matter.
    d = repo({"src/a.py": "a\n"}, manifest={"tests": flat_tests()})
    brings(d, "committed", write, git)
    r = cli(d, "delta", "--depuis", "HEAD~1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "FULL" not in r.stdout
    assert (d / "delta.txt").exists()
    assert not (d / "complet.txt").exists()


def test_fallback_on_origin(at, in_repo, write, git):
    d = in_repo()
    git(d, "update-ref", "refs/remotes/origin/trunk", "HEAD")
    write(d, {"src/a.py": "m\n"})
    desc = at.select(dict(CONF, main_branch="trunk"), None)[1]
    assert re.match(r"1 file\(s\) since origin/trunk@[0-9a-f]{7} ", desc)


def test_main_branch_defaults_to_main(at, in_repo):
    in_repo()
    conf = {k: v for k, v in CONF.items() if k != "main_branch"}
    assert at.select(conf, None)[1].startswith("no file changed since main@")


# ---------------------------------------------- [G3] rename: origin and arrival

UNITS_AB = {"a/": "tests/a/", "b/": "tests/b/"}
LONG = "one\ntwo\nthree\nfour\nfive\nsix\n"


def renamed(d, write, git, origin, arrival, state, touched_up):
    git(d, "checkout", "-q", "-b", "batch")
    (d / arrival).parent.mkdir(parents=True, exist_ok=True)
    git(d, "mv", origin, arrival)
    if touched_up:  # similar enough for git to still see a rename
        write(d, {arrival: LONG + "seven\n"})
        git(d, "add", arrival)
    if state == "committed":
        git(d, "commit", "-qm", "rename")


@pytest.mark.parametrize("touched_up", [False, True], ids=["pure", "touched-up"])
@pytest.mark.parametrize("state", ["indexed", "committed"])
def test_rename_between_units_runs_two(at, in_repo, write, git, state, touched_up):
    d = in_repo({"a/f.py": LONG, "b/g.py": "g\n"})
    renamed(d, write, git, "a/f.py", "b/f.py", state, touched_up)
    command = at.select(dict(CONF, units=UNITS_AB), None)[0]
    assert sorted(command.split()[2:]) == ["tests/a/", "tests/b/"], command


def test_rename_to_unit_without_tests_runs_origin(at, in_repo, write, git):
    d = in_repo({"src/f.py": LONG})
    renamed(d, write, git, "src/f.py", "docs2/f.py", "indexed", False)
    assert at.select(CONF, None)[0] == "pytest -q tests/"


def test_rename_between_units_suites_form_runs_two(cli, repo, write, git):
    def s(unit):
        return {"complet": "true", "delta": "true {cibles}", "unites": {unit: "t/" + unit}}

    m = {"tests": {"suites": {"A": s("a/"), "B": s("b/")}, "branche_principale": "main"}}
    d = repo({"a/f.py": LONG, "b/g.py": "g\n"}, manifest=m)
    renamed(d, write, git, "a/f.py", "b/f.py", "committed", False)
    r = cli(d, "delta", "--liste")
    assert r.returncode == 0, r.stderr
    assert "command  [A]: true t/a/" in r.stdout.splitlines()
    assert "command  [B]: true t/b/" in r.stdout.splitlines()


# ---------------------------------------------- [F7] names git puts between quotes

NAMES = [
    pytest.param("src/é.py", id="non-ascii"),
    pytest.param("src/日本語/ü.py", id="non-ascii-dir"),
    pytest.param("src/a b.py", id="space"),
    pytest.param('src/a"b.py', id="quote"),
    pytest.param("src/a\nb.py", id="line-break"),
    pytest.param("src/a\\b.py", id="backslash"),
]


@pytest.mark.parametrize("quote_path", ["true", "false"])
@pytest.mark.parametrize("state", ["tracked", "new", "indexed"])
@pytest.mark.parametrize("name", NAMES)
def test_name_tied_to_its_unit_without_escalation(at, in_repo, write, git, name, state, quote_path):
    d = in_repo({"src/a.py": "a\n", name: "x\n"} if state == "tracked" else None)
    git(d, "config", "core.quotePath", quote_path)
    write(d, {name: "changed\n"})
    if state == "indexed":
        git(d, "add", "--", name)
    assert at.touched_files("main") == [name]
    command, _, escalation = at.select(CONF, None)
    assert escalation is None
    assert command == "pytest -q tests/"


@pytest.mark.parametrize("quote_path", ["true", "false"])
def test_non_ascii_name_tied_to_longest_prefix_unit(at, in_repo, write, git, quote_path):
    d = in_repo()
    git(d, "config", "core.quotePath", quote_path)
    write(d, {"src/x/é.py": "x\n"})
    assert at.select(CONF, None)[0] == "pytest -q tests/x/"


@pytest.mark.parametrize("quote_path", ["true", "false"])
def test_non_ascii_name_discarded_by_ignore(at, in_repo, write, git, quote_path):
    d = in_repo()
    git(d, "config", "core.quotePath", quote_path)
    write(d, {"é è/note à lire.md": "x\n"})
    command, _, escalation = at.select(CONF, None)
    assert (command, escalation) == (None, None)


@pytest.mark.parametrize("quote_path", ["true", "false"])
def test_non_ascii_name_without_unit_still_escalates(at, in_repo, write, git, quote_path):
    # The escalation stays due when the file really has no unit.
    d = in_repo()
    git(d, "config", "core.quotePath", quote_path)
    write(d, {"elsewhere/é.py": "x\n"})
    assert "elsewhere/é.py" in at.select(CONF, None)[2]


# ------------------------------------------------- [H3] submodule ignore=all


def test_h3_bump_of_ignore_all_submodule_is_not_nothing_to_run(at, in_repo, git, repo):
    sub = repo({"s.txt": "1\n"}, name="upstream")
    d = in_repo({"src/a.py": "a\n"})
    # The `file` protocol is refused by default: it must be allowed to mount the submodule.
    git(d, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "src/sub")
    git(d, "config", "-f", ".gitmodules", "submodule.src/sub.ignore", "all")
    git(d, "config", "submodule.src/sub.ignore", "all")
    git(d, "add", "-A")
    git(d, "commit", "-qm", "add submodule")
    git(d, "checkout", "-q", "-b", "batch")
    (d / "src" / "sub" / "s.txt").write_text("1\n2\n")
    git(d / "src" / "sub", "commit", "-qam", "bump")
    # `git add` ignores a submodule with ignore=all: the gitlink is set by hand.
    sha = git(d / "src" / "sub", "rev-parse", "HEAD")
    git(d, "update-index", "--cacheinfo", f"160000,{sha},src/sub")
    git(d, "commit", "-qm", "bump")
    command, desc, escalation = at.select(CONF, None)
    assert command is not None or escalation is not None, desc
    assert "no file changed" not in desc
