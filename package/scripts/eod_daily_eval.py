#!/usr/bin/env python3
"""The cloud half of the daily evaluation (N127): runs inside the EOD report session, offline, best-effort.

`scripts/p178_daily_eval.sh` is the Mac path (a local `qoder -p` makes the kline calls). In the cloud the
report agent makes the kline turn itself and the harness saves the answers to disk; this script does the rest:

    python3 scripts/eod_daily_eval.py symbols --date 2026-11-20 --log <DECISION_LOG.csv> --out /data/out/symbols.txt
        -> prints the day's candidate symbols (US.XXX, one per line) for the agent's ONE kline turn
    python3 scripts/eod_daily_eval.py run --date 2026-11-20 --log <DECISION_LOG.csv> --stage /data/out
        -> collects the saved kline answers into <stage>/_temp/daily/<date>/bars, then runs shadow_replay,
           book_compare, d4_check and daily_report, writing under <stage> exactly where they live in the repo:
             _temp/daily/<date>/{report.md,summary.json,aggregate.json,results.csv,book_compare.json,
                                 symbols.txt,eod_status.json}   and   cloud/state/risk/d4_status.json
           so pam_state.sh can push them by path.

BEST-EFFORT BY DESIGN: every step is isolated; a failing step is recorded in eod_status.json and never stops
the next one or the caller (exit 0 unless NOTHING could be written). The EOD report's own duties (the log fold,
the risk observation, the session report) come first and do not depend on this.
Tests: python3 scripts/test_eod_daily_eval.py
"""
import argparse
import csv
import datetime
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import daily_collect_bars  # noqa: E402


def et_date_of(ts_text, shift_hours=5):
    try:
        ts = datetime.datetime.fromisoformat(ts_text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (ts - datetime.timedelta(hours=shift_hours)).date().isoformat()


def day_symbols(log_path, date):
    """Candidate symbols for one ET session date: log rows with a price plan whose row time or signal bar falls
    on that date. Same rule as p178_daily_eval.sh."""
    out = []
    with open(log_path, newline="") as fh:
        for row in csv.DictReader(fh):
            ticker = (row.get("ticker") or "").strip().upper()
            if not ticker or ticker == "NONE" or not (row.get("entry") or "").strip():
                continue
            on_day = et_date_of(row.get("ts", "")) == date
            sig = (row.get("signal_bar") or "").strip()
            if not on_day and sig.isdigit():
                sig_dt = datetime.datetime.fromtimestamp(int(sig), datetime.timezone.utc)
                on_day = (sig_dt - datetime.timedelta(hours=5)).date().isoformat() == date
            if on_day:
                symbol = ticker if ticker.startswith("US.") else "US." + ticker
                if symbol not in out:
                    out.append(symbol)
    return out


def step(name, argv, status, cwd=None):
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=600, cwd=cwd)
        status["steps"][name] = {"rc": done.returncode, "tail": (done.stdout + done.stderr).strip().splitlines()[-3:]}
        return done.returncode
    except (OSError, subprocess.SubprocessError) as error:
        status["steps"][name] = {"rc": None, "error": str(error)[:200]}
        return None


def run(date, log_path, stage, bars_dir=None, harvest_dirs=None):
    day = os.path.join(stage, "_temp", "daily", date)
    os.makedirs(day, exist_ok=True)
    risk_dir = os.path.join(stage, "cloud", "state", "risk")
    os.makedirs(risk_dir, exist_ok=True)
    status = {"date": date, "log": log_path, "steps": {}, "written_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    wanted = day_symbols(log_path, date)
    with open(os.path.join(day, "symbols.txt"), "w") as fh:
        fh.write("\n".join(wanted) + ("\n" if wanted else ""))
    status["symbols"] = len(wanted)
    if bars_dir is None:
        bars_dir = os.path.join(day, "bars")
        try:
            got, missing = daily_collect_bars.collect(bars_dir, harvest_dirs, wanted or None)
            status["bars"] = {"collected": len(got), "missing": missing}
        except Exception as error:  # noqa: BLE001 - best effort: record and go on
            status["bars"] = {"error": str(error)[:200]}
            os.makedirs(bars_dir, exist_ok=True)
    py = sys.executable
    book = os.path.join(day, "book_compare.json")
    d4 = os.path.join(risk_dir, "d4_status.json")
    step("shadow_replay", [py, os.path.join(HERE, "shadow_replay.py"), "--log", log_path, "--bars-dir", bars_dir,
                           "--out-dir", day, "--date", date], status)
    step("book_compare", [py, os.path.join(HERE, "book_compare.py"), "--log", log_path, "--json", "--out", book], status)
    step("d4_check", [py, os.path.join(HERE, "d4_check.py"), "--log", log_path, "--out", d4], status)
    step("daily_report", [py, os.path.join(HERE, "daily_report.py"), "--date", date, "--log", log_path,
                          "--root", os.path.join(stage, "_temp", "daily"), "--d4-status", d4,
                          "--book-compare", book, "--quiet"], status)
    with open(os.path.join(day, "eod_status.json"), "w") as fh:
        json.dump(status, fh, indent=1, sort_keys=True)
        fh.write("\n")
    wrote = os.path.exists(os.path.join(day, "report.md"))
    print("eod daily eval %s: report %s | steps %s" % (
        date, "WRITTEN" if wrote else "NOT WRITTEN",
        ", ".join("%s=%s" % (k, v.get("rc")) for k, v in status["steps"].items())))
    return 0 if wrote or os.path.exists(os.path.join(day, "eod_status.json")) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("symbols")
    s.add_argument("--date", required=True)
    s.add_argument("--log", required=True)
    s.add_argument("--out")
    r = sub.add_parser("run")
    r.add_argument("--date", required=True)
    r.add_argument("--log", required=True)
    r.add_argument("--stage", required=True)
    r.add_argument("--bars-dir")
    r.add_argument("--from", dest="dirs", action="append", default=[])
    args = ap.parse_args(argv)
    if args.cmd == "symbols":
        symbols = day_symbols(args.log, args.date)
        if args.out:
            with open(args.out, "w") as fh:
                fh.write("\n".join(symbols) + ("\n" if symbols else ""))
        print("\n".join(symbols))
        return 0
    dirs = (list(args.dirs) + list(daily_collect_bars.scan_slice.HARVEST_DIRS)) if args.dirs else None
    return run(args.date, args.log, args.stage, args.bars_dir, dirs)


if __name__ == "__main__":
    raise SystemExit(main())
