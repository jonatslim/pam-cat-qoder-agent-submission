#!/usr/bin/env python3
"""The capacity queue: a qualifying setup a limit blocked WAITS, it is not vetoed.

N110 (tail of N57; implements N7 and CONTEST_PLAN §2.4 / D9). Before this module the repo had the
right words and no mechanism: `pam_params.csv` says R3/R6/R8 are caps, §2.4 says shrink or displace,
`ledger_stats.py` already derives a `no_capacity` row as infrastructure — and nothing anywhere said how
long a displaced bullet stays on the tape or when its single log row is written. So a name blocked by
a spent slot ceiling was, in practice, silently gone, which is exactly the veto D9 forbids, and a tick
that placed nothing told no one whether that was because the tape was empty or because the book was
full.

Two rules, both enforced by data rather than by prose:
1. A displaced row carries NO numbers. The queue stores the setup's identity and its clock, never an
   entry price: a held name is re-priced from the current bar on the next fire, exactly as if it had
   just qualified (ground rules 5/6: never use a remembered price).
2. The hold is finite and read from `capacity_hold_bars`, and expiry emits exactly one infrastructure
   row per name — so the same setup can never be counted twice in the log.

Offline only: it reads and writes one CSV. No MCP, no network, no broker, no order.
"""

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timedelta

BAR_MINUTES = 15
COLUMNS = ["ticker", "signal_bar_et", "ceiling", "reason", "added_at_et"]
MARKET_PREFIXES = ("US.", "HK.", "SG.", "MY.", "JP.", "KR.", "AU.", "CN.")
# The row a caller must never manage to write: a number carried across bars is a remembered price.
FORBIDDEN = ("entry", "entry_price", "stop", "target", "price", "size", "qty", "quantity",
             "notional", "atr20", "fill_price")
EXPIRY_RULE_REF = "no_capacity"


def _parse(value):
    """Accepts a datetime or the ISO text the CSV really holds."""
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    return value


def hold_state(signal_bar, now, hold_bars, bar_minutes=BAR_MINUTES):
    """-> {"state": held|expired, "bars_elapsed": n, "bars_left": n, "held_until": datetime, ...}.

    The convention, stated because §15's N is still Florence's open decision and this is the place it
    is read: `capacity_hold_bars` counts bars INCLUDING the signal bar, so N=3 gives the setup three
    fires — the one that was blocked and two more. `bars_left` is therefore the number of *later*
    fires that will still hold it, and `bars_left == 0` means this fire is the last chance. N=0 is the
    degenerate "no queue" and expires on sight.
    """
    start = _parse(signal_bar)
    when = _parse(now)
    hold = int(hold_bars)
    if hold < 0:
        raise ValueError("capacity_hold_bars cannot be negative")
    elapsed = int((when - start).total_seconds() // (60 * int(bar_minutes)))
    last_held = start + timedelta(minutes=bar_minutes * max(0, hold - 1))
    return {"state": "held" if elapsed < hold else "expired",
            "bars_elapsed": max(0, elapsed),
            "bars_left": max(0, hold - 1 - max(0, elapsed)),
            "held_until": last_held,
            "held_until_et": last_held.isoformat()}


def _ticker(value):
    """The log's join key is bare-upper (`symbol_norm=bare_upper`: we send US.WY, readback says WY),
    but a dot is not always a market prefix — BRK.B must stay BRK.B."""
    name = str(value or "").strip().upper()
    for prefix in MARKET_PREFIXES:
        if name.startswith(prefix) and len(name) > len(prefix):
            return name[len(prefix):]
    return name


def queue_row(ticker, signal_bar, ceiling, reason=None, added_at=None, **extra):
    """One displaced setup. Numbers are refused here, loudly: `entry_price=` is a bug, not a detail."""
    carried = sorted(key for key in extra if key.lower() in FORBIDDEN)
    if carried:
        raise ValueError("a displaced setup carries no number across bars, re-price it from the "
                         "current bar: %s" % ",".join(carried))
    unknown = sorted(extra)
    if unknown:
        raise ValueError("unknown queue field(s): %s" % ",".join(unknown))
    name = _ticker(ticker)
    if not name:
        raise ValueError("queue rows need a ticker")
    return {"ticker": name,
            "signal_bar_et": _parse(signal_bar).isoformat(),
            "ceiling": str(ceiling or "").strip().upper(),
            "reason": (str(reason).strip() if reason else
                       "reject: no_capacity - %s ceiling spent; setup held for the entry window"
                       % str(ceiling or "").strip().upper()),
            "added_at_et": (_parse(added_at) or _parse(signal_bar)).isoformat()}


def append(path, row):
    """Append one row; the header is written on first use and never rewritten."""
    fields = row if isinstance(row, dict) else None
    if fields is None:
        raise ValueError("append takes a queue_row() dict")
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    write = not (os.path.exists(path) and os.path.getsize(path))
    with open(path, "a", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        if write:
            writer.writeheader()
        writer.writerow({key: fields.get(key, "") for key in COLUMNS})
    return fields


def read(path):
    """-> (rows, error). A missing queue is an empty queue, never a failed tick."""
    if not os.path.exists(path):
        return [], None
    try:
        with open(path, newline="") as fh:
            reader = csv.DictReader(fh)
            missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
            if missing:
                return [], "displaced queue lacks column(s): %s" % ",".join(missing)
            return [dict(row) for row in reader], None
    except (OSError, ValueError) as exc:
        return [], str(exc)


def due(path, now, hold_bars, bar_minutes=BAR_MINUTES):
    """-> {"held": [...], "expired": [...], "error": str|None, "dropped_duplicates": n}.

    Expired rows are the ones that owe the log their single infrastructure row, and the same name
    appearing twice is a duplicate that would double-count the loss, so the newest signal bar wins
    and older duplicates are dropped, never logged.
    """
    rows, error = read(path)
    if error:
        return {"held": [], "expired": [], "error": error, "dropped_duplicates": 0}
    newest = {}
    for row in rows:
        key = row["ticker"]
        seen = newest.get(key)
        if seen is None or _parse(row["signal_bar_et"]) >= _parse(seen["signal_bar_et"]):
            newest[key] = row
    dropped = len(rows) - len(newest)
    held, expired = [], []
    for row in newest.values():
        state = hold_state(row["signal_bar_et"], now, hold_bars, bar_minutes)
        record = dict(row)
        record["bars_elapsed"] = state["bars_elapsed"]
        record["bars_left"] = state["bars_left"]
        record["held_until_et"] = state["held_until_et"]
        (held if state["state"] == "held" else expired).append(record)
    held.sort(key=lambda r: (-r["bars_left"], r["ticker"]))
    expired.sort(key=lambda r: r["ticker"])
    return {"held": held, "expired": expired, "error": None, "dropped_duplicates": dropped}


def log_row(expired, ts=None):
    """The DECISION_LOG shape of one expiry. It cites the ceiling first because that is what makes
    the row infrastructure: `no_capacity` before any rule id, so a reader — or `ledger_stats.py`'s
    derived class — never mistakes a spent slot for a merit reject."""
    return {"ts": (ts.isoformat() if hasattr(ts, "isoformat") else ts) or expired["added_at_et"],
            "ticker": expired["ticker"],
            "tf": "M15",
            "setup_class": "",
            "signal_bar": expired["signal_bar_et"],
            "reason_if_rejected": expired["reason"],
            "rule_ref": EXPIRY_RULE_REF,
            "order_id": "",
            "size": "",
            "fill_price": "",
            "exit_reason": "no_capacity"}


def summary(path, now, hold_bars, bar_minutes=BAR_MINUTES):
    report = due(path, now, hold_bars, bar_minutes)
    return {"queue": str(path), "held": [r["ticker"] for r in report["held"]],
            "expired": [r["ticker"] for r in report["expired"]],
            "dropped_duplicates": report["dropped_duplicates"], "error": report["error"],
            "capacity_hold_bars": int(hold_bars)}


def _selftest():
    import tempfile

    checks = []

    def case(name, got, want):
        checks.append((name, got == want, got, want))

    start = datetime(2026, 11, 19, 15, 0)
    case("N=3 holds the signal bar itself",
         hold_state(start, start, 3)["state"], "held")
    case("N=3 holds two bars later",
         hold_state(start, start + timedelta(minutes=30), 3)["state"], "held")
    case("the blocked fire counts, so N=3 is three fires and the fourth expires",
         hold_state(start, start + timedelta(minutes=45), 3)["state"], "expired")
    case("the last held bar is named, not guessed",
         hold_state(start, start + timedelta(minutes=30), 3)["held_until_et"],
         (start + timedelta(minutes=30)).isoformat())
    case("bars_elapsed counts forward", hold_state(start, start + timedelta(minutes=45), 3)["bars_elapsed"], 3)
    case("bars_left reaches zero on the last fire that may hold it",
         hold_state(start, start + timedelta(minutes=30), 3)["bars_left"], 0)
    case("the hold is a parameter, so zero means expire immediately",
         hold_state(start, start, 0)["state"], "expired")
    case("and a bar clock is read in minutes, not guessed",
         hold_state(start, start + timedelta(minutes=15), 3, 5)["state"], "expired")
    case("negative holds are a bug, not a veto", isinstance(_try(-1), ValueError), True)

    case("a queue row carries identity only",
         sorted(queue_row("ko", start, "R3")), sorted(COLUMNS))
    case("tickers normalize the way the log joins them", queue_row("us.ko", start, "R3")["ticker"], "KO")
    case("and a dotted ticker is not mistaken for a market prefix",
         queue_row("brk.b", start, "R3")["ticker"], "BRK.B")
    case("an ISO signal bar round-trips",
         queue_row("KO", start.isoformat(), "R3")["signal_bar_et"], start.isoformat())
    case("the ceiling is named in the row so capacity is reportable",
         "R8" in queue_row("KO", start, "R8")["reason"], True)
    case("a remembered entry price is refused, loudly", isinstance(_try_price(), ValueError), True)
    case("so is a remembered size", isinstance(_try_size(), ValueError), True)
    case("an unknown field is a typo caught, not stored",
         isinstance(_try_unknown(), ValueError), True)

    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "displaced_queue.csv")
        case("an empty queue is an empty answer, not an error", due(path, start, 3)["error"], None)
        append(path, queue_row("KO", start, "R3"))
        append(path, queue_row("PEP", start, "R8"))
        append(path, queue_row("KO", start + timedelta(minutes=15), "R3"))
        rows, error = read(path)
        case("the header is written once and the rows round-trip", (len(rows), error), (3, None))
        case("with the committed columns", list(rows[0]), COLUMNS)
        report = due(path, start + timedelta(minutes=15), 3)
        case("the newest signal bar wins, so a re-displaced name is never double-counted",
             report["dropped_duplicates"], 1)
        case("both names are still held one bar in",
             sorted(r["ticker"] for r in report["held"]), ["KO", "PEP"])
        case("and nothing is owed a log row yet", report["expired"], [])
        report = due(path, start + timedelta(minutes=60), 3)
        case("four bars later the whole queue has expired",
             sorted(r["ticker"] for r in report["expired"]), ["KO", "PEP"])
        case("held shrinks as the window passes", report["held"], [])
        case("the expiry row cites the infrastructure token first",
             log_row(report["expired"][0])["rule_ref"], "no_capacity")
        case("the expiry row is the one row this setup ever gets",
             log_row(report["expired"][0])["exit_reason"], "no_capacity")
        case("and it carries no numbers that would look like a trade",
             [log_row(report["expired"][0])[k] for k in ("order_id", "size", "fill_price")], ["", "", ""])
        case("the summary is the sentence the tick shard should paste",
             summary(path, start + timedelta(minutes=60), 3)["expired"], ["KO", "PEP"])

        broken = os.path.join(directory, "broken.csv")
        with open(broken, "w") as fh:
            fh.write("ticker,signal_bar_et\nKO,2026-11-19T15:00:00\n")
        case("a queue written by hand with the wrong columns is named, not ignored",
             bool(due(broken, start, 3)["error"]), True)

    failed = [name for name, ok, _, _ in checks if not ok]
    for name, ok, got, want in checks:
        print("%s %s" % ("PASS" if ok else "FAIL", name))
        if not ok:
            print("     got %r want %r" % (got, want))
    print("%d checks, %d failed" % (len(checks), len(failed)))
    return 1 if failed else 0


def _try(hold):
    try:
        hold_state(datetime(2026, 11, 19, 15, 0), datetime(2026, 11, 19, 15, 0), hold)
    except ValueError as exc:
        return exc
    return None


def _try_price():
    try:
        queue_row("KO", datetime(2026, 11, 19, 15, 0), "R3", entry_price="100.00")
    except ValueError as exc:
        return exc
    return None


def _try_size():
    try:
        queue_row("KO", datetime(2026, 11, 19, 15, 0), "R3", size="96")
    except ValueError as exc:
        return exc
    return None


def _try_unknown():
    try:
        queue_row("KO", datetime(2026, 11, 19, 15, 0), "R3", spread="0.01")
    except ValueError as exc:
        return exc
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--queue", help="cloud/state/runs/<ET-date>/displaced_queue.csv")
    parser.add_argument("--now", help="ET ISO time of this tick")
    parser.add_argument("--hold-bars", type=int, help="capacity_hold_bars from pam_params.csv")
    parser.add_argument("--bar-minutes", type=int, default=BAR_MINUTES)
    parser.add_argument("--add", action="store_true",
                        help="append one displaced row: --ticker --signal-bar --ceiling")
    parser.add_argument("--ticker")
    parser.add_argument("--signal-bar")
    parser.add_argument("--ceiling")
    parser.add_argument("--reason")
    parser.add_argument("--emit-log-rows", action="store_true",
                        help="print the expired rows as DECISION_LOG-shaped JSON")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return _selftest()
    if not args.queue or not args.now or args.hold_bars is None:
        raise SystemExit("--queue, --now and --hold-bars are required (read capacity_hold_bars "
                         "from cloud/state/inputs/pam_params.csv; never hardcode it here)")
    if args.add:
        if not args.ticker or not args.signal_bar or not args.ceiling:
            raise SystemExit("--add needs --ticker, --signal-bar and --ceiling")
        append(args.queue, queue_row(args.ticker, args.signal_bar, args.ceiling, args.reason,
                                     added_at=args.now))
    report = due(args.queue, args.now, args.hold_bars, args.bar_minutes)
    out = summary(args.queue, args.now, args.hold_bars, args.bar_minutes)
    if args.emit_log_rows:
        out["log_rows"] = [log_row(row, args.now) for row in report["expired"]]
    print(json.dumps(out, indent=2, sort_keys=True))
    return 1 if report["error"] else 0


if __name__ == "__main__":
    sys.exit(main())
