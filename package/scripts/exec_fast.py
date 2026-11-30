#!/usr/bin/env python3
"""Executor FAST PATH (Florence 2026-11-21): place the gate's approved entry right away after a short pre-order check,
then run the full independent re-check AFTER the order and log any disagreement instead of declining the trade.

    python3 scripts/exec_fast.py --handoff <label>-handoff.json --plan <label>-plan.json --symbol US.XXX \
        --position-qty <signed qty held now, 0 when none> --resting-orders <non-terminal orders for this symbol> \
        --ref-price <live ask for a long, bid for a short> --max-qty <broker's max qty for this direction>

Why numbers on the command line and not broker JSON: 2026-11-20 13:05 and 13:36 ET the executor lost 5 to 17 minutes
retyping broker answers into files, and the retyped JSON did not parse. A few scalars read off three small answers
cannot fail that way. The checks here are the ones a late order must never skip; the rest (book, NAV halts, drawdown
latch, order quota, hash-bound snapshot) is the recheck that runs after the fill and flags rather than blocks.

Prints one JSON object. verdict PLACE carries the exact `sim_trade_input_order` arguments; REFUSE names every reason.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import compliance  # noqa: E402
import override_state  # noqa: E402
import sizing  # noqa: E402

SIDE = {"long": 1, "short": 2}


def parse_ts(value):
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def decide(order, plan_row, params, now, position_qty, resting, ref_price, max_qty, override, label):
    reasons = []
    direction = order["direction"]
    qty = int(float(order["quantity"]))
    if not float(params.get("exec_fast_path") or 0):
        return {"verdict": "FAST_OFF", "reasons": ["exec_fast_path is 0: run the full independent path first"]}
    if now > parse_ts(order["valid_until"]):
        reasons.append("gate_approval_expired")
    if override.get("entry_blocked") or override.get("fail_closed"):
        reasons.append("human_override_halt")
    if not compliance.regular_hours_now(now):
        reasons.append("market_entry_outside_regular_hours")
    if position_qty != 0:
        reasons.append("symbol_already_held")
    if resting:
        reasons.append("symbol_has_resting_order")
    stop = float(order["stop"])
    if (direction == "long" and stop >= ref_price) or (direction == "short" and stop <= ref_price):
        reasons.append("stop_on_wrong_side_of_entry")
    collar = float(compliance.collar_atr(params))
    atr20 = float(plan_row.get("atr20") or 0)
    entry = float(plan_row.get("entry") or order["entry"])
    drift = abs(ref_price - entry)
    if collar >= 0 and atr20 > 0 and drift > collar * atr20:
        reasons.append("entry_drift_beyond_collar")
    if atr20 > 0 and compliance.adverse_drift_toward_stop(direction, entry, stop, ref_price, params):
        reasons.append("adverse_drift_toward_stop")
    if max_qty < qty:
        reasons.append("broker_capacity_below_approved_qty")
    if reasons:
        return {"verdict": "REFUSE", "reasons": reasons, "drift": round(drift, 4), "collar_atr20": collar * atr20}
    ticker = order["symbol"].replace("US.", "")
    return {"verdict": "PLACE",
            "order": {"acc_id": str(order["account_id"]), "market": int(order["market"]), "symbol": order["symbol"],
                      "order_side": SIDE[direction], "order_type": int(order["order_type"]),
                      "order_trade_time_type": int(order["order_trade_time_type"]), "qty": str(qty),
                      "text": "PAM %s fast-%s market entry %s x%d" % (label, ticker, direction, qty)},
            "drift": round(drift, 4), "collar_atr20": round(collar * atr20, 4), "approved_valid_until": order["valid_until"]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--handoff", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--position-qty", type=float, required=True)
    ap.add_argument("--resting-orders", type=int, required=True)
    ap.add_argument("--ref-price", type=float, required=True)
    ap.add_argument("--max-qty", type=float, required=True)
    ap.add_argument("--params", default=sizing.DEFAULT_PARAMS)
    ap.add_argument("--override", default=str(override_state.DEFAULT_PATH))
    ap.add_argument("--label", default="")
    ap.add_argument("--now", help="tests only")
    a = ap.parse_args(argv)
    params = sizing.load_params(a.params)
    handoff = json.load(open(a.handoff))
    plan = json.load(open(a.plan))
    sym = a.symbol.upper()
    orders = [o for o in handoff.get("orders") or [] if o.get("symbol", "").upper() == sym]
    rows = [c for c in plan.get("candidates") or [] if c.get("symbol", "").upper() == sym]
    if not handoff.get("dispatch_ready") or not orders or not rows:
        out = {"verdict": "REFUSE", "reasons": ["symbol_not_in_dispatchable_handoff"]}
    else:
        now = parse_ts(a.now) if a.now else datetime.now(timezone.utc)
        out = decide(orders[0], rows[0], params, now, a.position_qty, a.resting_orders, a.ref_price, a.max_qty,
                     override_state.read_override(a.override), a.label or handoff.get("tick_label", ""))
    print(json.dumps(out, indent=1))
    return 0 if out["verdict"] == "PLACE" else 2


if __name__ == "__main__":
    sys.exit(main())
