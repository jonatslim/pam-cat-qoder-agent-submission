#!/usr/bin/env python3
"""One-turn scan of the whole M15 slice: kline payloads -> scan.py -> sizing.py -> the scan shard.

Plumbing only. Every number still comes from scripts/scan.py and scripts/sizing.py, called with the
same arguments the role used to type by hand, and the shard keeps the field names the gate, the EOD
consolidation and the dashboard already read. What this removes is the ~100 model turns a 60-name
slice used to cost - one turn per `scan.py` run, one per candidate, then the hand-written 76 KB
shard - which is what made a scan 9-29 minutes instead of 2. Turn count, not call latency, is what
was blowing the M15 cadence.

    python3 scripts/scan_slice.py --selftest
    python3 scripts/scan_slice.py --payload '/tmp/pam_kline/*.json' --bars-dir /tmp/pam_bars \\
        --slice-file /tmp/pam_bars/slice.csv --snapshot-payload /tmp/pam_snap.json \\
        --tick 1130-scan --date 2026-11-19 --out /data/out/cloud/state/runs/2026-11-19/1130-scan.json \\
        --candidates-out /tmp/pam_bars/candidates.json

Bars arrive as the moomoo MCP payloads: the harness externalises a large tool result to a file and
hands the agent its path, so `--payload` takes those files (repeatable, globs allowed) and
`--bars-dir` caches the normalised per-name bars so a re-run costs no calls. Nothing here contacts
the broker, places an order, or decides a rule the scripts do not already encode.

A name that produces two qualifying signals (e.g. FS and DR on the same bar) gets one candidate row
per signal; its `per_name` size fields describe the first, and `candidate_count` says how many.
"""

import argparse
import contextlib
import csv
import glob
import importlib.util
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_BARS_DIR = "/tmp/pam_bars"
EXIT_SCAN_INCOMPLETE = 3  # any name without bars, or nothing scanned
SELF_PARAMS = "/tmp/pam_scan_slice_selftest/params.csv"
MARKET_PREFIXES = ("US.", "HK.", "SG.", "MY.", "JP.", "KR.", "AU.", "CN.")

try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:  # noqa: BLE001  # no tzdata on the box: labels only, never a decision input
    ET = timezone.utc


def load_module(name, path):
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_params(path):
    """pam_params.csv, typed. Only the keys this driver needs; sizing.py re-reads the file itself."""
    out = {}
    if not path or not os.path.exists(path):
        return out
    with open(path) as fh:
        for row in csv.DictReader(fh):
            key = ((row.get("parameter") if "parameter" in row else row.get("key")) or "").strip()
            value = (row.get("value") or "").strip()
            if not key:
                continue
            for cast in (int, float):
                try:
                    value = cast(value)
                    break
                except ValueError:
                    continue
            out[key] = value
    try:
        import tuning_overlay
        tuning_overlay.apply(out, path)
    except ImportError:
        pass
    return out


def _et(ms):
    return datetime.fromtimestamp(ms / 1000.0, timezone.utc).astimezone(ET)


def _expand(pattern):
    return sorted(glob.glob(pattern)) if any(c in pattern for c in "*?[") else [pattern]


POINTER_KEYS = ("file_path", "path")
POINTER_HINTS = ("moomoo", "kline", "quote", "qoder-mcp-outputs", "tool-result", "tmp")


def _load_json(path):
    try:
        with open(path) as fh:
            return json.loads(fh.read())
    except (ValueError, OSError):
        return None


def _pointer_target(doc, depth=0):
    """The externalised-result path anywhere inside `doc`, else None.

    The harness wraps the pointer (`{"result": {"file_path": "/tmp/...", "bytes": 180200}}`) and does
    not show the payload, so the model can only hand over the wrapper. The hint is required: a broker
    payload with an unrelated `path` key must still be read as itself.
    """
    if depth > 4 or not isinstance(doc, (dict, list)):
        return None
    if isinstance(doc, list):
        for item in doc:
            got = _pointer_target(item, depth + 1)
            if got:
                return got
        return None
    for key in POINTER_KEYS:
        value = doc.get(key)
        if isinstance(value, str) and value.startswith("/") and os.path.splitext(value)[1]:
            if any(h in value.lower() for h in POINTER_HINTS):
                return value
    for value in doc.values():
        got = _pointer_target(value, depth + 1)
        if got:
            return got
    return None


def resolve_pointers(obj, depth=0, label="inline"):
    """-> [(source_path, parsed_doc)] for every payload reachable from `obj`.

    `obj` is what the role can actually hand over: the MCP answer inline, a saved answer file, an array
    of answers from one batched turn, or - the common case, because a `num=370` answer is never shown
    to the model - the externalised pointer the harness leaves in its place. A pointer whose file is
    gone reports itself as `missing:<path>` with no document, so the caller says a data call failed
    instead of scanning one name fewer and calling the tick clean.
    """
    if isinstance(obj, str):
        text = obj.strip()
        if text[:1] in ("{", "[", '"'):
            try:
                obj = json.loads(text)
            except ValueError:
                return []
            return _resolve(obj, depth, label)
        if text.startswith("/") and os.path.isfile(text):
            doc = _load_json(text)
            if doc is None:
                return []
            return _resolve(doc, depth, text)
        return []
    return _resolve(obj, depth, label)


def _resolve(doc, depth, label):
    if doc is None or depth > 4:
        return []
    if isinstance(doc, list):
        out = []
        for item in doc:
            out.extend(_resolve(item, depth + 1, label))
        return out
    if not isinstance(doc, dict):
        return []
    if _find_klines(doc):
        return [(label, doc)]
    target = _pointer_target(doc)
    if target:
        if not os.path.isfile(target):
            return [("missing:" + target, None)]
        sub = _load_json(target)
        if sub is None:
            return [("unreadable:" + target, None)]
        return _resolve(sub, depth + 1, target)
    return [(label, doc)]


# The coordinator (pam-lead) runs the scan inline since 2026-11-20 and the harness stores ITS externalised
# answers as /tmp/tool-outputs/mcp_<hash>.txt - no tool name in the file name - so a file is classified by
# its CONTENT there (kline rows carry `code`; a snapshot answer has none): the 15:15 ET tick of 2026-11-19
# found "no bars returned" for all 15 names because only the named files were looked for.
HARVEST_DIRS = (os.path.join(tempfile.gettempdir(), "qoder-mcp-outputs"),
                "/tmp/qoder-mcp-outputs", "/tmp/qoder-501/*/qoder-mcp-outputs",
                os.path.join(tempfile.gettempdir(), "qoder-501", "*", "qoder-mcp-outputs"),
                "/tmp/tool-outputs")
HARVEST_GLOBS = ("moomoo-mcp_quote_cur_kline", "mcp_")
HARVEST_SNAPSHOT_GLOBS = ("moomoo-mcp_quote_market_snapshot", "mcp_")


def _harvest_rows(doc):
    """The rows an answer file is about: kline bars, or a snapshot's quote list.

    Snapshot answers carry no `kline_list` at all - one `quote_market_snapshot` answer holds a `data`
    array of rows for the whole slice - so a klines-only filter silently harvests zero spreads and
    every candidate ships as spread-unknown.
    """
    if doc is None:
        return None
    rows = _find_klines(doc)
    if rows:
        return rows
    data = doc.get("data") if isinstance(doc, dict) else doc
    return data if isinstance(data, list) else None


def harvest(dirs=None, globs=HARVEST_GLOBS, kind=None):
    """Every externalised moomoo kline answer this sandbox left on disk, newest per code.

    A `num=370` answer is never shown to the model: the harness writes the JSON to a temp file and
    hands back a pointer with a preview. So the bars are already on disk, and reading them here means
    the role types no payload text at all - the whole slice pull becomes one short command instead of
    60 answers plus 60 transcriptions. Newest file per code, so a name pulled twice in one session is
    scanned once, with the later bars.
    """
    found = {}
    for pattern in dirs or HARVEST_DIRS:
        for root in _expand(pattern):
            if not os.path.isdir(root):
                continue
            for name in globs:
                for path in sorted(glob.glob(os.path.join(root, name + "*"))):
                    try:
                        doc = _load_json(path)
                    except (ValueError, OSError):
                        continue
                    if kind == "snapshot" and _find_klines(doc):
                        continue  # a kline answer found by the content-sniffing "mcp_" glob
                    if kind == "kline" and not _find_klines(doc):
                        continue  # a snapshot (or anything else) found by the "mcp_" glob
                    rows = _harvest_rows(doc)
                    code = payload_code(rows or [], path) if rows else None
                    if not code:
                        continue
                    try:
                        stamp = os.path.getmtime(path)
                    except OSError:
                        continue
                    if code not in found or stamp >= found[code][0]:
                        found[code] = (stamp, path)
    paths, seen = [], set()
    for _, path in sorted(found.values()):
        if path not in seen:
            seen.add(path)
            paths.append(path)
    return paths


def payload_docs(patterns, notes, what="kline"):
    """Yield (source_label, doc) for every `--payload` / `--snapshot-payload` argument given.

    One argument may be a file, a glob, an inline JSON payload, an inline array of them, or the
    pointer text the harness printed instead of the payload. Anything that yields no document is
    noted, never dropped quietly.
    """
    for pattern in patterns or []:
        text = pattern.strip()
        paths = [text] if text[:1] in ("{", "[", '"') else _expand(text)
        if not paths:
            notes.append("%s payload matches no file: %s" % (what, text[:120]))
            continue
        for path in paths:
            got = resolve_pointers(path)
            if not got:
                notes.append("%s payload unreadable: %s" % (what, path if path.startswith("{") else os.path.basename(path)))
            for label, doc in got:
                if doc is None:
                    notes.append("%s payload %s: %s" % (what, os.path.basename(label.split(":")[-1]),
                                                        "pointer file is gone" if label.startswith("missing:")
                                                        else "pointer file is not JSON"))
                    continue
                yield label, doc


def _find_klines(obj):
    """Locate a moomoo kline list anywhere in a payload (nested dict, list, or JSON string)."""
    if isinstance(obj, str):
        text = obj.strip()
        if text.startswith("{") or text.startswith("["):
            try:
                return _find_klines(json.loads(text))
            except ValueError:
                return None
        return None
    if isinstance(obj, dict):
        for key in ("kline_list", "klines", "candlesticks", "bars"):
            if isinstance(obj.get(key), list):
                return obj[key]
        for value in obj.values():
            got = _find_klines(value)
            if got is not None:
                return got
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        if "time_key" in obj[0] or "close_price" in obj[0]:
            return obj
    return None


def normalise_bars(rows):
    """Moomoo kline rows -> the keys scan.py loads. Non-numeric rows are dropped, never guessed at."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        try:
            out.append({"time": int(row.get("time_key", row.get("time"))),
                        "open": float(row.get("open_price", row.get("open"))),
                        "high": float(row.get("high_price", row.get("high"))),
                        "low": float(row.get("low_price", row.get("low"))),
                        "close": float(row.get("close_price", row.get("close"))),
                        "volume": float(row.get("volume", 0) or 0)})
        except (TypeError, ValueError):
            continue
    out.sort(key=lambda b: b["time"])
    return out


def payload_code(rows, path):
    """The moomoo code, taken from the payload itself. split('.') on a filename truncates BRK.B."""
    for row in rows or []:
        if isinstance(row, dict) and row.get("code"):
            return str(row["code"])
    stem = os.path.basename(path).split(".json")[0].split(".txt")[0]
    for token in stem.split("_"):
        if token.startswith(MARKET_PREFIXES):
            return token
    return None


def ingest(payloads, bars_dir):
    """-> (code: (file, bars), notes). Cached bars are reused; fresh payloads overwrite them."""
    os.makedirs(bars_dir, exist_ok=True)
    have, notes = {}, []
    for name in sorted(os.listdir(bars_dir)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(bars_dir, name)
        try:
            with open(path) as fh:
                rows = json.load(fh)
        except (ValueError, OSError):
            continue
        klines = rows if isinstance(rows, list) else _find_klines(rows)
        bars = normalise_bars(klines)
        if bars:
            # Keyed by the code inside the file: a cached payload landing in the bars directory
            # would otherwise be indexed under its filename and silently duplicate the name.
            code = payload_code(klines, name) or name[:-5]
            have[code] = (path, bars)
    for label, doc in payload_docs(payloads, notes):
        rows = _find_klines(doc)
        code = payload_code(rows or [], label)
        bars = normalise_bars(rows)
        if not code or not bars:
            notes.append("no usable kline_list in %s" % os.path.basename(label)[:120])
            continue
        dest = os.path.join(bars_dir, code + ".json")
        with open(dest, "w") as fh:
            json.dump(bars, fh, separators=(",", ":"), sort_keys=True)
        have[code] = (dest, bars)
    return have, notes


def pick_signal_bar(have, codes, wanted=None):
    """The newest bar the slice agrees on. One name that already returned the forming bar must not
    drag every other name onto an unfinished bar, so take the modal newest time_key."""
    if wanted:
        return int(wanted)
    keys = [have[c][1][-1]["time"] for c in codes if c in have and have[c][1]]
    return Counter(keys).most_common(1)[0][0] if keys else None


def trim(bars, signal_bar, keep):
    tail = [b for b in bars if b["time"] <= signal_bar]
    return tail[-keep:] if keep else tail


def half_of(codes, half, leads=2):
    """Multi-lead mode: lead A takes the first ceil(n/leads) ranked names, B the next block, and so on. None = all.
    Two leads is the A/B 'halves' mode; Florence 2026-11-21 runs five (A-E) on a 300-name slice."""
    if not half:
        return list(codes)
    size = -(-len(codes) // max(1, int(leads)))
    idx = ord(half.upper()) - ord("A")
    return list(codes[idx * size:(idx + 1) * size])


def read_slice(path):
    """First column of the ranked slice CSV; bare tickers get the moomoo US. prefix back. BRK.B has
    a dot in the ticker itself, so only a real market prefix counts as already-qualified."""
    codes = []
    if not path or not os.path.exists(path):
        return codes
    with open(path) as fh:
        for line in fh.read().strip().splitlines():
            cell = line.split(",")[0].strip().upper()
            if not cell or cell in ("SYMBOL", "CODE", "TICKER"):
                continue
            codes.append(cell if cell.startswith(MARKET_PREFIXES) else "US." + cell)
    return codes


def _book_price(levels, side):
    """Best bid = the highest bid level, best ask = the lowest ask level. Not 'the first row': the
    level order is the broker's business, the definition of top-of-book is arithmetic."""
    prices = []
    for level in levels or []:
        if isinstance(level, dict):
            for key in ("price", "bid_price", "ask_price"):
                if level.get(key):
                    prices.append(float(level[key]))
                    break
    if not prices:
        return None
    return max(prices) if side == "bid" else min(prices)


def snapshots(payload_paths, notes=None):
    """code -> the raw snapshot row plus the derived spread, from quote_market_snapshot payloads."""
    out = {}
    for label, doc in payload_docs(payload_paths, notes, what="snapshot"):
        rows = doc.get("data") if isinstance(doc, dict) else doc
        # This MCP build answers {"data": {"snapshot_list": [...]}}; iterating that dict yielded its key strings, every
        # one failed the isinstance guard below, and the scan silently saw zero snapshot rows (found 2026-11-20 by the
        # universe validation: 478 codes, 478 valid rows, snapshot_rows 0).
        if isinstance(rows, dict):
            rows = rows.get("snapshot_list") or rows.get("snapshots") or []
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            code = row.get("code") or row.get("symbol")
            if not code:
                continue
            rec = dict(row)
            rec.setdefault("bid", _book_price(row.get("bid_list"), "bid"))
            rec.setdefault("ask", _book_price(row.get("ask_list"), "ask"))
            if rec.get("bid") is not None and rec.get("ask") is not None:
                if rec["ask"] >= rec["bid"]:
                    rec["spread"] = round(rec["ask"] - rec["bid"], 6)
            out[code] = rec
    return out


def tradability(snap, min_price, min_cap):
    """Contest minimums read off the same snapshot row the role used to eyeball."""
    if not snap:
        return None
    last = snap.get("last_price") or snap.get("bid")
    cap = snap.get("total_market_val")
    return {"min_price_usd": min_price, "min_market_cap_usd": min_cap,
            "price_ge_min": last is not None and float(last) >= min_price,
            "mktcap_ge_min": cap is not None and float(cap) >= min_cap,
            "sec_status": snap.get("sec_status"), "suspension": snap.get("suspension"),
            "lot_size": snap.get("lot_size"), "update_time_ms": snap.get("update_time"),
            "note": "from the quote_market_snapshot payload; instrument type still needs "
                    "quote_stock_basicinfo once per session"}


def universe_counts(extra_csvs):
    """Row counts, so `coverage` is arithmetic and not a remembered number."""
    main = os.path.join(REPO, "cloud/universe/sp500_moomoo.csv")
    if not os.path.exists(main):
        return None
    with open(main) as fh:
        rows = sum(1 for _ in csv.DictReader(fh))
    excluded = []
    for path in extra_csvs or []:
        if not os.path.exists(path):
            continue
        with open(path) as fh:
            excluded.append({"file": os.path.relpath(path, REPO),
                             "rows": sum(1 for _ in csv.DictReader(fh))})
    return {"csv": os.path.relpath(main, REPO), "rows": rows, "excluded": excluded,
            "orderable_names": rows - sum(e["rows"] for e in excluded)}


def as_argv(cmd, default):
    """The CLI hands a string, a caller in-process hands a list; `list()` on a string is characters."""
    if cmd is None:
        return list(default)
    return shlex.split(cmd) if isinstance(cmd, str) else list(cmd)


def run_clock(cmd):
    argv = as_argv(cmd, [sys.executable, os.path.join(HERE, "compliance.py"), "--mode", "clock"])
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"cmd": " ".join(argv), "exit": None, "output": None, "error": str(exc)}
    try:
        output = json.loads(proc.stdout)
    except ValueError:
        output = None
    return {"cmd": " ".join(argv), "exit": proc.returncode, "output": output,
            "stderr": "" if output is not None else (proc.stderr or "")[:300]}


def blackout_at_signal_bar(path, signal_bar):
    """The same §0.3 helper compliance.py's entry gate uses, evaluated at the signal bar. No new rule:
    the ±15 min / star>=3 window lives in compliance.py and is covered by its own selftest."""
    if not signal_bar:
        return None
    comp = load_module("pam_compliance_scan", os.path.join(HERE, "compliance.py"))
    table = path or str(comp.BLACKOUT)
    events, error = comp.load_blackout(table)
    status = comp.blackout_status(events, None, comp.timestamp(signal_bar), error)
    return {"file": table, "checked_at": "signal_bar", "star_threshold": status["min_stars"],
            "window_minutes": status["window_minutes"], "status": status["status"],
            "matching_row": ("%s,%s,%d,%s" % (status["events"][0]["ts_et"],
                                              status["events"][0]["ticker_or_macro"],
                                              status["events"][0]["star"], status["events"][0]["kind"])
                             if status["events"] else None),
            "events": status["events"], "error": status["error"],
            "blackout_at_signal_bar": status["entries_blocked"],
            "rule": "no new entries within +/-15 min of a star>=3 macro print (compliance.py §0.3)",
            "note": "entry-only; exits and the flatten deadline are never gated here (N25)"}


def size_one(sizing_cmd, params_path, ticker, direction, entry, stop, target, atr20, close,
             spread, nav):
    argv = as_argv(sizing_cmd, [sys.executable, os.path.join(HERE, "sizing.py")]) + [
        "--params", params_path, "--ticker", ticker,
        "--direction", direction, "--entry", repr(entry), "--stop", repr(stop),
        "--target", repr(target), "--atr20", repr(atr20), "--close", repr(close),
        "--nav", repr(nav)]
    if spread is not None:
        argv += ["--spread", repr(spread)]
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "sizing could not run for %s: %s" % (ticker, exc)
    try:
        return json.loads(proc.stdout), None
    except ValueError:
        return None, "sizing output unparsable for %s: %s" % (ticker, (proc.stdout or proc.stderr)[:200])


def build_candidate(sig, res, code, ticker, bars, snap, params, nav, args, notes):
    """One candidate row, in the field names the gate and the EOD consolidation already read."""
    direction = sig["trade_direction"]
    entry = sig["entry_zone"][0] if direction == "long" else sig["entry_zone"][1]
    atr20, close = res.get("atr20_exp"), res.get("close")
    spread = (snap or {}).get("spread")
    sizing, err = size_one(args.sizing_cmd, args.params, ticker, direction, entry, sig["stop"],
                           sig["target"], atr20, close, spread, nav)
    if err:
        notes.append(err)
    sizing = sizing or {}
    friction = sizing.get("friction") or {}
    book = sig.get("book") or {}
    return {
        "symbol": code, "ticker": ticker, "direction": direction,
        "setup_class": sig["class"], "book": "loose",
        "entry": entry, "entry_zone": sig["entry_zone"], "stop": sig["stop"],
        "stop_candidates": sig["stop_candidates"], "stop_mode": sig["stop_mode"],
        "target": sig["target"], "target_rr": sig["target_rr"],
        "level": sig.get("level"), "expansion_in_atr": sig.get("expansion_in_atr"),
        "group_bars": sig.get("group_bars"), "k": sig.get("k"),
        "pivot_offset": sig.get("pivot_offset"),
        "atr20": atr20, "atr20_pct_of_close": book.get("atr_pct_of_close"),
        "flow": res.get("flow"), "sma50": res.get("sma50"), "exe_sign": res.get("exe_sign"),
        "close_position_in_range": res.get("close_position_in_range"),
        "preliminary_quantity": sizing.get("size", 0), "notional": sizing.get("notional", 0.0),
        "risk_intended": sizing.get("risk_intended"),
        "risk_realized": sizing.get("risk_realized", 0.0),
        "risk_realized_pct_of_intended": sizing.get("risk_realized_pct_of_intended"),
        "flags": sizing.get("flags", []), "reject_reasons": sizing.get("reject_reasons", []),
        "estimated_fees": friction.get("estimated_fees"),
        "net_target_reward": friction.get("net_target_reward"),
        "net_reward_risk": friction.get("net_reward_risk"),
        "per_name_cap_remaining": sizing.get("per_name_cap_remaining"),
        "spread_used": spread, "pass": sizing.get("pass", False), "legs": sizing.get("legs"),
        "signal_bar_time_key_ms": bars[-1]["time"], "snapshot": snap or None,
        "tradability": tradability(snap, params.get("contest_min_price", args.contest_min_price),
                                  params.get("contest_min_market_cap",
                                             args.contest_min_market_cap)),
        "rationale": rationale(sig, res, bars, snap, nav, spread, sizing),
    }


def rationale(sig, res, bars, snap, nav, spread, sizing):
    parts = ["%s %s on signal bar %s (%s ET), close %s, scan.py stop_mode=%s target_rr=%s" % (
        sig["class"], sig["trade_direction"], bars[-1]["time"],
        _et(bars[-1]["time"]).strftime("%H:%M"), res.get("close"), sig["stop_mode"],
        sig["target_rr"]),
        "atr20_exp=%s, flow=%s, sma50=%s, close_position_in_range=%s" % (
            res.get("atr20_exp"), res.get("flow"), res.get("sma50"),
            res.get("close_position_in_range"))]
    if sig.get("level") is not None:
        parts.append("level=%s expansion_in_atr=%s pivot_offset=%s group_bars=%s" % (
            sig.get("level"), sig.get("expansion_in_atr"), sig.get("pivot_offset"),
            sig.get("group_bars")))
    parts.append("sizing.py on NAV %s, spread=%s%s" % (
        nav, spread,
        " from quote_market_snapshot update_time %s" % snap.get("update_time")
        if snap and snap.get("update_time") else " (unknown: preliminary, size is an upper bound)"))
    if sizing.get("flags"):
        parts.append("flags=%s" % ",".join(sizing["flags"]))
    parts.append("PRELIMINARY sizing only - not entry approval")
    return "; ".join(str(p) for p in parts)


def main_scan(args):
    scanmod = load_module("pam_scan", os.path.join(HERE, "scan.py"))
    params = read_params(args.params)
    keep = args.keep or int(params.get("scan_bars_keep", 60))
    num_requested = int(params.get("scan_kline_num", 370))
    nav = args.nav if args.nav is not None else params.get("static_nav_basis")

    grabbed = harvest(args.harvest_dir or None, kind="kline") if args.harvest else []
    payloads = list(args.payload) + [path for path in grabbed if path not in args.payload]
    have, notes = ingest(payloads, args.bars_dir)
    if grabbed and not have:
        print("HARVEST FOUND NOTHING - %s holds no readable moomoo kline answer"
              % ", ".join(args.harvest_dir or HARVEST_DIRS))
        return 4
    codes = read_slice(args.slice_file) or sorted(have)
    all_codes = list(codes)
    codes = half_of(codes, getattr(args, "half", None), int(params.get("pipeline_leads") or 2))
    signal_bar = pick_signal_bar(have, codes, args.signal_bar)
    snap_grabbed = harvest(args.harvest_dir or None, HARVEST_SNAPSHOT_GLOBS, kind="snapshot") if args.harvest else []
    snap = snapshots(list(args.snapshot_payload) + [p for p in snap_grabbed
                                                   if p not in args.snapshot_payload], notes)
    universe = universe_counts(args.universe_csv)

    per_name, candidates, missing = [], [], []
    reject_breakdown = {}
    for code in codes:
        if code not in have:
            missing.append(code)
            continue
        bars = trim(have[code][1], signal_bar, keep)
        ticker = code.split(".")[-1]
        if len(bars) < 12:
            notes.append("%s: %d usable bars, under scan.py's 12-bar floor, not scanned"
                         % (code, len(bars)))
            reject_breakdown.setdefault("under_12_bars", []).append(ticker)
            continue
        res = scanmod.classify(bars, args.tick_size, args.stop_mode, args.target_rr)
        signals = res.get("signals") or []
        row = {"symbol": code, "rank": all_codes.index(code) + 1, "bars_used": len(bars),
               "newest_bar_time_key_ms": bars[-1]["time"], "close": res.get("close"),
               "exe_sign": res.get("exe_sign"),
               "close_position_in_range": res.get("close_position_in_range"),
               "atr20_exp": res.get("atr20_exp"), "sma50": res.get("sma50"),
               "flow": res.get("flow"), "signal_count": len(signals),
               "setup_classes": sorted({s["class"] for s in signals}),
               "rejects": list(res.get("rejects") or [])}
        for reason in row["rejects"]:
            reject_breakdown.setdefault(reason, []).append(ticker)
        rows = [build_candidate(sig, res, code, ticker, bars, snap.get(code), params, nav,
                                args, notes) for sig in signals]
        candidates.extend(rows)
        if rows:
            row["preliminary_size"] = rows[0]["preliminary_quantity"]
            row["preliminary_notional"] = rows[0]["notional"]
            row["risk_realized"] = rows[0]["risk_realized"]
            row["candidate_count"] = len(rows)
        per_name.append(row)

    all_pass = bool(candidates) and all(c["pass"] for c in candidates)
    shard = {
        "role": "pam-1-scan",
        "produced_by": "scripts/scan_slice.py (scan.py and sizing.py output verbatim; see its docstring)",
        "tick_label": args.tick,
        "et_session_date": args.date,
        "fire_time_et": args.fire_time_et or (_et(signal_bar).isoformat() if signal_bar else None),
        "signal_bar_time_key_ms": signal_bar,
        "signal_bar_et": _et(signal_bar).strftime("%Y-%m-%d %H:%M:%S ET") if signal_bar else None,
        "timeframe": params.get("scan_tf", "M15"),
        "params_source": args.params,
        "params_used": {k: params[k] for k in ("scan_slice_size", "scan_tf", "risk_per_bullet",
                                                "per_ticker_notional_cap", "atr_clamp_threshold",
                                                "contest_min_price", "contest_min_market_cap",
                                                "static_nav_basis", "entry_window_start_et",
                                                "entry_window_end_et", "close_out_et",
                                                "scan_bars_keep", "scan_kline_num")
                        if k in params},
        "coverage": args.coverage or _coverage(len(codes), len(per_name), missing, universe),
        "universe": universe,
        "slice": {"size": len(codes), "source": args.slice_source or "the --slice-file CSV",
                  "staged_to": args.slice_file,
                  "ranking": args.slice_ranking or "not recorded by the caller",
                  "symbols_ranked": codes[:60]},
        "bars_pull": {"tool": "moomoo quote_cur_kline", "per_symbol_calls": len(codes),
                      "ktype": 7, "num_requested": num_requested, "num_kept_after_trim": keep,
                      "autype": 1, "extended_time": 0,
                      "trim_rule": "modal newest time_key across the slice, bars <= it, last %d "
                                   "(scan.py sees exactly the bars the per-name path saw)" % keep,
                      "forming_bar_present": (bool(signal_bar and any(
                          all_bars[-1]["time"] > signal_bar for _, all_bars in have.values())))
                      if signal_bar else None,
                      "payloads_ingested": len(have), "bars_dir": args.bars_dir,
                      "answer_files_harvested": len(grabbed),
                      "snapshot_answer_files_harvested": len(snap_grabbed),
                      "harvest_note": "the %d externalised quote_cur_kline answers under %s were read "
                                      "straight off disk; no bar text passed through the model"
                                      % (len(grabbed), ", ".join(args.harvest_dir or HARVEST_DIRS))
                      if grabbed else "no harvest: every bar came from --payload/--bars-dir",
                      "note": "quote_cur_kline takes one symbol per call; a num=%d payload is "
                              "externalised to a file by the harness, so the model reads the path "
                              "and never the candles" % num_requested},
        "compliance_clock": run_clock(args.compliance_cmd),
        "blackout_check": blackout_at_signal_bar(args.blackout_csv, signal_bar),
        "scan": {"script": "scripts/scan.py, called from scripts/scan_slice.py (verbatim)",
                 "args": "--stop-mode %s --target-rr %s --tick %s, bars trimmed to %d" % (
                     args.stop_mode, args.target_rr, repr(args.tick_size), keep),
                 "names_scanned": len(per_name), "signals": len(candidates),
                 "rejects": sum(1 for r in per_name if not r["signal_count"]),
                 "reject_breakdown": reject_breakdown,
                 "names_missing_bars": missing},
        "sizing": {"script": "scripts/sizing.py (run verbatim, one call per signal)",
                   "signal_count": len(candidates), "nav": nav, "open_names_at_check": [],
                   "spread_source": ("quote_market_snapshot bid/ask from the saved payload"
                                     if snap else "no snapshot payload given: spread unknown, "
                                                  "sizing is preliminary and an upper bound"),
                   "all_pass": all_pass,
                   "status": "PRELIMINARY - fee+spread estimate only, NOT approval; the gate pulls "
                             "the live book and reruns compliance.py --mode entry for the exact qty"},
        "totals": {"candidate_count": len(candidates),
                   "gross_notional_usd": round(sum(c["notional"] for c in candidates), 2),
                   "gross_risk_realized_usd": round(sum(c["risk_realized"] for c in candidates), 2),
                   "nav_usd": nav},
        "per_name": per_name,
        "candidates": candidates,
        "errors_and_notes": notes + list(args.note or []),
    }
    for path in args.extra_json or []:
        try:
            with open(path) as fh:
                shard.update(json.load(fh))
        except (ValueError, OSError) as exc:
            shard["errors_and_notes"].append("extra-json %s not merged: %s" % (path, exc))

    if args.out:
        _write(args.out, shard)
    # 2026-11-20 live: 14 candidates meant 32 broker answers for the model to retype inside the evidence window
    # (164 s against 120 s, every candidate rejected). Typing time scales with the candidate count, so the file the
    # gate reads holds the top `gate_max_candidates` by slice (turnover) rank and says what it deferred; the scan
    # shard above keeps every signal. 0 or absent = no cap.
    rank_of = {row["symbol"]: row["rank"] for row in per_name}
    cap = int(float(params.get("gate_max_candidates") or 0))
    # Strict-only (books_allowed names no loose book): strict is decided AFTER this file by lp_verify, so the file is
    # the wider LP pool and lp_verify applies gate_max_candidates to the strict survivors (Florence 2026-11-21).
    books = {b.strip() for b in str(params.get("books_allowed") or "strict|loose").replace(",", "|").split("|")}
    pool = int(float(params.get("lp_pool_size") or 0))
    if "loose" not in books and pool > 0:
        cap = pool
    ranked = sorted(candidates, key=lambda c: rank_of.get(c["symbol"], 10 ** 6))
    # One candidate per symbol: a name that signals twice (FS and DR on one bar) can only be opened once, and two rows
    # for one symbol made two identical capacity calls whose answers landed in the same millisecond, so the gate could
    # not pair them (2026-11-20 10:30 tick, UNH). The first in scan order goes to the gate; the twin is recorded.
    seen, uniq, twins = set(), [], []
    for c in ranked:
        (twins if c["symbol"] in seen else uniq).append(c)
        seen.add(c["symbol"])
    ranked = uniq
    gated = ranked[:cap] if cap > 0 else ranked
    deferred = (ranked[cap:] if cap > 0 else []) + twins
    if args.candidates_out:
        totals = {"candidate_count": len(gated),
                  "gross_notional_usd": round(sum(c["notional"] for c in gated), 2),
                  "gross_risk_realized_usd": round(sum(c["risk_realized"] for c in gated), 2),
                  "nav_usd": nav, "signals_before_gate_cap": len(candidates)}
        _write(args.candidates_out, {k: shard[k] for k in ("role", "tick_label", "et_session_date",
                                                           "signal_bar_time_key_ms", "signal_bar_et",
                                                           "coverage", "scan", "sizing")}
               | {"totals": totals, "gate_max_candidates": cap,
                  "strict_only_pool": "loose" not in books and pool > 0,
                  "deferred_by_gate_cap": [{"symbol": c["symbol"], "rank": rank_of.get(c["symbol"]),
                                            "direction": c.get("direction"),
                                            "setup_class": c.get("setup_class")} for c in deferred],
                  "candidates": gated})

    print("scan_slice: %s" % shard["coverage"])
    print("  signal_bar=%s (%s) scanned=%d missing=%d signals=%d rejected_names=%d" % (
        signal_bar, shard["signal_bar_et"], len(per_name), len(missing), len(candidates),
        shard["scan"]["rejects"]))
    if deferred:
        print("  gate cap gate_max_candidates=%d: %d go to the gate (top by rank), %d deferred: %s" % (
            cap, len(gated), len(deferred), " ".join(c["symbol"] for c in deferred)))
    clock_out = (shard["compliance_clock"] or {}).get("output") or {}
    print("  clock: exit=%s entries_allowed=%s reason=%s | blackout_at_signal_bar=%s (%s)" % (
        (shard["compliance_clock"] or {}).get("exit"), clock_out.get("entries_allowed"),
        clock_out.get("reason"), (shard["blackout_check"] or {}).get("blackout_at_signal_bar"),
        (shard["blackout_check"] or {}).get("status")))
    if missing:
        print("  MISSING BARS - a data-call failure, NOT a clean scan: %s" % ", ".join(missing[:30]))
    for cand in candidates[:30]:
        print("  %-7s %-16s %-5s entry=%s zone=%s stop=%s target=%s qty=%s risk=%.2f pass=%s%s" % (
            cand["ticker"], cand["setup_class"], cand["direction"], cand["entry"],
            cand["entry_zone"], cand["stop"], cand["target"], cand["preliminary_quantity"],
            cand["risk_realized"], cand["pass"],
            "" if cand["pass"] else " %s" % cand["reject_reasons"]))
    if len(candidates) > 30:
        print("  ... %d more in %s" % (len(candidates) - 30, args.candidates_out or args.out))
    for note in shard["errors_and_notes"][:10]:
        print("  note: %s" % note)
    if args.out:
        print("  shard: %s" % args.out)
    if missing or not per_name:
        # N37/N128: a scan with missing bars is a data failure, never a quiet tape. The shard above is still
        # written (it names the missing codes); the exit code is what a caller or a lead cannot misread.
        print("  EXIT %d: scan incomplete (scanned=%d missing=%d) - NOT a clean scan, do not treat as an empty tick"
              % (EXIT_SCAN_INCOMPLETE, len(per_name), len(missing)))
        return EXIT_SCAN_INCOMPLETE
    return 0


def _coverage(requested, scanned, missing, universe):
    total = universe["orderable_names"] if universe else requested
    return "screened %d / not screened %d of %d orderable names%s" % (
        scanned, max(0, total - scanned), total,
        (" (no bars returned for: %s)" % ", ".join(missing[:10])) if missing else "")


def _write(path, doc):
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w") as fh:
        json.dump(doc, fh, indent=2, sort_keys=True, allow_nan=False)
        fh.write("\n")


# --------------------------------------------------------------------------- selftest

def _rows(code, bars):
    return [{"code": code, "time_key": b["time"], "open_price": b["open"], "high_price": b["high"],
             "low_price": b["low"], "close_price": b["close"], "volume": 1000} for b in bars]


def _walk(n, start=200.0, seed=7, step=900):
    """Deterministic pseudo-random walk - never an EXE-sign-heavy tape, never wall-clock dependent."""
    out, price, state = [], start, seed
    for i in range(n):
        state = (state * 1103515245 + 12345) % 2147483648
        ratio = (state * 33 + i * 17) % 97
        wick = 0.35 + (ratio % 11) / 20.0
        price = max(1.0, price + ((ratio % 7) - 3) / 1000.0 * price)
        out.append({"time": 1795100400000 + i * step, "open": round(price, 4),
                    "high": round(price + wick, 4), "low": round(price - wick, 4),
                    "close": round(price, 4), "volume": 1e6})
    return out


def _fixture_bars():
    """scan.py's own §4 bull-FS fixture, with integer time_keys (that file's `time` values are labels)."""
    bars, price = [], 100.0
    for i in range(60):
        bars.append({"time": 1795100400000 + i * 900000, "open": round(price, 4),
                     "high": round(price + 0.10, 4), "low": round(price - 0.10, 4),
                     "close": round(price + 0.02, 4), "volume": 1000})
        price += 0.02
    bars.append({"time": 1795100400000 + 60 * 900000, "open": 101.0, "high": 105.0,
                 "low": 100.5, "close": 104.9})
    bars.append({"time": 1795100400000 + 61 * 900000, "open": 104.9, "high": 104.8,
                 "low": 100.6, "close": 101.0})
    bars.append({"time": 1795100400000 + 62 * 900000, "open": 101.0, "high": 104.9,
                 "low": 100.0, "close": 104.6})
    return bars


PARAM_FIXTURE = """key,value,unit,rule,source
scan_slice_size,60,names,fixture,fixture
scan_bars_keep,60,bar,fixture,fixture
scan_kline_num,370,bar,fixture,fixture
scan_tf,M15,bar,fixture,fixture
risk_per_bullet,100,USD,fixture,fixture
per_ticker_notional_cap,35000,USD,fixture,fixture
atr_clamp_threshold,0.29,pct,fixture,fixture
static_nav_basis,99935,USD,fixture,fixture
contest_min_price,1,USD,fixture,fixture
contest_min_market_cap,500000000,USD,fixture,fixture
entry_window_start_et,0930,HHMM,fixture,fixture
entry_window_end_et,1530,HHMM,fixture,fixture
close_out_et,1545,HHMM,fixture,fixture
stock_platform_fee,0.99,USD,fixture,fixture
stock_sell_fee_per_share,0.000166,USD,fixture,fixture
stock_sell_fee_cap,8.30,USD,fixture,fixture
friction_order_reserve,3,orders,fixture,fixture
stop_slippage_spreads,1.0,spreads,fixture,fixture
cash_floor,5000,USD,fixture,fixture
max_open_notional_pct_nav,100,pct,fixture,fixture
min_quantity,1,shares,fixture,fixture
contest_name_fraction,0.40,fraction,fixture,fixture
contest_initial_capital,100000,USD,fixture,fixture
moomoo_symbol_prefix,US.,convention,fixture,fixture
price_tick_us,0.01,USD,fixture,fixture
"""

CFG = dict(payload=[], bars_dir="/tmp/pam_scan_slice_selftest", slice_file=None,
           snapshot_payload=[], params=SELF_PARAMS, keep=None, signal_bar=None, tick="1130-scan",
           date="2026-11-19", fire_time_et=None, out=None, candidates_out=None, nav=None,
           tick_size=0.01, stop_mode="bar", target_rr=2.0, universe_csv=None, extra_json=None,
           note=[], coverage=None, slice_source=None, slice_ranking=None, compliance_cmd=None,
           blackout_csv=None, contest_min_price=1.0, contest_min_market_cap=5e8,
           harvest=False, harvest_dir=[],
           sizing_cmd=[sys.executable, os.path.join(HERE, "sizing.py")])

# Pinned so the selftest never depends on when it is run: 2026-11-19 15:00Z is 10:00 ET, mid window,
# against a star-2 table that is outside the ±15 min window, so the clock answer is fixed.
FIXED_TABLE = "/tmp/pam_scan_slice_selftest/clock_blackout.csv"
FIXED_CLOCK = [sys.executable, os.path.join(HERE, "compliance.py"), "--mode", "clock",
               "--now", "2026-11-19T15:00:00Z", "--blackout", FIXED_TABLE]
FIXED_TABLE_ROWS = ("ts_et,ticker_or_macro,star,kind,source\n"
                    "2026-11-19T08:30,macro,2,us_leading_index_below_blackout_threshold,fixture\n")


def cfg(**over):
    merged = dict(CFG)
    merged.update(over)
    return argparse.Namespace(**merged)


def quiet(fn, *a):
    """The driver's summary is for the role's turn; a selftest must not interleave it with PASS lines."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        return fn(*a)


def selftest():
    checks = []

    def case(name, got, want):
        checks.append((name, got == want, got, want))

    scanmod = load_module("pam_scan_st", os.path.join(HERE, "scan.py"))
    tmp = CFG["bars_dir"]
    os.makedirs(tmp, exist_ok=True)
    for stale in os.listdir(tmp):
        path = os.path.join(tmp, stale)
        shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
    with open(SELF_PARAMS, "w") as fh:
        fh.write(PARAM_FIXTURE)
    with open(FIXED_TABLE, "w") as fh:
        fh.write(FIXED_TABLE_ROWS)

    full = _walk(370)
    other = _walk(370, 560.0, 3)
    fixture = _fixture_bars()
    for name, code, bars in (("a", "US.TEST", full), ("b", "US.BRK.B", other),
                             ("c", "US.FSIG", fixture)):
        with open(os.path.join(tmp, "kline_%s.json" % name), "w") as fh:
            json.dump({"ret_code": 0, "data": {"kline_list": _rows(code, bars)}}, fh)

    have, notes = ingest([os.path.join(tmp, "kline_*.json")], tmp)
    case("every payload ingests and is keyed by the code inside it",
         sorted(have), ["US.BRK.B", "US.FSIG", "US.TEST"])
    case("nothing was dropped on the way in", notes, [])
    case("BRK.B survives without a split('.') truncation", "US.BRK.B" in have, True)
    case("bars are oldest-first whatever the payload order was",
         have["US.TEST"][1][0]["time"] < have["US.TEST"][1][-1]["time"], True)

    signal_bar = pick_signal_bar(have, sorted(have))
    case("the signal bar is the newest bar the slice agrees on", signal_bar, full[-1]["time"])
    trimmed = trim(have["US.TEST"][1], signal_bar, 60)
    case("60 bars are kept", len(trimmed), 60)
    case("the kept tail is exactly the 60 bars the per-name path classified",
         [b["time"] for b in trimmed], [b["time"] for b in full[-60:]])
    # Why num=370 -> keep 60 is plumbing and not a strategy change.
    want_json = json.dumps(scanmod.classify(trimmed), sort_keys=True)
    short_pull = scanmod.classify(normalise_bars(_rows("US.TEST", full[-60:]))[-60:])
    case("classify(370-bar pull trimmed to 60) == classify(60-bar pull)",
         json.dumps(short_pull, sort_keys=True), want_json)
    case("and it holds again for a second name",
         json.dumps(scanmod.classify(trim(have["US.BRK.B"][1], signal_bar, 60)), sort_keys=True),
         json.dumps(scanmod.classify(normalise_bars(_rows("US.BRK.B", other[-60:]))), sort_keys=True))
    case("the FS fixture still fires after the same trim the driver applies",
         sorted(s["class"] for s in scanmod.classify(
             trim(have["US.FSIG"][1], fixture[-1]["time"], 60))["signals"])[:1],
         ["FS-continuation"])

    lag = {"A": (None, _walk(65)), "B": (None, _walk(64))}
    lag["B"] = (None, lag["B"][1] + [dict(lag["B"][1][-1], time=lag["B"][1][-1]["time"] + 900)])
    case("one name returning a forming bar cannot drag the slice onto it",
         pick_signal_bar(lag, ["A", "B"]), lag["A"][1][-1]["time"])

    # The shape the model is actually handed: a `num=370` answer is externalised to a file and the
    # payload is replaced by a pointer. A role that pastes that back must still get the bars.
    ptr_dir = os.path.join(tmp, "ptr")
    ext_dir = os.path.join(tmp, "ext")
    os.makedirs(ext_dir, exist_ok=True)
    target = os.path.join(ext_dir, "moomoo-mcp_quote_cur_kline_us_ptr.txt")
    with open(target, "w") as fh:
        json.dump({"ret_code": 0, "data": {"kline_list": _rows("US.PTR", full)}}, fh)
    pointer = {"tool": "mcp__moomoo-mcp__quote_cur_kline",
               "result": {"path": target, "mime": "text/plain", "bytes": os.path.getsize(target),
                          "file_path": target, "preview": "truncated preview of the answer"}}
    got = resolve_pointers(pointer)
    case("an externalised pointer resolves to the payload it names",
         [bool(_find_klines(doc)) for _, doc in got], [True])
    ptr_have, ptr_notes = ingest([json.dumps(pointer)], ptr_dir)
    case("ingesting the pointer text yields the bars, not an empty scan",
         sorted(ptr_have), ["US.PTR"])
    case("a resolved pointer needs no note", ptr_notes, [])
    mixed = json.dumps([pointer, {"ret_code": 0, "data": {"kline_list": _rows("US.INLN", fixture)}}])
    mixed_have, mixed_notes = ingest([mixed], os.path.join(tmp, "mixed"))
    case("one batched turn - a pointer and an inline answer - ingests both names",
         sorted(mixed_have), ["US.INLN", "US.PTR"])
    dead = json.dumps({"result": {"file_path": os.path.join(ext_dir, "gone.txt")}})
    dead_have, dead_notes = ingest([dead], os.path.join(tmp, "dead"))
    case("a pointer whose file is gone is a named failure, never a clean scan",
         (sorted(dead_have), "gone" in " ".join(dead_notes)), ([], True))
    inline_path = {"ret_code": 0, "code": "US.HINT", "path": "/data/clone",
                   "kline_list": _rows("US.HINT", fixture)}
    case("a payload with an unrelated `path` key is still read as itself",
         bool(_find_klines(_resolve(inline_path, 0, "inline")[0][1])), True)
    # ... and the production form: the role types no payload text at all, the driver reads the
    # harness's own answer files off disk.
    case("the fixture path never harvests this machine's real answers", CFG["harvest"], False)
    hdir = os.path.join(tmp, "qoder-mcp-outputs")
    os.makedirs(hdir, exist_ok=True)
    with open(os.path.join(hdir, "moomoo-mcp_quote_cur_kline_deadbeef.txt"), "w") as fh:
        json.dump({"ret_code": 0, "ret_msg": "ok", "data": {"kline_list": _rows("US.HVST", full)}}, fh)
    got = harvest([hdir])
    case("harvest finds the externalised answer file by name", len(got), 1)
    hv_have, hv_notes = ingest(got, os.path.join(tmp, "hv"))
    case("a harvested answer ingests as well as a pasted one", sorted(hv_have), ["US.HVST"])
    case("and it needs no note", hv_notes, [])
    with open(os.path.join(hdir, "moomoo-mcp_quote_market_snapshot_cafe123.txt"), "w") as fh:
        json.dump({"ret_code": 0, "data": [{"code": "US.HVST", "last_price": 201.0,
                                            "bid_list": [{"price": 200.9}],
                                            "ask_list": [{"price": 201.1}]}]}, fh)
    case("the snapshot answers are harvested separately from the bars",
         [os.path.basename(x) for x in harvest([hdir], HARVEST_SNAPSHOT_GLOBS)],
         ["moomoo-mcp_quote_market_snapshot_cafe123.txt"])
    case("a harvested snapshot gives the same top-of-book spread as a pasted one",
         snapshots(harvest([hdir], HARVEST_SNAPSHOT_GLOBS))["US.HVST"]["spread"], 0.2)
    with open(os.path.join(hdir, "moomoo-mcp_quote_market_snapshot_beef01.txt"), "w") as fh:
        json.dump({"ret_code": 0, "data": [{"code": "US.HVST", "bid_list": [{"price": 200.9}],
                                            "ask_list": [{"price": 201.1}]},
                                           {"code": "US.HVST2", "bid_list": [{"price": 10.0}],
                                            "ask_list": [{"price": 10.1}]}]}, fh)
    multi = harvest([hdir], HARVEST_SNAPSHOT_GLOBS)
    case("one slice-wide snapshot answer is read once, not once per name", len(multi), 1)
    case("and every name in it gets its spread",
         sorted(snapshots(multi)), ["US.HVST", "US.HVST2"])
    with open(os.path.join(hdir, "moomoo-mcp_quote_market_snapshot_junk.txt"), "w") as fh:
        json.dump({"ret_code": 0, "data": {"note": "not rows"}}, fh)
    case("a snapshot answer with no rows is not harvested as a name",
         "moomoo-mcp_quote_market_snapshot_junk.txt" in
         [os.path.basename(x) for x in harvest([hdir], HARVEST_SNAPSHOT_GLOBS)], False)

    with open(os.path.join(tmp, "slice.csv"), "w") as fh:
        fh.write("symbol,rank,turnover\nUS.TEST,1,9\nBRK.B,2,8\nNOPE,3,7\n")
    case("the slice file keeps moomoo codes, pads bare tickers, in rank order",
         read_slice(os.path.join(tmp, "slice.csv")), ["US.TEST", "US.BRK.B", "US.NOPE"])

    snap_rows = [{"code": "US.TEST", "last_price": 201.0, "total_market_val": 5e9,
                  "sec_status": "NORMAL", "suspension": False, "lot_size": 1,
                  "update_time": 1795101829142,
                  "bid_list": [{"price": 200.9}, {"price": 200.95}],
                  "ask_list": [{"price": 201.1}, {"price": 201.15}]},
                 {"code": "US.BRK.B", "last_price": 569.13, "total_market_val": 1e12,
                  "sec_status": "NORMAL", "suspension": False, "lot_size": 1,
                  "bid_list": [], "ask_list": []},
                 {"code": "US.FSIG", "last_price": 104.6, "total_market_val": 2.5e12,
                  "sec_status": "NORMAL", "suspension": False, "lot_size": 1,
                  "update_time": 1795101829142,
                  "bid_list": [{"price": 104.5}], "ask_list": [{"price": 104.7}]}]
    snapf = os.path.join(tmp, "snap.json")
    with open(snapf, "w") as fh:
        json.dump({"ret_code": 0, "data": snap_rows}, fh)
    snap = snapshots([snapf])
    case("the live spread is top-of-book, not whichever level the broker listed first",
         (snap["US.TEST"]["bid"], snap["US.TEST"]["ask"], snap["US.TEST"]["spread"]),
         (200.95, 201.1, 0.15))
    case("an empty book is not a spread of 0", "spread" in snap["US.BRK.B"], False)
    snap_ptr = os.path.join(tmp, "snap_ptr.json")
    with open(snap_ptr, "w") as fh:
        json.dump({"tool": "mcp__moomoo-mcp__quote_market_snapshot",
                   "result": {"file_path": snapf, "bytes": os.path.getsize(snapf)}}, fh)
    via_ptr = snapshots([snap_ptr])
    case("a snapshot answer behind a pointer still yields the top-of-book spread",
         (via_ptr["US.TEST"]["bid"], via_ptr["US.TEST"]["spread"]), (200.95, 0.15))
    case("contest minimums are checked against the snapshot row",
         [tradability(snap["US.TEST"], 1, 5e8)[k] for k in
          ("price_ge_min", "mktcap_ge_min", "sec_status", "lot_size")],
         [True, True, "NORMAL", 1])
    case("a sub-minimum market cap fails the check rather than passing it",
         tradability(snap["US.TEST"], 1, 6e9)["mktcap_ge_min"], False)

    clock = run_clock(FIXED_CLOCK)
    case("the clock block is compliance.py's own output plus its exit code",
         (clock["exit"], (clock["output"] or {}).get("entries_allowed"),
          "blackout" in (clock["output"] or {})), (0, True, True))
    table = os.path.join(tmp, "blackout.csv")
    print_at = _et(fixture[-1]["time"]).strftime("%Y-%m-%dT%H:%M")
    with open(table, "w") as fh:
        fh.write("ts_et,ticker_or_macro,star,kind,source\n%s,macro,3,cpi,fixture\n" % print_at)
    case("a star>=3 print on the signal bar blocks entries at the signal bar",
         blackout_at_signal_bar(table, fixture[-1]["time"])["blackout_at_signal_bar"], True)
    with open(table, "w") as fh:
        fh.write("ts_et,ticker_or_macro,star,kind,source\n%s,macro,2,cpi,fixture\n" % print_at)
    case("the star threshold stays compliance.py's: 2 does not block",
         blackout_at_signal_bar(table, fixture[-1]["time"])["blackout_at_signal_bar"], False)

    case("params are typed on the way in",
         (read_params(SELF_PARAMS)["scan_bars_keep"], read_params(SELF_PARAMS)["static_nav_basis"]),
         (60, 99935))

    # End to end, on the fixture that really does produce a setup.
    out = os.path.join(tmp, "shard_fixture.json")
    candf = os.path.join(tmp, "cand_fixture.json")
    rc = quiet(main_scan, cfg(payload=[os.path.join(tmp, "kline_c.json")],
                              bars_dir=os.path.join(tmp, "fx"),
                              slice_file=None, snapshot_payload=[snapf], out=out,
                              candidates_out=candf, nav=99935.0, blackout_csv=table,
                              compliance_cmd=FIXED_CLOCK, note=["fixture run"]))
    shard = json.load(open(out))
    cands = shard["candidates"]
    case("driver exits 0 and writes the shard and the candidate file",
         (rc, os.path.exists(out), os.path.exists(candf)), (0, True, True))
    case("the signal bar survives the driver", shard["signal_bar_time_key_ms"], fixture[-1]["time"])
    case("one signal, named as scan.py named it",
         [(c["symbol"], c["setup_class"], c["direction"]) for c in cands],
         [("US.FSIG", "FS-continuation", "long")])
    cand = cands[0]
    case("entry is the 50% retracement for a long, the same price the hand path sized",
         (cand["entry"], cand["stop"], cand["target"]), (102.45, 99.99, 109.21))
    direct, err = size_one(CFG["sizing_cmd"], SELF_PARAMS, "FSIG", "long", cand["entry"],
                           cand["stop"], cand["target"], cand["atr20"],
                           shard["per_name"][0]["close"], cand["spread_used"], 99935.0)
    case("the driver's sizing numbers are exactly a direct sizing.py call", err, None)
    case("quantity, notional and realized risk come from sizing.py unchanged",
         [cand[k] for k in ("preliminary_quantity", "notional", "risk_realized", "risk_intended",
                            "pass")],
         [direct["size"], direct["notional"], direct["risk_realized"], direct["risk_intended"],
          direct["pass"]])
    case("the fee reserve is sizing.py's, not a remembered number",
         cand["estimated_fees"], direct["friction"]["estimated_fees"])
    case("a bullet is sized inside the R1 budget", cand["risk_realized"] <= 100.0, True)
    # N125 (Florence 2026-11-20): the driver copies sizing.py's legs, so the entry leg carries whatever
    # `entry_order_type` says. The stop is still a trigger the monitor holds, which is what this case is for.
    case("the stop stays a trigger, never an order (N84 legs survive the driver)",
         (cand["legs"]["stop"]["place"], cand["legs"]["stop"]["order_type"],
          cand["legs"]["entry"]["order_type"], cand["legs"]["tick"]),
         ("never", None, 3, "0.01"))
    case("the snapshot rode through to the candidate",
         (cand["spread_used"], cand["tradability"]["price_ge_min"],
          cand["snapshot"]["update_time"]), (0.2, True, 1795101829142))
    case("the mandatory coverage line is arithmetic, not prose",
         shard["coverage"].startswith("screened 1 / not screened"), True)
    case("the reject reason comes from scan.py's own vocabulary",
         set(shard["scan"]["reject_breakdown"]) <= {"current_bar_is_not_an_EXE_sign",
                                                    "no_setup_pattern_completed", "under_12_bars"},
         True)
    case("nothing silently vanished", shard["scan"]["names_missing_bars"], [])
    case("the shard keeps every top-level block the gate and EOD already read",
         (set(shard) >= {"role", "tick_label", "et_session_date", "fire_time_et",
                         "signal_bar_time_key_ms", "signal_bar_et", "timeframe",
                         "params_source", "params_used", "coverage", "universe", "slice",
                         "bars_pull", "compliance_clock", "blackout_check", "scan", "sizing",
                         "totals", "per_name", "candidates", "errors_and_notes"}), True)
    case("totals are the sum of the rows",
         (shard["totals"]["gross_notional_usd"], shard["totals"]["candidate_count"]),
         (round(sum(c["notional"] for c in cands), 2), len(cands)))
    case("the clock ran inside the driver, so the role does not spend a turn on it",
         (shard["compliance_clock"]["exit"],
          (shard["compliance_clock"]["output"] or {}).get("entries_allowed"),
          bool(shard["blackout_check"])), (0, True, True))

    # The CLI default hands sizing/compliance as ONE STRING. list()-ing that is characters, and only
    # the string form is what a role actually runs, so the string form is what this covers.
    str_out = os.path.join(tmp, "shard_string_cmds.json")
    quiet(main_scan, cfg(payload=[os.path.join(tmp, "kline_c.json")],
                         bars_dir=os.path.join(tmp, "fx2"), out=str_out, nav=99935.0,
                         blackout_csv=table, compliance_cmd=" ".join(FIXED_CLOCK),
                         sizing_cmd="%s %s" % (sys.executable, os.path.join(HERE, "sizing.py"))))
    str_cand = json.load(open(str_out))["candidates"][0]
    case("a space-separated --sizing-cmd really runs sizing.py and sizes the bullet",
         (str_cand["preliminary_quantity"] > 0, str_cand["pass"],
          str_cand["risk_realized"] <= 100.0), (True, True, True))
    case("a space-separated --compliance-cmd really runs compliance.py",
         json.load(open(str_out))["compliance_clock"]["exit"], 0)

    # The command the role actually runs: no --payload at all, the bars arrive off disk.
    with open(os.path.join(hdir, "moomoo-mcp_quote_cur_kline_f51g.txt"), "w") as fh:
        json.dump({"ret_code": 0, "ret_msg": "ok",
                   "data": {"kline_list": _rows("US.FSIG", fixture)}}, fh)
    out3 = os.path.join(tmp, "shard_harvest.json")
    rc3 = quiet(main_scan, cfg(payload=[], harvest=True, harvest_dir=[hdir],
                               bars_dir=os.path.join(tmp, "fx3"), slice_file=None,
                               snapshot_payload=[snapf], out=out3,
                               candidates_out=os.path.join(tmp, "cand_harvest.json"),
                               nav=99935.0, blackout_csv=table, compliance_cmd=FIXED_CLOCK))
    shard3 = json.load(open(out3))
    case("harvest alone is enough to scan the slice and size what it finds",
         (rc3, shard3["scan"]["names_scanned"],
          [(c["symbol"], c["setup_class"]) for c in shard3["candidates"]]),
         (0, 2, [("US.FSIG", "FS-continuation")]))
    case("the shard says how the bars arrived",
         (shard3["bars_pull"]["answer_files_harvested"],
          shard3["bars_pull"]["snapshot_answer_files_harvested"]), (2, 1))
    case("a harvested snapshot prices the spread like a pasted one",
         shard3["candidates"][0]["spread_used"], 0.2)

    # The failure mode N37 is about: a name with no data must never look like a clean reject.
    empty = os.path.join(tmp, "empty")
    miss = cfg(payload=[], bars_dir=empty, slice_file=os.path.join(tmp, "slice.csv"),
               universe_csv=[os.path.join(REPO, "cloud/universe/untradeable_2026-11-19.csv")],
               out=os.path.join(tmp, "shard_miss.json"), compliance_cmd=FIXED_CLOCK)
    rc2 = quiet(main_scan, miss)
    shard2 = json.load(open(os.path.join(tmp, "shard_miss.json")))
    case("a requested name with no payload is a data failure AND a nonzero exit (3), never exit 0",
         (rc2, shard2["scan"]["names_missing_bars"]), (3, ["US.TEST", "US.BRK.B", "US.NOPE"]))
    case("and it is not counted as scanned, so a dead token cannot read as a clean tape",
         (shard2["scan"]["names_scanned"] == 0 and shard2["scan"]["rejects"] == 0,
          shard2["coverage"].startswith(
              "screened 0 / not screened 478 of 478 orderable names (no bars returned for:")),
         (True, True))
    case("the candidate file carries the same numbers the shard does",
         json.load(open(candf))["totals"]["candidate_count"], len(cands))
    return checks


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--payload", action="append", default=[],
                    help="quote_cur_kline answer: a file, a glob, an inline JSON payload or array of "
                         "them, or the externalised pointer text the harness prints instead of the "
                         "payload (repeatable)")
    ap.add_argument("--no-harvest", dest="harvest", action="store_false",
                    help="do not read the harness's externalised quote_cur_kline answers off disk")
    ap.add_argument("--harvest-dir", action="append", default=[],
                    help="override the temp dirs to harvest (repeatable)")
    ap.add_argument("--bars-dir", default=DEFAULT_BARS_DIR,
                    help="normalised per-name bars, default %s" % DEFAULT_BARS_DIR)
    ap.add_argument("--slice-file", help="ranked slice CSV, first column = symbol; default = every code ingested")
    ap.add_argument("--half", choices=tuple("ABCDEFGH"), help="multi-lead mode: scan only this lead's block of the slice (A = the first ceil(n/pipeline_leads) names by rank, B = the next block...)")
    ap.add_argument("--print-names", action="store_true", help="with --half and --slice-file: print this lead's symbols one per line and exit")
    ap.add_argument("--snapshot-payload", action="append", default=[],
                    help="quote_market_snapshot answer in any of the same forms, for the live spread")
    ap.add_argument("--params", default=os.path.join(REPO, "cloud/state/inputs/pam_params.csv"))
    ap.add_argument("--keep", type=int, default=None, help="bars kept per name (default param scan_bars_keep or 60)")
    ap.add_argument("--signal-bar", type=int, default=None, help="force the signal bar time_key (ms)")
    ap.add_argument("--tick", default="", help="tick label, e.g. 1130-scan")
    ap.add_argument("--date", default="", help="ET session date, e.g. 2026-11-19")
    ap.add_argument("--fire-time-et", default=None, help="this fire's ET timestamp for the shard")
    ap.add_argument("--out", help="where to write the scan shard JSON")
    ap.add_argument("--candidates-out", help="where to write the compact candidate file for the gate")
    ap.add_argument("--nav", type=float, default=None, help="override static_nav_basis for sizing")
    ap.add_argument("--tick-size", type=float, default=0.01, help="scan.py --tick")
    ap.add_argument("--stop-mode", default="bar", choices=["bar", "swing", "atr"], help="scan.py --stop-mode")
    ap.add_argument("--target-rr", type=float, default=2.0, help="scan.py --target-rr")
    ap.add_argument("--sizing-cmd", default="%s %s" % (sys.executable, os.path.join(HERE, "sizing.py")))
    ap.add_argument("--compliance-cmd", default=None, help="override the --mode clock call")
    ap.add_argument("--blackout-csv", default=None, help="override the event table compliance.py reads")
    ap.add_argument("--universe-csv", action="append", default=None,
                    help="excluded-name CSVs (e.g. cloud/universe/untradeable_2026-11-19.csv)")
    ap.add_argument("--coverage", default=None, help="override the coverage line")
    ap.add_argument("--slice-source", default=None, help="one line: how the slice was ranked today")
    ap.add_argument("--slice-ranking", default=None, help="one line: the screen factors used")
    ap.add_argument("--extra-json", action="append", default=None,
                    help="JSON file of extra top-level blocks to merge (transport, delegated_tick, ...)")
    ap.add_argument("--note", action="append", default=[], help="extra line for errors_and_notes")
    ap.add_argument("--contest-min-price", type=float, default=1.0)
    ap.add_argument("--contest-min-market-cap", type=float, default=5e8)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.universe_csv is None:
        args.universe_csv = sorted(glob.glob(os.path.join(REPO, "cloud/universe/untradeable_*.csv")))
    if args.selftest:
        bad = 0
        checks = selftest()
        for name, ok, got, want in checks:
            print("%s %s" % ("PASS" if ok else "FAIL", name))
            if not ok:
                bad += 1
                print("     got=%r\n    want=%r" % (got, want))
        print("%d checks, %d failed" % (len(checks), bad))
        return 1 if bad else 0
    if args.print_names:
        params = read_params(args.params)
        for code in half_of(read_slice(args.slice_file), args.half, int(params.get("pipeline_leads") or 2)):
            print(code)
        return 0
    return main_scan(args)


if __name__ == "__main__":
    sys.exit(main())
