#!/usr/bin/env python3
"""cat-lane deterministic plumbing (stdlib only, so it can ride into a QCA sandbox as a single mounted file).

  screen     snapshot payloads -> S&P 500 gap-and-volume candidates (the mechanical candidate set; the agent never invents one)
  candidates approved verdicts + daily klines + snapshot -> a PAM-gate-compatible candidates file (setup_class CAT-catalyst)
  verify     a verdict file against schemas/verdict.schema.json rules (no source / thesis / invalidation -> auto-reject)
  selftest

The agent decides; this script only (a) finds candidates by rule, (b) refuses a verdict that breaks the process rules of
docs/INVALIDATION.md, (c) turns an approved verdict into the exact candidate row PAM's gate_batch.py + compliance.py judge.
No order is placed here. Sizing, caps, quota, kill switches, override and the order audit all stay PAM's code (shared account)."""
import argparse, csv, glob, json, math, os, sys
from datetime import datetime, timezone, timedelta
try: from zoneinfo import ZoneInfo; ET = ZoneInfo("America/New_York")
except Exception: ET = timezone(timedelta(hours=-5))
MIN_GAP, MIN_VR, STOP_ATR, TARGET_RR = 3.0, 1.5, 1.5, 2.0   # relaxed 2026-11-24 by Florence (was 5.0 / 2.0): a wider candidate set, more chances of an entry
MAX_CAT_NOTIONAL_FRAC = 0.50
RISK_PER_TRADE = 250      # USD per CAT trade (Florence 2026-11-24, was PAM's 100); applied via a derived params file, PAM's own params are never edited
MAX_AGE_H = 24

def docs_in(obj):
    """Yield every dict reachable from obj; a string holding JSON is parsed (MCP wrappers are often {"result": "<json>"})."""
    if isinstance(obj, str):
        s = obj.strip()
        if s[:1] in "{[":
            try: yield from docs_in(json.loads(s))
            except ValueError: pass
    elif isinstance(obj, dict):
        yield obj
        for v in obj.values(): yield from docs_in(v)
    elif isinstance(obj, list):
        for v in obj: yield from docs_in(v)

def load(patterns):
    out = []
    for pat in patterns:
        for f in sorted(glob.glob(pat)):
            try: out.append((f, json.load(open(f))))
            except (OSError, ValueError): pass
    return out

def snapshots(patterns):
    seen = {}
    for _, o in load(patterns):
        for d in docs_in(o):
            for row in d.get("snapshot_list") or []:
                if isinstance(row, dict) and row.get("code"): seen[row["code"]] = row
    return seen

def universe(path):
    return {r["moomoo_symbol"] for r in csv.DictReader(open(path, newline=""))}

def screen(snaps, uni, min_gap=MIN_GAP, min_vr=MIN_VR):
    rows = []
    for code, s in snaps.items():
        if code not in uni: continue
        try:
            prev, op, last, vr = float(s["prev_close_price"]), float(s["open_price"]), float(s["last_price"]), float(s.get("volume_ratio") or 0)
        except (KeyError, TypeError, ValueError): continue
        if prev <= 0 or op <= 0: continue
        gap = (op / prev - 1) * 100
        if abs(gap) >= min_gap and vr >= min_vr and s.get("sec_status") == "NORMAL" and not s.get("suspension"):
            rows.append(dict(symbol=code, ticker=code.split(".", 1)[1], gap_pct=round(gap, 2), volume_ratio=round(vr, 2), open=op, prev_close=prev,
                             last=last, change_pct=round((last / prev - 1) * 100, 2), name=s.get("name"), market_cap=s.get("total_market_val")))
    rows.sort(key=lambda r: -abs(r["gap_pct"]))
    return rows

def open_symbols(protection_dir):
    """Symbols with an OPEN protection record (any lane): the gate would refuse them (R6 symbol_already_open), so they never reach a reader."""
    out = set()
    for f in glob.glob(os.path.join(protection_dir or "", "US_*.json")):
        try:
            d = json.load(open(f))
            if d.get("status") == "open" and float(d.get("open_qty") or 0) > 0: out.add(d.get("symbol") or "US." + os.path.basename(f)[3:-5])
        except (OSError, ValueError): pass
    return out

def atr14(klines):
    k = sorted(klines, key=lambda r: r["time_key"]); tr = []
    for i in range(1, len(k)):
        tr.append(max(k[i]["high_price"] - k[i]["low_price"], abs(k[i]["high_price"] - k[i - 1]["close_price"]), abs(k[i]["low_price"] - k[i - 1]["close_price"])))
    return sum(tr[-14:]) / len(tr[-14:]) if len(tr) >= 5 else None

def klines_by_code(patterns):
    out = {}
    for _, o in load(patterns):
        for d in docs_in(o):
            for r in d.get("kline_list") or []:
                if isinstance(r, dict) and r.get("code"): out.setdefault(r["code"], {})[r["time_key"]] = r
    return {c: list(v.values()) for c, v in out.items()}

def verify(v, now=None):
    """-> list of process-rule failures ([] = ok). Fail closed: anything unclear is a failure."""
    f = []; now = now or datetime.now(timezone.utc)
    for k in ("symbol", "decision", "direction", "conviction", "catalyst", "surprise", "thesis", "invalidation"):
        if v.get(k) in (None, "", []): f.append("missing_" + k)
    if v.get("decision") not in ("approve", "reject"): f.append("bad_decision")
    if v.get("decision") == "approve":
        if v.get("direction") not in ("long", "short"): f.append("approve_without_direction")
        if v.get("surprise") in ("mixed", "unclear"): f.append("ambiguous_catalyst")
        if not isinstance(v.get("conviction"), int) or not 1 <= v["conviction"] <= 5: f.append("bad_conviction")
        src = v.get("sources") or []
        if not src: f.append("no_source")
        fresh = False
        for s in src:
            if not s.get("title") or not s.get("published_ms"): f.append("source_missing_title_or_time"); continue
            age = now.timestamp() - float(s["published_ms"]) / 1000
            if 0 <= age <= MAX_AGE_H * 3600: fresh = True
        if src and not fresh: f.append("stale_catalyst_over_24h")
        long_ok = v.get("direction") == "long" and v.get("surprise") == "positive"
        short_ok = v.get("direction") == "short" and v.get("surprise") == "negative"
        if v.get("direction") in ("long", "short") and not (long_ok or short_ok): f.append("direction_contradicts_surprise")
    return f

def candidate_row(v, scr, snap, klines, now):
    atr = atr14(klines)
    if not atr or atr <= 0: raise ValueError("no ATR for " + v["symbol"])
    d = 1 if v["direction"] == "long" else -1
    entry = float(snap["ask_price"] if d > 0 else snap["bid_price"]) or float(snap["last_price"])
    stop = entry - d * STOP_ATR * atr; risk = STOP_ATR * atr
    target = entry + d * TARGET_RR * risk
    bar = int(now.timestamp() * 1000)
    qty = max(1, min(math.floor(RISK_PER_TRADE / risk), math.floor(35000 / entry)))
    return dict(symbol=v["symbol"], ticker=v["symbol"].split(".", 1)[1], direction=v["direction"], entry=round(entry, 4), stop=round(stop, 2), target=round(target, 2),
                atr20=round(atr, 4), book="strict", setup_class="CAT-catalyst", stop_mode="atr", target_rr=TARGET_RR, preliminary_quantity=qty, notional=round(qty * entry, 2),
                risk_intended=float(RISK_PER_TRADE), signal_bar_time_key_ms=bar, signal_bar_et=now.astimezone(ET).strftime("%Y-%m-%d %H:%M:%S ET"), snapshot=None, flags=["preliminary_sizing"],
                conviction=v["conviction"], rationale="CAT catalyst %s: gap %+.1f%% vr %.1f; %s | thesis: %s | invalidation: %s | sources: %s" % (
                    v["symbol"], scr["gap_pct"], scr["volume_ratio"], v["catalyst"], v["thesis"], v["invalidation"], "; ".join(s["title"] for s in v["sources"])))

def cmd_candidates(a):
    now = datetime.fromisoformat(a.now) if a.now else datetime.now(timezone.utc)
    snaps = snapshots(a.snapshot); kl = klines_by_code(a.klines); scr = {r["symbol"]: r for r in json.load(open(a.screen))["candidates"]}
    rows, log = [], []
    for line in open(a.verdicts):
        if not line.strip(): continue
        v = json.loads(line); fails = verify(v, now) if v.get("decision") == "approve" else []
        entry = dict(v, process_failures=fails, final="approve" if v.get("decision") == "approve" and not fails else "reject")
        if entry["final"] == "approve":
            try:
                if v["symbol"] not in scr: raise ValueError("not in today's mechanical candidate set")
                rows.append(candidate_row(v, scr[v["symbol"]], snaps[v["symbol"]], kl.get(v["symbol"], []), now))
            except (KeyError, ValueError) as e: entry["final"] = "reject"; entry["process_failures"].append("candidate_build: %s" % e)
        log.append(entry)
    mk(a.out); doc = dict(role="cat-1-scan", tick_label=a.tick, et_session_date=now.astimezone(ET).strftime("%Y-%m-%d"), candidates=rows, strict_only_pool=True,
               signal_bar_et=now.astimezone(ET).strftime("%Y-%m-%d %H:%M:%S ET"), signal_bar_time_key_ms=int(now.timestamp() * 1000),
               coverage="cat catalyst lane: %d approved of %d verdicts" % (len(rows), len(log)))
    json.dump(doc, open(a.out, "w"), indent=1); json.dump(log, open(a.out + ".verdicts.json", "w"), indent=1)
    with open(a.out + ".verdicts.jsonl", "w") as fh:
        for e in log: fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(json.dumps({"approved": len(rows), "verdicts": len(log), "out": a.out}))

def capcheck(cands, positions, ledger_syms, nav, max_names=5, frac=MAX_CAT_NOTIONAL_FRAC):
    """Own-book cap on a shared account: cat open notional <= frac x NAV and <= max_names cat names. Ledger = symbols cat ever entered
    (an entry is cat's only while it is still an open position). Returns (allowed_rows, refused[(symbol, reason)]). Best conviction first."""
    held = {}
    for p in positions:
        sym = p.get("symbol") or p.get("code"); q = abs(float(p.get("qty") or 0))
        if sym and q: held[sym] = held.get(sym, 0.0) + abs(float(p.get("mv") or 0))
    open_cat = {s: v for s, v in held.items() if s in ledger_syms}
    used, names, allowed, refused = sum(open_cat.values()), set(open_cat), [], []
    for r in sorted(cands, key=lambda r: (-int(r.get("conviction") or 0), -abs(float(r.get("notional") or 0)))):
        if r["symbol"] in held: refused.append((r["symbol"], "already_held_reconcile_first")); continue
        if len(names) >= max_names: refused.append((r["symbol"], "cat_max_names")); continue
        if used + float(r["notional"]) > frac * nav: refused.append((r["symbol"], "cat_book_over_%d_pct_nav" % int(frac * 100))); continue
        allowed.append(r); names.add(r["symbol"]); used += float(r["notional"])
    return allowed, refused

def cmd_capcheck(a):
    doc = json.load(open(a.candidates)); pos = []
    for _, o in load([a.positions]):
        for d in docs_in(o):
            if isinstance(d.get("positions"), list): pos = d["positions"]
    ledger = set()
    if os.path.exists(a.ledger):
        for line in open(a.ledger):
            if line.strip(): ledger.add(json.loads(line)["symbol"])
    allowed, refused = capcheck(doc["candidates"], pos, ledger, float(a.nav))
    mk(a.out); doc["candidates"] = allowed; json.dump(doc, open(a.out, "w"), indent=1)
    print(json.dumps({"allowed": [r["symbol"] for r in allowed], "refused": refused, "open_cat_names": sorted(s for s in ledger if any((p.get("symbol") or p.get("code")) == s and float(p.get("qty") or 0) for p in pos))}))

def mk(path):
    d = os.path.dirname(path)
    if d: os.makedirs(d, exist_ok=True)

def cmd_params(a):
    """Derive the CAT params file from PAM's CURRENT pam_params.csv: only the risk_per_bullet value changes (every other row, incl. the
    kill switches, quota, caps and tuner-managed rows, stays exactly PAM's). Fails closed if the row is missing."""
    rows = open(a.src, newline="").read().splitlines(); out = []; hit = 0
    for line in rows:
        if line.startswith("risk_per_bullet,"):
            parts = line.split(","); parts[1] = str(a.risk); line = ",".join(parts) + " [CAT override %s]" % a.risk if False else ",".join(parts); hit += 1
        out.append(line)
    if hit != 1: raise SystemExit("risk_per_bullet row not found exactly once in " + a.src)
    mk(a.out); open(a.out, "w").write("\n".join(out) + "\n"); print("CAT_PARAMS risk_per_bullet=%s -> %s" % (a.risk, a.out))

def cmd_chunks(a):
    codes = sorted(universe(a.universe)); n = max(1, math.ceil(len(codes) / a.size)); per = math.ceil(len(codes) / n)
    for i in range(0, len(codes), per): print(json.dumps(codes[i:i + per]))   # even chunks: a tiny tail chunk would come back inline and miss the screen

def cmd_ledger(a):
    os.makedirs(os.path.dirname(a.ledger) or ".", exist_ok=True)
    with open(a.ledger, "a") as fh: fh.write(json.dumps({"symbol": a.symbol, "date": a.date, "ts": datetime.now(timezone.utc).isoformat()}) + "\n")
    print("LEDGER +" + a.symbol)

def selftest():
    now = datetime(2026, 11, 23, 17, 0, tzinfo=timezone.utc); ms = int(now.timestamp() * 1000) - 3600_000
    ok = dict(symbol="US.XYZ", decision="approve", direction="long", conviction=4, catalyst="Q3 beat and raise", surprise="positive", thesis="t", invalidation="i",
              sources=[dict(title="XYZ beats", published_ms=ms)])
    t = []
    t.append(("ok", verify(ok, now) == []))
    t.append(("no source", "no_source" in verify(dict(ok, sources=[]), now)))
    t.append(("stale", "stale_catalyst_over_24h" in verify(dict(ok, sources=[dict(title="x", published_ms=ms - 90_000_000)]), now)))
    t.append(("ambiguous", "ambiguous_catalyst" in verify(dict(ok, surprise="mixed"), now)))
    t.append(("contradiction", "direction_contradicts_surprise" in verify(dict(ok, direction="short"), now)))
    t.append(("no thesis", "missing_thesis" in verify(dict(ok, thesis=""), now)))
    snap = {"c1": {"code": "US.AAA", "prev_close_price": 100, "open_price": 108, "last_price": 109, "volume_ratio": 3.1, "sec_status": "NORMAL", "suspension": False, "name": "A", "total_market_val": 1e10},
            "c2": {"code": "US.BBB", "prev_close_price": 100, "open_price": 101, "last_price": 101, "volume_ratio": 5, "sec_status": "NORMAL", "suspension": False},
            "c3": {"code": "US.CCC", "prev_close_price": 100, "open_price": 93, "last_price": 92, "volume_ratio": 2.5, "sec_status": "NORMAL", "suspension": False},
            "c4": {"code": "US.DDD", "prev_close_price": 100, "open_price": 110, "last_price": 110, "volume_ratio": 3, "sec_status": "NORMAL", "suspension": False}}
    r = screen({v["code"]: v for v in snap.values()}, {"US.AAA", "US.BBB", "US.CCC"})
    t.append(("screen", [x["symbol"] for x in r] == ["US.CCC", "US.AAA"] or [x["symbol"] for x in r] == ["US.AAA", "US.CCC"]))
    kl = [dict(code="US.AAA", time_key=i, high_price=101 + i % 3, low_price=99 - i % 2, close_price=100) for i in range(20)]
    row = candidate_row(ok | {"symbol": "US.AAA"}, r[1] if r[0]["symbol"] == "US.CCC" else r[0], {"ask_price": 109, "bid_price": 108.9, "last_price": 109}, kl, now)
    t.append(("row stop below entry", row["stop"] < row["entry"] < row["target"] and row["setup_class"] == "CAT-catalyst"))
    import tempfile
    d = tempfile.mkdtemp(); json.dump({"symbol": "US.AAA", "status": "open", "open_qty": 5}, open(d + "/US_AAA.json", "w")); json.dump({"symbol": "US.CCC", "status": "closed", "open_qty": 0}, open(d + "/US_CCC.json", "w"))
    t.append(("open_symbols", open_symbols(d) == {"US.AAA"}))
    c = [dict(symbol="US.A", notional=20000, conviction=5), dict(symbol="US.B", notional=20000, conviction=3), dict(symbol="US.C", notional=20000, conviction=4)]
    al, rf = capcheck(c, [{"symbol": "US.OLD", "qty": 10, "mv": 10000}, {"symbol": "US.PAM1", "qty": 5, "mv": 99999}], {"US.OLD"}, 100000)
    t.append(("cap 50pct counts only ledger names", [r["symbol"] for r in al] == ["US.A", "US.C"] and rf[0][1].startswith("cat_book_over")))
    al, rf = capcheck([dict(symbol="US.%d" % i, notional=1000, conviction=1) for i in range(7)], [], set(), 100000)
    t.append(("max 5 names", len(al) == 5 and len(rf) == 2))
    for n, k in t: print("PASS" if k else "FAIL", n)
    return 0 if all(k for _, k in t) else 1

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("screen"); s.add_argument("--payload", action="append", required=True); s.add_argument("--universe", required=True); s.add_argument("--out", required=True); s.add_argument("--protection-dir")
    c = sub.add_parser("candidates"); c.add_argument("--screen", required=True); c.add_argument("--verdicts", required=True); c.add_argument("--snapshot", action="append", required=True)
    c.add_argument("--klines", action="append", required=True); c.add_argument("--out", required=True); c.add_argument("--tick", default="cat"); c.add_argument("--now")
    k = sub.add_parser("capcheck"); k.add_argument("--candidates", required=True); k.add_argument("--positions", required=True); k.add_argument("--ledger", required=True); k.add_argument("--nav", required=True); k.add_argument("--out", required=True)
    l = sub.add_parser("ledger"); l.add_argument("--ledger", required=True); l.add_argument("--symbol", required=True); l.add_argument("--date", required=True)
    r = sub.add_parser("params"); r.add_argument("--src", required=True); r.add_argument("--risk", type=int, default=RISK_PER_TRADE); r.add_argument("--out", required=True)
    h = sub.add_parser("chunks"); h.add_argument("--universe", required=True); h.add_argument("--size", type=int, default=100)
    sub.add_parser("selftest"); a = ap.parse_args()
    if a.cmd == "selftest": sys.exit(selftest())
    if a.cmd == "screen":
        mk(a.out); rows = screen(snapshots(a.payload), universe(a.universe)); held = open_symbols(a.protection_dir) if a.protection_dir else set()
        skipped = [r["symbol"] for r in rows if r["symbol"] in held]; rows = [r for r in rows if r["symbol"] not in held]
        json.dump({"candidates": rows, "skipped_already_open": skipped, "rule": "|gap|>=%s%% and volume_ratio>=%s, S&P 500, regular session; open positions skipped" % (MIN_GAP, MIN_VR)}, open(a.out, "w"), indent=1)
        print(json.dumps({"candidates": len(rows), "symbols": [r["ticker"] for r in rows], "skipped_already_open": skipped}))
    if a.cmd == "candidates": cmd_candidates(a)
    if a.cmd == "capcheck": cmd_capcheck(a)
    if a.cmd == "ledger": cmd_ledger(a)
    if a.cmd == "chunks": cmd_chunks(a)
    if a.cmd == "params": cmd_params(a)
