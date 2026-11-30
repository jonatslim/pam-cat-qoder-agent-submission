#!/usr/bin/env python3
"""Build, list and brake the PAM Forward Schedules.

    python3 cloud/schedules/build_schedules.py                 # write 6 bodies, touch nothing
    python3 cloud/schedules/build_schedules.py --list          # what the account is actually armed with
    python3 cloud/schedules/build_schedules.py --runs all      # GET every fire: timeout vs never-started
    python3 cloud/schedules/build_schedules.py --post --yes-fire   # CREATE LIVE (Florence's call only)
    python3 cloud/schedules/build_schedules.py --pause all     # kill switch, or --pause <name>
    python3 cloud/schedules/build_schedules.py --resume all
    python3 cloud/schedules/build_schedules.py --patch         # push repo prompts/crons onto the live ones
    python3 cloud/schedules/build_schedules.py --patch --yes-fire pam-tick-open   # only the named ones

Contract, measured 2026-11-19 against the live API (each finding cost one rejected POST, none a schedule):

* Required: `identity_id`, `template_id`, `name`, `environment_id`, `initial_events`, `trigger_policy`.
* `trigger_policy` is `{"type":"cron","expression":"<5-field cron>","timezone":"Asia/Singapore"}`.
  The key is **`expression`** — `cron` returns "cron expression and timezone are required", which reads
  like a missing-timezone error and is not one.
* `initial_events` is `[{"type":"user.message","content":"<plain string>"}]`. `content` must be a string:
  an array of `{type:text}` blocks returns the generic "invalid request body", and `type` must be exactly
  `user.message` — `message` and `user_message` are both refused by name.
* Create answers **HTTP 200**, not 201.
* `execution.{timeout_ms,max_concurrent_runs,max_attempts}` is honoured. The default `timeout_ms` is
  **1800000 (30 min)**, not the 300000 the docs claim, so the field is a reduction, not a raise.
  `session_mode` is a fourth, honoured key (`new_session` on every live PAM schedule) and must be sent
  back or a whole-body patch drops it.
* **`timeout_ms` cancels the RUN, not the SANDBOX.** Measured 2026-11-19 on the live ticks: a run that
  reaches the ceiling is closed `status:"failed"` with `error.message:"consume schedule session stream
  failed: context deadline exceeded"`, `duration_ms == timeout_ms` and `push_status:"skipped"`, but the
  Session it started keeps working — `pam-tick-afternoon` at 2026-11-18T20:15Z was cut at 720 000 ms while
  its own session went on to run 2 536 s and bill 909.42 credits. The same happened to every tick fired on
  2026-11-19: the 15:00Z run closed at 15:12:00Z yet its Session was still `running` with
  `stats.active_seconds` 1 752 and 36.39 credits when read at 15:28Z — and at 15:45Z, 48 min after its run
  was cut, the 14:45Z tick had billed **51.60 credits** and the 15:00Z tick **51.35**. (`active_seconds`
  tracks Session age while a Session is `running`, so read the credits, not the seconds.) So `timeout_ms`
  is **not** a spend brake (N72 already killed the `budget` route); the only thing it bounds is how long a
  lead may keep working *and still be allowed to report*.
* **Run history IS readable**: `GET /schedules/{id}/runs`, `/runs`, `/run_logs` are 404, but
  `GET /forward/schedule_runs/{run_id}` returns the record (`status`, `duration_ms`, `error`,
  `trigger_context.execution`, `push_status`) and
  `GET /forward/schedule_runs?identity_id=…&schedule_id=…&limit=100` lists them. `run_id` also appears in
  each Session's `metadata`, and the Schedule item read carries `trigger_policy.last_run_at`. Use this,
  not the repo log, to answer "did the fire time out, or did it never run". **But re-key every returned row on
  `row["schedule_id"]` client-side and tag each count with its `triggered_at[:10]`**: the query parameter alone
  mixes Schedules (a mixed read on 2026-11-19 reported this Schedule's still-`running` fire as
  `failed dur=1800000`, and reported 2026-11-18's clean monitor numbers as 2026-11-19's). `--runs` does this now.
* With `max_concurrent_runs: 1` an in-flight run makes the next cron fire `status:"skipped"` with
  `error.message:"max_concurrent_runs reached"` and `duration_ms: 0` — measured on `pam-monitor-open`,
  where **426 of 600 attributed fires (71.0%) were skipped** because the previous one was still going (168 completed in
  96–290 s against its 300 000 ceiling, 6 cut at exactly 300 000). **Do not read the off-hours Schedule as a
  control that proves this is an RTH-only effect:** `pam-monitor-late` skipped 0 of 28 fires on 2026-11-18
  (1.5–51.8 s each) but 23 of 29 on 2026-11-19, and its three survivors took 216.8–238.3 s — 4–14x slower with
  four tick pipelines alive in parallel sandboxes on the same account. The guard only
  works while the RUN is open: with 720 000 the tick runs closed at 12 min while their Sessions kept going,
  so at 15:19Z three `pam-2-lead` tick pipelines (14:45/15:00/15:15Z) were live on book 5830214 at once.
  At 1 800 000 the skip returns as designed — the 15:30Z fire was still `running` at 956 s and the 15:45Z
  fire answered `skipped / max_concurrent_runs reached`, `duration_ms: 0`.
* **The slot counts RUNS, not SANDBOXES, so a ceiling raise cannot serialize the pipelines by itself.** At
  16:04Z, with the 15:45Z fire correctly skipped, **four** tick Sessions were still `running` on book
  5830214 (14:45, 15:15, 15:30, 16:00Z), because every run cut at its ceiling leaves an unsupervised
  sandbox working: the 14:45Z Session had been dead as a run for 67 minutes and had billed 69.29 credits,
  and the 15:00Z one reached 55.42 for a tick that produced no report. Nothing in `execution` reaps a
  Session — `timeout_ms` only closes the run's own stream. Do not read `max_concurrent_runs` as a lock on
  the book.
* `budget` is accepted and **silently dropped** — the response returns `budget: null`. A credit ceiling
  cannot be set this way, same failure mode as `github_repositories`.
* `status` sent to `POST /schedules/{id}` is ignored. Pausing is a subresource:
  `POST /schedules/{id}/pause` -> `status:"paused"`, `paused_reason:{"type":"manual"}`.
* **`DELETE` is 405** on both `/schedules/{id}` and `/schedules`, and `/delete` is 404. Schedules made
  over HTTP can be paused here and must be deleted in the console — which is why the two schema probes
  were neutralised by cron (`0 0 1 1 *`, first fire 2026-12-31T16:00Z) before they were paused.
* `--patch` sends the **whole** `body(spec)`, because a schedule cannot be deleted and rebuilt over HTTP:
  patch is the only in-place fix, and whatever `body()` leaves out is what the live schedule loses.
  `status` is not in that body on purpose — pausing stays a separate `POST /{id}/pause`, so patching an
  armed schedule never silently re-arms it and patching a braked one never silently re-brakes it.

Nothing here posts unless `--post` is paired with `--yes-fire`, because a tick that fires while the market
is open places real simulated orders.
"""
import json
import os
import subprocess
import sys

API = "https://api.qoder.com/api/v1/forward/schedules"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUTDIR = os.path.dirname(os.path.abspath(__file__))
IDFILE = os.path.join(OUTDIR, "schedule_ids.json")
ENVIRONMENT = "<QCA_ENVIRONMENT_ID>"
IDENTITY = "<QCA_IDENTITY_ID>"          # __qca_admin_identity__, the only one (§5.4)
TEMPLATE_IDS = {
    "pam-0-health": "<QCA_TEMPLATE_ID>",
    "pam-scan": "<QCA_TEMPLATE_ID>",
    "pam-gate": "<QCA_TEMPLATE_ID>",
    "pam-3-executor": "<QCA_TEMPLATE_ID>",
    "pam-4-report": "<QCA_TEMPLATE_ID>",
    "pam-2-lead": "<QCA_TEMPLATE_ID>",
}

RISK_CYCLE = (
    "CONTEST_CONTROL_V2. Follow skills/pam-risk/SKILL.md. Gate, executor (all modes), monitor and report "
    "each fetch and collect fresh raw cash, positions and ALL history, even flat. Timestamp captured_at "
    "before the oldest call; never fabricate raw data. Save an immutable unique snapshot at "
    "/data/out/cloud/state/runs/<ET-date>/<unique>-snapshot.json. From /data/clone run "
    "`python3 scripts/compliance.py --mode book --snapshot <absolute-snapshot-path> "
    "--record-risk /data/out/cloud/state/risk`. Inspect JSON despite nonzero: halt or not-yet-persisted "
    "observations can cause it. If risk_record_path is returned, IMMEDIATELY push BOTH explicit paths: "
    "`sh /data/workspace/pam_state.sh <ET-date> <unique-label> \"risk observation\" cloud/state/risk "
    "cloud/state/runs/<ET-date>/<unique>-snapshot.json` (substitute the exact filename, not a directory). "
    "Require PUSHED or remote-verified NO_LOCAL_CHANGES, then run mounted pam_state.sh --fetch-only "
    "again: FETCHED SHA must match remote and the clone must include the latest journal and this raw "
    "snapshot/observation. Rerun the same snapshot from the clone with --mode entry/book/report as "
    "appropriate; default --risk-dir is the clone journal, NEVER staging. Entry requires exit 0, "
    "pass=true, drawdown.observation_persisted=true and valid_until unexpired, within 480 seconds of "
    "oldest evidence/quotes. If expired, collect/publish/refetch/check a NEW batch, at most three total "
    "attempts per decision including resize; otherwise no entry or healthy claim. No production --now. "
    "Only scripts produce immutable hash-named risk records; preserve bootstrap and every observation. "
    "2% session-opening broker NAV loss halts the day; reset only next valid session with new baseline. "
    "5% maximum observed broker NAV drawdown latches portfolio halt: manual review, NO auto reset by "
    "rollover, NAV recovery or schedule resume; never delete/edit records or add a reset tool. "
    "On drawdown.flatten_required OR known daily/portfolio halt: cancel-confirm-reread-close residual, "
    "no targets/entries. Persist the trip first when possible; failure forbids entry, not safe reduction. "
    "Do NOT require book pass for closes: fresh validated history and close_order_slots can still be "
    "available under daily/portfolio/missing-baseline or persistence refusal. Unverified/exhausted quota "
    "permits cancels only. Collect/publish updated NAV/book immediately after entry/exit readbacks. "
)

TICK = ("Run one M15 tick. Fetch the clone and run scripts/compliance.py --mode clock first. "
        "Closed/unknown/outside-contest dates or a closed entry window mean NO NEW ENTRY. Otherwise "
        "scan preliminarily, then gate and executor independently collect/publish/refetch/check entry "
        "evidence, including raw quote_order_book(code=<candidate>, num=1) and required candidate.target. "
        "Quantity must EXACTLY match sizing.size; gate may use a diagnostic to resize only with a NEW "
        "full snapshot and publish/check cycle, never after PASS. Reject stale/missing spread or "
        "nonpositive net target reward after friction, no invented 2R floor. Execute approved orders "
        "serially in the unchanged regular session; preserve Efficient for all children. Dispatch "
        "RECONCILE whenever the book is not flat, an order was placed or amended, or any stage halted, "
        "failed or timed out; a flat book that placed nothing writes that reason in its own shard instead "
        "of spawning the child, and pam-monitor still owns every stop (N12/W-speed). " + RISK_CYCLE +
        "Push result shards too, until mounted pam_state.sh prints PUSHED or NO_LOCAL_CHANGES.")

# CONTEST_PLAN §5.8. One schedule per cron, so the tick row is three: SGT straddles two ET dates and a
# single mask cannot express "09:30-10:00 ET tonight plus 00:00-04:45 ET tomorrow".
# The same straddle splits the stop monitor in two. It is a *separate schedule* rather than a longer tick
# because a Forward session cannot stay alive on purpose: every fire starts a new sandbox, so the only
# durable watcher is a clock. RTH (ET 09:30-16:00) is SGT 22:30-05:00; the masks cover 22:00-23:59 and
# 00:00-04:59. The 22:00 SGT / 09:00 ET start now supports the earliest eligible opening-NAV baseline.
# Every flat fire must fetch, read cash/history/positions and persist risk; old no-clone cost figures
# no longer describe this protocol. Entry/execution hours and Efficient mode are unchanged.
MONITOR = ("MONITOR. Watch paper book 5830214 only. Fetch and run compliance.py --mode clock. " +
           RISK_CYCLE +
           "At/after 09:00 ET on a valid session, flat/no pending/no fills since ET midnight allows "
           "the script to freeze the first persisted qualifying opening NAV. Late arrivals cannot clear a halt. "
           "No positions AND no resting orders permits monitor=CLEAN ONLY after healthy post-publish "
           "--mode book with drawdown.observation_persisted=true. No clone/cash/push shortcut; missing "
           "state/baseline or known halt is FAIL/HALT even flat. Enforce drawdown halts, date-specific "
           "flatten deadlines, liquidity alerts, missing protection and recorded stop breaches. "
           "Cancel competing legs, confirm terminal, reread residual positions and verify close_order_slots "
           "before closing. Search both *_exec.json and *_executor.json for protection. Never open, "
           "place a target, loop or sleep. Push action shards; only healthy unbreached protected positions "
           "may report HOLD with trigger/quote and no order. Remain Efficient.")
RESUME_CMD = ("printf 'Authorization: Bearer %s\\n' \"$QCA_PAT\" | curl -sS --max-time 30 -H @- -X POST "
              "https://api.qoder.com/api/v1/forward/schedules/<QCA_SCHEDULE_ID>/unpause >/dev/null; "
              "printf 'Authorization: Bearer %s\\n' \"$QCA_PAT\" | curl -sS --max-time 30 -H @- "
              "https://api.qoder.com/api/v1/forward/schedules/<QCA_SCHEDULE_ID> "
              "| grep -o '\"status\":\"[a-z]*\"'")
SCHEDULES = [
    {
        "name": "pam-0-health-preopen",
        "template": "pam-0-health",
        "cron": "15 9 * * 1-5", "tz": "America/New_York",
        "prompt": ("CONTEST_CONTROL_V2. Run the pre-open health check. Prove the five things "
                   "in order and report each OK or FAIL: (1) a live quote answering ret_code 0, (2) the account "
                   "with its NAV and cash, (3) the active-order list (resting orders, status 2, in "
                   "sim_trade_history_order_list), (4) a git fetch using the vault credential gives a clone with "
                   "cloud/universe/ and cloud/state/inputs/pam_params.csv, (5) the five tables under "
                   "/data/workspace/. Put which of the five broke in the first line. Then do step 6 of your "
                   "Template: freeze today's scan slice, the one file you may write and push. Repair nothing "
                   "else and place no order."),
    },
    # 720000 killed EVERY tick that fired on 2026-11-19: `schedule_runs` shows 4/4 of today's fires
    # (14:30, 14:45, 15:00, 15:15Z — closed 14:42, 14:57, 15:12, 15:27Z) and 4/8 of yesterday's ending
    # `failed / context deadline exceeded` at exactly duration_ms == 720000. The
    # ceiling has to cover the whole chain, not the scan alone: the first 60-name slice fire (10:00 ET) spent
    # 549 s in pam-scan and was only dispatching the gate at 608 s, i.e. 111 s before the ceiling hit.
    # 1800000 is the documented-measured default and the largest value proven to be accepted; raising it
    # buys no extra credit spend (the sandbox already outlives the run) and it does restore the concurrency
    # guard — the 15:45Z fire answered `skipped: max_concurrent_runs reached` instead of starting a second
    # pipeline on the same book, which is the safer answer.
    # MEASURED COST OF THAT SAFETY, 16:04Z: the 15:30Z fire still did not finish — it died at
    # `duration_ms == 1800000`, `completed_at 16:00:00Z`, `push_status: skipped`, no report shard. So 30 min
    # is not enough either and the ceiling is no longer the binding constraint; `scan_slice_size` or splitting
    # the chain across fires is (N109). Keep 1800000: it is the largest honoured value, and a longer ceiling
    # strictly dominates a shorter one here — every fire that dies at 1800 s at least reaches stages the
    # 720 s cut never got to.
    # Merged 2026-11-20 (Florence): the old open/morning/afternoon (ticks) and open/late (monitor) pairs had
    # identical prompts and differed only because an SGT cron cannot span midnight (weekday numbers shift,
    # Mon-Fri evening vs Tue-Sat morning). In America/New_York the session never crosses midnight, so one
    # expression covers it. 09:00/09:15 ET ticks are outside the entry window and end fast on the clock check.
    {"name": "pam-lead-tick", "template": "pam-2-lead", "cron": "*/15 9-15 * * 1-5", "tz": "America/New_York",
     "prompt": TICK, "timeout_ms": 1800000},
    {"name": "pam-monitor", "template": "pam-3-executor", "cron": "*/1 9-15 * * 1-5", "tz": "America/New_York",
     "prompt": MONITOR, "timeout_ms": 300000},
    {
        "name": "pam-flatten",
        "template": "pam-3-executor",
        "cron": "45 15 * * 1-5", "tz": "America/New_York",
        "prompt": ("Flatten. Fetch and run compliance.py --mode clock for the ET date; the one-minute "
                   "monitor owns earlier date-specific deadlines. N126 (hold_overnight): if the clock "
                   "answer has flatten_due false, and no halt or drawdown.flatten_required is known, this "
                   "fire closes NOTHING - cancel no order, close no position, write no shard, answer "
                   "'flatten: not due (hold_overnight, positions carried to their stop/target)' and end. "
                   "hold_overnight is ON (pam_params.csv, 2026-11-20), so on ordinary sessions this fire is a "
                   "halt/drawdown backstop only; it still flattens for real on special sessions (25 Nov, 27 Nov) "
                   "or when flatten_due is true, and then everything below runs. " + RISK_CYCLE +
                   "Cancel all resting orders, confirm terminal, reread actual positions and close only "
                   "residual quantities within fresh verified close_order_slots, even if book pass=false "
                   "because of drawdown/baseline/persistence. Never open/reverse, place targets or bypass "
                   "quota refusal. Verify flat or report unclosed quantity/error. Persist post-exit NAV, "
                   "record actual exit_reason (eod or drawdown halt), push shards via mounted pam_state.sh. "
                   "Keep regular-session execution and Efficient mode unchanged."),
    },
    {
        "name": "pam-4-report-eod",
        "template": "pam-4-report",
        "cron": "30 16 * * 1-5", "tz": "America/New_York",
        "prompt": ("Close the book for today's ET session date. " + RISK_CYCLE +
                   "Fold decision shards (not raw snapshots or risk observations) into "
                   "cloud/state/logs/DECISION_LOG.csv in fixed 23-column order, ticker bare uppercase. "
                   "Compute R_realized, profit factor and reject mix from unchanged gross risk_realized, "
                   "not risk_intended; keep strategy drawdown separate from broker NAV drawdown. After "
                   "publication/refetch run --mode report and include drawdown.observation_persisted, "
                   "daily opening NAV, daily net/loss fraction, observed portfolio peak/drawdown, both "
                   "halts and trip evidence. Missing baseline/state stays unknown/FAIL, never healthy. "
                   "Separate original $100,000, broker NAV/account return, strategy P&L and gross fills. "
                   "Show shard friction estimates separately from actual fees/interest, unknown without "
                   "broker evidence; spread slippage is a scenario, not a guarantee. Count unique executed "
                   "order IDs, not rows or partial fills. Push log/report with mounted pam_state.sh; "
                   "then perform the EOD DAILY EVAL exactly as your Template describes it (best-effort; "
                   "it never changes the duties above); "
                   "Do NOT touch the pam-monitor schedule (Florence 2026-11-20: it is OFF by default and only the "
                   "executor turns it on, after a filled entry); "
                   "remain Efficient and never trade."),
        "timeout_ms": 1800000,
    },
]


def body(spec, cron=None):
    return {
        "name": spec["name"],
        "identity_id": IDENTITY,
        "template_id": TEMPLATE_IDS[spec["template"]],
        "environment_id": ENVIRONMENT,
        "initial_events": [{"type": "user.message", "content": spec["prompt"]}],
        "trigger_policy": {"type": "cron", "expression": cron or spec["cron"],
                           "timezone": spec.get("tz", "Asia/Singapore")},
        "execution": {"timeout_ms": spec.get("timeout_ms", 720000), "max_concurrent_runs": 1,
                      "max_attempts": 1, "session_mode": spec.get("session_mode", "new_session")},
    }


def read_pat():
    with open(os.path.expanduser("~/.qoder/qca_pat")) as fh:
        for line in fh:
            line = line.strip()
            if line.startswith("QCA_PAT="):
                return line.split("=", 1)[1].strip()
    raise SystemExit("~/.qoder/qca_pat holds no QCA_PAT= line")


def curl(args):
    out = subprocess.run(["curl", "-sS", "--max-time", "60", "-w", "\nHTTP=%{http_code}", "-H", "@-"] + args,
                         input="Authorization: Bearer " + read_pat() + "\n",
                         capture_output=True, text=True, timeout=70, check=True).stdout
    bodytext, _, status = out.rpartition("HTTP=")
    return status.strip(), bodytext.strip()


def load_ids():
    if os.path.exists(IDFILE):
        with open(IDFILE) as fh:
            return json.load(fh)
    return {}


def save_ids(ids):
    with open(IDFILE, "w") as fh:
        json.dump(ids, fh, indent=2, sort_keys=True)
        fh.write("\n")


def show(rows):
    for r in rows:
        tp = r.get("trigger_policy") or {}
        print("%-22s %-7s %-24s %-18s next %s" % (
            r["name"], r.get("status"), r["id"], tp.get("expression"),
            (tp.get("upcoming_runs_at") or ["-"])[0]))


def cmd_list():
    status, text = curl([API + "?limit=100"])
    if not status.startswith("2"):
        print("HTTP %s %s" % (status, text[:200]))
        return 1
    show(json.loads(text).get("data") or [])
    return 0


def cmd_brake(target, verb):
    ids = load_ids()
    if target == "all":
        named = dict(ids)
    elif target in ids:
        named = {target: ids[target]}
    elif target in set(ids.values()):
        named = {k: v for k, v in ids.items() if v == target}
    else:
        named = {}
    if not named:
        print("no recorded schedule named %r (schedule_ids.json holds %s)"
              % (target, sorted(ids) or "nothing"))
        return 1
    rc = 0
    for name, sid in sorted(named.items()):
        status, text = curl(["-X", "POST", "%s/%s/%s" % (API, sid, verb)])
        ok = status.startswith("2")
        new = ""
        if ok:
            try:
                new = json.loads(text).get("status", "")
            except ValueError:
                pass
        print("%s %-22s %s" % ("OK  " if ok else "FAIL", name, new or text[:120]))
        rc = 0 if ok else 1
    return rc


def cmd_post():
    ids = load_ids()
    for spec in SCHEDULES:
        if spec["name"] in ids:
            print("SKIP %-22s already created as %s" % (spec["name"], ids[spec["name"]]))
            continue
        status, text = curl(["-X", "POST", API, "-H", "Content-Type: application/json",
                            "--data-binary", json.dumps(body(spec))])
        if not status.startswith("2"):
            print("FAIL %-22s HTTP %s %s" % (spec["name"], status, text[:200]))
            return 1
        rec = json.loads(text)
        ids[spec["name"]] = rec["id"]
        save_ids(ids)
        print("OK   %-22s %s  %s SGT -> %s" % (spec["name"], rec["id"], spec["cron"], spec["template"]))
    return 0


def cmd_patch(names=None):
    ids = load_ids()
    rc = 0
    for spec in SCHEDULES:
        if names and spec["name"] not in names:
            continue
        sid = ids.get(spec["name"])
        if not sid:
            print("SKIP %-22s no recorded schedule id, so it was never created by --post" % spec["name"])
            continue
        want = body(spec)
        status, text = curl(["-X", "POST", "%s/%s" % (API, sid), "-H", "Content-Type: application/json",
                            "--data-binary", json.dumps(want)])
        if not status.startswith("2"):
            print("FAIL %-22s HTTP %s %s" % (spec["name"], status, text[:200]))
            rc = 1
            continue
        got = json.loads(text)
        cron = (got.get("trigger_policy") or {}).get("expression")
        prompt = (got.get("initial_events") or [{}])[0].get("content") or ""
        exec_diff = ""
        if (got.get("execution") or {}) != want["execution"]:
            exec_diff = "   execution readback %s != sent %s" % (got.get("execution"), want["execution"])
        same = cron == want["trigger_policy"]["expression"] and prompt == spec["prompt"] \
            and got.get("template_id") == want["template_id"] and not exec_diff
        print("%s %-22s %-7s %s  ev=%s exec=%s%s" % ("OK  " if same else "WARN", spec["name"],
                                                     got.get("status"), cron,
                                                     got.get("initial_events_version") or "?",
                                                     (got.get("execution") or {}).get("timeout_ms"),
                                                     "" if same else "   <- does not match the repo body"
                                                     + exec_diff))
        if not same:
            rc = 1
    if names:
        unknown = set(names) - {s["name"] for s in SCHEDULES}
        if unknown:
            print("WARN unknown schedule name(s): %s" % ", ".join(sorted(unknown)))
            rc = 1
    return rc


def cmd_runs(target, limit=20):
    """GET the run records: the only way to see whether a fire timed out or never started."""
    ids = load_ids()
    named = dict(ids) if target == "all" else ({target: ids[target]} if target in ids
                                               else {k: v for k, v in ids.items() if v == target})
    if not named:
        print("no recorded schedule named %r" % target)
        return 1
    rc = 0
    for name, sid in sorted(named.items()):
        status, text = curl(["%s?identity_id=%s&schedule_id=%s&limit=%d"
                             % (API.replace("/schedules", "/schedule_runs"), IDENTITY, sid, limit)])
        if not status.startswith("2"):
            print("FAIL %-22s HTTP %s %s" % (name, status, text[:160]))
            rc = 1
            continue
        rows = json.loads(text).get("data") or []
        # The `schedule_id` query parameter is NOT trusted: an unfiltered read mixes Schedules, and a
        # foreign row looks exactly like a real one (2026-11-19: a mixed list showed this Schedule's running
        # fire as `failed dur=1800000` several minutes before its deadline, and yesterday's clean monitor
        # counts as today's). Re-key every row client-side, and say how many were dropped.
        mine = [r for r in rows if r.get("schedule_id") == sid]
        foreign = len(rows) - len(mine)
        bad = [r for r in mine if r.get("status") in ("failed", "skipped")]
        print("%-22s %d runs, %d failed/skipped%s" % (name, len(mine), len(bad),
              "" if not foreign else "  (%d foreign rows dropped by schedule_id re-key)" % foreign))
        for r in sorted(mine, key=lambda x: x.get("triggered_at") or ""):
            ex = (r.get("trigger_context") or {}).get("execution") or {}
            print("    %s %-9s dur=%-9s tm=%-8s push=%-8s %s" % (
                r.get("triggered_at"), r.get("status"), r.get("duration_ms"), ex.get("timeout_ms"),
                r.get("push_status"), ((r.get("error") or {}).get("message") or "")[:56]))
    return rc


def main(argv):
    if "--list" in argv:
        return cmd_list()
    if "--runs" in argv:
        return cmd_runs(argv[argv.index("--runs") + 1] if len(argv) > argv.index("--runs") + 1
                        else "all")
    if "--pause" in argv:
        return cmd_brake(argv[argv.index("--pause") + 1] if len(argv) > argv.index("--pause") + 1
                         else "all", "pause")
    if "--resume" in argv:
        return cmd_brake(argv[argv.index("--resume") + 1] if len(argv) > argv.index("--resume") + 1
                         else "all", "unpause")
    if "--post" in argv:
        if "--yes-fire" not in argv:
            print("REFUSED. These crons fire within minutes of a live market session. Re-run with "
                  "--post --yes-fire when the book is meant to be armed.")
            return 1
        return cmd_post()
    if "--patch" in argv:
        if "--yes-fire" not in argv:
            print("REFUSED. A patch rewrites the instruction the NEXT fire obeys, so it is arming work "
                  "like --post. Re-run with --patch --yes-fire.")
            return 1
        return cmd_patch([a for a in argv if not a.startswith("-")] or None)
    for spec in SCHEDULES:
        path = os.path.join(OUTDIR, spec["name"] + ".json")
        with open(path, "w") as fh:
            json.dump(body(spec), fh, indent=2)
            fh.write("\n")
        print("wrote %-34s (%s, %s SGT)" % (path, spec["template"], spec["cron"]))
    print("\nNo schedule created. --post --yes-fire is the only path that arms the book; --patch "
          "--yes-fire rewrites the prompt of a schedule that already exists.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
