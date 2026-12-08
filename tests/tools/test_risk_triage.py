"""Characterisation of tools/risk-triage.py.

Contract: level 0/1/2 and adversarial-pass budget (2, or 3 if concurrency/time
combine with third-party-input/invariant) from the added lines of production code
(tests, comments, non-code, test modules ignored) and the manifest's
`risk_zones`; exit 0, or 2 if git or the manifest fail. The former French manifest
keys and signal values are still read; both spellings of a key at once is a
manifest error (exit 2), never a silent choice.
"""

import os
import subprocess
import sys

import pytest

N0 = "level 0 — the gates only — adversarial passes: 0"


@pytest.fixture
def triage(root):
    script = root / "tools" / "risk-triage.py"

    def _triage(cwd, *args):
        return subprocess.run(
            [sys.executable, str(script), *args],
            check=False,
            cwd=cwd,
            capture_output=True,
            text=True,
        )

    return _triage


@pytest.fixture
def project(repo):
    def _project(manifest=None):
        return repo({"src/a.rs": "fn a() {}\n", "README": "x\n"}, manifest=manifest)

    return _project


def lines(r):
    assert r.returncode == 0, r.stderr
    return r.stdout.splitlines()


def test_nothing_added(triage, project):
    assert lines(triage(project(), "--base", "HEAD")) == [N0]


def test_level_2_concurrency(triage, project, write):
    d = project()
    write(d, {"src/a.rs": "fn a() {}\nlet m = Mutex::new(0);\n"})
    assert lines(triage(d, "--base", "HEAD")) == [
        "level 2 — normal review, then adversarial — adversarial passes: 2",
        "  [2] concurrency (1)",
        "      src/a.rs:2  Mutex",
    ]


def test_aggravating_budget_3(triage, project, write):
    d = project()
    write(d, {"src/a.rs": "fn a() {}\nlet m = Mutex::new(0);\nlet s = TcpStream::connect(x);\n"})
    output = lines(triage(d, "--base", "HEAD"))
    assert output[0] == "level 2 — normal review, then adversarial — adversarial passes: 3"
    # Sort: level descending, then name.
    assert [s for s in output if s.startswith("  [")] == [
        "  [2] concurrency (1)",
        "  [2] third-party-input (1)",
    ]


def test_level_1(triage, project, write):
    d = project()
    write(d, {"src/a.rs": "fn a() {}\nlet v = x.unwrap();\n"})
    assert lines(triage(d, "--base", "HEAD")) == [
        "level 1 — normal review — adversarial passes: 0",
        "  [1] panic (1)",
        "      src/a.rs:2  .unwrap()",
    ]


@pytest.mark.parametrize(
    "files",
    [
        {"tests/t.rs": "Mutex\n"},
        {"src/a_test.go": "Mutex\n"},
        {"src/conftest.py": "Mutex\n"},
        {"docs/a.md": "Mutex\n"},
        {"src/a.rs": "fn a() {}\n// Mutex in a comment\n"},
        {"src/a.rs": "fn a() {}\n#[cfg(test)]\nmod tests {\n  Mutex\n}\n"},
    ],
)
def test_ignored(triage, project, write, files):
    d = project()
    write(d, files)
    assert lines(triage(d, "--base", "HEAD")) == [N0]


def test_untracked_file_numbered_from_1(triage, project, write):
    d = project()
    write(d, {"src/new.py": "x = 1\nexcept Exception:\n"})
    assert "      src/new.py:2  except Exception" in lines(triage(d, "--base", "HEAD"))


def test_deleted_file(triage, project, git):
    d = project()
    git(d, "rm", "-q", "src/a.rs")
    assert lines(triage(d, "--base", "HEAD")) == [N0]


def test_three_occurrences_except_all(triage, project, write):
    d = project()
    write(d, {"src/a.rs": "fn a() {}\n" + "x.unwrap();\n" * 5})
    short = lines(triage(d, "--base", "HEAD"))
    assert "  [1] panic (5)" in short
    assert sum(1 for s in short if s.startswith("      src/a.rs:")) == 3
    everything = lines(triage(d, "--base", "HEAD", "--all"))
    assert sum(1 for s in everything if s.startswith("      src/a.rs:")) == 5


def test_manifest_risk_zone(triage, project, write):
    m = {
        "zones_de_risque": [
            {"chemins": ["src/*"], "signaux": ["invariant"], "raison": "because"},
            {"chemins": ["src/*"], "niveau": 1, "raison": "no signals"},
            {"chemins": ["autre/*"], "signaux": ["jamais"]},
        ]
    }
    d = project(manifest=m)
    write(d, {"src/a.rs": "fn a() {}\nlet x = 1;\n"})
    assert lines(triage(d, "--base", "HEAD")) == [
        "level 2 — normal review, then adversarial — adversarial passes: 2",
        "  [2] invariant (1)",
        "      src/a.rs  because",
        "  [1] zone (1)",
        "      src/a.rs  no signals",
    ]


def test_zone_without_production_line(triage, project, write):
    d = project(manifest={"zones_de_risque": [{"chemins": ["src/*"], "signaux": ["invariant"]}]})
    write(d, {"src/a.rs": "fn a() {}\n// comment\n"})
    assert lines(triage(d, "--base", "HEAD")) == [N0]


def test_zone_invariant_and_time_budget_3(triage, project, write):
    d = project(manifest={"zones_de_risque": [{"chemins": ["src/*"], "signaux": ["invariant"]}]})
    write(d, {"src/a.rs": "fn a() {}\nsleep(1);\n"})
    assert lines(triage(d, "--base", "HEAD"))[0].endswith("adversarial passes: 3")


def test_default_base_origin_manifest_branch(triage, project, write, git):
    d = project(manifest={"tests": {"branche_principale": "trunk"}})
    git(d, "update-ref", "refs/remotes/origin/trunk", "HEAD")
    write(d, {"src/a.rs": "fn a() {}\nx.unwrap();\n"})
    assert lines(triage(d))[0] == "level 1 — normal review — adversarial passes: 0"


def test_without_origin_exit_2(triage, project):
    r = triage(project())
    assert r.returncode == 2
    assert r.stderr.startswith("risk-triage: git merge-base origin/main HEAD: ")


def test_unknown_base_exit_2(triage, project):
    r = triage(project(), "--base", "nowhere")
    assert r.returncode == 2
    assert "Traceback" not in r.stderr
    error = r.stderr.strip().splitlines()
    assert len(error) == 1, r.stderr
    assert error[0].startswith("risk-triage: ") and "nowhere" in error[0]
    assert r.stdout == ""


@pytest.fixture
def project_committed_zone(project, write, git):
    """Repo whose 2nd commit touches a level 2 zone (Mutex)."""
    d = project()
    git(d, "checkout", "-q", "-b", "lot")  # `main` stays the starting point of the lot
    write(d, {"src/a.rs": "fn a() {}\nlet m = Mutex::new(0);\n"})
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "zone")
    return d


@pytest.mark.parametrize("base", ["src/a.rs", "--cached", "--", "nowhere"])
def test_non_reference_base_exit_2(triage, project_committed_zone, base):
    # [G9] a base that is not a reference (tracked file, option, `--`,
    # nonexistent) is an input error: never a silent level 0.
    r = triage(project_committed_zone, "--base", base)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "Traceback" not in r.stderr
    error = r.stderr.strip().splitlines()
    assert len(error) == 1, r.stderr
    assert error[0].startswith("risk-triage: ") and base in error[0]
    assert "level" not in r.stdout


@pytest.mark.parametrize("base", ["main", "HEAD~1"])
def test_valid_base_zone_level(triage, project_committed_zone, base):
    output = lines(triage(project_committed_zone, "--base", base))
    assert output[0] == "level 2 — normal review, then adversarial — adversarial passes: 2"


def test_unreadable_manifest_exit_2(triage, project):
    r = triage(project(manifest="{oops"), "--base", "HEAD")
    assert r.returncode == 2
    assert r.stderr.startswith("risk-triage: ")
    assert r.stdout == ""


@pytest.mark.parametrize("text", ["[]", "null", "3", '"x"'])
def test_non_object_manifest(triage, project, text):
    # [F2] input-error convention: code 2, one line, no traceback.
    r = triage(project(manifest=text), "--base", "HEAD")
    assert r.returncode == 2
    assert "Traceback" not in r.stderr
    assert len(r.stderr.strip().splitlines()) == 1
    assert r.stderr.startswith("risk-triage: unreadable manifest")
    assert r.stdout == ""


@pytest.mark.parametrize("args", [["--unknown"], ["--base"]])
def test_usage_exit_2(triage, project, args):
    r = triage(project(), *args)
    assert r.returncode == 2
    assert r.stderr.startswith("    risk-triage.py [--base REV] [--all]\n")
    assert r.stdout == ""


# ------------------------------------------------- [G2] names that git puts in quotes

N2 = "level 2 — normal review, then adversarial — adversarial passes: 2"
ZONE = {
    "zones_de_risque": [{"chemins": ["src/*"], "signaux": ["invariant"], "raison": "sensitive"}]
}
NON_UTF8 = os.fsdecode(b"src/\xff.py")
NAMES = [
    pytest.param("src/é.py", id="non-ascii"),
    pytest.param("src/a b.py", id="space"),
    pytest.param('src/a"b.py', id="quote"),
    pytest.param("src/a\\b.py", id="backslash"),
    pytest.param("src/a\nb.py", id="newline"),
    pytest.param("src/[ab].py", id="glob-class"),
    pytest.param("src/*.py", id="glob-star"),
    pytest.param(NON_UTF8, id="non-utf8"),
]


def shown(name):
    """What the output can show of the name: the invalid byte is replaced."""
    return name.encode("utf-8", "replace").decode()


def zone_hit(r, name):
    assert lines(r)[0] == N2
    assert "  [2] invariant (1)" in r.stdout, r.stdout
    assert f"      {shown(name)}  sensitive" in r.stdout, r.stdout


@pytest.mark.parametrize("quote_path", ["true", "false"])
@pytest.mark.parametrize("state", ["tracked", "new", "indexed"])
@pytest.mark.parametrize("name", NAMES)
def test_name_in_a_zone_counts_at_level_2(triage, repo, write, git, name, state, quote_path):
    f = {"src/a.py": "a = 1\n"}
    if state == "tracked":
        f[name] = "x = 1\n"
    d = repo(f, manifest=ZONE)
    git(d, "config", "core.quotePath", quote_path)
    write(d, {name: "x = 1\ny = 2\n"})
    if state == "indexed":
        git(d, "add", "-A")
    zone_hit(triage(d, "--base", "HEAD"), name)


@pytest.mark.parametrize("state", ["tracked", "new"])
@pytest.mark.parametrize("name", ["src/latin.py", NON_UTF8], ids=["ascii-name", "non-utf8-name"])
def test_non_utf8_content_counts_and_keeps_its_lines(triage, repo, write, git, name, state):
    d = repo({name: "x = 1\n"} if state == "tracked" else {"src/a.py": "a\n"})
    write(d, {name: b"x = 1\nm = Mutex() # \xff\n"})
    r = triage(d, "--base", "HEAD")
    assert lines(r)[0] == N2
    assert f"      {shown(name)}:2  Mutex" in r.stdout, r.stdout


@pytest.mark.parametrize("state", ["indexed", "committed"])
@pytest.mark.parametrize(
    "origin, target",
    [
        pytest.param("src/é.py", "src/ü.py", id="within-zone"),
        pytest.param("hors/é.py", "src/é.py", id="into-zone"),
        pytest.param("src/a.py", "src/b.py", id="ascii"),
    ],
)
def test_pure_rename_counts(triage, repo, git, origin, target, state):
    d = repo({origin: "x = 1\ny = 2\nz = 3\n"}, manifest=ZONE)
    base = git(d, "rev-parse", "HEAD")
    (d / target).parent.mkdir(exist_ok=True)
    git(d, "mv", origin, target)
    if state == "committed":
        git(d, "commit", "-qm", "rename")
    zone_hit(triage(d, "--base", base), target)


def test_pattern_shaped_name_does_not_pick_up_its_neighbours(triage, repo, write):
    # Read as a pattern, `src/[ab].py` would also take the lines of `src/a.py`.
    d = repo({"src/[ab].py": "x = 1\n", "src/a.py": "a = 1\n"})
    write(d, {"src/[ab].py": "x = 1\ny = 2\n", "src/a.py": "a = 1\nm = Mutex()\n"})
    r = triage(d, "--base", "HEAD")
    assert "  [2] concurrency (1)" in r.stdout, r.stdout
    assert "      src/a.py:2  Mutex" in r.stdout, r.stdout


def test_deletion_does_not_count(triage, repo, git):
    d = repo({"src/é.py": "x = 1\n"}, manifest=ZONE)
    git(d, "rm", "-q", "src/é.py")
    assert lines(triage(d, "--base", "HEAD")) == [N0]


def test_removed_lines_alone_do_not_count(triage, repo, write):
    d = repo({"src/é.py": "x = 1\ny = 2\n"}, manifest=ZONE)
    write(d, {"src/é.py": "x = 1\n"})
    assert lines(triage(d, "--base", "HEAD")) == [N0]


def test_added_line_that_looks_like_a_header(triage, repo, write):
    # In the patch it starts with `+++ `: neither a file nor a lost line.
    d = repo({"src/a.rs": "fn a() {}\n"})
    write(d, {"src/a.rs": "fn a() {}\n++ b/Mutex\n"})
    assert "      src/a.rs:2  Mutex" in triage(d, "--base", "HEAD").stdout


def test_paths_reread_from_a_subfolder(triage, repo, write):
    # `-z` returns paths from the root, each one's diff starts from the current folder.
    d = repo({"src/a.rs": "fn a() {}\n"})
    write(d, {"src/a.rs": "fn a() {}\nlet m = Mutex::new(0);\n"})
    assert "      src/a.rs:2  Mutex" in triage(d / "src", "--base", "HEAD").stdout


# ------------------------------------------------- [H1-H3] environment and non-text diff


def test_h1_literal_pathspecs_in_the_environment(triage, repo, write, monkeypatch):
    # GIT_LITERAL_PATHSPECS=1 breaks `:(top,literal)`; the path must never be lost.
    monkeypatch.setenv("GIT_LITERAL_PATHSPECS", "1")
    d = repo({"src/é.py": "x = 1\n", "src/a.py": "a = 1\n"}, manifest=ZONE)
    write(d, {"src/é.py": "x = 1\ny = 2\n"})
    zone_hit(triage(d, "--base", "HEAD"), "src/é.py")


def test_h1_latin1_locale_non_ascii_name(triage, repo, write, monkeypatch):
    monkeypatch.setenv("LC_ALL", "en_US.ISO-8859-1")
    monkeypatch.setenv("LANG", "en_US.ISO-8859-1")
    d = repo({"src/é.py": "x = 1\n"}, manifest=ZONE)
    write(d, {"src/é.py": "x = 1\ny = 2\n"})
    r = triage(d, "--base", "HEAD")
    # Under this locale the em dash of the header is not encodable: the level is kept.
    assert r.returncode == 0, r.stderr
    assert "adversarial passes: 2" in r.stdout, r.stdout
    assert "  [2] invariant (1)" in r.stdout, r.stdout
    assert "src/é.py  sensitive" in r.stdout, r.stdout


def _zone_counts(r):
    assert lines(r)[0] == N2, r.stdout
    assert "      src/f.py  sensitive" in r.stdout, r.stdout


@pytest.mark.parametrize(
    "old, new",
    [
        pytest.param(b"\x00\x01\x02\n", b"\x00\x01\x02\x03\n", id="binary"),
        pytest.param("a\n".encode("utf-16"), "a\nb\n".encode("utf-16"), id="utf-16"),
    ],
)
def test_h2_fichier_suivi_non_textuel_dans_une_zone_counts(triage, repo, write, old, new):
    d = repo({"src/f.py": old}, manifest=ZONE)
    write(d, {"src/f.py": new})
    _zone_counts(triage(d, "--base", "HEAD"))


@pytest.mark.parametrize("setting", ["external", "diff-attribute", "textconv", "env"])
def test_h2_diff_drivers_do_not_make_the_file_vanish(
    triage, repo, write, git, tmp_path, monkeypatch, setting
):
    tool = tmp_path / "mute.sh"
    tool.write_text("#!/bin/sh\nexit 0\n")
    tool.chmod(0o755)
    d = repo({"src/f.py": "a\n"}, manifest=ZONE)
    if setting == "external":
        git(d, "config", "diff.external", str(tool))
    elif setting == "diff-attribute":
        (d / ".gitattributes").write_text("*.py -diff\n")
    elif setting == "textconv":
        (d / ".gitattributes").write_text("*.py diff=mute\n")
        git(d, "config", "diff.mute.textconv", "true")
    else:
        monkeypatch.setenv("GIT_EXTERNAL_DIFF", str(tool))
    write(d, {"src/f.py": "a\nb\n"})
    _zone_counts(triage(d, "--base", "HEAD"))


@pytest.fixture
def repo_with_submodule(repo, git, tmp_path):
    """Repo with `vendor/sub.py` (code suffix: otherwise the zone does not count a non-code file) as an ignore=all submodule, whose bump is committed."""

    def _f():
        sub = repo({"s.txt": "1\n"}, name="upstream")
        zone = {
            "zones_de_risque": [
                {"chemins": ["vendor/*"], "signaux": ["invariant"], "raison": "sensitive"}
            ]
        }
        d = repo({"README": "x\n"}, manifest=zone, name="parent")
        git(
            d,
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            "-q",
            str(sub),
            "vendor/sub.py",
        )
        git(d, "config", "-f", ".gitmodules", "submodule.vendor/sub.py.ignore", "all")
        git(d, "config", "submodule.vendor/sub.py.ignore", "all")
        git(d, "add", "-A")
        git(d, "commit", "-qm", "add submodule")
        git(d, "checkout", "-q", "-b", "lot")
        sub_dir = d / "vendor" / "sub.py"
        (sub_dir / "s.txt").write_text("1\n2\n")
        git(sub_dir, "commit", "-qam", "bump")
        # `git add` ignores an ignore=all submodule: the gitlink is set by hand.
        sha = git(d / "vendor" / "sub.py", "rev-parse", "HEAD")
        git(d, "update-index", "--cacheinfo", f"160000,{sha},vendor/sub.py")
        git(d, "commit", "-qm", "submodule bump")
        return d

    return _f


def test_h3_ignore_all_submodule_bump_counts_in_triage(triage, repo_with_submodule):
    d = repo_with_submodule()
    r = triage(d, "--base", "main")
    assert lines(r)[0] == N2, r.stdout
    assert "      vendor/sub.py  sensitive" in r.stdout, r.stdout


# ------------------------------------------------- [D2] manifest keys: new, former, both

LEVEL_2 = "level 2 — normal review, then adversarial — adversarial passes: 2"


def test_d2_new_keys(triage, project, write):
    m = {
        "risk_zones": [
            {"paths": ["src/*"], "signals": ["invariant"], "reason": "because"},
            {"paths": ["src/*"], "level": 1, "reason": "no signals"},
            {"paths": ["other/*"], "signals": ["never"]},
        ]
    }
    d = project(manifest=m)
    write(d, {"src/a.rs": "fn a() {}\nlet x = 1;\n"})
    assert lines(triage(d, "--base", "HEAD")) == [
        LEVEL_2,
        "  [2] invariant (1)",
        "      src/a.rs  because",
        "  [1] zone (1)",
        "      src/a.rs  no signals",
    ]


def test_d2_new_keys_defaults(triage, project, write):
    # Absent keys keep their defaults: signals -> "zone", level -> 2.
    d = project(manifest={"risk_zones": [{"paths": ["src/*"]}]})
    write(d, {"src/a.rs": "fn a() {}\nlet x = 1;\n"})
    assert lines(triage(d, "--base", "HEAD"))[:2] == [LEVEL_2, "  [2] zone (1)"]


def test_d2_new_keys_budget_3(triage, project, write):
    d = project(manifest={"risk_zones": [{"paths": ["src/*"], "signals": ["invariant"]}]})
    write(d, {"src/a.rs": "fn a() {}\nsleep(1);\n"})
    assert lines(triage(d, "--base", "HEAD"))[0].endswith("adversarial passes: 3")


def test_d2_new_and_former_zones_give_the_same_output(triage, repo, write):
    new = {"risk_zones": [{"paths": ["src/*"], "signals": ["invariant"], "reason": "r"}]}
    former = {"zones_de_risque": [{"chemins": ["src/*"], "signaux": ["invariant"], "raison": "r"}]}
    outputs = []
    for name, m in (("new", new), ("former", former)):
        d = repo({"src/a.rs": "fn a() {}\n"}, manifest=m, name=name)
        write(d, {"src/a.rs": "fn a() {}\nlet x = 1;\n"})
        outputs.append(triage(d, "--base", "HEAD").stdout)
    assert outputs[0] == outputs[1] != ""


def test_d2_main_branch_new_key(triage, project, write, git):
    d = project(manifest={"tests": {"main_branch": "trunk"}})
    git(d, "update-ref", "refs/remotes/origin/trunk", "HEAD")
    write(d, {"src/a.rs": "fn a() {}\nx.unwrap();\n"})
    assert lines(triage(d))[0] == "level 1 — normal review — adversarial passes: 0"


@pytest.mark.parametrize(
    "manifest, both",
    [
        pytest.param(
            {
                "risk_zones": [{"paths": ["src/*"]}],
                "zones_de_risque": [{"chemins": ["src/*"]}],
            },
            "risk_zones",
            id="zones",
        ),
        pytest.param(
            {"risk_zones": [{"paths": ["src/*"], "chemins": ["src/*"]}]},
            "paths",
            id="paths",
        ),
        pytest.param(
            {"risk_zones": [{"paths": ["src/*"], "signals": ["time"], "signaux": ["temps"]}]},
            "signals",
            id="signals",
        ),
        pytest.param(
            {"risk_zones": [{"paths": ["src/*"], "reason": "a", "raison": "b"}]},
            "reason",
            id="reason",
        ),
        pytest.param(
            {"risk_zones": [{"paths": ["src/*"], "level": 1, "niveau": 1}]},
            "level",
            id="level",
        ),
        pytest.param(
            {"tests": {"main_branch": "a", "branche_principale": "b"}},
            "main_branch",
            id="main-branch",
        ),
    ],
)
def test_d2_both_spellings_is_a_manifest_error(triage, project, write, manifest, both):
    d = project(manifest=manifest)
    write(d, {"src/a.rs": "fn a() {}\nlet m = Mutex::new(0);\n"})
    r = triage(d, "--base", "HEAD")
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "Traceback" not in r.stderr
    assert r.stdout == ""
    error = r.stderr.strip().splitlines()
    assert len(error) == 1, r.stderr
    assert error[0].startswith("risk-triage: manifest error")
    assert both in error[0]


@pytest.mark.parametrize("extra", [[], ["--base", "HEAD"]])
def test_d2_main_branch_both_spellings_refused_with_or_without_base(triage, project, write, extra):
    d = project(manifest={"tests": {"main_branch": "a", "branche_principale": "b"}})
    write(d, {"src/a.rs": "fn a() {}\nlet m = Mutex::new(0);\n"})
    r = triage(d, *extra)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert r.stdout == ""
    assert r.stderr.startswith("risk-triage: manifest error")


@pytest.mark.parametrize(
    "former, new",
    [
        ("entree-tierce", "third-party-input"),
        ("temps", "time"),
        ("concurrence", "concurrency"),
        ("ressource", "resource"),
        ("etat-externe", "external-state"),
        ("memoire", "memory"),
        ("protocole", "protocol"),
        ("panique", "panic"),
        ("plateforme", "platform"),
        ("journal", "logging"),
    ],
)
@pytest.mark.parametrize("spelling", ["former", "new"])
def test_d2_signal_values_both_spellings_print_the_english_name(
    triage, project, write, former, new, spelling
):
    d = project(
        manifest={
            "risk_zones": [
                {"paths": ["src/*"], "signals": [former if spelling == "former" else new]}
            ]
        }
    )
    write(d, {"src/a.rs": "fn a() {}\nlet x = 1;\n"})
    output = lines(triage(d, "--base", "HEAD"))
    assert f"  [2] {new} (1)" in output
    assert not any(former in s for s in output if former != new and s.startswith("  ["))


@pytest.mark.parametrize("signal", ["invariant", "silence", "conversion"])
def test_d2_unchanged_signal_values(triage, project, write, signal):
    d = project(manifest={"risk_zones": [{"paths": ["src/*"], "signals": [signal]}]})
    write(d, {"src/a.rs": "fn a() {}\nlet x = 1;\n"})
    assert f"  [2] {signal} (1)" in lines(triage(d, "--base", "HEAD"))


@pytest.mark.parametrize(
    "signals",
    [
        ["time", "invariant"],
        ["temps", "invariant"],
        ["concurrency", "third-party-input"],
        ["concurrence", "entree-tierce"],
    ],
)
def test_d2_aggravating_pairs_hold_for_both_spellings(triage, project, write, signals):
    d = project(manifest={"risk_zones": [{"paths": ["src/*"], "signals": signals}]})
    write(d, {"src/a.rs": "fn a() {}\nlet x = 1;\n"})
    assert lines(triage(d, "--base", "HEAD"))[0].endswith("adversarial passes: 3")


# ------------------------------------------------- former CLI options still accepted


def test_former_option_tout_is_an_alias_of_all(triage, project, write):
    d = project()
    write(d, {"src/a.rs": "fn a() {}\n" + "x.unwrap();\n" * 5})
    new = lines(triage(d, "--base", "HEAD", "--all"))
    former = lines(triage(d, "--base", "HEAD", "--tout"))
    assert former == new
    assert sum(1 for s in former if s.startswith("      src/a.rs:")) == 5
