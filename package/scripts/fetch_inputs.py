#!/usr/bin/env python3
"""Evening quote collector for the frozen-cohort evaluation. Read-only market data, no orders.

The Mac cannot reach https://mcp.moomoo.com/mcp directly (the OAuth token lives in the Qoder MCP
layer), so this script never calls the network itself. An MCP-connected agent runs the printed
`--how` calls and saves each raw JSON response; `--ingest` turns those files into timestamped
CSVs under evaluation/inputs/. `fetched_at` is stamped when the file is ingested — a file fetched
after the session is honest retrospective history, never pre-committed evidence.

    python3 scripts/fetch_inputs.py --how --session 2026-11-20 [--symbol US.WMT ...]
    python3 scripts/fetch_inputs.py --ingest /tmp/spy.json --as spy_daily
    python3 scripts/fetch_inputs.py --ingest /tmp/wmt.json --as bars --symbol US.WMT --session 2026-11-20
    python3 scripts/fetch_inputs.py --status
    python3 scripts/fetch_inputs.py --selftest

Stdlib only; deterministic output; refuses anything that is not a plain moomoo kline response.
"""

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, ".."))
IN_DIR = os.path.join(REPO, "evaluation", "inputs")

# quote_history_kline's `start`/`end` are INCLUSIVE yyyy-MM-dd dates. Measured 2026-11-19 with
# end=2026-11-19, num=15: the answer's LAST row is 20261119 itself and its first is 20261030, so `end`
# names a session the response contains rather than one it stops before. `start` is omitted so the
# backend walks back `num` bars from `end` and the collector keeps a rolling window, not a fixed one.
SPY_KLINE = {"symbol": "US.SPY", "end": "<SESSION>",
             "ktype": 2, "num": 15, "autype": 1, "extended_time": 0}
BARS_KLINE = {"symbol": "<SYM>", "end": "<SESSION>",
              "ktype": 7, "num": 27, "autype": 1, "extended_time": 0}
BAR_COLS = ("date", "time_key", "open", "high", "low", "close", "volume")


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_bars(payload):
    """Return (bars, meta) from a raw quote_history_kline JSON response, or raise ValueError."""
    if not isinstance(payload, dict) or payload.get("ret_code") != 0:
        raise ValueError("not a successful moomoo response (ret_code != 0)")
    rows = (payload.get("data") or {}).get("kline_list")
    if not isinstance(rows, list) or not rows:
        raise ValueError("empty or missing data.kline_list")
    bars = []
    for r in rows:
        try:
            bar = {"date": int(r["date"]), "time_key": int(r["time_key"]),
                   "close": float(r["close"])}
        except (KeyError, TypeError, ValueError):
            raise ValueError("kline row missing date/time_key/close")
        # Measured 2026-11-19 before the bell: moomoo's row for the CURRENT session can carry no `open`
        # key at all, and its close moves until the exchange prints it. A missing leg is a gap, never a
        # fabricated number (protocol replay rule 5), so it lands as an empty field.
        for k in ("open", "high", "low", "volume"):
            v = r.get(k)
            try:
                bar[k] = float(v)
            except (TypeError, ValueError):
                bar[k] = ""
        bars.append(bar)
    if any(b["close"] <= 0 or b["date"] <= 0 for b in bars):
        raise ValueError("nonpositive close or date in kline list")
    meta = {"time_zone": (payload.get("data") or {}).get("kline_list", [{}])[0].get("time_zone", ""),
            "n_rows": len(bars),
            # Measured 2026-11-19: the capture written at 20:17:17Z carries `settle_price` on all
            # fourteen settled rows and on none of the 19 Nov row; the identical call nine minutes later
            # (20:26:21Z) still carries no marker there and its close has moved 716.67 -> 717.62. ET is
            # UTC-5 all season, so those are 15:17 and 15:26 ET -- inside the session, before the print.
            # Sampled again at 20:45:42Z = 15:45:42 ET, 42 s PAST our 15:45 flatten and still before the
            # 16:00 bell: the current row carried no marker then either (close 717.38, volume 55,921,705)
            # while all fourteen older rows did. Settlement is therefore read from that marker, never
            # inferred from the clock: our 15:45 flatten is a risk deadline, not the exchange's print, and
            # between it and the bell the clock is simply wrong. Unknown (older rows) stays unknown.
            "settled": (all(r.get("settle_price") for r in rows) if rows else None)}
    return bars, meta


def _write(path, header, rows, fetched):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", newline="") as fh:
        fh.write("# evaluation input fetched_at_utc=%s source=quote_history_kline via Qoder MCP\n"
                 % fetched)
        csv.writer(fh).writerow(header)
        csv.writer(fh).writerows(rows)
    os.replace(tmp, path)


def ingest(path, kind, symbol=None, session=None):
    with open(path) as fh:
        bars, meta = parse_bars(json.load(fh))
    fetched = now_utc()
    if kind == "spy_daily":
        out = os.path.join(IN_DIR, "spy_daily.csv")
        merged = {}
        if os.path.exists(out):
            with open(out) as fh:
                lines = [l for l in fh if not l.startswith("#")]
            for row in csv.DictReader(lines):
                merged[int(row["date"])] = row
        for b in bars:
            merged[b["date"]] = {k: b[k] for k in BAR_COLS}
        rows = [[merged[d][c] for c in BAR_COLS] for d in sorted(merged)]
        _write(out, list(BAR_COLS), rows, fetched)
    else:
        if not symbol or not session:
            raise ValueError("bars ingest needs --symbol and --session")
        ticker = symbol.split(".", 1)[-1].upper()  # US.BRK.B -> BRK.B, not B
        out = os.path.join(IN_DIR, "bars_%s_%s.csv" % (ticker, session))
        rows = [[b[c] for c in BAR_COLS] for b in sorted(bars, key=lambda x: x["time_key"])]
        _write(out, list(BAR_COLS), rows, fetched)
    return {"file": os.path.relpath(out, REPO), "rows": len(bars),
            "date_range": [bars[0]["date"], bars[-1]["date"]], "fetched_at_utc": fetched,
            "time_zone": meta["time_zone"], "settled": meta["settled"]}


def _digest(path):
    """sha256 of a file, or MISSING/unreadable as an explicit string so a test can compare it."""
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return "MISSING"


def status():
    files = {}
    for name in sorted(os.listdir(IN_DIR)) if os.path.isdir(IN_DIR) else []:
        if not name.endswith(".csv"):
            continue
        with open(os.path.join(IN_DIR, name)) as fh:
            stamp = next((l.split("fetched_at_utc=")[1].split()[0]
                          for l in fh if l.startswith("#")), "")
        files[name] = stamp
    return files


def how(session, symbols):
    out = ["quote_history_kline's `start`/`end` are INCLUSIVE yyyy-MM-dd — end is %s itself; omit "
           "`start` so the backend walks back `num` bars from it." % session,
           "",
           "MCP call 1 — SPY daily reference:",
           "  tool: mcp__moomoo-mcp__quote_history_kline",
           "  args: %s" % json.dumps({**SPY_KLINE, "end": session}),
           "then: python3 scripts/fetch_inputs.py --ingest <saved.json> --as spy_daily"]
    for sym in symbols:
        out.append("")
        out.append("MCP call — %s M15 bars:" % sym)
        out.append("  tool: mcp__moomoo-mcp__quote_history_kline")
        out.append("  args: %s" % json.dumps({**BARS_KLINE, "symbol": sym, "end": session}))
        out.append("then: python3 scripts/fetch_inputs.py --ingest <saved.json> --as bars "
                   "--symbol %s --session %s" % (sym, session))
    return "\n".join(out)


def selftest():
    """Runs in a temp dir: the real evaluation/inputs/ files and their fetched_at stamps are
    evidence, and a test must not rewrite them."""
    global IN_DIR
    checks = []
    real_in = IN_DIR
    tmp_root = tempfile.mkdtemp(prefix="pam-fetch-selftest-")
    IN_DIR = tmp_root
    real_spy = os.path.join(real_in, "spy_daily.csv")
    real_before = _digest(real_spy)
    os.makedirs(IN_DIR, exist_ok=True)

    def case(name, got, want):
        checks.append((name, got == want, got, want))

    tmp = os.path.join(tmp_root, "_selftest.json")
    good = {"ret_code": 0, "data": {"kline_list": [
        {"date": 19990101, "time_key": 1, "open": 730.0, "high": 731.0, "low": 729.0,
         "close": 730.5, "volume": 10.0, "time_zone": -5},
        {"date": 19990102, "time_key": 2, "open": 730.5, "high": 733.0, "low": 730.0,
         "close": 732.0, "volume": 11.0, "time_zone": -5}]}}
    with open(tmp, "w") as fh:
        json.dump(good, fh)
    bars, meta = parse_bars(good)
    case("parse bars count", len(bars), 2)
    case("parse closes", [b["close"] for b in bars], [730.5, 732.0])
    try:
        parse_bars({"ret_code": 5})
        case("refuses failed response", False, True)
    except ValueError:
        case("refuses failed response", True, True)
    try:
        parse_bars({"ret_code": 0, "data": {"kline_list": []}})
        case("refuses empty list", False, True)
    except ValueError:
        case("refuses empty list", True, True)
    try:
        parse_bars({"ret_code": 0, "data": {"kline_list": [{"date": 1, "time_key": 1,
                     "open": 1, "high": 1, "low": 1, "close": -2, "volume": 1}]}})
        case("refuses negative close", False, True)
    except ValueError:
        case("refuses negative close", True, True)
    no_open = {"ret_code": 0, "data": {"kline_list": [
        {"date": 19990103, "time_key": 3, "high": 1.0, "low": 1.0, "close": 1.5}]}}
    b3, _ = parse_bars(no_open)
    case("a row with no open stays a gap, not a refusal", b3[0]["open"], "")
    case("a no-open row still carries its close", b3[0]["close"], 1.5)
    res = ingest(tmp, "spy_daily")
    case("ingest reports rows", res["rows"], 2)
    res2 = ingest(tmp, "spy_daily")
    with open(os.path.join(IN_DIR, "spy_daily.csv")) as fh:
        body = [l for l in fh if not l.startswith("#")]
    test_rows = [r for r in csv.DictReader(body) if r["date"] in ("19990101", "19990102")]
    case("spy_daily merge dedupes", len(test_rows), 2)
    case("ingest stamps fetched_at", res["fetched_at_utc"].endswith("Z"), True)
    case("status reads the stamp back", status()["spy_daily.csv"], res2["fetched_at_utc"])
    res3 = ingest(tmp, "bars", "US.WMT", "1999-01-02")
    case("bars ingest names the file per session", os.path.basename(res3["file"]),
         "bars_WMT_1999-01-02.csv")
    res4 = ingest(tmp, "bars", "US.BRK.B", "1999-01-02")
    case("a dotted ticker keeps its suffix", os.path.basename(res4["file"]),
         "bars_BRK.B_1999-01-02.csv")
    case("selftest never touches the real evidence", _digest(real_spy), real_before)
    text = how("2026-11-20", ["US.WMT"])
    case("how prints both steps", text.count("tool: mcp__moomoo-mcp__quote_history_kline"), 2)
    case("how ends at the session itself, because end is inclusive",
         '"end": "2026-11-20"' in text and '"start"' not in text, True)
    case("a row set without settle_price reads unsettled", meta["settled"], False)
    settled_good = json.loads(json.dumps(good))
    for r in settled_good["data"]["kline_list"]:
        r["settle_price"] = r["close"]
    case("moomoo's own settle_price is what makes a bar settled",
         parse_bars(settled_good)[1]["settled"], True)
    mixed = json.loads(json.dumps(good))
    mixed["data"]["kline_list"][-1]["settle_price"] = 732.0
    case("one un-settled row makes the whole capture unsettled", parse_bars(mixed)[1]["settled"], False)
    case("ingest carries settledness to the caller", res["settled"], False)

    IN_DIR = real_in
    shutil.rmtree(tmp_root, ignore_errors=True)
    bad = [c for c in checks if not c[1]]
    for name, ok, got, want in checks:
        print("%s %s" % ("PASS" if ok else "FAIL", name))
    print("%d/%d passed" % (len(checks) - len(bad), len(checks)))
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--how", action="store_true", help="print the MCP calls to run")
    ap.add_argument("--session", help="ET session date yyyy-mm-dd")
    ap.add_argument("--symbol", action="append", default=[], help="extra symbol to fetch bars for")
    ap.add_argument("--ingest", help="path to a saved raw MCP JSON response")
    ap.add_argument("--as", dest="kind", choices=["spy_daily", "bars"])
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    if args.status:
        st = status()
        print(json.dumps(st, indent=2) if st else "no inputs yet — run --how for the fetch recipe")
        return 0
    if args.how:
        if not args.session:
            ap.error("--how needs --session")
        syms = ["US.SPY"] + [s for s in args.symbol if s != "US.SPY"]
        print(how(args.session, [s for s in syms if s != "US.SPY"]))
        return 0
    if args.ingest:
        if not args.kind:
            ap.error("--ingest needs --as spy_daily|bars")
        sym = args.symbol[-1] if args.symbol else ("US.SPY" if args.kind == "spy_daily" else None)
        print(json.dumps(ingest(args.ingest, args.kind, sym, args.session), indent=2))
        return 0
    ap.error("nothing to do — see --help")


if __name__ == "__main__":
    sys.exit(main())
