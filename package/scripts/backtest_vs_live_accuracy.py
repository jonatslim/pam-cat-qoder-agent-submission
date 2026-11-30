#!/usr/bin/env python3
"""Accuracy of the live paper results against the leak-free backtest's predicted metrics (offline, stdlib, seeded).

    python3 scripts/backtest_vs_live_accuracy.py [--markdown] [--selftest]

Inputs (repo files only): docs/TRADE_FILLS.csv (broker fills), docs/RESULTS_RECONCILIATION.md (carry values for the
two trades whose entry fill is missing), cloud/state/logs/DECISION_LOG.csv (planned entry / intended risk),
evaluation/backtest_2026-11-21/expected.json (predicted metrics, strict book).
Live R = (gross round-trip P&L - fees) / intended risk in USD (100 PAM; the log's value for CAT). The backtest R is
net P&L / dollars risked to the stop (risk = 1), so the two are the same unit. Primary metric: expectancy in R (PF,
win rate, payoff are algebraically linked to it). Reads only; writes nothing."""
import csv
import json
import math
import os
import random
import re
import sys
from collections import defaultdict

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILLS = os.path.join(REPO, "docs/TRADE_FILLS.csv")
RECON = os.path.join(REPO, "docs/RESULTS_RECONCILIATION.md")
LOG = os.path.join(REPO, "cloud/state/logs/DECISION_LOG.csv")
EXPECTED = os.path.join(REPO, "evaluation/backtest_2026-11-21/expected.json")
FEE_PER_FILL = 1.031          # measured from the cash balance (RESULTS_RECONCILIATION.md)
SEED = 20261130
NBOOT = 10000
Z = 1.959964
Z80 = 0.841621                # 80% power


# ---------------------------------------------------------------- statistics
def wilson(k, n, z=Z):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def mean_sd(x):
    m = sum(x) / len(x)
    return m, math.sqrt(sum((v - m) ** 2 for v in x) / (len(x) - 1)) if len(x) > 1 else 0.0


def metrics(R):
    """R list (net P&L / intended risk). PF in R units equals the dollar PF when the risk is the same 100."""
    n = len(R)
    w = [v for v in R if v > 0]
    l = [v for v in R if v < 0]
    m, sd = mean_sd(R)
    gl = -sum(l)
    return {"n": n, "win_rate": len(w) / n, "pf": (sum(w) / gl) if gl else float("inf"),
            "payoff": (sum(w) / len(w)) / (gl / len(l)) if w and l else float("nan"),
            "expectancy_R": m, "sd_R": sd, "trade_sharpe": m / sd if sd else 0.0}


def pctl(xs, q):
    xs = sorted(xs)
    i = q * (len(xs) - 1)
    lo, hi = int(math.floor(i)), int(math.ceil(i))
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def bootstrap(R, days, nboot=NBOOT, seed=SEED, cluster=False):
    """95% percentile CIs. cluster=True resamples whole trading days (correlated same-day trades stay together)."""
    rng = random.Random(seed)
    keys = ("win_rate", "pf", "payoff", "expectancy_R", "trade_sharpe")
    draws = {k: [] for k in keys}
    by_day = defaultdict(list)
    for r, d in zip(R, days):
        by_day[d].append(r)
    dl = sorted(by_day)
    for _ in range(nboot):
        if cluster:
            s = [r for d in (rng.choice(dl) for _ in dl) for r in by_day[d]]
        else:
            s = [rng.choice(R) for _ in R]
        m = metrics(s)
        for k in keys:
            v = m[k]
            if v == v and v != float("inf"):
                draws[k].append(v)
    return {k: (pctl(v, 0.025), pctl(v, 0.975)) for k, v in draws.items() if v}


def n_needed(sd, delta):
    """Trades for 80% power, two-sided 5%, to detect a mean-R gap of delta given per-trade sd."""
    return math.ceil(((Z + Z80) * sd / delta) ** 2)


def norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


# ---------------------------------------------------------------- data
def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def carry_values():
    txt = open(RECON).read()
    m = re.search(r"NEM\s+(-?\d+\.\d+),\s*PSX\s+(-?\d+\.\d+)", txt)
    return {"NEM": float(m.group(1)), "PSX": float(m.group(2))}


def load_log():
    by_oid, by_td = {}, defaultdict(list)
    for r in csv.DictReader(open(LOG)):
        if r["order_id"]:
            by_oid.setdefault(r["order_id"], r)
        by_td[(r["ticker"], r["ts"][:10])].append(r)
    return by_oid, by_td


def exit_kind(text):
    t = text.lower()
    if "target" in t:
        return "target"
    if "stop" in t:
        return "stop"
    return "flatten/deadline"


def build_trades():
    fills = [r for r in csv.DictReader(open(FILLS)) if r["lane"] in ("PAM", "CAT")]
    carry = carry_values()
    by_oid, by_td = load_log()
    openq = defaultdict(list)
    trades = []
    for r in sorted(fills, key=lambda r: r["fill_time_et"]):
        if r["action"] == "open":
            openq[r["symbol"]].append(r)
            continue
        o = openq[r["symbol"]].pop(0) if openq[r["symbol"]] else None
        gross = fnum(r["round_trip_gross_usd"])
        imputed = gross is None
        if imputed:
            gross = carry[r["symbol"]]
        qty = int(r["qty"])
        t = {"sym": r["symbol"], "lane": r["lane"], "day": r["fill_time_et"][:10], "qty": qty, "gross": gross,
             "imputed": imputed, "exit": exit_kind(r["order_text"]), "fee": 2 * FEE_PER_FILL,
             "risk": 100.0, "risk_real": None, "plan_entry": None, "slip": None, "direction": None,
             "bt_cost": 2 * 0.99 + 2 * 0.000166 * qty + 2 * 0.01 * qty}
        if o:
            t["direction"] = 1 if o["side"] == "BUY" else -1
            lr = by_oid.get(o["order_id"])
            if lr is None:
                for c in by_td.get((r["symbol"], o["fill_time_et"][:10]), []):
                    if c["entry"] and c["fill_price"] and c["setup_class"]:
                        lr = c
                        break
            if lr:
                ri = fnum(lr["risk_intended"])
                t["risk"] = ri if ri else 100.0
                t["risk_real"] = fnum(lr["risk_realized"])
                pe = fnum(lr["entry"])
                if pe:
                    t["plan_entry"] = pe
                    t["slip"] = (float(o["avg_fill_price"]) - pe) * t["direction"] * int(o["qty"])  # USD, + = adverse
        t["net"] = t["gross"] - t["fee"]
        t["R"] = t["net"] / t["risk"]
        trades.append(t)
    return trades


def fmt_table(header, rows, right=()):
    w = [max(len(str(x)) for x in col) for col in zip(header, *rows)]
    def line(c):
        return "  ".join(str(v).rjust(w[i]) if i in right else str(v).ljust(w[i]) for i, v in enumerate(c))
    return "\n".join([line(header), "  ".join("-" * x for x in w)] + [line(r) for r in rows])


def md_table(header, rows, right=()):
    w = [max(len(str(x)) for x in col) for col in zip(header, *rows)]
    def line(c):
        return "| " + " | ".join(str(v).rjust(w[i]) if i in right else str(v).ljust(w[i]) for i, v in enumerate(c)) + " |"
    sep = "| " + " | ".join(("-" * (w[i] - 1) + ":") if i in right else "-" * w[i] for i in range(len(w))) + " |"
    return "\n".join([line(header), sep] + [line(r) for r in rows])


# ---------------------------------------------------------------- analysis
def analyse():
    exp = json.load(open(EXPECTED))["strict"]
    bt = exp["point"]
    bt_sd = abs(bt["expectancy_R"] / bt["trade_sharpe"])      # sd of R recovered from mean / Sharpe
    trades = build_trades()
    pam = [t for t in trades if t["lane"] == "PAM"]
    out = {"bt": bt, "bt_sd": bt_sd, "sets": {}}
    for name, ts in (("PAM only", pam), ("All 34 (PAM+CAT)", trades), ("PAM ex imputed", [t for t in pam if not t["imputed"]])):
        R = [t["R"] for t in ts]
        days = [t["day"] for t in ts]
        m = metrics(R)
        wl = wilson(sum(1 for v in R if v > 0), len(R))
        ci_iid = bootstrap(R, days)
        ci_day = bootstrap(R, days, cluster=True)
        se_live = m["sd_R"] / math.sqrt(m["n"])
        se_bt = bt_sd / math.sqrt(bt["n"])
        zE = (m["expectancy_R"] - bt["expectancy_R"]) / math.sqrt(se_live ** 2 + se_bt ** 2)
        pbt = bt["win_rate"]
        zW = (m["win_rate"] - pbt) / math.sqrt(pbt * (1 - pbt) / m["n"])   # exact null: backtest rate is the truth
        gap = abs(m["expectancy_R"] - bt["expectancy_R"])
        tost90 = (m["expectancy_R"] - 1.645 * se_live, m["expectancy_R"] + 1.645 * se_live)
        out["sets"][name] = {"m": m, "wilson": wl, "ci_iid": ci_iid, "ci_day": ci_day, "zE": zE, "pE": 2 * (1 - norm_cdf(abs(zE))),
                             "zW": zW, "pW": 2 * (1 - norm_cdf(abs(zW))), "se_live": se_live,
                             "n_025": n_needed(m["sd_R"], 0.25), "n_gap": n_needed(m["sd_R"], gap) if gap > 1e-9 else None,
                             "n_gap_pf_free": n_needed(bt_sd, 0.10), "tost90": tost90,
                             "tost_ok": bt["expectancy_R"] - 0.25 < tost90[0] and tost90[1] < bt["expectancy_R"] + 0.25,
                             "days": len(set(days)),
                             "net_usd": sum(t["net"] for t in ts), "gross_usd": sum(t["gross"] for t in ts)}
    # backtest sampling band for a sample about the live size (n=25 and 50 straddle 31)
    out["band"] = {k: exp["bootstrap_5_50_95_by_n"][k] for k in ("25", "50")}
    out["normal_band_E"] = (bt["expectancy_R"] - Z * bt_sd / math.sqrt(len(pam)), bt["expectancy_R"] + Z * bt_sd / math.sqrt(len(pam)))
    # costs
    sl = [t for t in pam if t["slip"] is not None]
    out["cost"] = {"slip_usd": sum(t["slip"] for t in sl), "slip_n": len(sl), "fees_usd": sum(t["fee"] for t in pam),
                   "bt_cost_usd": sum(t["bt_cost"] for t in pam),
                   "bt_slip_only": sum(2 * 0.01 * t["qty"] for t in pam), "pam_n": len(pam)}
    c = out["cost"]
    # counterfactual: replace the realized cost with the backtest cost schedule (no double counting)
    cf = []
    for t in pam:
        net_bt = t["gross"] + (t["slip"] or 0.0) - t["bt_cost"]      # undo realized entry slippage, apply backtest cost
        cf.append(net_bt / t["risk"])
    out["cf_pam"] = metrics(cf)
    out["exits"] = {k: [t for t in pam if t["exit"] == k] for k in ("target", "stop", "flatten/deadline")}
    out["exit_stats"] = {k: (len(v), sum(t["R"] for t in v), sum(t["net"] for t in v)) for k, v in out["exits"].items()}
    rr = [t["risk_real"] / t["risk"] for t in pam if t["risk_real"]]
    out["riskreal"] = {"n": len(rr), "median": pctl(rr, 0.5), "mean": sum(rr) / len(rr), "over": [t["sym"] for t in pam if t["risk_real"] and t["risk_real"] > 1.1 * t["risk"]],
                       "below50": sum(1 for v in rr if v < 0.5)}
    ls = [t["net"] / t["risk"] for t in pam if t["net"] < 0]
    ws = [t["net"] / t["risk"] for t in pam if t["net"] > 0]
    out["avg_win_loss"] = (sum(ws) / len(ws), sum(ls) / len(ls))
    # sensitivity: imputed trades at worst (-1R each) and best (+2R each)
    base = [t["R"] for t in pam if not t["imputed"]]
    k = sum(1 for t in pam if t["imputed"])
    out["sens"] = {"worst": metrics(base + [-1.0] * k), "best": metrics(base + [2.0] * k)}
    out["trades"] = trades
    return out


def f2(x):
    return "inf" if x == float("inf") else ("nan" if x != x else "%.2f" % x)


def report(o, md=False):
    tb = md_table if md else fmt_table
    bt = o["bt"]
    P = o["sets"]["PAM only"]
    A = o["sets"]["All 34 (PAM+CAT)"]
    out = []
    out.append("Backtest = strict book, M15 signal / H1+daily levels, %d trades, SL/TP-only exits, fees + 1 tick/side. "
               "sd(R) recovered from E[R]/Sharpe = %.3f." % (bt["n"], o["bt_sd"]))
    hdr = ["metric", "backtest", "live PAM n=%d" % P["m"]["n"], "live 95% CI (day-cluster)", "live 95% CI (iid)", "bt inside CI?"]
    rows = []
    def inside(ci, v):
        return "yes" if ci[0] <= v <= ci[1] else "NO"
    def row(label, key, fmt, bv, live, wl=None):
        ci = P["ci_day"][key]
        ci2 = wl or P["ci_iid"][key]
        rows.append([label, fmt % bv, fmt % live, (fmt + " .. " + fmt) % ci, (fmt + " .. " + fmt) % ci2,
                     inside(ci, bv) + " / " + inside(ci2, bv)])
    row("expectancy (R)", "expectancy_R", "%+.3f", bt["expectancy_R"], P["m"]["expectancy_R"])
    row("profit factor", "pf", "%.2f", bt["pf"], P["m"]["pf"])
    rw = P["wilson"]
    row("win rate", "win_rate", "%.3f", bt["win_rate"], P["m"]["win_rate"], wl=rw)
    row("reward/risk (payoff)", "payoff", "%.2f", bt["payoff"], P["m"]["payoff"])
    row("per-trade Sharpe", "trade_sharpe", "%+.3f", bt["trade_sharpe"], P["m"]["trade_sharpe"])
    out.append(tb(hdr, rows, right=(1, 2)))
    out.append("(win-rate iid column is the Wilson interval; other iid columns are a seeded percentile bootstrap, %d resamples.)" % NBOOT)
    rows2 = []
    for nm, s in o["sets"].items():
        rows2.append([nm, s["m"]["n"], s["days"], "%+.0f" % s["gross_usd"], "%+.0f" % s["net_usd"], "%+.3f" % s["m"]["expectancy_R"],
                      f2(s["m"]["pf"]), "%.1f%%" % (100 * s["m"]["win_rate"]), f2(s["m"]["payoff"]), "%+.3f" % s["m"]["trade_sharpe"]])
    out.append(tb(["set", "n", "days", "gross$", "net$", "E[R]", "PF", "win", "payoff", "Sharpe"], rows2, right=range(1, 10)))
    rows3 = []
    for nm, s in o["sets"].items():
        rows3.append([nm, "%+.2f" % s["zE"], "%.2f" % s["pE"], "%+.2f" % s["zW"], "%.2f" % s["pW"],
                      "%.2f .. %.2f" % s["tost90"], "yes" if s["tost_ok"] else "no", s["n_025"],
                      (s["n_gap"] if s["n_gap"] and s["n_gap"] < 10000 else ">10000 (gap ~0)")])
    out.append(tb(["set", "z E[R] vs bt", "p", "z win vs bt", "p", "90% CI E[R] (TOST)", "equiv +-0.25R?", "n for 0.25R", "n for observed gap"],
                  rows3, right=(1, 2, 3, 4, 7, 8)))
    b25, b50 = o["band"]["25"], o["band"]["50"]
    out.append("Backtest-sampling band (5th..95th pct) of a sample of 25 / 50 trades vs live PAM:")
    rows4 = []
    for key, lab, fmt, live in (("expectancy_R", "E[R]", "%+.2f", P["m"]["expectancy_R"]), ("pf", "PF", "%.2f", P["m"]["pf"]),
                                ("win_rate", "win rate", "%.2f", P["m"]["win_rate"]), ("payoff", "payoff", "%.2f", P["m"]["payoff"]),
                                ("trade_sharpe", "Sharpe", "%+.2f", P["m"]["trade_sharpe"])):
        a, b = b25[key], b50[key]
        inn = a[0] <= live <= a[2] and b[0] <= live <= b[2]
        rows4.append([lab, (fmt + " .. " + fmt) % (a[0], a[2]), (fmt + " .. " + fmt) % (b[0], b[2]), fmt % live, "inside both" if inn else "outside one"])
    out.append(tb(["metric", "n=25 band", "n=50 band", "live", "status"], rows4, right=(3,)))
    c = o["cost"]
    out.append("Cost (PAM, %d trades): realized fees %.2f (%.2f/trade); backtest cost schedule %.2f (of which 1 tick/side %.2f); "
               "entry slippage vs planned entry %+.2f over %d trades with a logged plan (+ = adverse)."
               % (c["pam_n"], c["fees_usd"], c["fees_usd"] / c["pam_n"], c["bt_cost_usd"], c["bt_slip_only"], c["slip_usd"], c["slip_n"]))
    cf = o["cf_pam"]
    out.append("Counterfactual PAM with entry slippage removed and the backtest cost schedule applied: PF %.2f, E[R] %+.3f, win %.1f%% "
               "(live as traded: PF %.2f, E[R] %+.3f)." % (cf["pf"], cf["expectancy_R"], 100 * cf["win_rate"], P["m"]["pf"], P["m"]["expectancy_R"]))
    rows5 = [[k, v[0], "%+.0f" % v[2], "%+.2f" % (v[1] / v[0] if v[0] else 0)] for k, v in o["exit_stats"].items()]
    out.append(tb(["exit", "trades", "net$", "mean R"], rows5, right=(1, 2, 3)))
    rr = o["riskreal"]
    out.append("Risk actually at stake when the order filled (risk_realized / intended $100, %d trades with a log row): median %.2f, mean %.2f; "
               "%d trades below 0.5x, over 1.1x: %s. Live avg win %+.2fR, avg loss %+.2fR (backtest %+.2fR / %+.2fR)."
               % (rr["n"], rr["median"], rr["mean"], rr["below50"], ", ".join(rr["over"]) or "none",
                  o["avg_win_loss"][0], o["avg_win_loss"][1], bt["avg_win_R"], bt["avg_loss_R"]))
    w, b = o["sens"]["worst"], o["sens"]["best"]
    out.append("Sensitivity, 2 imputed trades (NEM, PSX) at -1R / +2R: E[R] %+.3f / %+.3f, PF %.2f / %.2f." %
               (w["expectancy_R"], b["expectancy_R"], w["pf"], b["pf"]))
    return "\n\n".join(out)


# ---------------------------------------------------------------- selftest
def selftest():
    lo, hi = wilson(5, 10)
    assert abs(lo - 0.2366) < 1e-3 and abs(hi - 0.7634) < 1e-3, (lo, hi)
    m = metrics([1.0, -1.0, 2.0, -1.0])
    assert abs(m["pf"] - 1.5) < 1e-9 and abs(m["payoff"] - 1.5) < 1e-9
    assert abs(m["win_rate"] - 0.5) < 1e-9 and abs(m["expectancy_R"] - 0.25) < 1e-9
    assert n_needed(1.0, 0.25) == 126, n_needed(1.0, 0.25)
    R = [0.5, -1, 2, -1, 1.5, -0.4, -1, 0.8]
    d = list("aabbccdd")
    assert bootstrap(R, d, 500) == bootstrap(R, d, 500)
    assert abs(pctl([1, 2, 3, 4, 5], 0.5) - 3) < 1e-9
    tr = build_trades()
    pam = [t for t in tr if t["lane"] == "PAM"]
    assert len(pam) == 31 and len(tr) == 34, (len(pam), len(tr))
    assert abs(sum(t["gross"] for t in pam) - (-299.64)) < 0.02, sum(t["gross"] for t in pam)
    cat = [t for t in tr if t["lane"] == "CAT"]
    assert abs(sum(t["gross"] for t in cat) - (-253.85)) < 0.02, sum(t["gross"] for t in cat)
    print("selftest OK")


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    if "--selftest" in a:
        selftest()
        return 0
    print(report(analyse(), md="--markdown" in a))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
