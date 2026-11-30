#!/usr/bin/env python3
"""Collect the day's kline answers into a bars dir the shadow replay can read (offline, no network).

The moomoo MCP stores every large `quote_cur_kline` answer on disk and shows the agent only a pointer. Both
paths that need the bars - the local Mac run (`scripts/p178_daily_eval.sh`, a `qoder -p` session makes the
calls) and the cloud EOD run (the report agent makes the calls) - therefore end with the same step: copy the
saved answer files, one per symbol, to `<out>/<SYMBOL>.json`. `scripts/shadow_replay.py` reads those JSON
dumps directly (`load_bars`). This script is that step; it reuses `scan_slice.harvest`, which already knows
the harness layouts (`/tmp/qoder-mcp-outputs`, `/tmp/tool-outputs/mcp_*.txt`) and classifies a file by CONTENT.

    python3 scripts/daily_collect_bars.py --out _temp/daily/2026-11-20/bars [--from DIR ...] [--symbols FILE]

Exit 0 if every wanted symbol was collected (or no list was given and at least one file was), 1 if some
wanted symbol has no answer (they are listed, never silently dropped), 2 if nothing was found.
Tests: python3 scripts/test_daily_collect_bars.py
"""
import argparse
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scan_slice  # noqa: E402


def collect(out_dir, dirs=None, wanted=None):
    paths = scan_slice.harvest(dirs or None, kind="kline")
    os.makedirs(out_dir, exist_ok=True)
    got = {}
    for path in paths:
        try:
            doc = scan_slice._load_json(path)
        except (ValueError, OSError):
            continue
        rows = scan_slice._harvest_rows(doc)
        code = scan_slice.payload_code(rows or [], path)
        if not code:
            continue
        if wanted and code not in wanted:
            continue
        target = os.path.join(out_dir, code.replace("/", "_") + ".json")
        shutil.copyfile(path, target)
        got[code] = target
    missing = sorted(set(wanted or []) - set(got))
    return got, missing


def read_symbols(path):
    out = []
    with open(path) as fh:
        for line in fh:
            token = line.strip().split(",")[0].strip()
            if token and not token.lower().startswith(("symbol", "#")):
                out.append(token if token.startswith("US.") else "US." + token)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--from", dest="dirs", action="append", default=[], help="extra harvest dir (repeatable)")
    ap.add_argument("--symbols", help="file of wanted symbols, one per line (US. prefix optional)")
    args = ap.parse_args(argv)
    wanted = read_symbols(args.symbols) if args.symbols else None
    dirs = list(args.dirs) or None
    if dirs:
        dirs = dirs + list(scan_slice.HARVEST_DIRS)
    got, missing = collect(args.out, dirs, wanted)
    print("collected %d symbol(s) into %s" % (len(got), args.out))
    if missing:
        print("MISSING (no kline answer on disk): %s" % ", ".join(missing))
    if not got:
        return 2
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
