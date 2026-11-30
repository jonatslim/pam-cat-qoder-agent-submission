#!/usr/bin/env python3
"""cat-lane forward evidence: approved vs rejected-shadow outcomes (the invalidation test of docs/INVALIDATION.md).
Reads the verdict logs the lead pushes (cloud/state/cat/verdicts/*.jsonl in the PAM repo, or a local copy), skips test rows (test:true),
and replays EACH verdict - approve AND reject - on daily bars with the lane's own exit rule (entry = ref_price, stop 1.5 ATR14,
target 2R, exit at the close of the 3rd session after the verdict day). A reject is replayed in the direction of its gap (the shadow
group = what the mechanical screen alone would have done). Data: third-party SIP daily (read-only). No orders.
    python3 scripts/cat_evidence.py --verdicts '<glob>' [--out docs/EVIDENCE.md]"""
import argparse, glob, json, math, os, sys, requests
from datetime import datetime, timedelta, timezone
def read_verdicts(patterns):
    """JSONL, or a JSON array (older logs): both are accepted."""
    import glob as g
    out = []
    for f in sorted(g.glob(patterns)):
        t = open(f).read().strip()
        if not t: continue
        try:
            d = json.loads(t); out += d if isinstance(d, list) else [d]
        except ValueError:
            out += [json.loads(l) for l in t.splitlines() if l.strip()]
    return out
def keys():
    """Credentials for the third-party daily-bars endpoint. File (MARKET_DATA_ENV_FILE, default ~/code/.secrets/market_data.env) holds
    KEY_HEADER=, KEY=, SECRET_HEADER=, SECRET= lines. Nothing vendor-specific is hard-coded; no keys ship in this package."""
    env = dict(l.strip().split("=", 1) for l in open(os.environ.get("MARKET_DATA_ENV_FILE", os.path.expanduser("~/code/.secrets/market_data.env"))) if "=" in l and not l.startswith("#"))
    return {env["KEY_HEADER"]: env["KEY"].strip("\"'"), env["SECRET_HEADER"]: env["SECRET"].strip("\"'")}
def bars(sym, start):
    p = dict(timeframe="1Day", start=start, feed="sip", adjustment="split", limit=1000)
    base = os.environ["MARKET_DATA_BASE_URL"]   # third-party SIP daily-bars endpoint; the path below is <base>/v2/stocks/<SYM>/bars
    r = requests.get("%s/v2/stocks/%s/bars" % (base, sym), headers=keys(), params=p, timeout=60); r.raise_for_status()
    return r.json().get("bars") or []
def replay(v, hist):
    day = v["ts_et"][:10]; d = [b for b in hist if b["t"][:10] <= day]
    if len(d) < 6: return None
    tr = [max(d[i]["h"] - d[i]["l"], abs(d[i]["h"] - d[i - 1]["c"]), abs(d[i]["l"] - d[i - 1]["c"])) for i in range(1, len(d))]; atr = sum(tr[-14:]) / len(tr[-14:])
    long = (v["direction"] == "long") if v.get("decision") == "approve" else (v["gap_pct"] > 0)
    s = 1 if long else -1; e = v["ref_price"]; risk = 1.5 * atr; sl = e - s * risk; tp = e + s * 2 * risk
    fut = [b for b in hist if b["t"][:10] > day][:3]
    if not fut: return None
    ex = None; n = 0
    for b in fut:
        n += 1
        if (b["l"] <= sl) if long else (b["h"] >= sl): ex = sl; break
        if (b["h"] >= tp) if long else (b["l"] <= tp): ex = tp; break
    complete = ex is not None or len(fut) >= 3
    if ex is None: ex = fut[-1]["c"]
    return dict(symbol=v["symbol"], day=day, decision=v["decision"], R=s * (ex - e) / risk, complete=complete)
def pf(rs): 
    w = sum(r for r in rs if r > 0); l = -sum(r for r in rs if r < 0); return (w / l) if l else float("inf") if w else float("nan")
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--verdicts", required=True); ap.add_argument("--out"); a = ap.parse_args()
    rows = [v for v in read_verdicts(a.verdicts) if not v.get("test")]
    res = []; cache = {}
    for v in rows:
        t = v["symbol"].split(".", 1)[1]
        if t not in cache: cache[t] = bars(t, (datetime.now(timezone.utc) - timedelta(days=60)).strftime("%Y-%m-%d"))
        r = replay(v, cache[t]); 
        if r: res.append(r)
    out = ["# CAT forward evidence (%s)" % datetime.now().strftime("%Y-%m-%d %H:%M"), "", "| group | n closed | PF | avg R |", "|---|---|---|---|"]
    for g in ("approve", "reject"):
        rs = [r["R"] for r in res if r["decision"] == g and r["complete"]]
        out.append("| %s%s | %d | %s | %s |" % (g, "d" if g == "approve" else "ed (shadow)", len(rs), ("%.2f" % pf(rs)) if rs else "-", ("%+.2f" % (sum(rs) / len(rs))) if rs else "-"))
    ap_n = sum(1 for r in res if r["decision"] == "approve" and r["complete"])
    out += ["", "Retire rule: after 20 closed approved trades, approved PF < 1.0 or approved avg R <= shadow avg R. Closed approved so far: %d." % ap_n]
    appr = [v for v in rows if v.get("decision") == "approve"]
    ledger = os.path.join(os.path.dirname(os.path.abspath(a.verdicts.split("*")[0] or ".")), "ledger.jsonl")
    try: traded = len([l for l in open(ledger) if l.strip()])
    except OSError: traded = None
    out += ["", "How to read this: every verdict (approve AND reject) is replayed on DAILY bars with the lane's own exit rule, so `n closed` counts"
            " verdicts, not live trades, and a name approved on several ticks counts once per tick. Here: %d verdicts, %d approved (%d distinct"
            " name-days), %s live entries in the ledger (the rest were refused by PAM's event blackout or arrived after the 24 Nov 12:00 ET"
            " entry stop). Live fills and P&L: docs/TRADE_FILLS.csv. The sample is far below the 20 closed approved trades the retire rule needs,"
            " so no verdict on the thesis is claimed." % (len(rows), len(appr), len({(v["ts_et"][:10], v["symbol"]) for v in appr}),
                                                           traded if traded is not None else "n/a")]
    txt = "\n".join(out); print(txt)
    if a.out: open(a.out, "w").write(txt + "\n")
main()
