---
description: "Run one of the project's quality gates and report the results"
argument-hint: "[pre-commit|pre-push|ci]"
allowed-tools: ["Bash", "Read", "Glob", "Grep", "Task"]
---

# Run a gate

Requested gate: "$ARGUMENTS" — `pre-commit` if none.

Delegate to the `qa-runner` agent. It runs `.githooks/atelier-gate.sh --verdict <gate>`
and returns raw facts.

Once it has reported:

- **PASS** — say so in one line, without embroidering.
- **PASS (already green on this tree n min ago)** — say it as such: nothing
  was rerun, the tree is identical to that of a recent PASS. Offer
  `ATELIER_NO_CACHE=1` if a rerun is wanted anyway.
- **FAIL** — present the failures in order of severity. Fix nothing unless
  asked: show what breaks, propose the next step.
- **INCOMPLETE MANIFEST** — a gate references a missing command. It is a
  defect of the manifest, not of the code. Offer to complete `commands`, or to
  remove the step from the gate.

If the script answers `porte '--verdict' absente du manifeste`, the project's
`.githooks/atelier-gate.sh` predates `--verdict`: offer to copy it again from
the atelier's `templates/atelier-gate.sh` template.

If the project has no manifest, propose `/atelier-init` rather than guessing
the commands.
