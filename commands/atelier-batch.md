---
description: "Full pipeline on one batch of work: scope, code, tests, gates, reviews, tracking"
argument-hint: "<batch description>"
allowed-tools: ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Task"]
---

# Batch

Requested batch: "$ARGUMENTS"

Load the `atelier` skill for the convention, then drive the batch end to end.
You orchestrate — you do not do the agents' work in their place.

## Before starting

Check that `.claude/project.json` exists. If not, propose `/atelier-init`.

**Require the branch's declaration.** Off the main branch, the batch starts only
if `.atelier/batches/<branch>.md` exists and declares either a validated scope
(`Scope: docs/scoping/<feature>.md` or `docs/SCOPE.md`, document marked
`Status: validated`) or a reasoned exemption (`Exempt: fix|refactor|listed —
<reason>`). Otherwise, do not go further: a new project, a new visible feature
or a change of scope goes through `/atelier-scope`; a fix, a refactoring or an
item already listed in the tracking file gets its exemption written, with the
reason, after saying it to the person. The `pre-commit` gate refuses the commit
without it anyway — finding out at the commit costs the batch. The gate reads
the index: the declaration and the document it cites must be tracked (`git add`).

**Clean up after the merged batches first** — in a project equipped with
`.githooks/atelier-cleanup.py`, once on the batch's branch:
`python3 .githooks/atelier-cleanup.py` (`--dry-run` to see the plan only). It
prints its plan, one line per action, then runs `atelier-tracking.py
consolidate` and the rest of the cleanup. The script's own code writes only
inside the repository and its git common dir: stale atelier logs, `git
worktree prune`, and the local branches of atelier batches merged by a PR merge
commit that added their fragment (`git update-ref -d` at the planned tip; a
long-lived branch merged by PR goes too, origin still has it). What it runs
is not covered by that: `consolidate` follows tracked links when it writes the
archive and the active file, and the repository's git hooks run on `update-ref`
and `worktree prune`. Nothing is moved, removed or signalled outside the
repository by the script, and origin is never touched; listed with the plan instead, with
the command to run yourself where there is one (`shlex`-quoted, none for a
path with a non-printable character, a link in a component, or inside a
worktree): the registers of the consolidated fragments (`mkdir -p` and `mv -n` to
`archive/` beside them), the scratchpad folders they cite (`rm -r`, none for
an ambiguous bare citation or `Register:` line), the processes working under `/tmp/claude-<uid>`
(pid, age, command), and the merged branches still on origin as of the last
fetch (GitHub's "Automatically delete head branches" setting deletes them).
A refusal or a failure is one line (exit 1, the rest still runs); a
`--dry-run` that shows a refusal exits 1 too. If `consolidate` fails, nothing
else is done (exit 2 when it was the first action). An error, a Ctrl-C,
SIGTERM or SIGHUP before any action exits 2; once an action has started, it
stops the rest, prints the summary and exits 1. Read its plan in full, not
through `| head`: a reader that closes early is only noticed at the next line
written, so the actions may already be under way (exit 2 if noticed while
planning, 1 after). A project with
`.githooks/atelier-tracking.py` but no cleanup script runs `python3
.githooks/atelier-tracking.py consolidate` alone.
Consolidating appends the `## Archive` section of every fragment already merged
in the main branch to the archive, pours their `## Residues` into the active
file before the `<!-- atelier:residues -->` line, and deletes those fragments;
then commit what it lists as the batch's **first** change. The `pre-commit` gate
refuses the batch's first commit while a merged fragment is still in the index.
There is no archiving PR: the active tracking is the active file plus the
fragments not consolidated yet.

**Scope the batch.** If it is too big to hold in one review, split it and
announce the split. A batch that touches fifteen files will not be reviewed
seriously — that is how defects get through.

**Announce the adversarial-pass budget before starting** — read, not estimated:
`python3 "${CLAUDE_PLUGIN_ROOT}/tools/risk-triage.py"` returns the batch's level
(0: the gates only; 1: normal review; 2: normal review then adversarial,
budget 2 or 3) and its reasons. Rerun it on the real diff after step 2: the
scope predicts, the code decides. You may raise the level by saying why, never
lower it without the person. Going over is announced like a skipped gate. A
person given a number at the start does not discover the cost at the end. The
grid and its reasons: `atelier` skill, "The pass budget is read, not estimated".

**Open the batch register** — a file outside the repository that every agent
completes and that every brief cites instead of retelling it: the findings with
their class, what was attacked without breaking, the refuted claims, the
residual populations, the testability debts. It is what keeps an agent from
rediscovering what another has already established, and you are the one who
carries it.
It also carries the **reading map**: the batch's files and symbols, one line
of role each. Every brief cites it — that is what makes an agent read twenty
times instead of exploring eighty.

**Languages.** Code is by default in English; what is addressed to the person is in the
language they use in the conversation. A subagent does not see the
conversation: **state that language in every brief**.

## The model, at every call

**You choose each agent's model, not its frontmatter.** The frontmatter carries
the mandate's default; only you know the task. The `atelier` skill carries the
rule — the deciding question is "if this agent is wrong, what catches it, and
when?", and the effort, for its part, is **not** settable at call time.

Announce the model chosen for each agent, and **the reason as soon as it
departs from the default**. A silent departure is as opaque as a step skipped
in silence.

## The order

1. **`domain-expert`** — if the batch touches the core of the domain or an
   invariant. Skippable on a purely technical batch; say so when you skip it.
   Default `opus`: its verdict is caught by no gate.

2. **`implementer`** — writes the production code. Give it the scoped batch,
   the applicable invariants and what the expert said.
   Default `opus`. `sonnet` is enough when the batch is **mechanical and
   already scoped** (renaming, porting an existing pattern, wiring with no
   decision).

3. **`tester`** — writes the tests. Give it **the expected contract**, not the
   implementation: that is what keeps the test from fitting the defect.
   Default `sonnet`, `opus` on observed failure. Do not go below `opus` on a
   **parallel** suite or on concurrent code: that is where wrong tests are the
   most costly, because they pass.

4. **`qa-runner`** — `pre-commit` gate. If it fails, back to step 2 with the
   facts. Do not move to review on code that does not compile.
   Its tests are those of the **delta**: the units the batch touches, not the
   project. The full suite is a **milestone** — see below.
   Default `haiku`, and there is no reason to change it: it runs manifest
   commands and copies outputs.

5. **Normal review** — **skipped at level 0**: the step 4 gates are enough,
   and the report says so. Otherwise `pr-review-toolkit:code-reviewer`, and
   `pr-review-toolkit:silent-failure-hunter` if the batch touches error
   handling.
   Default `sonnet`: what it misses, the hostile review that follows is there
   to find — exactly the "something catches it" case. Measured: ~$0.9 per call
   against ~$1.7 in `opus`, for a review that is not the last line of defence.
   `opus` when no hostile pass will follow.

6. **`hostile-reviewer`** — after the normal review, never before: it looks for
   what that review missed. **At triage level 2 only**, within the announced
   budget — that is where passes found C0-C2: network, concurrency, time,
   external input, protocol, limited resources.
   Default `opus` at effort `xhigh`. `fable` only after a first pass that found
   nothing on code you still suspect — and with a lighter brief, its ordered
   lists hurt it. See the `atelier` skill.

   **How many passes?** Not a fixed number, and not "as long as we find": the
   **class** of the most severe finding of the last pass. C0-C2, one more pass,
   aimed at the **delta of the fix** and not the whole batch; C3, one pass on
   the delta alone; C4-C6, fix and close without an adversarial pass. The scale
   is in the `atelier` skill.
   **If the class does not decrease from one pass to the next, do not loop
   again.** It is not that the code resists, it is that the fix attacks the
   wrong level — and that goes up to the person, not to one more agent.

7. **`claude-security`** — if the batch touches external input, secrets,
   authentication or the network.

8. **`scribe`** — updates `RESTE_A_FAIRE.md`. An entry is archived only once
   the work is finished, validated **and** merged — so not yet here if the
   batch is not merged. Archiving means moving it out of the active file into
   `RESTE_A_FAIRE.archive.md`, by append only; the archive is not reread.
   Default `sonnet`. Go up to `opus` when deciding what is really done
   requires **reading the code** — a batch where you cannot say yourself what
   has merged.
   **But do not raise the model to fix tracking that has drifted**: it is the
   natural reflex and it misses. The measured failure mode of this mandate is
   **mechanical** — the state written in the body of the entry and never in its
   marker — and a more expensive model does not fix it. What fixes it is the
   one-line check carried by the `scribe` definition. **Require it in the
   report**: it must come out empty, and its silence is what tells you the
   file is right (when the file is in French: the check reads French markers).
   Corollary to know: the rule "go up when it has diverged" cannot trigger by
   itself, since you must have audited the file to know it has diverged.
   **The audit is not delegated to the `scribe`** — whoever wrote a wrong entry
   rereads it without seeing it. When the doubt is about the reliability of the
   tracking itself, an outside eye is needed, read-only.

9. **Commit** — only if the gates pass and the reviews left nothing open. Do
   not commit unless asked.

## Resuming an agent, or opening a fresh one

**By default, a fresh agent.** An agent that has returned its report carries
its whole mandate in its context; resuming it means paying that context again
at every turn of the continuation — and, past five minutes, rewriting it whole
first. Measured: one resume of a tester cost more than its entire first mandate.

Resume (`SendMessage`) only if all three hold: **less than five minutes**
since its report, a **short** continuation — about ten turns —, and the
**same** work. Never for a new batch, never to "test the review's fixes" hours
later: fresh agent, up-to-date register, reading map.

## Long work is not waited for inside an agent

Gates and the delta go to `qa-runner`, gate full suite included. Long work
outside a gate — mutation pass, full suite outside a gate, sweep —, **you
launch it yourself in the background** (`run_in_background`), one turn, and you
read only the verdict it writes. While it runs, nothing is paid; the harness
notifies you at the end. The verdict then goes to a **fresh** agent. A subagent
that watches long work pays a rewrite of its whole context at every wake-up —
the `bash_guard.py` hook refuses it that.

And **do not send a contract change to an agent in the middle of its work**:
let it report or stop it, update the contract in the register, fresh agent.

## What you do not do yourself

Your context is the largest of the batch, so each of your turns is the most
expensive. Measured: orchestrators ran dozens of test runs, gates and code
reads themselves, each at the price of their whole context.

- **Gates and tests: `qa-runner`, always** — including to check the green an
  agent announces. It is its mandate, in `haiku`: a full run there costs less
  than a single one of your turns.
- **You locate, you do not read**: `grep -n`, `git diff --stat`, `git log
  --oneline` are enough to brief. Judging a function body belongs to an agent.
- **A report is read once**; what matters in it goes to the register.

## The full suite is a milestone

In the loop — implementer, tester, `pre-commit` gate —, only the **delta** is
run: the units the batch touches, through `atelier-tests.py delta`. The full
suite runs at the `pre-push` gate and in CI, so **once per pushed batch**, not
once per iteration. Do not ask an agent for it "to be sure": that is the
reflex this rule removes, and `pre-push` will run it anyway.

Ask for it before the push in two cases only, and say why:

- the tester reports that the batch changes the **behaviour** of an interface
  other units consume — a signature break, `lint` has already caught; a change
  of meaning, only the consumers' tests see;
- you are about to drive several stacked batches without pushing between them.

If the delta escalates by itself to `FULL` at every batch, the manifest's
`tests.units` is incomplete: have it completed, otherwise the saving exists
only on paper.

## What matters in your report

What was done, what each review found, **what remains open**, and any step you
skipped with its reason. A step skipped in silence is the only real failure of
this pipeline.

**And when the batch is merged, end with the invitation to open a fresh session
(`/clear`) for the next batch.** Everything that must survive is in the
tracking file and the register; the rest of the context, the next batch would
pay for at every turn. Measured: sessions carried across several batches
reached 963k of context, and each return after a one-hour break cost more than
$4 there before any work.
