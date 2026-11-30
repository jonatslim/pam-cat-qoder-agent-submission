#!/usr/bin/env python3
"""Single-closer guard: decide, from FRESH broker state, whether ONE actor may send a closing order now.

    python3 scripts/close_guard.py --snapshot <book-snapshot.json> --symbol US.DELL --close-side sell --qty 18 \
        --actor reconcile --reason stop --watch-state ALREADY [--protection-dir cloud/state/protection]
    exit 0 = PASS (send the order), 1 = REFUSE (send nothing, record the reasons), 2 = bad input

Why it exists (2026-11-20 11:26 ET, DELL): the RECONCILE session and the pam-watch session both saw the stop
breached. Reconcile sold 18 at 11:26:09, the watcher sold the same 18 at 11:26:45, and the account was short 18
DELL until a buy-back. Nothing in code stood between the second sell and the broker: the only guard was a sentence
in a prompt. The broker accepts any order; this script is the check the order path now has to pass first.

It is deterministic and offline: it reads the same snapshot shape compliance.py reads (`positions`, `order_pages`,
`captured_at`) and refuses when ANY of these holds. Exits are otherwise never gated by compliance.py; this does
not widen that, it only stops a SECOND or WRONG closing order.

    stale_snapshot             captured_at missing or older than --max-age-s (default 90): re-read the book
    position_flat              no non-zero position in the symbol: there is nothing to close (the DELL second sell)
    wrong_side                 the close is on the same side as the position: it would add, not close
    qty_exceeds_position       the close is larger than the position: the excess would open the other side
    closing_order_working      a closing-side MARKET/STOP order on the symbol is still working
    recent_close_fill          a closing-side order on the symbol filled within --recent-s (default 120) and the
                               position is not larger than what the order sized: another actor already closed it
    watcher_owns_position      --watch-state ALREADY (a live pam-watch session) and the actor is not that watcher:
                               only halt, flatten_required, n50_close_all, flatten_deadline or dead_watcher may
                               override (the WATCHER OWNERSHIP rule in the templates, now enforced)
A resting LIMIT closing order (the target leg) does not refuse: it is reported in `resting_closing_orders` and
the actor must cancel it first, as before.
Tests: python3 scripts/test_close_guard.py
"""
import argparse
import datetime
import json
import os
import sys

WORKING = {1, 2, 3, 10, 11}          # submitted / working / partially filled (4 = filled, 5+ = cancelled/failed)
FILLED = 4
OVERRIDES = {"halt", "flatten_required", "n50_close_all", "flatten_deadline", "dead_watcher"}
ACTORS = {"watch", "reconcile", "executor", "flatten", "monitor", "manual"}


def _num(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _time(value):
    """ISO string or microsecond epoch -> aware UTC datetime, else None."""
    if value in (None, ""):
        return None
    try:
        if str(value).lstrip("-").isdigit():
            return datetime.datetime.fromtimestamp(int(value) / 1e6, datetime.timezone.utc)
        parsed = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


def _bare(symbol):
    return str(symbol).split(".")[-1].upper()


def evaluate(snapshot, symbol, close_side, qty, actor, reason, watch_state="NONE", now=None,
             max_age_s=90, recent_s=120, protection=None):
    """Pure decision. close_side: 'buy' (covers a short) or 'sell' (closes a long)."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    reasons, notes = [], {}
    sym = _bare(symbol)
    captured = _time(snapshot.get("captured_at"))
    age = (now - captured).total_seconds() if captured else None
    if age is None or not 0 <= age <= max_age_s:
        reasons.append("stale_snapshot")
    positions = (((snapshot.get("positions") or {}).get("data") or {}).get("positions")) or []
    held = [p for p in positions if _bare(p.get("symbol", "")) == sym and _num(p.get("qty")) != 0]
    pos_qty = _num(held[0].get("qty")) if held else 0.0
    if not held:
        reasons.append("position_flat")
    else:
        long_position = pos_qty > 0
        if (close_side == "sell") != long_position:
            reasons.append("wrong_side")
        if qty > abs(pos_qty) + 1e-9:
            reasons.append("qty_exceeds_position")
    closing_side = 2 if close_side == "sell" else 1
    orders = [o for page in (snapshot.get("order_pages") or []) for o in (((page or {}).get("data") or {}).get("orders") or [])
              if _bare(o.get("symbol", "")) == sym and int(_num(o.get("side"))) == closing_side]
    resting = []
    for o in orders:
        status = int(_num(o.get("status"), -1))
        if status in WORKING:
            if int(_num(o.get("order_type"))) == 1:          # 1 = limit: the resting target leg
                resting.append(o.get("order_id"))
            else:
                reasons.append("closing_order_working")
                break
    for o in orders:
        if int(_num(o.get("status"), -1)) == FILLED:
            done = _time(o.get("update_time"))
            if done and 0 <= (now - done).total_seconds() <= recent_s and (not held or abs(pos_qty) <= _num(o.get("cum_qty"))):
                reasons.append("recent_close_fill")
                notes["recent_close_order"] = o.get("order_id")
                break
    if watch_state == "ALREADY" and actor != "watch" and reason not in OVERRIDES:
        reasons.append("watcher_owns_position")
    if protection and protection.get("status") == "closed":
        # information only: a closed record next to a live position is an UNMANAGED position (protection.py match
        # says MISSING), which rule 6 may close, so it is never a refusal by itself
        notes["protection_closed_by_session"] = protection.get("closed_by_session")
    return {"pass": not reasons, "reject_reasons": sorted(set(reasons)), "symbol": symbol, "close_side": close_side,
            "qty": qty, "position_qty": pos_qty, "actor": actor, "reason": reason, "watch_state": watch_state,
            "snapshot_age_s": age, "resting_closing_orders": resting, **notes}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--close-side", required=True, choices=("buy", "sell"))
    ap.add_argument("--qty", required=True, type=float)
    ap.add_argument("--actor", required=True, choices=sorted(ACTORS))
    ap.add_argument("--reason", required=True)
    ap.add_argument("--watch-state", default="NONE", choices=("NONE", "ALREADY", "STARTED", "WOKE"))
    ap.add_argument("--max-age-s", type=int, default=90)
    ap.add_argument("--recent-s", type=int, default=120)
    ap.add_argument("--protection-dir")
    ap.add_argument("--now", help="ISO time, tests only")
    args = ap.parse_args(argv)
    try:
        with open(args.snapshot) as fh:
            snapshot = json.load(fh)
    except (OSError, ValueError) as error:
        print(json.dumps({"pass": False, "reject_reasons": ["snapshot_unreadable"], "error": str(error)}))
        return 2
    protection = None
    if args.protection_dir:
        path = os.path.join(args.protection_dir, args.symbol.replace(".", "_") + ".json")
        try:
            with open(path) as fh:
                protection = json.load(fh)
        except (OSError, ValueError):
            protection = None
    result = evaluate(snapshot, args.symbol, args.close_side, args.qty, args.actor, args.reason, args.watch_state,
                      _time(args.now), args.max_age_s, args.recent_s, protection)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
