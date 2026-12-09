---
description: "Bootstrap a project for the atelier: manifest, git gates, CI, tracking, GitHub repository"
argument-hint: "[project-name-or-path]"
allowed-tools: ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Task"]
---

# Bootstrap a project

Requested project: "$ARGUMENTS"

First load the `atelier` skill: it carries the manifest convention, which you
must follow to the letter here.

The templates are in `${CLAUDE_PLUGIN_ROOT}/templates/`.

## 1. Locate the project

- If an argument is given, resolve it to a folder:
  - a bare name (no `/`) is the folder `<name>` in the current working
    directory;
  - an argument containing `/` or starting with `~` is a path, used as is;
  - if the target already exists, bootstrap that folder (no creation, the
    rules below apply unchanged); otherwise it is a new project: create it.
  Before creating anything, state the absolute path that will be used.
- Without an argument, bootstrap the current repository.
- If `.claude/project.json` already exists: **overwrite nothing**. Show the
  current manifest, say what is missing compared with the templates, and
  propose additions target by target. A manifest without a `tests` section is
  migrated as follows: the current command of `commands.test` becomes
  `tests.full`, and `commands.test` goes through `atelier-tests.py full`;
  `test:delta` replaces `test:rapide` in the `pre-commit` gate.
- **Already-bootstrapped projects** (French keys: `commandes`, `portes`,
  `tests.complet`, `sortie`, `unites`, `zones_de_risque`…): the former keys
  are still read; but the English names (`full`, `output`, `units`, `all_if`,
  `ignore`, `main_branch` and the top-level keys) are reserved: a mode or a
  free key of that name in an old manifest changes meaning and must be renamed
  during the migration. Propose the migration **key by key** to the
  template's English keys, never leaving the former and the new key side by
  side at the same level: both at once are a manifest error (exit 2).
  `atelier-tests.py complet` is still accepted (alias of `full`).
  **Check `tests.main_branch`** as well: it must be the repository's real main
  branch (the template's `main` on a `master` repository refuses every commit
  there), and `.claude/project.json` must be tracked (`git add -f` if
  `.gitignore` hides it): the scope check reads the index.
- **Already-bootstrapped projects, scripts and names**: their copies of the
  templates predate the English versions. Propose, target by target, to copy
  again from `templates/` the gates and hooks (`atelier-gate.sh`,
  `atelier-tests.py`, `atelier-tracking.py`, `atelier-cleanup.py`, `githooks/pre-commit`,
  `githooks/pre-push`) and the CI
  (`github-workflows/ci.yml`) — destinations in the step 3 table. And say that
  agents and commands have new names: `implementeur` → `implementer`,
  `testeur` → `tester`, `relecteur-hostile` → `hostile-reviewer`,
  `expert-domaine` → `domain-expert`, `/atelier-chantier` → `/atelier-batch`,
  `/atelier-portes` → `/atelier-gates` (`qa-runner`, `scribe`, `/atelier-init`
  unchanged); a project `CLAUDE.md` that cites the old names carries an old
  block — replace it as in step 4. Say also that the new `atelier-gate.sh`
  brings the **scope check**: once copied, every commit on a branch other than
  the main one requires `.atelier/batches/<branch>.md` (a validated scope or a
  declared exemption, see `/atelier-scope`). Until the template is copied
  again, the project is not covered.
  Copying `atelier-tracking.py` equips the project with **fragments**: add the
  `.gitattributes` line and the `<!-- atelier:residues -->` line of step 3 to
  its tracking file, and run `consolidate` at the start of the next batch — the
  gate then refuses that batch's first commit while a merged fragment remains.

`git init` if the folder is not a repository yet.

## 2. Establish the manifest — the step that matters

Detect the stack from what is present: `Cargo.toml`, `package.json`,
`pyproject.toml`, `pubspec.yaml`, `go.mod`, `CMakeLists.txt`, `*.csproj`…

For each key of `commands`, propose this project's **real** command, based on
what you found: the scripts declared in `package.json`, the tools present in
the configuration files, the dev dependencies.

Then **show the proposed manifest to the person and have it validated before
writing**. The convention requires it: a manifest is never fabricated in
silence, because the whole rest of the atelier will trust it blindly.

Leave empty any key whose command you do not know, and **remove it from the
gates** — a gate that references a missing key blocks on purpose.

**Fill in the `tests` section** — it decides what each iteration of a batch
costs (convention in the skill, "Tests: the verdict, not the stream"):

- `full`: the bare command of the whole suite. On cargo, add
  `--no-fail-fast`: without it, the first red binary hides all the others.
- `output`: `cargo`, `pytest`, `go`, `unittest`, otherwise `generic`. For
  pytest and unittest, put the durations option in `full`
  (`--durations=5`, `--durations 5`): a suite of 30 s or more will name its
  slowest tests. For go, `go test -v` (without `-v`, no durations).
- `units`: the path → target map, **derived from the project, not guessed**.
  Rust: `cargo metadata --format-version 1 --no-deps`, one package per
  directory, target `-p <name>`. Python: a source package to its test
  directory. JS/TS: if the runner can find related tests by itself
  (`jest --findRelatedTests`, `vitest related`), put `{fichiers}` in `delta`
  and a single unit `""` → `""`. A directory without tests is declared `null`.
  A prefix whose tests live in several places takes a list of targets
  (`"src/x/": ["tests/x/", "tests/integration/x/"]`) — **only once the
  project's `.githooks/atelier-tests.py` is the current one**: an older copy
  fails on a list (exit 2 in the suites form; in the flat form the delta crashes,
  exit 1, read as red).
  Copy the script again first (step 3 table).
- `all_if`: what touches everyone — dependency manifests, lockfiles, shared
  build configuration.
- `delta`: the template, for example `cargo test --no-fail-fast {cibles}`.
- `main_branch`: **the repository's real main branch**, read with git, never
  assumed, in this order: (1) the default branch of a remote: for each
  `git remote`, `git symbolic-ref --short refs/remotes/<remote>/HEAD` with the
  leading `<remote>/` removed, otherwise `git ls-remote --symref <remote> HEAD`;
  (2) failing that, the current branch (`git symbolic-ref --short HEAD`). If
  nothing determines it, or if the remotes disagree, **ask the person**; do
  not guess. After `gh repo create --push`, it is the branch that was pushed.
  Write the short name (no `refs/heads/`, no surrounding space) in
  `tests.main_branch` and **tell the person which branch you wrote**: the scope
  check exempts exactly this branch (no prefix stripping, no fallback to
  `main`/`master`).

Two runners with different outputs (pytest and unittest, cargo and vitest):
declare each under `tests.suites` — form described in the skill, "The
manifest's `tests` section". Otherwise, stay flat.

Then check the map: `python3 .githooks/atelier-tests.py delta --list` after
touching a file of each unit. **A file "tied to no unit" switches every delta
to the full suite**: a map with holes cancels the saving without saying so
anywhere but there.

Also ask for the known `invariants`: the project's non-negotiable constraints.
If there are none yet, leave the list empty, it will fill up.

And the `risk_zones`: the paths that third-party input **reaches**, that carry
an invariant or a protocol state machine — what lexical triage does not see
(`atelier` skill, "The pass budget is read, not estimated"). Empty at first if nothing is
known yet; each false negative of the triage adds one.

## 3. Lay down the structure

From `${CLAUDE_PLUGIN_ROOT}/templates/`:

| Source | Destination |
|---|---|
| `project.json` | `.claude/project.json` (filled in at step 2) |
| `atelier-gate.sh` | `.githooks/atelier-gate.sh` (executable) |
| `atelier-tests.py` | `.githooks/atelier-tests.py` (executable) |
| `atelier-tracking.py` | `.githooks/atelier-tracking.py` (executable) |
| `atelier-cleanup.py` | `.githooks/atelier-cleanup.py` (executable, beside `atelier-tracking.py`) |
| `githooks/pre-commit` | `.githooks/pre-commit` (executable) |
| `githooks/pre-push` | `.githooks/pre-push` (executable) |
| `github-workflows/ci.yml` | `.github/workflows/ci.yml` |
| `RESTE_A_FAIRE.md` | `RESTE_A_FAIRE.md` |
| `DOMAINE.md` | `docs/DOMAINE.md` |

Replace `PROJECT_NAME` (manifest), `NOM_DU_PROJET` and `AAAA-MM-JJ` with the
real values.

Add the line `RESTE_A_FAIRE.archive.md merge=union` to `.gitattributes`
(create it if absent, keep what it holds): two batches merged one after the
other each append their block to the archive, and the union keeps both instead
of a conflict. The `<!-- atelier:residues -->` line of the `RESTE_A_FAIRE.md`
template stays: `atelier-tracking.py consolidate` inserts the residues of the
merged batches just before it, and refuses without it.

Then `git config core.hooksPath .githooks` — the gates are thus versioned with
the repository, unlike `.git/hooks`, which nobody gets on clone.

Add a `.gitignore` suited to the stack if there is none.

## 4. The project's CLAUDE.md

Create it if missing, with at least: what the project does, the stack, the
pointer to `.claude/project.json` for the commands, and the pointer to
`docs/DOMAINE.md`. Do not copy the commands into CLAUDE.md — they would
diverge from the manifest.

**Then insert `${CLAUDE_PLUGIN_ROOT}/templates/CLAUDE-atelier.md` as is**,
removing the header comment. It is not a garnish: `CLAUDE.md` is the only
file **always loaded**, so the only place where the rule "the atelier is the
default" is read before it is needed. Written elsewhere — in a command, in
this skill — it is read only once the command is invoked, that is, too late to
say it should have been invoked.

**This trap was observed, not feared.** On onkyo-console, CLAUDE.md carried
only a pointer — « ce projet utilise l'atelier, voir `/atelier-chantier` »
(this project uses the atelier, see `/atelier-chantier`) — and the orchestration rule lived only in the command. A whole batch (diagnosis,
fix, tests, gates, tracking) was driven without a single agent: the pointer
read as an available tool, not as an obligation. A pointer does not
constrain; do not replace it with a summary, insert the block.

If CLAUDE.md already exists and carries a pointer of that kind, **replace it**
with the block rather than adding alongside: two wordings of the same rule,
one soft and one firm, read as a single soft rule.

## 5. Check before delivering

First `git add` the manifest and the files you just created (the scope check
reads the index: an untracked manifest is refused). Then actually run
`./.githooks/atelier-gate.sh --verdict pre-commit`, then
`python3 .githooks/atelier-tests.py full` once: if the first line says
"count not recognised", the chosen `output` does not read this runner — fix
it. If it fails because the project is empty, that is normal — say so. If it
fails because a manifest command is wrong, **fix the manifest now**: it is the
only moment when the error is cheap.

## 6. The remote repository

First commit, then propose creating the GitHub repository:

```
gh repo create <name> --private --source=. --remote=origin --push
```

Ask for confirmation before creating anything remote, and confirm the
visibility: publishing a repository is hard to undo.

## 7. Report

What was created, the manifest chosen, the gate result, the repository URL,
and what remains to complete — typically the `commands` keys left empty.

## 8. A new project is scoped before any code

A new project goes through `/atelier-scope` (`docs/SCOPE.md`, validated by the
person) **before its first line of code**. Say so in the report: the
`pre-commit` gate refuses any commit on a branch other than the main one without
a declaration in `.atelier/batches/<branch>.md`.
