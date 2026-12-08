"""Contract S1/S2/S5/H5 of lot 2: scope check of the pre-commit gate.

Reference: register `atelier-claude-lot2-scope.md` (S1, S2, S5, H5, implementer
reports for the exact messages). On a branch other than the main one, the
pre-commit gate requires `.atelier/batches/<branch>.md` with a `Scope:` line
(document marked `Status: validated`) or an `Exempt:` line; both are read from
the git index (S5), never from the working tree.

A step that is never run is proven by a counter outside the tree.
"""

import json
import subprocess

import pytest
from gate_helpers import GATE, ROOT, declare_exemption, json_cache

HELP = [
    (
        "atelier: this branch needs a validated scope or a declared exemption, in "
        ".atelier/batches/<branch>.md:"
    ),
]
LAST_FAIL = "GATE pre-commit: FAIL (scope)"
BRANCH = "feat/x"
DECL = f".atelier/batches/{BRANCH}.md"
DOC = "docs/scoping/feature.md"
OK_EXEMPT = "Exempt: fix — a reason that is long enough\n"


def manifest(commands, tests=None):
    m = {
        "gates": {"pre-commit": ["count"], "pre-push": ["count"], "ci": ["count"]},
        "commands": commands,
    }
    if tests is not None:
        m["tests"] = tests
    return m


@pytest.fixture
def scoped(repo, counter, git):
    """(repo on branch feat/x, counter). No declaration yet."""

    def _scoped(branch=BRANCH, tests=None):
        c = counter()
        d = repo(manifest=manifest({"count": c.command}, tests))
        if branch:
            git(d, "switch", "-q", "-c", branch)
        return d, c

    return _scoped


def stage(git, d, path, text):
    p = d / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    git(d, "add", "-f", path)


def verdict(run_gate, d, gate="pre-commit"):
    return run_gate(d, "--verdict", gate)


def refused(r, reason):
    out = r.stdout.splitlines()
    assert r.returncode == 1, r.stdout + r.stderr
    assert f"✗ scope — {reason}" in out, r.stdout
    assert out[-1] == LAST_FAIL, r.stdout
    assert HELP[0] in out, r.stdout
    assert (
        'atelier:   or write "Exempt: fix|refactor|listed — <reason, at least 10 characters>".'
        in out
    )
    assert "already green" not in r.stdout


def refused_alone(r, reason):
    """Manifest refusal: one ✗ line, then the verdict; no help block (S18 J2)."""
    assert r.returncode == 1, r.stdout + r.stderr
    assert r.stdout.splitlines() == [f"✗ scope — {reason}", LAST_FAIL], r.stdout
    assert "needs a validated scope" not in r.stdout


def passed(r, line):
    assert r.returncode == 0, r.stdout + r.stderr
    assert line in r.stdout.splitlines(), r.stdout
    assert r.stdout.splitlines()[-1] == "GATE pre-commit: PASS", r.stdout


# ------------------------------------------------------------- no declaration


def test_no_declaration_refused_and_no_step_run(run_gate, scoped):
    d, c = scoped()
    refused(verdict(run_gate, d), f"no declaration file {DECL}")
    assert c.value() == 0


def test_classic_mode_same_refusal_on_stderr_exit_1(run_gate, scoped):
    d, c = scoped()
    r = run_gate(d, "pre-commit")
    assert r.returncode == 1
    assert f"✗ scope — no declaration file {DECL}" in r.stderr
    assert "GATE pre-commit: FAIL (scope)" in r.stderr
    assert c.value() == 0


def test_declaration_without_scope_nor_exempt_line_refused(run_gate, scoped, git):
    d, c = scoped()
    stage(git, d, DECL, "Free text only.\nScopes: not the keyword\n")
    refused(verdict(run_gate, d), f'{DECL}: no line starting with "Scope:" or "Exempt:"')
    assert c.value() == 0


# ------------------------------------------------------------------ Scope:


def test_scope_document_missing_refused(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, f"Scope: {DOC}\n")
    refused(verdict(run_gate, d), f"{DECL}: Scope {DOC} does not exist")


@pytest.mark.parametrize(
    "doc_text,reason",
    [
        ("# Title\nno status here\n", f'{DOC} is not validated (no "Status: validated" line)'),
        ("# Title\nStatus: draft\n", f"{DOC} is not validated (Status: draft)"),
        ("# Title\nStatus: Validated\n", f"{DOC} is not validated (Status: Validated)"),
        ("# Title\nStatus:validated\n", f"{DOC} is not validated (Status:validated)"),
        # the first `Status:` line decides, whatever follows
        ("Status: draft\nStatus: validated\n", f"{DOC} is not validated (Status: draft)"),
    ],
    ids=["no-status", "draft", "case", "no-space", "first-status-draft"],
)
def test_scope_document_not_validated_refused(run_gate, scoped, git, doc_text, reason):
    d, c = scoped()
    stage(git, d, DECL, f"Scope: {DOC}\n")
    stage(git, d, DOC, doc_text)
    refused(verdict(run_gate, d), reason)
    assert c.value() == 0


@pytest.mark.parametrize(
    "doc_text",
    ["Status: validated\n", "# T\n  Status: validated  \n", "Status: validated\nStatus: draft\n"],
    ids=["plain", "surrounding-blanks", "first-status-validated"],
)
def test_scope_validated_passes(run_gate, scoped, git, doc_text):
    d, c = scoped()
    stage(git, d, DECL, f"Scope: {DOC}\n")
    stage(git, d, DOC, doc_text)
    passed(verdict(run_gate, d), f"✓ scope — {DOC} (Status: validated)")
    assert c.value() == 1


def test_scope_project_wide_document_passes(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, "Scope: docs/SCOPE.md\n")
    stage(git, d, "docs/SCOPE.md", "Status: validated\n")
    passed(verdict(run_gate, d), "✓ scope — docs/SCOPE.md (Status: validated)")


@pytest.mark.parametrize("doc", ["README", "docs/other.md", "docs/scoping/../x.md", "src/a.md"])
def test_scope_outside_the_two_places_refused(run_gate, scoped, git, doc):
    d, _ = scoped()
    stage(git, d, DECL, f"Scope: {doc}\n")
    r = verdict(run_gate, d)
    assert r.returncode == 1, r.stdout
    assert (
        f"✗ scope — {DECL}: Scope '{doc}' is neither docs/SCOPE.md nor docs/scoping/<feature>.md"
        in r.stdout
    )
    assert r.stdout.splitlines()[-1] == LAST_FAIL


# ------------------------------------------------------------------ Exempt:


@pytest.mark.parametrize("kind", ["fix", "refactor", "listed"])
@pytest.mark.parametrize("sep", ["—", "-", ":"])
def test_exemption_each_type_and_separator_passes(run_gate, scoped, git, kind, sep):
    d, c = scoped()
    stage(git, d, DECL, f"Exempt: {kind} {sep} a reason that is long enough\n")
    passed(verdict(run_gate, d), f"✓ scope — exempt ({kind}): a reason that is long enough")
    assert c.value() == 1


@pytest.mark.parametrize(
    "text", ["Exempt: fix— a reason that is long enough", "Exempt:   fix  -  a long reason here  "]
)
def test_exemption_blanks_around_separator_tolerated(run_gate, scoped, git, text):
    d, _ = scoped()
    stage(git, d, DECL, text + "\n")
    assert verdict(run_gate, d).returncode == 0


def test_exemption_with_leading_blanks_on_the_line_passes(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, "Notes first.\n   Exempt: refactor — a reason that is long enough\n")
    assert verdict(run_gate, d).returncode == 0


@pytest.mark.parametrize(
    "reason,count",
    [("123456789", 9), ("a b c d e f g h i", 9), ("   12345678 9  ", 9)],
    ids=["nine", "nine-with-blanks", "nine-padded"],
)
def test_exemption_reason_too_short_refused(run_gate, scoped, git, reason, count):
    d, c = scoped()
    stage(git, d, DECL, f"Exempt: fix — {reason}\n")
    refused(
        verdict(run_gate, d),
        f"{DECL}: exemption reason too short ({count} non-blank character(s), at least 10)",
    )
    assert c.value() == 0


@pytest.mark.parametrize("reason", ["1234567890", "a b c d e f g h i j", "éèàùçôîêâû"])
def test_exemption_reason_of_ten_non_blank_characters_passes(run_gate, scoped, git, reason):
    d, _ = scoped()
    stage(git, d, DECL, f"Exempt: listed: {reason}\n")
    assert verdict(run_gate, d).returncode == 0


@pytest.mark.parametrize("kind", ["bugfix", "Fix", "docs", "FIX"])
def test_exemption_unknown_type_refused(run_gate, scoped, git, kind):
    d, _ = scoped()
    stage(git, d, DECL, f"Exempt: {kind} — a reason that is long enough\n")
    refused(
        verdict(run_gate, d), f"{DECL}: unknown exemption type '{kind}' (fix, refactor or listed)"
    )


def test_exemption_without_separator_refused(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, "Exempt: fix\n")
    refused(
        verdict(run_gate, d), f'{DECL}: "Exempt:" expects "Exempt: fix|refactor|listed — <reason>"'
    )


def test_first_declaration_line_decides_valid_then_invalid_passes(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, OK_EXEMPT + "Exempt: fix — short\nScope: docs/nowhere.md\n")
    assert verdict(run_gate, d).returncode == 0


def test_first_declaration_line_decides_invalid_then_valid_refuses(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, "Exempt: fix — short\n" + OK_EXEMPT)
    refused(
        verdict(run_gate, d),
        f"{DECL}: exemption reason too short (5 non-blank character(s), at least 10)",
    )


# -------------------------------------------------- branches that do not count


def test_branch_with_slashes_uses_nested_declaration(run_gate, scoped, git):
    d, _ = scoped(branch="feat/deep/er")
    decl = ".atelier/batches/feat/deep/er.md"
    refused(verdict(run_gate, d), f"no declaration file {decl}")
    stage(git, d, decl, OK_EXEMPT)
    passed(verdict(run_gate, d), "✓ scope — exempt (fix): a reason that is long enough")


def test_declaration_of_another_branch_does_not_count(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, ".atelier/batches/feat/y.md", OK_EXEMPT)
    refused(verdict(run_gate, d), f"no declaration file {DECL}")


def test_main_branch_not_concerned_no_scope_line(run_gate, scoped):
    d, c = scoped(branch=None)
    r = verdict(run_gate, d)
    assert r.returncode == 0, r.stdout
    assert "scope" not in r.stdout
    assert c.value() == 1


@pytest.mark.parametrize("key", ["main_branch", "branche_principale"])
def test_configured_main_branch_not_concerned_and_main_is_concerned(run_gate, scoped, git, key):
    d, _ = scoped(branch="trunk", tests={key: "trunk"})
    r = verdict(run_gate, d)
    assert r.returncode == 0 and "scope" not in r.stdout, r.stdout
    git(d, "switch", "-q", "main")
    refused(verdict(run_gate, d), "no declaration file .atelier/batches/main.md")


def test_detached_head_check_skipped_on_one_line_and_passes(run_gate, scoped, git):
    d, c = scoped()
    git(d, "switch", "-q", "--detach")
    r = verdict(run_gate, d)
    passed(r, "~ scope: detached HEAD, check skipped")
    assert c.value() == 1


def test_outside_git_check_skipped_on_one_line_and_passes(run_gate, tmp_path, counter):
    c = counter()
    d = tmp_path / "nogit"
    (d / ".claude").mkdir(parents=True)
    (d / ".claude" / "project.json").write_text(json.dumps(manifest({"count": c.command})))
    passed(verdict(run_gate, d), "~ scope: not a git repository, check skipped")


# ----------------------------------------------- only pre-commit is concerned


@pytest.mark.parametrize("gate", ["pre-push", "ci"])
def test_other_gates_not_concerned(run_gate, scoped, gate):
    d, c = scoped()
    r = verdict(run_gate, d, gate)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "scope" not in r.stdout + r.stderr
    assert r.stdout.splitlines()[-1] == f"GATE {gate}: PASS"
    assert c.value() == 1


# ------------------------------------------------------ cache (S2) and index (S5)


def test_cached_pass_then_declaration_made_invalid_staged_fails(run_gate, scoped, git):
    d, c = scoped()
    stage(git, d, DECL, OK_EXEMPT)
    passed(verdict(run_gate, d), "✓ scope — exempt (fix): a reason that is long enough")
    assert json_cache(d).exists()
    r = verdict(run_gate, d)  # served from the cache
    assert "already green" in r.stdout and r.returncode == 0
    assert "✓ scope — exempt (fix): a reason that is long enough" in r.stdout
    assert c.value() == 1
    stage(git, d, DECL, "Exempt: fix — short\n")
    refused(
        verdict(run_gate, d),
        f"{DECL}: exemption reason too short (5 non-blank character(s), at least 10)",
    )
    assert not json_cache(d).exists()
    assert c.value() == 1


def test_cached_pass_then_document_back_to_draft_fails(run_gate, scoped, git):
    d, c = scoped()
    stage(git, d, DECL, f"Scope: {DOC}\n")
    stage(git, d, DOC, "Status: validated\n")
    passed(verdict(run_gate, d), f"✓ scope — {DOC} (Status: validated)")
    stage(git, d, DOC, "Status: draft\n")
    refused(verdict(run_gate, d), f"{DOC} is not validated (Status: draft)")
    assert c.value() == 1


def test_cached_pass_then_declaration_removed_from_index_fails(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, OK_EXEMPT)
    passed(verdict(run_gate, d), "✓ scope — exempt (fix): a reason that is long enough")
    git(d, "rm", "-q", "--cached", DECL)
    r = verdict(run_gate, d)
    assert r.returncode == 1, r.stdout
    assert "already green" not in r.stdout
    assert f'"git add {DECL}"' in r.stdout


# S5: tracked files only, content read in the index


def test_untracked_declaration_refused_with_git_add_hint(run_gate, scoped):
    d, c = scoped()
    declare_untracked = d / DECL
    declare_untracked.parent.mkdir(parents=True)
    declare_untracked.write_text(OK_EXEMPT)
    refused(
        verdict(run_gate, d),
        f'{DECL} is not tracked by git: run "git add {DECL}" (the check reads the index)',
    )
    assert c.value() == 0


def test_ignored_declaration_refused(run_gate, scoped, git):
    d, _ = scoped()
    (d / ".gitignore").write_text(".atelier/\n")
    git(d, "add", ".gitignore")
    p = d / DECL
    p.parent.mkdir(parents=True)
    p.write_text(OK_EXEMPT)
    refused(
        verdict(run_gate, d),
        f'{DECL} is not tracked by git: run "git add -f {DECL}" (the check reads the index)',
    )


@pytest.mark.parametrize("ignored", [False, True], ids=["untracked", "ignored"])
def test_untracked_or_ignored_cited_document_refused(run_gate, scoped, git, ignored):
    d, _ = scoped()
    stage(git, d, DECL, f"Scope: {DOC}\n")
    if ignored:
        stage(git, d, ".gitignore", "docs/scoping/\n")
    (d / DOC).parent.mkdir(parents=True, exist_ok=True)
    (d / DOC).write_text("Status: validated\n")
    add = "git add -f" if ignored else "git add"
    refused(
        verdict(run_gate, d),
        f'{DOC} is not tracked by git: run "{add} {DOC}" (the check reads the index)',
    )


def test_index_valid_working_tree_invalid_declaration_passes(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, OK_EXEMPT)
    (d / DECL).write_text("Exempt: fix — short\n")
    passed(verdict(run_gate, d), "✓ scope — exempt (fix): a reason that is long enough")


def test_index_invalid_working_tree_valid_declaration_refused(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, "Exempt: fix — short\n")
    (d / DECL).write_text(OK_EXEMPT)
    refused(
        verdict(run_gate, d),
        f"{DECL}: exemption reason too short (5 non-blank character(s), at least 10)",
    )


def test_index_validated_working_tree_draft_document_passes(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, f"Scope: {DOC}\n")
    stage(git, d, DOC, "Status: validated\n")
    (d / DOC).write_text("Status: draft\n")
    passed(verdict(run_gate, d), f"✓ scope — {DOC} (Status: validated)")


def test_cited_document_draft_in_index_validated_in_tree_refused(run_gate, scoped, git):
    d, c = scoped()
    stage(git, d, DECL, f"Scope: {DOC}\n")
    stage(git, d, DOC, "Status: draft\n")
    (d / DOC).write_text("Status: validated\n")
    refused(verdict(run_gate, d), f"{DOC} is not validated (Status: draft)")
    assert c.value() == 0


def test_declaration_already_committed_counts_as_tracked(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, OK_EXEMPT)
    git(d, "commit", "-q", "-m", "declare")
    passed(verdict(run_gate, d), "✓ scope — exempt (fix): a reason that is long enough")


def test_declare_exemption_helper_stages_a_valid_declaration(run_gate, scoped, git):
    d, _ = scoped(branch="feature")
    declare_exemption(d, "feature")
    assert verdict(run_gate, d).returncode == 0


# ------------------------------------------- amendments S6-S10 (normal review)


def test_s7_absent_command_and_absent_declaration_exits_2(run_gate, repo, git):
    d = repo(manifest=manifest({}))  # gate step "count" has no command
    git(d, "switch", "-q", "-c", BRANCH)
    r = verdict(run_gate, d)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "scope" not in r.stdout.replace("INCOMPLETE MANIFEST", "")


@pytest.mark.parametrize(
    "line",
    ["fix-up: a reason that is long enough", "refactor-x — a reason that is long enough"],
)
def test_s8_unknown_type_with_suffix_refused(run_gate, scoped, git, line):
    d, c = scoped()
    stage(git, d, DECL, f"Exempt: {line}\n")
    kind = line.split(":")[0] if line.startswith("fix-up") else "refactor-x"
    refused(
        verdict(run_gate, d), f"{DECL}: unknown exemption type '{kind}' (fix, refactor or listed)"
    )
    assert c.value() == 0


def test_s8_separator_without_following_blank_refused(run_gate, scoped, git):
    d, c = scoped()
    stage(git, d, DECL, "Exempt: fix —reason that is long enough\n")
    r = verdict(run_gate, d)
    assert r.returncode == 1, r.stdout + r.stderr
    assert r.stdout.splitlines()[-1] == LAST_FAIL
    assert c.value() == 0


@pytest.mark.parametrize(
    "line",
    [
        "fix — a reason that is long enough",
        "refactor: a reason that is long enough",
        "listed - a reason that is long enough",
        "fix   —   a reason that is long enough",
        "fix— a reason that is long enough",
    ],
)
def test_s8_valid_forms_still_pass(run_gate, scoped, git, line):
    d, _ = scoped()
    stage(git, d, DECL, f"Exempt: {line}\n")
    assert verdict(run_gate, d).returncode == 0


@pytest.mark.parametrize("status", ["validatedX", "validated!", "validated 2", "validated."])
def test_s9_status_must_be_exactly_validated(run_gate, scoped, git, status):
    d, c = scoped()
    stage(git, d, DECL, f"Scope: {DOC}\n")
    stage(git, d, DOC, f"Status: {status}\n")
    refused(verdict(run_gate, d), f"{DOC} is not validated (Status: {status})")
    assert c.value() == 0


@pytest.mark.parametrize(
    "text", ["   Status: validated\n", "Status: validated   \n", "\tStatus: validated\t\n"]
)
def test_s9_surrounding_whitespace_accepted(run_gate, scoped, git, text):
    d, _ = scoped()
    stage(git, d, DECL, f"Scope: {DOC}\n")
    stage(git, d, DOC, text)
    passed(verdict(run_gate, d), f"✓ scope — {DOC} (Status: validated)")


def test_tracked_declaration_deleted_from_worktree_passes(run_gate, scoped, git):
    # pinned: the index decides, not the working tree
    d, _ = scoped()
    stage(git, d, DECL, OK_EXEMPT)
    (d / DECL).unlink()
    passed(verdict(run_gate, d), "✓ scope — exempt (fix): a reason that is long enough")


def test_s8_empty_reason_is_a_malformed_exemption(run_gate, scoped, git):
    # the separator needs a blank after it; trailing blanks are stripped, so no reason
    # at all is reported as a malformed line (was "too short (0)" before S8)
    d, c = scoped()
    stage(git, d, DECL, "Exempt: fix — \n")
    refused(
        verdict(run_gate, d), f'{DECL}: "Exempt:" expects "Exempt: fix|refactor|listed — <reason>"'
    )
    assert c.value() == 0


# ----------------------------------- amendments S11-S16 (hostile pass 1, H1-H6)

MAIN_LINE = "atelier: no declaration needed on the main branch: "


def main_line(r):
    lines = [x for x in r.stdout.splitlines() if x.startswith(MAIN_LINE)]
    assert len(lines) == 1, r.stdout
    return lines[0]


MANIFEST = ".claude/project.json"
MANIFEST_FIX = "fix it to run the scope check"
STAGED_FIX = "fix it and git add it"


def stage_manifest(git, d, c, tests=None, raw=None):
    text = raw if raw is not None else json.dumps(manifest({"count": c.command}, tests))
    stage(git, d, MANIFEST, text)


@pytest.mark.parametrize("key", ["main_branch", "branche_principale"])
def test_s17_exact_value_of_the_key_is_not_concerned(run_gate, scoped, git, key):
    d, c = scoped(branch="release/2.0", tests={key: "release/2.0"})
    r = verdict(run_gate, d)
    assert r.returncode == 0 and "scope" not in r.stdout, r.stdout + r.stderr
    assert c.value() == 1


def test_s17_master_is_concerned_when_main_branch_is_main_no_fallback(run_gate, scoped, git):
    d, c = scoped(branch=None, tests={"main_branch": "main"})
    git(d, "branch", "-m", "main", "master")  # no local `main` left
    r = verdict(run_gate, d)
    refused(r, "no declaration file .atelier/batches/master.md")
    assert main_line(r) == MAIN_LINE + "'main' (tests.main_branch in .claude/project.json)."
    assert c.value() == 0


def test_s17_prefixed_value_is_taken_literally_main_is_concerned(run_gate, scoped, git):
    d, c = scoped(branch=None, tests={"main_branch": "origin/main"})
    git(d, "remote", "add", "origin", str(d / "nowhere"))
    r = verdict(run_gate, d)
    refused(r, "no declaration file .atelier/batches/main.md")
    assert main_line(r) == MAIN_LINE + "'origin/main' (tests.main_branch in .claude/project.json)."
    assert c.value() == 0


@pytest.mark.parametrize("tests", [None, {}, {"suites": {}}], ids=["no-tests", "empty", "no-key"])
def test_s17_key_absent_means_main(run_gate, scoped, git, tests):
    d, c = scoped(branch=None, tests=tests)
    r = verdict(run_gate, d)
    assert r.returncode == 0 and "scope" not in r.stdout, r.stdout + r.stderr
    assert c.value() == 1
    git(d, "switch", "-q", "-c", BRANCH)
    r = verdict(run_gate, d)
    refused(r, f"no declaration file {DECL}")
    assert main_line(r) == MAIN_LINE + "'main' (tests.main_branch in .claude/project.json)."
    assert c.value() == 1  # the run on `main` only; none on feat/x


def test_s17_untracked_manifest_refused(run_gate, scoped, git):
    d, c = scoped()
    git(d, "rm", "-q", "--cached", MANIFEST)  # K3: gone from the index, still in the tree
    assert (d / MANIFEST).exists()
    r = verdict(run_gate, d)
    refused_alone(
        r,
        f'{MANIFEST} is not tracked by git: run "git add {MANIFEST}" (the check reads the '
        f"index): {MANIFEST_FIX}",
    )
    assert c.value() == 0


@pytest.mark.parametrize("kind", ["symbolic link", "gitlink"])
def test_s17_manifest_not_a_regular_file_refused(run_gate, scoped, git, kind):
    d, c = scoped()
    git(d, "rm", "-q", "--cached", MANIFEST)
    if kind == "gitlink":
        stage_gitlink(git, d, MANIFEST)
    else:
        (d / "real.json").write_text((d / MANIFEST).read_text())
        (d / MANIFEST).unlink()
        stage_link(git, d, MANIFEST, "../real.json")
    r = verdict(run_gate, d)
    refused_alone(
        r,
        f"{MANIFEST} must be a regular file tracked by git (here: {kind}): {MANIFEST_FIX}",
    )
    assert c.value() == 0


def test_s17_invalid_json_in_the_index_refused_even_if_the_tree_is_sound(run_gate, scoped, git):
    d, c = scoped()
    sound = (d / MANIFEST).read_text()
    stage(git, d, MANIFEST, "{ not json")
    (d / MANIFEST).write_text(sound)  # the tree is fine, the index is not
    r = verdict(run_gate, d)
    assert r.returncode == 1, r.stdout + r.stderr
    prefix = f"✗ scope — {MANIFEST} (as staged) is not valid JSON ("
    assert any(
        x.startswith(prefix) and x.endswith(f"): {STAGED_FIX}") for x in r.stdout.splitlines()
    ), r.stdout
    assert r.stdout.splitlines()[-1] == LAST_FAIL
    assert c.value() == 0


MB_WHY = "tests.main_branch must be a non-empty branch name, short (no refs/heads/, no surrounding space)"
OLD_WHY = "tests.branche_principale must be a non-empty branch name, short (no refs/heads/, no surrounding space)"
ROOT_WHY = "the root and 'tests' must be objects"


@pytest.mark.parametrize(
    "tests, why",
    [
        ([], ROOT_WHY),
        ("x", ROOT_WHY),
        (None, ROOT_WHY),
        ({"main_branch": "refs/heads/main"}, MB_WHY),
        ({"main_branch": "main "}, MB_WHY),
        ({"main_branch": " main"}, MB_WHY),
        ({"branche_principale": "refs/heads/main"}, OLD_WHY),
        ({"main_branch": 5}, MB_WHY),
        ({"main_branch": ""}, MB_WHY),
        ({"main_branch": "  "}, MB_WHY),
        ({"main_branch": ["main"]}, MB_WHY),
        ({"branche_principale": 5}, OLD_WHY),
        ({"branche_principale": ""}, OLD_WHY),
        (
            {"branche_principale": ["main"]},
            OLD_WHY,
        ),
    ],
    ids=[
        "tests-list",
        "tests-string",
        "tests-null",
        "main-refs",
        "main-trailing-space",
        "main-leading-space",
        "old-refs",
        "main-int",
        "main-empty",
        "main-blank",
        "main-list",
        "old-int",
        "old-empty",
        "old-list",
    ],
)
def test_s17_wrong_types_refused_never_a_silent_default(run_gate, scoped, git, tests, why):
    d, c = scoped(tests=tests if tests is not None else {})
    if tests is None:  # JSON `"tests": null`
        raw = json.dumps({**manifest({"count": c.command}), "tests": None})
        stage_manifest(git, d, c, raw=raw)
    stage(git, d, DECL, OK_EXEMPT)  # even a valid declaration does not save it
    for branch in (BRANCH, "main"):  # on `main` too: no silent "main is the main branch"
        git(d, "switch", "-q", branch)
        r = verdict(run_gate, d)
        refused_alone(r, f"{MANIFEST} (as staged): {why}: {STAGED_FIX}")
        assert c.value() == 0


@pytest.mark.parametrize("raw", ["[1]", '"x"', "5", "null"])
def test_s17_manifest_root_not_an_object_refused(run_gate, scoped, git, raw):
    d, c = scoped()
    stage(git, d, MANIFEST, raw)
    r = verdict(run_gate, d)
    assert r.returncode in (1, 2) and "GATE pre-commit: PASS" not in r.stdout, r.stdout
    if r.returncode == 1:
        assert (
            f"✗ scope — {MANIFEST} (as staged): the root and 'tests' must be objects: {STAGED_FIX}"
            in r.stdout
        )
    assert c.value() == 0


def test_s17_index_wins_over_the_worktree(run_gate, scoped, git):
    d, c = scoped(tests={"main_branch": "main"})
    # index: main_branch = main; tree: main_branch = feat/x (not staged)
    (d / MANIFEST).write_text(json.dumps(manifest({"count": c.command}, {"main_branch": BRANCH})))
    refused(verdict(run_gate, d), f"no declaration file {DECL}")
    # index: main_branch = feat/x; tree back to main: the index still decides
    stage_manifest(git, d, c, {"main_branch": BRANCH})
    (d / MANIFEST).write_text(json.dumps(manifest({"count": c.command}, {"main_branch": "main"})))
    r = verdict(run_gate, d)
    assert r.returncode == 0 and "scope" not in r.stdout, r.stdout
    assert c.value() == 1


def test_s17_both_keys_conflict_still_exit_2(run_gate, scoped, git):
    gate = "pre-commit"
    d, c = scoped(tests={"main_branch": "main", "branche_principale": "main"})
    r = run_gate(d, "--verdict", gate)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "both 'tests.main_branch' and 'tests.branche_principale' are set" in r.stderr
    assert "PASS" not in r.stdout
    assert c.value() == 0


def test_s12_main_branch_changed_in_worktree_only_still_refused(run_gate, scoped, git):
    d, c = scoped(tests={"main_branch": "main"})
    (d / ".claude" / "project.json").write_text(
        json.dumps(manifest({"count": c.command}, {"main_branch": BRANCH}))
    )
    assert git(d, "status", "--short") == "M .claude/project.json"  # unstaged, stripped
    refused(verdict(run_gate, d), f"no declaration file {DECL}")
    assert c.value() == 0
    git(d, "add", ".claude/project.json")  # staged: accepted residue, visible in review
    r = verdict(run_gate, d)
    assert r.returncode == 0 and "scope" not in r.stdout, r.stdout


@pytest.mark.parametrize(
    "name", ["[i]dea.md", "*.md", "ide?.md"], ids=["bracket", "star", "question"]
)
def test_s13_wildcard_scope_path_is_literal_not_a_pathspec(run_gate, scoped, git, name):
    d, c = scoped()
    doc = f"docs/scoping/{name}"
    stage(git, d, "docs/scoping/idea.md", "Status: draft\n")
    git(d, "commit", "-q", "-m", "idea\n\nStatus: validated")  # a pathspec read would see it
    stage(git, d, "docs/scoping/idea.md", "Status: draft\n# edited\n")
    stage(git, d, DECL, f"Scope: {doc}\n")
    refused(verdict(run_gate, d), f"{DECL}: Scope {doc} does not exist")
    assert c.value() == 0


@pytest.mark.parametrize(
    "name", ["[i]dea.md", "*.md", "ide?.md"], ids=["bracket", "star", "question"]
)
def test_s13_literal_file_with_wildcard_name_validated_passes(run_gate, scoped, git, name):
    d, _ = scoped()
    doc = f"docs/scoping/{name}"
    stage(git, d, "docs/scoping/idea.md", "Status: draft\n")
    stage(git, d, doc, "Status: validated\n")
    stage(git, d, DECL, f"Scope: {doc}\n")
    passed(verdict(run_gate, d), f"✓ scope — {doc} (Status: validated)")


def test_s13_literal_wildcard_file_draft_refused_even_if_a_match_is_validated(
    run_gate, scoped, git
):
    d, _ = scoped()
    stage(git, d, "docs/scoping/idea.md", "Status: validated\n")
    stage(git, d, "docs/scoping/[i]dea.md", "Status: draft\n")
    stage(git, d, DECL, "Scope: docs/scoping/[i]dea.md\n")
    refused(verdict(run_gate, d), "docs/scoping/[i]dea.md is not validated (Status: draft)")


def regular(r, path, kind):
    assert r.returncode == 1, r.stdout + r.stderr
    assert (
        f"✗ scope — {path} must be a regular file tracked by git (here: {kind})"
        in r.stdout.splitlines()
    ), r.stdout
    assert r.stdout.splitlines()[-1] == LAST_FAIL


def stage_link(git, d, path, target):
    p = d / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.symlink_to(target)
    git(d, "add", "-f", path)


def stage_gitlink(git, d, path):
    sha = git(d, "rev-parse", "HEAD")
    git(d, "update-index", "--add", "--cacheinfo", f"160000,{sha},{path}")


def test_s14_document_symlink_with_validated_target_text_refused(run_gate, scoped, git):
    d, c = scoped()
    stage(git, d, DECL, f"Scope: {DOC}\n")
    stage_link(git, d, DOC, "Status: validated")
    regular(verdict(run_gate, d), DOC, "symbolic link")
    assert c.value() == 0


def test_s14_legitimate_document_symlink_refused_with_the_right_message(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, f"Scope: {DOC}\n")
    stage(git, d, "docs/scoping/real.md", "Status: validated\n")
    stage_link(git, d, DOC, "real.md")
    regular(verdict(run_gate, d), DOC, "symbolic link")


def test_s14_document_gitlink_whose_commit_says_validated_refused(run_gate, scoped, git):
    d, c = scoped()
    git(d, "commit", "-q", "--allow-empty", "-m", "sub\n\nStatus: validated")
    stage(git, d, DECL, f"Scope: {DOC}\n")
    stage_gitlink(git, d, DOC)
    regular(verdict(run_gate, d), DOC, "gitlink")
    assert c.value() == 0


def test_s14_declaration_symlink_refused(run_gate, scoped, git):
    d, c = scoped()
    stage(git, d, "elsewhere.txt", OK_EXEMPT)
    stage_link(git, d, DECL, "../../elsewhere.txt")
    regular(verdict(run_gate, d), DECL, "symbolic link")
    assert c.value() == 0


def test_s14_declaration_gitlink_refused(run_gate, scoped, git):
    d, _ = scoped()
    stage_gitlink(git, d, DECL)
    regular(verdict(run_gate, d), DECL, "gitlink")


def test_s14_executable_document_still_passes(run_gate, scoped, git):
    d, _ = scoped()
    stage(git, d, DECL, f"Scope: {DOC}\n")
    stage(git, d, DOC, "Status: validated\n")
    git(d, "update-index", "--chmod=+x", DOC)
    passed(verdict(run_gate, d), f"✓ scope — {DOC} (Status: validated)")


# S16: a real `git commit` through the repo's pre-commit hook


@pytest.fixture
def hooked(repo, git, counter):
    """(repo on feat/x with the template's pre-commit hook and the gate, counter)."""
    c = counter()
    files = {
        "f": "a\n",
        ".githooks/pre-commit": (ROOT / "templates" / "githooks" / "pre-commit").read_text(),
        ".githooks/atelier-gate.sh": GATE.read_text(),
    }
    d = repo(manifest=manifest({"count": c.command}), files=files)
    for h in ("pre-commit", "atelier-gate.sh"):
        (d / ".githooks" / h).chmod(0o755)
    git(d, "add", "-A")
    git(d, "commit", "-q", "--no-verify", "-m", "hooks")
    git(d, "config", "core.hooksPath", ".githooks")
    git(d, "switch", "-q", "-c", BRANCH)
    return d, c


def real_commit(d, gate_env, *args):
    return subprocess.run(
        ["git", "commit", "-q", "-m", "work", *args],
        cwd=d,
        env=gate_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def test_s16_commit_with_pathspec_leaving_the_declaration_out_gets_dedicated_message(
    hooked, git, gate_env
):
    d, c = hooked
    stage(git, d, DECL, OK_EXEMPT)  # indexed, never committed
    (d / "f").write_text("b\n")
    r = real_commit(d, gate_env, "--", "f")
    out = r.stdout + r.stderr
    assert r.returncode != 0, out
    assert f"✗ scope — {DECL} is not in the index of this commit: git add it and include" in out
    assert "is not tracked by git" not in out
    assert c.value() == 0
    assert git(d, "log", "--format=%s", "-1") == "hooks"


def test_s16_commit_with_pathspec_including_the_declaration_passes(hooked, git, gate_env):
    d, _ = hooked
    stage(git, d, DECL, OK_EXEMPT)
    (d / "f").write_text("b\n")
    r = real_commit(d, gate_env, "--", "f", ".atelier")
    assert r.returncode == 0, r.stdout + r.stderr
    assert DECL in git(d, "show", "--name-only", "--format=", "HEAD")


def test_s16_declaration_nowhere_keeps_the_git_add_message(hooked, gate_env, git):
    d, _ = hooked
    (d / "f").write_text("b\n")
    git(d, "add", "f")
    r = real_commit(d, gate_env)
    out = r.stdout + r.stderr
    assert r.returncode != 0, out
    assert f'"git add {DECL}"' in out or f"no declaration file {DECL}" in out
    assert "is not in the index of this commit" not in out


# ------------------------------------------------ amendment S18 (J1, J5, J2, J3)


@pytest.mark.parametrize("sep", ["\u2028", "\u2029", "\u0085"], ids=["u2028", "u2029", "u0085"])
def test_s18_j1_raw_line_separator_in_a_json_string_is_valid(run_gate, scoped, git, sep):
    d, c = scoped(branch=None)
    raw = json.dumps(manifest({"count": c.command}), ensure_ascii=False)
    raw = raw.replace('"gates"', f'"doc": "a{sep}b", "gates"')
    assert sep in raw
    stage_manifest(git, d, c, raw=raw)
    r = verdict(run_gate, d)  # main: not concerned, not refused for invalid JSON
    assert r.returncode == 0 and "scope" not in r.stdout, r.stdout + r.stderr
    assert c.value() == 1
    git(d, "switch", "-q", "-c", BRANCH)
    refused(verdict(run_gate, d), f"no declaration file {DECL}")
    stage(git, d, DECL, OK_EXEMPT)
    r = verdict(run_gate, d)
    assert r.returncode == 0 and "GATE pre-commit: PASS" in r.stdout, r.stdout + r.stderr


@pytest.mark.parametrize("value", ["refs/heads/main", "main ", " main"])
@pytest.mark.parametrize("branch", ["main", BRANCH])
def test_s18_j5_ref_or_spaced_main_branch_refused_explicitly(run_gate, scoped, git, value, branch):
    d, c = scoped(branch=None, tests={"main_branch": value})
    git(d, "switch", "-q", "-c", branch) if branch != "main" else None
    r = verdict(run_gate, d)
    refused_alone(r, f"{MANIFEST} (as staged): {MB_WHY}: {STAGED_FIX}")
    assert c.value() == 0


def test_s18_j5_comparison_on_the_short_name_only(run_gate, scoped, git):
    d, c = scoped(branch="refs/heads/main", tests={"main_branch": "main"})
    refused(verdict(run_gate, d), "no declaration file .atelier/batches/refs/heads/main.md")
    assert c.value() == 0


def test_s18_j6_tests_null_refused_explicitly(run_gate, scoped, git):
    d, c = scoped(branch=None)
    raw = json.dumps({**manifest({"count": c.command}), "tests": None})
    stage_manifest(git, d, c, raw=raw)
    refused_alone(verdict(run_gate, d), f"{MANIFEST} (as staged): {ROOT_WHY}: {STAGED_FIX}")
    assert c.value() == 0


def test_s18_j3_ignored_manifest_says_git_add_f(run_gate, scoped, git):
    d, c = scoped(branch=None)
    git(d, "rm", "-q", "--cached", MANIFEST)
    (d / ".gitignore").write_text(".claude/\n")
    git(d, "add", ".gitignore")
    r = verdict(run_gate, d)
    refused_alone(
        r,
        f'{MANIFEST} is not tracked by git: run "git add -f {MANIFEST}" (the check reads the '
        f"index): {MANIFEST_FIX}",
    )
    assert c.value() == 0


def test_s18_j2_untracked_manifest_on_main_is_a_single_line(run_gate, scoped, git):
    d, _c = scoped(branch=None)
    git(d, "rm", "-q", "--cached", MANIFEST)
    r = verdict(run_gate, d)
    assert r.stdout.count("✗") == 1 and "atelier:" not in r.stdout, r.stdout
    refused_alone(
        r,
        f'{MANIFEST} is not tracked by git: run "git add {MANIFEST}" (the check reads the '
        f"index): {MANIFEST_FIX}",
    )
