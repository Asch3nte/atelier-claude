# Atelier

A Claude Code plugin that turns a coding session into a small workshop: a
roster of specialised agents with disjoint mandates, quality gates backed by
git hooks and CI, and a per-project manifest that makes all of it work on any
stack.

## Why

**Whoever wrote a defect spontaneously writes a test that passes in spite of
it.** That is not incompetence, it is a blind spot, and a single agent doing
everything has it by construction. The atelier separates the mandates: one
agent writes the production code, another writes the tests from the contract,
not from the code, a third runs the gates and only reports facts, and code that
touches the network, concurrency, a protocol, external input or limited
resources goes through an adversarial reviewer that must produce an input
that breaks it.

The second problem is cost. In an agent loop, the whole context is resent on
every turn, so the price of a piece of work is **turns × context size**, not
the size of the reports. The atelier's rules — a fresh agent rather than a
resumed one, one session per batch, test runs that return a verdict instead of
a stream, no agent waiting on long work — come from measurements on a real
repository; they are documented with their figures in
[`skills/atelier/SKILL.md`](skills/atelier/SKILL.md).

## How it fits together

- **The plugin** (this repository) — agents, commands, a convention skill and
  hooks, available in every project where the plugin is loaded.
- **The project half** — what `/atelier-init` lays down in a repository: the
  manifest, the gate scripts and git hooks in `.githooks/`, a GitHub Actions
  workflow, a tracking file (`RESTE_A_FAIRE.md`) and a domain document
  (`docs/DOMAINE.md`). The sources are in [`templates/`](templates/).
- **The keystone** — `.claude/project.json`, the manifest. It declares the
  stack and **this project's commands**. No agent knows `cargo` or `pytest`;
  they know `commands.test`. That is the whole adaptability mechanism.

The rule "the atelier is the default" lives in each project's `CLAUDE.md`
(`/atelier-init` inserts [`templates/CLAUDE-atelier.md`](templates/CLAUDE-atelier.md)),
because `CLAUDE.md` is the only file that is always loaded. Written only in a
command, the rule is read once the command is invoked — too late to say it
should have been invoked. That failure was observed, not anticipated.

## Installation

Requirements: Claude Code, `git`, `bash` and `python3` (the gate scripts use
the standard library only). `/atelier-init` also uses the GitHub CLI (`gh`)
when you ask it to create the remote repository.

The plugin is not published on a marketplace. Clone it and point Claude Code
at the clone:

```sh
git clone https://github.com/Asch3nte/atelier-claude.git
claude --plugin-dir /path/to/atelier-claude
```

The plugin manifest is [`.claude-plugin/plugin.json`](.claude-plugin/plugin.json).

The normal and security reviews are delegated to two official plugins,
`pr-review-toolkit` and `claude-security`, from the
`claude-plugins-official` marketplace. Install them if you want those review
steps.

## Usage

In a project, start with:

| Command | What it does |
|---|---|
| `/atelier-init [name-or-path]` | Bootstraps a project: manifest, git gates, CI, tracking files, and — after confirmation — the GitHub repository. Without an argument it bootstraps the current repository; with a bare name it uses that folder in the current directory (created if missing), and with a path (containing `/` or starting with `~`) it uses that path as is |
| `/atelier-scope <feature>` | Scopes a new project, a new visible feature or a change of scope with you, before any code; writes a document you validate |
| `/atelier-batch <description>` | Drives one batch end to end: scope check, code, tests, gates, reviews, tracking |
| `/atelier-gates [pre-commit\|pre-push\|ci]` | Runs one gate now (`pre-commit` by default) and reports the result |

Once a project is bootstrapped (the manifest `.claude/project.json` and the
`CLAUDE.md` block that `/atelier-init` inserts), **the atelier applies without
being asked**: the main agent orchestrates and does not produce. The only way
out is an explicit request at the start of the session, for example
"simple work, no atelier"; it holds for that session. Urgency, a small batch or
an agent that just failed do not open it.

## Agents

| Agent | Mandate | Default model |
|---|---|---|
| `implementer` | Writes the production code of a briefed batch, against the manifest and its invariants; does not write tests | `opus` |
| `tester` | Writes the tests only, never the implementation; reports a failing test instead of accommodating it | `sonnet` |
| `qa-runner` | Runs the gates and reports raw facts; fixes nothing, judges nothing | `haiku` |
| `hostile-reviewer` | Adversarial review: no reproducing input, no finding | `opus`, effort `xhigh` |
| `domain-expert` | Carries the project's domain knowledge and invariants; does not write code | `opus` |
| `scribe` | Keeps the tracking files up to date, checking the code before writing | `sonnet` |

The default is a default, not an assignment: the orchestrator picks the model
at each call by asking "if this agent gets it wrong, what catches it, and
when?". The full rule and the escalation order are in
[`skills/atelier/SKILL.md`](skills/atelier/SKILL.md).

## Hooks

- **`Stop`** — [`hooks/tracking_check.py`](hooks/tracking_check.py): in an
  atelier project, reminds you when code changed without the tracking file
  being touched, and when struck-through entries are still in the active
  tracking file. Display only, never blocks.
- **`PreToolUse` (Bash)** — [`hooks/bash_guard.py`](hooks/bash_guard.py):
  applies to subagents only. Refuses a recursive `rm` aimed at the repository
  root, an ancestor, its `.git` or `$HOME`; in an atelier repository, also
  refuses waiting (polling loops, `sleep` of 30 s or more, `tail -f`,
  `inotifywait`), a mutation sweep or write by the direct
  forms (read-only inspection: `results`, `show`, `--list`, `--version`, stays allowed), and a bare test
  suite when `.githooks/atelier-tests.py` exists. In any repository, it also
  refuses a script outside the repository that receives the root, an ancestor
  or `$HOME`. It is a deterrent, not a
  sandbox, and exits 0 on any error of its own.

## Quality gates

| Gate | Trigger | Runs (by default) |
|---|---|---|
| `pre-commit` | local git hook | format check, lint, tests of the **delta**; plus the scope check |
| `pre-push` | local git hook | the full test suite — the milestone |
| `ci` | GitHub Actions | the gate of the same name, in a clean environment |

What each gate runs is not hard-coded: `gates` in the manifest lists `commands`
keys, and [`templates/atelier-gate.sh`](templates/atelier-gate.sh) runs them in
order. A gate that references an absent command fails with exit 2, never
silently. The CI job only runs the deterministic gate; the reviews need
judgement and happen in Claude Code, through `/atelier-batch`.

A minimal manifest:

```json
{
  "name": "my-project",
  "stack": ["python"],
  "commands": {
    "format:check": "uv run ruff format --check .",
    "lint": "uv run ruff check .",
    "test:delta": "python3 .githooks/atelier-tests.py delta",
    "test": "python3 .githooks/atelier-tests.py full"
  },
  "gates": {
    "pre-commit": ["format:check", "lint", "test:delta"],
    "pre-push": ["test"],
    "ci": ["format:check", "lint", "test"]
  },
  "tests": {
    "full": "uv run pytest -q",
    "delta": "uv run pytest -q {cibles}",
    "output": "pytest",
    "main_branch": "main",
    "units": { "src/": "tests/", "tests/": "tests/" },
    "ignore": ["*.md", "docs/", ".claude/", ".githooks/", ".github/"]
  },
  "domain": "docs/DOMAINE.md",
  "invariants": ["A constraint that must never be broken"]
}
```

**Delta and full.** Tests go through
[`templates/atelier-tests.py`](templates/atelier-tests.py), which runs the
suite and returns only the verdict — the count, the failing tests with their
`file:line`, and the path of the log holding the raw output (outside CI; in
CI, a red run also dumps the log). `delta` runs only
the units touched since the main branch, according to `tests.units`; `full`
runs everything, at `pre-push` and in CI. A touched file mapped to no unit, a
file listed in `all_if`, or the lack of a merge-base sends the delta to full.

**Risk triage.** Before a batch, the orchestrator reads its adversarial budget
instead of estimating it:

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/tools/risk-triage.py"
```

It crosses the added lines with lexical signals (third-party input, time,
concurrency, resources, external state…) and the manifest's `risk_zones`, and
returns a level with its reasons, each with `file:line`:

| Level | What follows | Adversarial passes |
|---|---|---|
| 2 | normal review, then adversarial passes | 2, or 3 when a concurrency-or-time signal and a third-party-input-or-invariant signal both appear in the batch |
| 1 | normal review only | 0 |
| 0 | the gates alone | 0 |

The level is a floor: the orchestrator may raise it, saying why; lowering it
requires the person's approval. The adversarial review happens at level 2,
within the announced budget, and the hostile reviewer reports only what it can
reproduce. Each finding carries a class: C0 violates an invariant, C1 and C2
are about who can reach it, C3 is a correctness defect, C4 a coverage gap, C5
a false claim, C6 a convention. The class of the most severe finding of the
last pass decides whether another pass follows. Two more tools support the
testing side: [`tools/spot-mutant.py`](tools/spot-mutant.py) (one mutated line,
one verdict) and [`tools/mutant-dossier.py`](tools/mutant-dossier.py) (a
triage dossier for surviving mutants; Rust and cargo-mutants only, for now).

## Scoping

On any branch other than the main one (`tests.main_branch`, `main` if absent),
the `pre-commit` gate requires a declaration in `.atelier/batches/<branch>.md`,
tracked in the index, with one of:

- `Scope: docs/scoping/<feature>.md` (or `docs/SCOPE.md`) — a document, tracked in
  the index too, marked `Status: validated`, written with `/atelier-scope` and validated by the
  person. Required for a new project, a new visible feature or a change of
  scope;
- `Exempt: fix|refactor|listed — <reason>` (reason of at least 10
  non-blank characters) — a fix, a refactoring, or an item already listed in the
  tracking file.

There is no manifest key to turn this check off. The gate does not read
intent: a wrongly declared exemption passes, and is left to the PR review.

## Contributing

Development uses [uv](https://docs.astral.sh/uv/), ruff and pytest; the
commands are in [`.claude/project.json`](.claude/project.json), which is the
only place they are written:

```sh
uv sync
git config core.hooksPath .githooks
```

The repository applies its own gates: `.githooks/atelier-gate.sh` and
`.githooks/atelier-tests.py` are symbolic links to `templates/`, so breaking a
template breaks this repository's gates first. The `pre-commit` hook therefore
needs a branch declaration in `.atelier/batches/` like any atelier project.

Anything under `templates/`, `hooks/` and `tools/` is copied into or run in
other projects, and must use the **Python standard library only**. Manifest
format changes must stay backward compatible: an existing manifest remains
valid. The full list of invariants is in `.claude/project.json`, and the
domain notes behind them in [`docs/DOMAINE.md`](docs/DOMAINE.md) (in French).

For now, the templates that `/atelier-init` copies (`RESTE_A_FAIRE.md`,
`DOMAINE.md`) and this repository's manifest invariants are in French.

Pull requests go through the CI workflow (`Quality gates` check), which runs
the manifest's `ci` gate.

## License

[MIT](LICENSE).
