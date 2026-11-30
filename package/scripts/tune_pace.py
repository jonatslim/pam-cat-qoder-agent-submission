#!/usr/bin/env python3
"""Auto-tune the scan pacing after every M15 tick (Florence 2026-11-23).

Goal: scan as many names per tick as the quote rate limit and the tick clock allow. Nothing here touches a
trading rule: only four rows of pam_params.csv move, each inside hard bounds, and every move is logged.

    python3 scripts/tune_pace.py                 # evaluate the newest finished tick, apply + push
    python3 scripts/tune_pace.py --dry-run       # print the decision only
    python3 scripts/tune_pace.py --tick 15:00    # evaluate the tick that started 15:00 UTC today

The four knobs (defaults in cloud/state/inputs/pam_params.csv, live values in cloud/state/tuning/active.json):
  pipeline_leads        block size = ceil(slice_rows / pipeline_leads) names per lead
  active_leads          how many leads (A, B, ...) the serial chain runs; pam_relay stops the chain past it
  scan_calls_per_turn   quote_cur_kline calls the lead puts in one assistant turn
  scan_batch_gap_s      seconds the lead sleeps between those turns

It runs on the relay sandbox (pam_relay.py runs it at the start of every tick; never the Mac), reads each lead session's events from the Forward API
(rate_limited answers, timings, MISSING BARS), edits a PRIVATE clone and pushes. Leads fetch the repo at the start
of every tick, so a change pushed between ticks lands in every lead of the next tick at once. If the Mac is
off, nothing changes: the params simply stay as they were.
"""
import argparse
import csv
import datetime as dt
import json
import math
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "cloud", "sessions"))
sys.path.insert(0, HERE)                      # cloud: pam_relay.py sits next to this file in /data/workspace

CLONE = os.path.expanduser("~/code/.p178_tune_clone")
PARAMS = "cloud/state/inputs/pam_params.csv"
LOG = "cloud/state/tuning/tuning_log.csv"
ACTIVE = "cloud/state/tuning/active.json"
LOG_FIELDS = ["utc", "tick_utc", "action", "reason", "leads_run", "klines", "rate_limited", "missing", "chain_s",
              "names_scanned", "sec_per_name", "block", "active_leads", "calls_per_turn", "gap_s", "overran"]

# Hard bounds. The tuner can never leave them, whatever the data says.
B_MIN, B_MAX = 15, 60            # names per lead (60 = Friday's block)
L_MIN, L_MAX = 1, 2              # leads in the chain; capped at A+B until 60 x 2 is proven to finish inside a tick (Florence 2026-11-23)
CALLS_MIN, CALLS_MAX = 5, 60     # klines per assistant turn (60 = last Friday: whole block in one turn)
GAP_MIN, GAP_MAX = 0, 60         # seconds between turns (0 = no gap, last Friday: no rate limits at 2 leads x 60)
BUDGET_S = 840                   # scan + lp_verify of the last lead done 14 min after the bar: ready for the next tick
HEAVY_RL = 6                     # this many rate_limited answers in one tick = shrink the block, not just pace

TICK_MARKERS = ("Run ONE M15 tick now", "run the first tick now")


# ---------------------------------------------------------------- the decision (pure, unit-tested)

def block_of(rows, pipeline_leads):
    return -(-rows // max(1, pipeline_leads))


def decide(cur, tick, rows):
    """cur: {block, leads, calls, gap}; tick: {leads_run, klines, rl, missing, chain_s, names, overran}.
    Returns (new cur, action, reason). One gentle step per tick: multiplicative on trouble, additive on a clean run."""
    new = dict(cur)
    if not tick["leads_run"]:
        return new, "HOLD", "no lead ran this tick"
    sec_per_name = tick["chain_s"] / max(1, tick["names"])
    if tick["missing"]:
        new["calls"] = max(CALLS_MIN, int(cur["calls"] * 0.7))
        new["gap"] = min(GAP_MAX, cur["gap"] + 10)
        new["block"] = max(B_MIN, int(cur["block"] * 0.8))
        return _clamp(new), "SHRINK", "bars missing after the scan (a lead fell back or lost names)"
    if tick["rl"] >= HEAVY_RL:
        new["calls"] = max(CALLS_MIN, int(cur["calls"] * 0.7))
        new["gap"] = min(GAP_MAX, cur["gap"] + 10)
        new["block"] = max(B_MIN, int(cur["block"] * 0.8))
        return _clamp(new), "SHRINK", "%d rate_limited answers: smaller block and slower pacing" % tick["rl"]
    if tick["rl"] > 0:
        new["calls"] = max(CALLS_MIN, int(cur["calls"] * 0.7))
        new["gap"] = min(GAP_MAX, cur["gap"] + 10)
        return _clamp(new), "SLOW", "%d rate_limited answers: pace only, block kept" % tick["rl"]
    if tick["overran"]:
        if cur["leads"] > L_MIN:
            new["leads"] = cur["leads"] - 1
            return _clamp(new), "SHRINK", "chain ran past the %d s budget: one lead fewer" % BUDGET_S
        new["block"] = max(B_MIN, int(cur["block"] * 0.8))
        return _clamp(new), "SHRINK", "one lead already overran the budget: smaller block"
    # clean tick: speed up pacing a little, then use the headroom for more names
    new["gap"] = max(GAP_MIN, cur["gap"] - 5)
    new["calls"] = min(CALLS_MAX, cur["calls"] + 5)
    projected = sec_per_name * cur["block"] * (cur["leads"] + 1)
    if cur["block"] < B_MAX and sec_per_name * (cur["block"] + 5) * cur["leads"] < 0.85 * BUDGET_S:
        new["block"] = cur["block"] + 5
        return _clamp(new), "GROW", "clean tick, %.1f s/name: block +5" % sec_per_name
    if cur["leads"] < L_MAX and projected < 0.85 * BUDGET_S and cur["leads"] * cur["block"] < rows:
        new["leads"] = cur["leads"] + 1
        return _clamp(new), "GROW", "clean tick, %.1f s/name: one more lead" % sec_per_name
    return _clamp(new), "HOLD", "clean tick, at the budget or the bounds (%.1f s/name)" % sec_per_name


def _clamp(c):
    c["block"] = max(B_MIN, min(B_MAX, c["block"]))
    c["leads"] = max(L_MIN, min(L_MAX, c["leads"]))
    c["calls"] = max(CALLS_MIN, min(CALLS_MAX, c["calls"]))
    c["gap"] = max(GAP_MIN, min(GAP_MAX, c["gap"]))
    return c


# ---------------------------------------------------------------- reading the tick back from the API

def parse_ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def events_of(call, sid, since):
    out, after = {}, None
    for _ in range(12):
        path = "/sessions/%s/events?limit=100&order=desc%s" % (sid, ("&after_id=" + after) if after else "")
        st, ev = call("GET", path)
        data = ev.get("data", []) if isinstance(ev, dict) else []
        if st != 200 or not data:
            break
        for e in data:
            out[e["id"]] = e
        if parse_ts(data[-1]["processed_at"]) < since or not ev.get("has_more"):
            break
        after = ev.get("last_id")
    return sorted(out.values(), key=lambda e: e["processed_at"])


def lead_metrics(events, t0, t1):
    """One lead's tick between t0 (its TICK message) and t1 (the end of the window)."""
    win = [e for e in events if t0 <= parse_ts(e["processed_at"]) < t1]
    m = {"klines": 0, "rl": 0, "missing": False, "t_done": None, "names": 0}
    uses = {}
    for e in win:
        txt = json.dumps(e)
        if e["type"] == "agent.mcp_tool_use" and "quote_cur_kline" in txt:
            m["klines"] += 1
        if e["type"] == "agent.mcp_tool_result" and "rate_limited" in txt:
            m["rl"] += 1
        if e["type"] == "agent.tool_use":
            uses[e["id"]] = json.dumps(e.get("input", ""))
        if e["type"] == "agent.tool_result":
            if "MISSING BARS" in txt or "HARVEST FOUND NOTHING" in txt:
                m["missing"] = True
            cmd = uses.get(e.get("tool_use_id"), "")
            ts = parse_ts(e["processed_at"])
            if "lp_verify.py" in cmd:
                m["t_lp"] = ts                        # scan + lp_verify finished: the moment the next lead may start
            elif "scan_slice.py" in cmd and "--tick" in cmd:
                m["t_scan"] = ts
    m["t_done"] = m.get("t_lp") or m.get("t_scan")
    m["names"] = m["klines"]
    return m


def tick_metrics(call, quarter, now):
    """Aggregate every lead that received a TICK in [quarter, quarter + 14 min)."""
    end = quarter + dt.timedelta(minutes=14)
    st, rows = call("GET", "/sessions?limit=100")
    sessions = [r for r in rows.get("data", []) if (r.get("title") or "").startswith("pam-warm ")] if st == 200 else []
    agg = {"leads_run": 0, "klines": 0, "rl": 0, "missing": False, "names": 0, "chain_s": 0.0, "overran": False,
           "first": None, "last": None}
    for s in sessions:
        if parse_ts(s["created_at"]) > end:
            continue
        evs = events_of(call, s["id"], quarter)
        ticks = [e for e in evs if e["type"] == "user.message" and quarter <= parse_ts(e["processed_at"]) < end
                 and any(k in json.dumps(e) for k in TICK_MARKERS)]
        if not ticks:
            continue
        t0 = parse_ts(ticks[0]["processed_at"])
        m = lead_metrics(evs, t0, end)
        agg["leads_run"] += 1
        agg["klines"] += m["klines"]
        agg["rl"] += m["rl"]
        agg["missing"] = agg["missing"] or m["missing"]
        agg["names"] += m["names"]
        agg["first"] = t0 if agg["first"] is None else min(agg["first"], t0)
        done = m["t_done"] or (now if s.get("status") in ("running", "queued") else None)
        if m["t_done"] is None and s.get("status") in ("running", "queued"):
            agg["overran"] = True                     # still working when we looked: it did not finish in time
        if done:
            agg["last"] = done if agg["last"] is None else max(agg["last"], done)
    if agg["first"] and agg["last"]:
        agg["chain_s"] = (agg["last"] - agg["first"]).total_seconds()
        agg["overran"] = agg["overran"] or agg["chain_s"] > BUDGET_S
    return agg


# ---------------------------------------------------------------- params + git

def read_rows(path):
    with open(path) as fh:
        return list(csv.reader(fh))


def get_param(rows, key, default=None):
    for r in rows:
        if r and r[0] == key:
            return r[1]
    return default


def set_param(path, key, value):
    """Edit only the value column, byte-for-byte elsewhere (the source column holds free text with commas)."""
    out, hit = [], False
    with open(path) as fh:
        for line in fh:
            if line.startswith(key + ","):
                parts = line.rstrip("\n").split(",", 2)
                line = "%s,%s,%s\n" % (parts[0], value, parts[2])
                hit = True
            out.append(line)
    if not hit:
        raise SystemExit("param %s not in %s" % (key, path))
    with open(path, "w") as fh:
        fh.writelines(out)


def git(args, cwd, check=True):
    return subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True, check=check)


def prepare_clone():
    if not os.path.isdir(os.path.join(CLONE, ".git")):
        url = git(["remote", "get-url", "origin"], REPO).stdout.strip()
        subprocess.run(["git", "clone", "-q", url, CLONE], check=True)
    git(["fetch", "-q", "origin"], CLONE)
    git(["checkout", "-q", "main"], CLONE)
    git(["reset", "-q", "--hard", "origin/main"], CLONE)


def push_with_retry(msg):
    git(["add", "cloud/state/tuning"], CLONE)
    if git(["diff", "--cached", "--quiet"], CLONE, check=False).returncode == 0:
        return "nothing staged"
    git(["-c", "user.name=p178-tuner", "-c", "user.email=tuner@localhost", "commit", "-q", "-m", msg], CLONE)
    for _ in range(3):
        if git(["push", "-q", "origin", "HEAD:main"], CLONE, check=False).returncode == 0:
            return "pushed"
        git(["pull", "-q", "--rebase", "origin", "main"], CLONE, check=False)
    return "push failed"


# ---------------------------------------------------------------- main

def latest_quarter(now, settle_min):
    q = now.replace(second=0, microsecond=0)
    q -= dt.timedelta(minutes=q.minute % 15)
    if (now - q).total_seconds() < settle_min * 60:
        q -= dt.timedelta(minutes=15)
    return q


def in_session(now):
    try:
        from zoneinfo import ZoneInfo
        et = now.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        return True
    return et.weekday() < 5 and 9 * 60 + 30 <= et.hour * 60 + et.minute < 16 * 60 + 15


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--tick", help="HH:MM UTC today: the tick to evaluate (default: the newest finished one)")
    ap.add_argument("--settle-min", type=int, default=11, help="evaluate a tick this many minutes after it started")
    ap.add_argument("--any-time", action="store_true")
    ap.add_argument("--cloud", action="store_true", help="run inside the relay sandbox: work in /data/clone (already fetched), "
                    "push through pam_state.sh; never touches the Mac")
    ap.add_argument("--prev", action="store_true", help="evaluate the quarter BEFORE the current one (the relay runs this at "
                    "the start of a tick)")
    a = ap.parse_args()
    global CLONE
    now = dt.datetime.now(dt.timezone.utc)
    if not a.any_time and not in_session(now):
        print("TUNE SKIP outside the session")
        return 0
    from pam_relay import call
    if a.tick:
        hh, mm = a.tick.split(":")
        quarter = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
    elif a.prev:
        quarter = latest_quarter(now, 0) - dt.timedelta(minutes=15)
    else:
        quarter = latest_quarter(now, a.settle_min)
    if a.cloud:
        CLONE = "/data/clone"
    else:
        prepare_clone()
    params_path = os.path.join(CLONE, PARAMS)
    rows = read_rows(params_path)
    slice_rows = 478
    slice_glob = os.path.join(CLONE, "cloud/state/runs", quarter.strftime("%Y-%m-%d"))
    try:
        # ET date differs from UTC late in the evening only; the session never reaches it
        import glob
        files = glob.glob(os.path.join(os.path.dirname(slice_glob), "*", "scan_slice_*.csv"))
        if files:
            newest = sorted(files)[-1]
            slice_rows = max(1, sum(1 for _ in open(newest)) - 1)
    except Exception:
        pass
    import tuning_overlay
    over = tuning_overlay.read_active(params_path)
    def pv(key, default):
        return int(float(over.get(key, get_param(rows, key, default))))
    pl = pv("pipeline_leads", 16)
    cur = {"block": block_of(slice_rows, pl), "leads": pv("active_leads", 2),
           "calls": pv("scan_calls_per_turn", 15), "gap": pv("scan_batch_gap_s", 15)}
    tick = tick_metrics(call, quarter, now)
    tick["names"] = min(tick["names"], cur["block"] * tick["leads_run"])   # klines include retries; names are at most the blocks
    new, action, reason = decide(cur, tick, slice_rows)
    new_pl = math.ceil(slice_rows / new["block"])
    line = ("TUNE %s tick=%s %s | leads_run=%d klines=%d rl=%d missing=%s chain_s=%.0f overran=%s | "
            "block %d->%d leads %d->%d calls %d->%d gap %d->%d (pipeline_leads %d->%d) | %s" % (
                action, quarter.strftime("%H:%M"), "DRY" if a.dry_run else "", tick["leads_run"], tick["klines"],
                tick["rl"], tick["missing"], tick["chain_s"], tick["overran"], cur["block"], new["block"],
                cur["leads"], new["leads"], cur["calls"], new["calls"], cur["gap"], new["gap"], pl, new_pl, reason))
    print(line)
    if a.dry_run:
        return 0
    log_path = os.path.join(CLONE, LOG)
    if a.cloud and os.path.exists(log_path):
        rows_done = [r for r in csv.reader(open(log_path)) if r]
        if rows_done and rows_done[-1][0][:10] == now.strftime("%Y-%m-%d") and rows_done[-1][1] == quarter.strftime("%H:%M"):
            print("TUNE SKIP tick %s already evaluated" % quarter.strftime("%H:%M"))
            return 0
    if a.cloud:
        # Lead A runs this at the END of its tick. Block/lead changes move the block boundaries, so they are applied only when
        # every active lead already started this tick (already fetched its params); otherwise only the pacing knobs move.
        started = tick_metrics(call, latest_quarter(now, 0), now)["leads_run"]
        if started < cur["leads"] and (new["block"] != cur["block"] or new["leads"] != cur["leads"]):
            print("TUNE DEFER block/leads change: only %d of %d leads started this tick; pacing knobs only" % (started, cur["leads"]))
            new["block"], new["leads"] = cur["block"], cur["leads"]
            new_pl = pl
    changed = (new != cur)
    if changed or not os.path.exists(os.path.join(CLONE, ACTIVE)):
        os.makedirs(os.path.join(CLONE, os.path.dirname(ACTIVE)), exist_ok=True)
        with open(os.path.join(CLONE, ACTIVE), "w") as fh:
            json.dump({"pipeline_leads": new_pl, "active_leads": new["leads"], "scan_calls_per_turn": new["calls"],
                       "scan_batch_gap_s": new["gap"], "tuned_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "from_tick": quarter.strftime("%H:%M"), "action": action}, fh, indent=1, sort_keys=True)
            fh.write("\n")
    log_path = os.path.join(CLONE, LOG)
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    fresh = not os.path.exists(log_path)
    with open(log_path, "a", newline="") as fh:
        w = csv.writer(fh)
        if fresh:
            w.writerow(LOG_FIELDS)
        w.writerow([now.strftime("%Y-%m-%dT%H:%M:%SZ"), quarter.strftime("%H:%M"), action, reason, tick["leads_run"],
                    tick["klines"], tick["rl"], tick["missing"], "%.0f" % tick["chain_s"], tick["names"],
                    "%.1f" % (tick["chain_s"] / max(1, tick["names"])), new["block"], new["leads"], new["calls"],
                    new["gap"], tick["overran"]])
    subject = "tune pace %s: %s %s" % (quarter.strftime("%H:%M"), action, reason)
    if a.cloud:
        from zoneinfo import ZoneInfo
        et_day = now.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
        r = subprocess.run(["sh", "/data/workspace/pam_state.sh", et_day, "tune-" + quarter.strftime("%H%M"), subject, "cloud/state/tuning"],
                           cwd=CLONE, capture_output=True, text=True, timeout=120)
        print("TUNE", (r.stdout.strip().splitlines() or ["no output"])[-1][:200], "rc=%d" % r.returncode)
        return 0
    print("TUNE", push_with_retry(subject))
    return 0


if __name__ == "__main__":
    sys.exit(main())
