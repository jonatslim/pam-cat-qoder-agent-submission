#!/usr/bin/env python3
"""Freeze the scan slice for one ET date BEFORE the open (N129; pam-0-health step 6, 22:15 SGT).

    python3 scripts/freeze_slice.py --clone /data/clone --out-root /data/out [--date 2026-11-23]
                                    [--ranked-csv /tmp/ranked.csv] [--size 60]

The slice is a fixed liquidity ranking (symbol,rank,turnover), written once per ET date to
cloud/state/runs/<date>/scan_slice_<date>.csv. Until now the first tick of the day built it with a pam-1-scan
child (~8.5 min, the only unattended path that ever ran quote_stock_screen). This script makes the first tick
find the file already there.

Order of preference, first that works wins:
  1. EXISTS    the clone already holds a slice for <date> with >= size rows: write nothing.
  2. SCREEN    --ranked-csv (the agent's quote_stock_screen ranking): kept only if, after dropping names that are
               not in the orderable universe (sp500_moomoo.csv minus cloud/universe/untradeable_*.csv) and
               duplicates, it still has >= size rows. The top `size` rows are written, re-ranked 1..size.
  3. FALLBACK  the newest earlier slice with >= size rows (scan_slice_<d>.csv, else scan_slice_<d>_full60.csv),
               top `size` rows. Used when the screen failed or was not given. Never silent: the line says so.
Exit 0 = a slice is in place (EXISTS/SCREEN/FALLBACK). Exit 5 = none could be written: the caller must say so
loudly and the first tick will fall back to its own pam-1-scan child. Prints one `SLICE source=... file=...` line.
"""
import argparse
import csv
import glob
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

EXIT_NO_SLICE = 5


def read_params(path):
    out = {}
    try:
        with open(path, newline="") as fh:
            for row in csv.reader(fh):
                if len(row) >= 2 and row[0] != "key":
                    out[row[0]] = row[1]
    except OSError:
        pass
    return out


def read_rows(path):
    """(symbol, turnover) rows from a slice-shaped CSV, header skipped, CR/LF tolerant."""
    rows = []
    with open(path, newline="") as fh:
        for i, row in enumerate(csv.reader(fh)):
            if not row or not row[0].strip():
                continue
            sym = row[0].strip()
            if i == 0 and not sym.startswith("US."):
                continue
            rows.append((sym, row[2].strip() if len(row) > 2 else ""))
    return rows


def orderable(clone):
    uni = set()
    with open(os.path.join(clone, "cloud/universe/sp500_moomoo.csv"), newline="") as fh:
        for row in csv.DictReader(fh):
            uni.add(row["moomoo_symbol"].strip())
    for path in glob.glob(os.path.join(clone, "cloud/universe/untradeable_*.csv")):
        with open(path, newline="") as fh:
            for row in csv.DictReader(fh):
                uni.discard(row["moomoo_symbol"].strip())
    return uni


def write_slice(path, rows, size):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["symbol", "rank", "turnover"])
        for rank, (sym, turn) in enumerate(rows[:size], 1):
            w.writerow([sym, rank, turn])


def orderable_order(clone):
    """The orderable universe as an ordered list: sp500_moomoo.csv file order minus the untradeable lists."""
    bad = set()
    for path in glob.glob(os.path.join(clone, "cloud/universe/untradeable_*.csv")):
        with open(path, newline="") as fh:
            bad |= {row["moomoo_symbol"].strip() for row in csv.DictReader(fh)}
    with open(os.path.join(clone, "cloud/universe/sp500_moomoo.csv"), newline="") as fh:
        return [s for s in (row["moomoo_symbol"].strip() for row in csv.DictReader(fh)) if s not in bad]


def earlier_slice(clone, date, size):
    try:
        listing = os.listdir(os.path.join(clone, "cloud/state/runs"))
    except OSError:
        return None, []
    days = sorted((d for d in listing if len(d) == 10 and d[4] == "-" and d < date), reverse=True)
    for d in days:
        for name in ("scan_slice_%s.csv" % d, "scan_slice_%s_full60.csv" % d):
            path = os.path.join(clone, "cloud/state/runs", d, name)
            if os.path.isfile(path):
                rows = read_rows(path)
                if len(rows) >= size:
                    return path, rows
    # Raising scan_slice_size above every earlier slice left a failed screen with source=NONE (exit 5) and an
    # 8.5 min pam-1-scan child on the first tick; a shorter earlier ranking is the better degradation.
    best, best_rows = None, []
    for d in days:
        for name in ("scan_slice_%s.csv" % d, "scan_slice_%s_full60.csv" % d):
            path = os.path.join(clone, "cloud/state/runs", d, name)
            if os.path.isfile(path):
                rows = read_rows(path)
                if len(rows) > len(best_rows):
                    best, best_rows = path, rows
    return best, best_rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--clone", default="/data/clone")
    ap.add_argument("--out-root", default="/data/out")
    ap.add_argument("--date", default=datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d"),
                    help="ET session date; default today in New York (22:15 SGT is 09:15 ET the same day)")
    ap.add_argument("--size", type=int, default=None, help="default scan_slice_size from pam_params.csv")
    ap.add_argument("--ranked-csv", default=None, help="the screen's ranking: symbol,rank,turnover")
    args = ap.parse_args(argv)

    size = args.size or int(read_params(os.path.join(args.clone, "cloud/state/inputs/pam_params.csv"))
                            .get("scan_slice_size", 60))
    rel = "cloud/state/runs/%s/scan_slice_%s.csv" % (args.date, args.date)
    have = os.path.join(args.clone, rel)
    if os.path.isfile(have) and len(read_rows(have)) >= size:
        print("SLICE source=EXISTS file=%s rows=%d size=%d" % (rel, len(read_rows(have)), size))
        return 0
    out = os.path.join(args.out_root, rel)

    why = "no --ranked-csv given"
    if args.ranked_csv:
        try:
            ok, seen, kept, dropped = orderable(args.clone), set(), [], 0
            for sym, turn in read_rows(args.ranked_csv):
                if sym in ok and sym not in seen:
                    seen.add(sym)
                    kept.append((sym, turn))
                else:
                    dropped += 1
            if len(kept) >= size:
                write_slice(out, kept, size)
                print("SLICE source=SCREEN file=%s rows=%d size=%d dropped_not_orderable_or_dup=%d"
                      % (rel, size, size, dropped))
                return 0
            # Florence 2026-11-21: the slice is the whole orderable S&P list in blocks for the parallel leads, and the
            # turnover screen only orders it (its top rows are the S&P names that trade most; the rest rank below any
            # sensible `limit`). A short screen is therefore completed from the orderable list, in file order, instead
            # of discarded: coverage of every orderable name matters more than the order of the tail.
            if kept:
                fill = [s for s in orderable_order(args.clone) if s not in seen]
                total = kept + [(s, "") for s in fill]
                if len(total) >= min(size, len(ok)):
                    write_slice(out, total, size)
                    print("SLICE source=SCREEN+FILL file=%s rows=%d size=%d screened=%d filled_from_orderable_list=%d "
                          "dropped_not_orderable_or_dup=%d" % (rel, min(len(total), size), size, len(kept),
                                                              min(len(total), size) - min(len(kept), size), dropped))
                    return 0
            why = "screen gave %d usable names (< %d) after dropping %d" % (len(kept), size, dropped)
        except (OSError, KeyError) as exc:
            why = "ranked csv unusable (%s)" % exc

    src, rows = earlier_slice(args.clone, args.date, size)
    if src:
        write_slice(out, rows, size)
        print("SLICE source=FALLBACK%s file=%s rows=%d size=%d from=%s reason=%s"
              % ("" if len(rows) >= size else "_SHORT", rel, min(len(rows), size), size,
                 os.path.relpath(src, args.clone), why))
        print("WARNING: today's slice is the previous ranking, not a fresh screen (%s)" % why, file=sys.stderr)
        return 0
    print("SLICE source=NONE reason=%s; no earlier slice with >= %d rows" % (why, size))
    return EXIT_NO_SLICE


if __name__ == "__main__":
    sys.exit(main())
