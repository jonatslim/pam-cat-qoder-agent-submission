#!/bin/bash
# N50 — Florence's human-override switch for the PAM contest book (CONTEST_PLAN.md D1 refinement).
#
# One command, six verbs. State lives in git at cloud/state/risk/override.json so every cloud run
# can read it from its own clone, and so an override remembered only inside one session cannot
# vanish with that session (N80: a pause leaves no actor).
#
#   scripts/p178_override.sh status                      read-only: what is in force right now
#   scripts/p178_override.sh halt "reason"               no new entries; monitor + flatten stay alive
#   scripts/p178_override.sh flatten "reason"            halt + the monitor closes everything at market
#   scripts/p178_override.sh manual on|off               no entries, and the monitor leaves positions you
#                                                      opened by hand alone (no shard record means rule 6
#                                                      would otherwise flatten them as unmanaged)
#   scripts/p178_override.sh resume                      clear the override
#   scripts/p178_override.sh pause-ticks|resume-ticks    stop/start ONLY the entry-tick schedule (pam-2-relay-tick),
#                                                      through the QCA API, so it bites immediately
#
# What this tool can NEVER do: pause pam-monitor, pam-flatten, pam-4-report-eod,
# pam-0-health-preopen, pam-1-relay-prime, or touch the paused fallback pam-lead-tick; block an exit, a stop close or the calendar flatten; loosen any check.
#
# Flags:  --repo <path>        repo to use (default: the one containing this script)
#         --state-file <path>  override file (default: <repo>/cloud/state/risk/override.json)
#         --print-only         print the git push and the API calls instead of making them; writes only
#                              the --state-file. This is what scripts/test_override.py uses.
# Env:    P178_REPO, P178_PRINT_ONLY=1, P178_OVERRIDE_BY (who signs the change),
#         P178_QCA_PAT (default ~/.qoder/qca_pat), P178_COMMIT_TRAILER (optional), P178_BRANCH.

set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
REPO="${P178_REPO:-$(dirname "$SCRIPT_DIR")}"
BRANCH="${P178_BRANCH:-main}"
REL_PATH="cloud/state/risk/override.json"
STATE_FILE="$REPO/$REL_PATH"
QCA_PAT_FILE="${P178_QCA_PAT:-$HOME/.qoder/qca_pat}"
QCA_API="https://api.qoder.com/api/v1/forward/schedules"
PRINT_ONLY="${P178_PRINT_ONLY:-0}"
TICK_SCHEDULES="pam-2-relay-tick pam-3-relay-backup"
NEVER_PAUSE="pam-0-health-preopen pam-1-relay-prime pam-4-report-eod pam-monitor pam-flatten pam-lead-tick pam-5-flatten-final"
PY=python3
WORK=""

cleanup() { [ -n "$WORK" ] && rm -rf "$WORK"; }
trap cleanup EXIT

die() { printf 'REFUSED: %s\n' "$*" >&2; exit 2; }
say() { printf '%s\n' "$*"; }

# ---------------------------------------------------------------- low level

who_signs() { printf '%s' "${P178_OVERRIDE_BY:-$(whoami)@$(hostname -s 2>/dev/null || echo mac)}"; }

# api_call <METHOD> <URL> <outfile> — the PAT reaches curl through stdin as a header only, so it
# appears in no argv, no output file and no log.
api_call() {
    local method="$1" url="$2" out="$3"
    [ -r "$QCA_PAT_FILE" ] || { say "  (no QCA PAT readable at $QCA_PAT_FILE)"; return 1; }
    printf 'Authorization: Bearer %s\n' "$($PY -c "
import re, sys
for line in open(sys.argv[1]):
    m = re.match(r'\s*QCA_PAT=(\S+)\s*$', line)
    if m:
        print(m.group(1))
        break
" "$QCA_PAT_FILE")" | curl -sS --max-time 30 -X "$method" -H @- "$url" > "$out" 2>/dev/null
}

git_fetch() {
    git -C "$REPO" fetch --quiet origin "$BRANCH" 2>/dev/null
}

# origin_state_file — origin/$BRANCH's copy is the authoritative one; the working copy may be stale.
# A file that exists nowhere is left ABSENT (missing override means `none`); an empty or corrupt one
# is not the same thing and fails closed, so this function must never hand over a zero-byte file it
# created itself.
origin_state_file() {
    local out="$WORK/origin-override.json"
    rm -f "$out"
    if [ "$PRINT_ONLY" != "1" ] && git -C "$REPO" show "origin/$BRANCH:$REL_PATH" > "$out" 2>/dev/null; then
        :
    elif [ -f "$STATE_FILE" ]; then
        cp "$STATE_FILE" "$out"
    else
        rm -f "$out"
    fi
    printf '%s' "$out"
}

# commit_and_push <message> <file-to-land> — plumbing only: read-tree/commit-tree/push of one commit.
# It never checks out, resets or touches the working tree or the real index, so other agents'
# uncommitted files in this repo stay exactly as they were.
commit_and_push() {
    local message="$1" file="$2" attempt base blob tree commit
    for attempt in 1 2 3; do
        if [ "$PRINT_ONLY" = "1" ]; then
            say "WOULD git push origin <new commit>:$BRANCH  ($message)"
            say "WOULD   tree entry $REL_PATH  (contents printed above)"
            return 0
        fi
        if ! git_fetch; then
            say "FAIL git fetch origin/$BRANCH (attempt $attempt)"
            continue
        fi
        base=$(git -C "$REPO" rev-parse "origin/$BRANCH" 2>/dev/null) \
            || { say "FAIL no origin/$BRANCH in $REPO"; return 1; }
        blob=$(git -C "$REPO" hash-object -w "$file") || { say "FAIL hash-object"; return 1; }
        ( export GIT_INDEX_FILE="$WORK/index"
          git -C "$REPO" read-tree "$base" 2>/dev/null || exit 11
          git -C "$REPO" update-index --add --cacheinfo "100644,$blob,$REL_PATH" || exit 12
          tree=$(git -C "$REPO" write-tree) || exit 13
          commit=$(git -C "$REPO" -c user.name="$(who_signs)" -c user.email="p178-override@qoder.local" \
                     commit-tree "$tree" -p "$base" -m "$message${P178_COMMIT_TRAILER:-}") || exit 14
          printf '%s' "$commit" > "$WORK/commit"
        ) || { say "FAIL could not build the commit in a temp index (a shallow clone cannot: try a full one)"; return 1; }
        commit=$(cat "$WORK/commit")
        if git -C "$REPO" push --quiet origin "$commit:$BRANCH" 2>/dev/null; then
            say "PUSHED $commit -> origin/$BRANCH"
            return 0
        fi
        say "push rejected (another commit landed first), retrying on the new origin/$BRANCH ($attempt of 3)"
    done
    say "FAIL the override did not reach origin/$BRANCH. It is NOT in force for cloud runs."
    return 1
}

confirm_origin() {
    local expected="$1" path mode
    if [ "$PRINT_ONLY" = "1" ]; then
        say "print-only: not verified against origin/$BRANCH (run without --print-only to confirm)"
        return 0
    fi
    path=$(origin_state_file)
    mode=$($PY "$SCRIPT_DIR/override_state.py" show --state-file "$path" 2>/dev/null \
               | $PY -c "import json,sys; print(json.load(sys.stdin).get('mode'))" 2>/dev/null)
    if [ "$mode" = "$expected" ]; then
        say "confirmed on origin/$BRANCH: mode=$mode"
        return 0
    fi
    say "NOT confirmed: origin/$BRANCH reads mode=${mode:-unreadable}, expected $expected"
    return 1
}

# write_state <mode> <reason> [ticks]  — history is append-only, so the audit trail survives resume.
write_state() {
    local mode="$1" reason="$2" ticks="${3:-keep}" out
    out=$($PY "$SCRIPT_DIR/override_state.py" render --state-file "$STATE_FILE" --mode "$mode" \
              --reason "$reason" --by "$(who_signs)" \
              --source "scripts/p178_override.sh @ $(git -C "$REPO" rev-parse --short "origin/$BRANCH" 2>/dev/null || echo unknown)" \
              --ticks-paused "$ticks") || die "override_state.py render failed"
    if [ "$PRINT_ONLY" = "1" ]; then
        say "print-only: would write $STATE_FILE"
    else
        mkdir -p "$(dirname "$STATE_FILE")"
        printf '%s\n' "$out" > "$STATE_FILE"
    fi
    printf '%s\n' "$out" | $PY -c "
import json, sys
d = json.load(sys.stdin)
for k in ('mode', 'reason', 'by', 'set_at_utc', 'ticks_paused'):
    print('  %-12s %s' % (k, d.get(k)))
"
}

n113_warning() {
    say ""
    say "NOTE (N113): a sandbox clone can be behind origin/main and cannot always fast-forward, so a"
    say "run already in flight may act on the state it fetched. Enforcement is at the next check that"
    say "reads a fresh clone; use '$0 pause-ticks' to stop the entry ticks immediately."
}

# ---------------------------------------------------------------- verbs

cmd_status() {
    say "== P178 human override — status =="
    say "repo:    $REPO  (branch $BRANCH)"
    if ! git_fetch && [ "$PRINT_ONLY" != "1" ]; then
        say "fetch failed — showing the last state this machine knows"
    fi
    local path
    path=$(origin_state_file)
    say ""
    say "-- override in force (read from origin/$BRANCH) --"
    $PY "$SCRIPT_DIR/override_state.py" show --state-file "$path" | $PY -c "
import json, sys
d = json.load(sys.stdin)
print('  mode              : %s   (file status: %s)' % (d['mode'], d['status']))
print('  new entries       : %s' % ('BLOCKED' if d['entry_blocked'] else 'allowed'))
print('  reason            : %s' % (d.get('reason') or '-'))
print('  set by / at       : %s / %s' % (d.get('by') or '-', d.get('set_at_utc') or '-'))
print('  ticks paused      : %s  (recorded value; live status below)' % (d.get('ticks_paused'),))
for h in (d.get('history') or [])[-5:]:
    print('  history           : %s  %-8s %-30s %s' % (h.get('at_utc'), h.get('mode'),
          str(h.get('by'))[:30], str(h.get('reason'))[:70]))
"
    say ""
    say "-- what a cloud role is told to do right now --"
    $PY "$SCRIPT_DIR/override_state.py" directive --state-file "$path" | $PY -c "
import json, sys
d = json.load(sys.stdin)
for k in ('new_entries', 'close_all_positions', 'suppress_unmanaged_position_close',
          'deadline_flatten_applies', 'kill_switches_apply', 'exits_never_blocked'):
    print('  %-36s %s' % (k, d[k]))
"
    say ""
    say "-- arming: does the code a cloud run executes actually read this file? --"
    arm_block "$path"
    say ""
    say "-- the same rules in English --"
    local mode_now
    mode_now=$($PY "$SCRIPT_DIR/override_state.py" show --state-file "$path" 2>/dev/null \
                   | $PY -c "import json,sys; print(json.load(sys.stdin)['mode'])" 2>/dev/null)
    $PY "$SCRIPT_DIR/override_state.py" effect "${mode_now:-none}"
    schedules_block
    book_block
    return 0
}

arm_block() {
    local src="$WORK/origin-compliance.py"
    if ! git -C "$REPO" show "origin/$BRANCH:scripts/compliance.py" > "$src" 2>/dev/null; then
        say "  (origin/$BRANCH:scripts/compliance.py unreadable — cannot prove arming; treat as NOT armed)"
        return 0
    fi
    $PY - "$src" <<'PYEOF' || say "  (could not inspect origin's compliance.py — treat as NOT armed)"
import sys
src = open(sys.argv[1]).read()
hook = "override_path" in src
refuses = "human_override_halt" in src
print("  compliance.check() takes override_path   : %s" % ("YES" if hook else "NO"))
print("  entry gate can refuse human_override_halt: %s" % ("YES" if refuses else "NO"))
print("  so this override is                      : %s"
      % ("BINDING on a cloud entry" if hook and refuses else
         "NOT ARMED — the mode is recorded and pushed, but the cloud keeps entering until the "
         "N50 hook lands. Use 'pause-ticks' for an immediate stop."))
PYEOF
}

schedules_block() {
    say ""
    say "-- schedules (read-only GET; this tool can never pause the monitor, flatten or report) --"
    if [ "$PRINT_ONLY" = "1" ]; then
        say "print-only: would GET $QCA_API?limit=100"
        return 0
    fi
    api_call GET "$QCA_API?limit=100" "$WORK/schedules.json" || {
        say "  (schedule read failed — also try: python3 cloud/schedules/build_schedules.py --list)"; return 0; }
    $PY - "$WORK/schedules.json" <<'PYEOF' || say "  (schedule answer unparsable)"
import json, sys
try:
    rows = json.load(open(sys.argv[1])).get("data") or []
except Exception as exc:
    print("  (unparsable schedule answer: %s)" % exc)
    raise SystemExit
ticks = {"pam-2-relay-tick", "pam-3-relay-backup"}
for r in sorted(rows, key=lambda x: x.get("name") or ""):
    name = r.get("name", "?")
    if not str(name).startswith("pam-"):
        continue
    tp = r.get("trigger_policy") or {}
    nxt = (tp.get("upcoming_runs_at") or ["-"])[0]
    tag = "ENTRY TICK" if name in ticks else "safety/report"
    print("  %-22s %-8s %-13s cron %-16s next %s"
          % (name, r.get("status"), tag, tp.get("expression"), nxt))
PYEOF
}

book_block() {
    say ""
    say "-- last book the cloud read (repo evidence, NOT a live broker read) --"
    if [ "$PRINT_ONLY" = "1" ]; then
        say "print-only: would read the newest cloud/state/runs/**/*snapshot.json from origin/$BRANCH"
        return 0
    fi
    local newest
    newest=$($PY - "origin/$BRANCH" <<'PYEOF'
import subprocess, sys, re
out = subprocess.run(["git", "ls-tree", "-r", "--name-only", sys.argv[1], "--", "cloud/state/runs"],
                     capture_output=True, text=True).stdout.splitlines()
snaps = [line.split("\t", 1)[1] for line in out if line.rstrip().endswith("-snapshot.json")
         or line.rstrip().endswith("snapshot.json")]
if not snaps:
    raise SystemExit
def key(p):
    m = re.search(r"runs/(\d{4}-\d{2}-\d{2})/", p)
    day = m.group(1) if m else "0000-00-00"
    m2 = re.search(r"(\d{4,6})", p.rsplit("/", 1)[-1])
    return (day, m2.group(1) if m2 else "", p)
print(max(snaps, key=key))
PYEOF
)
    if [ -z "$newest" ]; then
        say "  no *-snapshot.json on origin/$BRANCH — the cloud has published no book evidence there"
        return 0
    fi
    git -C "$REPO" show "origin/$BRANCH:$newest" > "$WORK/snap.json" 2>/dev/null || {
        say "  could not read $newest from origin/$BRANCH"; return 0; }
    say "  source: $newest"
    $PY - "$WORK/snap.json" <<'PYEOF' || say "  (snapshot unparsable)"
import json, sys
d = json.load(open(sys.argv[1]))
print("  captured_at      : %s" % d.get("captured_at"))
pos = ((d.get("positions") or {}).get("data") or {}).get("positions") or []
open_pos = [p for p in pos if abs(float(p.get("qty") or 0)) > 0]
print("  open positions   : %d  %s" % (len(open_pos), ", ".join(
    "%s %s" % (p.get("symbol"), p.get("qty")) for p in open_pos)[:140]))
rows = []
for page in d.get("order_pages") or []:
    rows += ((page.get("data") or {}).get("orders") or [])
resting = [r for r in rows if str(r.get("status")) not in ("4", "5")]
print("  history rows     : %d   not-terminal: %d  (status enum unconfirmed, T18)"
      % (len(rows), len(resting)))
for r in resting[:6]:
    print("     order %-9s %-6s status %-3s qty %-6s cum %-6s price %s"
          % (r.get("order_id"), r.get("symbol"), r.get("status"), r.get("qty"),
             r.get("cum_qty"), r.get("price")))
cash = ((d.get("cash") or {}).get("data") or {})
print("  broker NAV       : %s" % cash.get("total_asset"))
PYEOF
    say ""
    say "-- last logged decision (origin/$BRANCH:cloud/state/logs/DECISION_LOG.csv) --"
    git -C "$REPO" show "origin/$BRANCH:cloud/state/logs/DECISION_LOG.csv" 2>/dev/null | tail -1 \
        | cut -c1-32 | sed 's/^/  last row ts: /' || say "  (decision log unreadable)"
}

cmd_mode_change() {
    local mode="$1" reason="$2"
    [ -n "$reason" ] || die "a reason is required, it is the audit trail: $0 $mode \"<reason>\""
    say "== override -> $mode =="
    write_state "$mode" "$reason"
    if ! commit_and_push "override(N50): $mode — $reason" "$STATE_FILE"; then
        say ""
        say "The file is written locally at $STATE_FILE but is NOT on origin/$BRANCH, so cloud runs"
        say "will not see it. Fix the push (or commit it by hand) before relying on this."
        return 1
    fi
    confirm_origin "$mode" || return 1
    say ""
    say "-- what happens now --"
    $PY "$SCRIPT_DIR/override_state.py" effect "$mode"
    n113_warning
}

cmd_manual() {
    local switch="${1:-}" reason="${2:-}"
    case "$switch" in
        on)  cmd_mode_change manual "${reason:-manual mode on — Florence is placing the orders}" ;;
        off) cmd_mode_change none "${reason:-manual mode off — automation may enter again}" ;;
        *)   die "usage: $0 manual on|off \"<reason>\"" ;;
    esac
}

cmd_pause_ticks() {
    local want="$1" names="${2:-}" name id
    for name in $names; do
        case " $TICK_SCHEDULES " in
            *" $name "*) : ;;
            *) die "$name is not an entry tick. $want accepts only: $TICK_SCHEDULES."
               ;;
        esac
    done
    say "== $want the entry-tick schedule (pam-2-relay-tick) through the QCA API =="
    say "refusing to touch (they must stay alive): $NEVER_PAUSE"
    for name in $TICK_SCHEDULES; do
        id=$($PY -c "
import json, sys
print(json.load(open(sys.argv[1])).get(sys.argv[2], ''))
" "$REPO/cloud/schedules/schedule_ids.json" "$name" 2>/dev/null)
        if [ -z "$id" ]; then
            say "  FAIL  %-22s no recorded id in cloud/schedules/schedule_ids.json" "$name"
            continue
        fi
        if [ "$PRINT_ONLY" = "1" ]; then
            say "  WOULD POST $QCA_API/$id/$want    ($name)"
            continue
        fi
        api_call POST "$QCA_API/$id/$want" "$WORK/$name.json" || continue
        $PY -c "
import json, sys
raw = open(sys.argv[3]).read()
try:
    d = json.loads(raw)
except Exception:
    print('  %-22s unparsable answer: %s' % (sys.argv[1], raw[:70])); raise SystemExit
tp = d.get('trigger_policy') or {}
print('  %-22s status=%-8s next=%s' % (sys.argv[1], d.get('status'),
      (tp.get('upcoming_runs_at') or ['-'])[0]))
" "$name" "$want" "$WORK/$name.json" || say "  $name $want returned nothing"
    done
    local current ticks=false
    current=$($PY "$SCRIPT_DIR/override_state.py" show --state-file "$STATE_FILE" \
                  | $PY -c "import json,sys; print(json.load(sys.stdin)['mode'])")
    [ "$want" = pause ] && ticks=true
    say ""
    say "recording ticks_paused=$ticks in the override file (the live GET above is authoritative)"
    write_state "$current" "entry tick schedules $want (override mode unchanged: $current)" "$ticks"
    commit_and_push "override(N50): entry tick schedules $want" "$STATE_FILE" || return 1
    say ""
    say "Effect: immediate on the schedule itself; a run already in flight is not stopped by it."
    say "The monitor, flatten and EOD schedules were NOT touched by this command."
}

usage() { sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'; }

main() {
    local verb="" a1="" a2="" extra="" state_override=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --print-only) PRINT_ONLY=1 ;;
            --repo)       REPO="${2:-}"; shift ;;
            --state-file) state_override="${2:-}"; shift ;;
            -h|--help)    usage; return 0 ;;
            *)
                if [ -z "$verb" ]; then verb="$1"
                elif [ -z "$a1" ]; then a1="$1"
                elif [ -z "$a2" ]; then a2="$1"
                else extra="$extra $1"; fi ;;
        esac
        shift
    done
    if [ -z "$REPO" ]; then REPO="$(dirname "$SCRIPT_DIR")"; fi
    STATE_FILE="${state_override:-$REPO/$REL_PATH}"
    case "$STATE_FILE" in
        /*) : ;;
        *) STATE_FILE="$(cd "$(dirname "$STATE_FILE")" 2>/dev/null && pwd)/$(basename "$STATE_FILE")" ;;
    esac
    [ -e "$REPO/.git" ] || die "$REPO is not a git repository (use --repo)"
    [ -f "$SCRIPT_DIR/override_state.py" ] || die "$SCRIPT_DIR/override_state.py is missing"
    WORK=$(mktemp -d) || die "mktemp failed"
    case "$verb" in
        status)       cmd_status ;;
        halt)         cmd_mode_change halt "$a1" ;;
        flatten)      cmd_mode_change flatten "$a1" ;;
        resume)       cmd_mode_change none "${a1:-resume — automation restored}" ;;
        manual)       cmd_manual "$a1" "$a2" ;;
        pause-ticks)  cmd_pause_ticks pause "$a1 $a2 $extra" ;;
        resume-ticks) cmd_pause_ticks unpause "$a1 $a2 $extra" ;;
        "")           usage; return 2 ;;
        *)            die "unknown verb '$verb'. Try: $0 --help" ;;
    esac
}

main "$@"
