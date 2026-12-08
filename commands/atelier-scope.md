---
description: "Scope a new project, a new visible feature or a change of scope with the person, before any code"
argument-hint: "<project or feature to scope>"
allowed-tools: ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Task"]
---

# Scope

Requested scope: "$ARGUMENTS"

Load the `atelier` skill for the convention. **You lead this command
yourself**: a subagent cannot question the person. You speak to them in the
language they use in the conversation, and the scoping documents are written in
that language — only the markers the gate reads (`Status:`, `Scope:`,
`Exempt:`) stay in English, as written below.

## When a scope is required

Scoping is required for **every new project**, **every new visible feature**,
and **every change of scope that is not already a scoped batch**. Exempt:
a fix, a refactoring, an item already listed in the tracking file — these are
declared as an exemption (last section), not scoped.

When in doubt, ask the person: a scope that was not needed costs a few
questions; a feature built on a misunderstanding costs the batch.

## 1. Rounds of questions

Ask in **rounds**: a handful of questions per round, the ones whose answer
changes what will be built. After each round, write down what was decided before
asking the next. Do not answer in the person's place; an assumption you make is
said as such and goes to the open questions.

## 2. The dated draft, in the register

Keep the draft in the batch register (outside the repository), dated, round by
round: decisions taken, batch plan, open questions. It is what a fresh session
or a fresh agent rereads — never the conversation.

## 3. "What it implies"

Before validation, the draft carries a **what it implies** section, frank: the
cost (number of batches, size, risks), the limits (what it will not do, what it
will not protect), and the alternatives set aside and why. A person who
validates without seeing the cost has not validated.

## 4. The domain constraints

Before asking for validation, have `domain-expert` reread the draft for the
constraints and invariants it touches — give it the draft and the person's
language. Its findings go into the draft, and to the person.

## 5. Explicit validation

Validation is **explicit**: the person says so. Silence, a "looks good" on
another subject, or the fact that the questions are exhausted are not a
validation. Note the date in the draft.

## 6. The scoping document

Then write the document into the repository:

- a new project: `docs/SCOPE.md`;
- a feature or a change of scope: `docs/scoping/<feature>.md` (`<feature>` in
  English, short, kebab-case).

Content: the decisions, the batch plan, "what it implies", the open questions
(none at validation). It carries a status line, alone on its line:
`Status: draft` while it is being written, `Status: validated` **only once the
person has validated** — never before, never on your own initiative.

## 7. The branch declaration

Last, on the batch's branch, write `.atelier/batches/<branch>.md` (the branch
name as is; a `/` gives subfolders):

```
Scope: docs/scoping/<feature>.md
```

(or `Scope: docs/SCOPE.md`). The rest of the file is free, in the person's
language — except in a repository equipped with fragments (`.githooks/atelier-tracking.py`),
where the fragment also carries `Register:` and the `## State` / `## Archive` /
`## Residues` sections (see `agents/scribe.md`).

The `pre-commit` gate reads it: on any branch other than the main one, a commit
without a declaration, or with a `Scope:` whose document is not
`Status: validated`, fails. The declaration is versioned with the batch: it
stays visible in review. The gate reads the index: the declaration and the
document it cites must both be tracked (`git add`), as regular files.
The gate only sees commits that go through `pre-commit`: merges,
`cherry-pick` and `revert` do not call it — the declaration is checked again
when the PR is reviewed.

## Exemption instead of a scope

For a fix, a refactoring or an item already listed in the tracking file, write
instead, in the same file:

```
Exempt: fix — <reason>
```

Type `fix`, `refactor` or `listed`; separator `—`, `-` or `:`; a reason of at
least 10 characters that says **why** no scope is needed. The gate does not read
intent: a wrongly declared exemption passes, but stays visible in review — which
is why the reason is written for the reviewer.
