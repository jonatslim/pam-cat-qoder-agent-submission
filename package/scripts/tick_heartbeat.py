#!/usr/bin/env python3
"""One decision-log row for a tick that had nothing to evaluate (empty-tick short path).

A tick whose scan returned zero candidates, on a flat book with nothing placed, has no gate, executor
or reconcile work. It still owes the log one row (N52: every evaluation, rejects and empty ticks included).
Until now the lead dispatched pam-4-report to write that row, which cost a full child session (~600 s).
This script writes the same row as a 23-column SHARD CSV; the report role folds it with its normal
`pam_ledger.py --fold` (it is the only writer of DECISION_LOG.csv - this script never touches the log).

    python3 scripts/tick_heartbeat.py --date 2026-11-19 --label 1400 --signal-bar-epoch 1795114800 \
        --ts 2026-11-19T19:07:05Z --entry-window OPEN --slice-size 15 --names-scanned 15 \
        --rejects "29 current_bar_is_not_an_EXE_sign + 31 no_setup_pattern_completed" \
        --out-dir cloud/state/runs/2026-11-19

Prints the shard path. Tests: python3 scripts/test_tick_heartbeat.py
"""

import argparse
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pam_ledger  # noqa: E402  (the log contract: columns and canonical forms)

LIMIT_TOKENS = ("R1", "R2", "R3", "R4", "R6", "R7", "R8")


def heartbeat_row(args):
    window = args.entry_window.upper()
    gate = ";".join("%s n-e" % t for t in LIMIT_TOKENS) + ";entry_window " + window
    reason = ("NO CANDIDATES THIS TICK - M15 tick %s ET on %s: scan signals 0 of %s names "
              "(slice %s; rejects %s); gate, executor and reconcile not dispatched (empty candidate file, "
              "flat book, nothing placed; the minute monitor owns stops)"
              % (args.label, args.date, args.names_scanned, args.slice_size, args.rejects or "none listed"))
    row = {c: "" for c in pam_ledger.COLUMNS}
    row.update({
        "ts": args.ts, "ticker": "NONE", "tf": "M15", "book": "loose",
        "signal_bar": str(args.signal_bar_epoch), "gate_results": gate,
        "reason_if_rejected": reason, "rule_ref": "no_candidates",
    })
    return pam_ledger.normalise_row(row)


EXIT_BAD_SCAN = 4


def scan_problem(args):
    """Why this tick must NOT be logged as a clean empty tick, or None. A scan that read no bars (or missed
    some) yields signals 0 exactly like a quiet tape, so the heartbeat refuses it (N128)."""
    if str(args.names_scanned).strip() == "0":
        return "names-scanned is 0"
    cands = [args.scan_shard] if args.scan_shard else [
        os.path.join(d, "%s-scan.json" % args.label)
        for d in (args.out_dir, os.path.join("/data/out", args.out_dir))]
    for path in cands:
        if path and os.path.exists(path):
            try:
                import json
                scan = json.load(open(path)).get("scan", {})
            except (OSError, ValueError) as exc:
                return "scan shard %s unreadable (%s)" % (path, exc)
            if scan.get("names_missing_bars"):
                return "scan shard %s lists names_missing_bars %s" % (path, scan["names_missing_bars"][:10])
            if not scan.get("names_scanned"):
                return "scan shard %s has names_scanned 0" % path
            return None
    if args.scan_shard:
        return "scan shard %s does not exist" % args.scan_shard
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--date", required=True, help="ET session date, YYYY-MM-DD")
    ap.add_argument("--label", required=True, help="tick label HHMM (ET)")
    ap.add_argument("--signal-bar-epoch", type=int, required=True)
    ap.add_argument("--ts", required=True, help="UTC instant of the verdict, e.g. 2026-11-19T19:07:05Z")
    ap.add_argument("--entry-window", default="OPEN", choices=("OPEN", "CLOSED", "open", "closed"))
    ap.add_argument("--slice-size", default="?")
    ap.add_argument("--names-scanned", default="?")
    ap.add_argument("--rejects", default="")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--scan-shard", default=None,
                    help="the tick's scan shard JSON; default <out-dir>/<label>-scan.json (also under /data/out)")
    args = ap.parse_args(argv)
    problem = scan_problem(args)
    if problem:
        print("REFUSED: not an empty tick - %s. A failed scan is not a quiet tape; report it, write no "
              "heartbeat." % problem, file=sys.stderr)
        return EXIT_BAD_SCAN
    row = heartbeat_row(args)
    os.makedirs(args.out_dir, exist_ok=True)
    path = os.path.join(args.out_dir, "%s_heartbeat.csv" % args.label)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=pam_ledger.COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerow(row)
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
