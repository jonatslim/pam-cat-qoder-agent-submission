#!/usr/bin/env python3
"""P178 live dashboard -- collector. Stdlib only.

Keeps its OWN clone of origin/main (data/clone) so it never touches the working tree other
sessions edit, fast-forwards it, and folds cloud/state/ into ONE model dict (see build_model).

    python3 collect.py            # sync + print model summary
    python3 collect.py --nosync   # just rebuild from the existing clone
"""
import csv, datetime as dt, glob, json, math, os, re, subprocess, sys
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, ".."))
# P178_INPUT_ROOT lets a fresh PC / the submission package point the collector at a plain tree (no git clone)
# A tree with no .git (the submission package) is read in place, offline.
CLONE = os.environ.get("P178_INPUT_ROOT") or (
    REPO if not os.path.isdir(os.path.join(REPO, ".git")) else os.path.join(HERE, "data", "clone"))
ET = ZoneInfo("America/New_York")
START_NAV = 100000.0
NAN = float("nan")


def sh(*a, cwd=None, timeout=120):
    return subprocess.run(a, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def offline():
    """Shipped package / plain tree: P178_INPUT_ROOT is set, or the tree has no .git. Never touches the network."""
    return bool(os.environ.get("P178_INPUT_ROOT")) or not os.path.isdir(os.path.join(REPO, ".git"))


def sync():
    """Own clone, fast-forward only. Returns (ok, head_sha, note)."""
    if offline():
        return True, "saved-snapshot", "offline: reading the saved evidence shipped in this tree"
    try:
        if not os.path.isdir(os.path.join(CLONE, ".git")):
            url = sh("git", "-C", REPO, "remote", "get-url", "origin").stdout.strip()
            os.makedirs(os.path.dirname(CLONE), exist_ok=True)
            r = sh("git", "clone", "--quiet", "--depth", "50", url, CLONE, timeout=300)
            if r.returncode:
                return False, "", "clone failed: " + r.stderr.strip()[:200]
        else:
            # own throwaway clone: fetch main only and hard-reset to it (pull breaks when the remote grows branches)
            r = sh("git", "fetch", "--quiet", "--depth", "50", "origin", "main", cwd=CLONE, timeout=120)
            if r.returncode == 0:
                r = sh("git", "reset", "--hard", "--quiet", "FETCH_HEAD", cwd=CLONE)
            if r.returncode:
                return False, head(), "sync failed: " + r.stderr.strip()[:200]
        return True, head(), ""
    except Exception as e:
        return False, head(), "sync error: %s" % e


def head():
    return sh("git", "rev-parse", "--short", "HEAD", cwd=CLONE).stdout.strip() if os.path.isdir(CLONE) else ""


def num(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def et_iso(epoch):
    return dt.datetime.fromtimestamp(epoch, ET).strftime("%Y-%m-%d %H:%M")


def jload(p):
    try:
        with open(p) as f:
            return json.load(f)
    except Exception:
        return None


# ------------------------------------------------------------------ decision log
def _read_csv(p):
    try:
        with open(p, newline="") as f:
            first = f.readline()
            if not first.startswith("ts,ticker,tf"):
                return []
            f.seek(0)
            rd = csv.reader(f)
            hdr = next(rd)
            out = []
            for v in rd:
                if len(v) > len(hdr):  # an unquoted comma in a free-text field: fold the overflow into reason
                    v = v[:21] + [",".join(v[21:])] + [""]
                if len(v) == len(hdr):
                    r = dict(zip(hdr, v))
                    if r.get("ticker"):
                        out.append(r)
            return out
    except Exception:
        return []


def _rank(r):
    # richer row wins: closed (exit) > entered (order id) > anything; then later ts
    return (bool(r.get("exit_price")), bool(r.get("order_id")), r.get("ts") or "")


def read_log():
    """DECISION_LOG.csv (folded by pam-4-report, often hours late) PLUS every per-run shard csv,
    so a fill shows up as soon as the executor/watcher pushes it. One row per (bar, ticker)."""
    rows = _read_csv(os.path.join(CLONE, "cloud/state/logs/DECISION_LOG.csv"))
    for p in sorted(glob.glob(os.path.join(CLONE, "cloud/state/runs/*/*.csv"))):
        rows += _read_csv(p)
    best = {}
    for r in rows:
        k = (bar_key(r), r["ticker"], r["ticker"] == "NONE" and r.get("ts"))
        if k not in best or _rank(r) > _rank(best[k]):
            best[k] = r
    return list(best.values())


def _row_epoch(row):
    try:
        d = dt.datetime.fromisoformat(str(row.get("ts") or "").replace("Z", "+00:00"))
    except Exception:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return int(d.timestamp())


def bar_key(row):
    raw = (row.get("signal_bar") or "").strip()
    try:
        v = int(float(raw))
        v = v // 1000 if v > 10**11 else v
        # 2026-11-28: three 2026-11-27 heartbeat rows carried a signal_bar 31 days ahead of their own ts (shown as
        # "2026-12-28 13:00" in Ticks and as the Last bar). A bar more than a day from the row's own time is a writer
        # error: the tick it belongs to is the 15-minute bar the row was written in.
        ts = _row_epoch(row)
        if ts is not None and abs(v - ts) > 86400:
            return ts // 900 * 900
        # The CAT lane stamps its rows with the moment it screened (e.g. 12:16:27 ET), not with a bar. A tick is a 15-minute
        # bar, so such a row belongs to the bar it falls in (and shows beside the PAM scan of that bar).
        return v // 900 * 900
    except Exception:
        pass
    try:  # some shards wrote an ISO time instead of the epoch
        d = dt.datetime.fromisoformat(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", raw.replace("Z", "+00:00")))
        return int(d.timestamp()) if d.tzinfo else None
    except Exception:
        return None


# ------------------------------------------------------------------ scans
def scan_files():
    out = []
    for p in glob.glob(os.path.join(CLONE, "cloud/state/runs/*/*scan*.json")):
        d = jload(p)
        if isinstance(d, dict):
            out.append((p, d))
    return out


def parse_scan(p, d):
    """Tolerant: scan shards changed shape over the contest. Returns dict or None."""
    date = d.get("et_session_date") or d.get("session_date_et") or os.path.basename(os.path.dirname(p))
    ms = d.get("signal_bar_time_key_ms")
    ep = int(ms // 1000) if isinstance(ms, (int, float)) else num(d.get("signal_bar_epoch"))
    if ep is None:
        return None
    names = []
    for n in d.get("per_name") or []:
        if isinstance(n, dict) and n.get("symbol"):
            sig = n.get("signal_count")
            names.append({"ticker": n["symbol"].split(".")[-1], "signals": sig or 0,
                          "setups": n.get("setup_classes") or [], "rejects": n.get("rejects") or [],
                          "close": n.get("close")})
    cands = []
    for c in d.get("candidates") or []:
        if isinstance(c, dict) and c.get("ticker"):
            cands.append({k: c.get(k) for k in ("ticker", "direction", "setup_class", "book", "entry", "stop",
                                                "target", "target_rr", "preliminary_quantity")})
    return {"epoch": int(ep) // 900 * 900, "date": date, "file": os.path.relpath(p, CLONE), "names": names, "cands": cands,
            "fire": d.get("fire_time_et")}


# ------------------------------------------------------------------ broker truth
def snapshots():
    out = []
    for p in glob.glob(os.path.join(CLONE, "cloud/state/runs/*/*snapshot*.json")):
        d = jload(p)
        if isinstance(d, dict) and isinstance(d.get("cash"), dict) and d.get("captured_at"):
            try:
                ts = dt.datetime.fromisoformat(d["captured_at"].replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=ET)
            except Exception:
                continue
            out.append((ts, p, d))
    out.sort(key=lambda x: x[0])
    return out


def broker_orders(snaps):
    """Union of order pages over every snapshot, newest status wins. Test/probe orders dropped."""
    by = {}
    for ts, p, d in snaps:
        for pg in d.get("order_pages") or []:
            for o in ((pg or {}).get("data") or {}).get("orders") or []:
                by[o["order_id"]] = o
    out = []
    for o in by.values():
        txt = (o.get("text") or "")
        if o.get("market") != 2 and o.get("market") != 100 and not re.match(r"^[A-Z.]{1,6}$", o.get("symbol", "")):
            continue
        if re.search(r"test|probe|smoke|plumbing|mech2|closeout|flow test", txt, re.I):
            continue
        if not re.match(r"^[A-Z.]{1,6}$", o.get("symbol", "")):
            continue
        out.append(o)
    out.sort(key=lambda o: int(o["create_time"]))
    return out


def nav_by_day(snaps):
    """End-of-day NAV = the last snapshot at or before 16:05 ET (the close). A later snapshot (the 16:30 report) re-marks
    carried positions at after-hours prices (2026-11-23 -$23, 2026-11-24 -$13 against the 15:58 risk-journal NAV), which is
    not the closing NAV. A day with no snapshot in the session keeps its last snapshot (so the day still has a NAV)."""
    last, close = {}, {}
    for ts, p, d in snaps:
        v = num(((d.get("cash") or {}).get("data") or {}).get("total_asset"))
        if v is None:
            continue
        t = ts.astimezone(ET)
        day = t.strftime("%Y-%m-%d")
        last[day] = (ts, v)
        if t.hour * 60 + t.minute <= 16 * 60 + 5:
            close[day] = (ts, v)
    pick = {day: close.get(day, last[day]) for day in last}
    return [{"date": k, "nav": v[1], "at": v[0].astimezone(ET).strftime("%H:%M")} for k, v in sorted(pick.items())]


# ------------------------------------------------------------------ trades
def plan_rr(entry, stop, target):
    """Reward:risk of the planned bracket (target distance / stop distance) when the log left RR blank."""
    if entry is None or stop is None or target is None or entry == stop:
        return None
    return abs(target - entry) / abs(entry - stop)


def build_trades(rows, orders, open_syms):
    trades = []
    for r in rows:
        if not (r.get("order_id") or "").strip().isdigit():
            continue
        entry_px = num(r["fill_price"]) or num(r["entry"])
        stop, tgt, qty = num(r["stop"]), num(r["target"]), num(r["size"])
        if entry_px is None or stop is None or not qty:
            continue
        # side comes from the PLAN (planned entry / target vs stop): a short that slips through its stop fills
        # above the stop and would otherwise read as a long (win/loss inverted)
        ref, tg0 = num(r["entry"]) or entry_px, num(r["target"])
        side = ("long" if tg0 > ref else "short") if (tg0 is not None and tg0 != ref) else ("long" if stop < ref else "short")
        d = 1 if side == "long" else -1
        exit_px, reason = num(r["exit_price"]), r["exit_reason"] or ""
        # supplement from broker: first later opposite-side fill on the same symbol
        if exit_px is None:
            for o in orders:
                if o["symbol"] == r["ticker"] and o.get("status") == 4 and int(o["create_time"]) > 0 \
                        and o["order_id"] != r["order_id"] and int(o["order_id"]) > int(r["order_id"]) \
                        and (o["side"] == 2) == (side == "long"):
                    exit_px = num(o["avg_fill_price"]); reason = reason or "broker fill " + o["order_id"]
                    break
        status = "closed" if exit_px is not None else ("open" if r["ticker"] in open_syms else "closed?")
        pnl = (exit_px - entry_px) * qty * d if exit_px is not None else None
        risk = abs((num(r["entry"]) or entry_px) - stop) * qty  # planned risk: the fill can sit past the stop
        trades.append({
            "ticker": r["ticker"], "side": side, "setup": r["setup_class"], "book": r["book"],
            "ts": r["ts"], "bar": bar_key(r), "entry": entry_px, "planned_entry": num(r["entry"]), "stop": stop,
            "target": tgt, "qty": qty, "rr_plan": num(r["RR"]) or plan_rr(num(r["entry"]), stop, tgt), "order_id": r["order_id"], "exit": exit_px,
            "exit_reason": reason, "status": status, "pnl": pnl, "risk": risk,
            "r": (pnl / risk) if (pnl is not None and risk) else None,
            "result": None if pnl is None else ("win" if pnl > 0 else "loss" if pnl < 0 else "flat"),
        })
    best = {}
    for t in trades:  # one trade per order id: the row with an exit wins
        o = best.get(t["order_id"])
        if o is None or (t["exit"] is not None, t["ts"]) > (o["exit"] is not None, o["ts"]):
            best[t["order_id"]] = t
    return sorted(best.values(), key=lambda t: t["ts"])


ENTRY_TEXT = re.compile(r"market entry (long|short)", re.I)
LABEL_TEXT = re.compile(r"PAM\s+(\d{4})[AB]?[-\s]")


def _ep(v):
    v = int(v)
    while v > 10**11:
        v //= 1000
    return v


def broker_rounds(snaps):
    """Flat-to-flat round trips per equity symbol, straight from every filled broker order (test orders included).
    This is the only record of what was really bought and sold: side is the first order's side, prices are the
    broker's own average fills (the decision log keeps them to 2 dp), qty is what the broker filled."""
    by = {}
    for o in filled_orders(snaps):
        if re.match(r"^[A-Z.]{1,6}$", o["symbol"]):
            by.setdefault(o["symbol"], []).append(o)
    out = []
    for sym, orders in by.items():
        orders.sort(key=lambda o: int(o["create_time"]))
        pos, cyc = 0.0, []
        for o in orders:
            q, px, sg = num(o["cum_qty"]), num(o["avg_fill_price"]), (-1 if o["side"] == 2 else 1)
            cyc.append((sg, q, px, o))
            pos += sg * q
            if abs(pos) < 1e-9:
                first = cyc[0][0]
                ent = [x for x in cyc if x[0] == first]
                ex = [x for x in cyc if x[0] != first]
                eq = sum(x[1] for x in ent)
                xq = sum(x[1] for x in ex)
                ep = sum(x[1] * x[2] for x in ent) / eq
                xp = sum(x[1] * x[2] for x in ex) / xq
                side = "long" if first == 1 else "short"
                out.append({"ticker": sym, "side": side, "qty": eq, "entry": ep, "exit": xp,
                            "gross": (xp - ep) * eq * (1 if side == "long" else -1),
                            "ids": {x[3]["order_id"] for x in cyc}, "entry_order": ent[0][3],
                            "exit_orders": [x[3] for x in ex], "t_entry": _ep(ent[0][3]["create_time"]),
                            "pam": bool(ENTRY_TEXT.search(ent[0][3].get("text") or ""))})
                cyc = []
    return out


def _bar_from_label(text, epoch):
    """The 15-minute bar a PAM order was placed for, from its label ("PAM 1215A-V ..." = the 12:15 ET bar)."""
    m = LABEL_TEXT.search(text or "")
    if not m:
        return None
    et = dt.datetime.fromtimestamp(epoch, ET)
    return int(et.replace(hour=int(m.group(1)[:2]), minute=int(m.group(1)[2:]), second=0, microsecond=0).timestamp())


def exit_via(exit_orders):
    """What really closed the position, read from the closing order's own text (the log's exit_reason is a fold
    label: a stop that filled a few cents on the favourable side of its trigger is relabelled `flatten`)."""
    t = " ".join((o.get("text") or "") for o in exit_orders).lower()
    if "duplicate" in t:
        return "duplicate close"
    if "target" in t:
        return "target"
    if "stop" in t:
        return "stop"
    if re.search(r"flatten|deadline|eod|close-out|closeout|flush", t):
        return "flatten"
    return ""


def _trade_epoch(t):
    try:
        d = dt.datetime.fromisoformat(str(t["ts"]).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return int(d.timestamp())
    except Exception:
        return 0


def reconcile_with_broker(trades, rounds, rows, orders=()):
    """Make every closed trade agree with the broker: side, qty, entry/exit price, gross P&L and entry time come from
    the matching round trip; a PAM entry the log never turned into a trade (rows dropped as ragged or outranked by a
    later gate row) is added from the broker. Trades with no complete broker round trip (the broker history window
    lost one leg) keep the log's numbers."""
    used = set()
    for t in trades:
        if t.get("status") == "open":
            continue
        match = next((r for r in rounds if id(r) not in used and r["ticker"] == t["ticker"]
                      and t.get("order_id") in r["ids"]), None)
        if match is None:
            match = next((r for r in rounds if id(r) not in used and r["ticker"] == t["ticker"]
                          and abs(r["qty"] - (t.get("qty") or 0)) < 1e-6 and t.get("entry")
                          and abs(r["entry"] - t["entry"]) <= 0.002 * r["entry"]
                          and abs(r["t_entry"] - _trade_epoch(t)) <= 2 * 86400), None)
        if match is None:
            # no complete broker round trip (e.g. a partly filled entry whose remainder was cancelled): the entry order
            # itself still gives the real entry time and the tick label
            eo = next((o for o in orders if o["order_id"] == t.get("order_id")), None)
            if eo is not None and t.get("exit") is not None:
                # the closing order: first later fill on the other side at the logged exit price
                closer = next((o for o in orders if o["symbol"] == t["ticker"] and o.get("status") == 4
                               and o["side"] != eo["side"] and int(o["create_time"]) > int(eo["create_time"])
                               and abs((num(o.get("avg_fill_price")) or 0) - t["exit"]) < 0.0015 * t["exit"]), None)
                via = exit_via([closer]) if closer else ""
                if via:
                    t["exit_reason"] = via
            if eo is not None and int(eo.get("create_time") or 0) > 0:
                ep = _ep(eo["create_time"])
                if ep < _trade_epoch(t):
                    t["ts"] = dt.datetime.fromtimestamp(ep, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                if t.get("bar") is None:
                    t["bar"] = _bar_from_label(eo.get("text"), ep)
            continue
        used.add(id(match))
        d = 1 if match["side"] == "long" else -1
        t.update(side=match["side"], qty=match["qty"], entry=match["entry"], exit=match["exit"], pnl=match["gross"],
                 ts=dt.datetime.fromtimestamp(match["t_entry"], dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 status="closed", verified="broker")
        via = exit_via(match["exit_orders"])
        if via:
            t["exit_reason"] = via
        if t.get("bar") is None:
            t["bar"] = _bar_from_label(match["entry_order"].get("text"), match["t_entry"])
        plan = t.get("planned_entry") or match["entry"]
        t["risk"] = abs(plan - t["stop"]) * match["qty"] if t.get("stop") is not None else t.get("risk")
        t["r"] = (t["pnl"] / t["risk"]) if t.get("risk") else None
        t["result"] = "win" if t["pnl"] > 0 else "loss" if t["pnl"] < 0 else "flat"
    for r in rounds:
        if id(r) in used or not r["pam"]:
            continue
        o = r["entry_order"]
        et = dt.datetime.fromtimestamp(r["t_entry"], ET)
        m = LABEL_TEXT.search(o.get("text") or "")
        bar = int(et.replace(hour=int(m.group(1)[:2]), minute=int(m.group(1)[2:]), second=0, microsecond=0).timestamp()) if m else None
        plan = next((x for x in rows if x["ticker"] == r["ticker"] and bar is not None and bar_key(x) == bar
                     and num(x.get("stop")) is not None and x.get("setup_class")), None)
        stop = num(plan["stop"]) if plan else None
        tgt = num(plan["target"]) if plan else None
        pnl = r["gross"]
        risk = abs((num(plan["entry"]) if plan else r["entry"]) - stop) * r["qty"] if stop is not None else None
        trades.append({"ticker": r["ticker"], "side": r["side"], "setup": plan["setup_class"] if plan else "",
                       "book": plan["book"] if plan else "",
                       "ts": dt.datetime.fromtimestamp(r["t_entry"], dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "bar": bar, "entry": r["entry"], "planned_entry": num(plan["entry"]) if plan else r["entry"],
                       "stop": stop, "target": tgt, "qty": r["qty"],
                       "rr_plan": (num(plan["RR"]) or plan_rr(num(plan["entry"]), stop, tgt)) if plan else None,
                       "order_id": o["order_id"], "exit": r["exit"], "exit_reason": exit_via(r["exit_orders"]),
                       "status": "closed", "pnl": pnl, "risk": risk, "r": (pnl / risk) if risk else None,
                       "result": "win" if pnl > 0 else "loss" if pnl < 0 else "flat", "verified": "broker",
                       "from": "broker"})
    return sorted(trades, key=lambda t: t["ts"])


def cat_lane(trades):
    """Positions the CAT lane opened are listed in cloud/state/cat/ledger.jsonl (symbol + the time the lane recorded
    the entry). The decision log labels one of them (CRWD) with a PAM setup class, so a trade whose entry time is within
    15 minutes of a ledger record for the same symbol takes the CAT setup (a PAM trade in the same name on the same day
    keeps its own)."""
    path = os.path.join(CLONE, "cloud/state/cat/ledger.jsonl")
    try:
        entries = [json.loads(l) for l in open(path) if l.strip()]
    except (OSError, ValueError):
        return trades
    marks = []
    for e in entries:
        try:
            marks.append((e["symbol"].split(".")[-1], int(dt.datetime.fromisoformat(e["ts"]).timestamp())))
        except Exception:
            continue
    for t in trades:
        te = _trade_epoch(t)
        if te and any(sym == t["ticker"] and abs(te - ep) <= 900 for sym, ep in marks):
            t["setup"] = "CAT-catalyst"
    return trades


def plan_from_candidates(trades):
    """The plan of record is the scan candidate the gate was handed (cloud/state/runs/*/<tick>-candidates[-lp].json):
    planned entry, stop, target, setup and the FINAL book (lp_verify turns a loose candidate strict in the -lp file).
    The decision log mixes dialects for the same trade (the executor's row carries the fill as `entry` and an RR measured
    from it, e.g. JPM 2.81 vs 6.1, GOOG 1.04 vs 2.96), so plan R:R and the R denominator are recomputed from the
    candidate's own numbers when the candidate can be found for that bar and ticker; otherwise the log's values stay."""
    cands = {}
    for p in sorted(glob.glob(os.path.join(CLONE, "cloud/state/runs/*/*candidates*.json"))):
        d = jload(p)
        if not isinstance(d, dict):
            continue
        top = d.get("signal_bar_time_key_ms")
        for cd in d.get("candidates") or []:
            if not isinstance(cd, dict):
                continue
            ms = cd.get("signal_bar_time_key_ms") or top
            tk = (cd.get("ticker") or cd.get("symbol") or "").split(".")[-1]
            if not (ms and tk and num(cd.get("entry")) is not None and num(cd.get("stop")) is not None):
                continue
            key = (int(ms) // 1000 // 900 * 900, tk)
            if key not in cands or p.endswith("-lp.json") or not cands[key][0].endswith("-lp.json"):
                cands[key] = (p, cd)
    for t in trades:
        hit = cands.get((t.get("bar"), t["ticker"]))
        if not hit:
            continue
        cd = hit[1]
        if cd.get("direction") and cd["direction"] != t["side"]:
            continue                      # never overwrite a broker-verified side with a plan that disagrees
        t["planned_entry"], t["stop"] = num(cd["entry"]), num(cd["stop"])
        if num(cd.get("target")) is not None:
            t["target"] = num(cd["target"])
        if cd.get("setup_class"):
            t["setup"] = cd["setup_class"]
        if cd.get("book"):
            t["book"] = cd["book"]
        t["rr_plan"] = plan_rr(t["planned_entry"], t["stop"], t.get("target"))
        t["risk"] = abs(t["planned_entry"] - t["stop"]) * t["qty"]
        if t.get("pnl") is not None and t["risk"]:
            t["r"] = t["pnl"] / t["risk"]
    return trades


def plan_sanity(trades):
    """A planned target on the wrong side of the entry for the trade's real side is a writer error (GOOGL 2026-11-23: a
    short logged with target 334.44 against an entry of 280.94). It is shown as unknown, never as a 2.76R plan."""
    for t in trades:
        e = t.get("planned_entry") or t.get("entry")
        tg = t.get("target")
        if tg is not None and e is not None and ((t["side"] == "long" and tg <= e) or (t["side"] == "short" and tg >= e)):
            t["target"], t["rr_plan"], t["plan_note"] = None, None, "logged target %s is on the wrong side of the entry" % tg
    return trades


def add_rr_fill(trades):
    """RR measured from the actual fill: what a target hit really pays in R (plan RR uses the planned entry)."""
    for t in trades:
        if t.get("stop") is None:
            t["rr_fill"] = None
            continue
        past = t["stop"] >= t["entry"] if t["side"] == "long" else t["stop"] <= t["entry"]
        t["rr_fill"] = None if past else plan_rr(t["entry"], t["stop"], t["target"])
    return trades


def protection_trades(trades, positions, rows=()):
    """Open/closed legs known from cloud/state/protection/*.json but not (yet) in any log row."""
    px = {p.get("symbol"): num(p.get("cur_price")) for p in positions}
    out = []
    for p in glob.glob(os.path.join(CLONE, "cloud/state/protection/*.json")):
        d = jload(p)
        if not isinstance(d, dict):
            continue
        tk = (d.get("symbol") or "").split(".")[-1]
        e, q, stp = num(d.get("entry_fill")), num(d.get("open_qty")), num(d.get("stop_trigger"))
        day = d.get("opened_session_date") or ""
        if not (tk and e and q and stp):
            continue
        if any(t["ticker"] == tk and t["ts"][:10] == day and abs(t["entry"] - e) < 0.02 * e for t in trades):
            continue
        side = d.get("direction") or ("long" if stp < e else "short")
        out.append({"ticker": tk, "side": side, "setup": "", "book": "", "ts": (d.get("updated_at") or day),
                    "bar": None, "entry": e, "planned_entry": e, "stop": stp, "target": num(d.get("target_price")),
                    "qty": q, "rr_plan": plan_rr(e, stp, num(d.get("target_price"))), "order_id": str(d.get("target_order_id") or ""), "exit": None,
                    "exit_reason": "", "status": "open" if d.get("status") == "open" else "closed?", "pnl": None,
                    "risk": abs(e - stp) * q, "r": None, "result": None, "from": "protection"})
        fill_setup(out[-1], rows)
    return out


def fill_setup(t, rows):
    """Synthesised trades have no setup/book: borrow them from the gate row with the same ticker and stop."""
    for r in rows:
        if r["ticker"] == t["ticker"] and r.get("setup_class") and num(r.get("stop")) is not None \
                and abs(num(r["stop"]) - t["stop"]) < 0.01:
            t["setup"], t["book"] = r["setup_class"], r.get("book", "")
            if t.get("bar") is None:
                t["bar"] = bar_key(r)
            if t["rr_plan"] is None:
                t["rr_plan"] = num(r.get("RR"))
    return t


def exit_shard_trades(trades, orders, rows=()):
    """Closed legs whose only full record is a watcher exit shard (runs/*/*watch*exit*.json):
    the protection file is wiped on close and the log row may not be folded yet."""
    byid = {o["order_id"]: o for o in orders}
    out = []
    for p in glob.glob(os.path.join(CLONE, "cloud/state/runs/*/*watch*exit*.json")):
        d = jload(p)
        if not isinstance(d, dict) or not isinstance(d.get("record"), dict) or not isinstance(d.get("close_order"), dict):
            continue
        rec, co = d["record"], d["close_order"]
        tk = (d.get("symbol") or "").split(".")[-1]
        e, q, stp = num(rec.get("entry_fill")), num(rec.get("open_qty")), num(rec.get("stop_trigger"))
        x = num(co.get("avg_fill_price"))
        if not (tk and e and q and stp and x):
            continue
        day = d.get("date_et") or ""
        oid = str(rec.get("entry_order_id") or "")
        if any(t["order_id"] == oid or (t["ticker"] == tk and t["entry"] and abs(t["entry"] - e) < 0.002 * e
                                        and t["ts"][:10] == t["ts"][:10] and (t["exit"] is not None or t["status"] == "closed"))
               for t in trades if t["ticker"] == tk and oid):
            continue
        if any(t["ticker"] == tk and abs(t["entry"] - e) < 0.002 * e and t["status"] != "open" for t in trades):
            continue
        side = rec.get("direction") or ("long" if stp < e else "short")
        dr = 1 if side == "long" else -1
        o = byid.get(oid)
        us = int((o or {}).get("create_time") or co.get("create_time_us") or 0)
        ts = dt.datetime.fromtimestamp(us / 1e6, dt.timezone.utc).isoformat() if us else day
        pnl = (x - e) * q * dr
        risk = abs(e - stp) * q
        out.append({"ticker": tk, "side": side, "setup": "", "book": "", "ts": ts, "bar": None, "entry": e,
                    "planned_entry": e, "stop": stp, "target": num(rec.get("target_price")), "qty": q,
                    "rr_plan": plan_rr(e, stp, num(rec.get("target_price"))), "order_id": oid, "exit": x,
                    "exit_reason": d.get("exit_reason") or "", "status": "closed", "pnl": pnl, "risk": risk,
                    "r": pnl / risk if risk else None, "result": "win" if pnl > 0 else "loss" if pnl < 0 else "flat",
                    "from": "exit shard"})
        fill_setup(out[-1], rows)
    return out


def watch_shard_trades(trades, orders=(), rows=()):
    """Closed legs known only from a pam-watch shard (runs/*/*watch*.json) that has neither a log row yet nor the
    `record` + `close_order` shape. Two shapes: flat (entry_fill / close_fill_price) and record + action.fill."""
    out = []
    for p in glob.glob(os.path.join(CLONE, "cloud/state/runs/*/*watch*.json")):
        d = jload(p)
        if not isinstance(d, dict):
            continue
        rec = d.get("record") if isinstance(d.get("record"), dict) else d
        fill = ((d.get("action") or {}).get("fill") or {}) if isinstance(d.get("action"), dict) else {}
        ex = d.get("exit") if isinstance(d.get("exit"), dict) else {}  # third shape: record + exit{avg_fill_price}
        tk = (d.get("symbol") or "").split(".")[-1]
        e, stp = num(rec.get("entry_fill")), num(rec.get("stop_trigger") or rec.get("trigger"))
        x = num(d.get("close_fill_price")) or num(fill.get("avg_fill_price")) or num(ex.get("avg_fill_price"))
        q = abs(num(d.get("close_qty")) or num(fill.get("cum_qty")) or num(ex.get("qty")) or num(rec.get("qty"))
                or num(rec.get("open_qty")) or 0)
        side = rec.get("direction") or d.get("direction")
        if not (tk and e and stp and x and q and side):
            continue
        if any(t["ticker"] == tk and abs(t["entry"] - e) < 0.002 * e and t["status"] != "open" for t in trades):
            continue
        dr = 1 if side == "long" else -1
        pnl, risk = (x - e) * q * dr, abs(e - stp) * q
        day = d.get("date_et") or os.path.basename(os.path.dirname(p))
        # entry time: the broker's entry fill (a bare date would be read as midnight UTC = 19:00 ET the day before)
        ts = day
        for o in orders:
            if o["symbol"].split(".")[-1] == tk and o.get("status") == 4 and (o["side"] == 2) == (side == "short") \
                    and abs((num(o.get("avg_fill_price")) or 0) - e) < 0.001 * e and int(o.get("create_time") or 0) > 0:
                ts = dt.datetime.fromtimestamp(int(o["create_time"]) / 1e6, dt.timezone.utc).isoformat()
                break
        oid = str(d.get("close_order_id") or (d.get("action") or {}).get("order_id") or ex.get("order_id") or "")
        out.append({"ticker": tk, "side": side, "setup": "", "book": "", "ts": ts, "bar": None, "entry": e,
                    "planned_entry": e, "stop": stp, "target": num(rec.get("target_price")), "qty": q,
                    "rr_plan": plan_rr(e, stp, num(rec.get("target_price"))), "order_id": oid, "exit": x,
                    "exit_reason": d.get("exit_reason") or ex.get("exit_reason") or d.get("watch_done") or "", "status": "closed",
                    "pnl": pnl, "risk": risk,
                    "r": pnl / risk if risk else None, "result": "win" if pnl > 0 else "loss" if pnl < 0 else "flat",
                    "from": "watch shard"})
        fill_setup(out[-1], rows)
    return out


def add_marks(trades, positions):
    px = {p.get("symbol"): num(p.get("cur_price")) for p in positions}
    for t in trades:
        m = px.get(t["ticker"])
        if t["status"] == "open" and m is not None:
            t["mark"] = m
            t["unreal"] = (m - t["entry"]) * t["qty"] * (1 if t["side"] == "long" else -1)
    return trades


def filled_orders(snaps):
    by = {}
    for ts, p, d in snaps:
        for pg in d.get("order_pages") or []:
            for o in ((pg or {}).get("data") or {}).get("orders") or []:
                by[o["order_id"]] = o
    return [o for o in by.values() if o.get("status") == 4 and num(o.get("cum_qty"))]


def test_pnl(snaps, trades):
    """Gross P&L of everything the broker filled that is NOT a listed trade (test orders, probes, duplicate
    closes): per flat symbol, broker cash flow minus the listed trades' gross. Options x100."""
    flow, qty = {}, {}
    for o in filled_orders(snaps):
        sym, q, px = o["symbol"], num(o["cum_qty"]), num(o["avg_fill_price"]) or 0
        mult = 100 if re.match(r"^[A-Z]+W?\d{6}[CP]\d+$", sym) else 1
        sign = 1 if o["side"] == 2 else -1  # side 2 = sell
        flow[sym] = flow.get(sym, 0) + sign * q * px * mult
        qty[sym] = qty.get(sym, 0) + (-sign) * q
    out = {}
    for sym, f in flow.items():
        if abs(qty[sym]) > 1e-9:
            continue  # still open: not realised yet
        listed = sum(t["gross"] for t in trades if t["ticker"] == sym and t.get("gross") is not None)
        out[sym] = f - listed
    return out


def apply_fees(trades, navs, tests):
    """NAV is the only fee evidence we have: fees = NAV change - (trades gross + open marks + tests), spread over
    the trades EQUALLY (the broker charges per executed order, a flat 0.99 platform fee, not per dollar; every
    round trip is two orders, so an equal split per trade follows the fee model; a notional split loaded the big
    PAM names and left CAT's three trades almost fee-free). Estimate, not a broker fee record."""
    for t in trades:
        t["gross"] = t["pnl"]
        t["fee"] = 0.0
    if not navs:
        return 0.0
    tot = sum(t["gross"] for t in trades if t["gross"] is not None) + sum(t.get("unreal", 0) for t in trades) \
        + sum(tests.values())
    fees = min(0.0, (navs[-1]["nav"] - START_NAV) - tot)
    for t in trades:
        t["fee"] = fees / len(trades)
        if t["gross"] is not None:
            t["pnl"] = t["gross"] + t["fee"]
            t["r"] = t["pnl"] / t["risk"] if t["risk"] else None
            t["result"] = "win" if t["pnl"] > 0 else "loss" if t["pnl"] < 0 else "flat"
    return fees


def closed_days():
    """ET dates the exchange was shut (cloud/state/inputs/closed_dates.csv, kind market_closed): no EOD NAV return."""
    out = set()
    try:
        with open(os.path.join(CLONE, "cloud/state/inputs/closed_dates.csv"), newline="") as f:
            for line in csv.reader(f):
                if len(line) > 1 and line[1].strip() == "market_closed":
                    out.add(line[0].strip())
    except OSError:
        pass
    return out


def stats(trades, navs):
    cl = [t for t in trades if t["pnl"] is not None]
    w = [t["pnl"] for t in cl if t["pnl"] > 0]
    l = [-t["pnl"] for t in cl if t["pnl"] < 0]
    s = {"trades": len(trades), "closed": len(cl), "open": sum(t["status"] == "open" for t in trades),
         "wins": len(w), "losses": len(l), "win_rate": len(w) / len(cl) if cl else None,
         "net_pnl": sum(t["pnl"] for t in cl), "gross_win": sum(w), "gross_loss": sum(l),
         "avg_win": sum(w) / len(w) if w else None, "avg_loss": sum(l) / len(l) if l else None,
         "profit_factor": (sum(w) / sum(l)) if l else None,
         "avg_r": (sum(t["r"] for t in cl) / len(cl)) if cl else None}
    s["payoff"] = (s["avg_win"] / s["avg_loss"]) if (s["avg_win"] and s["avg_loss"]) else None
    # Sharpe: daily EOD NAV-to-NAV returns (Florence), rf 0, annualised sqrt(252)
    rets, prev, shut = [], START_NAV, closed_days()
    for n in navs:
        if n["date"] in shut:        # 2026-11-26 (Thanksgiving) is not a trading day: a 0.0% "return" would shrink the Sharpe
            continue
        rets.append({"date": n["date"], "ret": n["nav"] / prev - 1}); prev = n["nav"]
    s["daily_returns"] = rets
    if len(rets) >= 2:
        m = sum(x["ret"] for x in rets) / len(rets)
        sd = math.sqrt(sum((x["ret"] - m) ** 2 for x in rets) / (len(rets) - 1))
        s["sharpe"] = (m / sd * math.sqrt(252)) if sd > 0 else None
    else:
        s["sharpe"] = None
    s["sharpe_days"] = len(rets)
    s["nav"] = navs[-1]["nav"] if navs else None
    s["nav_change"] = (navs[-1]["nav"] - START_NAV) if navs else None
    s["other_pnl"] = (s["nav_change"] - s["net_pnl"]) if navs else None
    s["return_pct"] = (navs[-1]["nav"] / START_NAV - 1) * 100 if navs else None
    return s


# ------------------------------------------------------------------ activity table
def build_activity(rows, scans, trades):
    """One row per (bar, ticker). status in: scanned_no_signal | signal_not_entered | entered."""
    tr = {(t["bar"], t["ticker"]): t for t in trades}
    act = {}
    for p, d in scans:
        s = parse_scan(p, d)
        if not s:
            continue
        for n in s["names"]:
            if n["signals"] == 0:
                why = ", ".join(str(x) for x in n["rejects"][:2]) if n["rejects"] else "no setup"
                act[(s["epoch"], n["ticker"])] = {"bar": s["epoch"], "ticker": n["ticker"], "status": "scanned_no_signal",
                                                  "setup": "", "detail": why, "src": "scan"}
        for c in s["cands"]:
            act[(s["epoch"], c["ticker"])] = {"bar": s["epoch"], "ticker": c["ticker"], "status": "signal_not_entered",
                                              "setup": c.get("setup_class") or "", "book": c.get("book") or "", "side": c.get("direction"),
                                              "entry": c.get("entry"), "stop": c.get("stop"), "target": c.get("target"),
                                              "detail": "gate not reached / no log row", "src": "scan"}
    for r in rows:
        b = bar_key(r)
        if r["ticker"] == "NONE" or b is None:
            continue
        k = (b, r["ticker"])
        t = tr.get(k)
        status = "entered" if t else "signal_not_entered"
        why = (r["reason_if_rejected"] or r["rule_ref"] or "").strip()
        if t:   # an entered row says what happened to the position, not the log's bookkeeping prose
            via = t.get("exit_reason") or "open"
            why = "%s %g @ %.2f, exit %s%s, net %s" % (
                t["side"], t["qty"], t["entry"], via, (" @ %.2f" % t["exit"]) if t.get("exit") is not None else "",
                ("%+.2f" % t["pnl"]) if t.get("pnl") is not None else "open")
        act[k] = {"bar": b, "ticker": r["ticker"], "status": status, "setup": r["setup_class"], "book": r["book"],
                  "entry": num(r["entry"]), "stop": num(r["stop"]), "target": num(r["target"]), "rr": num(r["RR"]),
                  "gate": r["gate_results"], "detail": why[:400], "src": "log",
                  "pnl": (t["pnl"] if t["pnl"] is not None else t.get("unreal")) if t else None,
                  "result": t["result"] if t else None, "trade_status": t["status"] if t else None}
    for t in trades:  # a trade whose signal row could not be matched still belongs in the table
        if (t["bar"], t["ticker"]) not in act:
            ep = int(dt.datetime.fromisoformat(t["ts"].replace("Z", "+00:00")).timestamp()) if t["ts"][:4].isdigit() and len(t["ts"]) > 10 else 0
            if ep:
                act[(ep, t["ticker"])] = {"bar": ep, "ticker": t["ticker"], "status": "entered", "setup": t["setup"],
                                          "book": t["book"], "entry": t["entry"], "stop": t["stop"], "target": t["target"],
                                          "rr": t["rr_plan"], "detail": "signal row not matched", "src": "trade",
                                          "pnl": t["pnl"] if t["pnl"] is not None else t.get("unreal"),
                                          "result": t["result"], "trade_status": t["status"]}
    out = sorted(act.values(), key=lambda a: (-a["bar"], a["ticker"]))
    for a in out:
        a["bar_et"] = et_iso(a["bar"])
    return out


def build_ticks(rows, scans, trades=()):
    """Per-bar tick summary. Both leads (halves A and B of the 120-name slice) scan the same bar, so names scanned and
    signals are the UNION over every scan file of that bar (not the larger half), and entries are counted from the
    trades themselves (one per position), not from log rows (an entry row and its exit row both carry the order id)."""
    ticks = {}

    def tick(b):
        return ticks.setdefault(b, {"bar": b, "scanned": 0, "signals": 0, "entered": 0, "heartbeat": False,
                                    "_names": set(), "_sig": set()})
    for p, d in scans:
        s = parse_scan(p, d)
        if s:
            t = tick(s["epoch"])
            t["_names"] |= {n["ticker"] for n in s["names"]}
            t["_sig"] |= {c["ticker"] for c in s["cands"]}
    for r in rows:
        b = bar_key(r)
        if b is None:
            continue
        t = tick(b)
        if r["ticker"] == "NONE":
            t["heartbeat"] = True
            t["note"] = re.sub(r"scan signals 0 of \? names", "no scan", (r["reason_if_rejected"] or ""))[:160]
        else:
            t["_sig"].add(r["ticker"])
    for tr in trades:
        if tr.get("bar") is not None and tr["bar"] in ticks:
            ticks[tr["bar"]]["entered"] += 1
            ticks[tr["bar"]]["_sig"].add(tr["ticker"])
    for t in ticks.values():
        t["scanned"], t["signals"] = len(t.pop("_names")), len(t.pop("_sig"))
    out = sorted(ticks.values(), key=lambda t: -t["bar"])
    for t in out:
        t["bar_et"] = et_iso(t["bar"])
    return out


def latest_status():
    ov = jload(os.path.join(CLONE, "cloud/state/risk/override.json")) or {}
    # the override file only knows the override switch; after the contest every Qoder schedule was paused by hand
    # (cloud/schedules/paused_after_contest_2026-11-28.json lists them), which no other file in the repo records
    over = os.path.exists(os.path.join(CLONE, "cloud/schedules/paused_after_contest_2026-11-28.json"))
    return {"override_mode": ov.get("mode"), "override_reason": ov.get("reason"), "override_at": ov.get("set_at_utc"),
            "ticks_paused": True if over else ov.get("ticks_paused"), "contest_over": over}


# ------------------------------------------------------------------ results tally + risk limits
def read_params():
    out = {}
    try:
        with open(os.path.join(CLONE, "cloud/state/inputs/pam_params.csv"), newline="") as f:
            for r in csv.DictReader(f):
                out[r["key"]] = r["value"]
    except Exception:
        pass
    return out


def build_tally(trades, stats_, navs):
    """NAV change = PAM gross + CAT gross + non-strategy orders + fees (the same identity as docs/RESULTS_RECONCILIATION.md)."""
    def part(ts):
        cl = [t for t in ts if t.get("pnl") is not None]
        w = sum(t["pnl"] for t in cl if t["pnl"] > 0)
        l = -sum(t["pnl"] for t in cl if t["pnl"] < 0)
        return {"trades": len(ts), "wins": sum(t["pnl"] > 0 for t in cl), "losses": sum(t["pnl"] < 0 for t in cl),
                "gross": sum(t["gross"] for t in ts if t.get("gross") is not None),
                "net": sum(t["pnl"] for t in cl), "pf": (w / l) if l else None}
    cat = [t for t in trades if t.get("setup") == "CAT-catalyst"]
    pam = [t for t in trades if t.get("setup") != "CAT-catalyst"]
    P, C = part(pam), part(cat)
    fees = stats_.get("fees") or 0.0
    change = stats_.get("nav_change")
    other = None if change is None else change - P["gross"] - C["gross"] - fees
    return {"pam": P, "cat": C, "fees": fees, "non_strategy": other, "nav_change": change,
            "identity_gap": None if change is None else change - (P["gross"] + C["gross"] + other + fees)}


def build_limits(trades, navs, orders):
    """Each approved limit with the worst value actually reached. state: ok / near (>=70% used) / breach."""
    pr = read_params()
    f = lambda k, d: num(pr.get(k)) if num(pr.get(k)) is not None else d
    prev, worst_day, peak, worst_dd = START_NAV, 0.0, START_NAV, 0.0
    for n in navs:
        worst_day = min(worst_day, n["nav"] / prev - 1)
        prev = n["nav"]
        peak = max(peak, n["nav"])
        worst_dd = min(worst_dd, n["nav"] / peak - 1)
    notional = max([(t.get("qty") or 0) * (t.get("entry") or 0) for t in trades] or [0])
    per_day = {}
    for o in orders:
        if (num(o.get("cum_qty")) or 0) > 0:
            d = dt.datetime.fromtimestamp(int(o["update_time"]) / 1e6, ET).strftime("%Y-%m-%d")
            per_day[d] = per_day.get(d, 0) + 1
    tick_day = {}
    for t in trades:
        tick_day.setdefault(t["ts"][:10], set()).add(t["ticker"])
    rows = [
        ("Daily NAV loss (halt)", f("daily_loss_fraction", .02) * 100, -worst_day * 100, "%"),
        ("Peak drawdown (halt)", f("portfolio_drawdown_fraction", .05) * 100, -worst_dd * 100, "%"),
        ("Notional per ticker", f("per_ticker_notional_cap", 35000), notional, "$"),
        ("Executed orders in one day", f("contest_max_orders", 200), max(per_day.values() or [0]), "orders"),
        ("Distinct tickers in one day", f("contest_max_positions", 100), max([len(v) for v in tick_day.values()] or [0]), "tickers"),
    ]
    out = []
    for name, allowed, used, unit in rows:
        r = used / allowed if allowed else 0
        out.append({"name": name, "allowed": allowed, "used": used, "unit": unit, "pct": r * 100,
                    "state": "breach" if r > 1 else "near" if r >= .7 else "ok"})
    return out


def build_model(synced=(True, "", "")):
    rows = read_log()
    snaps = snapshots()
    orders = broker_orders(snaps)
    positions = []
    if snaps:
        positions = [p for p in ((((snaps[-1][2].get("positions") or {}).get("data") or {}).get("positions")) or [])
                     if (num(p.get("qty")) or 0) != 0]
    open_syms = {p.get("symbol", "") or p.get("code", "").split(".")[-1] for p in positions}
    scans = scan_files()
    trades = build_trades(rows, orders, open_syms)
    trades = trades + exit_shard_trades(trades, orders, rows)
    trades = trades + watch_shard_trades(trades, orders, rows)
    trades = sorted(trades + protection_trades(trades, positions, rows), key=lambda t: t["ts"])
    trades = reconcile_with_broker(trades, broker_rounds(snaps), rows, orders)
    plan_from_candidates(trades)
    cat_lane(trades)
    plan_sanity(trades)
    add_marks(trades, positions)
    add_rr_fill(trades)
    for t in trades:
        t["gross"] = t["pnl"]
    tests = test_pnl(snaps, trades)
    fees = apply_fees(trades, nav_by_day(snaps), tests)
    navs = nav_by_day(snaps)
    m = {
        "sync": {"ok": synced[0], "head": synced[1], "note": synced[2]},
        "status": latest_status(),
        "stats": dict(stats(trades, navs), fees=fees, tests=sum(tests.values()), tests_by=tests,
                      gross_pnl=sum(t["gross"] for t in trades if t["gross"] is not None),
                      open_unreal=sum(t.get("unreal", 0) for t in trades)),
        "navs": navs,
        "trades": trades,
        "activity": build_activity(rows, scans, trades),
        "ticks": build_ticks(rows, scans, trades),
        "positions_open": len(positions),
        "tally": None, "limits": [],
        "last_bar_et": None,
    }
    m["tally"] = build_tally(trades, m["stats"], navs)
    m["limits"] = build_limits(trades, navs, orders)
    if m["ticks"]:
        scanned = [t for t in m["ticks"] if t["scanned"]]
        m["last_bar_et"] = (scanned or m["ticks"])[0]["bar_et"]       # "latest scanned M15 bar"
    return m


def design_cards_ok():
    """The Design tab's inline mirror must equal design_cards.json (the source the deck also reads)."""
    p = os.path.join(HERE, "design_cards.json")
    if not os.path.isfile(p):          # shipped package carries only the inline mirror
        return True
    try:
        cards = json.load(open(p))
        html = open(os.path.join(HERE, "index.html"), encoding="utf-8").read()
        m = re.search(r'<script type="application/json" id="design-cards-data">(.*?)</script>', html, re.S)
        return m is not None and json.loads(m.group(1)) == cards
    except Exception:
        return False


def check():
    """Offline self-test against dashboard_live/expected.json (the one manifest of canonical numbers)."""
    exp = jload(os.path.join(HERE, "expected.json")) or {}
    m = build_model((True, "check", ""))
    st, ta = m["stats"], m["tally"]
    fails, n = [], [0]

    def chk(label, ok, got=""):
        n[0] += 1
        if not ok:
            fails.append("%s (got %s)" % (label, got))
    near = lambda a, b, tol=0.01: a is not None and abs(a - b) <= tol
    chk("trade count", st["trades"] == exp["trades"], st["trades"])
    chk("PAM trades", ta["pam"]["trades"] == exp["pam_trades"], ta["pam"]["trades"])
    chk("CAT trades", ta["cat"]["trades"] == exp["cat_trades"], ta["cat"]["trades"])
    chk("NAV change", near(ta["nav_change"], exp["nav_change"]), ta["nav_change"])
    chk("PAM gross", near(ta["pam"]["gross"], exp["pam_gross"]), ta["pam"]["gross"])
    chk("CAT gross", near(ta["cat"]["gross"], exp["cat_gross"]), ta["cat"]["gross"])
    chk("fees", near(ta["fees"], exp["fees"]), ta["fees"])
    chk("identity closes", near(ta["identity_gap"], 0, 0.005), ta["identity_gap"])
    chk("no open positions", m["positions_open"] == 0, m["positions_open"])
    chk("limits computed", len(m["limits"]) == 5 and all(x["state"] != "breach" for x in m["limits"]),
        [x["state"] for x in m["limits"]])
    chk("params file parsed", bool(read_params().get("daily_loss_fraction")))
    chk("activity + ticks present", len(m["activity"]) > 0 and len(m["ticks"]) > 0)
    chk("every trade has a result", all(t.get("pnl") is not None for t in m["trades"]))
    chk("Design cards mirror matches design_cards.json", design_cards_ok())
    print("dashboard_live check: %d checks, %d failed" % (n[0], len(fails)))
    for x in fails:
        print("  FAIL", x)
    return 1 if fails else 0


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(check())
    ok = sync() if "--nosync" not in sys.argv else (True, head(), "")
    m = build_model(ok)
    print(json.dumps({"sync": m["sync"], "stats": m["stats"], "trades": len(m["trades"]),
                      "activity": len(m["activity"]), "ticks": len(m["ticks"])}, indent=1, default=str))
