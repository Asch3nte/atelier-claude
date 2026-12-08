"""Contract of `templates/atelier-tracking.py` (lot A, register « CONTRAT DU LOT » as
amended by « Écarts au contrat »): `consolidate` and `check`.

Each test works in a throwaway repository; the tool is run as a subprocess.
"""

import pytest
from tracking_helpers import (
    ARCHIVE,
    RESIDUES,
    arch_block,
    fragment,
    make_repo,
    res_block,
    run_tool,
    snapshot,
)

FULL = fragment("old", archive=arch_block("old"), residues=res_block("old"))


def archive_of(d):
    return (d / "RESTE_A_FAIRE.archive.md").read_text()


def active_of(d):
    return (d / "RESTE_A_FAIRE.md").read_text()


def frag(d, name):
    return d / ".atelier" / "batches" / f"{name}.md"


# ------------------------------------------------------------------ consolidate


def test_consolidate_appends_archive_with_marker_and_deletes(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    blob = git(d, "rev-parse", "main:.atelier/batches/old.md")
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stderr
    arch = archive_of(d)
    assert arch.startswith(ARCHIVE)  # append only
    assert arch.rstrip().endswith(arch_block("old"))  # at the very end
    marker = f"<!-- atelier-fragment: old {blob} "
    assert marker in arch
    assert arch.index(marker) < arch.index(arch_block("old"))  # marker precedes its block
    assert not frag(d, "old").exists()


def test_consolidate_inserts_residues_before_the_marker_line(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    assert run_tool(d, "consolidate").returncode == 0
    lines = active_of(d).splitlines()
    assert lines.count(res_block("old")) == 1
    assert lines.index(res_block("old")) < lines.index(RESIDUES)
    # no line of the active file is rewritten: only insertions
    for original in ("# Tracking", "## Open", RESIDUES, "- [ ] existing open entry"):
        assert original in lines


def test_consolidate_declaration_only_fragment_is_deleted_nothing_appended(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": fragment("old")})
    before = (active_of(d), archive_of(d))
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stderr
    assert not frag(d, "old").exists()
    assert (active_of(d), archive_of(d)) == before


def test_consolidate_branch_names_with_subfolders(tmp_path, git):
    d = make_repo(
        tmp_path, git, {"feat/x": fragment("feat/x", archive=arch_block("fx")), "old": FULL}
    )
    blob = git(d, "rev-parse", "main:.atelier/batches/feat/x.md")
    assert run_tool(d, "consolidate").returncode == 0
    assert f"<!-- atelier-fragment: feat/x {blob} " in archive_of(d)
    assert not frag(d, "feat/x").exists()


def test_consolidate_path_order(tmp_path, git):
    d = make_repo(
        tmp_path,
        git,
        {"b": fragment("b", archive=arch_block("B")), "a": fragment("a", archive=arch_block("A"))},
    )
    assert run_tool(d, "consolidate").returncode == 0
    arch = archive_of(d)
    assert arch.index(arch_block("A")) < arch.index(arch_block("B"))


def test_consolidate_ignores_main_fragment_and_says_so(tmp_path, git):
    main_frag = fragment("main", archive=arch_block("MAIN"), residues=res_block("MAIN"))
    d = make_repo(tmp_path, git, {"main": main_frag, "old": FULL})
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stderr
    assert frag(d, "main").read_text() == main_frag
    assert arch_block("MAIN") not in archive_of(d)
    assert res_block("MAIN") not in active_of(d)
    assert "main.md" in r.stdout  # reported


def test_consolidate_only_fragments_present_in_main_tree(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    own = fragment("batch", archive=arch_block("OWN"), residues=res_block("OWN"))
    frag(d, "batch").write_text(own)
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "declare")
    assert run_tool(d, "consolidate").returncode == 0
    assert frag(d, "batch").read_text() == own  # not on main: untouched
    assert arch_block("OWN") not in archive_of(d)
    assert res_block("OWN") not in active_of(d)
    assert arch_block("old") in archive_of(d)


@pytest.mark.parametrize("dry", [[], ["--dry-run"]])
def test_consolidate_refuses_an_uncommitted_edit_of_a_merged_fragment_copy(tmp_path, git, dry):
    # P2-2: an edit git does not hold would be lost for good if the copy were deleted:
    # exit 2, nothing written, the copy intact (also with --dry-run).
    d = make_repo(tmp_path, git, {"old": FULL})
    frag(d, "old").write_text(fragment("old", archive=arch_block("EDITED")))
    before = snapshot(d)
    r = run_tool(d, "consolidate", *dry)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "commit" in (r.stdout + r.stderr)
    assert "restore" in (r.stdout + r.stderr)
    assert snapshot(d) == before
    assert "EDITED" in frag(d, "old").read_text()


def test_consolidate_committed_old_copy_is_deleted_with_a_note_main_version_consolidated(
    tmp_path, git
):
    # H4: a stuck, committed old copy must not block every later batch.
    d = make_repo(tmp_path, git, {"old": FULL})
    blob = git(d, "rev-parse", "main:.atelier/batches/old.md")
    frag(d, "old").write_text(fragment("old", archive=arch_block("OLDCOPY")))
    git(d, "commit", "-qam", "old copy")
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "differs" in r.stdout + r.stderr
    assert arch_block("old") in archive_of(d)
    assert "OLDCOPY" not in archive_of(d)
    assert blob in archive_of(d)
    assert not frag(d, "old").exists()


def test_consolidate_residues_marker_absent_exit_2_nothing_written(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    (d / "RESTE_A_FAIRE.md").write_text("# Tracking\n\n- [ ] x\n")
    git(d, "commit", "-qam", "drop the marker")
    before = snapshot(d)
    r = run_tool(d, "consolidate")
    assert r.returncode == 2
    assert snapshot(d) == before  # archive untouched either


def test_consolidate_rerun_adds_nothing(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    assert run_tool(d, "consolidate").returncode == 0
    once = snapshot(d)
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stderr
    assert snapshot(d) == once


def test_consolidate_marker_already_in_archive_no_duplicate_fragment_deleted(tmp_path, git):
    # A merge brought the block (merge=union) while the fragment is still there.
    d = make_repo(tmp_path, git, {"old": FULL})
    assert run_tool(d, "consolidate").returncode == 0
    once_arch, once_active = archive_of(d), active_of(d)
    git(d, "checkout", "-q", "main", "--", ".atelier/batches/old.md")  # fragment back
    assert frag(d, "old").exists()
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stderr
    assert archive_of(d) == once_arch
    assert active_of(d) == once_active
    assert not frag(d, "old").exists()


def test_consolidate_refused_on_main(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL}, branch=None)
    before = snapshot(d)
    r = run_tool(d, "consolidate")
    assert r.returncode == 2
    assert snapshot(d) == before


def test_consolidate_dry_run_writes_nothing(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    before = snapshot(d)
    r = run_tool(d, "consolidate", "--dry-run")
    assert r.returncode == 0, r.stderr
    assert "old" in r.stdout  # the plan is printed
    assert snapshot(d) == before


def test_consolidate_stages_nothing(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    assert run_tool(d, "consolidate").returncode == 0
    assert git(d, "diff", "--cached", "--name-only") == ""
    assert git(d, "ls-files", "--", ".atelier/batches/old.md") != ""  # still in the index


def test_consolidate_own_fragment_reusing_a_merged_name_left_alone(tmp_path, git):
    d = make_repo(tmp_path, git, {"batch": FULL})
    new = fragment("batch", scope="Exempt: fix — a new declaration, long enough")
    frag(d, "batch").write_text(new)
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stderr
    assert frag(d, "batch").read_text() == new
    assert arch_block("old") not in archive_of(d)


def test_consolidate_main_branch_from_manifest(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL}, manifest='{"tests": {"main_branch": "trunk"}}')
    git(d, "branch", "-m", "main", "trunk")  # the batch branch is checked out: rename main
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stderr
    assert arch_block("old") in archive_of(d)


def test_consolidate_unreadable_main_is_an_error(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL}, manifest='{"tests": {"main_branch": "nope"}}')
    before = snapshot(d)
    assert run_tool(d, "consolidate").returncode == 2
    assert snapshot(d) == before


# ------------------------------------------------------------------------ check


def test_check_clean(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    assert run_tool(d, "consolidate").returncode == 0
    r = run_tool(d, "check")
    assert r.returncode == 0, r.stdout + r.stderr


def test_check_flags_merged_unconsolidated_fragment(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    r = run_tool(d, "check")
    assert r.returncode == 1
    assert "old" in r.stdout


def test_check_does_not_flag_the_main_fragment(tmp_path, git):
    d = make_repo(tmp_path, git, {"main": fragment("main")})
    assert run_tool(d, "check").returncode == 0


def test_check_not_flagged_on_main_itself(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL}, branch=None)
    assert run_tool(d, "check").returncode == 0


def test_check_detached_head_skips_the_unconsolidated_finding(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    git(d, "checkout", "-q", "--detach")
    r = run_tool(d, "check")
    assert r.returncode == 0, r.stdout + r.stderr


def test_check_detached_head_still_flags_duplicate_marker(tmp_path, git):
    d = make_repo(tmp_path, git, {})
    block = "<!-- atelier-fragment: z abc123 2026-01-01 -->\n" + arch_block("z") + "\n"
    git(d, "checkout", "-q", "--detach")
    p = d / "RESTE_A_FAIRE.archive.md"
    p.write_text(ARCHIVE + block + block)
    git(d, "commit", "-qam", "dup")
    assert run_tool(d, "check").returncode == 1


def test_check_duplicate_marker_added_since_merge_base(tmp_path, git):
    d = make_repo(tmp_path, git, {})
    block = "<!-- atelier-fragment: z abc123 2026-01-01 -->\n" + arch_block("z") + "\n"
    (d / "RESTE_A_FAIRE.archive.md").write_text(ARCHIVE + block + block)
    git(d, "commit", "-qam", "union result")
    assert run_tool(d, "check").returncode == 1


def test_check_duplicate_already_on_main_does_not_fail(tmp_path, git):
    d = make_repo(tmp_path, git, {}, branch=None)
    block = "<!-- atelier-fragment: z abc123 2026-01-01 -->\n" + arch_block("z") + "\n"
    (d / "RESTE_A_FAIRE.archive.md").write_text(ARCHIVE + block + block)
    git(d, "commit", "-qam", "legacy dup on main")
    git(d, "switch", "-q", "-c", "batch")
    r = run_tool(d, "check")
    assert r.returncode == 0, r.stdout + r.stderr


def test_check_archive_rewritten_is_not_append_only(tmp_path, git):
    d = make_repo(tmp_path, git, {})
    (d / "RESTE_A_FAIRE.archive.md").write_text(ARCHIVE.replace("old", "OLD"))
    git(d, "commit", "-qam", "rewrite the archive")
    assert run_tool(d, "check").returncode == 1


def test_check_archive_truncated_is_not_append_only(tmp_path, git):
    d = make_repo(tmp_path, git, {})
    (d / "RESTE_A_FAIRE.archive.md").write_text("# Archive\n")
    git(d, "commit", "-qam", "truncate")
    assert run_tool(d, "check").returncode == 1


def test_check_archive_appended_is_fine(tmp_path, git):
    d = make_repo(tmp_path, git, {})
    (d / "RESTE_A_FAIRE.archive.md").write_text(ARCHIVE + arch_block("n") + "\n")
    git(d, "commit", "-qam", "append")
    assert run_tool(d, "check").returncode == 0


def test_check_residues_line_twice_in_active_file(tmp_path, git):
    d = make_repo(tmp_path, git, {})
    (d / "RESTE_A_FAIRE.md").write_text(f"{RESIDUES}\n{RESIDUES}\n")
    assert run_tool(d, "check").returncode == 1


def test_usage_error_exit_2(tmp_path, git):
    d = make_repo(tmp_path, git, {})
    assert run_tool(d, "bogus").returncode == 2
    assert run_tool(d).returncode == 2


@pytest.mark.parametrize("sub", ["consolidate", "check"])
def test_runs_from_a_subdirectory(tmp_path, git, sub):
    d = make_repo(tmp_path, git, {"old": FULL})
    (d / "sub").mkdir()
    r = run_tool(d / "sub", sub)
    assert r.returncode in (0, 1), r.stderr
    assert r.returncode == (0 if sub == "consolidate" else 1)


# ------------------------------------------------- fixes S1-S6 (guarded by contract)


def test_consolidate_rerun_after_interruption_pours_the_missing_residues_once(tmp_path, git):
    # Interrupted: the archive already holds marker + block, the active file lacks the
    # residues, the fragment is still there. A rerun must not lose the residues.
    d = make_repo(tmp_path, git, {"old": FULL})
    assert run_tool(d, "consolidate").returncode == 0
    done_arch = archive_of(d)
    git(d, "checkout", "-q", "--", "RESTE_A_FAIRE.md")  # active file back to pre-state
    git(d, "checkout", "-q", "main", "--", ".atelier/batches/old.md")
    assert res_block("old") not in active_of(d)
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stderr
    assert active_of(d).splitlines().count(res_block("old")) == 1
    assert archive_of(d) == done_arch  # block not repeated
    assert not frag(d, "old").exists()
    once = snapshot(d)
    assert run_tool(d, "consolidate").returncode == 0
    assert snapshot(d) == once


@pytest.mark.parametrize("title", ["## Residue", "## Résidus", "## residues"])
def test_consolidate_unknown_section_heading_is_an_error_nothing_written(tmp_path, git, title):
    text = fragment("old", archive=arch_block("old")) + f"\n{title}\n{res_block('old')}\n"
    d = make_repo(tmp_path, git, {"old": text})
    before = snapshot(d)
    r = run_tool(d, "consolidate")
    assert r.returncode == 2
    assert snapshot(d) == before
    assert frag(d, "old").exists()


def test_check_branch_option_flags_merged_fragment_on_detached_head(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    git(d, "checkout", "-q", "--detach")
    r = run_tool(d, "check", "--branch", "batch")
    assert r.returncode == 1
    assert "old" in r.stdout
    assert run_tool(d, "check").returncode == 0  # without it: contract of detached HEAD


def test_check_branch_option_naming_main_does_not_flag(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    git(d, "checkout", "-q", "--detach")
    assert run_tool(d, "check", "--branch", "main").returncode == 0


def test_check_archive_absent_at_merge_base_is_not_a_failure(tmp_path, git):
    d = make_repo(tmp_path, git, {})
    git(d, "rm", "-q", "RESTE_A_FAIRE.archive.md")
    git(d, "commit", "-qm", "no archive on main")
    git(d, "switch", "-q", "-c", "other")
    (d / "RESTE_A_FAIRE.archive.md").write_text(ARCHIVE)
    git(d, "add", "-A")
    git(d, "commit", "-qm", "archive appears")
    r = run_tool(d, "check")
    assert r.returncode == 0, r.stdout + r.stderr


def test_check_unreadable_base_object_is_an_error_not_clean(tmp_path, git):
    # The merge-base commit's tree is made unreadable: not "archive absent", an error.
    d = make_repo(tmp_path, git, {})
    (d / "x").write_text("x")
    git(d, "add", "-A")
    git(d, "commit", "-qm", "on batch")
    base_tree = git(d, "rev-parse", "main^{tree}")
    obj = d / ".git" / "objects" / base_tree[:2] / base_tree[2:]
    assert obj.exists()
    obj.chmod(0o644)
    obj.unlink()
    r = run_tool(d, "check")
    assert r.returncode == 2, r.stdout + r.stderr


def test_check_failing_merge_base_other_than_no_ancestor_is_an_error(tmp_path, git):
    # `main` points to a missing object: merge-base fails with something else than
    # "no common ancestor" (exit 1); must be an error, not a silent "clean".
    d = make_repo(tmp_path, git, {})
    (d / ".git" / "refs" / "heads" / "main").write_text("1" * 40 + "\n")
    r = run_tool(d, "check")
    assert r.returncode == 2, r.stdout + r.stderr


@pytest.mark.parametrize("command", ["check", "consolidate"])
def test_symbolic_ref_failure_other_than_detached_head_is_an_error(tmp_path, git, command):
    # HEAD names an invalid ref: `git symbolic-ref` fails with 128, not "detached" (1).
    d = make_repo(tmp_path, git, {"old": FULL}, branch=None)
    (d / ".git" / "HEAD").write_text("ref: refs/heads/a..b\n")
    before = snapshot(d)
    r = run_tool(d, command)
    assert r.returncode == 2, r.stdout + r.stderr
    assert snapshot(d) == before


# ------------------------------------------------- pass 1 fixes: --base, H1, H3, H4


def _batch_rewriting_archive(tmp_path, git):
    """Branch whose last commit rewrites the archive; returns (repo, sha before it)."""
    d = make_repo(tmp_path, git, {})
    before = git(d, "rev-parse", "HEAD")
    (d / "RESTE_A_FAIRE.archive.md").write_text(ARCHIVE.replace("old", "OLD"))
    git(d, "commit", "-qam", "rewrite the archive")
    return d, before


def test_check_base_replaces_the_merge_base(tmp_path, git):
    d, before = _batch_rewriting_archive(tmp_path, git)
    assert run_tool(d, "check").returncode == 1
    assert run_tool(d, "check", "--base", before).returncode == 1  # same archive as merge-base
    head = git(d, "rev-parse", "HEAD")
    r = run_tool(d, "check", "--base", head)  # base whose archive is HEAD's: append-only
    assert r.returncode == 0, r.stdout + r.stderr


def test_check_base_is_independent_of_how_far_main_has_moved(tmp_path, git):
    # Shallow-CI situation: main advanced its archive after the PR's base.
    d = make_repo(tmp_path, git, {})
    base = git(d, "rev-parse", "main")
    git(d, "switch", "-q", "main")
    (d / "RESTE_A_FAIRE.archive.md").write_text(ARCHIVE + arch_block("m") + "\n")
    git(d, "commit", "-qam", "main appends")
    git(d, "switch", "-q", "batch")
    r = run_tool(d, "check", "--base", base)
    assert r.returncode == 0, r.stdout + r.stderr


def test_check_base_with_branch_on_detached_head(tmp_path, git):
    d, before = _batch_rewriting_archive(tmp_path, git)
    git(d, "checkout", "-q", "--detach")
    r = run_tool(d, "check", "--branch", "batch", "--base", before)
    assert r.returncode == 1
    assert "append-only" in r.stdout
    r = run_tool(d, "check", "--base", git(d, "rev-parse", "HEAD"), "--branch", "batch")
    assert r.returncode == 0, r.stdout + r.stderr  # order of the options is free


def test_check_base_unknown_commit_is_an_error_not_clean(tmp_path, git):
    d = make_repo(tmp_path, git, {})
    r = run_tool(d, "check", "--base", "f" * 40)
    assert r.returncode == 2, r.stdout + r.stderr


def test_check_crlf_to_lf_rewrite_of_a_committed_archive_is_flagged(tmp_path, git):
    # H1: every line changes only by its line ending; a line-wise comparison misses it.
    d = make_repo(tmp_path, git, {}, branch=None)
    crlf = "# Archive\r\n\r\n### lot 1\r\n- ~~a~~ done\r\n"
    (d / "RESTE_A_FAIRE.archive.md").write_bytes(crlf.encode())
    git(d, "commit", "-qam", "legacy CRLF archive")
    git(d, "switch", "-q", "-c", "batch")
    (d / "RESTE_A_FAIRE.archive.md").write_bytes(crlf.replace("\r\n", "\n").encode())
    git(d, "commit", "-qam", "renormalise to LF")
    r = run_tool(d, "check")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "append-only" in r.stdout


def test_non_utf8_byte_in_main_archive_blocks_neither_check_nor_consolidate(tmp_path, git):
    # H3: a legacy latin-1 byte in the archive of main.
    d = make_repo(tmp_path, git, {"old": FULL}, branch=None)
    with open(d / "RESTE_A_FAIRE.archive.md", "ab") as f:
        f.write(b"- ~~caf\xe9 latin-1~~\n")
    git(d, "commit", "-qam", "legacy latin-1 line")
    git(d, "switch", "-q", "-c", "batch")
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stdout + r.stderr
    assert b"caf\xe9 latin-1" in (d / "RESTE_A_FAIRE.archive.md").read_bytes()  # kept verbatim
    r = run_tool(d, "check")
    assert r.returncode == 0, r.stdout + r.stderr


def test_non_utf8_byte_in_main_archive_check_on_main_is_clean(tmp_path, git):
    d = make_repo(tmp_path, git, {}, branch=None)
    with open(d / "RESTE_A_FAIRE.archive.md", "ab") as f:
        f.write(b"- ~~caf\xe9 latin-1~~\n")
    git(d, "commit", "-qam", "legacy latin-1 line")
    r = run_tool(d, "check")
    assert r.returncode == 0, r.stdout + r.stderr


def test_branch_name_with_a_non_breaking_space_consolidates(tmp_path, git):
    # H4: Option+Space on macOS types U+00A0 in a branch (hence fragment) name.
    name = "feat/a\u00a0b"
    d = make_repo(tmp_path, git, {name: FULL})
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not frag(d, name).exists()
    assert arch_block("old") in archive_of(d)
    assert res_block("old") in active_of(d)
    assert run_tool(d, "check").returncode == 0


def test_unknown_heading_on_a_merged_fragment_names_the_escapes(tmp_path, git):
    bad = FULL.replace("## Residues", "## Résidus")
    d = make_repo(tmp_path, git, {"old": bad})
    before = snapshot(d)
    r = run_tool(d, "consolidate")
    assert r.returncode == 2
    out = r.stdout + r.stderr
    assert "Résidus" in out
    assert "git rm" in out  # the way out that loses the residues
    assert "main" in out  # the other: fix it on main
    assert snapshot(d) == before


# ---------------------------------------------------- P2-1: only Cc names are refused


@pytest.mark.parametrize(
    "name", ["feat/a\u00adb", "feat/dev\U0001f469\u200d\U0001f4bb", "a\u2028b"]
)
def test_branch_name_with_a_format_character_consolidates(tmp_path, git, name):
    # U+00AD (pasted title), ZWJ (emoji), U+2028: Cf/Zl, not control characters.
    d = make_repo(tmp_path, git, {name: FULL})
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not frag(d, name).exists()
    assert arch_block("old") in archive_of(d)
    assert run_tool(d, "check").returncode == 0


def test_branch_name_with_a_control_character_is_refused_naming_the_escape(tmp_path, git):
    d = make_repo(tmp_path, git, {"x\x01y": FULL})
    before = snapshot(d)
    r = run_tool(d, "consolidate")
    assert r.returncode == 2
    out = r.stdout + r.stderr
    assert "\\x01" in out  # shown escaped, not raw
    assert "git mv" in out and "git rm" in out  # the way out
    assert snapshot(d) == before


# ------------------------------------------------ P2-3: residues present = whole lines


def test_residue_that_is_a_substring_of_an_active_line_is_still_poured(tmp_path, git):
    d = make_repo(tmp_path, git, {}, branch=None)
    (d / "RESTE_A_FAIRE.md").write_text(ACTIVE_WITH_LONGER_LINE)
    frag(d, "y").parent.mkdir(parents=True, exist_ok=True)
    frag(d, "y").write_text(
        fragment("y", scope="Exempt: fix — yyyyyyyyyyyyyyyyyyyy", residues="- [ ] tests de charge")
    )
    git(d, "add", "-A")
    git(d, "commit", "-qm", "y merged")
    git(d, "switch", "-q", "-c", "other")
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stdout + r.stderr
    assert active_of(d).splitlines().count("- [ ] tests de charge") == 1
    assert "tests de charge du proxy" in active_of(d)
    assert not frag(d, "y").exists()


ACTIVE_WITH_LONGER_LINE = (
    "# RAF\n\n## Open\n- [ ] tests de charge du proxy (lot w)\n\n" + RESIDUES + "\n"
)


def test_rerun_after_the_marker_is_in_the_archive_pours_residues_once_not_twice(tmp_path, git):
    d = make_repo(tmp_path, git, {"old": FULL})
    assert run_tool(d, "consolidate").returncode == 0
    git(d, "checkout", "-q", "main", "--", ".atelier/batches/old.md")  # fragment back
    r = run_tool(d, "consolidate")
    assert r.returncode == 0, r.stdout + r.stderr
    assert active_of(d).splitlines().count(res_block("old")) == 1  # nothing poured twice
    assert archive_of(d).count("atelier-fragment: old ") == 1
