---
name: atelier
description: The atelier's convention — the .claude/project.json manifest, the quality gates and the agent roster. Load it before delegating work to an atelier agent, before running a gate, or when you need to know which commands this project uses to build, test or lint.
---

# The atelier convention

## The atelier is the default

In a project that carries `.claude/project.json`, **the atelier applies without
being asked for**. It is not a tool on offer; it is how work gets done here.

The main agent **orchestrates and does not produce**: `implementer` writes the
code, `tester` the tests, `qa-runner` runs the gates, `scribe` keeps the
tracking files, `hostile-reviewer` attacks before any merge that matters.
**Doing yourself what belongs to an agent is a breach, even when the result is
good** — separating mandates protects against a blind spot, not against
incompetence, and a correct result obtained outside the mandate simply did not
hit the blind spot this time.

**The only way out is an explicit request at the start of the session** — for
example "simple work, no atelier". Neither urgency, nor a small batch, nor a
usage limit just hit, nor an agent's failure opens it: those are the reasons we
give ourselves. If one of them seems decisive, say it to the person, and they
decide.

**This rule is repeated in every project's `CLAUDE.md`, on purpose.** A rule
that lives only in this skill is read only once the skill is loaded — too late
to say it should have been loaded. See `templates/CLAUDE-atelier.md`.

## Language

- **Code in English.** All new code in any atelier project — identifiers, file
  names, comments, docstrings, tests, commit messages — is by default written in English.
- **Speak the person's language.** What is addressed to the person — questions,
  reports, tracking files, registers, scopes — is in the language they use in
  the conversation; there is no manifest key for it. A subagent does not see the
  conversation: the orchestrator passes that language on in its brief. Existing
  tracking documents keep their language.

## The manifest

Every atelier project carries a `.claude/project.json`. **It is the only source
of truth about the project's commands.** No agent may guess the stack, infer a
package manager, or hard-code `cargo test` or `pytest`.

```json
{
  "name": "onkyo-console",
  "stack": ["rust", "typescript"],
  "tests_root": "src-tauri/tests",
  "commands": {
    "install":     "npm ci && cargo fetch",
    "format":      "cargo fmt --all && npx prettier --write .",
    "format:check":"cargo fmt --all -- --check && npx prettier --check .",
    "lint":        "cargo clippy --all-targets -- -D warnings && npx eslint .",
    "test:delta":  "python3 .githooks/atelier-tests.py delta",
    "test":        "python3 .githooks/atelier-tests.py full",
    "coverage":    "cargo llvm-cov --summary-only",
    "build":       "npm run tauri build",
    "run":         "npm run tauri dev"
  },
  "gates": {
    "pre-commit": ["format:check", "lint", "test:delta"],
    "pre-push":   ["test"],
    "ci":         ["format:check", "lint", "test", "coverage"]
  },
  "tests": {
    "full":    "cargo test --workspace --no-fail-fast",
    "delta":   "cargo test --no-fail-fast {cibles}",
    "output":  "cargo",
    "units": {
      "crates/onkyo-protocole/": "-p onkyo-protocole",
      "crates/onkyo-client/":    "-p onkyo-client",
      "src-tauri/":              "-p onkyo-console",
      "src/":                    null
    },
    "all_if": ["Cargo.toml", "Cargo.lock"],
    "ignore": ["*.md", "docs/", ".claude/", ".githooks/", ".github/"]
  },
  "domain": "docs/DOMAINE.md",
  "invariants": [
    "A single eISCP connection for the whole process",
    "At least 50 ms between two frames sent to the amplifier"
  ],
  "risk_zones": [
    { "paths": ["src-tauri/src/transport/*"],
      "signals": ["third-party-input", "invariant"],
      "reason": "bytes from the amplifier; 50 ms pacing" },
    { "paths": ["crates/onkyo-client/src/conduite.rs"],
      "signals": ["protocol"],
      "reason": "pairing phases: unsolicited message" }
  ]
}
```

### Reading rules

- A `commands` key that is absent means **that step does not exist** in this
  project. Do not replace it with a guessed value: skip it and say so.
- A gate names only `commands` keys. A gate that references an absent key is a
  manifest error, not an invitation to improvise.
- `invariants` are **non-negotiable** constraints, usually discovered the hard
  way. Violating them is a correctness defect, not a matter of style.
- `fingerprint_without_index` (optional, boolean): `true` removes the index from
  the pre-commit gate's fingerprint, so the cache holds after a `git add -A`.
  Set it only if **no** pre-commit step reads the index (lint-staged, the
  pre-commit framework, `git diff --cached`). Any other value counts as absent.
- `domain` points to the document that carries the domain knowledge. It is the
  material of the `domain-expert` agent.
- `tests` carries the **bare** commands of the suite and the map of units;
  `commands.test` and `commands["test:delta"]` go through the script that reads
  it. See "Tests" below.
- `risk_zones` says what no lexical pattern sees: that this code is **reached**
  by third-party input, carries an invariant or a protocol state machine. Each
  zone: `paths` (globs), `signals`, `reason`, and `level` (default 2). Absent,
  the triage reads only the lexicon. See "The pass budget is read".
- Old French keys (`commandes`, `portes`, `tests.complet`, `zones_de_risque`…):
  still read when the English key is absent; both at once are a manifest error
  (exit 2). The English names (`full`, `output`, `units`, `all_if`, `ignore`,
  `main_branch` and the top-level keys) are reserved: a mode or a free key of
  that name in an old manifest changes meaning and must be renamed during the
  migration.

### Bootstrapping

If `.claude/project.json` is absent, the project is not bootstrapped: offer
`/atelier-init` rather than guessing. Never fabricate a manifest silently — its
values must be seen and validated by a person.

## The quality gates

| Gate | Trigger | Expected speed | What it protects |
|---|---|---|---|
| `pre-commit` | local git hook | a few seconds | history stays readable and compilable; tests of the **delta** |
| `pre-push` | local git hook | under a minute | nothing broken reaches the remote; **full suite** |
| `ci` | GitHub Actions | no limit | the main branch, in a clean environment |

A failing gate **stops the work**. A gate is not bypassed: fix the cause, or
knowingly change the manifest and say so.

### Scope before code

`pre-commit` also checks the **scope**, before any step and on every call (the
gate's cache does not skip it). On a branch other than the main one
(exactly the value of `tests.main_branch`, a short name — neither
`refs/heads/…` nor surrounding spaces, both refused — `main` if the key is
absent; no prefix stripping, no fallback; `/atelier-init` writes it), the commit requires
`.atelier/batches/<branch>.md` with either:

- `Scope: docs/scoping/<feature>.md` (or `docs/SCOPE.md`), a document marked
  `Status: validated` — written by `/atelier-scope`, validated by the person;
- `Exempt: fix|refactor|listed — <reason>` (at least 10 characters): a fix, a
  refactoring, an item already listed in the tracking file.

Scoping is required for every new project, every new visible feature and every
change of scope that is not already a scoped batch. Detached HEAD (rebase,
bisect): the check says so on one line and passes. There is no manifest key to
turn it off. The gate does not read intent: a wrongly declared exemption
passes, but stays visible in review. The gate reads the index: the declaration
and the document it cites must be tracked (`git add`), as regular files, and so
must `.claude/project.json`: an untracked manifest, a non-regular entry,
unreadable JSON or a wrong type for `tests` or `tests.main_branch` refuses the
check, with a message that says what to fix. It
only sees commits that go through `pre-commit`: merges, `cherry-pick` and
`revert` do not call it, so the PR review checks the declaration.

**The declaration is also the batch's tracking fragment** in a project
equipped with `.githooks/atelier-tracking.py`: line 1 stays the declaration,
then `Register: <path>` (the cleanup lists it with the `mv` that archives it,
and never moves it) and the sections `## State`, `## Archive` (optional, the
text to append to the archive) and `## Residues` (optional, open `- [ ]`
entries). The batch's PR moves its entries there instead of archiving; the
next batch runs `atelier-cleanup.py` first (which consolidates, then cleans up
after the merged batches inside the repository only;
`atelier-tracking.py consolidate` alone where the cleanup script is not
copied) and commits it, and
`pre-commit` refuses that batch's first commit while the index still holds a
fragment merged in the main branch. Format and gestures: `scribe` agent.

## Tests: the verdict, not the stream

Two distinct costs, and two distinct answers.

**The token cost does not depend on the number of tests, only on what comes
back.** Nine hundred green tests that return one line cost less than ten that
dump their trace. Hence `.githooks/atelier-tests.py`: the raw output goes to a
log of its own (`.git/atelier/tests-<mode>.<pid>.log`, outside the tracked
tree; the 10 most recent per mode — per suite in the suites form — are kept), and only this comes back

```
TESTS delta: FAIL — 212 passed, 2 failed, 0 skipped (1.6s)
  ✗ tests::a_red_test  [onkyo_protocole, unittests src/lib.rs]
      crates/onkyo-protocole/src/lib.rs:138:26
      assertion `left == right` failed: the count is wrong
  selection: 4 file(s) since main@0385a60 → -p onkyo-protocole
  log: .git/atelier/tests-delta.48213.log
```

Green fits in three lines. The detail of a failure is read again **targeted**,
by `grep` in the log — never by rerunning. In CI (`CI` set), the log is dumped
on failure: nobody pays context for it there, and it dies with the machine.
Read the log the `log:` line names: each run has its own, there is no "latest"
alias.

**While the mode's lock can be taken, two runs of
the same mode never overlap**: the later one waits, in no arrival order. When it
cannot be taken (lock file not ours or not a regular file, no locking support,
no `fcntl`), the run says so in one stderr line and runs anyway: runs of the
same mode may then overlap. Per-pid logs and reading the verdict back through
the run's own descriptor are what keep each verdict right in that case: do not
remove them. The lock is
`<git-dir>/atelier/tests-<mode>.lock`; a run waits for it (one line on stderr
says so) up to `ATELIER_TESTS_LOCK_TIMEOUT` seconds (600 by default), then
exits with 2 without running. A run that waited selects again (manifest and
tree) before running. A `--list`, or a delta with nothing to run, takes no
lock. Every run keeps the 10 most recent logs of its mode (of its suite, in
the suites form) and deletes the older ones, with or without the lock.

**The time cost, on the other hand, does depend on the number of tests** — and
every minute of waiting is a minute the agent holds its context open. Hence the
**delta**: the files touched since the main branch (the batch's commits,
uncommitted changes, new files) are mapped to units, and only those units run.
On onkyo-console: 49 s for the suite, 1.4 to 7 s for a package.

`--only <path>...` computes the delta as if only those paths had changed (no
git diff): to run the tests of one file of a large batch. Paths are relative to
the current directory and inside the repository; a path tied to no unit exits
with 2 (never full), an ignored one gives `NOTHING TO RUN`, an `all_if` one
full. Delta only, exclusive with `--since`; `--list` shows the result, `--`
still passes a filter.

### The manifest's `tests` section

| Key | Role |
|---|---|
| `full`, `quick`, … | bare commands; `atelier-tests.py <key>` runs the key of that name |
| `delta` | template; `{cibles}` receives the targets of the touched units, `{fichiers}` the files themselves (for `jest --findRelatedTests`, `vitest related`) |
| `output` | form to parse: `cargo`, `pytest`, `go`, `unittest`, `generic` |
| `units` | path prefix → target, or a list of targets (all run, in order, without duplicates); the longest prefix wins. `null`: a unit without tests, reported as such |
| `all_if` | files whose change concerns everyone — the delta becomes full |
| `ignore` | files that need no test |
| `main_branch` | base of the delta, `main` by default |

**A touched file that nothing maps tips the delta into full**, and the script
says so. This is deliberate: the safe side, and a message that gets the map
completed instead of paying for the suite in silence.

**Several runners: the suites form.** A project with two suites of different
kinds (pytest and unittest, cargo and vitest) declares each under
`tests.suites`:

```json
"tests": {
  "main_branch": "main",
  "ignore": ["*.md", "docs/"],
  "all_if": ["pyproject.toml"],
  "suites": {
    "api":  { "full": "uv run pytest -q --durations=5", "delta": "uv run pytest -q {cibles}",
              "output": "pytest", "units": { "src/api/": "tests/api/" } },
    "core": { "full": "python3 -m unittest --durations 5", "output": "unittest",
              "units": { "src/core/": null }, "all_if": ["src/core/conf.py"] }
  }
}
```

The form is read from the **presence** of `suites`, not from their number. Next
to `suites`, only `ignore`, `all_if` (every suite goes full) and `main_branch`;
everything else is declared inside a suite: `full` (required), `delta`,
`output`, `units`, `all_if` (this suite alone goes full) and the other modes
(`quick`…). A malformed manifest exits with 2 before anything runs. Suites run
one after the other, in manifest order, **without stopping at the first red**;
each returns its block `TESTS <mode> [<name>]: …` and its log
`tests-<mode>.<name>.<pid>.log`; one lock covers the whole invocation. The
delta maps each file to the suites whose units cover it: a suite that nothing touches says `NOTHING TO RUN`, a file that no
suite maps sends everything to full. A mode a suite lacks is `NOT APPLICABLE`
there (green). `--suite <name>` restricts to one suite; `-- args` requires it
as soon as several suites would run. The flat form remains valid, output
unchanged.

**Durations.** A suite of 30 s or more names its three slowest tests
(`slowest: …`), even when green — **if the manifest's command asks for them**:
`--durations=N` for pytest, `--durations N` for unittest (3.12+); go: with
`-v`. The script never adds the option; without it, the line says
"durations unavailable". An invocation over 90 s is flagged on the last line
(`⚠`): the Bash tool's timeout is 120 s, the next run must go to the
background.

### Which suite, when

| Who | Runs | Why not more |
|---|---|---|
| `implementer`, `tester` in a loop | `delta`, filtered if needed (`-- <name>`) | the rest of the project has not moved |
| `pre-commit` gate | `delta` | same, and it runs on every commit |
| `pre-push` gate, CI | `full` | **the milestone**: once per pushed batch |
| orchestrator, outside a milestone | `full`, with its reason | a batch that changes the behaviour of an interface consumed elsewhere |

What the delta lets through is bounded: a **signature** break in a consumer is
caught on the spot by `lint` or `build`, which compile everything; a
**behaviour** break in a consumer is caught at the milestone. At worst, one
more round trip at the end of the batch — against the whole suite on every
iteration.

## The roster

Delegate to the right agent, one mandate each:

| Agent | Mandate | Default |
|---|---|---|
| `implementer` | writes production code, does not touch tests | `opus` |
| `tester` | writes tests, does not touch the implementation — whoever wrote a defect writes a test that passes in spite of it | `sonnet` — the mutation gate catches a vacuous test; `opus` on an observed failure; never below `opus` on a parallel suite or concurrent code |
| `qa-runner` | runs the gates, reports raw facts, neither judges nor fixes | `haiku` |
| `hostile-reviewer` | attacks the code; no reproduction, no finding | `opus`, effort `xhigh` |
| `domain-expert` | carries the invariants and the domain knowledge | `opus` |
| `scribe` | keeps the tracking files up to date | `sonnet` |

Normal review: `pr-review-toolkit`, `sonnet` by default — the hostile review
that follows catches what it misses; `opus` when none will follow. Security:
`claude-security`.

## Choosing the model and the effort

Delegating is also choosing what price the work is done at. The table above
gives the **default per mandate**; the orchestrator overrides it **at call
time** when the task departs from the usual case. A default never questioned
costs on both sides: too small, the work is wrong and you pay for it
downstream; too big, you pay for thinking the task did not need.

### The two levers, and what each actually allows

- **The model is chosen at each call** — the `model` parameter of the agent tool
  (`haiku`, `sonnet`, `opus`, `fable`). It overrides the frontmatter `model`.
  **It is the only lever the orchestrator steers per task.**
- **The effort is declared in the agent's frontmatter**, not at call time. It is
  therefore part of the **mandate**, not of the command: `hostile-reviewer`
  searches at `xhigh` by nature, not because this particular batch is hard.
  Never write a rule that assumes it is set per task — that lever does not
  exist here.
- **Haiku 4.5 does not take `effort`**: the API rejects it. An agent whose
  default is `haiku` must not carry one, and switching an agent to `haiku` at
  call time only makes sense if its definition declares none. Haiku also caps at 200K
  of context, where the other three hold 1M — an agent that must read widely
  does not fit in it.

### The deciding question

Not "is this hard?" — everything looks hard up close — but:
**if this agent gets it wrong, what catches it, and when?**

- A gate catches it immediately, and its output can be checked at a glance
  → the small model is enough.
- Nothing catches it before review, or the error lands in a file nobody will
  reread for six months → judgement is needed.

That is why `qa-runner` holds at `haiku` even though it touches everything: it
runs manifest commands and copies outputs; an error shows on the next line. And
that is what forbids `haiku` for `scribe`: nobody rereads a tracking file, and a
wrong entry survives there for months.

| Model | Cost per token | What it buys |
|---|---|---|
| `haiku` | x1 | mechanical, bounded, checkable at a glance. No `effort`, no large context |
| `sonnet` | x2 | real work, of bounded extent, that a gate catches |
| `opus` | x5 | judgement — what costs dearly if it is wrong |
| `fable` | x10 | escalation, never the default |

### Escalating, and in what order

**An escalation is decided on an observed failure, not on a hunch.** An agent
that returns insufficient work is not relaunched at the same level: go up one
notch, and the reason goes into the report — it is what will fix the default
next time.

The reverse order matters as much. On recent models, a **lower effort often
holds what a previous-generation model held at maximum**: lowering the model
before lowering the effort is therefore the wrong order, and it is the one we
take spontaneously because the price is read on the model.

**`fable` is a case apart, and expensive on two counts.** It costs two `opus`
per token, and it is prompted differently: very prescriptive briefs — the
ordered "look here first" lists of this roster are such — **degrade** its
output instead of guiding it. Switching to it without lightening the brief
means paying double for a narrower result. Reserve it for long, genuinely open
work, and say so when you take it.

### What is not a reason to go up

The size of the diff, the age of the file, the batch "touching the core". What
counts is **what catches it**, not the felt importance. A one-line fix in a
concurrency path deserves `opus`; a three-hundred-line presentation rework that
the gate compiles and the eye rereads does not.

## Order of a batch

1. `domain-expert` sets out the constraints that apply to the batch
2. `implementer` writes the code
3. `tester` writes the tests, **without seeing** the implementation when possible
4. `qa-runner` runs `pre-commit`
5. normal review, then `hostile-reviewer` — depending on the triage level:
   at level 0, neither; at level 1, the normal review only
6. `claude-security` if the batch touches external input, the network or secrets
7. `scribe` updates the tracking files
8. commit

Skipping a step is a choice to announce, not an omission to notice afterwards.

## The consequence scale, and when to stop

Counting passes measures nothing. "One review, two at most" stops too early on a
batch that bleeds and too late on a clean one, because it counts passes instead
of looking at what they find.

**What is measured is the class of what is found, and it is defined by who can
reach it** — not by felt severity, which does not compare from one agent to the
next.

| Class | What it is |
|---|---|
| **C0** | violates a manifest invariant |
| **C1** | reachable by a third party **without credentials** |
| **C2** | reachable with a credential or a privilege |
| **C3** | correctness defect not reachable by a third party — wrong count, wrong exit code |
| **C4** | coverage gap: production is right, the guard is missing |
| **C5** | false claim — mechanism prose, a test name that promises more than it proves |
| **C6** | convention, style, naming |

Each finding comes out **with its class**, and the class is justified by a reach
path, never by an adjective.

### The stopping rule

It applies to the class of the most severe finding of the **last** pass:

- **C0-C2** → one more adversarial pass is **mandatory**, limited to the fix's
  delta and not the whole batch;
- **C3** → one more pass, delta only;
- **C4-C6** → fix, and close. **No adversarial pass.**

### The machine goes before the adversarial pass

The stopping rule closes without an adversarial pass on C4-C6. It leaves a blind
spot upstream: you pay for an adversarial pass to **discover** a C4, you
classify it, you close — the pass is already spent. What is missing is not a
severity threshold, it is an **order of passage**:

> **An adversarial pass is paid for only what no machine can find.**
> Before launching it, name the targeted class. If a gate returns that class,
> the gate goes first, and the adversarial pass sees only the residue.

| Class | What a gate finds mechanically | What is left for an adversarial pass |
|---|---|---|
| **C0** | everything — **provided the invariant is written as an executable test**: dependency-graph guard, public-surface guard | the invariant we have not yet managed to write |
| **C1-C2** | fuzzing of external inputs; dependency audit — security advisories, duplicated versions | the **authorization logic**: who is entitled to what. No fuzzer knows it |
| **C3** | property tests on algebraic invariants; UB detection on `unsafe`; interleaving permutation on concurrency | the wrong count nobody managed to specify |
| **C4** | **mutation testing** — that is its very definition | nothing |
| **C5** | mutation testing catches the vacuous test | **mechanism prose**: the only C5 that stays human |
| **C6** | lint and formatting, entirely | nothing |

Two consequences can be read in this table. An adversarial pass launched on a
batch for which **none** of these gates exists yet will find C4-C6 and bill it
at the price of a review: the gate is built **first**. And an adversarial pass
whose most severe finding is C6 did not fail — it was **badly ordered**, and
that puts the orchestrator in question, not the reviewer.

These gates are not guessed: they are named in the manifest, `commands` key,
like all the others. A gate that is not there does not exist. And a slow gate —
mutation testing always is — is declared **on demand**, never in `pre-commit`:
a gate that ends up bypassed because it makes people wait no longer protects
anything.

### A scale that does not decline is an error signal, not a relapse

This is what "at most N passes" misses entirely. If the next pass returns the
**same class** as the previous one, it does not mean "carry on": it means **the
fix attacks the wrong level**. The answer is to go back to the person, not to
loop again. Looping at a constant class is the expensive failure mode of this
way of working — it looks like rigour and is not.

### The pass budget is read, not estimated

The orchestrator declares, **before starting**, what the batch is worth in
adversarial passes. It does not estimate it by eye: it reads it.

```
python3 "${CLAUDE_PLUGIN_ROOT}/tools/risk-triage.py"
```

The script crosses the added lines of production code with lexical patterns and
with the manifest's `risk_zones` key, and returns a level, a budget and its
reasons, each with `file:line`:

| Level | What follows | Adversarial budget |
|---|---|---|
| **2** | normal review, then adversarial passes | **3** if concurrency or time **under** third-party input or an invariant; **2** otherwise |
| **1** | normal review only | 0 |
| **0** | **the gates alone** — format, lint, typing, tests | 0 |

**The question that sorts: who chooses the value that arrives in this code, and
what does it do while waiting for it?** On onkyo-console, every adversarial pass
that returned C0-C2 bore on one of these signals — never on the size of the
diff:

| Signal | Level | The defect that paid for it |
|---|---|---|
| `third-party-input` — network bytes, file, env, IPC command, peer string rendered in the DOM | 2 | factor 5 of `from_utf8_lossy`; pairing dictated by an impostor |
| `time` — deadline, `select!`, `sleep`, retry | 2 | deadline reset on each cancellation; probe never chosen |
| `concurrency` — `spawn`, locks, channels, atomics | 2 | defects 5 and 6 of sub-batch (b), seen by a single multi-thread test |
| `resource` — queue, buffer, slot, consumed at a third party's pace | 2 | sixteen slots frozen by a `Pong` every thirty seconds |
| `external-state` — files, renames, permissions, two instances | 2 | the vault's temporary file destroyed by a second instance |
| `memory` — `unsafe`, FFI | 2 | (not yet paid for here; C3 that only UB reveals) |
| `invariant`, `protocol` — **manifest zones only** | 2 | configuration `\r`: two frames at zero interval |
| `silence`, `conversion`, `panic`, `platform`, `logging` | 1 | C3, which the normal review and mutation testing catch |

Three reading rules:

- **The signal is judged on the code reached, not on the file changed.** A line
  changed in a pure function called by the decoder on the peer's bytes is level
  2. The lexicon does not see it: the manifest zone carries it. A protocol state
  machine is in the same case — the pairing (three C1) comes out at only 2
  passes without its zone.
- **The level is a floor.** The orchestrator may raise it, saying why; it never
  lowers it silently. Lowering it is asked of the person, like a skipped gate.
  Exceeding the budget is announced the same way.
- **Presentation is worth zero** — the gates compile, type-check and test, and
  that is all. This zero is a hypothesis: no interface batch has yet been
  reviewed adversarially. The only risk gate of an interface is a string chosen
  by a third party that reaches the DOM or an IPC command; the script classifies
  it as `third-party-input`.

**Calibration happens through the register.** Each batch notes there the
predicted level next to the most severe class found. A C0-C2 on a batch
classified 0 or 1 is a **false negative**: it is fixed by adding a zone to the
manifest or a pattern to the script — never case by case. A level-2
adversarial pass that returns only C6, two batches in a row on the same zone,
is a **false positive**: the zone is re-examined.

A person given a number at the start does not discover the cost at the end. It
is the only way to make a disagreement on the budget possible **before** it is
spent.

## The batch register

A batch carried by several agents loses what each one found, unless the
orchestrator copies it by hand into every brief. It does that badly, and it is
the only one carrying it.

**One file per batch, outside the repository, that every agent fills in and
that every brief cites instead of retelling it.** It carries:

- the **level predicted by the triage** and the most severe class found — this
  is the triage's calibration;
- the findings, **with their class** and, next to it, **the name of the gate
  that would have found it — or `none` (in the register's
  language)**. This is what makes the atelier able to correct itself: after a few batches, the `none` column **is** the list of
  gates to build, and the filled column is the hard evidence that an
  adversarial pass was wasted. It costs nothing — the class is already written,
  you add a name;
- **what was attacked without breaking** — this is what allows the next pass not
  to go back to it, and it is half of a review's yield;
- refuted claims, with their measurement;
- the **residual populations** left by each fix;
- testability debts, and known vacuous tests.
- **the reading map**: the files and symbols the batch touches, with
  `file:symbol` and one line of role each. The first agent that explored writes
  it; the following ones read it instead of re-exploring. Measured: an agent
  without a map does twenty-five blind reads, each one a turn at the price of
  its whole context.

Cost: one file read. What it buys: no agent rediscovers, none re-attacks what
already held, and a pass that would have had to search merely verifies. It is
the lever that makes a pass richer **without making it longer**.

## What a batch costs, and where

**Measured over twelve sessions of a real repository** (onkyo-console, public
API pricing): 207 subagents for $819, plus $520 of orchestrator. The cost is
neither in the reports nor in the tool outputs, already filtered: **62% of the
cost is rereading the context on every turn, 35% rewriting it when the cache
expires.** The price of a piece of work is therefore **turns × context size**,
and each lever below acts on one or the other.

Two operating facts to know:

- **a subagent's cache lives five minutes, the main session's one hour.** Past
  that delay without a turn, the next turn rewrites the whole context at 1.25
  times (2 times for the hour) the input price, instead of rereading it at 0.1;
- **an orchestrator turn is the most expensive of the batch**: at 500k of
  context, it costs five times an agent turn at 100k.

The levers, by measured effect:

**1. Do not relaunch an agent that has reported — 30% of the measured bill.**
See "Relaunching an agent or opening a fresh one": a tester relaunch cost on
average more than its entire first mandate.

**2. The orchestrator does not do the work itself, and does not live beyond one
batch — 39%.** See "What the orchestrator costs".

**3. The number of turns.** Measured: 77 turns per tester, 57 per implementer, a
single tool call per turn in more than 90% of cases. A well-briefed batch needs
about twenty. Two causes, two remedies: one-by-one reads — the agents carry the
rule to group them — and blind exploration — the register's **reading map**
removes it.

**4. The size of tool outputs** — multiplied by the number of remaining turns.
No command dumps its raw output, and tests go through `atelier-tests.py`. This
lever is held: measured, an agent receives 25k to 40k tokens of outputs over its
whole mandate.

**5. The orchestrator's briefs.** A precise brief written in one turn costs less
than ten turns of exploration by an agent, so **do not slim it down at the
expense of precision**. On the other hand, **point to files rather than copying
their content**, and do not hand an agent what it will read anyway.

## Relaunching an agent or opening a fresh one

Relaunching an agent that has delivered its report (`SendMessage`) looks
economical: it "already knows". Measured, it is the most expensive item in the
atelier. On the same repository, 45 tester relaunches cost $261 — $5.8 each,
**more than the entire first mandate of those same agents ($3.8)**. The tester
was resumed with 277k of context on average, often hours after its report,
sometimes for a new batch:

- its cache had expired: the first turn rewrites 277k;
- every following turn rereads those 277k, most of which is about the earlier
  work;
- a fresh agent starts at 11k and reads what it needs.

**The rule:**

- **Relaunch** only if all three hold: less than five minutes since its report
  (cache still warm), a short follow-up — about ten turns — and the **same**
  work (a clarification, a question about its report).
- **Otherwise, a fresh agent**, briefed from the batch register: what needs
  knowing about the previous work is there, in a few hundred lines instead of
  277k.
- **Never relaunch for a new batch.** That is where the bill explodes: the
  previous batch's context is paid again in full on every turn of the next one.

A fix after review, on the same batch, hours later, falls under the second case:
fresh agent, register up to date, reading map.

## An agent does not wait: long work runs outside it

**Measured from 22 to 25 September** (onkyo-console, 24 tester mandates, $105 —
the atelier's largest item): **$25 of cache rewriting** in three testers, which
had launched a mutation sweep and then watched it with
`until grep -q …; do sleep` loops. Each wake-up came after the five-minute
delay and rewrote 100k to 200k of context; a single one of these mandates cost
$17.7. The cost of a test is never its execution — a machine does that for
nothing — it is **the agent watching it run**.

The rule, with the `bash_guard.py` hook as a deterrent guardrail — it refuses
the known forms; an agent that wants to get around it can:

- **a subagent only launches what returns its verdict within a few minutes** —
  delta tests, an isolated test, a bounded pass;
- **gates and the delta go to `qa-runner`**, gate full suite included;
- **long work outside a gate** — mutation pass, full suite outside a gate,
  sweep — **is launched by the orchestrator, in the background**
  (`run_in_background`), never by a subagent, whose wake-up would cost a context
  rewrite: it costs no tokens while it runs, and the harness notifies when it
  ends. It writes a **verdict** (count, reds, survivors), not a stream, into a
  file;
- **the verdict goes to a fresh agent**, with the reading map —
  `mutant-dossier.py` for survivors — never to the agent that launched the work
  and was waiting for it.

The guard refuses, in a subagent of a repository that carries
`.claude/project.json`: a loop that watches for a condition while sleeping, a
`sleep` of half a minute or more, `tail -f`, `inotifywait`; a
mutation sweep or write by the direct forms (read-only inspection: `results`,
`show`, `--list`, `--version`, stays allowed); and, if the repository has `atelier-tests.py`, a suite run bare
with no target or filter. In any repository, it also refuses a recursive `rm` on
the repository root, one of its ancestors, its `.git` or `$HOME`, and a script
outside the repository that receives one of those directories (except `.git`)
as an argument. It tells the agent what to do instead.

**Do not feed a mandate in progress.** Same measurement: the $17.7 tester
received five messages from the orchestrator during its work ("the contract
changed", "E1 and E2 are fixed"), each after a wait, each on a context already
heavy with what no longer held. When the contract moves under an agent, **let it
report or stop it**, stabilize the contract in the register, and open a fresh
agent — same rule as relaunching.

## What the orchestrator costs

The orchestrator weighed 39% of the measured bill: sessions of 430k to 963k of
context, one of them at $206 on its own, with twenty one-hour cache expirations —
each over $4, at 963k.

**It does not do the agents' work, even "to check".** Measured: 87
`cargo test`, 71 gates and 204 code reads launched by the orchestrator itself,
each a turn at the price of its whole context. A `qa-runner` run at `haiku`
costs on the order of $0.03; an orchestrator turn at 500k, $0.25. So:

- **gates and tests are always delegated to `qa-runner`** — including checking
  that an agent did not lie about its green;
- **the orchestrator locates, it does not read**: `grep -n`, `git diff --stat`,
  `git log --oneline` to write briefs; reading function bodies to judge code is
  an agent's work;
- **reports are read once**, and what matters in them goes to the register — no
  second reading of the agent's output.

**One session per batch.** The state that must outlive the batch lives in the
tracking files and in the register, not in the session's context. When a batch
is merged, the report ends by inviting the person to open a fresh session
(`/clear`) for the next one — the orchestrator cannot empty its own context,
the person can. Same rule on returning from a long pause on an already heavy
session: the first message would pay for rewriting everything.

## Verification by concentration and isolation, without paying full price

The three-pass protocol (concentration, `--test-threads 1`, test-by-test
isolation) found three vacuous tests in this repository, each revealed by a
different mode. **It is not dropped** — but it runs as **one** command per pass,
not one per test:

```sh
# isolation: each test alone, a single output, silent if everything passes
cargo test -p <paquet> --lib -- --list 2>/dev/null | sed -n 's/: test$//p' \
  | while read -r b; do
      cargo test -p <paquet> --lib "$b" -- --exact >/dev/null 2>&1 \
        || echo "ISOLATED RED: $b"
    done
```

A loop that prints only the reds costs a few hundred tokens; the same check in
seventy-three tool calls costs a hundred times more, for the same information.

And it is applied **to the delta's units**, not to the project:
`atelier-tests.py delta --list` gives the packages concerned. Isolating nine
hundred tests for a batch that touches sixty is the same mistake as rerunning
the suite on every iteration, multiplied by the number of tests.

### Sorting the survivors of a mutation pass

A full pass returns dozens of survivors. Sorting them costs tester tokens, and
those tokens go into **searching**: measured on 2026-09-25, five turns per
mutant, most of them to find the code around the position and the setup of the
neighbouring tests. Four rules:

1. **The dossier is prepared by script, not by the agent.**
   `tools/mutant-dossier.py <missed.txt> <pattern>...` extracts for each
   survivor the mutated line within its function, the tests that already call
   that function and a **pre-triage** ("probable equivalent" for a display, a
   log, a condition that only guards a log; "needs check" for a display whose
   type is named in another crate; "must kill" otherwise), plus the features
   under which the file alone compiles. Zero model tokens. The orchestrator
   attaches it to the brief; the tester does not redo the search.
2. **One batch per unit, twenty to thirty survivors.** The tester learns the
   unit's test conventions once (locks, fake peers, virtual time). Smaller, that
   learning is paid again; bigger, the context swells and every turn rereads
   everything. **A single agent for the whole pass is the worst form**: the cost
   grows as turns x context.
3. **Three outcomes, never a fourth**: killed (a test), equivalent (the argument
   cites the line that makes the difference unobservable — "unlikely" is not
   one), doubt about production (reported, not fixed).
4. **The machine verifies, not the agent.** A pass **bounded** to the batch's
   files (a few minutes, zero tokens) confirms the kills; **one** full pass at
   the end, alone on the machine — the load of concurrent agents makes timing
   tests fail and manufactures false CAUGHT —, is the only one that grounds the
   acceptances.

**An isolated mutant is verified by script, not by an agent.** Knowing whether a
test bites on a precise line — a survivor to confirm, Python without a mutation
pass — used to cost about ten qa-runner turns (mutate, run, read, restore).
`tools/spot-mutant.py <file>:<line> '<replacement>'
[--suite NAME] [-- filter]` does it in a temporary copy of the repository, never
in the repository: control first (the same suite on the unmutated copy must be
green), then the mutant, the suite being chosen by `atelier-tests.py`'s delta
as at the gate, and the verdict returned by an unmutated copy of
`atelier-tests.py`. A `SURVIVED` is returned only after a **negative control**:
the target replaced by a junk line (which Python, JSON, TOML, INI and the shell
reject, but not YAML nor free-text formats) must bring down at least one named
test (otherwise the suite does not read the copy's file — absolute path,
editable install —, only searches it for an absent pattern, or the format
accepts that content); it proves that a test reads the copy, not that the
useful tests exercise it. PYTHONPATH entries under the origin are redirected to
the copy. `--no-negative-control` skips it and says so (`SURVIVED` unconfirmed:
for lint, grep, `generic` form). A target that appears in the suite's command
(a script run by it) is refused, exit 2. It returns one line:
`KILLED by N test(s): …` or `KILLED (…)` (exit 0), `SURVIVED` (exit 1), or
`NOTHING TO RUN` / `CONTROL RED` / `ERROR` (exit 2, neither one nor the other:
atelier-tests without a verdict, 0 tests passed or failed, different selections
between control and mutant, inconsistent counts, target executed by the suite's
command (wrapper script), negative control green, without a named test or
without a verdict, internal error); also exit 2, on stderr: a write the guard
refuses (a repository directory replaced by a link) or a target modified during
the copy — rerun once the edit is done. The raw output goes to
`<git-dir>/atelier/spot-mutant.<pid>.log` (one log per run, not purged;
`<git-dir>` = `.git`, or the worktree's directory).
**The orchestrator launches it in the background** (`run_in_background`) — it
lasts as long as two runs of the suite, three for a survivor — and the verdict
goes to the fresh agent that needs it. Rust: `cargo mutants --file <f> --re
<pattern>` already covers the need.

**A cap on calls written in the brief does not hold**, and the count the agent
reports is not reliable (announced "~25", measured 69). The cost is read in the
agent's completion notification, not in its report. What brings it down is
removing from the agent what it would have to search for.

## What is never a saving

Skipping a mandate, trimming a report, doing without a review, or doing yourself
what belongs to an agent. The cost of a defect found three batches later far
exceeds that of one more agent — this repository has the trace: three times the
same defect through the same asymmetry, and each round made it more expensive
to fix.
