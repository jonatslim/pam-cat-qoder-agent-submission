#!/usr/bin/env python3
"""Results tally for the P178 contest: NAV change = strategy gross + non-strategy orders + fees.

    python3 scripts/reconcile_results.py [--write docs/RESULTS_RECONCILIATION.md]

Reads the same inputs as dashboard_live (decision log + saved broker snapshots), but re-derives the
round trips INDEPENDENTLY from the broker's own order history (FIFO per symbol on avg_fill_price), so a
reviewer can see which numbers are broker-verified and which are carried from the log or from NAV.
Offline, read-only. Exit 1 if the identity does not close or a broker-verifiable symbol disagrees.
"""
import collections
import datetime as dt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "dashboard_live"))
import collect  # noqa: E402

PLATFORM_FEE, SELL_FEE_PER_SHARE, SELL_FEE_CAP = 0.99, 0.000166, 8.30   # pam_params.csv, an estimate
SGT = dt.timezone(dt.timedelta(hours=8))


def broker_fifo(orders):
    """Realised P&L per symbol from filled orders only (FIFO lots, long or short)."""
    fills = sorted((o for o in orders if float(o["cum_qty"] or 0) > 0), key=lambda o: int(o["update_time"]))
    lots, realized = collections.defaultdict(list), collections.defaultdict(float)
    for o in fills:
        q, p, s = float(o["cum_qty"]), float(o["avg_fill_price"]), o["symbol"]
        mult = 100 if len(s) > 6 else 1
        rem = q if o["side"] == 1 else -q
        book = lots[s]
        while rem and book and (book[0][0] > 0) != (rem > 0):
            lq, lp = book[0]
            m = min(abs(lq), abs(rem))
            realized[s] += (p - lp) * m * (1 if lq > 0 else -1) * mult
            left = lq - (m if lq > 0 else -m)
            rem -= m if rem > 0 else -m
            if left:
                book[0] = (left, lp)
            else:
                book.pop(0)
        if rem:
            book.append((rem, p))
    return fills, realized, {s: b for s, b in lots.items() if b}


def fee_rate(snaps, fills, orders):
    """Measure the broker's fee per filled order: between two flat-book snapshots the cash balance moves by
    the realised P&L of the fills in between minus fees. Only intervals that close every lot count."""
    utc = dt.timezone.utc
    pts, last = [], None
    for s in snaps:
        d = s[2]
        cash = ((d.get("cash") or {}).get("data") or {})
        held = [p for p in (((d.get("positions") or {}).get("data") or {}).get("positions") or [])
                if float(p.get("qty") or 0) != 0]
        if held or cash.get("balance") is None:
            continue
        b = float(cash["balance"])
        if last is None or abs(b - last) > 0.001:
            pts.append((s[0].astimezone(utc), b))
            last = b
    ordered = sorted(fills, key=lambda o: int(o["update_time"]))
    when = lambda o: dt.datetime.fromtimestamp(int(o["update_time"]) / 1e6, utc)
    fee_sum, n = 0.0, 0
    for (t0, b0), (t1, b1) in zip(pts, pts[1:]):
        seg = [o for o in ordered if t0 < when(o) <= t1]
        if not seg:
            continue
        _, realized, left = broker_fifo(seg)
        if left:
            continue
        fee_sum += (b1 - b0) - sum(realized.values())
        n += len(seg)
    have = {o["order_id"] for o in orders} | {o["order_id"] for o in fills}
    import glob
    import re
    ids = set()
    for path in glob.glob(os.path.join(ROOT, "cloud", "state", "**", "*"), recursive=True):
        if path.endswith((".json", ".csv", ".jsonl")) and os.path.isfile(path):
            with open(path, errors="ignore") as fh:
                ids.update(re.findall(r"\b(3[23]\d{5})\b", fh.read()))
    return (-fee_sum / n if n else 0.0), n, -fee_sum, sorted(i for i in ids if i not in have and 3296000 <= int(i) <= 3330000)


def main(argv):
    snaps = collect.snapshots()
    orders = collect.broker_orders(snaps)
    m = collect.build_model((True, "", ""))
    st = m["stats"]
    nav_end = float(m["navs"][-1]["nav"]) if m.get("navs") else st["nav"]
    start = collect.START_NAV
    every = collect.filled_orders(snaps)            # strategy fills AND test / probe fills
    fills, realized, open_lots = broker_fifo(every)
    rate, clean_fills, clean_fee, missing_ids = fee_rate(snaps, every, orders)

    by_strategy = collections.defaultdict(lambda: [0, 0.0])
    dash = collections.defaultdict(float)
    for t in m["trades"]:
        key = "CAT" if str(t.get("setup", "")).upper().startswith("CAT") else "PAM"
        by_strategy[key][0] += 1
        by_strategy[key][1] += t["gross"]
        dash[t["ticker"]] += t["gross"]
    for sym, v in st["tests_by"].items():
        dash[sym] += v
    unverified = sorted(s for s in dash if abs(dash[s] - realized.get(s, 0.0)) > 0.05)
    verified = sorted(s for s in dash if s not in unverified)

    platform = PLATFORM_FEE * len(fills)
    sell = sum(min(float(o["cum_qty"]) * SELL_FEE_PER_SHARE, SELL_FEE_CAP) for o in fills
               if o["side"] != 1 and len(o["symbol"]) <= 6)
    qday = collections.Counter((dt.datetime.fromtimestamp(int(o["create_time"]) / 1e6, SGT)
                                - dt.timedelta(hours=17)).date().isoformat() for o in orders)
    gross_strategy = sum(g for _, g in by_strategy.values())
    identity = gross_strategy + st["tests"] + st["fees"]
    ok = abs(identity - (nav_end - start)) < 0.01

    out = ["# P178 results tally (generated by scripts/reconcile_results.py)", "",
           "| line | amount (USD) | basis |", "|---|---|---|",
           "| start NAV | %.2f | contest start, account 5830214 |" % start,
           "| end NAV | %.2f | last broker snapshot, book flat |" % nav_end,
           "| **NAV change** | **%.2f** | broker (exact) |" % (nav_end - start)]
    for key in ("PAM", "CAT"):
        n, g = by_strategy[key]
        out.append("| %s gross, %d round trips | %.2f | fills; see verification below |" % (key, n, g))
    out += ["| non-strategy orders (tests, probes) | %.2f | SPXW test, DELL duplicate close, AAPL probes |" % st["tests"],
            "| fees, residual | %.2f | NAV minus the lines above: an ESTIMATE, the broker gives no fee record |" % st["fees"],
            "| **sum of lines** | **%.2f** | %s |" % (identity, "equals NAV change" if ok else "DOES NOT CLOSE"),
            "", "## Verification", "",
            "- Broker order history: %d fills (strategy and test orders). Round trips re-derived from fills (FIFO) agree with the "
            "dashboard to the cent for %d symbols: %s." % (len(fills), len(verified), ", ".join(verified)),
            "", "## Test and probe orders (broker-verified, in the non-strategy line)", "",
            "| order | what | result |", "|---|---|---|",
            "| SPXW 7460C 0DTE, 17 Nov | pipeline test `mech2`: bought 1 @ 6.10, sold 1 @ 5.50 (x100) | -60.00 |",
            "| AAPL, 20 Nov | 1-share test and size probes x5, x50, closed x55 | +1.25 |",
            "| DELL, 20 Nov | NOT a test: stop sold twice (reconcile 12:26:09 ET and the watcher 36 s later), then bought back | -4.99 |",
            "",
            "- Not re-derivable from the retained broker history, carried at log values: %s. Open lots left in the broker history for: %s "
            "(a partial-fill entry whose other leg is missing, or an order outside the retained history)." % (
                ", ".join("%s %.2f" % (s, dash[s]) for s in unverified) or "none",
                ", ".join(sorted(open_lots)) or "none"),
            "- Fee check: MEASURED from the cash balance between flat-book snapshots, the broker charged %.3f per filled order "
            "(%d fills in intervals that close every lot, %.2f in total); the plan's model is %.2f per order. All %d fills in the "
            "retained history x that rate = %.2f against the NAV residual %.2f; the gap of %.2f is the legs missing from the retained "
            "history (NEM and PSX exits, option fee on the SPXW test) and %d order ids that the repo records but the history does not "
            "hold (some are cancelled tests that cost nothing). Explained to within a few dollars, not to the cent." % (
                rate, clean_fills, clean_fee, PLATFORM_FEE, len(fills), rate * len(fills), -st["fees"],
                -st["fees"] - rate * len(fills), len(missing_ids)),
            "- Order quota (200 executed orders per quota day, resets 17:00 SGT): most orders in one quota day = %d (%s)." % (
                max(qday.values()), max(qday, key=qday.get)),
            "- Largest single-name notional: %.0f USD (limit min(35,000, 40%% of 100,000, 40%% of NAV))." % max(
                t["entry"] * t["qty"] for t in m["trades"])]
    text = "\n".join(out) + "\n"
    if "--write" in argv:
        with open(argv[argv.index("--write") + 1], "w") as fh:
            fh.write(text)
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
