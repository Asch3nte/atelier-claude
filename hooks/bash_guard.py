#!/usr/bin/env python3
"""Guard of a subagent's commands (PreToolUse, Bash).

Scope: an input that carries `agent_id` or `agent_type`. A deterrent, not a
sandbox: it refuses while saying what to do, and whoever wants to get around it can.

In any repository, aiming at the root: recursive `rm` on the repository root, an
ancestor, its `.git` or `$HOME`; a script outside the repository that receives one of
them (except `.git`).
If the root of the repository where the command runs has `.claude/project.json`:
waiting (loop that polls while sleeping, `sleep` of 30 s or more, `tail -f`,
`inotifywait`); running or writing mutations, for any subagent (whatever its
`agent_type`, or none: `mutmut run`/`apply`, `cargo mutants`, stryker, by the direct
forms; read-only inspection such as `results`, `show`, `--list`, `--version` stays
allowed); running a bare suite when this repository has
`.githooks/atelier-tests.py`.

Invariant: no subprocess, no decision other than `deny`, and exit 0 on any error or
after `TIME_LIMIT`: a broken guard does not block the work.
"""

import json
import os
import re
import shlex
import signal
import sys

# Seconds of analysis, under the 5 s of hooks.json. The alarm is what holds this limit:
# without it, measured, 190 KB of `cd a;` and `rm -r b;` take 18 s.
TIME_LIMIT = 4
# shlex is quadratic: measured, 0.9 s at 200,000 characters, 52 s at 2,000,000. Beyond,
# no analysis, rather than burning the time limit for nothing.
MAX_LENGTH = 200_000
MAX_DEPTH = 8  # nested heredocs and `bash -c`
MAX_VALUE = 1000  # of a tracked variable: `B=$A$A` would double at each assignment
PUNCTUATION = "();<>|&\n"
# shlex returns `";"` and `;` identically: quoted punctuation is hidden during the
# split, otherwise `echo '&&' sleep 40` would make two commands.
PROTECT = {ord(c): 0xE000 + ord(c) for c in PUNCTUATION}
RESTORE = {v: k for k, v in PROTECT.items()}
# `LEXEME` would close the string at the first `"` of the body, and the body would become commands.
QUOTED = re.compile(
    r"""\"\$\([^\n"]*<<-?[ \t]*['"]?([^\s'"]+)['"]?[^\n]*\n(?:.*?\n)?\s*\1\n\s*\)\"""",
    re.DOTALL,
)
ARITHMETIC = re.compile(r"""\$\(\([^()'"]*(?:\([^()'"]*\)[^()'"]*)*\)\)""")
LEXEME = re.compile(
    r"""'[^']*'|"(?:[^"\\]|\\.)*"|\\.|\n"""
    r"""|(?<![^\s;&|()])(?:\#[^\n]*|\d+(?=[<>]))"""
    r"""|<<<|<<(-?)[ \t]*(?:'([^'\n]*)'|"([^"\n]*)"|\\?([^\s;&|()<>'"]+))""",
    re.DOTALL,
)
COMPUTED = re.compile(
    r"(?:\$\(|`)\s*(?:(pwd(?:\s+-[LP])?|realpath\s+\.)"
    r"|git\s+rev-parse\s+--show-toplevel(?:\s+2>\s*/dev/null)?)\s*[)`]"
)
VARIABLE = re.compile(r"~(?=/|$)|\$\{?(PWD|HOME|TOPLEVEL)\}?(?!\w)")
NAME = re.compile(r"\$\{?(\w+)\}?")

KEYWORDS = {"if", "then", "elif", "else", "do", "{", "!"}
WRAPPERS = {"env", "time", "nohup", "nice", "sudo", "timeout", "exec", "npx"}
# Options whose value is the next word, read from each one's `--help` (python `-Q`, zsh
# and ruby: not checked). Without them, `timeout -s KILL 10 pytest` would run `KILL`.
WITH_VALUE = {
    "python": "WXQ",
    "bash": "oO",
    "sh": "oO",
    "zsh": "oO",
    "node": "rC",
    "perl": "I",
    "ruby": "IrCE",
    "env": "uCS",
    "time": "fo",
    "nice": "n",
    "sudo": "CDghpRrtTUu",
    "timeout": "sk",
    "exec": "a",
    "npx": "pw",
    "uv": "wp",
}
LONG_WITH_VALUE = {
    *("--signal", "--kill-after", "--unset", "--chdir", "--adjustment", "--user", "--group"),
    *("--format", "--output", "--package", "--with", "--python", "--project", "--directory"),
    *("--rcfile", "--init-file", "--require", "--import"),
}
INLINE = {"python": "cm", "node": "ep", "perl": "eE", "ruby": "e"}  # otherwise `-c`
ASSIGNMENT = re.compile(r"(\w+)=(.*)", re.DOTALL)
SHELLS = {"bash", "sh", "zsh"}
INTERPRETER = re.compile(r"python[\d.]*|bash|sh|zsh|node|perl|ruby")
RECURSIVE = re.compile(r"-[a-zA-Z]*[rR][a-zA-Z]*|--recursive")

DURATION = re.compile(r"(inf(?:inity)?|\d+\.?\d*(?:e\d+)?|\.\d+)([smhd]?)", re.IGNORECASE)
UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
FOLLOW = re.compile(r"-[a-zA-Z0-9]*[fF]|--follow(=.*)?")

MUTATIONS = {"mutmut", "stryker", "mutation-test"}
# Read-only forms of those tools, the only ones a subagent may run: everything else is
# refused (a whitelist, never a blacklist on `run`: `mutmut apply` writes the mutant
# into the source tree). `mutmut run <mutant>` stays refused: unverified, mutmut 3
# probably redoes the statistics pass, a long job.
# Only the FIRST argument is judged (for cargo, the word right after `mutants`); never
# `-V` for cargo, it is `--unviable`. A deterrent, not a sandbox: wrapped forms (`uvx`,
# `pipx run`, ...) pass; of the `env` forms only `/usr/bin/env` (absolute path) passes,
# plain `env` is peeled and judged. Of the `uv` forms, `strip_prefixes` peels only the
# literal `uv run`.
MUTMUT_READ_ONLY = {
    *("results", "show", "html", "junitxml", "tests-for-mutant"),
    *("result-ids", "version", "--help", "-h", "--version"),
}
CARGO_MUTANTS_READ_ONLY = {"--list", "--list-files", "--help", "-h", "--version"}
STRYKER_READ_ONLY = {"--help", "-h", "--version"}
RUNNERS = (
    ["cargo", "test"],
    ["cargo", "nextest"],
    ["go", "test"],
    ["npm", "run", "test"],
    ["npm", "test"],
    ["pytest"],
    ["unittest"],
    ["vitest"],
    ["jest"],
)
# Words that follow a runner without restricting anything: `./...` is the whole tree.
NO_TARGET = {"./...", "run", "discover"}
FILTER = re.compile(r"-[kmpt]|-run|--(package|test|bin|lib|testNamePattern|testPathPattern)(=|$)")
# Read from `--help` for pytest and `--no-run`; `go test -c`, `-- --list`, jest: not checked.
# `-c` is not there: for unittest it means `--catch` (unittest/main.py, not re-read here,
# register PA2-3) and runs the whole suite; `go test -c` is handled separately.
# pytest's `-c <file>` already passed: the file reads as a target.
RUNS_NOTHING = {
    *("--help", "-h", "--version", "-V", "--list", "--no-run"),
    *("--collect-only", "--co", "--fixtures", "--markers", "--setup-plan"),
    *("--listTests", "--showConfig"),
}


def read_body(text, pos, end, dash):
    """Return the body of a heredoc that starts at `pos`, and what follows it."""
    start = pos
    while pos < len(text):
        stop = text.find("\n", pos)
        stop = len(text) if stop < 0 else stop
        line = text[pos:stop]
        if (line.lstrip("\t") if dash else line) == end:
            return text[start:pos], stop + 1
        pos = stop + 1
    return text[start:], len(text)


def prepare(command):
    """Return the text to give to shlex, heredoc bodies removed, and their marker.

    The marker, absent from the command, replaces `<<EOF`: followed by the body number.
    """
    command = QUOTED.sub("x", command)
    command = COMPUTED.sub(lambda m: "$PWD" if m[1] else "$TOPLEVEL", command)
    command = ARITHMETIC.sub("0", command)
    present = set(command)
    marker = next(c for c in map(chr, range(0xE100, 0x110000)) if c not in present)
    pieces, bodies, open_, pos = [], [], [], 0
    while m := LEXEME.search(command, pos):
        pieces.append(command[pos : m.start()])
        pos = m.end()
        lexeme = m[0]
        if (m.lastindex or 0) > 1:
            pieces.append(f" {marker}{len(bodies) + len(open_)} ")
            open_.append((m[m.lastindex], bool(m[1])))
        elif lexeme == "\n":
            pieces.append(lexeme)
            for end, dash in open_:
                text, pos = read_body(command, pos, end, dash)
                bodies.append(text)
            open_.clear()
        elif lexeme == "<<<":
            pieces.append(lexeme)
        elif lexeme[0] in "'\"\\" and lexeme != "\\\n":
            pieces.append(lexeme.translate(PROTECT))
    pieces.append(command[pos:])
    return "".join(pieces), bodies + [""] * len(open_), marker


def split(command):
    """Return (segments, heredoc bodies, marker, readable).

    A segment is a list of words without redirections, or `(` and `)` for a
    subshell boundary. Unreadable (unclosed quote): what precedes is returned, and
    `readable` is false.
    """
    text, bodies, marker = prepare(command)
    lex = shlex.shlex(text, posix=True, punctuation_chars=PUNCTUATION)
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    segments, words, redirected, silent, readable = [], [], False, False, True
    dollar, parens = False, []  # per open `(`: does it come from a `$(`
    try:
        for word in lex:
            if word and set(word) <= set(PUNCTUATION):
                if ("<" in word or ">" in word) and not word.endswith("("):
                    redirected = True
                    continue
                segments.append(words)
                segments.extend(c for c in word if c in "()")
                words, redirected = [], False
                for sign in word:
                    # After `$(...)`, the command goes on: its words are arguments.
                    silent = sign == ")" and bool(parens) and parens.pop()
                    if sign == "(":
                        parens.append(dollar)
                    dollar = False
                continue
            dollar = word.endswith("$")
            if redirected:
                redirected = False
            elif not silent:
                words.append(word.translate(RESTORE))
    except ValueError:
        readable = False
    segments.append(words)
    return segments, bodies, marker, readable


def option(word, letters):
    """Return (letter, attached value) of the first of `letters` in `word`: `-euo` -> o.

    The letter is `-` for a long option with a value, and "" if `word` carries none.
    """
    if word in LONG_WITH_VALUE:
        return "-", ""
    if word.startswith("-") and not word.startswith("--"):
        for i, letter in enumerate(word[1:], 2):
            if letter in letters:
                return letter, word[i:]
    return "", ""


def strip_prefixes(words):
    """Return (loop words met, command): `timeout 60 pytest` runs pytest."""
    loops = []
    while words:
        head = words[0]
        if head == "for":
            return [*loops, head], []
        if head in ("while", "until", "done"):
            loops.append(head)
            words = words[1:]
        elif head in KEYWORDS or ASSIGNMENT.match(head):
            words = words[1:]
        elif head in WRAPPERS or words[:2] in (["uv", "run"], ["poetry", "run"]):
            words = words[1 if head in WRAPPERS else 2 :]
            while words and (words[0].startswith("-") or DURATION.fullmatch(words[0])):
                letter, attached = option(words[0], WITH_VALUE.get(head, ""))
                words = words[2 if letter and not attached else 1 :]
        else:
            break
    return loops, words


def interpreter(words):
    """Return (string, script, arguments) of a command: `bash -c`, file run.

    The script is None for a command looked up in PATH, for `python3 -m`, for
    inline code (`-c`, `-e`) and for a script read from standard input.
    """
    name = os.path.basename(words[0])
    if not INTERPRETER.fullmatch(name):
        return None, (words[0] if "/" in words[0] else None), words[1:]
    family = name.rstrip("0123456789.")
    inline = INLINE.get(family, "c")
    i = 1
    while i < len(words) and words[i] != "-":
        word = words[i]
        i += 1
        if not word.startswith("-"):
            return None, word, words[i:]
        letter, attached = option(word, inline + WITH_VALUE[family])
        if letter and letter in inline:
            return attached or (words[i] if i < len(words) else ""), None, []
        if letter and not attached:
            i += 1
    return None, None, []


def resolve(word, base, follow=True):
    """Return the path of a word, links followed if `follow`, None if only the shell knows it.

    An empty string is not a target: `join(base, "")` would be `base`.
    """
    if not word:
        return None
    if m := VARIABLE.match(word):
        origin = {
            "PWD": base,
            "TOPLEVEL": base and root_of(base),
        }.get(m[1], os.path.expanduser("~"))
        if origin is None:
            return None
        word = origin + word[m.end() :]
    if base is None and not os.path.isabs(word):
        return None
    if any(c in word for c in "$`*?"):
        return None
    path = os.path.join(base or "/", word)
    return os.path.realpath(path) if follow else os.path.normpath(path)


def commands(text, base, depth=0):
    """Yield each simple command of `text`: (words, directory where it runs, readable).

    Loop words come out as one-word commands. `base` is None after a change of
    directory that cannot be followed.
    """
    segments, bodies, marker, readable = split(text)
    subshells, known = [], {}
    for segment in segments:
        if segment == "(":
            subshells.append(base)
            continue
        if segment == ")":
            base = subshells.pop() if subshells else base
            continue
        segment = [NAME.sub(lambda v: known.get(v[1], v[0]), word) for word in segment]
        rest = segment
        while rest and rest[0] in KEYWORDS:
            rest = rest[1:]
        if rest[:1] and rest[0] in ("export", "readonly", "declare", "typeset", "local"):
            rest = [m for m in rest[1:] if not m.startswith("-")]
        assignments = [ASSIGNMENT.fullmatch(m) for m in rest]
        if assignments and all(assignments):
            known.update(m.groups() for m in assignments if len(m[2]) <= MAX_VALUE)
        streams = [bodies[int(m[1:])] for m in segment if m.startswith(marker)]
        loops, words = strip_prefixes([m for m in segment if not m.startswith(marker)])
        for keyword in loops:
            yield [keyword], base, readable
        if not words:
            continue
        yield words, base, readable
        if words[0] in ("cd", "pushd", "popd"):
            # `popd` and a bare `pushd` return a directory from the stack, which is not tracked.
            directory = words[-1] if words[1:] else "~" if words[0] == "cd" else "-"
            base = None if words[0] == "popd" or directory == "-" else resolve(directory, base)
        elif os.path.basename(words[0]) in SHELLS and depth < MAX_DEPTH:
            string, script, _ = interpreter(words)
            if string is not None:
                yield from commands(string, base, depth + 1)
            elif "-s" in words or script is None:
                for read_text in streams:
                    yield from commands(read_text, base, depth + 1)


def root_of(directory):
    """Return the first ancestor (itself included) that has `.git`, directory or file."""
    while not os.path.exists(os.path.join(directory, ".git")):
        parent = os.path.dirname(directory)
        if parent == directory:
            return None
        directory = parent
    return directory


def atelier_root(base):
    """Return the repository root of `base` if it has the manifest, otherwise None."""
    root = base and root_of(base)
    if root and os.path.isfile(os.path.join(root, ".claude", "project.json")):
        return root
    return None


def lineage(path):
    """Return `path` and all its ancestors."""
    paths = {path}
    while path != os.path.dirname(path):
        path = os.path.dirname(path)
        paths.add(path)
    return paths


def rm_targets(words):
    """Return the targets of a recursive `rm`, nothing if it is not recursive."""
    end = words.index("--") if "--" in words else len(words)
    options = words[1:end]
    if not any(RECURSIVE.fullmatch(word) for word in options):
        return []
    return [word for word in options if not word.startswith("-")] + words[end + 1 :]


def is_system(path):
    """Tell whether `path` is a system executable, not a script."""
    directories = (
        "/usr",
        "/bin",
        "/sbin",
        "/opt",
        *map(os.path.expanduser, ("~/.local/bin", "~/.cargo/bin")),
    )
    return any(path.startswith(d + os.sep) for d in directories)


def temporary(path):
    """Tell whether `path` is under `/tmp` or `$TMPDIR`."""
    directories = ("/tmp", os.environ.get("TMPDIR") or "/tmp")
    return any((path + os.sep).startswith(os.path.realpath(d) + os.sep) for d in directories)


def targets_root(words, base, cwd):
    if "/" in words[0] and os.path.basename(words[0]) in WRAPPERS:
        # `/usr/bin/env python3 s.py`: the wrapped command is what counts.
        words = strip_prefixes([os.path.basename(words[0]), *words[1:]])[1] or words
    is_rm = os.path.basename(words[0]) == "rm"
    _, script, arguments = interpreter(words)
    if not is_rm and script is None:
        return False
    roots = {root_of(cwd)}
    if base and not temporary(base):  # under the temporary directory: a throwaway test
        roots.add(root_of(base))
    roots.discard(None)
    tops = lineage(os.path.realpath(os.path.expanduser("~")))
    for root in roots:
        tops |= lineage(root)
    if is_rm:
        forbidden = tops | {os.path.join(root, ".git") for root in roots}
        return any(resolve(word, base) in forbidden for word in rm_targets(words))
    path = resolve(script, base)
    if path is None or is_system(path):
        return False
    direct = script == words[0]
    lexical = resolve(script, base, follow=False)
    # Direct execution: judged on the written path, `.venv` may point outside the repository.
    # Under an interpreter: judged on the real path, an outgoing link changes nothing.
    judged = (path, lexical) if direct else (path,)
    if any(c.startswith(root + os.sep) for c in judged for root in roots):
        return False
    if script == words[0] and os.path.basename(os.path.dirname(lexical)) == "bin":
        return False  # a tool, even outside the repository: `~/go/bin/x .`, `/tmp/v/bin/pip`
    return any(resolve(word, base) in tops for word in arguments)


def seconds(arguments):
    """Return the duration of a `sleep`: GNU adds up its arguments."""
    total = 0
    for word in arguments:
        if m := DURATION.fullmatch(word):
            total += float(m[1]) * UNITS[m[2].lower()]
    return total


def polls(words):
    """Tell whether the command queries the state of a file or a process."""
    head, arguments = words[0], words[1:]
    if head in ("[", "[[", "test"):
        return any(re.fullmatch(r"-[defs]", word) for word in arguments)
    if head == "grep":
        return any(re.fullmatch(r"-[a-zA-Z]*q[a-zA-Z]*", word) for word in arguments)
    return head == "pgrep" or (head == "kill" and "-0" in arguments)


def waits(sequence):
    """Tell whether the sequence of commands waits.

    A loop that sleeps without polling anything does not wait: it is the load loop
    of a concurrency harness. An `until` polls by construction.
    """
    loops = []  # per open loop: [polls, sleeps]
    for words, _ in sequence:
        head = words[0]
        if head in ("while", "until", "for"):
            loops.append([head == "until", False])
        elif head == "done":
            if loops and all(loops.pop()):
                return True
        elif head == "inotifywait" or (
            head == "tail" and any(FOLLOW.fullmatch(word) for word in words[1:])
        ):
            return True
        elif head == "sleep":
            if seconds(words[1:]) >= 30:
                return True
            for loop in loops:
                loop[1] = True
        elif polls(words):
            for loop in loops:
                loop[0] = True
    return any(all(loop) for loop in loops)


def sweeps(words):
    """Return True for a mutation tool invocation that is not a read-only form."""
    words = [os.path.basename(words[0]), *words[1:]]
    if INTERPRETER.fullmatch(words[0]) and words[1:2] == ["-m"]:
        words = words[2:]
    if not words:
        return False
    words = [os.path.basename(words[0]), *words[1:]]
    if words[0] == "cargo":
        # `cargo +nightly mutants`: the toolchain is not a subcommand.
        words = [w for i, w in enumerate(words) if not (i == 1 and w.startswith("+"))]
        if words[1:2] != ["mutants"]:
            return False
        return words[2:3] == [] or words[2] not in CARGO_MUTANTS_READ_ONLY
    if words[0] not in MUTATIONS:
        return False
    allowed = MUTMUT_READ_ONLY if words[0] == "mutmut" else STRYKER_READ_ONLY
    return words[1:2] == [] or words[1] not in allowed


def bare_suite(words):
    words = [os.path.basename(words[0]), *words[1:]]
    if INTERPRETER.fullmatch(words[0]) and words[1:2] == ["-m"]:
        words = words[2:]
    for runner in RUNNERS:
        if words[: len(runner)] == runner:
            arguments = words[len(runner) :]
            if runner == ["go", "test"] and "-c" in arguments:
                return False
            return not RUNS_NOTHING.intersection(arguments) and not any(
                FILTER.match(word)
                or not (word.startswith("-") or word.isdigit() or word in NO_TARGET)
                for word in arguments
            )
    return False


def reason(command, cwd):
    if len(command) > MAX_LENGTH or not os.path.isdir(cwd):
        return None
    cwd = os.path.realpath(cwd)
    sequence = list(commands(command, cwd))

    if any(readable and targets_root(words, base, cwd) for words, base, readable in sequence):
        return (
            "Atelier guard: this command targets the repository root, one of its "
            "ancestors, its `.git` or `$HOME`. A directory given to a deletion or to a "
            "repro script can be emptied with no way back: pass a fresh directory "
            "under the scratchpad, or let the script create its own base "
            "(`tempfile.mkdtemp`)."
        )

    # The rest is judged where each command runs: unknown base, nothing applies.
    # Waiting and mutations: the starting point or the base is enough (PA2-2). Bare
    # suite: the base alone.
    origin = atelier_root(cwd)
    agent_sequence = [(words, 1) for words, base, _ in sequence if origin or atelier_root(base)]
    sequence = [(words, r) for words, base, _ in sequence if (r := atelier_root(base))]

    if waits(agent_sequence):
        return (
            "Atelier guard: a subagent does not wait. A subagent's cache lives five "
            "minutes; every wake-up after a wait rewrites your whole context. If the "
            "command is short, run it in the foreground, without a waiting loop. If "
            "it is long (mutation pass, full suite outside a gate, slow build), do "
            "not wait for it: end your mandate by giving the exact command and the "
            "file where it will write its verdict; the orchestrator runs it in the "
            "background and hands the verdict to a fresh agent."
        )

    # Any subagent, whatever its type: a tester delegated to a general-purpose agent
    # (plugin not loaded) carries no tester `agent_type`. `main()` already let the main
    # thread through.
    if any(sweeps(words) for words, _ in agent_sequence):
        return (
            "Atelier guard: a subagent does not run or write mutations. The mutation "
            "pass is a long job, run by the orchestrator in the background; you write "
            "the test that kills a named mutant. Read-only inspection (`mutmut "
            "results`, `mutmut show`, `cargo mutants --list`, `--version`) is allowed."
        )

    if any(
        bare_suite(words) and os.path.isfile(os.path.join(root, ".githooks", "atelier-tests.py"))
        for words, root in sequence
    ):
        return (
            "Atelier guard: no bare test suite. Go through "
            "`.githooks/atelier-tests.py delta -- <filter>`: it returns the count and "
            "the failures, and pours the rest into a log. For a single test, name it "
            "(`pytest tests/a.py`, `pytest -k name`) and filter its output "
            "(`2>&1 | grep -E ...` or `| tail -20`)."
        )
    return None


def main():
    try:
        if hasattr(signal, "SIGALRM"):
            signal.signal(signal.SIGALRM, lambda *_: os._exit(0))
            signal.alarm(TIME_LIMIT)
        entry = json.load(sys.stdin)
        subagent = entry.get("agent_id") or entry.get("agent_type")
        if not subagent or entry.get("tool_name") != "Bash":
            return  # main thread: it has its own guards
        command = (entry.get("tool_input") or {}).get("command") or ""
        cwd = entry.get("cwd") or os.getcwd()
        motive = reason(command, cwd)
        if motive:
            json.dump(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": motive,
                    }
                },
                sys.stdout,
            )
    except Exception:  # noqa: BLE001, S110 — invariant "a hook never fails in a blocking way": any abnormal input = let it through
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
