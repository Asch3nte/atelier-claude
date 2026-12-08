#!/usr/bin/env bash
# The atelier's gate runner. Stack-agnostic: it knows no command, it reads them
# in .claude/project.json.
#   usage: atelier-gate.sh <gate-name>
#          atelier-gate.sh --verdict <gate-name>
# `--verdict`: one line per step, step output in one log per step, and for the
# pre-commit gate a fingerprint that skips a gate already green on the same
# tree, the same index and the same branch less than 30 min ago (manifest key
# `fingerprint_without_index: true`, formerly `empreinte_sans_index`: the index
# is no longer part of it).
# Manifest keys: `gates`, `commands`, `fingerprint_without_index`; the former
# French keys (`portes`, `commandes`, `empreinte_sans_index`) are read when the
# English one is absent, and both at once is a manifest error (exit 2).
# The steps receive ATELIER_GATE_RUNNING=<gate> (and its former name
# ATELIER_PORTE_EN_COURS). A gate launched by a step (hook of a step's
# `git commit`) is nested: neither lock nor cache, and its logs in a directory
# of its own for that call (otherwise it waited for the lock held by the outer
# gate, which waits for its step: deadlock).
# ATELIER_NO_CACHE=1 (formerly ATELIER_SANS_CACHE) runs the gate even if cached.
# Scope check (pre-commit gate only, before any step and outside the cache: it
# runs on every call): on a branch other than the main one (exactly the value of
# `tests.main_branch`, formerly `tests.branche_principale`, `main` if the key is
# absent; no prefix stripping, no fallback; /atelier-init writes it), the commit
# requires `.atelier/batches/<branch>.md` with a
# `Scope: docs/scoping/<feature>.md` (or `docs/SCOPE.md`) line pointing to a
# document marked `Status: validated`, or an `Exempt: fix|refactor|listed —
# <reason>` line. Both are read in the commit's index, as regular files, by
# literal path. Otherwise FAIL (exit 1). The main branch is read in the same
# index: an untracked manifest, a non-regular entry, unreadable JSON or wrong
# types refuse the check, with the message saying what to fix.
# Detached HEAD and outside git: the check says it is skipped, on one line.
# Fragment check (same gate, after a passed scope check), in projects equipped
# with .githooks/atelier-tracking.py: at the batch's first commit (no commit of
# HEAD out of the main branch), the index must hold no fragment
# .atelier/batches/*.md that the main branch's tree holds (merged, not
# consolidated: FAIL, the message gives the command), nor the branch's own
# fragment with the main branch's content. Not equipped (first commit only), or
# main branch unreadable: one info line. Equipped but the script is not a file: exit 2.
set -uo pipefail

_ag_nested="${ATELIER_GATE_RUNNING:-${ATELIER_PORTE_EN_COURS:-}}"

_ag_verdict=
for _ag_a in "$@"; do [ "$_ag_a" = "--verdict" ] && _ag_verdict=1; done
if [ -n "$_ag_verdict" ]; then
  if [ "$#" -ne 2 ]; then _ag_gate=; elif [ "$1" = "--verdict" ]; then _ag_gate="$2"; else _ag_gate="$1"; fi
  case "$_ag_gate" in ""|-*) echo "usage: $0 [--verdict] <gate>" >&2; exit 2 ;; esac
else
  _ag_gate="${1:-}"
  if [ -z "$_ag_gate" ]; then echo "usage: $0 <gate>" >&2; exit 2; fi
fi

_ag_root="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
_ag_manifest="$_ag_root/.claude/project.json"
_ag_gitdir="$(git rev-parse --absolute-git-dir 2>/dev/null || true)"

# What the scope check sees (pre-commit gate only, empty otherwise): `nogit`,
# `detached`, `error`, or the full ref of the branch. `symbolic-ref -q` exits 1 on
# a detached HEAD and 128 on a git error: only the first one is skipped.
_ag_head=
if [ "$_ag_gate" = "pre-commit" ]; then
  if [ -z "$_ag_gitdir" ]; then
    _ag_head=nogit
  else
    _ag_head="$(cd "$_ag_root" && git symbolic-ref -q HEAD 2>/dev/null)"
    case "$?" in 0) ;; 1) _ag_head=detached ;; *) _ag_head=error ;; esac
    [ -n "$_ag_head" ] || _ag_head=error
  fi
fi

# A verdict other than PASS never leaves a fingerprint of the pre-commit gate
# behind it: otherwise the next call would skip a red gate.
forget_fingerprint() {
  if [ -n "$_ag_verdict" ] && [ "$_ag_gate" = "pre-commit" ] && [ -n "$_ag_gitdir" ] && [ -z "${CI:-}" ] \
     && [ -z "$_ag_nested" ]; then
    _ag_j="$_ag_gitdir/atelier/gate-pre-commit.json"
    # Removal impossible (directory not writable): we rewrite the JSON as FAIL,
    # failing which the next call would skip a red gate.
    rm -f "$_ag_j" 2>/dev/null || [ ! -e "$_ag_j" ] \
      || printf '{"format": 1, "verdict": "FAIL"}' > "$_ag_j" 2>/dev/null \
      || echo "atelier: gate cache cannot be invalidated: $_ag_j"
  fi
}

if [ ! -f "$_ag_manifest" ]; then
  echo "atelier: no manifest ($_ag_manifest) — project not bootstrapped." >&2
  echo "atelier: run /atelier-init in Claude Code." >&2
  forget_fingerprint; exit 2
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "atelier: python3 is required to read the manifest." >&2; forget_fingerprint; exit 2
fi

# Prints one "key<TAB>command" line per step of the gate. Any unexpected shape
# (non-object root, non-list gate, non-string step...) = unreadable manifest;
# the output is only emitted once all the steps are validated, and the reader's
# exit code is checked: never an « empty gate » on a crash.
# The command is encoded (`\` `\n` `\r` `\t`, decoded by `printf %b` and by the
# --verdict mode): a multi-line command runs whole, instead of being cut into
# steps (measured before the fix: "true\nfalse" -> PASS). A key cannot hold what
# would cut it, nor a command a null byte, nor be empty (the line "\tcmd" lost
# its key on splitting: the command became the key, and the step a green
# without running anything). The markers start with \r, which no key holds and
# which the encoding removes from commands: a key cannot imitate them.
_ag_steps="$(python3 -S - "$_ag_manifest" "$_ag_gate" "$_ag_root" "$_ag_head" <<'PY'
import _signal,sys
# Same handler as the gate, below: see its comments.
_received=[]
def _on_signal(n,_f):
    _received.append(128+n); sys.exit(128+n)
sys.unraisablehook=lambda u: _received or sys.__unraisablehook__(u)
for _s in (_signal.SIGINT, _signal.SIGTERM, _signal.SIGHUP):
    if _signal.getsignal(_s)!=_signal.SIG_IGN:
        _signal.signal(_s, _on_signal)
import json,os,re,shlex
def invalid(reason):
    print("\rINVALID_MANIFEST\t%s"%reason); sys.exit(0)
def encode(s):
    return s.replace("\\","\\\\").replace("\n","\\n").replace("\r","\\r").replace("\t","\\t")
# D2: English key first, former French key if absent; both = manifest error.
FORMER={"gates":"portes","commands":"commandes","fingerprint_without_index":"empreinte_sans_index"}
TESTS_FORMER={"main_branch":"branche_principale"}
def spelling(m,new,former=FORMER):
    return new if new in m else former[new] if former[new] in m else None
def shown(s):
    """User text on one line of the verdict: no control character, bounded."""
    s="".join(c if c.isprintable() else "?" for c in s)
    return s if len(s)<=160 else s[:160]+"…"
DECLARATION=re.compile(r"(Scope|Exempt):(.*)")
EXEMPTION=re.compile(r"(\S+?)\s*(?:—|-|:)\s+(.*)")
EXEMPT_TYPES=("fix","refactor","listed")
SCOPE_PATH=re.compile(r"docs/SCOPE\.md|docs/scoping/[^/].*\.md")
MIN_REASON=10  # non-blank characters
MANIFEST_REL=".claude/project.json"
REGULAR=("100644","100755")
def git(root,*args,env=None):
    """stdout (bytes) of a git command run at root; OSError if it fails.
    --literal-pathspecs (S13): a path holding * ? [ is never a pattern."""
    import subprocess
    r=subprocess.run(["git","--literal-pathspecs","-C",root]+list(args),capture_output=True,env=env)
    if r.returncode!=0:
        raise OSError(0,(r.stderr.decode("utf-8","replace").strip() or "git %s failed"%args[0]))
    return r.stdout
def index_entry(root,rel,env=None):
    """(mode, blob) of rel at stage 0 of the index the commit is built from
    (GIT_INDEX_FILE, inherited from git commit), "unmerged", or None if absent.
    Exact path only: ls-files also lists what lies under a directory named rel."""
    unmerged=False
    for rec in git(root,"ls-files","-s","-z","--",rel,env=env).split(b"\0"):
        meta,_,path=rec.partition(b"\t")
        if path!=os.fsencode(rel): continue
        mode,blob,stage=meta.decode().split()
        if stage=="0": return mode,blob
        unmerged=True
    return "unmerged" if unmerged else None
def blob_text(root,blob):
    return git(root,"cat-file","blob",blob).decode("utf-8",errors="replace")
def indexed_text(root,rel,missing):
    """(None, text) for a regular file of the commit's index (S5, S14), else
    (reason, None); `missing` is the reason when rel is nowhere."""
    try:
        entry=index_entry(root,rel)
        if entry is None:
            # S16: `git commit -- <paths>` builds the commit from a temporary index;
            # a file added to the working index but left out of the commit is there.
            if "GIT_INDEX_FILE" in os.environ:
                env={k:v for k,v in os.environ.items() if k!="GIT_INDEX_FILE"}
                if index_entry(root,rel,env) is not None:
                    return "%s is not in the index of this commit: git add it and include it in the commit"%shown(rel),None
            path=os.path.join(root,rel)
            if not os.path.lexists(path): return missing,None
            if os.path.isdir(path) and not os.path.islink(path): return not_regular(rel,"directory"),None
            return untracked(root,rel),None
        if entry=="unmerged": return "%s: unreadable (unmerged in the index)"%shown(rel),None
        mode,blob=entry
        if mode not in REGULAR:
            return not_regular(rel,{"120000":"symbolic link","160000":"gitlink"}.get(mode,"mode "+mode)),None
        return None,blob_text(root,blob)
    except OSError as e:
        return "%s: unreadable (%s)"%(shown(rel),shown(e.strerror or str(e))),None
def untracked(root,rel):
    ignored=git(root,"ls-files","-o","-i","--exclude-standard","--",rel)  # untracked and ignored
    add="git add -f" if ignored else "git add"
    return "%s is not tracked by git: run \"%s %s\" (the check reads the index)"%(shown(rel),add,shown(rel))
def not_regular(rel,what):
    return "%s must be a regular file tracked by git (here: %s)"%(shown(rel),what)
class Refusal(Exception):
    pass
def main_branch(root):
    """The main branch, left alone by the scope check: the exact value of
    tests.main_branch (formerly tests.branche_principale), `main` if the key is
    absent. One rule: no prefix stripping, no fallback. The manifest is read in
    the commit's index (S12); one that cannot be read there refuses the check."""
    why,text=indexed_text(root,MANIFEST_REL,"%s does not exist"%MANIFEST_REL)
    if why: raise Refusal("%s: fix it to run the scope check"%why)
    try:
        src=json.loads(text)
    except (ValueError,RecursionError) as e:
        raise Refusal("%s (as staged) is not valid JSON (%s): fix it and git add it"%(MANIFEST_REL,shown(str(e))))
    tests=src.get("tests",{}) if isinstance(src,dict) else None
    if not isinstance(tests,dict):
        raise Refusal("%s (as staged): the root and 'tests' must be objects: fix it and git add it"%MANIFEST_REL)
    if "main_branch" in tests and "branche_principale" in tests:
        print("\rMANIFEST_ERROR\tboth 'tests.main_branch' and 'tests.branche_principale' are set; keep only 'tests.main_branch'"); sys.exit(0)
    key=spelling(tests,"main_branch",TESTS_FORMER)
    if key is None: return "main"
    name=tests[key]
    if not isinstance(name,str) or not name.strip() or name!=name.strip() or name.startswith("refs/heads/"):
        raise Refusal("%s (as staged): tests.%s must be a non-empty branch name, short (no refs/heads/, no surrounding space): fix it and git add it"%(MANIFEST_REL,key))
    return name
def scope(root,head):
    """Scope check of the pre-commit gate. Returns (marker, text, main): ("", "", "")
    when not concerned (main branch), SCOPE_OK / SCOPE_SKIPPED with one info line,
    SCOPE_REFUSED with the reason; `main` says which branches are left alone."""
    if head=="nogit": return "SCOPE_SKIPPED","not a git repository, check skipped",""
    if head=="detached": return "SCOPE_SKIPPED","detached HEAD, check skipped",""
    if head=="error" or not head.startswith("refs/heads/"):
        return "SCOPE_REFUSED","cannot read the current branch (git symbolic-ref HEAD)",""
    branch=head[len("refs/heads/"):]
    try:
        main=main_branch(root)
    except Refusal as e:
        return "SCOPE_REFUSED",str(e),""
    said="'%s'"%shown(main)
    if main==branch: return "","",""
    rel=".atelier/batches/%s.md"%branch
    why,text=indexed_text(root,rel,"no declaration file %s"%shown(rel))
    if why: return "SCOPE_REFUSED",why,said
    found=None
    for line in text.splitlines():
        hit=DECLARATION.match(line.strip().lstrip("﻿").lstrip())
        if hit: found=hit; break
    if not found:
        return "SCOPE_REFUSED","%s: no line starting with \"Scope:\" or \"Exempt:\""%shown(rel),said
    kind,value=found.group(1),found.group(2).strip()
    if kind=="Exempt":
        hit=EXEMPTION.fullmatch(value)
        if not hit:
            return "SCOPE_REFUSED","%s: \"Exempt:\" expects \"Exempt: fix|refactor|listed — <reason>\""%shown(rel),said
        etype,reason=hit.group(1),hit.group(2).strip()
        if etype not in EXEMPT_TYPES:
            return "SCOPE_REFUSED","%s: unknown exemption type '%s' (fix, refactor or listed)"%(shown(rel),shown(etype)),said
        n=sum(1 for c in reason if not c.isspace())
        if n<MIN_REASON:
            return "SCOPE_REFUSED","%s: exemption reason too short (%d non-blank character(s), at least %d)"%(shown(rel),n,MIN_REASON),said
        return "SCOPE_OK","exempt (%s): %s"%(etype,shown(reason)),""
    parts=value.split("/")
    if not SCOPE_PATH.fullmatch(value) or "\0" in value or any(p in ("",".","..") for p in parts):
        return "SCOPE_REFUSED","%s: Scope '%s' is neither docs/SCOPE.md nor docs/scoping/<feature>.md"%(shown(rel),shown(value)),said
    why,text=indexed_text(root,value,"%s: Scope %s does not exist"%(shown(rel),shown(value)))
    if why: return "SCOPE_REFUSED",why,said
    status=None
    for line in text.splitlines():
        t=line.strip().lstrip("﻿").strip()
        if t.startswith("Status:"): status=t; break
    if status!="Status: validated":
        return "SCOPE_REFUSED","%s is not validated (%s)"%(shown(value),shown(status) if status else "no \"Status: validated\" line"),said
    return "SCOPE_OK","%s (Status: validated)"%shown(value),""
TRACKING_TOOL=".githooks/atelier-tracking.py"
FRAGMENTS=".atelier/batches/"
def fragments(root,branch):
    """Fragment check of the pre-commit gate, after a passed scope check. Returns
    (marker, text): ("", "") when nothing to say, TRACKING_SKIPPED with one info
    line, TRACKING_REFUSED with the reason, TRACKING_MISSING (exit 2). Equipped =
    TRACKING_TOOL present. Only the batch's first commit (no commit of HEAD out of
    the main branch) is checked, and only then is "not equipped" said: its index must hold no fragment that the main
    branch's tree holds (merged, not consolidated), nor the branch's own fragment
    with main's very content (a merged name reused)."""
    tool=os.path.join(root,TRACKING_TOOL)
    equipped=os.path.lexists(tool)
    if equipped and not os.path.isfile(tool):
        return "TRACKING_MISSING","%s is not a file (dangling link?): copy it again from the atelier's templates/"%TRACKING_TOOL
    try:
        main=main_branch(root)
    except Refusal as e:
        return "TRACKING_SKIPPED",str(e)
    commit=None
    for ref in ("refs/heads/"+main,"refs/remotes/origin/"+main):  # as atelier-tracking.py
        try:
            commit=git(root,"rev-parse","-q","--verify",ref+"^{commit}").decode().strip(); break
        except OSError:
            continue
    try:
        if commit is None: raise OSError(0,"")
        first=git(root,"rev-list","--count",commit+"..HEAD").strip()==b"0"
    except OSError:
        return "TRACKING_SKIPPED","main branch '%s' or HEAD unreadable, fragment check skipped"%shown(main)
    if not first: return "",""
    if not equipped:  # said once per batch, at its first commit
        return "TRACKING_SKIPPED","no %s, fragment check skipped"%TRACKING_TOOL
    merged={}
    for rec in git(root,"ls-tree","-r","-z",commit,"--",FRAGMENTS).split(b"\0"):
        meta,_,path=rec.partition(b"\t")
        if len(meta.split())==3 and meta.split()[1]==b"blob": merged[path]=meta.split()[2]
    own=os.fsencode(FRAGMENTS+branch+".md")
    hits=[]; raw=[]
    for rec in git(root,"ls-files","-s","-z","--",FRAGMENTS).split(b"\0"):
        meta,_,path=rec.partition(b"\t")
        fields=meta.split()
        if len(fields)!=3 or fields[2]!=b"0" or path not in merged: continue
        if path==os.fsencode(FRAGMENTS+main+".md"): continue  # never consolidated
        if path==own and fields[1]!=merged[path]: continue  # this batch's declaration, reused name
        hits.append(shown(os.fsdecode(path))); raw.append(path)
    if not hits: return "",""
    # Gone from the working copy but still in the index: the consolidation is
    # done and not staged; "consolidate" would only say "nothing to consolidate".
    staged=[os.fsdecode(p) for p in raw if not os.path.lexists(os.path.join(root,os.fsdecode(p)))]
    # Commands printed below must work from any directory (the hook inherits the
    # cwd of git commit).
    cd="" if os.path.realpath(os.getcwd())==os.path.realpath(root) else "cd %s && "%shlex.quote(root)
    if staged:
        tmp=os.environ.get("GIT_INDEX_FILE")
        if tmp:
            try:
                real=os.path.join(root,git(root,"rev-parse","--git-path","index",env={k:v for k,v in os.environ.items() if k!="GIT_INDEX_FILE"}).decode().strip())
            except OSError:
                real=None
            if real is None or os.path.realpath(tmp)!=os.path.realpath(real):
                # `git commit -- <paths>`: the commit is built from a temporary index
                # that holds HEAD plus those paths only, so the staged deletion is not in it.
                return "TRACKING_REFUSED","first commit of the batch: %d fragment(s) merged in '%s' are in the index of this commit (%s) because it is built from a temporary index (git commit with paths): commit without paths, or add the consolidation's paths to the commit (%s, plus the tracking file and its archive that it changed)"%(
                    len(raw),shown(main),", ".join(hits[:3])+(" (+%d)"%(len(hits)-3) if len(hits)>3 else ""),
                    " ".join(shlex.quote(p) for p in staged))
        left=len(raw)-len(staged)
        return "TRACKING_REFUSED","first commit of the batch: %d fragment(s) merged in '%s' still in the index (%s): %sstage the consolidation with \"%sgit add -A -- %s\" plus the tracking file and its archive that it changed, then commit"%(
            len(raw),shown(main),", ".join(hits[:3])+(" (+%d)"%(len(hits)-3) if len(hits)>3 else ""),
            "" if not left else "%d of them still to consolidate: run \"%spython3 %s consolidate\", then "%(left,cd,TRACKING_TOOL),
            cd," ".join(shlex.quote(p) for p in staged))
    run="run \"%spython3 %s consolidate\""%(cd,TRACKING_TOOL)
    if hits==[shown(os.fsdecode(own))]:
        ownpath=os.path.join(root,os.fsdecode(own))
        if os.path.isfile(ownpath) and not os.path.islink(ownpath):
            try: written=git(root,"hash-object","--",os.fsdecode(own)).decode().strip()!=merged[own]
            except OSError: written=False
            if written:  # the new declaration is on disk, not in the index
                return "TRACKING_REFUSED","first commit of the batch: this batch's declaration %s is written but not staged (the index still holds the fragment merged in '%s'): stage it with \"%sgit add -- %s\", then commit"%(hits[0],shown(main),cd,shlex.quote(os.fsdecode(own)))
        return "TRACKING_REFUSED","first commit of the batch: %s is the fragment already merged in '%s' (reused branch name): %s, then write this batch's declaration"%(hits[0],shown(main),run)
    return "TRACKING_REFUSED","first commit of the batch: %d fragment(s) merged in '%s' still in the index (%s%s): %s and commit its changes"%(
        len(hits),shown(main),", ".join(hits[:3])," (+%d)"%(len(hits)-3) if len(hits)>3 else "",run)
try:
    try:
        m=json.load(open(sys.argv[1]))
    except Exception as e:
        invalid(e)
    if not isinstance(m,dict): invalid("the root is not an object")
    for new,former in FORMER.items():
        if new in m and former in m:
            print("\rMANIFEST_ERROR\tboth '%s' and '%s' are set; keep only '%s'"%(new,former,new)); sys.exit(0)
    gate=sys.argv[2]
    gates_key=spelling(m,"gates") or "gates"
    cmds_key=spelling(m,"commands") or "commands"
    gates=m.get(gates_key)
    cmds=m.get(cmds_key)
    gates={} if gates is None else gates
    cmds={} if cmds is None else cmds
    if not isinstance(gates,dict): invalid("'%s' is not an object"%gates_key)
    if not isinstance(cmds,dict): invalid("'%s' is not an object"%cmds_key)
    if gate not in gates:
        print("\rUNKNOWN_GATE\t%s"%(", ".join(sorted(gates)) or "(none)")); sys.exit(0)
    if not isinstance(gates[gate],list): invalid("gate '%s' is not a list"%gate)
    lines=[]
    for key in gates[gate]:
        if not isinstance(key,str): invalid("step of gate '%s' that is not a string"%gate)
        if not key or any(c in key for c in "\t\n\r\0"):
            invalid("step key %s: empty, tab, line break or null byte"%json.dumps(key))
        if key not in cmds:
            lines.append("\rMISSING\t%s"%encode(key)); continue
        cmd="%s"%(cmds[key],)
        if "\0" in cmd: invalid("command %s: null byte"%json.dumps(key))
        lines.append("%s\t%s"%(key,encode(cmd)))
    # Scope check last: a manifest error, then a missing command (exit 2), come first.
    if gate=="pre-commit" and sys.argv[4] and not any(l.startswith("\rMISSING") for l in lines):
        marker,text,said=scope(sys.argv[3],sys.argv[4])
        if marker=="SCOPE_REFUSED":
            print("\rSCOPE_REFUSED\t%s\t%s"%(said,text)); sys.exit(0)
        if marker=="SCOPE_OK":
            tmarker,ttext=fragments(sys.argv[3],sys.argv[4][len("refs/heads/"):])
            if tmarker in ("TRACKING_REFUSED","TRACKING_MISSING"):
                print("\r%s\t%s"%(tmarker,ttext)); sys.exit(0)
            if tmarker: lines.insert(0,"\r%s\t%s"%(tmarker,ttext))
        if marker:
            lines.insert(0,"\r%s\t%s"%(marker,text))
    print("\n".join(lines))
    if _received: sys.exit(_received[0])  # last: bash only sees the exit code
except SystemExit:
    raise
except BaseException as e:
    invalid("%s: %s"%(type(e).__name__,e))
PY
)" || {
  _ag_code=$?; forget_fingerprint
  case "$_ag_code" in 129|130|143) exit "$_ag_code" ;; esac  # signal received by the reader alone
  echo "atelier: unreadable manifest — reader failed (code $_ag_code)" >&2; exit 2
}

case "$_ag_steps" in
  $'\r'INVALID_MANIFEST*) echo "atelier: unreadable manifest — ${_ag_steps#*$'\t'}" >&2; forget_fingerprint; exit 2 ;;
  $'\r'MANIFEST_ERROR*)   echo "atelier: manifest error — ${_ag_steps#*$'\t'}" >&2; forget_fingerprint; exit 2 ;;
  $'\r'UNKNOWN_GATE*)     echo "atelier: gate '$_ag_gate' missing from the manifest. Known gates: ${_ag_steps#*$'\t'}" >&2; forget_fingerprint; exit 2 ;;
  $'\r'SCOPE_REFUSED*)
    # Same stream as each mode's verdict: stdout in --verdict, stderr otherwise.
    _ag_fd=2; [ -n "$_ag_verdict" ] && _ag_fd=1
    {
      _ag_why="${_ag_steps#*$'\t'}"; _ag_main="${_ag_why%%$'\t'*}"; _ag_why="${_ag_why#*$'\t'}"
      echo "✗ scope — $_ag_why"
      if [ -n "$_ag_main" ]; then  # empty: manifest or branch problem, not a scope one
        echo "atelier: this branch needs a validated scope or a declared exemption, in .atelier/batches/<branch>.md:"
        echo "atelier:   run /atelier-scope, then write \"Scope: docs/scoping/<feature>.md\" (document marked \"Status: validated\");"
        echo "atelier:   or write \"Exempt: fix|refactor|listed — <reason, at least 10 characters>\"."
        echo "atelier: no declaration needed on the main branch: $_ag_main (tests.main_branch in .claude/project.json)."
      fi
      echo "GATE $_ag_gate: FAIL (scope)"
    } >&"$_ag_fd"
    forget_fingerprint; exit 1 ;;
  $'\r'TRACKING_REFUSED*)
    _ag_fd=2; [ -n "$_ag_verdict" ] && _ag_fd=1
    { echo "✗ tracking — ${_ag_steps#*$'\t'}"; echo "GATE $_ag_gate: FAIL (tracking)"; } >&"$_ag_fd"
    forget_fingerprint; exit 1 ;;
  $'\r'TRACKING_MISSING*) echo "atelier: ${_ag_steps#*$'\t'}" >&2; forget_fingerprint; exit 2 ;;
esac
# The scope line, if any, comes first: it is cut from the steps and shown by each mode.
_ag_scope=
case "$_ag_steps" in
  $'\r'SCOPE_OK$'\t'*|$'\r'SCOPE_SKIPPED$'\t'*)
    _ag_scope="${_ag_steps%%$'\n'*}"
    case "$_ag_steps" in *$'\n'*) _ag_steps="${_ag_steps#*$'\n'}" ;; *) _ag_steps= ;; esac
    case "$_ag_scope" in
      $'\r'SCOPE_OK*) _ag_scope="✓ scope — ${_ag_scope#*$'\t'}" ;;
      *)               _ag_scope="~ scope: ${_ag_scope#*$'\t'}" ;;
    esac ;;
esac
# Then the fragment check's info line, if any (pre-commit, scope passed).
_ag_tracking=
case "$_ag_steps" in
  $'\r'TRACKING_SKIPPED$'\t'*)
    _ag_tracking="${_ag_steps%%$'\n'*}"
    case "$_ag_steps" in *$'\n'*) _ag_steps="${_ag_steps#*$'\n'}" ;; *) _ag_steps= ;; esac
    _ag_tracking="~ tracking: ${_ag_tracking#*$'\t'}" ;;
esac
if [ -z "$_ag_steps" ]; then
  [ -n "$_ag_scope" ] && echo "$_ag_scope"
  [ -n "$_ag_tracking" ] && echo "$_ag_tracking"
  echo "atelier: gate '$_ag_gate' is empty, nothing to do."; exit 0
fi
export ATELIER_GATE_RUNNING="$_ag_gate"
export ATELIER_PORTE_EN_COURS="$_ag_gate"

if [ -n "$_ag_verdict" ]; then
  [ -n "$_ag_scope" ] && echo "$_ag_scope"
  [ -n "$_ag_tracking" ] && echo "$_ag_tracking"
  # `exec`: the gate's process becomes python, so that a SIGTERM sent to the
  # gate reaches the handler that cleans up the temporary index.
  # The steps go through descriptor 3, not through argv: a string of more than
  # 128 KiB gave E2BIG there, rc=126 (measured before the fix). The steps do not
  # inherit it: subprocess closes descriptors >= 3 (close_fds, default;
  # measured: /proc/<pid>/fd/3 absent in the step, read or not).
  exec python3 -S - "$_ag_root" "$_ag_manifest" "$_ag_gate" "$_ag_gitdir" "$_ag_nested" 3<<<"$_ag_steps" <<'PY'
import _signal, sys
# Handler as the FIRST statement, python started with `-S` (no dependency on
# `site`: stdlib only): a SIGINT during the import of `site` or of the modules
# below exited with a trace, even with code 1 (measured, sweep). `_signal` and not
# `signal`: already in sys.modules on entry (measured), its import runs no python,
# whereas `import signal` pulls `enum`, where a SIGINT without handler exited with a
# trace or got lost (measured, sweep). Residue, before this code: SIGINT during
# interpreter initialisation, trace at line 0 (code 130) or `Fatal Python error` in
# code 1 (measured, sweep). Accepted residue, on the bash side: a SIGINT received
# during a startup `$(...)` is absorbed by bash (73/27,947 tries under 6 threads,
# 0/3,224 with one thread), or swallowed before the handler (1/~72,000); the gate then
# goes to the end, the verdict is true, the interruption is lost (measured, sweep).
# The contract only holds for a signal received by python: it does not end in PASS.
# A signal IGNORED on entry stays so (non-interactive `&` job, `nohup`).
# SystemExit in the main thread: the `finally` blocks run, and subprocess.run
# kills the running step before re-raising the exception
# (/usr/lib64/python3.14/subprocess.py:571-574, `except: process.kill()`).
# Without a handler, Python >= 3.8 exits by SIGINT (130) WITH a trace (measured):
# the handler only removes the trace.
# The SystemExit can fall into a weakref callback of the import, which swallows and
# prints it, and the gate went on to PASS (measured, sweep: « Exception ignored
# while calling weakref callback »): hence `_received`, read again before any
# verdict, and the hook that silences that print once the signal is received.
# `_held` defers the exit while a temporary is created or removed: cut there,
# mkdtemp has not returned its name or rmtree stops midway (`atelier-index-*`
# left over, measured).
_received, _held = [], False


def _on_signal(n, _f):
    _received.append(128 + n)
    if not _held:
        sys.exit(128 + n)


sys.unraisablehook = lambda u: _received or sys.__unraisablehook__(u)
for _s in (_signal.SIGINT, _signal.SIGTERM, _signal.SIGHUP):
    if _signal.getsignal(_s) != _signal.SIG_IGN:
        _signal.signal(_s, _on_signal)
import hashlib, json, os, re, shutil, stat, subprocess, tempfile, time
from subprocess import DEVNULL, PIPE, STDOUT

try:
    import fcntl
except ImportError:  # outside Unix: no lock
    fcntl = None


def honour_signal():
    """Releases the hold (`_held` drops) and exits if a signal has come."""
    global _held
    _held = False
    if _received:
        sys.exit(_received[0])


honour_signal()

root, manifest, gate, git_dir, nested = sys.argv[1:6]
with os.fdopen(3, "rb") as _f:
    steps = os.fsdecode(_f.read())
# Non UTF-8 hook locale: without this, '✓' raises UnicodeEncodeError after the steps.
sys.stdout.reconfigure(errors="replace")


def env_flag(*names):
    """The first of `names` set in the environment (new name first), or ''."""
    return next((os.environ[n] for n in names if os.environ.get(n, "") != ""), "")


CACHE = gate == "pre-commit" and bool(git_dir) and not os.environ.get("CI") and not nested
NO_CACHE = env_flag("ATELIER_NO_CACHE", "ATELIER_SANS_CACHE") not in ("", "0")
CACHE_JSON = os.path.join(git_dir, "atelier", "gate-pre-commit.json") if git_dir else ""
VALIDITY = 1800
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
# Verdict line of atelier-tests.py: `TESTS delta: ` (and the former `TESTS delta : `).
SUITE = re.compile(r"TESTS [^ ]+?( \[[^\]]*\])? ?: ")
# First diagnostic, rules b) to d): severity at the HEAD of the line (optional
# location before it), then a line that starts with a location, then the first line
# outside a code frame, diff, banner or progress. A « contains error » rule took
# lines of code, green tests and cargo's progress (18 real tool outputs,
# scratchpad adv1/corpus: 7 wrong diagnostics before, 0 after).
LOCATION = r"(?:(?!\d+:)[^\s:]+(?::\d+)+:?|\S+\(\d+,\d+\):)"  # f.py:3:5, f.ts(3,7): ; not 16:40:01
LOCATION_S = r"(?:[^\s:]+(?::\d+)+:?|\S+\(\d+,\d+\):)"  # 3:10 allowed before a severity (eslint)
SEVERE = re.compile(r"^(?:---\s+|%s\s+(?:-\s+)?)?(?:(?:thread\s+'[^']*'\s+(?:\(\d+\)\s+)?)?(?i:error|erreur|fatal|panic(?:ked)?|fail(?:ed|ure)?)\b|E\s)"
                    r"|^\w*(?:Error|Exception):" % LOCATION_S)
AT_HEAD = re.compile(r"^%s" % LOCATION)
OUTSIDE = re.compile(r"^(?:\d*\s*[|│]|\d*\s*[-+]\s|-->|=\s|\^|[=_!*#~-]{3,}"
                     r"|(?:Compiling|Checking|Finished|Running|Fresh|Download(?:ed|ing)|Updating|Locking"
                     r"|Blocking|Adding)\s|(?:platform|rootdir|configfile|cachedir|plugins|collecting|collected)\b)")


def say(line):
    print(line, flush=True)


def git(args, env=None):
    r = subprocess.run(["git"] + args, cwd=root, env=env, stdin=DEVNULL,
                       stdout=PIPE, stderr=DEVNULL)
    return r.returncode, r.stdout.decode("utf-8", "replace").strip()


def fingerprint():
    """SHA-256 of the tree (untracked included), of HEAD, of the index, of the
    branch, of the manifest and of the tool versions; None if a computation fails.
    The real index is only read: `git add -A` works on a copy."""
    global _held
    tmp = None
    try:
        _held = True
        tmp = tempfile.mkdtemp(prefix="atelier-index-")
        honour_signal()
        real = os.environ.get("GIT_INDEX_FILE") or os.path.join(git_dir, "index")
        copy = os.path.join(tmp, "index")  # missing if no real index
        if os.path.exists(real):
            # copy2: the index's date is kept, so git keeps its "racy" detection
            # (entry not older than the index); with copyfile, a file changed at
            # equal size in the same second as the staging stayed invisible
            # (measured: tree/blob read after add -A, copyfile -> old content, copy2 -> new).
            shutil.copy2(real, copy)
        env = dict(os.environ, GIT_INDEX_FILE=copy)
        # What is staged and the branch: a step may depend on them (lint-staged,
        # `git diff --cached`, branch guard), and `add -A` erases the first one
        # (measured before the fix: commit aborted, `git add`, second commit
        # skips the gate and passes the refused content).
        index = "none"
        if os.path.exists(copy):
            code, index = git(["write-tree"], env)  # conflicted index: failure, no cache
            if code != 0 or not index:
                return None
        code, ref = git(["symbolic-ref", "-q", "HEAD"])
        ref = ref if code == 0 and ref else "detached"
        if git(["add", "-A"], env)[0] != 0:
            return None
        code, tree = git(["write-tree"], env)
        if code != 0 or not tree:
            return None
        code, head = git(["rev-parse", "-q", "--verify", "HEAD"])
        with open(manifest, "rb") as f:
            raw = f.read()
        manif = hashlib.sha256(raw).hexdigest()
        # Optional key: only a boolean `true` enables it; any other case = index
        # included. Both spellings at once never reach here (refused by the reader).
        try:
            data = json.loads(raw)
            key = ("fingerprint_without_index" if "fingerprint_without_index" in data
                   else "empreinte_sans_index")
            without_index = data.get(key) is True
        except (ValueError, AttributeError, TypeError):
            without_index = False
        # A single login shell, like the steps; the marker isolates the versions
        # from any chatter of the profile.
        script = ('echo @@atelier-versions@@; for c in "rustc -V" "python3 -V" "node -v"; do '
                  'o=$($c 2>&1 </dev/null) || o=absent; [ -n "$o" ] || o=absent; '
                  'printf "%s\\n" "$o" | head -n1; done')
        r = subprocess.run(["bash", "-lc", script], cwd=root, stdin=DEVNULL,
                           stdout=PIPE, stderr=DEVNULL)
        versions = r.stdout.decode("utf-8", "replace").split("@@atelier-versions@@\n")[-1].splitlines()
        if len(versions) != 3:
            return None
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        _held = True
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        honour_signal()
    text = "format=1\ntree=%s\nhead=%s\n%sref=%s\nmanifest=%s\nrustc=%s\npython3=%s\nnode=%s\n" % (
        tree, head if code == 0 and head else "none", "" if without_index else "index=%s\n" % index,
        ref, manif, *versions)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def cache_age(fp):
    """Minutes since the PASS recorded for this fingerprint, or None."""
    try:
        with open(CACHE_JSON, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict) or type(d.get("format")) is not int or d["format"] != 1:
            return None
        date = d.get("date")
        if d.get("verdict") != "PASS" or d.get("fingerprint") != fp or type(date) not in (int, float):
            return None
        age = time.time() - date
    except FileNotFoundError:
        return None
    except Exception:
        # Unreadable, pathological JSON (RecursionError, MemoryError...): no cache,
        # and the faulty file goes if it can, without a trace.
        forget_cache()
        return None
    return int(age // 60) if 0 <= age < VALIDITY else None


def write_cache(fp):
    tmp = None
    try:
        os.makedirs(os.path.dirname(CACHE_JSON), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(CACHE_JSON), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"format": 1, "fingerprint": fp, "verdict": "PASS", "date": int(time.time())}, f)
        os.replace(tmp, CACHE_JSON)
        tmp = None
    except OSError:
        pass
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def invalidatable():
    """True if the JSON could be removed or rewritten: reading never skips on a
    PASS that a FAIL could not undo (measured before the fix: JSON 444 in
    atelier/ 555 -> FAIL, then the next call skips as PASS)."""
    return (os.access(os.path.dirname(CACHE_JSON), os.W_OK | os.X_OK)
            or os.access(CACHE_JSON, os.W_OK))


def forget_cache(verdict="FAIL"):
    """Removes the JSON; otherwise rewrites it without PASS (reading only skips on
    PASS); otherwise says so. True if no PASS remains; the gate's code does not change."""
    try:
        os.unlink(CACHE_JSON)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        pass
    try:
        with open(CACHE_JSON, "w", encoding="utf-8") as f:
            json.dump({"format": 1, "verdict": verdict}, f)
        return True
    except OSError:
        say("atelier: gate cache cannot be invalidated: %s" % CACHE_JSON)
        return False


def clean(line):
    return " ".join(ANSI.sub("", line).split())


def indent(line):
    line = ANSI.sub("", line)
    return len(line) - len(line.lstrip())


def diagnostic(lines, header=1):
    """First diagnostic of a step's log (the `header` lines of `$ ...` excluded)."""
    body = [(i, l) for i, l in enumerate(lines) if i >= header and not SUITE.match(l)]
    found = None
    for i, l in body:
        t = clean(l)
        if t.startswith("✗ "):
            found = t[2:]
            following = lines[i + 1] if i + 1 < len(lines) else ""
            if clean(following) and indent(following) > indent(l):
                found += " — " + clean(following)
            break
    texts = [clean(l) for _, l in body]
    for rule in (SEVERE.match, AT_HEAD.match, lambda t: t and not OUTSIDE.match(t), bool):
        if found is None:
            found = next((t for t in texts if rule(t)), None)
    if found is None:
        found = "(no output)"
    return found if len(found) <= 160 else found[:160] + "…"


def shown(path):
    rel = os.path.relpath(path, root)
    return path if rel == ".." or rel.startswith(".." + os.sep) else rel


def decode(cmd):
    """Inverse of the reader's encoding (`printf %b` of the classic mode)."""
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "r": "\r", "t": "\t"}.get(m.group(1), m.group(1)), cmd, flags=re.S)


# Same steps as the classic mode: same splitting as `read -r KEY CMD` with
# IFS=tab (edge tabs removed), then decoding.
step_list = []
for line in steps.split("\n"):
    key, _, cmd = line.strip("\t").partition("\t")
    if key:
        step_list.append((len(step_list) + 1, key, decode(cmd.lstrip("\t"))))
missing = [e for e in step_list if e[1] == "\rMISSING"]


def mine(d):
    """Real directory (not a link: os.lstat), ours, writable."""
    st = os.lstat(d)
    return stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and os.access(d, os.W_OK | os.X_OK)


def log_dir():
    """<git-dir>/atelier, otherwise ${TMPDIR:-/tmp}/atelier-gate-<uid>-<project> (reused
    from one call to the next, never removed: the paths shown point there), otherwise a
    new directory for this call; None if none. The fixed name is predictable: another
    account may occupy it (its directory, a link); it is then set aside, not followed."""
    candidates = []
    if git_dir:
        candidates.append(os.path.join(git_dir, "atelier"))
    project = hashlib.sha256(os.path.abspath(root).encode("utf-8", "surrogateescape")).hexdigest()[:8]
    candidates.append(os.path.join(os.environ.get("TMPDIR") or "/tmp", "atelier-gate-%d-%s" % (os.getuid(), project)))
    for d in candidates:
        try:
            os.makedirs(d, mode=0o700, exist_ok=True)
            if mine(d):
                return d
        except OSError:
            pass
    try:
        return tempfile.mkdtemp(prefix="atelier-gate-")
    except OSError:
        return None


LOCK_TIMEOUT = 600  # seconds; ATELIER_LOCK_TIMEOUT (integer >= 0) for the tests
try:
    _d = env_flag("ATELIER_LOCK_TIMEOUT", "ATELIER_VERROU_DELAI")
    if _d.isdigit():
        LOCK_TIMEOUT = int(_d)
except ValueError:
    pass


def lock(directory):
    """Exclusive lock of the gate, held until the process exits: two gates of the
    same name on the same directory follow each other instead of rewriting each
    other's logs. Without fcntl or without a lock file: no lock (None).
    Bounded and announced wait (A13): lock taken -> one line, then wait up to
    LOCK_TIMEOUT; beyond it, -1 (the caller runs without lock or cache)."""
    if fcntl is None or directory is None:
        return None
    try:
        fd = os.open(os.path.join(directory, "gate-%s.lock" % re.sub(r"[^A-Za-z0-9._-]", "_", gate)),
                     os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            pass
        path = os.path.join(directory, "gate-%s.lock" % re.sub(r"[^A-Za-z0-9._-]", "_", gate))
        say("atelier: gate %s already running (lock %s), waiting…" % (gate, path))
        end = time.monotonic() + LOCK_TIMEOUT
        while True:  # polling: the bounded wait does not rely on SIGALRM
            time.sleep(0.1)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return fd
            except BlockingIOError:
                if time.monotonic() >= end:
                    break
    except OSError:
        os.close(fd)
        return None
    os.close(fd)
    say("atelier: lock not obtained after %d s, gate without cache" % LOCK_TIMEOUT)
    return -1


if nested:
    # Nested gate: no log shared with the outer gate, no lock.
    try:
        directory, held_lock = tempfile.mkdtemp(prefix="atelier-gate-"), None
    except OSError:
        directory, held_lock = None, None
else:
    directory = log_dir()
    held_lock = lock(directory)
    if held_lock == -1:  # timeout elapsed: neither lock nor cache, separate logs (A13)
        held_lock, CACHE = None, False
        try:
            directory = tempfile.mkdtemp(prefix="atelier-gate-")
        except OSError:
            directory = None

before = None
if CACHE and not missing:
    before = fingerprint()
    if before and not NO_CACHE and invalidatable():
        n = cache_age(before)
        if n is not None:
            honour_signal()
            say("GATE %s: PASS (already green on this tree %d min ago)" % (gate, n))
            sys.exit(0)

# No PASS survives the start of the steps: an interrupted run (SIGTERM, crash)
# or one that cannot invalidate its cache never leaves one.
neutralised = forget_cache("RUNNING") if CACHE else False

failures = 0
taken = set()
for rank, key, cmd in step_list:
    if key == "\rMISSING":
        say("~ %s: missing from the manifest (step skipped)" % cmd)
        continue
    start = time.monotonic()
    log = None
    try:
        if directory is None:
            raise OSError("no usable log directory")
        base = name = "gate-%s-%s" % (re.sub(r"[^A-Za-z0-9._-]", "_", gate), re.sub(r"[^A-Za-z0-9._-]", "_", key))
        suffix = rank
        while name in taken:  # the suffixed name is itself tested again
            name = "%s-%d" % (base, suffix)
            suffix += 1
        taken.add(name)
        log = os.path.join(directory, name + ".log")
        # A multi-line command has a multi-line header: it is counted as the log
        # will be read again (same decoding, same splitlines).
        head = ("$ %s\n" % cmd).encode("utf-8", "replace")
        header = len(head.decode("utf-8", "replace").splitlines())
        with open(log, "wb") as f:
            f.write(head)
            f.flush()
            # Login shell and root: same reasons as the classic mode, below.
            code = subprocess.run(["bash", "-lc", cmd], cwd=root, stdin=DEVNULL,
                                  stdout=f, stderr=STDOUT).returncode
        with open(log, "rb") as f:
            lines = f.read().decode("utf-8", "replace").splitlines()
        error = None
    except Exception as e:  # never a raw trace: the step counts as a failure
        code, lines, header, error = 1, [], 1, "%s: %s" % (type(e).__name__, e)
    duration = time.monotonic() - start
    if error:
        failures += 1
        say("✗ %s (%.1fs, code -) — gate error: %s — log: (none)" % (key, duration, error))
        continue
    if code == 0:
        say("✓ %s (%.1fs)" % (key, duration))
    else:
        failures += 1
        code = 128 - code if code < 0 else code
        say("✗ %s (%.1fs, code %d) — %s — log: %s"
            % (key, duration, code, diagnostic(lines, header), shown(log)))
    for l in lines[header:]:
        if SUITE.match(l):
            say("  " + l)
    if code != 0 and os.environ.get("CI"):
        say("---- full log [%s] ----" % key)
        say("\n".join(lines))

if CACHE:
    if (failures or missing) and neutralised:
        forget_cache()
    elif neutralised and before and fingerprint() == before:
        # Computed again: a step that changes the tree has not tested what it leaves.
        _held = True  # exiting here would leave the PASS in the JSON, despite the signal (measured)
        write_cache(before)
if _received and CACHE:
    forget_cache()
honour_signal()
if failures:
    say("GATE %s: FAIL (%d step(s))" % (gate, failures))
    sys.exit(1)
if missing:
    say("GATE %s: INCOMPLETE MANIFEST (%d step(s) not found)" % (gate, len(missing)))
    say("atelier: add these keys to 'commands', or remove them from the gate.")
    sys.exit(2)
say("GATE %s: PASS" % gate)
PY
fi

# Without a trap, bash goes on after a SIGINT if the step catches it and exits with 0,
# and the gate ended in PASS (measured). Not higher up: set before the `exec`, this
# trap gave PASS rc=0 around the switch to python (measured, cause not established).
# A signal ignored on entry stays so: bash ignores this trap, normal verdict (measured).
trap 'exit 130' INT
echo "atelier: gate '$_ag_gate'"
[ -n "$_ag_scope" ] && echo "  $_ag_scope"
[ -n "$_ag_tracking" ] && echo "  $_ag_tracking"
_ag_failures=0; _ag_missing=0
while IFS=$'\t' read -r _ag_key _ag_cmd; do
  [ -z "$_ag_key" ] && continue
  printf -v _ag_cmd '%b' "$_ag_cmd"  # the reader's encoding: \\ \n \r \t only
  if [ "$_ag_key" = $'\r'MISSING ]; then
    echo "  ~ $_ag_cmd: missing from the manifest (step skipped)"
    _ag_missing=$((_ag_missing+1)); continue
  fi
  echo "  → $_ag_key"
  _ag_start=$SECONDS
  # **Login** shell: a git hook runs in a non-interactive, non-login shell,
  # which reads neither ~/.bashrc nor ~/.profile. Language version managers —
  # rustup, nvm, pyenv, sdkman — all install themselves there though, so that
  # a gate launched from a git GUI fails on « command not found » while the
  # code is fine: a failure for the wrong reason, which teaches distrust of
  # the gate.
  #
  # `-l` stays **agnostic**: we name no stack, we read the configuration the
  # user has already written, whatever it is. Checked: the output is not
  # polluted, the current directory is kept, the exit code is propagated.
  #
  # stdin = /dev/null: otherwise a step that reads stdin consumes the rest of
  # "$STEPS" (the loop's here-string) and the following steps never run.
  # Measured on 2026-11-04: gates ["read","false"], read="cat >/dev/null",
  # false="false" -> only `read` run, GATE PASS, code 0.
  if ( cd "$_ag_root" && bash -lc "$_ag_cmd" </dev/null ); then
    echo "  ✓ $_ag_key ($((SECONDS-_ag_start))s)"
  else
    echo "  ✗ $_ag_key — failed" >&2
    _ag_failures=$((_ag_failures+1))
  fi
done <<< "$_ag_steps"

if [ "$_ag_failures" -gt 0 ]; then
  echo "GATE $_ag_gate: FAIL ($_ag_failures step(s))" >&2; exit 1
fi
if [ "$_ag_missing" -gt 0 ]; then
  # An incomplete gate does not PASS: otherwise one believes a step ran when it
  # was skipped, which is worse than a visible failure.
  echo "GATE $_ag_gate: INCOMPLETE MANIFEST ($_ag_missing step(s) not found)" >&2
  echo "atelier: add these keys to 'commands', or remove them from the gate." >&2
  exit 2
fi
echo "GATE $_ag_gate: PASS"
