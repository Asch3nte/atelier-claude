# atelier-claude

Claude Code plugin "the atelier": specialised agents with disjoint mandates
(`agents/`), commands (`commands/`), convention skill (`skills/atelier/`),
hooks (`hooks/`), templates copied into each project (`templates/`) and tools
(`tools/`).

- **Stack**: Python (standard library only for anything copied into or run in
  projects); uv, ruff and pytest for development.
- **Commands**: only in `.claude/project.json`, never copied here.
- **Domain and invariants**: `docs/DOMAINE.md`.
- **Tracking**: `RESTE_A_FAIRE.md`.
- **The repository applies its own scripts**: `.githooks/atelier-gate.sh` and
  `.githooks/atelier-tests.py` are links to `templates/`. Breaking a template
  breaks this repository's gates first.
- **Two clones**: `~/projets/atelier-claude` is the only development clone.
  The installed plugin (`~/.claude/accounts/claude-aschnt/skills/atelier`)
  only follows `main` after each merge (`git pull --ff-only`).

## The atelier, by default

This project uses the atelier. **It is the default way of working, not an
option on offer**: all code work goes through it without anyone having to ask.

The main agent **orchestrates and does not produce**:

- production code is written by `implementer`;
- tests are written by `tester` — never by whoever just wrote the code;
- gates are run by `qa-runner`;
- tracking files are kept by `scribe`;
- any code that touches the network, concurrency, a protocol, external input
  or limited resources goes through `hostile-reviewer` before it is merged.

A full batch is driven by `/atelier-batch`, a gate by `/atelier-gates`. The
`atelier` skill carries the convention and the model-choice rule — load it
before delegating.

**Doing yourself what belongs to an agent is a breach, even when the result
is good.** Separating mandates does not protect against incompetence, it
protects against a blind spot: whoever wrote a defect spontaneously writes a
test that passes in spite of it. A correct result obtained outside the mandate
proves nothing — it simply did not hit the blind spot this time.

Skipping a step is a choice to **announce**, never an omission discovered
afterwards.

### Languages

- **Code in English**: all new code — identifiers, file names, comments,
  docstrings, tests, commit messages — is by default in English.
- **Speak the person's language**: what is addressed to the person (questions,
  reports, tracking, registers, scopes) is in the language they use in the
  conversation. A subagent does not see the conversation: the orchestrator
  states that language in every brief. Existing tracking documents keep the
  language they are written in.

### What costs, and what the orchestrator avoids

Measured on a real repository: a third of the bill came from agents **resumed**
after their report, another third from the orchestrator itself. Hence four
rules, detailed in the `atelier` skill:

- **An agent that has reported is not resumed**, except within five minutes,
  for a short continuation of the same work. Otherwise, a fresh agent, briefed
  from the batch register.
- **The orchestrator runs neither tests nor gates** — `qa-runner` does, for
  less than a single orchestrator turn — and it locates code without reading it.
- **An agent does not wait.** Mutation pass, full suite outside a gate, sweep:
  the orchestrator launches them in the background, and a fresh agent receives
  the verdict. A changed contract is not sent to an agent in the middle of its
  work.
- **One session per batch.** Batch merged: the tracking file and the register
  carry the state, and the person opens a fresh session (`/clear`) for the next
  one.

### The only exit

An explicit request **at the start of the session** — for example "simple
work, no atelier" (in French: « travail simple, pas d'atelier »). It holds for
the session and is restated in the report.

Nothing else opens it. Not urgency, not the smallness of the batch, not a
usage limit that just hit, not an agent having failed just before: these are
the reasons one gives oneself, and they all look alike. If one of them seems
decisive, it is said to the person and they decide — it is not for the agent
to sidestep the rule and deliver.
