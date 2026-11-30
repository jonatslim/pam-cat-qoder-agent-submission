#!/usr/bin/env python3
"""Relay a PAM tick into ONE warm, re-used Forward Session (stdlib only; runs on the Mac or in a sandbox).

    pam_relay.py prime  [--tick-file F]   # pre-open: create the warm session, send the TICK PROCEDURE once
    pam_relay.py tick   [--tick-file F]   # every M15: find the warm session, rotate if old/dead, send "TICK"
    pam_relay.py status                   # what the warm session is, no side effects
    pam_relay.py watch-start --symbol US.XXX [--test]   # executor: start/wake the per-trade WATCH session

Why: a Schedule always creates a fresh sandbox (nothing survives a fire). A Session that gets a second
`user.message` after going idle keeps its disk — measured 2026-11-20, same host + marker file across an
immediate second message and a 16 min idle gap (a measured session), 0.28-0.51 credits per extra message.
So the Schedule fires a tiny relay run; the relay wakes the warm lead session, which keeps its clone,
candidates.csv and decision shard. A fresh session (clone + setup) is made only on `prime` or on rotation.

State = the Session list itself (title prefix `pam-warm `), so the relay needs no repo clone and no push.
  * age >= --preheat-s (default 25 min)      -> PRE-WARM: this tick still goes to the current session, and a
                                               replacement is created in the same call, told to clone + set up and
                                               reply READY (no trading). The NEXT tick goes to the replacement, so
                                               it never pays clone/setup. The old session is simply left idle.
  * any warm session running                -> SKIPPED_BUSY (a tick, or a replacement still setting up), unless it
                                               has been busy > --stuck-s (default 25 min): then rotate inline
  * age >= --max-age-s (default 45 min)        -> too old to use; if no pre-warmed replacement exists, rotate inline
                                               (new session, TICK PROCEDURE + this tick) - the fallback path only
  * no warm session / terminated / errored  -> create one inline
Output ends with one machine line: RELAY <ACTION> <session_id> ...  where ACTION is
SENT | PREWARMED | ROTATED | PRIMED | ALREADY_WARM | SKIPPED_BUSY | SKIPPED_CLOSED | FAILED.
Fire-and-forget: the relay does NOT wait for the tick to finish (the lead pushes its own results).
Env: QCA_PAT (else ~/.qoder/qca_pat), PAM_RELAY_TEMPLATE (default pam-lead id), PAM_RELAY_PREFIX.
"""
import argparse, datetime, json, os, sys, time, urllib.request, urllib.error

BASE = "https://api.qoder.com/api/v1/forward"
IDENTITY = "<QCA_IDENTITY_ID>"
LEAD = "<QCA_TEMPLATE_ID>"
EXECUTOR = "<QCA_TEMPLATE_ID>"      # the watcher runs the pam-3-executor Template in WATCH mode
WATCH_PREFIX = "pam-watch "
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TICK_FILE = os.path.join(HERE, "..", "templates", "tick_prompt.txt")
LIVE = {"running", "queued", "starting", "pending", "active"}
DEAD = {"terminated", "failed", "error", "errored", "stopped", "closed", "archived", "deleted", "cancelled"}


def pat():
    v = os.environ.get("QCA_PAT")
    if v:
        return v.strip()
    with open(os.path.expanduser("~/.qoder/qca_pat")) as fh:
        for line in fh:
            if line.startswith("QCA_PAT="):
                return line.split("=", 1)[1].strip()
    raise SystemExit("no QCA_PAT in env or ~/.qoder/qca_pat")


def call(method, path, payload=None):
    """curl, not urllib: the Mac's Python rejects the TLS chain that curl accepts, and the sandbox has curl.
    The bearer header goes over stdin (-H @-) so the PAT never appears in argv."""
    import subprocess
    cmd = ["curl", "-sS", "-m", "60", "-X", method, "-H", "@-", "-H", "Content-Type: application/json",
           "-w", "\nHTTP=%{http_code}", BASE + path]
    if payload is not None:
        cmd += ["--data-binary", json.dumps(payload)]
    out = subprocess.run(cmd, input="Authorization: Bearer " + pat() + "\n", capture_output=True, text=True).stdout
    body, _, code = out.rpartition("HTTP=")
    try:
        return int(code.strip()), json.loads(body.strip() or "{}")
    except ValueError:
        return 0, {"error": out[:300]}


def parse_ts(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))


def warm_sessions(prefix):
    st, body = call("GET", "/sessions?limit=50")
    if st != 200:
        raise RuntimeError("list sessions HTTP %s %s" % (st, body))
    rows = [s for s in body.get("data") or [] if (s.get("title") or "").startswith(prefix)]
    rows.sort(key=lambda s: s.get("created_at") or "", reverse=True)
    return rows


def last_activity(row):
    """When did this session last DO anything. 2026-11-20 live: a Session's (and a thread's) `updated_at` is frozen
    at creation, and a child thread's events (the executor) are not in the session's own event stream, so the old
    `updated_at` test called every running session older than --stuck-s "stuck" and rotated a second lead session
    in while the executor was still working (two writers on one book). Latest event of the session, plus the latest
    event of every thread that is still live; the creation time is the floor."""
    best = parse_ts(row.get("updated_at") or row["created_at"])
    def newest(path):
        st, body = call("GET", path)
        data = body.get("data") or [] if st == 200 else []
        return parse_ts(data[0]["processed_at"]) if data and data[0].get("processed_at") else None
    try:
        sid = row["id"]
        cands = [newest("/sessions/%s/events?limit=1&order=desc" % sid)]
        st, body = call("GET", "/sessions/%s/threads" % sid)
        for t in (body.get("data") or []) if st == 200 else []:
            if (t.get("status") or "").lower() in LIVE:
                cands.append(newest("/sessions/%s/threads/%s/events?limit=1&order=desc" % (sid, t["id"])))
        best = max([best] + [c for c in cands if c])
    except Exception:
        pass            # an unreadable stream must not turn into "stuck": the caller's age test still applies
    return best


def wsay(action, sid="-", note=""):
    """Watcher lines start with WATCH, never RELAY: the relay's one reply line is the RELAY line."""
    print("%s %s %s" % (action, sid, note))
    return 0 if "FAILED" not in action else 1


def say(action, sid="-", note=""):
    print("RELAY %s %s %s" % (action, sid, note))
    return 0 if action != "FAILED" else 1


def message(sid, text):
    return call("POST", "/sessions/%s/events" % sid,
                {"events": [{"type": "user.message", "content": [{"type": "text", "text": text}]}]})


def create(template, prefix):
    title = "%s%s" % (prefix, datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%SZ"))
    st, body = call("POST", "/sessions", {"identity_id": IDENTITY, "template_id": template, "title": title})
    if st != 200:
        raise RuntimeError("create session HTTP %s %s" % (st, body))
    return body["id"]


def main_relay_ok(now, within_s):
    """True when the scheduled relay run of this quarter-hour (a `pam-2-relay-tick` session created in the last
    `within_s` seconds) answered with a RELAY line that is not FAILED. 2026-11-20 15:45 ET that run replied "RELAY
    FAILED no-output" to a message that carried its command, and the whole tick was skipped."""
    st, body = call("GET", "/sessions?limit=12")
    if st != 200:
        return False
    for row in body.get("data", []):
        if not (row.get("title") or "").startswith("pam-2-relay-tick"):
            continue
        if (now - parse_ts(row["created_at"])).total_seconds() > within_s:
            continue
        st2, ev = call("GET", "/sessions/%s/events?limit=30&order=asc" % row["id"])
        for e in (ev.get("data", []) if st2 == 200 else []):
            if e.get("type") == "agent.message":
                text = "".join(c.get("text", "") for c in e.get("content", []) if isinstance(c, dict)).strip()
                if text.startswith("RELAY ") and not text.startswith("RELAY FAILED"):
                    return True
    return False


def tick_text(tick_file, n_note):
    return ("TICK. Run ONE M15 tick now, following the TICK PROCEDURE from your first message. This is a re-used "
            "session: /data and the clone from earlier ticks are still here, so `sh /data/workspace/pam_state.sh "
            "--fetch-only` (fetch, not a fresh clone) and keep any on-disk files that are still valid. Children "
            "from earlier ticks are finished. Push at the end of the tick as the procedure says. %s" % n_note)


def last_events_text(sid, n=12):
    st, ev = call("GET", "/sessions/%s/events?limit=%d&order=desc" % (sid, n))
    return json.dumps(ev) if st == 200 else ""


def watch_text(symbol, test=False, resume=False):
    head = ("WATCH-RESUME %s. You were idle without saying watch=DONE. Continue your WATCH loop now." % symbol
            if resume else
            "WATCH %s. You are the per-trade watcher session for this one position. Follow WATCH mode in your "
            "Template exactly: keep the position protected until it is closed (stop, target, flatten deadline or "
            "halt), sleep outside market hours, and end with the single line `watch=DONE <reason>` only when the "
            "book is proven flat. The protection record is cloud/state/protection/%s.json in the clone."
            % (symbol, symbol.replace(".", "_")))
    if test:
        head += (" TEST RUN: the book is expected flat. Place, cancel, modify and close NOTHING. Do one cycle "
                 "(positions + history read), then answer `watch=DONE test-flat` and end.")
    return head


def watch_start(symbol, test=False):
    """Idempotent: one live watcher per symbol. ALREADY (running) | WOKE (idle, not DONE) | STARTED."""
    prefix = WATCH_PREFIX + symbol + " "
    rows = warm_sessions(prefix)
    now = datetime.datetime.now(datetime.timezone.utc)
    for r in rows:
        state = (r.get("status") or "").lower()
        if state in DEAD:
            continue
        if state in LIVE:
            return wsay("WATCH ALREADY", r["id"], "status=%s" % state)
        if "watch=DONE" in last_events_text(r["id"]):
            continue
        st, b = message(r["id"], watch_text(symbol, test, resume=True))
        return wsay("WATCH WOKE" if st == 200 else "WATCH FAILED", r["id"], "HTTP %s" % st)
    sid = create(EXECUTOR, prefix)
    st, b = message(sid, watch_text(symbol, test))
    return wsay("WATCH STARTED" if st == 200 else "WATCH FAILED", sid, "first message HTTP %s" % st)


RECON_PREFIX = "pam-recon "


def recon_start(reason):
    """RECONCILE in its OWN session on the executor Template, fire and forget. 2026-11-20 11:25 ET: the lead dispatched
    RECONCILE as a CHILD THREAD of its own session, the session stayed `running` for ~7 min after the tick, the relay
    answered SKIPPED_BUSY, and the reconcile also raced the DELL watcher into a double close. A separate session is not
    part of the warm lead, so it never holds a tick back (the relay only counts `pam-warm ` sessions)."""
    sid = create(EXECUTOR, RECON_PREFIX)
    text = ("RECONCILE. Reason from the lead: %s. You are the tick-end audit, in your own session; follow RECONCILE mode in "
            "your Template exactly. A symbol whose pam-watch session is alive (`python3 /data/workspace/pam_relay.py "
            "watch-start --symbol <US.XXX>` prints WATCH ALREADY) is OWNED by that watcher: never close it for a stop "
            "breach and never re-arm its target; only a halt, flatten_required, an N50 close-all directive, a flatten "
            "deadline or a DEAD watcher lets you act on a position. Place no entry. End with one line `recon=DONE <result>`."
            % (reason or "unspecified"))
    st, b = message(sid, text)
    return wsay("RECON STARTED" if st == 200 else "RECON FAILED", sid, "first message HTTP %s" % st)


def open_protection(symbol, directory="/data/clone/cloud/state/protection"):
    """True when the canonical protection record for `symbol` (US.XXX) is still open with shares behind it."""
    try:
        with open(os.path.join(directory, symbol.replace(".", "_") + ".json"), encoding="utf-8") as handle:
            record = json.load(handle)
    except (OSError, ValueError):
        return False
    try:
        return record.get("status") == "open" and float(record.get("open_qty") or 0) != 0
    except (TypeError, ValueError):
        return False


def stale_done(row, symbol, now=None, directory="/data/clone/cloud/state/protection"):
    """2026-11-28: a watcher that ended `watch=DONE` on an EARLIER ET date while its position is still carried is not done.
    Wed 2026-11-25 the three overnight CAT positions had no watcher all session: each had written
    "session close 1600 ET protected, carried overnight" and `watch=DONE`, this guard skipped it, and the minute monitor
    that normally restarts watchers was paused. Restart it when the DONE belongs to a previous session date and the
    protection record is still open."""
    try:
        from zoneinfo import ZoneInfo
        now = now or datetime.datetime.now(datetime.timezone.utc)
        tz = ZoneInfo("America/New_York")
        started = parse_ts(row["created_at"]).astimezone(tz).date()
    except Exception:
        return False
    return started < now.astimezone(tz).date() and open_protection(symbol, directory)


def watch_guard():
    """Best-effort, every tick: a watcher that went idle without watch=DONE is woken; a dead one is recreated
    (its first cycle reads the book and ends with watch=DONE if there is nothing to protect). Never raises."""
    try:
        seen = set()
        for r in warm_sessions(WATCH_PREFIX):
            parts = (r.get("title") or "").split()
            sym = parts[1] if len(parts) > 1 else ""
            if not sym or sym in seen:
                continue
            seen.add(sym)                                       # newest session per symbol only
            state = (r.get("status") or "").lower()
            if state in LIVE:
                continue
            if "watch=DONE" in last_events_text(r["id"]) and not stale_done(r, sym):
                continue
            watch_start(sym)
    except Exception as e:
        print("WATCHGUARD error %r" % (e,)[:200])


def maybe_tune():
    """Auto-tune the scan pacing from the previous tick before the leads are woken (Florence 2026-11-23: the template side
    does it, never the Mac). Fetch the clone, run tune_pace.py in cloud mode, push cloud/state/tuning. Never blocks the tick:
    any failure or a timeout is reported on a TUNE line (not RELAY) and the tick goes on with the values already pushed."""
    import subprocess
    try:
        f = subprocess.run(["sh", "/data/workspace/pam_state.sh", "--fetch-only"], capture_output=True, text=True, timeout=90)
        if "FETCHED" not in f.stdout and "ALIGNED" not in f.stdout:
            print("TUNE SKIP fetch failed: %s" % (f.stdout.strip().splitlines() or ["no output"])[-1][:160])
            return
        t = subprocess.run([sys.executable, "/data/workspace/tune_pace.py", "--cloud", "--prev"], capture_output=True, text=True,
                           timeout=150, cwd="/data/clone")
        lines = [x for x in t.stdout.splitlines() if x.startswith("TUNE")]
        print((lines[0] if lines else "TUNE no-output rc=%d %s" % (t.returncode, t.stderr.strip()[-160:]))[:300])
        for x in lines[1:]:
            print(x[:200])
    except Exception as e:
        print("TUNE FAILED %r" % (e,))


def chain_guard(half, chain):
    """Serial chain stop rules (2026-11-23), read from the lead's own fresh clone: past `active_leads` the chain ends, and a
    lead that would start later than `chain_start_deadline_s` after the bar close is not woken (it would run into the
    next tick). Returns None to go on, else the reason. No clone or no param = no guard, the old behaviour."""
    path = "/data/clone/cloud/state/inputs/pam_params.csv"
    if not chain or half not in chain or chain.index(half) == 0 or not os.path.exists(path):
        return None
    vals = {}
    try:
        for line in open(path):
            k, _, rest = line.partition(",")
            if k in ("active_leads", "chain_start_deadline_s"):
                vals[k] = float(rest.split(",", 1)[0])
    except Exception:
        return None
    try:   # the auto-tuner's value wins (pam_state.sh forbids pushing cloud/state/inputs, so it writes cloud/state/tuning)
        vals["active_leads"] = float(json.load(open("/data/clone/cloud/state/tuning/active.json"))["active_leads"])
    except Exception:
        pass
    if "active_leads" in vals and chain.index(half) >= int(vals["active_leads"]):
        return "chain ends: active_leads=%d" % int(vals["active_leads"])
    if "chain_start_deadline_s" in vals:
        now = datetime.datetime.now(datetime.timezone.utc)
        late = (now.minute % 15) * 60 + now.second
        if late > vals["chain_start_deadline_s"]:
            return "too late: %ds after the bar close, deadline %ds" % (late, vals["chain_start_deadline_s"])
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["prime", "tick", "status", "watch-start", "recon-start"])
    ap.add_argument("--tick-file", default=DEFAULT_TICK_FILE)
    ap.add_argument("--max-age-s", type=int, default=45 * 60)   # 2026-11-22: was 3 h; 7 of 10 sessions compacted mid-tick on efficient
    ap.add_argument("--symbol")
    ap.add_argument("--reason", default="")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--preheat-s", type=int, default=25 * 60)   # 2026-11-22: was 2h30; replacement ready before the old one ages out
    ap.add_argument("--stuck-s", type=int, default=25 * 60)
    ap.add_argument("--any-time", action="store_true", help="skip the 09:30-16:00 ET guard (tests)")
    ap.add_argument("--template", default=os.environ.get("PAM_RELAY_TEMPLATE", LEAD))
    ap.add_argument("--prefix", default=os.environ.get("PAM_RELAY_PREFIX", "pam-warm "))
    ap.add_argument("--only-if-missed", action="store_true", help="backup tick: send nothing when this half already received a TICK in the last --missed-s seconds (a relay run that misfired is covered by a second schedule 2 minutes later)")
    ap.add_argument("--missed-s", type=int, default=600)
    ap.add_argument("--dry-run", action="store_true", help="tick only: print what would happen, send and create nothing")
    ap.add_argument("--half", help="two-lead mode: A, B, or AB (runs both, one after the other). Each half has its "
                                   "own warm session and scans its own half of the frozen slice")
    ap.add_argument("--tune", action="store_true", help="first lead of the chain: run the auto-tuner on the previous tick before waking it")
    ap.add_argument("--stagger-s", type=int, default=75, help="seconds between waking the halves of --half AB (tick only)")
    ap.add_argument("--chain", default="", help="serial mode (Florence 2026-11-23), e.g. ABC: the relay wakes only the first letter; each lead "
                                                "wakes the next one itself right after its lp_verify finished")
    a = ap.parse_args()
    if a.half and len(a.half) > 1:
        import subprocess
        rc = 0
        for i, h in enumerate(a.half):
            if i and a.cmd == "tick" and a.stagger_s > 0:
                time.sleep(a.stagger_s)   # 2026-11-23: A and B woken in the same second sent ~120 klines at once and B lost its first turn
            rc |= subprocess.call([sys.executable, os.path.abspath(__file__)] + [x for x in sys.argv[1:]
                                   if x not in (a.half, "--half")] + ["--half", h])
        return rc
    if a.half and len(a.half) == 1 and a.prefix == "pam-warm ":
        a.prefix = "pam-warm %s " % a.half
    half_note = ("HALF=%s: you are lead %s of the parallel leads (A, B, C...). Your names are the block of the frozen "
                 "slice that `scan_slice.py --half %s --print-names` prints; follow the HALF section of your "
                 "instructions (label suffix %s). " % (a.half, a.half, a.half, a.half)) if a.half else ""
    if a.half and a.chain and a.half in a.chain[:-1]:
        nxt = a.chain[a.chain.index(a.half) + 1]
        half_note += ("SERIAL CHAIN %s: lead %s must not start before lead %s's scan is verified. On EVERY TICK, the INSTANT your "
                      "`lp_verify.py` call has returned (or, when the scan found 0 candidates so there is nothing to verify, the instant "
                      "`scan_slice.py` has returned) - BEFORE the heartbeat, the tick shard, the gate or anything else - run exactly ONE "
                      "Bash call: `python3 /data/workspace/pam_relay.py tick --half %s --chain %s --tick-file "
                      "/data/workspace/tick_prompt.txt`, once per tick, never retried; whatever it prints (SENT, CHAIN_END, SKIPPED_BUSY, "
                      "FAILED) is its answer: note it in your shard and carry on with your own heartbeat, gate and push. It only wakes "
                      "lead %s. " % (a.chain, nxt, a.half, nxt, a.chain, nxt))
    if a.cmd == "tick" and a.half and a.chain:
        why = chain_guard(a.half, a.chain)
        if why:
            return say("CHAIN_END", "-", why)
    now = datetime.datetime.now(datetime.timezone.utc)
    try:
        if a.cmd == "recon-start":
            return recon_start(a.reason)
        if a.cmd == "watch-start":
            if not a.symbol:
                return wsay("WATCH FAILED", "-", "--symbol required")
            return watch_start(a.symbol, a.test)
        rows = warm_sessions(a.prefix)
        cur = rows[0] if rows else None
        age = (now - parse_ts(cur["created_at"])).total_seconds() if cur else None
        state = (cur.get("status") or "").lower() if cur else ""
        if a.cmd == "status":
            return say("STATUS", cur["id"] if cur else "-", "status=%s age_s=%s" % (state, int(age) if age is not None else "-"))
        procedure = open(a.tick_file).read()
        if a.cmd == "prime":
            if cur is not None and state not in DEAD and age < a.max_age_s:
                return say("ALREADY_WARM", cur["id"], "status=%s age_m=%d" % (state, age // 60))
            sid = create(a.template, a.prefix)
            st, b = message(sid, half_note + "TICK PROCEDURE (you will receive many short 'TICK' messages; each means run this "
                            "procedure once). Set up now: fetch the clone, read what the procedure says to read, "
                            "then reply READY and do NOT trade, scan, gate or place anything yet.\n\n" + procedure)
            return say("PRIMED" if st == 200 else "FAILED", sid, "first message HTTP %s" % st)
        # tick
        if a.only_if_missed and main_relay_ok(now, a.missed_s):
            return say("NOT_MISSED", cur["id"] if cur else "-", "the scheduled relay run answered with a RELAY line")
        from zoneinfo import ZoneInfo
        et = now.astimezone(ZoneInfo("America/New_York"))
        if not a.any_time and not (570 <= et.hour * 60 + et.minute < 960):   # 09:30 <= ET < 16:00
            return say("SKIPPED_CLOSED", cur["id"] if cur else "-", "ET %s outside 09:30-16:00" % et.strftime("%H:%M"))
        if a.tune and not a.only_if_missed and not a.dry_run:
            maybe_tune()
        if a.prefix in ("pam-warm ", "pam-warm A "):
            watch_guard()
        def age_of(r):
            return (now - parse_ts(r["created_at"])).total_seconds()
        def st_of(r):
            return (r.get("status") or "").lower()
        alive = [r for r in rows if st_of(r) not in DEAD and age_of(r) < a.max_age_s]   # newest first
        busy = [r for r in alive if st_of(r) in LIVE]
        need_new = None
        if busy:
            r = busy[0]
            last = last_activity(r)
            if age_of(r) > a.stuck_s and "queued" not in st_of(r) and (now - last).total_seconds() > a.stuck_s:
                need_new = "busy and no update for >%dm" % (a.stuck_s // 60)
            else:
                return say("SKIPPED_BUSY", r["id"], "status=%s age_m=%d" % (st_of(r), age_of(r) // 60))
        elif not alive:
            need_new = "no usable warm session" if not rows else "newest %s status=%s age_m=%d" % (
                rows[0]["id"], st_of(rows[0]), age_of(rows[0]) // 60)
        if need_new and a.dry_run:
            return say("DRY_RUN", "-", "would rotate: %s" % need_new)
        if need_new:
            sid = create(a.template, a.prefix)
            st, b = message(sid, half_note + "TICK PROCEDURE (many short 'TICK' messages will follow; each means run this "
                            "procedure once). This is a fresh session: do the full clone + setup, then run the first "
                            "tick now.\n\n" + procedure)
            return say("ROTATED" if st == 200 else "FAILED", sid, "%s; first message HTTP %s" % (need_new, st))
        cur = alive[0]                                   # newest alive and idle
        if a.dry_run:
            return say("DRY_RUN", cur["id"], "would send TICK; age_m=%d" % (age_of(cur) // 60))
        st, b = message(cur["id"], tick_text(a.tick_file, half_note))
        note = "HTTP %s age_m=%d" % (st, age_of(cur) // 60)
        # pre-warm the replacement now, in the idle gap, so the next tick lands on a ready session
        if st == 200 and age_of(cur) >= a.preheat_s and (not rows or age_of(rows[0]) > 20 * 60 or rows[0] is cur):
            nid = create(a.template, a.prefix)
            st2, b2 = message(nid, half_note + "TICK PROCEDURE (you will receive many short 'TICK' messages; each means run this "
                              "procedure once). Set up now: fetch the clone, read what the procedure says to read, "
                              "then reply READY and do NOT trade, place, push or touch anything.\n\n" + procedure)
            return say("PREWARMED" if st2 == 200 else "SENT", cur["id"],
                       note + "; replacement %s setup message HTTP %s" % (nid, st2))
        return say("SENT" if st == 200 else "FAILED", cur["id"], note)
    except Exception as e:
        return say("FAILED", "-", repr(e)[:300])


if __name__ == "__main__":
    sys.exit(main())
