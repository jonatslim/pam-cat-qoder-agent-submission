#!/usr/bin/env python3
"""Protection records that survive a date change (N126, hold_overnight).

A stop is not an order on this venue (STRATEGY.md section 11.1): it is a trigger the one-minute monitor
compares to the quote. The monitor finds the trigger in a record the executor wrote when the entry filled.
Those records used to live inside the executor's per-date shard (cloud/state/runs/<ET-date>/...), written
as free-form JSON by a model, so the monitor had to search by date and by file-name pattern - and a position
carried into the next ET date looked UNMANAGED, which rule 6 answers with a market close. This module is the
deterministic replacement: ONE canonical file per symbol that does not move when the date does.

    cloud/state/protection/<SYMBOL>.json     e.g. US_AAPL.json

    python3 scripts/protection.py put --symbol US.AAPL --direction long --qty 56 --entry-fill 615.24 \
        --stop-trigger 613.835 --target-price 616.0108 --target-order-id 3299829 \
        --session-id sess_x --date 2026-11-20 --dir cloud/state/protection
    python3 scripts/protection.py close --symbol US.AAPL --reason stop --session-id sess_y --dir ...
    python3 scripts/protection.py list [--dir ...]
    python3 scripts/protection.py match --position US.AAPL:56 --position US.MSFT:-30 [--dir ...]

`match` is what the monitor calls, once, with the broker's open positions (signed qty: negative = short).
Per position it prints COVERED (record open, direction and qty agree), QTY_MISMATCH (record open but the
broker holds a different size - the broker is the truth, the record is a trigger not a ledger) or MISSING
(no open record: the only case rule 6 may call unmanaged). A different DATE is never a reason for MISSING.
Exit code 0 if every position is COVERED or QTY_MISMATCH, 1 if any is MISSING, 2 on bad input.
Tests: python3 scripts/test_protection.py
"""
import argparse
import datetime
import json
import os
import sys
import tempfile

DEFAULT_DIR = "cloud/state/protection"
SCHEMA = 1


def _file(directory, symbol):
    return os.path.join(directory, symbol.replace(".", "_").replace("/", "_") + ".json")


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(path):
    with open(path) as fh:
        return json.load(fh)


def _write(path, record):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", suffix=".tmp")
    with os.fdopen(fd, "w") as fh:
        json.dump(record, fh, indent=1, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)  # atomic: a monitor never reads half a record


def put(directory, symbol, direction, qty, entry_fill, stop_trigger, target_price, target_order_id,
        session_id, date, now=None):
    if direction not in ("long", "short"):
        raise ValueError("direction must be long or short")
    if int(qty) <= 0:
        raise ValueError("qty must be a positive whole number of shares")
    float(stop_trigger)
    record = {"schema": SCHEMA, "symbol": symbol, "direction": direction, "open_qty": int(qty),
              "entry_fill": str(entry_fill), "stop_trigger": str(stop_trigger),
              "target_price": None if target_price in (None, "") else str(target_price),
              "target_order_id": None if target_order_id in (None, "") else str(target_order_id),
              "opened_session_date": date, "status": "open", "written_by_session": session_id,
              "updated_at": now or _now()}
    path = _file(directory, symbol)
    _write(path, record)
    return path, record


def close(directory, symbol, reason, session_id, now=None):
    path = _file(directory, symbol)
    record = _read(path) if os.path.exists(path) else {"schema": SCHEMA, "symbol": symbol}
    record.update(status="closed", open_qty=0, closed_reason=reason, closed_by_session=session_id,
                  updated_at=now or _now())
    _write(path, record)
    return path, record


def update_target(directory, symbol, target_order_id, session_id, now=None):
    """The monitor re-placed a target that did not survive the close: same LEVEL, new order id."""
    path = _file(directory, symbol)
    record = _read(path)
    record.update(target_order_id=str(target_order_id), target_replaced_by_session=session_id,
                  updated_at=now or _now())
    _write(path, record)
    return path, record


def listing(directory):
    out = []
    if not os.path.isdir(directory):
        return out
    for name in sorted(os.listdir(directory)):
        if name.endswith(".json"):
            try:
                out.append(_read(os.path.join(directory, name)))
            except (ValueError, OSError):
                out.append({"symbol": name[:-5], "status": "UNREADABLE", "file": name})
    return out


def match(directory, positions):
    """positions: [(symbol, signed_qty)] -> [{symbol, state, ...}]. Pure; the CLI wraps it."""
    by_symbol = {r.get("symbol"): r for r in listing(directory)}
    rows = []
    for symbol, signed in positions:
        direction = "long" if signed > 0 else "short"
        record = by_symbol.get(symbol)
        row = {"symbol": symbol, "broker_qty": signed, "broker_direction": direction}
        if not record or record.get("status") != "open":
            row.update(state="MISSING", reason="no open protection record" if not record
                       else "record is %s" % record.get("status"))
        else:
            row.update(stop_trigger=record.get("stop_trigger"), target_price=record.get("target_price"),
                       target_order_id=record.get("target_order_id"), direction=record.get("direction"),
                       opened_session_date=record.get("opened_session_date"), record_qty=record.get("open_qty"))
            if record.get("direction") != direction:
                row.update(state="MISSING", reason="record direction %s but the broker is %s"
                           % (record.get("direction"), direction))
            elif record.get("open_qty") != abs(signed):
                row.update(state="QTY_MISMATCH", reason="record %s shares, broker %s" % (record.get("open_qty"), abs(signed)))
            else:
                row.update(state="COVERED")
        rows.append(row)
    return rows


def _parse_position(text):
    symbol, _, qty = text.rpartition(":")
    if not symbol or not qty:
        raise ValueError("--position wants SYMBOL:QTY, got %r" % text)
    value = int(float(qty))
    if value == 0:
        raise ValueError("a position of 0 shares is not a position")
    return symbol, value


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("put")
    for a in ("symbol", "direction", "qty", "entry-fill", "stop-trigger", "session-id", "date"):
        p.add_argument("--" + a, required=True)
    p.add_argument("--target-price", default="")
    p.add_argument("--target-order-id", default="")
    p.add_argument("--dir", default=DEFAULT_DIR)
    c = sub.add_parser("close")
    c.add_argument("--symbol", required=True)
    c.add_argument("--reason", required=True)
    c.add_argument("--session-id", required=True)
    c.add_argument("--dir", default=DEFAULT_DIR)
    t = sub.add_parser("retarget")
    t.add_argument("--symbol", required=True)
    t.add_argument("--target-order-id", required=True)
    t.add_argument("--session-id", required=True)
    t.add_argument("--dir", default=DEFAULT_DIR)
    l = sub.add_parser("list")
    l.add_argument("--dir", default=DEFAULT_DIR)
    m = sub.add_parser("match")
    m.add_argument("--position", action="append", default=[])
    m.add_argument("--dir", default=DEFAULT_DIR)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "put":
            path, record = put(args.dir, args.symbol, args.direction, args.qty, args.entry_fill, args.stop_trigger,
                               args.target_price, args.target_order_id, args.session_id, args.date)
            print("PUT %s" % path)
        elif args.cmd == "close":
            path, record = close(args.dir, args.symbol, args.reason, args.session_id)
            print("CLOSED %s (%s)" % (path, args.reason))
        elif args.cmd == "retarget":
            path, record = update_target(args.dir, args.symbol, args.target_order_id, args.session_id)
            print("RETARGETED %s -> %s" % (path, args.target_order_id))
        elif args.cmd == "list":
            print(json.dumps(listing(args.dir), indent=1, sort_keys=True))
        else:
            rows = match(args.dir, [_parse_position(x) for x in args.position])
            print(json.dumps(rows, indent=1, sort_keys=True))
            return 1 if any(r["state"] == "MISSING" for r in rows) else 0
    except (ValueError, OSError, KeyError) as error:
        print("protection.py: %s" % error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
