#!/bin/sh
# One-shell state push for every QCA Forward run (§5.8).
#
# Existence reason: the sandbox filesystem is new for every fire and two Bash tool calls share no
# state, so clone -> align -> add -> commit -> push -> verify has to happen inside a single process. A
# run that does not land its blob on origin did not happen, whatever its summary said.
#
# Usage: pam_state.sh [--fetch-only] <et_session_date> <hhmm_label> <commit_subject> [path ...]
#   <et_session_date> and <hhmm_label> come from the BAR timestamp, never from the sandbox clock
#   or the cron day mask (the §0.2 trap). Paths default to cloud/state/runs/<et_session_date>/.
#   --fetch-only proves the transport and commits nothing; that is what pam-0-health runs, since a
#   health check that pushes a commit is not a health check.
#
# The one guarantee (N114): on any exit that is not STALE, scripts/, skills/, cloud/state/inputs/ and
# cloud/universe/ in the clone are byte-equal to origin/main, and everything this sandbox held under
# cloud/state/** still exists on disk. Before, a `fetch --depth 5` that could not prove a
# fast-forward left the tree on stale code while `reset --hard` deleted the fire's own shard commit
# and printed NO_LOCAL_CHANGES. Both are bugs of the same shape: transport verbs that assume
# provable ancestry in a shallow clone. Ancestry is therefore never required — alignment is verified
# by tree comparison, which a grafted clone can still answer.
#
# Status contract — read STDOUT, never `$?` behind a pipe (two fires logged "REFETCH_RC=0" and
# "PUSH_RC=0" next to a fatal, because command substitution returns the pipeline's last status):
#   SCRIPT <sha256> <path>                    which copy of this file is running (mount vs clone)
#   pam_state.sh sha256=<sha256>              the same hash in the form check_mount_drift.py greps
#   FETCHED <sha> remote=<sha> mode=<m> ...    the tree is at origin's tip
#   ALIGNED <sha> remote=<sha> from=<sha>      a hard move to the tip was needed to get there
#   PRESERVED <n> keep=<dir> ref=<name|none>   local commits were copied out and tagged first
#   QUARANTINED <n> <dir>                      code-path files held aside; origin/main wins those
#   PUSHED <sha> ...  /  NO_LOCAL_CHANGES ...
#   MOUNT_STALE mounted=<sha> clone=<sha> ...  the mounted transport is not origin's copy (T16)
#   STATUS <FETCHED|ALIGNED|PUSHED|CLEAN|STALE> <sha> [reason=...]   the word to fail closed on
#   STALE <sha> want=<sha> reason=<...>        NOT usable: forbid entries, report it, lose nothing
#
# Needs PAM_GH_PAT in the environment (a vault environment_variable credential). Never echoes it.
# Writes only under cloud/state/ inside the clone — everything else in this repo belongs to the Mac.
#
# This script is MOUNTED as a Forward File, so it is reachable at /data/workspace/pam_state.sh
# *before* any clone exists. Measured 2026-11-19 in <QCA_SESSION_ID>: with only the repo copy
# available, the run correctly refused to guess a URL and reported FAIL — the tool that fetches the
# repo cannot live only inside the repo. T16: the SCRIPT line and the MOUNT_STALE comparison make a
# stale mount audible; alignment is to the fetched ref, so a stale mount still delivers current code,
# but the clone's own copy is the one origin/main vouches for and the MOUNT_STALE line names it.
#
# Editing THIS file does not change what a sandbox runs: the mount is a separate sealed File
# (cloud/files/mount_lock.json), and Forward has no upsert. After a change here the mount must be
# re-uploaded and every Template repointed, per that file's "_how_to_refresh" — an upload Florence
# authorises, because a failed rebuild orphans every mount at once. `python3
# scripts/check_mount_drift.py --live` says which generation each Template carries; the sha256 line
# above is what a fire says about which generation it executed.
#
# Run output is written OUTSIDE the clone, under $PAM_STAGE (default /data/out), and copied in here.
# A path that must exist before the clone cannot also be the path the clone produces.
#
# Env: PAM_REPO PAM_WORK PAM_BRANCH PAM_TEMPLATE PAM_STAGE PAM_GH_PAT
#      PAM_KEEP (default $PAM_STAGE/.pam_keep; must be outside $PAM_WORK)
#      PAM_FETCH_DEPTH (5)  PAM_DEEPEN (100)
#      PAM_CODE_PATHS ("scripts skills cloud/state/inputs cloud/universe")

set -eu

REPO="${PAM_REPO:-https://github.com/jonatslim/178_study_moomoo_qoder_pam.git}"
WORK="${PAM_WORK:-/data/clone}"
BRANCH="${PAM_BRANCH:-main}"
TEMPLATE="${PAM_TEMPLATE:-pam-unknown}"
STAGE="${PAM_STAGE:-/data/out}"
KEEP="${PAM_KEEP:-$STAGE/.pam_keep}"
DEPTH="${PAM_FETCH_DEPTH:-5}"
DEEPEN="${PAM_DEEPEN:-100}"
CODE_PATHS="${PAM_CODE_PATHS:-scripts skills cloud/state/inputs cloud/universe}"
REFMAP="+$BRANCH:refs/remotes/origin/$BRANCH"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
TMPBASE="${TMPDIR:-/tmp}"
RESCUE_REF=none

if [ "${1:-}" = "--fetch-only" ]; then
    shift 1
    FETCH_ONLY=1
else
    FETCH_ONLY=0
fi

if [ -z "${PAM_GH_PAT:-}" ]; then
    printf 'STATUS STALE unknown reason=no_pat\n'
    echo "FAIL PAM_GH_PAT is not set (vault credential did not reach the shell)" >&2
    exit 1
fi

# A KEEP inside the clone would be re-imported by the stage copy, and a KEEP equal to WORK would be
# removed by the clone path's `rm -rf`. Both are silent loss, so relocate rather than guess.
case "$KEEP" in
    "") KEEP="$TMPBASE/pam_keep" ;;
    "$WORK"|"$WORK"/*) KEEP="$TMPBASE/pam_keep" ;;
esac

# GitHub rejects the Bearer scheme on the git endpoints and then prompts for a username with no TTY,
# which reads like a dead credential. Basic with the x-access-token user is the form that works.
HDR="Authorization: Basic $(printf 'x-access-token:%s' "$PAM_GH_PAT" | base64 | tr -d '\n')"
gitx() { git -c "http.extraHeader=$HDR" "$@"; }

# N114/M5: identity used to be passed to `commit` only, so a rebase or merge-commit in a sandbox
# running as root died with "unable to auto-detect email address (got 'root@host.(none)')" and
# stranded that fire's shard, which the next fire's reset then deleted (m15-1145-gate amat-a1).
# The environment covers commit, rebase, cherry-pick and merge in one stroke.
GIT_AUTHOR_NAME="$TEMPLATE"; GIT_AUTHOR_EMAIL="pam@qoder.cloud"
GIT_COMMITTER_NAME="$TEMPLATE"; GIT_COMMITTER_EMAIL="pam@qoder.cloud"
export GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" 2>/dev/null | cut -d' ' -f1 || echo unavailable
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" 2>/dev/null | cut -d' ' -f1 || echo unavailable
    else
        echo unavailable
    fi
}

# The contract is stdout text, so it survives a pipe; STALE additionally mirrors to stderr because a
# role that discards stdout must still see that it may not trade.
report() { printf '%s\n' "$*"; }

stale() {
    _head=$(git rev-parse HEAD 2>/dev/null || echo unknown)
    printf 'STALE %s want=%s reason=%s keep=%s\n' "$_head" "${REMOTE:-unknown}" "$1" "$KEEP"
    printf 'STATUS STALE %s reason=%s\n' "$_head" "$1"
    printf 'STALE %s reason=%s keep=%s\n' "$_head" "$1" "$KEEP" >&2
    exit 1
}

quarantine_path() {
    mkdir -p "$KEEP/quarantine/$(dirname "$1")" 2>/dev/null || true
    cp -a "$1" "$KEEP/quarantine/$1" 2>/dev/null || true
}

preserve_local() {
    # Everything a fire may own lives under cloud/state. Working tree first (newest bytes), then
    # every commit this clone holds that the fetched tip does not, so no move can lose a shard.
    mkdir -p "$KEEP/worktree" "$KEEP/commits" || return 1
    if [ -d cloud/state ]; then
        mkdir -p "$KEEP/worktree/cloud/state"
        cp -a cloud/state/. "$KEEP/worktree/cloud/state/" 2>/dev/null || true
    fi
    if git rev-parse -q --verify "HEAD:cloud/state" >/dev/null 2>&1; then
        mkdir -p "$KEEP/commits/$STAMP-$$"
        git archive --format=tar HEAD -- cloud/state 2>/dev/null |
            tar -x -C "$KEEP/commits/$STAMP-$$" 2>/dev/null || true
    fi
    # In a grafted clone this count is an upper bound (the shallow window cannot prove most of those
    # commits are already upstream) — that is exactly why the rescue ref exists.
    LOC=$(git rev-list --count "refs/remotes/origin/$BRANCH..HEAD" 2>/dev/null || echo 0)
    if [ "$LOC" != "0" ] && [ -n "$LOC" ]; then
        if git branch "pam-rescue-$STAMP-$$" HEAD 2>/dev/null; then
            RESCUE_REF="pam-rescue-$STAMP-$$"
        fi
        report "PRESERVED $LOC keep=$KEEP ref=$RESCUE_REF"
    fi
    return 0
}

# Restore what was preserved, never over origin/main: upstream wins every path it has.
restore_kept() {
    [ -d "$KEEP" ] || return 0
    mkdir -p cloud/state
    for src in "$KEEP/worktree/cloud/state" "$KEEP"/commits/*/cloud/state; do
        [ -d "$src" ] || continue
        cp -Rn "$src/." cloud/state/ 2>/dev/null || true
    done
    # $PATHS is the run's own contract, so for those paths the newest local bytes win instead.
    for target in ${OWN_PATHS:-}; do
        for src in "$KEEP/worktree" "$KEEP"/commits/*; do
            [ -e "$src/$target" ] || continue
            if [ -d "$src/$target" ]; then
                mkdir -p "$target"
                cp -a "$src/$target/." "$target/" 2>/dev/null || true
            else
                mkdir -p "$(dirname "$target")"
                cp -a "$src/$target" "$target" 2>/dev/null || true
            fi
        done
    done
}

align_code_paths() {
    # Force the code paths to the checked-out tip, holding aside anything this sandbox put there.
    for p in $CODE_PATHS; do
        for f in $(git diff --name-only HEAD -- "$p"); do
            quarantine_path "$f"
            git checkout -q -f -- "$f" 2>/dev/null || true
        done
        for f in $(git ls-files --others --exclude-standard -- "$p"); do
            quarantine_path "$f"
            mv "$f" "$KEEP/quarantine/$f" 2>/dev/null || true
        done
    done
}

code_matches_remote() {
    # Provable without a merge-base, which a shallow clone cannot compute: tracked files equal to
    # HEAD, and nothing untracked under the code paths. __pycache__ and *.pyc are .gitignored, so a
    # run executing python in the clone does not look like a divergence.
    git update-index -q --refresh 2>/dev/null || true
    for p in $CODE_PATHS; do
        git diff --quiet HEAD -- "$p" || return 1
        if [ -n "$(git ls-files --others --exclude-standard -- "$p")" ]; then return 1; fi
    done
    return 0
}

# Fetch, then leave the clone on origin's tip. Sets ALIGN_MODE; never requires provable ancestry.
sync_clone() {
    if [ -d "$WORK/.git" ]; then
        gitx -C "$WORK" fetch --depth "$DEPTH" origin "$REFMAP" >/dev/null 2>&1 || stale fetch_failed
    else
        rm -rf "$WORK"
        gitx clone --depth "$DEPTH" "$REPO" "$WORK" >/dev/null 2>&1 || stale clone_failed
    fi
    cd "$WORK"
    REMOTE=$(gitx ls-remote origin "$BRANCH" | cut -f1)
    [ -n "$REMOTE" ] || stale no_remote_tip
    tracked=$(git rev-parse -q --verify "refs/remotes/origin/$BRANCH" 2>/dev/null || echo none)
    if [ "$tracked" != "$REMOTE" ]; then
        gitx fetch --depth "$DEPTH" origin "$REFMAP" >/dev/null 2>&1 || true
        tracked=$(git rev-parse -q --verify "refs/remotes/origin/$BRANCH" 2>/dev/null || echo none)
    fi
    [ "$tracked" = "$REMOTE" ] || stale ref_not_updated

    if [ "$(git rev-parse HEAD)" = "$REMOTE" ]; then
        ALIGN_MODE=tip
        return 0
    fi
    # A clone that is simply AHEAD of origin is the mirror-image trap: merge --ff-only answers
    # "Already up to date" and returns 0, leaving HEAD on the unpushed commit. That is not a sync, it
    # is work waiting for the push path, so it falls through to preserve+align and the checks below.
    if git merge --ff-only -q "refs/remotes/origin/$BRANCH" >/dev/null 2>&1 &&
       [ "$(git rev-parse HEAD)" = "$REMOTE" ]; then
        ALIGN_MODE=ff
        return 0
    fi
    # The depth-5 fetch is what grafts the history, so a genuine fast-forward becomes unprovable and
    # merge says "refusing to merge unrelated histories" / "Not possible to fast-forward" (N114/M1).
    # One bounded deepen repairs the graft far more often than it fails, and keeps the ancestry that
    # an audit of "did any run execute old code?" needs.
    if [ "$(git rev-parse --is-shallow-repository 2>/dev/null)" = "true" ]; then
        if gitx fetch --deepen "$DEEPEN" origin "$REFMAP" >/dev/null 2>&1 &&
           git merge --ff-only -q "refs/remotes/origin/$BRANCH" >/dev/null 2>&1 &&
           [ "$(git rev-parse HEAD)" = "$REMOTE" ]; then
            ALIGN_MODE=deepened
            return 0
        fi
    fi
    # Last resort, and the one that must never lose work: preserve, move, verify. Code-path dirt is
    # held aside BEFORE the move, because after update-ref there is no baseline left that could tell
    # a tampered file from origin's own.
    FROM=$(git rev-parse HEAD)
    preserve_local || stale keep_unwritable
    align_code_paths
    git update-ref "refs/heads/$BRANCH" "refs/remotes/origin/$BRANCH"
    git checkout -q -f "$BRANCH" 2>/dev/null || stale checkout_failed
    git reset -q --hard "refs/remotes/origin/$BRANCH" || stale reset_failed
    restore_kept
    ALIGN_MODE=aligned
    report "ALIGNED $(git rev-parse HEAD) remote=$REMOTE from=$FROM"
}

# strict = a fetch that an entry decision will trust; tolerant = a push, where cloud/state dirt is
# this run's own work in progress and gets preserved and re-applied rather than treated as a halt.
verify_sync() {
    POLICY="${1:-strict}"
    if [ "$(git rev-parse HEAD)" != "$REMOTE" ]; then stale head_not_tip; fi
    align_code_paths
    if ! code_matches_remote; then stale code_still_diverges; fi
    QUARANTINED=$(find "$KEEP/quarantine" -type f 2>/dev/null | wc -l | tr -d ' ')
    # Keep says how much THIS call held aside: a fire runs the transport two or three times in one
    # sandbox and re-reporting the previous call's count would read as fresh tampering.
    QUARANTINED=$(( ${QUARANTINED:-0} - ${QBASE:-0} ))
    if [ "${QUARANTINED:-0}" -gt 0 ]; then
        report "QUARANTINED $QUARANTINED $KEEP/quarantine"
    fi
    DIRTY=$(git diff --name-only HEAD -- cloud/state | tr '\n' ' ')
    if [ -n "$DIRTY" ]; then
        if [ "$POLICY" = "strict" ]; then
            # Halting is not deleting: the record that has to be published is copied out first, so a
            # later fire's tolerant reset cannot be the thing that loses it.
            preserve_local || true
            report "journal_dirty=$DIRTY"
            stale journal_dirty
        fi
        preserve_local || stale keep_unwritable
        git checkout -q -- cloud/state
        report "journal_reset=$DIRTY"
    fi
    # Journal integrity for entries (NOTES: a locally deleted journal record survived a "successful"
    # fetch). Narrowed from the old whole-tree check that made another fire's stage copy read as a
    # halt, and from the untracked-only rule that missed an observation stranded in a local commit.
    # An observation counts as published only if origin/main has it, not if this clone merely has it.
    PENDING=""
    _la="$TMPBASE/pam_local_risk_$$"
    _ra="$TMPBASE/pam_remote_risk_$$"
    { git ls-files --others --exclude-standard -- cloud/state/risk
      git ls-files -- cloud/state/risk; } | LC_ALL=C sort -u >"$_la"
    git ls-tree -r --name-only "refs/remotes/origin/$BRANCH" -- cloud/state/risk |
        LC_ALL=C sort >"$_ra"
    for f in $(comm -23 "$_la" "$_ra"); do
        [ -f "$f" ] || continue
        PENDING="${PENDING:+$PENDING }$f"
    done
    rm -f "$_la" "$_ra"
    if [ -n "$PENDING" ]; then
        report "risk_unpublished=$PENDING"
        if [ "$POLICY" = "strict" ]; then stale risk_unpublished; fi
    fi
    KEPT=$(git ls-files --others --exclude-standard -- cloud/state | wc -l | tr -d ' ')
    return 0
}

SELF_SHA=$(sha256_of "$0")
report "SCRIPT $SELF_SHA $0"
# The marker scripts/check_mount_drift.py --run-shard looks for, and the only proof of WHICH
# GENERATION of this file a fire executed: a shard's FETCHED/PUSHED shas are commits of the state
# repo, not of the transport. gate_batch.py already copies this stdout into transport_log, so every
# gate shard becomes run-side evidence without any role having to remember to record it.
if [ "$SELF_SHA" != "unavailable" ]; then
    report "pam_state.sh sha256=$SELF_SHA"
fi
mkdir -p "$KEEP" 2>/dev/null || true
QBASE=$(find "$KEEP/quarantine" -type f 2>/dev/null | wc -l | tr -d ' ')
sync_clone

# Checked for both paths, before anything else can decide the fire: the mounted copy is the one that
# carries every push, so if it is not origin's file the fire is being transported by old code (T16).
MOUNT="${PAM_MOUNT:-/data/workspace/pam_state.sh}"
if [ -f "$MOUNT" ] && [ "$MOUNT" != "$0" ]; then
    MOUNT_SHA=$(sha256_of "$MOUNT")
    CLONE_SHA=$(sha256_of "$WORK/scripts/pam_state.sh")
    if [ "$MOUNT_SHA" != "$CLONE_SHA" ]; then
        report "MOUNT_STALE mounted=$MOUNT_SHA clone=$CLONE_SHA use=$WORK/scripts/pam_state.sh"
    fi
fi

if [ "$FETCH_ONLY" = "1" ]; then
    verify_sync strict
    if [ "$ALIGN_MODE" = "aligned" ]; then WORD=ALIGNED; else WORD=FETCHED; fi
    report "FETCHED $(git rev-parse HEAD) remote=$REMOTE mode=$ALIGN_MODE kept=$KEPT files=$(ls cloud/state/inputs | tr '\n' ' ')"
    report "STATUS $WORD $(git rev-parse HEAD) kept=$KEPT"
    exit 0
fi

if [ "${1:-}" = "" ] || [ "${2:-}" = "" ] || [ "${3:-}" = "" ]; then
    echo "usage: pam_state.sh [--fetch-only] <et_session_date> <hhmm_label> <commit_subject> [path ...]" >&2
    exit 64
fi
DAY="$1"; LABEL="$2"; SUBJECT="$3"; shift 3

if [ "$#" -gt 0 ]; then
    PATHS="$*"
else
    PATHS="cloud/state/runs/$DAY"
fi
OWN_PATHS="$PATHS"

verify_sync tolerant
if [ ! -d "cloud/state" ]; then stale no_cloud_state; fi

# Copy this fire's output in from outside the clone, and only the paths it names: a stage file for
# another role must not sit in the worktree and read as journal dirt to the next --fetch-only (M6).
if [ -n "$STAGE" ] && [ -d "$STAGE" ]; then
    case "$STAGE" in
        "$WORK"|"$WORK"/*) : ;;
        *)
            for target in $PATHS; do
                if [ -d "$STAGE/$target" ]; then
                    mkdir -p "$target"
                    cp -a "$STAGE/$target/." "$target/"
                elif [ -f "$STAGE/$target" ]; then
                    mkdir -p "$(dirname "$target")"
                    cp -a "$STAGE/$target" "$target"
                fi
            done
            ;;
    esac
fi

mkdir -p "cloud/state/runs/$DAY"
for target in $PATHS; do
    if [ -e "$target" ] || [ -d "$target" ]; then
        git add -A "$target"
    fi
done

if git diff --cached --quiet; then STAGED=0; else STAGED=1; fi
if [ "$STAGED" = "1" ]; then
    git commit -q -m "run $DAY $LABEL ($TEMPLATE): $SUBJECT" || stale commit_failed
fi

# The Mac and other fires commit to the same branch between calls, so a rejected push is normal:
# rebase our own commit over whatever arrived and retry once. If the graft or a conflict blocks the
# rebase, realign to the new tip — preserving this commit — and re-apply this fire's own paths.
ATTEMPT=1
while : ; do
    if gitx push -q origin "HEAD:$BRANCH" 2>"$TMPBASE/pam_pushlog_$$"; then
        break
    fi
    PUSHERR=$(tr '\n' ' ' < "$TMPBASE/pam_pushlog_$$")
    report "push_rejected attempt=$ATTEMPT err=$PUSHERR"
    if [ "$ATTEMPT" = "2" ]; then
        report "STATUS STALE $(git rev-parse HEAD) reason=push_rejected_twice keep=$KEEP"
        echo "FAIL push rejected twice, likely a genuine conflict; work is in $KEEP and $STAGE" >&2
        exit 1
    fi
    ATTEMPT=2
    gitx fetch --depth "$DEPTH" origin "$REFMAP" >/dev/null 2>&1 || true
    if git rebase "refs/remotes/origin/$BRANCH" >"$TMPBASE/pam_rebase_$$" 2>&1; then
        continue
    fi
    git rebase --abort >/dev/null 2>&1 || true
    tr '\n' ' ' < "$TMPBASE/pam_rebase_$$" | sed 's/^/rebase_failed /' >&2
    REMOTE=$(gitx ls-remote origin "$BRANCH" | cut -f1)
    preserve_local || stale keep_unwritable
    git update-ref "refs/heads/$BRANCH" "refs/remotes/origin/$BRANCH"
    git checkout -q -f "$BRANCH" 2>/dev/null || true
    git reset -q --hard "refs/remotes/origin/$BRANCH" || stale reset_failed
    restore_kept
    for target in $PATHS; do
        if [ -e "$target" ] || [ -d "$target" ]; then git add -A "$target"; fi
    done
    if ! git diff --cached --quiet; then
        git commit -q -m "run $DAY $LABEL ($TEMPLATE): $SUBJECT" || stale commit_failed
    fi
done

LOCAL=$(git rev-parse HEAD)
REMOTE=$(gitx ls-remote origin "$BRANCH" | cut -f1)
if [ "$LOCAL" != "$REMOTE" ]; then
    report "STATUS STALE $LOCAL reason=push_not_landed local=$LOCAL remote=$REMOTE"
    echo "FAIL push did not land: local=$LOCAL remote=$REMOTE" >&2
    exit 1
fi

if [ "$STAGED" = "1" ]; then
    report "PUSHED $LOCAL $(git show --stat --oneline HEAD | head -3 | tr '\n' ' ')"
    report "STATUS PUSHED $LOCAL"
else
    report "NO_LOCAL_CHANGES HEAD=$LOCAL remote_verified=$REMOTE"
    report "STATUS CLEAN $LOCAL"
fi
exit 0
