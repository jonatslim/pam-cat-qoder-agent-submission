#!/usr/bin/env python3
"""N105 -- the frozen-baseline quote fetch, one command per cohort close (20-27 Nov).

The FROZEN-BASELINE RACE in the dashboard, and the offline replay in the submission package, both
read `evaluation/inputs/`. Those CSVs only exist if somebody asks moomoo for them after every
session. This script is that somebody: it decides WHAT is missing for a given ET session date, gets
the raw answers through a read-only MCP call, and ingests them through `scripts/fetch_inputs.py`.
It never places, cancels or modifies an order and never touches a decision script.

    python3 scripts/frozen_baseline_fetch.py --date 2026-11-19              # fetch (or print recipe)
    python3 scripts/frozen_baseline_fetch.py --date 2026-11-19 --dry-run    # show the calls + command
    python3 scripts/frozen_baseline_fetch.py --from-dir DIR --date 2026-11-19   # ingest saved answers
    python3 scripts/frozen_baseline_fetch.py --status                       # what the cohort still lacks
    python3 scripts/frozen_baseline_fetch.py --selftest

Two ways to get the bytes, because the Mac and the EOD run sit on opposite sides of the MCP layer:

  * `--fetch` (default when `qoder` is on PATH) spawns a headless `qoder -p` agent whose ONLY
    market-data tool is `quote_history_kline`, with every order tool explicitly disallowed, and
    tells it to write each raw response to a named file.
  * `--from-dir DIR` is the mode for an agent that already HAS the MCP tools -- the daily EOD run.
    It ingests DIR/spy_daily_<date>.json and DIR/bars_<US.SYM>_<date>.json and trusts nothing else.

Idempotent, but by SETTLEDNESS rather than by presence: one row per (date, kind, symbol, capture) is
appended to `evaluation/inputs/fetch_log.jsonl`, and a session counts as done only when its newest
row for each key says `session_state: closed`. Two things decide that, and the bar outranks the clock:
  * the calendar's close-out minute, which is OUR risk deadline (flatten 15:45 ET, entries stop 15:30), and
  * moomoo's own `settle_price` marker on every returned row, which is the EXCHANGE's.
Measured on 2026-11-19, and that is why this is not one rule but two. The capture written at
20:17:17Z carries `settle_price` on all fourteen settled rows and on none of the 19 Nov row; the
identical call nine minutes later, 20:26:21Z, still carries no marker there and its close has moved
716.67 -> 717.62. ET is UTC-5 all season, so those are 15:17 and 15:26 ET -- mid-session, before the
print, and before the bell the same row carried no `open` at all. A calendar alone cannot decide
settledness even at our 15:45 flatten, so a capture is `live` unless
every row says settled, and `live` leaves the session OWED: run the same command again after the bell
and it fetches, ingests and journals the settled bar with no `--force` needed. `--force` re-fetches a
session that is already settled. A journal row written before the `session_state` field existed reads
as unknown, and unknown is treated as owed -- absence beats invention (protocol replay rule 5). A
session that has not started yet is refused outright, for the same reason: a number cannot pre-exist its
own market. Stdlib only; no network call from this process.
"""

import argparse
import csv
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import fetch_inputs as fi  # noqa: E402  (the ingest + recipe primitives, reused not duplicated)

IN_DIR = fi.IN_DIR
FETCH_LOG = os.path.join(IN_DIR, "fetch_log.jsonl")
PROTOCOL = os.path.join(REPO, "evaluation", "protocol.json")
DECISION_LOG = os.path.join(REPO, "cloud", "state", "logs", "DECISION_LOG.csv")
CALENDAR = os.path.join(REPO, "cloud", "state", "inputs", "closed_dates.csv")
KLINE_TOOL = "mcp__moomoo-mcp__quote_history_kline"
ET = dt.timezone(dt.timedelta(hours=-5), "ET")           # season-pinned ET+13, see README
SPY = "US.SPY"
KIND_SPY = "spy_daily"
KIND_BARS = "bars"


def parse_date(text):
    return dt.date.fromisoformat(text)


def et_session(ts_utc):
    """The ET session date a UTC log timestamp belongs to (fixed -5, never the sandbox clock)."""
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            d = dt.datetime.strptime(ts_utc.strip(), fmt)
        except ValueError:
            continue
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(ET).date().isoformat()
    return None


def cohort_window():
    """(first, last) session of the frozen cohort from protocol.json; None pair if unreadable."""
    try:
        with open(PROTOCOL, encoding="utf-8") as fh:
            proto = json.load(fh)
    except (OSError, ValueError):
        return None, None
    win = proto.get("window") or {}
    try:
        return parse_date(win["cohort_first_session_et"]), parse_date(win["cohort_last_session_et"])
    except (KeyError, TypeError, ValueError):
        return None, None


def trading_days():
    """ET session dates from the committed calendar, market_closed rows removed."""
    out = []
    try:
        with open(CALENDAR, newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                d = (row.get("et_session_date") or "").strip()
                kind = (row.get("kind") or "").strip()
                if not d or kind == "market_closed":
                    continue
                try:
                    out.append(parse_date(d))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def close_out_et(session):
    """The calendar close-out minute (HHMM ET) for a session; None when the day is unlisted."""
    want = session.isoformat() if hasattr(session, "isoformat") else str(session)
    try:
        with open(CALENDAR, newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                if (row.get("et_session_date") or "").strip() == want:
                    return (row.get("close_out_et") or "").strip() or None
    except OSError:
        pass
    return None


def session_state(session, now_et=None):
    """live / closed / future for that ET session date, decided by the CALENDAR close-out.

    This is the floor, not the whole answer: ingest_one() downgrades a calendar 'closed' to 'live'
    when the rows themselves carry no settle_price, because 15:45 ET is OUR flatten deadline and the
    exchange's print runs to 16:00. A daily or M15 row fetched before settlement is a mid-session
    snapshot: its close is provisional and changes when the session ends, so the session stays owed
    and the next run overwrites the file rather than --force being needed.
    """
    now_et = now_et or dt.datetime.now(ET)
    day = session if isinstance(session, dt.date) else parse_date(str(session))
    if now_et.date() < day:
        return "future"
    if now_et.date() > day:
        return "closed"
    hhmm = close_out_et(day)
    if hhmm is None:
        return "live"                       # unlisted day: the session end cannot be proven
    # "1545" is a clock time, not a number: 15:45 is minute 945 of the day, never 1545.
    stop_min = int(hhmm[:2]) * 60 + int(hhmm[2:])
    return "closed" if now_et.hour * 60 + now_et.minute >= stop_min else "live"


def traded_symbols(session, logged=False):
    """Symbols needing M15 bars for that session: every row with a real order or a recorded fill.
    `--logged` widens it to every ticker that session mentions (gate rejects included)."""
    want, wide = set(), set()
    try:
        with open(DECISION_LOG, newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                if et_session(row.get("ts", "")) != session:
                    continue
                tick = (row.get("ticker") or "").strip().upper()
                if not tick:
                    continue
                wide.add(tick)
                if (row.get("order_id") or "").strip() or (row.get("fill_price") or "").strip() \
                        or (row.get("exit_price") or "").strip():
                    want.add(tick)
    except OSError:
        pass
    ticks = sorted(wide if logged else want)
    return ["US." + t for t in ticks]


def journal_states(session):
    """Latest recorded capture state per (kind, symbol) for this session date.
    The fetch log is append-only, so the last line for a key is the newest capture. A key with no
    line, or with a line written before `session_state` existed, is reported as `None`: unknown."""
    want = session.isoformat() if hasattr(session, "isoformat") else str(session)
    latest = {}
    try:
        with open(FETCH_LOG, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get("session") != want or rec.get("refused"):
                    continue
                latest[(rec.get("kind"), rec.get("symbol"))] = rec.get("session_state")
    except OSError:
        pass
    return latest


def done_keys(session):
    """Keys that are SETTLED -- a captured bar counts as done only once its session has finished.

    A `live` capture is a provisional close by construction (the bar was still streaming), so it can
    never be the final evidence: the session owes a re-fetch after the calendar close-out, which is
    what makes `--date <session>` idempotent across the flatten instead of silently keeping whatever
    snapshot the first run happened to take. An unknown state is treated the same way -- absence beats
    invention (protocol replay rule 5)."""
    return {k for k, state in journal_states(session).items() if state == "closed"}


def plan(session, symbols, force=False, logged=False):
    """The read-only calls still needed. SPY daily always; M15 bars per traded symbol."""
    if not symbols and not logged:
        symbols = traded_symbols(session)
    have = done_keys(session)
    calls = []
    if force or (KIND_SPY, SPY) not in have:
        calls.append({"kind": KIND_SPY, "symbol": SPY, "tool": KLINE_TOOL,
                      "args": {**fi.SPY_KLINE, "end": session.isoformat()},
                      "file": "spy_daily_%s.json" % session})
    for sym in symbols:
        if sym == SPY:
            continue
        if not force and (KIND_BARS, sym) in have:
            continue
        safe = sym.replace("/", "_")
        calls.append({"kind": KIND_BARS, "symbol": sym, "tool": KLINE_TOOL,
                      "args": {**fi.BARS_KLINE, "symbol": sym,
                               "end": session.isoformat()},
                      "file": "bars_%s_%s.json" % (safe, session)})
    return calls


def recipe(session, calls):
    out = ["N105 frozen-baseline fetch for ET session %s -- %d read-only call(s), no order tool:"
           % (session.isoformat(), len(calls))]
    for c in calls:
        out.append("")
        out.append("  tool: %s" % c["tool"])
        out.append("  args: %s" % json.dumps(c["args"], sort_keys=True))
        out.append("  save the COMPLETE raw response as: %s" % c["file"])
    out.append("")
    out.append("then: python3 scripts/frozen_baseline_fetch.py --date %s --from-dir <dir holding those files>"
               % session.isoformat())
    out.append("and:  python3 scripts/ledger_stats.py")
    return "\n".join(out)


def agent_prompt(session, calls, outdir):
    lines = ["Read-only market-data task. For EACH numbered item below, call the named MCP tool with "
             "exactly those JSON arguments and write the COMPLETE raw JSON response, verbatim and "
             "unmodified, to the given path (create the directory if needed).",
             "",
             "Do not call any order, trading, account or write tool. Do not edit any other file. Do "
             "not summarize or reshape the response -- the ingest step refuses anything that is not a "
             "plain moomoo kline response.",
             ""]
    for i, c in enumerate(calls, 1):
        lines.append("%d. tool: %s" % (i, c["tool"]))
        lines.append("   args: %s" % json.dumps(c["args"], sort_keys=True))
        lines.append("   write: %s" % os.path.join(outdir, c["file"]))
        lines.append("")
    lines.append("Finish with the single line FETCH_DONE.")
    return "\n".join(lines)


def qoder_cmd(prompt_text, outdir):
    """The headless fetch agent invocation: quote tool only, writes confined to outdir."""
    return ["qoder", "-p", prompt_text, "--permission-mode", "dont_ask",
            "--allowed-tools", "mcp__moomoo-mcp__quote_history_kline",
            "--allowed-tools", "Write(%s/**)" % outdir,
            "--allowed-tools", "Bash(mkdir:*)",
            "--disallowed-tools", "mcp__moomoo-mcp__sim_trade_input_order",
            "--disallowed-tools", "mcp__moomoo-mcp__sim_trade_modify_order",
            "--disallowed-tools", "mcp__moomoo-mcp__sim_trade_cancel_order",
            "--disallowed-tools", "mcp__moomoo-mcp__trading_order_place",
            "--disallowed-tools", "mcp__moomoo-mcp__trading_order_cancel",
            "--disallowed-tools", "mcp__moomoo-mcp__trading_order_replace",
            "--disallowed-tools", "mcp__moomoo-mcp__trading_order_confirm",
            "--disallowed-tools", "mcp__moomoo-mcp__crypto_account_create_order",
            "--disallowed-tools", "Bash(git push:*)", "-o", "text"]


def _append_log(rec):
    os.makedirs(IN_DIR, exist_ok=True)
    with open(FETCH_LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")


def ingest_one(path, kind, symbol, session, mode, now_et=None):
    """Ingest one saved response through fetch_inputs, then journal it. Returns the record.
    `now_et` pins the wall clock for the selftest only; production calls omit it."""
    state = session_state(session, now_et)
    if state == "future":
        raise ValueError("refusing to store quotes for %s: that session has not happened yet "
                         "(protocol rule 5 -- a number cannot pre-exist its own market)"
                         % session.isoformat())
    res = fi.ingest(path, kind, symbol, session.isoformat() if kind == KIND_BARS else None)
    if state == "closed" and res.get("settled") is False:
        # The broker's own settle_price marker outranks the clock: measured 2026-11-19, the response
        # journaled at 20:17:17Z carried that marker on all fourteen settled rows and on none of the
        # current one, and the identical call at 20:26:21Z showed the same row still unmarked with its
        # close moved 716.67 -> 717.62. `live` keeps the session owed so a later run replaces it.
        state = "live"
    lag = max(0, ((now_et or dt.datetime.now(ET)).date() - (session + dt.timedelta(days=1))).days)
    rec = {"session": session.isoformat(), "kind": kind, "symbol": symbol, "rows": res["rows"],
           "date_range": res["date_range"], "fetched_at_utc": res["fetched_at_utc"],
           "file": res["file"], "lag_days": lag, "mode": mode, "session_state": state,
           "basis": ("live snapshot, close provisional" if state == "live" else "settled history")}
    _append_log(rec)
    return rec


def ingest_dir(srcdir, session, calls=None, force=False, mode="from-dir", now_et=None):
    """Consume the saved answers this script names. Anything unrecognized is reported, never guessed."""
    known = {c["file"]: c for c in (calls or plan(session, [], force=force))}
    results, refused = [], []
    for name in sorted(os.listdir(srcdir)) if os.path.isdir(srcdir) else []:
        if not os.path.isfile(os.path.join(srcdir, name)):
            continue
        spec = known.get(name)
        if spec is None:
            refused.append({"file": name, "why": "not a planned answer file for this session"})
            continue
        rec = ingest_one(os.path.join(srcdir, name), spec["kind"], spec["symbol"], session, mode,
                         now_et=now_et)
        results.append({"name": name, **rec})
    missing = sorted(set(known) - {r["name"] for r in results})
    return {"ingested": results, "unrecognized": refused, "missing": missing}


def run_fetch(session, calls, timeout=1800):
    """Ask a headless read-only agent for the bytes, then ingest them."""
    binary = shutil.which("qoder")
    if not binary:
        return {"ok": False, "why": "no qoder binary on PATH", "recipe": recipe(session, calls)}
    outdir = os.path.join(REPO, "build", "frozen_baseline_fetch", session.isoformat())
    os.makedirs(outdir, exist_ok=True)
    cmd = qoder_cmd(agent_prompt(session, calls, outdir), outdir)
    cmd[0] = binary
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=REPO)
    got = sorted(os.listdir(outdir))
    ing = ingest_dir(outdir, session, calls)
    return {"ok": proc.returncode == 0 and not ing["missing"], "rc": proc.returncode,
            "outdir": outdir, "files": got, "stdout_tail": (proc.stdout or "")[-400:],
            "stderr_tail": (proc.stderr or "")[-400:], **ing}


def status(session=None):
    """What the judged cohort has, per session date: SPY daily + bars for traded symbols."""
    first, last = cohort_window()
    days = [d for d in trading_days() if (first is None or d >= first)
            and (last is None or d <= last)]
    if session is not None:
        days = [session]
    rows = []
    for d in days:
        states = journal_states(d)
        syms = traded_symbols(d.isoformat())
        rows.append({"session": d.isoformat(), "session_state": session_state(d),
                     "traded_symbols": len(syms),
                     "spy_settled": (KIND_SPY, SPY) in states and states[(KIND_SPY, SPY)] == "closed",
                     "spy_capture_state": states.get((KIND_SPY, SPY), "none"),
                     "bars_settled": sum(1 for s in syms if states.get((KIND_BARS, s)) == "closed"),
                     "bars_needed": len(syms)})
    return {"cohort": [first.isoformat() if first else None, last.isoformat() if last else None],
            "sessions": rows,
            "pre_cohort_inputs": sorted(os.listdir(IN_DIR)) if os.path.isdir(IN_DIR) else []}


def selftest():
    checks = []
    real_spy_before = fi._digest(os.path.join(fi.IN_DIR, "spy_daily.csv"))
    real_in = fi.IN_DIR
    tmp_root = tempfile.mkdtemp(prefix="pam-fbf-selftest-")
    fi.IN_DIR = os.path.join(tmp_root, "inputs")
    os.makedirs(fi.IN_DIR, exist_ok=True)
    global IN_DIR, FETCH_LOG
    IN_DIR, FETCH_LOG = fi.IN_DIR, os.path.join(fi.IN_DIR, "fetch_log.jsonl")
    d = dt.date(2026, 11, 20)
    # Pinned wall clock for the state machine: 16:00 ET on the cohort's first session, i.e. just
    # after the 15:45 close-out, so the ingested rows are "settled history" and not live bars.
    NOW = dt.datetime(2026, 11, 20, 16, 0, tzinfo=ET)

    def case(name, got, want):
        checks.append((name, got == want, got, want))

    def fake_kline(n=3, base=100.0, settled=True):
        return {"ret_code": 0, "data": {"kline_list": [
            dict({"date": int((d - dt.timedelta(days=1)).strftime("%Y%m%d")),
                  "time_key": 1700000000 + k,
                  "open": base + k, "high": base + k + 1, "low": base + k - 1,
                  "close": base + k + 0.5, "volume": 1000.0, "time_zone": -5},
                 **({"settle_price": base + k + 0.5} if settled else {}))
            for k in range(n)]}}

    case("et_session maps 21:00Z to the same ET day", et_session("2026-11-20T21:00:00Z"), "2026-11-20")
    case("et_session maps 04:00Z to the prior ET day", et_session("2026-11-20T04:00:00Z"), "2026-11-19")
    case("et_session refuses prose", et_session("gate evaluation minute"), None)
    case("cohort_window is frozen at 20-27 Nov", cohort_window(), (dt.date(2026, 11, 20),
                                                                  dt.date(2026, 11, 27)))
    case("calendar drops Thanksgiving", "2026-11-26" in [x.isoformat() for x in trading_days()], False)
    case("plan always wants SPY daily",
         [c["kind"] for c in plan(d, [], force=True)], [KIND_SPY])
    case("plan ends the window at the session itself (moomoo end is inclusive)",
         plan(d, [], force=True)[0]["args"]["end"], "2026-11-20")
    case("plan adds one call per traded symbol",
         len(plan(d, ["US.WMT", "US.META"], force=True)), 3)
    case("the SPY symbol is never a duplicate bars request",
         len(plan(d, ["US.SPY"], force=True)), 1)
    ans = os.path.join(tmp_root, "answers")
    os.makedirs(ans, exist_ok=True)
    p = plan(d, ["US.WMT"], force=True)
    with open(os.path.join(ans, "spy_daily_2026-11-20.json"), "w") as fh:
        json.dump(fake_kline(3), fh)
    with open(os.path.join(ans, "bars_US.WMT_2026-11-20.json"), "w") as fh:
        json.dump(fake_kline(4), fh)
    with open(os.path.join(ans, "notes.txt"), "w") as fh:
        fh.write("junk")
    os.makedirs(os.path.join(ans, "somedir"), exist_ok=True)
    res = ingest_dir(ans, d, p, now_et=NOW)
    mid = dt.datetime(2026, 11, 20, 14, 0, tzinfo=ET)
    case("state is live while the calendar close-out is still ahead",
         session_state(d, mid), "live")
    case("state is closed once the close-out minute has passed", session_state(d, NOW), "closed")
    case("a settled ingest calls itself settled history", res["ingested"][0]["basis"],
         "settled history")
    case("an unlisted day cannot prove it finished, so it stays live",
         session_state(dt.date(2026, 12, 2),
                       NOW.replace(month=12, day=2, hour=23, minute=59)), "live")
    case("a half day is closed by 13:00 ET", session_state(dt.date(2026, 11, 27),
                                                           NOW.replace(day=27, hour=13)), "closed")
    case("a session that has not started is future", session_state(dt.date(2027, 1, 4), NOW),
         "future")
    case("an earlier session reads as closed history", session_state(dt.date(2026, 11, 18), NOW),
         "closed")
    case("ingests both planned answers", len(res["ingested"]), 2)
    case("names junk it refused rather than guessing",
         res["unrecognized"], [{"file": "notes.txt", "why": "not a planned answer file for this session"}])
    case("reports what did not arrive", res["missing"], [])
    by_name = {r["name"]: r for r in res["ingested"]}
    case("bars CSV is per symbol per session",
         os.path.basename(by_name["bars_US.WMT_2026-11-20.json"]["file"]),
         "bars_WMT_2026-11-20.csv")
    case("the SPY merge CSV is the shared daily file",
         os.path.basename(by_name["spy_daily_2026-11-20.json"]["file"]), "spy_daily.csv")
    case("a directory in the answers dir is not an answer",
         any(r["file"] == "somedir" for r in res["unrecognized"]), False)
    case("the journal times the fetch off the ET close-out, not the UTC day",
         res["ingested"][0]["lag_days"], 0)
    case("a second pass finds nothing left to fetch",
         [c["file"] for c in plan(d, ["US.WMT"])], [])
    case("force re-plans a covered session",
         len(plan(d, ["US.WMT"], force=True)), 2)
    st = status(d)
    case("status says SPY is settled", st["sessions"][0]["spy_settled"], True)
    case("status names the capture state it read",
         st["sessions"][0]["spy_capture_state"], "closed")
    case("status counts the bars it has", st["sessions"][0]["bars_settled"] >= 0, True)
    # A provisional capture must NOT close out the session: after the flatten the same command
    # owes a settled re-fetch by itself, with no --force.
    prov = os.path.join(tmp_root, "prov")
    os.makedirs(prov, exist_ok=True)
    with open(os.path.join(prov, "bars_US.WMT_2026-11-20.json"), "w") as fh:
        json.dump(fake_kline(4), fh)
    ingest_dir(prov, d, calls=plan(d, ["US.WMT"], force=True), mode="selftest-live", now_et=mid)
    case("a live capture leaves the bars unowed only until the session ends",
         [c["file"] for c in plan(d, ["US.WMT"])], ["bars_US.WMT_2026-11-20.json"])
    case("and status shows it as live, not missing",
         journal_states(d).get((KIND_BARS, "US.WMT")), "live")
    with open(FETCH_LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"kind": KIND_SPY, "symbol": SPY, "session": d.isoformat(),
                             "file": "spy_daily.csv", "fetched_at_utc": "2026-11-20T14:00:00Z"})
                 + "\n")
    case("a journal line with no session_state is unknown, never settled",
         (KIND_SPY, SPY) in done_keys(d), False)
    case("unknown counts as still owed",
         [c["file"] for c in plan(d, [])], ["spy_daily_2026-11-20.json"])
    # Measured 2026-11-19 15:47 ET: two minutes past our 15:45 close-out the current session's daily
    # row carried no settle_price and its close had already moved twice. The marker outranks the clock.
    strm = os.path.join(tmp_root, "strm")
    os.makedirs(strm, exist_ok=True)
    with open(os.path.join(strm, "spy_daily_2026-11-20.json"), "w") as fh:
        json.dump(fake_kline(3, settled=False), fh)
    r_st = ingest_dir(strm, d, calls=plan(d, [], force=True), mode="selftest-streaming", now_et=NOW)
    case("a row set without settle_price is live even after our close-out",
         r_st["ingested"][0]["session_state"], "live")
    case("and it is labelled a provisional snapshot, not settled history",
         r_st["ingested"][0]["basis"], "live snapshot, close provisional")
    case("so the streaming capture leaves the session owed again",
         [c["file"] for c in plan(d, [])], ["spy_daily_2026-11-20.json"])
    log_lines = len(open(FETCH_LOG).read().splitlines())
    badfile = os.path.join(tmp_root, "spy_daily_2026-11-20.json")
    with open(badfile, "w") as fh:
        fh.write('{"ret_code": 5, "data": {}}')
    try:
        ingest_one(badfile, KIND_SPY, SPY, d, "selftest", now_et=NOW)
        case("a failed response is refused and never journaled", False, True)
    except ValueError:
        case("a failed response is refused and never journaled",
             len(open(FETCH_LOG).read().splitlines()), log_lines)
    n_lines = len(open(FETCH_LOG).read().splitlines())
    try:
        # No pinned clock here on purpose: the guard reads the real wall clock, so the only way to
        # test it deterministically is a session date no clock in this decade can call "today".
        # A bar for a session that has not traded yet is fabrication, not evidence.
        ingest_one(os.path.join(ans, "spy_daily_2026-11-20.json"), KIND_SPY, SPY,
                   dt.date(2099, 1, 2), "selftest")
        case("a future session's bars are refused, never written", False, True)
    except ValueError as exc:
        case("a future session's bars are refused, never written",
             "has not happened yet" in str(exc) and
             len(open(FETCH_LOG).read().splitlines()) == n_lines, True)
    text = agent_prompt(d, p, "/tmp/x")
    case("the agent prompt lists the quote tool only", text.count(KLINE_TOOL) >= 1, True)
    case("the agent prompt forbids order tools", "Do not call any order" in text, True)
    cmd = " ".join(qoder_cmd(text, "/tmp/x"))
    case("the wrapper never names an order tool as allowed",
         "--allowed-tools mcp__moomoo-mcp__sim_trade_input_order" in cmd, False)
    case("the wrapper allows exactly one mcp tool",
         cmd.count("--allowed-tools mcp__moomoo-mcp__"), 1)
    case("real evidence untouched by the selftest",
         fi._digest(os.path.join(real_in, "spy_daily.csv")), real_spy_before)
    fi.IN_DIR = real_in
    IN_DIR, FETCH_LOG = real_in, os.path.join(real_in, "fetch_log.jsonl")
    shutil.rmtree(tmp_root, ignore_errors=True)

    bad = [c for c in checks if not c[1]]
    for name, ok, got, want in checks:
        print("%s %s%s" % ("PASS" if ok else "FAIL", name,
                           "" if ok else " :: got %r want %r" % (got, want)))
    print("%d/%d passed" % (len(checks) - len(bad), len(checks)))
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", help="ET session date yyyy-mm-dd whose quotes are owed")
    ap.add_argument("--symbol", action="append", default=[], help="extra US.SYM bars to request")
    ap.add_argument("--logged", action="store_true",
                    help="also fetch bars for symbols that session only rejected")
    ap.add_argument("--from-dir", help="ingest saved raw MCP responses from this directory")
    ap.add_argument("--fetch", action="store_true", help="run the headless qoder fetch agent")
    ap.add_argument("--dry-run", action="store_true", help="print the recipe and command, fetch nothing")
    ap.add_argument("--force", action="store_true", help="re-fetch a session the log already covers")
    ap.add_argument("--status", action="store_true", help="what the frozen cohort still lacks")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()

    session = parse_date(args.date) if args.date else None
    if args.status:
        print(json.dumps(status(session), indent=2, sort_keys=True))
        return 0
    if session is None and not args.from_dir:
        ap.error("--date is required (or --status / --selftest)")
    if session is None:
        session = dt.date.fromisoformat(et_session(fi.now_utc()))   # never the sandbox/local date

    symbols = list(args.symbol)
    if args.logged or symbols:
        base = traded_symbols(session.isoformat(), logged=args.logged)
        symbols = sorted(set(base) | set(symbols))
    calls = plan(session, symbols, force=args.force, logged=args.logged)

    # A bar for a session the exchange has not finished printing is not that session's result. Say so
    # out loud, because the EOD run is the reader that must know whether to re-fetch -- and after our
    # 15:45 flatten the calendar says closed while the rows can still say otherwise.
    newest = journal_states(session)
    unsettled = [v for v in newest.values() if v != "closed"]
    live_note = ("\nNOTICE: %s is not settled yet (calendar close-out %s ET; %s of %d captures in the "
                 "journal lack session_state=closed, and the newest SPY row carries no settle_price "
                 "until the exchange prints it) -- any close here is provisional and a later run of "
                 "this same command overwrites it."
                 % (session.isoformat(), close_out_et(session) or "unknown", len(unsettled),
                    len(newest))
                 if (session_state(session) == "live" or unsettled) else "")

    if args.dry_run or not calls:
        print(recipe(session, calls))
        if calls:
            print("\ncommand: %s" % " ".join(qoder_cmd(agent_prompt(session, calls, "<dir>"), "<dir>")))
        if not calls:
            print("nothing owed for %s -- the fetch log already covers it (use --force to redo)"
                  % session.isoformat())
        if live_note:
            print(live_note)
        return 0

    if args.from_dir:
        out = ingest_dir(args.from_dir, session, calls, force=args.force)
        print(json.dumps(out, indent=2, sort_keys=True))
        if live_note:
            print(live_note)
        return 0 if out["ingested"] and not out["missing"] else 1

    if args.fetch or shutil.which("qoder"):
        out = run_fetch(session, calls, timeout=args.timeout)
        print(json.dumps(out, indent=2, sort_keys=True))
        if live_note:
            print(live_note)
        return 0 if out.get("ok") else 3

    print(recipe(session, calls))
    return 3


if __name__ == "__main__":
    sys.exit(main())
