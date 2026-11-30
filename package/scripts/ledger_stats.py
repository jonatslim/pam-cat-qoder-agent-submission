#!/usr/bin/env python3
"""Operator console + judge report for the PAM book, as one static HTML file.

Reads only what already exists: cloud/state/logs/DECISION_LOG.csv (23-column §4 schema), any
decision-shaped CSV under cloud/state/runs/, and the Mac-authored calendar/params/schedule files.
No market data and no orders -- a Mac script cannot reach https://mcp.moomoo.com/mcp (the OAuth
token is held by the Qoder MCP layer), so every account number here is either reconstructed from
the decision log or pasted in with --nav/--open/--as-of and labelled as such.

Stdlib only, so the same file can run in a QCA sandbox where python3 is proven and pandas is not.

    python3 scripts/ledger_stats.py --selftest
    python3 scripts/ledger_stats.py --fixture --out /tmp/pam_fixture.html
    python3 scripts/ledger_stats.py
"""

import argparse
import csv
import datetime as dt
import glob
import html
import json
import math
import os
import random
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import sizing  # noqa: E402  (load_params, number, normalize_ticker -- reused, not reimplemented)

# ---------------------------------------------------------------------------------------------
# contract
# ---------------------------------------------------------------------------------------------

# Byte-for-byte the order in cloud/state/logs/DECISION_LOG.csv:1 and skills/pam-log/SKILL.md:16-20.
COLUMNS = [
    "ts", "ticker", "tf", "setup_class", "book", "signal_bar", "entry", "stop", "target", "RR",
    "size", "notional", "risk_intended", "risk_realized", "gate_results", "order_id", "fill_price",
    "exit_price", "exit_reason", "R_realized", "pf_contrib", "reason_if_rejected", "rule_ref",
]

# N7's infrastructure-vs-strategy split, DERIVED here rather than added to the log: amending the
# header would force a pam-log skill re-upload and a pam-report prompt edit while that build is in
# flight. Keep the whole vocabulary in this one dict so it is cheap to retire when the real column
# exists.
INFRA_TOKENS = ("no_capacity", "r3 concurrency", "r3/r8", "order_ceiling", "order ceiling",
                "blackout", "entry_window", "entry window", "displaced", "capacity", "degraded",
                "approval_lapsed_at_executor",
                # N114/N115 (2026-11-20): codes our own pipeline emits that mean "the machinery
                # refused", never a merit verdict and never the venue answering.
                "book_not_permitted", "equity_allowlist_required", "outside_shortlist_cut",
                "evidence-validity-window", "risk-observation-not-persisted", "queue_serial_first_pass",
                "lead_void", "gate_attempt_budget", "stage-crash", "broker_order_capacity",
                "broker_cash_buffer", "approval_expired", "evidence_unavailable")
# The bare word `broker` is NOT a token: it matched prose ("the broker answer is ...") and our own
# `broker_order_capacity` cap (N115). Only phrases that mean the venue refused belong here.
BROKER_TOKENS = ("ret_code -5", "backend business error", "untradeable", "orderability",
                 "not orderable", "reject by the venue", "order rejected by moomoo",
                 "security_not_tradable", "not_an_eligible_stock")
# Rows that are not rejections at all (heartbeat, clean-book reads, candidates still awaiting the
# gate): matched on the START of rule_ref so a prose mention never turns a real reject into one.
RULE_REF_NONE = ("no_candidates", "monitor_clean_flat_book", "reconcile_clean_flat_book",
                 "session_close_report", "preliminary_sizing", "flatten_clean_flat_book",
                 # 2026-11-28: bookkeeping codes the lead/report wrote 24-27 Nov, none of them a refusal
                 "compliance_pass", "no_strict_candidate", "heartbeat_boilerplate_correction",
                 "correction_book_not_flat", "close_out_deadline", "n89/n91 fold ownership",
                 "n113 books_allowed=strict", "reconcile_book_audit")
# Free-text rows (no code in rule_ref): bookkeeping, matched on the START of reason_if_rejected.
REASON_PROSE_NONE = ("reconcile tick-end audit", "tick disposition", "signal not gated", "pass approved_order",
                     "correction to the", "n89/n91 fold ownership", "exit - ")
# Merit rejects the gate invents by name: the setup itself failed, so they count as strategy.
STRATEGY_TOKENS = ("stale_or_breached_signal", "no_verified_htf_lp_confluence", "lp_breached",
                   "duplicate_exposure", "entry_price_far_above_market", "target_already_traversed", "stop_cushion",
                   "entry_above_market",
                   # 2026-11-24/27: the setup moved or was malformed before the order, a merit verdict
                   "entry_drift_beyond_collar", "adverse_drift_toward_stop", "stop_on_wrong_side_of_entry",
                   "lp_deferred_loose_not_gated")
RULE_REF_INFRA = {"blackout": "infrastructure", "entry_window": "infrastructure",
                  "order_ceiling": "infrastructure", "no_capacity": "infrastructure",
                  "approval_lapsed_at_executor": "infrastructure"}
STRATEGY_RULE_REF = re.compile(r"^§?2?\.?1?\s*R[1-8]\b|^R[1-8]\b", re.IGNORECASE)
REASON_RULE_REF = re.compile(r"\bR[1-8]\b", re.IGNORECASE)
# The only two fields that legitimately change between rebuilds of identical inputs: the build
# stamp and the commit's relative age. --check masks these and requires byte-equality elsewhere.
# Fields that legitimately move with the wall clock, nothing else. `--check` masks ONLY these, so a
# data change (rows, fills, R, money, session date, schedule names) still fails the byte compare:
#   the build stamp, the git-evidence age, the two countdowns, and the next-fire HHMM pair
#   (a */1 cron makes "next fire" the next minute, so it is clock-derived by construction).
VOLATILE = re.compile(r"generated \d{4}-\d\d-\d\d \d\d:\d\d:\d\dZ|\d+ min ago"
                      r"|\d\d:\d\d:\d\d / \d\d:\d\d:\d\d|fires \d{4} ET / \d{4} SGT")

SETUP_CLASSES = ("UR1", "DR1", "FS-reversal", "FS-continuation", "FS-sideways")
INCONCLUSIVE_N = 30          # §2.6: below this the PF reading cannot carry the kill switch
DASH = "&mdash;"

# The contest season is pinned ET+13 to SGT (README), i.e. EST. Fixed offsets, no zoneinfo, and
# never the sandbox clock -- CONTEST_PLAN §0.2's cron-mask trap.
ET = dt.timezone(dt.timedelta(hours=-5), "ET")
SGT = dt.timezone(dt.timedelta(hours=8), "SGT")


# ---------------------------------------------------------------------------------------------
# coercion
# ---------------------------------------------------------------------------------------------

def esc(x):
    return html.escape("" if x is None else str(x), quote=True)


def esct(x):
    """Escape a free-text field, or return the em-dash entity unescaped -- esc() would eat its &."""
    return DASH if x is None or str(x).strip() == "" else esc(x)


def coerce(v):
    if v is None:
        return None
    s = str(v).strip()
    if s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return s


def num(row, key):
    v = coerce(row.get(key, ""))
    return v if isinstance(v, float) and math.isfinite(v) else None


def parse_ts(value):
    """Any timestamp we have ever seen in a moomoo readback or in our own CSVs -> aware UTC."""
    s = ("" if value is None else str(value)).strip()
    if not s:
        return None
    if re.fullmatch(r"-?\d{9,13}", s):
        raw = float(s)
        if abs(raw) > 1e11:
            raw /= 1000.0
        try:
            return dt.datetime.fromtimestamp(raw, dt.timezone.utc)
        except (ValueError, OverflowError, OSError):
            return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    for fmt in (None, "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M",
                "%Y-%m-%d", "%Y%m%d%H%M%S", "%Y/%m/%d %H:%M:%S"):
        try:
            out = dt.datetime.fromisoformat(s) if fmt is None else dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
        if out.tzinfo is None:
            out = out.replace(tzinfo=dt.timezone.utc)
        return out.astimezone(dt.timezone.utc)
    return None


def hhmm_to_minutes(text):
    s = ("" if text is None else str(text)).strip().replace(":", "")
    if not s.isdigit():
        return None
    if len(s) <= 4:
        s = s.zfill(4)
    hh, mm = int(s[:2]), int(s[2:4]) if len(s) == 4 else 0
    if hh > 23 or mm > 59:
        return None
    return hh * 60 + mm


def et_date_of(moment):
    return moment.astimezone(ET).strftime("%Y-%m-%d") if moment else None


# ---------------------------------------------------------------------------------------------
# read
# ---------------------------------------------------------------------------------------------

def read_csv_any(path):
    """(header, rows-of-dicts, note). Never raises on a missing or odd file: the health panel has
    to be able to say *why* there is no data instead of crashing into an empty page."""
    if not os.path.exists(path):
        return None, [], "missing"
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            reader = csv.reader(fh, strict=True)
            header = next(reader, None)
            if not header:
                return None, [], "empty file"
            header = [h.strip() for h in header]
            rows = []
            for raw in reader:
                if not any((c or "").strip() for c in raw):
                    continue
                rec = {header[i]: (raw[i] if i < len(raw) else "") for i in range(len(header))}
                if len(raw) != len(header):
                    rec["_csv_problem"] = "line %d: expected %d cells, got %d" % (
                        reader.line_num, len(header), len(raw))
                rows.append(rec)
            return header, rows, None
    except (OSError, csv.Error, UnicodeDecodeError) as exc:
        return None, [], "unreadable: %s" % exc


def broker_shaped(header):
    return header == ["read", "acc_id", "market", "record", "field", "value"]


def broker_timestamp(path):
    date = os.path.basename(os.path.dirname(path))
    name = os.path.basename(path)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) or not re.fullmatch(
            r"\d{4}_broker_snapshot\.csv", name):
        return None
    try:
        return dt.datetime.strptime(date + name[:4], "%Y-%m-%d%H%M").replace(tzinfo=ET)
    except ValueError:
        return None


def parse_broker_snapshot(header, rows):
    broker = {"available": False, "source": "", "as_of": "", "cash": {}, "positions": [],
              "orders": [], "observed_filled_orders": 0, "warnings": []}
    warnings = broker["warnings"]
    if not broker_shaped(header):
        warnings.append("unsupported broker snapshot header; expected read,acc_id,market,record,field,value")
        return broker
    reads = {"sim_trade_cash_info": "cash", "sim_trade_position_list": "position",
             "sim_trade_history_order_list": "order"}
    numeric = {"position": {"qty", "mv", "cost_price", "qty_avbl", "today_turnover", "cur_price"},
               "order": {"qty", "cum_qty", "price", "avg_fill_price"}}
    text_fields = {"symbol", "side", "status", "create_time_utc", "update_time_utc", "text"}
    values, poisoned = {}, set()
    matched = False
    for row in rows:
        if row.get("_csv_problem"):
            warnings.append("malformed broker row: " + row["_csv_problem"])
            continue
        if row.get("acc_id", "").strip() != "5830214" or row.get("market", "").strip() != "100":
            continue
        matched = True
        read, record, field = (row.get(k, "").strip() for k in ("read", "record", "field"))
        value = row.get("value", "")
        if read == "sim_trade_account_list" and record == "account":
            continue
        kind = reads.get(read)
        if not kind or not record or not field or (kind == "cash" and record != "cash"):
            warnings.append("unsupported broker record: %s/%s/%s" % (read, record, field))
            continue
        if kind == "order" and record == "ALL":
            if field not in {"non_terminal_order_count", "total_rows"}:
                warnings.append("unsupported broker summary field: %s" % field)
            elif num(row, "value") is None:
                warnings.append("invalid numeric broker summary: %s=%r" % (field, value))
            continue
        field = {"create_time": "create_time_utc", "update_time": "update_time_utc"}.get(field, field)
        is_numeric = kind == "cash" or field in numeric[kind]
        if not is_numeric and not (kind == "order" and field in text_fields):
            warnings.append("unsupported broker field: %s/%s/%s" % (kind, record, field))
            continue
        if is_numeric:
            value = num(row, "value")
            if value is None:
                warnings.append("invalid numeric broker field: %s/%s/%s=%r" % (
                    kind, record, field, row.get("value")))
        key = (kind, record, field)
        if key in values and values[key] != value:
            warnings.append("conflicting duplicate broker field: %s/%s/%s; value unavailable" % key)
            poisoned.add(key)
        values[key] = None if key in poisoned else value
    if not matched:
        warnings.append("no rows for expected account 5830214 / market 100")
    positions, orders = {}, {}
    for (kind, record, field), value in values.items():
        if kind == "cash":
            if value is not None:
                broker["cash"][field] = value
        elif kind == "position":
            pos = positions.setdefault(record, {"symbol": record, "qty": None, "mv": None,
                                                "cost_price": None})
            if field in {"qty", "mv", "cost_price"}:
                pos[field] = value
        else:
            order = orders.setdefault(record, {"order_id": record, "symbol": "", "side": "",
                                                "status": "", "qty": None, "cum_qty": None,
                                                "price": None, "avg_fill_price": None,
                                                "created": "", "updated": ""})
            target = {"create_time_utc": "created", "update_time_utc": "updated"}.get(field, field)
            if target in order:
                order[target] = value if target in numeric["order"] else (value or "")
    broker["positions"] = [positions[k] for k in sorted(positions)]
    broker["orders"] = [orders[k] for k in sorted(orders)]
    broker["observed_filled_orders"] = sum(
        1 for order in broker["orders"] if order["cum_qty"] is not None and order["cum_qty"] > 0)
    broker["available"] = bool(broker["cash"] or positions or orders)
    if not broker["available"]:
        warnings.append("no usable cash, position or order evidence in snapshot")
    return broker


def read_broker(runs_root, session, now_utc):
    warnings, candidates = [], []
    for path in sorted(glob.glob(os.path.join(runs_root, "*", "*_broker_snapshot.csv"))):
        stamp = broker_timestamp(path)
        source = os.path.relpath(path, os.path.dirname(runs_root))
        if stamp is None:
            warnings.append("%s: invalid filename-derived ET timestamp" % source)
        elif stamp.strftime("%Y-%m-%d") <= session and stamp <= now_utc:
            candidates.append((stamp, path, source))
    for stamp, path, source in sorted(candidates, reverse=True):
        header, rows, note = read_csv_any(path)
        broker = parse_broker_snapshot(header, rows)
        warnings.extend("%s: %s" % (source, warning) for warning in broker["warnings"])
        if note:
            warnings.append("%s: %s" % (source, note))
        if broker["available"]:
            broker.update(source=source, as_of=stamp.strftime("%Y-%m-%d %H:%M ET"), warnings=warnings)
            return broker
    broker = parse_broker_snapshot(["read", "acc_id", "market", "record", "field", "value"], [])
    broker["warnings"] = warnings + ["no usable saved broker snapshot at or before session/build cutoff"]
    return broker


def decision_shaped(header):
    """True when a CSV carries the §4 columns. Extra columns (a future reject_class, say) are
    fine; a missing one is not, because the stats would then be silently wrong."""
    if not header:
        return False, "no header"
    have = {h.lower() for h in header}
    missing = [c for c in COLUMNS if c.lower() not in have]
    if missing:
        return False, "missing %d §4 columns (%s)" % (len(missing), ",".join(missing[:4]))
    return True, None


def normalize_row(rec):
    row = {c: (rec.get(c, "") or "").strip() if not isinstance(rec.get(c), str)
           else rec.get(c).strip() for c in COLUMNS}
    row["ticker"] = sizing.normalize_ticker(row.get("ticker", ""))
    extra = {k.lower(): v for k, v in rec.items()}
    row["_reject_class"] = extra.get("reject_class", "").strip().lower()
    return row


def read_log(path):
    header, rows, note = read_csv_any(path)
    if header is None:
        return [], ["decision log: %s (%s)" % (note, path)]
    ok, why = decision_shaped(header)
    if not ok:
        return [], ["decision log header drifted from §4: %s (%s)" % (why, path)]
    return [normalize_row(r) for r in rows], []


def _label_of(name):
    base = os.path.basename(name)
    return base.split("_")[0] if "_" in base else os.path.splitext(base)[0]


def read_shards(runs_root):
    """Two kinds of evidence, and the health panel must not blur them: a fire that wrote ANY file
    under runs/<date>/ proves the schedule is alive, while a fire that wrote no decision-shaped CSV
    proves only that the decision contract is not. The real 18 Nov run did exactly that -- eight
    .json/.md files and one non-shard .csv -- so counting only shards would have called a living
    pipeline dead."""
    rows, problems, unrecognized, per_date = [], [], [], {}

    def slot(date):
        return per_date.setdefault(date, {"fires": set(), "files": set(), "rows": 0, "other": []})

    if not os.path.isdir(runs_root):
        return [], [], [], {}, ["runs/ directory absent (%s)" % runs_root]
    for entry in sorted(glob.glob(os.path.join(runs_root, "*"))):
        if not os.path.isdir(entry):
            slot("")["files"].add(_label_of(entry))
            slot("")["other"].append(os.path.basename(entry) + " (loose in runs/, not under a date)")
            continue
        date = os.path.basename(entry)
        for path in sorted(glob.glob(os.path.join(entry, "*"))):
            base = os.path.basename(path)
            slot(date)["files"].add(_label_of(path))
            if not base.lower().endswith(".csv"):
                slot(date)["other"].append(base)
                continue
            header, raw, note = read_csv_any(path)
            if header is None:
                problems.append("shard %s/%s: %s" % (date, base, note))
                continue
            if broker_shaped(header):
                slot(date)["other"].append(base + " (saved broker snapshot)")
                broker = parse_broker_snapshot(header, raw)
                problems.extend("broker snapshot %s/%s: %s" % (date, base, warning)
                                for warning in broker["warnings"])
                continue
            ok, why = decision_shaped(header)
            if not ok:
                unrecognized.append(("%s/%s" % (date, base), why))
                continue
            recs = [normalize_row(r) for r in raw]
            rows.extend(recs)
            slot(date)["fires"].add(_label_of(path))
            slot(date)["rows"] += len(recs)
    return rows, problems, unrecognized, per_date, []


def dedupe(log_rows, shard_rows, conflicts=None):
    seen, out = {}, list(log_rows)
    dupes = 0
    for origin, records in (("folded log", log_rows), ("shard", shard_rows)):
        for r in records:
            k = row_key(r)
            if k in seen:
                kept, kept_origin = seen[k]
                changed = [c for c in COLUMNS + ["_reject_class"] if kept.get(c) != r.get(c)]
                if changed and conflicts is not None:
                    conflicts.append("duplicate %s: %s; %s" % (
                        " / ".join(k), "; ".join("%s: %s=%r, %s=%r" % (
                            c, kept_origin, kept.get(c, ""), origin, r.get(c, "")) for c in changed),
                        "%s retained" % kept_origin if origin == "shard" else "folded log rows preserved"))
                if origin == "shard":
                    dupes += 1
                continue
            seen[k] = (r, origin)
            if origin == "shard":
                out.append(r)
    return out, dupes


def row_key(r):
    return (r.get("ts", ""), r.get("ticker", ""), r.get("setup_class", ""), r.get("book", ""))


def reject_class_of(row):
    if row.get("_reject_class") in ("none", "strategy", "infrastructure", "broker"):
        return row["_reject_class"]
    if row.get("order_id"):
        return "none"
    ref = (row.get("rule_ref") or "").strip().lower()
    reason = (row.get("reason_if_rejected") or "").strip().lower()
    blob = "%s %s" % (ref, reason)
    if not blob.strip():
        return "unclassified"
    if ref.startswith(RULE_REF_NONE):
        return "none"
    if (not ref or ref.startswith(RULE_REF_NONE)) and reason.startswith(REASON_PROSE_NONE):
        return "none"
    # A composite "A | B | C" ref is led by its primary reason: our own machinery refusing first
    # (blackout) must not be relabelled a venue reject by a trailing token.
    lead = ref.split("|")[0].split("+")[0].strip()
    if lead in RULE_REF_INFRA or any(tok in lead for tok in INFRA_TOKENS):
        return "infrastructure"
    for tok in BROKER_TOKENS:
        if tok in blob:
            return "broker"
    # A composite rule_ref ("A + B + C") is classified by its FIRST segment: that is the primary
    # reason, and the trailing ones (typically the old strict_equity_allowlist_required placeholder
    # refusal) must not turn a merit reject into an infrastructure one.
    first = ref.split("+")[0].strip()
    if first in RULE_REF_INFRA or any(tok in first for tok in INFRA_TOKENS):
        return "infrastructure"
    if any(tok in first for tok in STRATEGY_TOKENS):
        return "strategy"
    if STRATEGY_RULE_REF.match(first):
        # An R-rule citation stays strategy unless the prose itself says the machinery refused.
        return "infrastructure" if any(tok in reason for tok in INFRA_TOKENS) else "strategy"
    if ref in RULE_REF_INFRA:
        return "infrastructure"
    for tok in INFRA_TOKENS:
        if tok in blob:
            return "infrastructure"
    if STRATEGY_RULE_REF.match(ref) or REASON_RULE_REF.search(reason):
        return "strategy"
    for tok in STRATEGY_TOKENS:
        if tok in ref:
            return "strategy"
    return "unclassified"


def is_closed(r):
    return bool(r.get("exit_price")) and num(r, "R_realized") is not None


def is_entry(r):
    return bool(r.get("order_id"))


def contrib(r):
    got = num(r, "pf_contrib")
    calc = None
    rr, risk = num(r, "R_realized"), num(r, "risk_realized")
    if rr is not None and risk is not None:
        calc = round(rr * risk, 4)
    if got is None:
        return (calc if calc is not None else 0.0), False
    return got, (calc is not None and abs(got - calc) > 0.01)


def sort_key(r):
    t = parse_ts(r.get("exit_price") and r.get("ts") or r.get("ts"))
    return (t or dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc), r.get("ticker", ""))


# ---------------------------------------------------------------------------------------------
# aggregate
# ---------------------------------------------------------------------------------------------

def build_book(rows, params, nav_override=None, open_override=None, session=None):
    nav = num(params, "initial_funding") or 0.0
    source, open_source = "params:static_nav_basis", "reconstructed:decision_log"
    if nav_override is not None:
        if not math.isfinite(nav_override):
            raise ValueError("manual NAV must be finite")
        nav, source = nav_override, "manual"
    open_by = {}
    if open_override:
        for pair in open_override:
            sym, _, val = pair.partition(":")
            amount = float(val or 0)
            if not math.isfinite(amount):
                raise ValueError("manual open notional must be finite")
            open_by[sizing.normalize_ticker(sym)] = amount
        open_source = "manual"
    else:
        for r in rows:
            if is_entry(r) and not r.get("exit_price"):
                t, amt = r["ticker"], num(r, "notional") or 0.0
                open_by[t] = open_by.get(t, 0.0) + amt
    open_by = {k: round(v, 2) for k, v in open_by.items() if v > 0.01}
    open_notional = round(sum(open_by.values()), 2)

    book_pct = num(params, "max_book_notional_pct")
    book_cap = round(nav * (book_pct / 100.0), 2) if book_pct is not None else round(nav, 2)
    cash_floor = num(params, "cash_floor") or 0.0
    per_name_cap = num(params, "max_per_name_usd")
    spendable = min(book_cap - open_notional, nav - cash_floor - open_notional)
    min_above = num(params, "min_tickers_above")
    min_names = num(params, "min_tickers_required")
    names_open = len(open_by)

    live = [r for r in rows if is_entry(r) and not r.get("exit_price")]
    risk_at_open = round(sum((num(r, "size") or 0) * abs((num(r, "entry") or 0) - (num(r, "stop") or 0))
                             for r in live), 2)
    # R7 read correctly: it refuses an entry that would leave more than min_tickers_above of open
    # notional spread over fewer than min_tickers_required names. It is not "one name per $70k".
    if not min_above or not min_names:
        r7 = "not configured"
    elif open_notional <= min_above:
        r7 = "not binding (%s open)" % money(open_notional)
    elif names_open >= int(min_names):
        r7 = "ok (%d names, %s open)" % (names_open, money(open_notional))
    else:
        r7 = "BREACH: %s open across %d names, R7 wants %d" % (
            money(open_notional), names_open, int(min_names))
    dates = sorted({et_date_of(parse_ts(r.get("ts"))) for r in rows if parse_ts(r.get("ts"))})
    focus = session if session is not None else (dates[-1] if dates else None)
    today = [r for r in rows if parse_ts(r.get("ts")) and et_date_of(parse_ts(r.get("ts"))) == focus]
    return {
        "nav": nav, "nav_source": source, "open_source": open_source,
        "book_cap": book_cap, "cash_floor": cash_floor,
        "per_name_cap": per_name_cap, "open_by": open_by, "open_notional": open_notional,
        "spendable": round(spendable, 2), "n_open": len(live), "risk_at_open": risk_at_open,
        "names_open": names_open, "r7": r7, "min_names": min_names, "focus_date": focus,
        "bullets_today": sum(1 for r in today if is_entry(r)),
        "orders_today": sum(1 for r in today if r.get("order_id")),
        "rejects_today": sum(1 for r in today if not r.get("order_id")),
        "min_tickers_above": min_above,
    }


def stats(rows, params):
    n = len(rows)
    out = {"n": n, "pf": None, "win": None, "exp_r": None, "gp": 0.0, "gl": 0.0,
           "sum_usd": 0.0, "sum_r": 0.0, "worst_r": None, "best_r": None, "mismatch": 0,
           "open_bullets": 0}
    if not n:
        return out
    gp = gl = tot = sr = 0.0
    wins = 0
    rs = []
    mismatch = 0
    for r in rows:
        c, bad = contrib(r)
        tot += c
        if c >= 0:
            gp += c
        else:
            gl += -c
        if c > 0:
            wins += 1
        rr = num(r, "R_realized")
        if rr is not None:
            sr += rr
            rs.append(rr)
        mismatch += int(bad)
    out.update({
        "gp": round(gp, 2), "gl": round(abs(gl), 2), "sum_usd": round(tot, 2), "sum_r": round(sr, 2),
        "pf": (round(gp / abs(gl), 3) if gl else None),
        "win": round(wins / n * 100.0, 1),
        "exp_r": round(sr / n, 3) if n else None,
        "worst_r": round(min(rs), 3) if rs else None,
        "best_r": round(max(rs), 3) if rs else None,
        "mismatch": mismatch,
    })
    return out


def group_stats(rows, params, keys):
    buckets = {}
    for r in rows:
        buckets.setdefault(tuple((r.get(k) or "?") for k in keys), []).append(r)
    return [{**dict(zip(keys, k)), **stats(v, params)} for k, v in sorted(buckets.items())]


def equity_curve(closed, nav0):
    pts, cum = [], 0.0
    for r in sorted(closed, key=sort_key):
        t = parse_ts(r.get("ts"))
        if not t:
            continue
        cum += contrib(r)[0]
        pts.append((t, round(nav0 + cum, 2)))
    return pts


def max_drawdown(curve, params, initial_capital=None):
    if not curve or (len(curve) < 2 and initial_capital is None):
        return {"usd": 0.0, "r": None, "pct": None, "from": None, "to": None}
    peak = initial_capital if initial_capital is not None else curve[0][1]
    dd = 0.0
    peak_at = None if initial_capital is not None else curve[0][0]
    at, best_peak_at = curve[0][0], peak_at
    for t, v in curve:
        if v > peak:
            peak, peak_at = v, t
        if peak - v > dd:
            dd = peak - v
            at, best_peak_at = t, peak_at
    risk = num(params, "risk_per_trade_usd") or 0.0
    nav = (initial_capital if initial_capital is not None else curve[0][1]) or 1.0
    return {"usd": round(dd, 2), "r": (round(dd / risk, 2) if risk else None),
            "pct": round(dd / abs(nav) * 100.0, 2), "from": best_peak_at, "to": at}


def reject_mix(rows):
    mix = {"none": 0, "strategy": 0, "infrastructure": 0, "broker": 0, "unclassified": 0}
    reasons = {}
    for r in rows:
        cls = reject_class_of(r)
        mix[cls] = mix.get(cls, 0) + 1
        if cls == "none":
            continue
        label = (r.get("rule_ref") or "?").strip()
        reasons[label] = reasons.get(label, 0) + 1
    return mix, sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))


# ---------------------------------------------------------------------------------------------
# frozen-baseline race -- offline quote CSVs from scripts/fetch_inputs.py; this file stays offline
# ---------------------------------------------------------------------------------------------

def read_protocol(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def cohort_start(protocol):
    """N106: the frozen cohort's first session, ET midnight, straight from protocol.json. None when
    the protocol is absent or carries no window, in which case the caller falls back and says so."""
    raw = ((protocol or {}).get("window") or {}).get("cohort_first_session_et")
    parts = str(raw or "").split("-")
    if len(parts) != 3:
        return None
    try:
        year, month, day = (int(p) for p in parts)
        return dt.datetime(year, month, day, tzinfo=ET)
    except ValueError:
        return None


def read_quotes(eval_dir):
    """Daily bars fetched offline; the leading # line is the capture stamp. None if absent."""
    path = os.path.join(eval_dir, "spy_daily.csv")
    if not os.path.exists(path):
        return None
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return None
    stamp = next((l.split("fetched_at_utc=")[1].split()[0]
                  for l in lines if l.startswith("#")), "unstamped")
    daily = []
    for rec in csv.DictReader([l for l in lines if l and not l.startswith("#")]):
        t = parse_ts(rec.get("time_key", ""))
        try:
            c = float(rec.get("close", ""))
        except (TypeError, ValueError):
            continue
        if t is not None and c > 0:
            daily.append((t, c))
    if not daily:
        return None
    daily.sort(key=lambda b: b[0])
    return {"daily": daily, "fetched_at": stamp}


def friction_model(params, protocol):
    """One conservative cost path: pam_params.csv wins, protocol.json's modeled_friction is the
    fallback. Everything here is a MODELED assumption, never broker-billed evidence."""
    pf = (protocol or {}).get("modeled_friction") or {}

    def pick(key, param_key):
        v = num(params, param_key)
        return v if v is not None else float(pf.get(key, 0.0))

    return {"platform": pick("platform_fee_usd_per_executed_order", "stock_platform_fee"),
            "per_share": pick("sell_activity_fee_usd_per_share", "stock_sell_fee_per_share"),
            "cap": pick("sell_activity_fee_cap_usd", "stock_sell_fee_cap"),
            "bps": float(pf.get("slippage_bps_per_fill", 5.0))}


def modeled_friction(r, fm):
    if not r.get("order_id") or not is_closed(r):
        return 0.0
    size, entry = num(r, "size") or 0.0, num(r, "entry") or 0.0
    exit_ = num(r, "exit_price") or entry
    activity = min(size * fm["per_share"], fm["cap"])  # one sell leg per round trip
    slippage = fm["bps"] / 10000.0 * size * (entry + exit_)
    return round(2.0 * fm["platform"] + activity + slippage, 4)


def net_pnl_curve(closed, fm):
    pts, cum = [], 0.0
    for r in sorted(closed, key=sort_key):
        t = parse_ts(r.get("ts"))
        if not t:
            continue
        cum += contrib(r)[0] - modeled_friction(r, fm)
        pts.append((t, round(cum, 2)))
    return pts


def capture_session_state(eval_dir, session_day):
    """Newest journaled `session_state` for that ET session's SPY capture, from fetch_log.jsonl.

    The collector writes one append-only line per capture, so the journal -- not the clock -- is what
    says whether the number on the page was already settled when it was saved. Returns None when the
    session has no journaled capture (or predates the field), which sends the caller back to the
    calendar. Junk lines are skipped, never guessed at.
    """
    path = os.path.join(eval_dir, "fetch_log.jsonl")
    newest = None
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict) or rec.get("refused"):
                    continue
                if rec.get("kind") != "spy_daily" or rec.get("session") != session_day:
                    continue
                newest = rec.get("session_state")
    except OSError:
        return None
    return newest


def anchor_is_provisional(anchor_t, now_utc, close_out_hhmm, journal_state=None):
    """True when that anchor bar belongs to a session that has not finished yet.

    Two evidences, and the capture journal outranks both. (1) The collector journals
    `session_state: live` whenever the rows it saved carried no moomoo `settle_price` -- measured
    2026-11-19: the response written at 20:17:17Z put that marker on all fourteen settled rows and on
    none of the 19 Nov row, and the identical call nine minutes later (20:26:21Z) still had no marker
    there while its close moved 716.67 -> 717.62. 15:45 ET is our risk deadline, not the exchange's
    print, so a calendar-only rule can call a still-streaming close settled. (2) With no
    journal to ask, fall back to the calendar: same ET session date as now and the close-out minute
    not reached. moomoo stamps a daily row at the session's START, not its close (measured: the live
    19 Nov row carried time_key 2026-11-19 00:00 ET, which is 2026-11-19T05:00Z, and before the bell it
    carried no `open` at all), so a timestamp comparison alone cannot tell a settled close from a
    streaming one. An unlisted day is provisional too: the honest default when settlement cannot be
    proven.
    """
    if anchor_t is None or now_utc is None:
        return False
    if journal_state == "live":
        return True
    if journal_state == "closed":
        return False
    now_et = now_utc.astimezone(ET)
    if anchor_t.astimezone(ET).date() != now_et.date():
        return False
    stop = hhmm_to_minutes(close_out_hhmm)
    if stop is None:
        return True
    return now_et.hour * 60 + now_et.minute < stop


def spy_shadow_curve(daily, capital, window_start=None, require_prior=False):
    """A notional buy-and-hold -- never an order. Anchored to the last close before the window.
    require_prior (N106, frozen cohort): when no bar precedes the window, return nothing rather than
    silently re-basing the race onto the cohort's own first close."""
    if not daily or not capital:
        return [], (None, None)
    i = 0
    if window_start is not None:
        prior = [k for k, b in enumerate(daily) if b[0] < window_start]
        if prior:
            i = prior[-1]
        elif require_prior:
            return [], (None, None)
    ref_t, ref_c = daily[i]
    pts = [(t, round(capital * (c / ref_c - 1.0), 2)) for t, c in daily[i:]]
    return pts, (ref_t, ref_c)


def read_calendar(inputs_dir):
    _, rows, note = read_csv_any(os.path.join(inputs_dir, "closed_dates.csv"))
    cal = {}
    for r in rows:
        d = (r.get("et_session_date") or "").strip()
        if d:
            cal[d] = r
    _, bl, bnote = read_csv_any(os.path.join(inputs_dir, "event_blackout.csv"))
    return cal, bl, note, bnote


def cron_match(spec, value, lo=0, hi=None):
    """One cron field, standard 5-field semantics. hi defaults to the field's own range via the
    caller, so `*/15` in an hour field can never match hour 5 -- the bug that silently zeroed the
    whole expected-fire schedule."""
    if hi is None:
        hi = 59
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            continue
        base, sep, step_s = part.partition("/")
        step = 1
        if sep:
            try:
                step = max(1, int(step_s))
            except ValueError:
                continue
        else:
            step_s = ""
        if base == "*":
            first, last = lo, hi
        elif "-" in base:
            a, _, b = base.partition("-")
            try:
                first, last = int(a), int(b)
            except ValueError:
                continue
        else:
            try:
                first = int(base)
            except ValueError:
                continue
            last = hi if step_s else first
        if last > hi:
            last = hi
        if first <= value <= last and (value - first) % step == 0:
            return True
    return False



def _is_tick_schedule(name):
    """Tick schedules: the old pam-tick* family and, since the 2026-11-20 relay, pam-2-relay-tick."""
    return name.startswith("pam-tick") or name.endswith("relay-tick")


def read_schedules(sched_dir):
    out = []
    # schedule_ids.json = the schedules that exist live; bodies left on disk after a merge/retirement
    # must not inflate the expected-fire count. Absent/unreadable => keep every body.
    try:
        with open(os.path.join(sched_dir, "schedule_ids.json"), encoding="utf-8") as fh:
            ids = json.load(fh)
    except (OSError, ValueError):
        ids = None
    live = set(ids) if isinstance(ids, dict) and ids else None
    for path in sorted(glob.glob(os.path.join(sched_dir, "*.json"))):
        try:
            with open(path, encoding="utf-8") as fh:
                body = json.load(fh)
        except (OSError, ValueError):
            continue
        if live is not None and "trigger_policy" in body and (body.get("name") or "") not in live:
            continue
        tp = body.get("trigger_policy") or {}
        expr = (tp.get("expression") or "").split()
        if len(expr) != 5:
            continue
        out.append({"name": body.get("name") or os.path.basename(path), "fields": expr,
                    "tz": tp.get("timezone") or "Asia/Singapore",
                    "template_id": body.get("template_id", ""),
                    "timeout_ms": (body.get("execution") or {}).get("timeout_ms")})
    return out


def expected_fires(schedules, date_str, cal):
    """Every cron fire whose ET date is `date_str`. SGT afternoon fires land on the PREVIOUS ET
    date (§0.2's mask trap), so the conversion happens here rather than trusting the day-of-month
    in the mask."""
    try:
        y, m, d = (int(x) for x in date_str.split("-"))
    except ValueError:
        return []
    start = dt.datetime(y, m, d, tzinfo=ET)
    out = []
    for sch in schedules:
        f = sch["fields"]
        # A cron is read in ITS OWN zone (the 2026-11-20 merge moved every schedule to
        # America/New_York; matching them in SGT shifted each expected fire by 13 hours).
        zone = ET if "new_york" in (sch.get("tz") or "").lower() else SGT
        for minute in range(1440):
            t_et = start + dt.timedelta(minutes=minute)
            t_sgt = t_et.astimezone(SGT)
            t_cron = t_et.astimezone(zone)
            dow = t_cron.isoweekday() % 7
            if (cron_match(f[0], t_cron.minute, 0, 59) and cron_match(f[1], t_cron.hour, 0, 23)
                    and cron_match(f[2], t_cron.day, 1, 31) and cron_match(f[3], t_cron.month, 1, 12)
                    and cron_match(f[4], dow, 0, 6)):
                out.append({"schedule": sch["name"], "fire_utc": t_et.astimezone(dt.timezone.utc),
                            "hhmm_et": t_et.strftime("%H%M"), "hhmm_sgt": t_sgt.strftime("%H%M")})
    row = cal.get(date_str)
    kind = (row or {}).get("kind", "unlisted")
    if kind == "market_closed":
        return []
    return sorted(out, key=lambda x: x["fire_utc"])


def coverage(runs_root, cal, schedules, date_str, per_date, n_log_rows, n_rows_total):
    """The states §5.8's 'empty dashboard vs dead sink' warning demands we tell apart."""
    expected = [f for f in expected_fires(schedules, date_str, cal)
                if _is_tick_schedule(f["schedule"])]
    present = per_date.get(date_str, {"fires": set(), "files": set(), "rows": 0, "other": []})
    have = sorted(present["fires"])
    have_files = sorted(present.get("files") or set())
    row = cal.get(date_str) if cal else None
    kind = (row or {}).get("kind") if row else "unlisted"
    stop_min = hhmm_to_minutes((row or {}).get("entries_stop_et"))
    after_stop = [f for f in expected if stop_min is not None
                  and (int(f["hhmm_et"][:2]) * 60 + int(f["hhmm_et"][2:])) > stop_min]
    stale = sorted(d for d in per_date if cal and d not in cal)
    if n_rows_total == 0 and not per_date:
        state = "NOT STARTED"
        why = ("no fire files anywhere and the decision log has 0 rows -- the executor/pam-report "
               "have not written yet. This is a build gap, not a dead sink.")
    elif kind == "market_closed":
        state = "CLOSED"
        why = "closed_dates.csv says no US session; nothing was expected"
    elif kind == "unlisted":
        state = "UNLISTED DATE"
        why = "%s is not in closed_dates.csv -- the clock and the fire schedule are unknown" % date_str
    elif not expected:
        state = "NO SCHEDULE"
        why = "no pam-tick-* cron resolved for this date from cloud/schedules/"
    elif not have_files:
        state = "MISSING FIRES"
        why = "%d ticks expected, nothing at all under runs/%s/ -- pipeline suspicion" % (
            len(expected), date_str)
    elif not have:
        state = "FIRED, NO SHARD"
        why = ("%d files landed for %d tick labels, but none is a §4 decision CSV -- the run is "
               "alive and the decision contract is not (%s)"
               % (len(have_files), len(have_files), ", ".join(present["other"][:3]) or "no md/json"))
    elif len(have) < len(expected):
        state = "PARTIAL FIRES"
        why = "%d decision shards of %d expected tick fires" % (len(have), len(expected))
    elif present["rows"] == 0 and n_log_rows == 0:
        state = "RAN, ZERO SETUPS"
        why = "fires landed but no decision rows -- a legitimate outcome, not an error"
    else:
        state = "OK"
        why = "%d decision shards, %d shard rows for the date" % (len(have), present["rows"])
    return {"date": date_str, "kind": kind, "expected": len(expected), "present": have,
            "present_n": len(have), "files": have_files, "files_n": len(have_files),
            "other_files": present["other"], "state": state, "why": why,
            "fires_after_entry_stop": len(after_stop), "stale_dates": stale,
            "rows_for_date": present["rows"]}


def clock(now_utc, cal, blackouts, params, date_str):
    row = cal.get(date_str) if cal else None
    now_et = now_utc.astimezone(ET)
    stop = hhmm_to_minutes((row or {}).get("entries_stop_et"))
    flat = hhmm_to_minutes((row or {}).get("close_out_et"))
    if flat is None:
        flat = hhmm_to_minutes(params.get("close_out_et"))
    now_min = now_et.hour * 60 + now_et.minute
    kind = (row or {}).get("kind") if row else "unlisted"
    if kind == "market_closed":
        phase = "market closed"
    elif not row:
        phase = "not in closed_dates.csv"
    elif now_min < 570:
        phase = "pre-open"
    elif flat is not None and now_min > flat:
        phase = "after the flatten deadline"
    elif stop is not None and now_min > stop:
        phase = "entries stopped - flatten only"
    else:
        phase = "live - entries allowed"
    day_events = []
    for e in blackouts or []:
        t = parse_ts((e.get("ts_et") or "") + "+00:00" if len(str(e.get("ts_et", ""))) == 16
                     else e.get("ts_et"))
        if t and et_date_of(t) == date_str:
            day_events.append({"t_et": t.astimezone(ET), "star": e.get("star", ""),
                               "label": e.get("kind", ""), "ticker": e.get("ticker_or_macro", ""),
                               "source": e.get("source", "")})
    day_events.sort(key=lambda x: x["t_et"])
    return {
        "now_et": now_et, "date": date_str, "kind": kind or "unlisted", "phase": phase,
        "note": (row or {}).get("note", ""),
        "entries_stop_et": (row or {}).get("entries_stop_et", ""),
        "close_out_et": (row or {}).get("close_out_et", ""),
        "to_entries_stop_s": ((stop - now_min) * 60 if stop is not None else None),
        "to_flatten_s": ((flat - now_min) * 60 if flat is not None else None),
        "events": day_events,
    }


def git_meta(repo, no_git):
    if no_git:
        return {"state": "disabled", "commit": "", "age": "", "behind": ""}
    def run(args):
        try:
            return subprocess.run(["git", "-C", repo] + args, capture_output=True, text=True,
                                  timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    line = run(["log", "-1", "--format=%h|%ct|%s", "--", "cloud/state"])
    commit = age = ""
    if line:
        parts = line.split("|")
        commit = parts[0]
        try:
            delta = (dt.datetime.now(dt.timezone.utc)
                     - dt.datetime.fromtimestamp(int(parts[1]), dt.timezone.utc))
            age = "%d min ago" % int(delta.total_seconds() // 60)
        except (ValueError, IndexError):
            age = ""
    behind = run(["rev-list", "--count", "HEAD..origin/main"])
    return {"state": "ok" if commit else "untracked", "commit": commit, "age": age,
            "behind": behind,
            "note": "" if commit else "nothing under cloud/state has ever been committed"}


def mtime_of(paths):
    stamps = [os.path.getmtime(p) for p in paths if os.path.exists(p)]
    return dt.datetime.fromtimestamp(max(stamps), dt.timezone.utc) if stamps else None


# ---------------------------------------------------------------------------------------------
# render
# ---------------------------------------------------------------------------------------------

def money(x, dp=2):
    return DASH if x is None else "$%s" % format(round(x, dp), ",.%df" % dp)


def snum(x, dp=2, suffix=""):
    return DASH if x is None else "%s%s" % (format(round(x, dp), ",.%df%s" % (dp, suffix)), "")


def pct(x, dp=1):
    return DASH if x is None else "%.*f%%" % (dp, x)


def secs(h):
    if h is None:
        return DASH
    sign = "-" if h < 0 else ""
    h = abs(int(h))
    return "%s%02d:%02d:%02d" % (sign, h // 3600, (h % 3600) // 60, h % 60)


def tag(text, cls=""):
    return '<span class="tag %s">%s</span>' % (cls, esc(text))


STATE_CLASS = {"OK": "ok", "CLOSED": "muted", "RAN, ZERO SETUPS": "warn",
               "MISSING FIRES": "bad", "PARTIAL FIRES": "bad", "NOT STARTED": "bad",
               "FIRED, NO SHARD": "bad", "UNLISTED DATE": "bad", "NO SCHEDULE": "bad"}


def svg_line(curve, nav0, width=760, height=260):
    if len(curve) < 2:
        return '<div class="empty">Equity curve needs at least 2 closed bullets &mdash; %d so far.</div>' % len(curve)
    left, right, top, bottom = 86, width - 14, 24, height - 34
    vals = [v for _, v in curve] + [nav0]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    t0, t1 = curve[0][0].timestamp(), curve[-1][0].timestamp()

    def y(value):
        return bottom - (bottom - top) * (value - lo) / span

    points = [(left + (right - left) * (t.timestamp() - t0) / ((t1 - t0) or 1.0), y(value))
              for t, value in curve]
    poly = " ".join("%.1f,%.1f" % point for point in points)
    out = ['<svg viewBox="0 0 %d %d" class="chart" role="img" aria-label="Reconstructed strategy equity">'
           '<title>Fixed basis %s; latest reconstructed equity %s</title>'
           % (width, height, money(nav0), money(curve[-1][1]))]
    for value in (lo, (lo + hi) / 2, hi):
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="gridline"/>'
                   '<text x="%d" y="%.1f" text-anchor="end" class="ax">%s</text>'
                   % (left, y(value), right, y(value), left - 12, y(value) + 4, money(value)))
    out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="base"/>'
               '<polygon points="%.1f,%d %s %.1f,%d" class="area"/>'
               '<polyline points="%s" class="line"/>'
               % (left, y(nav0), right, y(nav0), points[0][0], bottom, poly,
                  points[-1][0], bottom, poly))
    for x, anchor, time in ((left, "start", curve[0][0]), (right, "end", curve[-1][0])):
        out.append('<text x="%d" y="%d" text-anchor="%s" class="ax">%s</text>'
                   % (x, height - 7, anchor, time.astimezone(ET).strftime("%d %b %H:%M ET")))
    out.append("</svg>")
    return "".join(out)


def svg_race(series, width=760, height=260):
    """Several cumulative-P&L series on one shared time axis. series = [(label, css_cls, pts)]."""
    drawn = [(label, cls, pts) for label, cls, pts in series if pts]
    all_pts = [pt for _, _, pts in drawn for pt in pts]
    if len(all_pts) < 2:
        return '<div class="empty">The baseline race needs at least two plotted points.</div>'
    left, right, top, bottom = 86, width - 14, 24, height - 34
    t_min = min(t for t, _ in all_pts)
    t_max = max(t for t, _ in all_pts)
    vals = [v for _, v in all_pts] + [0.0]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0

    def x(t):
        return left + (right - left) * (t.timestamp() - t_min.timestamp()) / (
            (t_max - t_min).total_seconds() or 1.0)

    def y(value):
        return bottom - (bottom - top) * (value - lo) / span

    out = ['<svg viewBox="0 0 %d %d" class="chart" role="img" aria-label="Cumulative P&L race: '
           'PAM net of modeled costs, SPY shadow, cash">' % (width, height)]
    for value in (lo, (lo + hi) / 2, hi):
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="gridline"/>'
                   '<text x="%d" y="%.1f" text-anchor="end" class="ax">%s</text>'
                   % (left, y(value), right, y(value), left - 12, y(value) + 4, money(value)))
    out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="line3"/>'
               % (left, y(0.0), right, y(0.0)))
    for _, cls, pts in drawn:
        poly = " ".join("%.1f,%.1f" % (x(t), y(v)) for t, v in pts)
        out.append('<polyline points="%s" class="%s"/>' % (poly, cls))
    for xv, anchor, moment in ((left, "start", t_min), (right, "end", t_max)):
        out.append('<text x="%d" y="%d" text-anchor="%s" class="ax">%s</text>'
                   % (xv, height - 7, anchor, moment.astimezone(ET).strftime("%d %b %H:%M ET")))
    out.append("</svg>")
    return "".join(out)


def svg_bars(items, cap=None, width=760, row_h=22, unit="$"):
    """Horizontal bars with an optional cap line. items = [(label, value, cls)]."""
    if not items:
        return '<div class="empty">nothing to draw</div>'
    vals = [v for _, v, _ in items] + ([cap] if cap else []) + [0]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    height = row_h * len(items) + 26
    pad = 8
    inner = width - 2 * pad
    out = ['<svg viewBox="0 0 %d %d" class="chart" role="img" aria-label="bars">' % (width, height)]
    for i, (label, val, cls) in enumerate(items):
        y = pad + i * row_h
        x0 = pad + inner * ((0 - lo) / span)
        x1 = pad + inner * ((val - lo) / span)
        left, w = min(x0, x1), abs(x1 - x0)
        out.append('<rect x="%0.1f" y="%d" width="%0.1f" height="%d" class="bar %s"/>'
                   % (left, y, max(w, 1), row_h - 8, cls or ""))
        out.append('<text x="%d" y="%d" class="lab">%s</text>'
                   % (pad, y + row_h - 2, esc(label)))
        out.append('<text x="%0.1f" y="%d" class="val">%s%s</text>'
                   % (min(x1 + 4, width - pad - 60), y + row_h - 2,
                      ("%s" % format(val, ",.0f")) if unit == "$" else esc(snum(val, 2)),
                      ""))
    if cap is not None:
        cx = pad + inner * ((cap - lo) / span)
        out.append('<line x1="%0.1f" y1="%d" x2="%0.1f" y2="%d" class="cap"/>'
                   % (cx, pad - 4, cx, height - 20))
        out.append('<text x="%0.1f" y="%d" class="caplab">cap %s%s</text>'
                   % (min(cx + 3, width - 110), pad + 2, "$" if unit == "$" else "",
                      format(cap, ",.0f")))
    out.append("</svg>")
    return "".join(out)


def table(headers, rows_, cls="", title=None, sub=None):
    out = []
    if title:
        out.append('<h3>%s</h3>' % esc(title))
    if sub:
        out.append('<p class="sub">%s</p>' % sub)
    out.append('<div class="table-scroll" tabindex="0" role="region" aria-label="%s"><table class="%s"><thead><tr>'
               % (esc(title or "Data table"), cls))
    out.extend("<th>%s</th>" % h for h in headers)
    out.append("</tr></thead><tbody>")
    if not rows_:
        out.append('<tr><td class="empty" colspan="%d">no rows</td></tr>' % len(headers))
    for r in rows_:
        out.append("<tr>")
        out.extend("<td>%s</td>" % c for c in r)
        out.append("</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def panel(inner, cls=""):
    return '<div class="card %s">%s</div>' % (cls, inner)


def metric(label, value, note, cls=""):
    return ('<div class="metric %s"><p class="eyebrow">%s</p><strong>%s</strong>'
            '<p class="sub">%s</p></div>' % (cls, esc(label), value, note))


def render(m):
    p = []
    a = p.append
    meta, ck, cov, bk = m["meta"], m["clock"], m["coverage"], m["book"]
    broker, st = m["broker"], m["stats"]["closed"]
    cash = broker["cash"]
    equity = cash.get("total_asset")
    equity_change = equity - 100000 if equity is not None else None
    positions = broker["positions"]
    observed_positions = [r for r in positions if r["qty"] is not None and r["qty"] != 0]
    exposure = (sum(abs(r["mv"]) for r in observed_positions)
                if positions and all(r["qty"] is not None for r in positions)
                and all(r["mv"] is not None for r in observed_positions) else None)
    a("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>")
    a("<meta name='viewport' content='width=device-width,initial-scale=1'>")
    a("<title>PAM Trading Desk | %s</title><style>%s</style></head><body>"
      % (esc(meta["session"]), CSS))
    a("<a class='skip' href='#workspace'>Skip to dashboard</a><main class='shell'>")
    a("<header class='topbar'><div class='brand'><span class='brand-mark' aria-hidden='true'>P</span>"
      "<div><b>PAM<span class='brand-divider'>/</span>Trading desk</b>"
      "<p>MOOMOO &times; QODER CHALLENGE</p></div></div>"
      "<nav aria-label='Reference'><a href='#playbook'>Playbook</a><a href='#contest'>Contest rules</a>"
      "<span class='tag muted'>READ ONLY</span></nav></header>")
    a("<div class='hero'><div><p class='eyebrow'>THE ACCOUNT. THE STRATEGY. THE EVIDENCE.</p>"
      "<h1>Portfolio overview<span class='accent'>.</span></h1>"
      "<p class='lead'>One trading desk. A clear line between what is recorded and what is known.</p>"
      "</div><div class='session-stamp'><span class='eyebrow'>SELECTED SESSION &middot; ET</span>"
      "<strong>%s</strong><span class='sub'>Account 5830214 &middot; paper trading</span></div></div>"
      % esc(meta["session"]))
    if meta["fixture"]:
        a("<div class='notice fixture'><b>SYNTHETIC FIXTURE</b><span>Test data only. "
          "No competition account data is used in this view.</span></div>")
    a("<div class='notice'><span class='notice-dot' aria-hidden='true'></span><div>"
      "<b>Saved evidence, not a live feed</b><span>Latest in-scope evidence: %s ET. "
      "Clocks and figures are fixed at page generation; refreshing does not fetch broker data.</span>"
      "</div></div>" % esc(meta["data_as_of"]))
    if meta["conflicts"]:
        a("<div class='notice fixture'><div><b>Conflicting decision evidence</b><span>"
          "%d conflicting duplicates found. Folded-log precedence is preserved; inspect Sources &amp; diagnostics "
          "before relying on reconstructed results.</span></div></div>" % len(meta["conflicts"]))
    a("<div id='workspace' class='workspace'><input type='radio' name='tab' id='t-console' checked>"
      "<label class='tab' for='t-console'>Console <span>Account &amp; operations</span></label>"
      "<input type='radio' name='tab' id='t-report'>"
      "<label class='tab' for='t-report'>Report <span>Performance &amp; evidence</span></label>")
    a("<section class='view' id='s-console' aria-label='Console'><div class='metrics'>")
    a(metric("Saved account equity", money(equity), "Broker snapshot &middot; USD", "featured"))
    a(metric("Change from starting funds", money(equity_change),
             "Versus $100,000 &middot; not today's P&amp;L",
             "positive" if equity_change is not None and equity_change > 0 else ""))
    a(metric("Observed gross exposure", money(exposure), "Listed positions only &middot; saved snapshot"))
    a(metric("Decision-shard coverage", "%d<span class='metric-denom'> / %d</span>"
             % (cov["present_n"], cov["expected"]), tag(cov["state"], STATE_CLASS.get(cov["state"], "warn"))))
    a("</div><div class='grid two'>")
    account_body = ("<div class='card-heading'><div><p class='eyebrow'>ACCOUNT EVIDENCE</p>"
                    "<h2>The saved broker view</h2></div>%s</div>"
                    % tag("Snapshot" if broker["available"] else "Unavailable", "muted"))
    if broker["available"]:
        account_body += ("<p class='sub'>File time: %s. Filename-derived; capture time is not independently verified.</p>"
                         % esc(broker["as_of"]))
        account_body += table(["Broker field", "USD"], [
            ["Cash balance", money(cash.get("balance"))],
            ["Funds on hold", money(cash.get("hold"))],
            ["Long / short market value", "%s / %s" % (money(cash.get("long_mv")), money(cash.get("short_mv")))],
            ["Remaining liquidity", tag("Not supplied", "warn")]], cls="compact")
        account_body += "<p class='sub source'>Source: <code>%s</code></p>" % esc(broker["source"])
        if broker["warnings"]:
            account_body += "<p class='sub'>%s See Sources &amp; diagnostics.</p>" % tag(
                "%d snapshot warnings" % len(broker["warnings"]), "warn")
    else:
        account_body += "<div class='empty'>No eligible broker snapshot. Account figures stay unknown, not zero.</div>"
    account_body += "<p class='footnote'>Cash is not remaining liquidity. These fields do not certify buying power or margin safety.</p>"
    a(panel(account_body))
    a(panel("<div class='card-heading'><div><p class='eyebrow'>SESSION PLAN</p><h2>Session milestones</h2>"
            "</div>%s</div><p class='sub'>%s &middot; %s. Evaluated at build time.</p>"
            % (tag(ck["phase"], "muted"), esc(ck["date"]), esc(ck["kind"]))
            + table(["Milestone", "ET / status"], [
                ["Entry cutoff", "%s ET" % esc(ck["entries_stop_et"] or "Not scheduled")],
                ["Flatten deadline", "%s ET" % esc(ck["close_out_et"] or "Not scheduled")],
                ["Time to entry cutoff / flatten", "%s / %s" % (secs(ck["to_entries_stop_s"]), secs(ck["to_flatten_s"]))],
                ["Next scheduled fire", esc(meta["next_fire"])]] , cls="compact")
            + "<p class='footnote'><code>closed_dates.csv</code> owns deadlines, including half-days. %s "
              "Negative countdowns mean the deadline has passed.</p>" % esc(ck["note"] or "")))
    a("</div><div class='grid two'>")
    a(panel("<div class='card-heading'><div><p class='eyebrow'>RUN VISIBILITY</p><h2>Pipeline health</h2></div>%s</div>"
            % tag(cov["state"], STATE_CLASS.get(cov["state"], "warn"))
            + "<p>%s</p>" % esc(cov["why"])
            + "<div class='mini-stats'><div><strong>%d</strong><span>decision rows</span></div>"
              "<div><strong>%d</strong><span>file labels seen</span></div>"
              "<div><strong>%d</strong><span>post-cutoff ticks</span></div></div>"
              % (cov["rows_for_date"], cov["files_n"], cov["fires_after_entry_stop"])
            + "<p class='footnote'>A run file is not proof of a valid decision shard. "
              "Scheduled ticks after the entry cutoff must refuse new entries. No agent heartbeat is verified here.</p>"))
    a(panel("<p class='eyebrow'>CHECKS THAT STILL NEED EVIDENCE</p><h2>Do not mistake a limit for a pass</h2>"
            + table(["Contest / strategy control", "Evidence status"], [
                ["200 executed orders per day", tag("Daily total unverified", "warn")],
                ["100 simultaneous positions", tag("Snapshot only", "muted")],
                ["40% per stock / ETF", tag("Denominator unresolved", "warn")],
                ["Daily / portfolio kill switch", tag("Not configured", "warn")]], cls="compact")
            + "<p class='footnote'>Cancelled and amended orders do not consume the executed-order allowance. "
              "Complete session history is needed before reporting remaining quota.</p>"))
    a("</div>")
    position_rows = [[esc(r["symbol"]), snum(r["qty"], 0), money(r["mv"]), money(r["cost_price"])]
                     for r in positions]
    a(panel(table(["Symbol", "Quantity", "Market value", "Cost price"], position_rows,
                  title="Positions in the saved snapshot",
                  sub="Zero-quantity records are retained. Missing records do not certify a flat account; "
                      "this table is not a current broker query.")))
    order_rows = [[esc(r["order_id"]), esc(r["symbol"]), esc(r["side"]), esc(r["status"]),
                   snum(r["qty"], 0), snum(r["cum_qty"], 0), money(r["price"], 3),
                   money(r["avg_fill_price"], 3), esc(r["updated"])]
                  for r in sorted(broker["orders"], key=lambda r: (r["updated"], r["order_id"]), reverse=True)[:20]]
    a(panel("<details><summary>Order evidence <span class='summary-note'>%d observed filled order IDs</span></summary>"
            % broker["observed_filled_orders"]
            + table(["Order ID", "Symbol", "Side", "Broker status", "Ordered", "Filled", "Limit", "Avg fill", "Updated UTC"],
                    order_rows, title="Latest 20 orders listed in this snapshot",
                    sub="Observed fills are unique IDs with cumulative quantity above zero, not a verified daily count. "
                        "Cancelled remainders are not pending exposure. Raw broker statuses are preserved.")
            + "</details>"))
    a(panel("<details><summary>PAM risk estimate <span class='summary-note'>Reconstructed, not broker buying power</span></summary>"
            + table(["Measure", "Estimate", "Basis"], [
                ["Open notional", money(bk["open_notional"]), esc(bk["open_source"])],
                ["NAV basis", money(bk["nav"]), esc(bk["nav_source"])],
                ["Book cap", money(bk["book_cap"]), "%s%% of NAV" % snum(_pct_of_nav(bk), 0)],
                ["Remaining allocation", money(bk["spendable"]), "Configured cap and %s retained cash" % money(bk["cash_floor"])],
                ["Risk at open", money(bk["risk_at_open"]), "Logged entry-to-stop risk; execution can differ"],
                ["Open names / R7", str(bk["names_open"]), esc(bk["r7"])],
                ["Logged entries / rejects", "%d / %d" % (bk["orders_today"], bk["rejects_today"]),
                 "Selected session; not the contest's executed-order total"]])
            + svg_bars([(t, v, "") for t, v in sorted(bk["open_by"].items(), key=lambda kv: -kv[1])], cap=bk["per_name_cap"])
            + "<p class='sub'>Per-name PAM ceiling %s. Manual inputs: <code>--nav</code> and "
              "<code>--open-name TICKER:USD</code>; overrides are estimates, not broker reconciliation.</p></details>"
              % money(bk["per_name_cap"])))
    a(panel(table(["ET", "Ticker", "Setup", "Book", "Entry", "Stop", "Size", "Notional", "Risk", "R", "Gate", "Rule"],
                  m["recent_rows"], title="Decision journal",
                  sub="Latest 25 selected-session evaluations, newest first. Rejects remain visible. "
                      "The gate is derived: <code>reject_class</code> is not a log column.")))
    a("</section><section class='view' id='s-report' aria-label='Report'><div class='metrics'>")
    a(metric("Logged strategy P&L", money(st["sum_usd"]), "%d closed bullets &middot; unreconciled" % st["n"], "featured"))
    a(metric("Win rate", pct(st["win"]), "Closed evaluations only &middot; not account return"))
    a(metric("Profit factor", snum(st["pf"], 3), "Gross profit / gross loss &middot; undefined without losses"))
    a(metric("Expectancy", snum(st["exp_r"], 3) + "<span class='metric-denom'> R</span>", "Uses realized sized risk, not intended risk"))
    a("</div><div class='notice'><div><b>Strategy results are not broker net P&amp;L</b>"
      "<span>Logged contributions can omit fees, financing, probes and other activity. "
      "Small samples are inconclusive; strict and loose history stays separately labeled.</span></div></div>")
    a("<div class='grid report-grid'>")
    a(panel("<div class='card-heading'><div><p class='eyebrow'>RECONSTRUCTED PERFORMANCE</p>"
            "<h2>Every closed decision, in context</h2></div>%s</div>"
            % tag("Inconclusive sample" if st["n"] < INCONCLUSIVE_N else "Logged history", "muted")
            + "<p class='sub'>Fixed starting basis %s + cumulative logged P&amp;L. "
              "Not the saved account-equity series.</p>" % money(m["equity_basis"])
            + svg_line(m["equity"], m["equity_basis"])))
    a(panel("<p class='eyebrow'>PERFORMANCE DETAILS</p><h2>Risk &amp; sample</h2>"
            + table(["Measure", "Value"], [
                ["Closed / open bullets", "%d / %d" % (st["n"], bk["n_open"])],
                ["Gross profit / loss", "%s / %s" % (money(st["gp"]), money(st["gl"]))],
                ["Best / worst R", "%s / %s" % (snum(st["best_r"]), snum(st["worst_r"]))],
                ["Maximum drawdown", "%s (%s)" % (money(m["dd"]["usd"]), pct(m["dd"]["pct"]))],
                ["Contribution mismatches", str(st["mismatch"])]], cls="compact")
            + "<p class='footnote'>Mismatch = logged contribution differs from R &times; realized risk by more than $0.01. "
              "Drawdown includes the initial capital peak.</p>"))
    a("</div>")
    rc = m["race"]
    race_body = ("<div class='card-heading'><div><p class='eyebrow'>FROZEN-BASELINE RACE</p>"
                 "<h2>PAM vs SPY buy-and-hold vs cash, on one axis</h2></div>"
                 + tag("Shadow baselines · no order placed", "muted") + "</div>")
    if rc["quotes"] is None:
        race_body += ("<div class='empty'>No fetched baseline quotes yet. After a close run "
                      "<code>python3 scripts/fetch_inputs.py --how</code>, save the SPY response and "
                      "ingest it into <code>evaluation/inputs/</code>; this page never goes online."
                      "</div>")
    elif not rc["spy_pts"]:
        race_body += ("<div class='empty'>No close exists before the frozen cohort start %s, so the "
                      "shadow stays empty rather than re-basing on the cohort's own first close (N106). "
                      "Run <code>python3 scripts/frozen_baseline_fetch.py --date %s</code> to fetch the "
                      "pre-cohort history.</div>"
                      % (esc(rc["window_start"].astimezone(ET).strftime("%d %b %Y"))
                         if rc["window_start"] else "?",
                         esc((rc["window_start"] - dt.timedelta(days=1)).strftime("%Y-%m-%d"))
                         if rc["window_start"] else "<day>"))
    else:
        race_body += ("<p class='sub'>Cumulative P&amp;L from a common zero. SPY = %s held from the "
                      "%s close of %s &mdash; an accounting shadow, never a contest order. The dotted "
                      "grey line is cash, flat at zero. Quotes captured %s UTC. Anchor basis: %s.%s</p>"
                      % (money(rc["capital"]), snum(rc["spy_anchor_close"], 2),
                         esc(rc["spy_anchor_time"].astimezone(ET).strftime("%d %b %Y"))
                         if rc["spy_anchor_time"] else "the first fetched bar",
                         esc(rc["quotes"]["fetched_at"]), esc(rc["anchor_basis"] or "unstated"),
                         (" <b>The anchor close is provisional:</b> it belongs to %s, whose close "
                          "moomoo had not settled when this file was fetched (the session's daily row "
                          "carried no <code>settle_price</code>, and its close moved between captures), "
                          "so the fetch log journals it <code>live</code>. Re-run "
                          "<code>scripts/frozen_baseline_fetch.py</code> once that session's settled bar "
                          "exists -- after the 16:00 ET bell, not merely after our 15:45 flatten -- and "
                          "it overwrites this one."
                          % esc(rc["spy_anchor_time"].astimezone(ET).strftime("%d %b"))
                          if rc.get("anchor_provisional") else "")))
        race_body += svg_race([("PAM net", "line", rc["net_curve"]),
                               ("SPY shadow", "line2", rc["spy_pts"])])
        race_body += ("<p class='legend'><span><i class='k-pam'></i>PAM net of modeled costs</span>"
                      "<span><i class='k-spy'></i>SPY shadow</span>"
                      "<span><i class='k-cash'></i>Cash (flat 0)</span></p>")
    race_body += table(["Runner", "Cumulative P&L"], [
        ["Logged P&L, as recorded (gross)", money(st["sum_usd"])],
        ["Modeled friction", "&minus;" + money(rc["friction_total"])],
        ["PAM net (modeled)", money(rc["net_last"])],
        ["SPY shadow", money(rc["spy_pts"][-1][1]) if rc["spy_pts"] else DASH],
        ["Cash", money(0.0)]], cls="compact")
    fmz = rc["fm"]
    race_body += ("<p class='footnote'>Friction is MODELED from supplied contest terms, not billed "
                  "evidence: two executed orders per round trip &times; %s platform fee, sell activity "
                  "%s per share capped at %s, and %s bps adverse slippage on each fill leg; a partial "
                  "fill shares its order&rsquo;s single platform fee. Rejects carry zero cost. Cohort "
                  "boundaries and hashes live in <code>evaluation/protocol.json</code>.</p>"
                  % (money(fmz["platform"]), snum(fmz["per_share"], 6), money(fmz["cap"]),
                     snum(fmz["bps"], 1)))
    a(panel(race_body))
    a(panel(table(["Setup", "Book", "Closed", "PF", "Win %", "Exp. R", "P&L $", "Worst R"],
                  m["stats"]["by_class"], title="Setup scorecard",
                  sub="Strict is the execution policy; loose is shadow-only. Historical labels are preserved, "
                      "not certified as compliant. A small sample is not evidence of an edge.")
            + svg_bars([("%s / %s" % (r[0], r[1]), _float_cell(r[5]),
                         "neg" if _float_cell(r[5]) < 0 else "pos")
                        for r in m["stats"]["by_class"] if _float_cell(r[5]) is not None], unit="R")))
    a(panel(table(["Rule / reason", "Count", "Class"], m["stats"]["reasons"], title="Why trades did not happen",
                  sub="Strategy rejections, infrastructure gaps and broker refusals are separate. "
                      "Rejected evaluations never enter the closed-trade win rate.")
            + "<p class='footnote'>Capacity cost: %s R, a counterfactual estimate from %d infrastructure rejects. "
              "Excluded from every P&amp;L figure.</p>"
              % (snum(m["stats"]["capacity_cost_r"]), m["stats"]["mix"]["infrastructure"])))
    a(panel("<details><summary>Full evaluation ledger <span class='summary-note'>%d in-scope rows</span></summary>"
            % meta["n_rows"]
            + table(["ET", "Ticker", "Setup", "Book", "Entry", "Stop", "Target", "RR", "Size", "Notional",
                     "Risk", "Exit", "Exit reason", "R", "Contribution", "Gate", "Rule", "Reason"],
                    m["all_rows"], sub="Latest 400 evaluations, newest first. Exit labels are historical claims, "
                                        "not independent proof of a stop trigger.") + "</details>"))
    a("</section></div>")
    a(PLAYBOOK)
    a("<details id='contest' class='card reference'><summary>Competition rulebook "
      "<span class='summary-note'>11 clauses &middot; reference, not a compliance certificate</span></summary>"
      "<p class='sub'>Source: user-supplied account terms, recorded 19 Nov 2026 in NOTES.md. "
      "Organizer wording has not been independently verified. Contest permissions do not expand PAM policy.</p>")
    for n, (title, body) in enumerate(CONTEST_TERMS, 1):
        a("<details class='rule'><summary><span class='rule-number'>%02d</span>%s</summary><p>%s</p></details>"
          % (n, title, body))
    a("</details>")
    diagnostics = list(broker["warnings"]) + list(meta["conflicts"])
    a("<details class='card reference'><summary>Sources &amp; diagnostics "
      "<span class='summary-note'>Evidence you can trace</span></summary>")
    a(table(["Source / check", "Detail"], [
        ["Data scope", esc(meta["note"])],
        ["Row integrity", esc(meta["integrity"])],
        ["Duplicate rows collapsed", str(meta["duplicates"])],
        ["Conflicting duplicate evidence", esc("; ".join(meta["conflicts"])) or "No conflicts detected"],
        ["Unrecognized run files", esc("; ".join("%s (%s)" % u for u in meta["unrecognized"])) or DASH],
        ["Non-CSV files", esc(", ".join(cov["other_files"][:6])) or DASH],
        ["Unlisted calendar dates", esc(", ".join(cov["stale_dates"])) or DASH],
        ["Cloud-state commit", esc(meta["git"]["commit"] or "Unavailable") + " &middot; " + esc(meta["git"]["age"])]]))
    if diagnostics:
        a("<ul class='diagnostics'>%s</ul>" % "".join("<li>%s</li>" % esc(d) for d in diagnostics))
    if ck["events"]:
        a(table(["ET", "Importance", "Event", "Source"],
                [[esc(e["t_et"].strftime("%H:%M")), esc(e["star"]), esc(e["label"]), esc(e["source"])]
                 for e in ck["events"]], title="Scheduled hazards",
                sub="Listed, not adjudicated. Blackout enforcement belongs to pam-gate, not this page."))
    a("</details><footer><span><b>PAM</b> &middot; Read-only by design. No broker calls. No execution controls.</span>"
      "<span>%s</span><p>Regenerate with <code>python3 scripts/ledger_stats.py</code> &middot; "
      "Python standard library &middot; no JavaScript. %s</p></footer></main></body></html>"
      % (esc(meta["built"]), meta["warn"]))
    return "".join(p)


def _pct_of_nav(bk):
    return (bk["book_cap"] / bk["nav"] * 100.0) if bk["nav"] else None


def _float_cell(x):
    if isinstance(x, str):
        x = x.replace(",", "").replace("&mdash;", "").strip()
        if not x:
            return None
        try:
            return float(x)
        except ValueError:
            return None
    return x if isinstance(x, (int, float)) else None


PLAYBOOK = """
<div id="playbook" class="reference">
<div class="section-heading"><div><p class="eyebrow">THE PAM PLAYBOOK</p><h2>Know the setup. Respect the boundaries.</h2></div>
<span class="tag muted">STRATEGY REFERENCE</span></div>
<p class="sub">H1 context and liquidity levels. M15 execution, stops, targets and flow. S&amp;P 500 equities only.
Source: STRATEGY.md §§6–8, 12–13 and CONTEST_PLAN.md D1–D9 / R1–R8. Reference content does not enable a trade.</p>
<div class="grid two setup-grid">
<details class="card setup"><summary><span class="setup-code">01</span><span>FS reversal<small>Trap at a liquidity point</small></span></summary>
<dl><dt>Context</dt><dd>An unbreached H1 swing high or low defines the liquidity point (LP).</dd>
<dt>Trigger</dt><dd>Price pierces the LP and returns to it with a strict Force Strike formation. A bullish rejection is the force-bottom case; bearish is the mirror.</dd>
<dt>Flow</dt><dd>No 50 SMA flow requirement for this reversal. Do not import the continuation gate.</dd>
<dt>Execution</dt><dd>M15 execution sign, sweet-spot entry and a valid stop. Target the appropriate opposing level or configured risk/reward objective.</dd></dl>
<p class="footnote">STRATEGY.md §12.2. An inside bar alone is not an execution sign.</p></details>
<details class="card setup"><summary><span class="setup-code">02</span><span>FS continuation<small>Shakeout into the prevailing trend</small></span></summary>
<dl><dt>Context</dt><dd>Higher highs / higher lows for a long, lower highs / lower lows for a short.</dd>
<dt>Trigger</dt><dd>A strict FS at or near a retracement to the 20 or 50 simple moving average.</dd>
<dt>Flow</dt><dd>Required on the traded M15 timeframe: above the 50 SMA for longs, below it for shorts.</dd>
<dt>Execution</dt><dd>Valid execution sign, sweet-spot entry, stop and target. A generic FS scan alone does not establish continuation.</dd></dl>
<p class="footnote">STRATEGY.md §§8, 12.3. Trend structure and aligned flow are separate requirements.</p></details>
<details class="card setup"><summary><span class="setup-code">03</span><span>UR1<small>Upside flush, bearish reversal</small></span></summary>
<dl><dt>Context</dt><dd>Sideways distribution; majority flush up through the upper LP.</dd>
<dt>Trigger</dt><dd>Bearish execution back at or below the LP, rather than a breakout continuation.</dd>
<dt>Objective</dt><dd>Point Y, the opposite lower extreme, is an inferred structural objective. Solve entry and stop against the required risk/reward.</dd>
<dt>Unresolved</dt><dd>The 50% majority-flush threshold is diagram-derived. The allowed number of bars after the flush is not recovered from the source.</dd></dl>
<p class="footnote">STRATEGY.md §13. Inferences are not confirmed printed rules.</p></details>
<details class="card setup"><summary><span class="setup-code">04</span><span>DR1<small>Downside flush, bullish reversal</small></span></summary>
<dl><dt>Context</dt><dd>Sideways accumulation; majority flush down through the lower LP.</dd>
<dt>Trigger</dt><dd>Bullish execution back at or above the LP, mirroring UR1.</dd>
<dt>Objective</dt><dd>Point Y, the opposite upper extreme, is an inferred structural objective, not permission to ignore risk/reward.</dd>
<dt>Unresolved</dt><dd>The inferred majority-flush midpoint and unrecovered post-flush bar window remain explicit uncertainties.</dd></dl>
<p class="footnote">STRATEGY.md §13. A sideways reversal is not a trend-following setup.</p></details>
</div>
<details class="card"><summary>Execution discipline <span class="summary-note">Policy, not a live gate verdict</span></summary>
<div class="grid two"><div><h3>The common execution contract</h3>
<ul><li>Strict FS: mother/baby structure, false break and return. The deck caps the formation at 5 bars and the execution cluster at 3; looser scans stay shadow-only.</li>
<li>Long sweet spot: 50% retracement of the execution bar through its high +1 tick; shorts mirror.</li>
<li>Stop choices: beyond the execution extreme, nearby swing, or 1 ATR. The source gives no universal precedence.</li>
<li>Size whole shares down; maximum sized risk $100 per bullet. PAM caps a ticker at $35,000 and retains $5,000 cash.</li>
<li>Respect configured total exposure. R7 requires at least 3 names once open notional exceeds $70,000.</li>
<li>Regular-session entries and flattening follow the calendar. ETFs and options remain disabled even though the contest permits them.</li></ul></div>
<div><h3>Before treating a trade as protected</h3><p class="callout">A stop level is not a stop order.</p>
<p>A logged stop price or a marketable sell limit does not prove a protective stop exists. Verify the broker order semantics and the independent stop monitor.</p>
<ul><li>Scheduler: starts evaluation and monitoring runs.</li><li>Trading agents: enforce gates, place allowed paper orders and record decisions.</li>
<li>Broker: owns acceptance, fills, positions and account records.</li><li>Dashboard: displays saved evidence; cannot certify agent liveness or submit an order.</li></ul>
<p class="sub">Daily and portfolio kill-switch thresholds remain unconfigured. This page does not choose them.</p></div></div>
</details></div>
"""


CONTEST_TERMS = [
    ("Markets &amp; trading hours", "US-listed stocks, ETFs and options; 04:00–20:00 ET. PAM remains narrower: S&amp;P 500 equities and its regular-session calendar. Broader contest permission is not strategy permission."),
    ("Capital, margin &amp; financing", "$100,000 initial virtual funds. Margin and shorting allowed. Long initial / maintenance margin: 50% / 40%; short: 60% / 50%. Annual financing 4.8%, short-selling interest 6.0%, charged daily after close. Charging base and day-count convention are not specified here."),
    ("Eligibility, quotas &amp; concentration", "Stocks below $1 are excluded, as are stocks/options of companies below $500 million capitalization. Maximum 200 executed orders/day, excluding cancellations and amendments; 100 simultaneous positions. Per-stock/ETF cap: 40%. <b>Unresolved:</b> formal wording uses total initial assets, explanatory wording uses current account value. Passive appreciation and option exercise may exceed the cap without automatic forced sale. Options are outside this cap; a single option contract's holdings plus pending opening orders may not exceed 1,000 contracts. No 60% cash rule; full deployment needs at least three simultaneous names, not three names ever traded."),
    ("Remaining liquidity &amp; liquidation", "Negative remaining liquidity may trigger forced liquidation. Cash balance alone does not establish remaining liquidity or margin headroom."),
    ("Option expiry", "In-the-money options autoexercise after close; insufficient funding can trigger liquidation. Out-of-the-money contracts expire worthless; expiry settlement uses the market close. Reference only: PAM options trading remains disabled."),
    ("Corporate actions", "Dividends, splits, reverse splits and ticker changes are reflected by the simulator. A delisted security becomes untradeable; a virtual credit based on the last close is applied on the second business day."),
    ("Order matching", "Matching requires actual trade-by-trade volume; touching a price is not enough. Partial fills can occur when market volume multiplied by 20 is below the order quantity. Do not substitute a chart touch for a confirmed fill."),
    ("Simulated fees", "Stocks: $0 commission, $0.99 platform fee/order, sell activity fee $0.000166/share capped at $8.30/trade. Options: premium above $0.10 costs $0.65/contract commission, otherwise $0.15; minimum $1.99/order. Options platform $0.30/contract, activity $0.00279/contract and regulatory $0.015/contract. Logged strategy contributions are not assumed to include these costs."),
    ("Ranking &amp; valuation", "Final ranking uses regular-market closing prices plus final-day exercises. Final-day after-hours trades are excluded. Weekly-return valuation occurs Friday at 22:00 ET. A saved dashboard value is not an official ranking."),
    ("No resets or revival", "<b>The use of any Reset Card, revival feature, or equivalent mechanism to restore virtual funds is strictly prohibited during the competition.</b> Use, attempts or circumvention can disqualify a participant."),
    ("Fair play &amp; record authority", "No cheating, manipulation, unauthorized activity or exploitation of system vulnerabilities. Simulator records and results prevail when they differ from actual market data. This read-only reference is not a certification of compliance."),
]


CSS = """
:root{color-scheme:dark;--bg:#0c1218;--card:#141d26;--border:#29343e;--text:#e8edf1;--muted:#a3afb9;--teal:#6addbd;--amber:#ecc17b;--red:#f29494}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:24px}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
a{color:inherit;text-decoration:none}a:hover{color:var(--teal)}
.shell{max-width:1480px;margin:auto;padding:0 48px 30px}
h1,h2,h3,p{margin:0}h1{font-size:38px;line-height:1.2;letter-spacing:-1.4px;font-weight:650;margin:9px 0 12px}
h2{font-size:19px;line-height:1.35;font-weight:600;letter-spacing:-.35px;margin:3px 0 10px}h3{font-size:15px;margin:12px 0}
p+p{margin-top:8px}.eyebrow{font-size:10px;font-weight:650;letter-spacing:1.6px;color:var(--muted)}
.sub,.footnote{color:var(--muted);font-size:12px;line-height:1.6}.footnote{margin-top:15px;padding-top:13px;border-top:1px solid var(--border)}
.topbar{min-height:92px;border-bottom:1px solid var(--border);display:flex;align-items:center;justify-content:space-between;gap:24px}
.brand{display:flex;align-items:center;gap:13px}.brand-mark{display:grid;place-items:center;width:38px;height:38px;border:1px solid #457d70;border-radius:10px;background:#173a31;color:var(--teal);font-size:25px;font-weight:700}
.brand b{font-size:17px;letter-spacing:-.4px;font-weight:600}.brand-divider{color:#52636e;margin:0 13px;font-weight:400}.brand p{color:var(--muted);font-size:9px;letter-spacing:1.8px;margin-top:2px}
nav{display:flex;gap:26px;align-items:center;font-size:12px;color:var(--muted)}
.hero{display:flex;align-items:center;justify-content:space-between;gap:24px;padding:37px 0 27px}.lead{font-size:13px;color:var(--muted)}.accent{color:var(--teal)}
.session-stamp{display:flex;flex-direction:column;text-align:right;flex-shrink:0}.session-stamp strong{font-size:21px;font-variant-numeric:tabular-nums;font-weight:500;letter-spacing:.5px;margin:5px 0}
.notice{display:flex;align-items:center;gap:13px;background:#172119;border:1px solid #354534;border-radius:9px;padding:13px 17px;color:#d4e2d0;margin-bottom:24px}
.notice-dot{width:7px;height:7px;border-radius:50%;background:#b2c9a5;flex-shrink:0}.notice b{font-size:12px;font-weight:600}.notice span:not(.notice-dot){display:block;color:#b3bfb0;font-size:11px;margin-top:2px}
.fixture{background:#332b1c;border-color:#796039;color:var(--amber)}.fixture span:not(.notice-dot){color:#e0c9a2}
.workspace>input[type=radio]{position:absolute;opacity:0;width:1px;height:1px;pointer-events:none}
.tab{display:inline-block;font-size:13px;font-weight:600;cursor:pointer;padding:11px 17px;margin:0 5px 24px 0;border:1px solid var(--border);border-radius:8px;color:var(--muted)}
.tab span{font-weight:400;font-size:11px;margin-left:12px;color:var(--muted)}
#t-console:checked+label,#t-report:checked+label{background:#19322c;color:var(--teal);border-color:#38695b}
#t-console:focus-visible+label,#t-report:focus-visible+label,:focus-visible{outline:2px solid var(--teal);outline-offset:4px}
.view{display:none}#t-console:checked~#s-console,#t-report:checked~#s-report{display:block}
.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin-bottom:22px}
.metric{position:relative;min-width:0;background:var(--card);border:1px solid var(--border);border-radius:11px;padding:20px 22px}
.metric strong{display:block;font-size:30px;font-weight:550;letter-spacing:-1px;line-height:1.25;font-variant-numeric:tabular-nums;margin:16px 0 12px}.metric .sub{font-size:10px}.metric-denom{font-size:19px;letter-spacing:0;font-weight:400;color:var(--muted)}
.metric.featured{background:linear-gradient(115deg,#1b302c,var(--card));border-color:#355b4f}.metric.featured:before{content:"";position:absolute;top:22px;right:19px;width:5px;height:5px;background:var(--teal);border-radius:50%}.positive strong{color:var(--teal)}
.grid{display:grid;gap:20px}.grid.two{grid-template-columns:repeat(2,minmax(0,1fr))}.report-grid{grid-template-columns:minmax(0,1.6fr) minmax(0,1fr)}
.card{min-width:0;background:var(--card);border:1px solid var(--border);border-radius:11px;padding:23px;margin-bottom:20px}
.card-heading,.section-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;margin-bottom:5px}.card-heading>.tag{flex-shrink:0}
.mini-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;padding:16px 0 2px}.mini-stats strong{display:block;font-size:26px;font-weight:500;font-variant-numeric:tabular-nums}.mini-stats span{font-size:10px;color:var(--muted)}
.table-scroll{overflow:auto;max-width:100%;margin-top:12px;scrollbar-width:thin;scrollbar-color:#44545f transparent}
table{border-collapse:collapse;width:100%;font-size:12px}th,td{text-align:left;padding:11px 12px;border-bottom:1px solid #253039;vertical-align:top}th{color:var(--muted);font-weight:500;font-size:9px;text-transform:uppercase;letter-spacing:1px;white-space:nowrap;background:#17212a}
td{font-variant-numeric:tabular-nums}tbody tr:last-child td{border-bottom:0}tbody tr:hover{background:rgba(255,255,255,.025)}.compact td:first-child{color:var(--muted)}.compact td:last-child{text-align:right}.compact th:last-child{text-align:right}.compact td{padding:10px 0}.compact th{padding:8px 0;background:transparent}
code{font:11px/1.5 ui-monospace,SFMono-Regular,Consolas,monospace;color:#b6c6d1;background:#202b34;padding:2px 5px;border-radius:4px;overflow-wrap:anywhere}.source{margin-top:12px;overflow-wrap:anywhere}
.tag{display:inline-block;padding:3px 8px;border-radius:5px;font-size:9px;line-height:1.5;font-weight:500;border:1px solid var(--border);letter-spacing:.2px;white-space:normal}.ok{color:var(--teal);border-color:#355c4e;background:#172f27}.warn{color:var(--amber);border-color:#5c4e34;background:#2e281e}.bad{color:var(--red);border-color:#654040;background:#312123}.muted{color:var(--muted)}
.empty{padding:22px;border:1px dashed #38444c;border-radius:8px;color:var(--muted);font-size:12px;margin-top:14px}.chart{width:100%;height:auto;display:block;margin:22px 0 8px}.chart .line{fill:none;stroke:var(--teal);stroke-width:2.5}.chart .area{fill:rgba(106,221,189,.09);stroke:none}.chart .base{stroke:#71838d;stroke-dasharray:3 5;stroke-width:1}.chart .gridline{stroke:#29343e;stroke-width:1}.chart .bar,.chart .bar.pos{fill:#63bda6}.chart .bar.neg{fill:var(--red)}.chart .cap{stroke:var(--amber);stroke-width:1.5;stroke-dasharray:4 3}.chart .lab{fill:var(--text);font-size:11px}.chart .val,.chart .ax{fill:var(--muted);font-size:11px}.chart .caplab{fill:var(--amber);font-size:11px}.chart .line2{fill:none;stroke:var(--amber);stroke-width:2;stroke-dasharray:6 4}.chart .line3{stroke:#8b98a3;stroke-width:1.5;stroke-dasharray:2 4}.legend{display:flex;gap:18px;flex-wrap:wrap;font-size:11px;color:var(--muted);margin:2px 0 4px}.legend i{width:18px;border-top:2.5px solid;display:inline-block;margin-right:6px;vertical-align:middle}.legend .k-pam{border-color:var(--teal)}.legend .k-spy{border-color:var(--amber);border-top-style:dashed}.legend .k-cash{border-color:#8b98a3;border-top-style:dotted}
.reference{scroll-margin-top:24px}.section-heading{margin-top:40px}.reference>.sub{max-width:950px;margin:4px 0 20px}
summary{cursor:pointer;font-size:15px;font-weight:550;list-style:none;display:flex;align-items:center;gap:12px}summary::-webkit-details-marker{display:none}summary:after{content:"+";font-size:20px;font-weight:400;color:var(--muted);margin-left:auto}details[open]>summary:after{content:"−"}details[open]>summary{margin-bottom:17px}.summary-note{font-size:11px;font-weight:400;color:var(--muted)}.setup-code{font:14px ui-monospace,SFMono-Regular,monospace;color:var(--teal);padding-right:6px}.setup summary{font-size:16px}.setup summary small{display:block;color:var(--muted);font-size:11px;font-weight:400;margin-top:3px}.setup-grid{gap:0 20px}.setup{align-self:start}
dl{display:grid;grid-template-columns:80px 1fr;gap:12px;font-size:12px;margin:0}dt{color:var(--teal)}dd{margin:0;color:#c2cbd2}
li{margin:8px 0;font-size:12px;color:#c2cbd2}ul{padding-left:19px;margin:10px 0}.callout{color:var(--amber);font-size:17px;font-weight:500;margin:14px 0}.rule{padding:14px 0;border-top:1px solid var(--border)}.rule:last-child{padding-bottom:0}.rule summary{font-size:13px}.rule-number{font:11px ui-monospace,SFMono-Regular,monospace;color:var(--teal);min-width:24px}.rule p{font-size:12px;color:#c2cbd2;max-width:1000px;padding-left:36px}.diagnostics{overflow-wrap:anywhere}
footer{border-top:1px solid var(--border);margin-top:32px;padding-top:20px;font-size:10px;color:var(--muted);display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}footer b{color:var(--text);letter-spacing:1px}footer p{width:100%;margin-top:4px}.skip{position:absolute;left:16px;top:-80px;background:var(--card);padding:10px;z-index:2}.skip:focus{top:10px}
@media(max-width:1100px){.shell{padding:0 28px 24px}.metric{padding:18px}.metric strong{font-size:26px}.metric .eyebrow{font-size:9px;letter-spacing:1px}.card{padding:20px}.hero{gap:18px}h1{font-size:34px}}
@media(max-width:820px){.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.grid.two,.report-grid{grid-template-columns:minmax(0,1fr)}.hero{align-items:flex-start}.session-stamp .sub{max-width:160px}.card-heading{flex-wrap:wrap}.topbar{gap:16px}.topbar nav{gap:14px}.tag{font-size:9px}.summary-note{display:block}.section-heading{flex-wrap:wrap}.setup-grid{gap:0}}
@media(max-width:560px){.shell{padding:0 16px 22px}.topbar{min-height:104px;align-items:flex-start;justify-content:center;flex-direction:column;gap:12px;padding:15px 0}.brand-mark{width:32px;height:32px;font-size:22px}.brand b{font-size:15px}.brand p{font-size:8px}.topbar nav{width:100%;justify-content:space-between}.hero{padding:26px 0 20px;display:block}h1{font-size:31px;letter-spacing:-1px}.hero .eyebrow{font-size:9px}.lead{font-size:12px}.session-stamp{margin-top:19px;flex-direction:row;flex-wrap:wrap;align-items:center;gap:6px 12px;text-align:left}.session-stamp strong{font-size:16px;margin:0}.session-stamp .sub{max-width:none;width:100%;font-size:10px}.session-stamp .eyebrow{font-size:8px}.notice{padding:12px;align-items:flex-start}.notice-dot{margin-top:6px}.notice span:not(.notice-dot){font-size:10px}.tab{font-size:12px;padding:10px 16px;margin-bottom:18px}.tab span{display:none}.metrics{gap:10px;margin-bottom:16px}.metric{padding:15px 12px}.metric strong{font-size:23px;margin:14px 0 10px}.metric .eyebrow{font-size:8px;letter-spacing:.7px;min-height:25px}.metric .sub{font-size:9px}.metric.featured:before{right:10px;top:14px;width:4px;height:4px}.metric-denom{font-size:15px}.card{padding:17px;margin-bottom:16px}.grid{gap:0}.card h2{font-size:18px}.card-heading>.tag{margin-bottom:4px}.summary-note{display:none}summary{font-size:14px}.section-heading{margin-top:28px}th,td{padding:9px 10px}.compact{font-size:11px}.compact td:last-child{max-width:150px}.rule p{padding-left:0}.rule summary{font-size:12px}dl{grid-template-columns:64px 1fr;gap:10px}.table-scroll{margin-top:10px}footer{font-size:9px}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
@media print{:root{color-scheme:light;--bg:#fff;--card:#fff;--text:#111;--muted:#555;--border:#ccc;--teal:#17634e;--amber:#704c13;--red:#a22323}body{font-size:11px}.shell{padding:0}.workspace>input,.tab,nav,.skip{display:none}.view{display:block!important}.hero{padding:15px 0}.notice,.metric.featured{background:#fff}.notice,.notice span:not(.notice-dot){color:#333}.grid.two,.report-grid{grid-template-columns:1fr 1fr}.metrics{grid-template-columns:repeat(4,1fr)}.card{break-inside:avoid;padding:12px}th,code{background:#eee;color:#222}.table-scroll{overflow:visible}.chart .lab,.chart .val{fill:#111}details::details-content{content-visibility:visible;height:auto}summary:after{display:none}.footnote{font-size:10px}.setup dd,.rule p,li{color:#333}footer{margin-top:10px}}
"""


# ---------------------------------------------------------------------------------------------
# model
# ---------------------------------------------------------------------------------------------

def build_model(args):
    fixture = bool(getattr(args, "fixture", False))
    root = (args.fixture_root or os.path.join(REPO, "evaluation", "ledger_fixture")) if fixture else args.root
    params = sizing.load_params(os.path.join(args.inputs, "pam_params.csv"))
    cal, blackouts, cal_note, bl_note = read_calendar(args.inputs)

    log_path = os.path.join(root, "logs", "DECISION_LOG.csv")
    runs_root = os.path.join(root, "runs")

    log_rows, problems = read_log(log_path)
    shard_rows, shard_probs, unrecognized, per_date, _ = read_shards(runs_root)
    problems += shard_probs
    now_utc = parse_ts(args.now_utc) or dt.datetime.now(dt.timezone.utc)
    today_et = et_date_of(now_utc)
    dates = {et_date_of(t) for r in log_rows + shard_rows
             if (t := parse_ts(r.get("ts"))) is not None and t <= now_utc}
    dates.update(d for d in per_date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)
                 and parse_ts(d) is not None and d <= today_et)
    session = args.session or (max(dates) if dates else today_et)

    def in_scope(r):
        t = parse_ts(r.get("ts"))
        return t is not None and t <= now_utc and et_date_of(t) <= session

    invalid_times = sum(parse_ts(r.get("ts")) is None for r in log_rows + shard_rows)
    if invalid_times:
        problems.append("%d decision rows have unavailable event times; excluded from scope" % invalid_times)
    log_rows = [r for r in log_rows if in_scope(r)]
    shard_rows = [r for r in shard_rows if in_scope(r)]
    conflicts = []
    rows, dupes = dedupe(log_rows, shard_rows, conflicts)
    broker = read_broker(runs_root, session, now_utc)
    book = build_book(rows, params, args.nav, args.open_name, session=session)
    if args.as_of:
        for field in ("nav_source", "open_source"):
            if book[field] == "manual":
                book[field] = "manual@%s" % args.as_of
    equity_basis = num(params, "initial_funding")
    if equity_basis is None:
        equity_basis = 0.0
        problems.insert(0, "configured initial_funding unavailable; strategy equity uses a zero baseline")
    closed = [r for r in rows if is_closed(r)]
    curve = equity_curve(closed, equity_basis)
    mix, reasons = reject_mix(rows)
    st_closed = stats(closed, params)
    capacity_cost = None
    if st_closed["exp_r"] is not None:
        capacity_cost = round(mix.get("infrastructure", 0) * st_closed["exp_r"], 3)

    scheds = read_schedules(args.schedules)
    cov = coverage(runs_root, cal, scheds, session, per_date, len(log_rows), len(rows))
    clk = clock(now_utc, cal, blackouts, params, session)
    fires = expected_fires(scheds, session, cal)
    nxt = next((f for f in fires if f["fire_utc"] > now_utc), None)
    next_fire = ("%s fires %s ET / %s SGT (%s)" % (nxt["schedule"], nxt["hhmm_et"],
                 nxt["hhmm_sgt"], clk["date"])) if nxt else "none left in this session's mask"

    eval_dir = getattr(args, "eval_inputs", None) or os.path.join(REPO, "evaluation", "inputs")
    quotes = read_quotes(eval_dir)
    protocol = read_protocol(os.path.join(REPO, "evaluation", "protocol.json"))
    fm = friction_model(params, protocol)
    net_curve = net_pnl_curve(closed, fm)
    friction_total = round(sum(modeled_friction(r, fm) for r in closed), 2)
    spy_capital = num(params, "contest_initial_capital") or 100000.0
    win0 = cohort_start(protocol)
    anchor_basis = "protocol window.cohort_first_session_et" if win0 else ""
    if win0 is None and net_curve:
        d0 = net_curve[0][0].astimezone(ET)
        win0 = dt.datetime(d0.year, d0.month, d0.day, tzinfo=ET)
        anchor_basis = "first observed trade (no frozen cohort window)"
    spy_pts, spy_anchor = spy_shadow_curve(quotes["daily"] if quotes else [], spy_capital, win0,
                                           require_prior=bool(cohort_start(protocol)))
    # Whether the anchor can still move is a question about THAT date, so ask the calendar for it
    # and fall back to the params default exactly as clock() does for the session at hand.
    anchor_day = spy_anchor[0].astimezone(ET).date().isoformat() if spy_anchor[0] else None
    anchor_close_out = ((cal.get(anchor_day) or {}).get("close_out_et")
                        or (params or {}).get("close_out_et"))
    anchor_provisional = anchor_is_provisional(spy_anchor[0], now_utc, anchor_close_out,
                                               capture_session_state(eval_dir, anchor_day))
    race = {"eval_dir": eval_dir, "quotes": quotes, "fm": fm, "net_curve": net_curve,
            "friction_total": friction_total, "net_last": net_curve[-1][1] if net_curve else 0.0,
            "capital": spy_capital, "spy_pts": spy_pts,
            "spy_anchor_time": spy_anchor[0], "spy_anchor_close": spy_anchor[1],
            "anchor_basis": anchor_basis, "anchor_provisional": anchor_provisional,
            "window_start": win0}

    mismatches = sum(1 for r in closed if contrib(r)[1])
    integrity = "%d rows in scope, %d deduped against the folded log, %d data warnings, " \
                "%d unrecognized, %d pf_contrib mismatches" % (
                    len(rows), dupes, len(problems), len(unrecognized), mismatches)
    if cal_note:
        problems.append("closed_dates.csv: %s -- the clock and the flatten deadline are unknown"
                        % cal_note)
    if bl_note:
        problems.append("event_blackout.csv: %s" % bl_note)
    if problems:
        integrity += " :: " + " | ".join(problems[:3])
    integrity += ", %d conflicting duplicates" % len(conflicts)
    note = ("Saved snapshots, not live; unknown values remain unavailable. Snapshot times are "
            "filename-derived ET evidence, not verified capture times. Book figures are reconstructed "
            "or field-specific manual overrides; neither logs nor snapshots establish complete "
            "positions, order history, daily order allowance or remaining liquidity.")
    if not rows:
        note += " No decision rows in the selected session/build scope."

    def fmt_row(r):
        cls = reject_class_of(r)
        return [esc(parse_ts(r["ts"]).astimezone(ET).strftime("%m-%d %H:%M")
                    if parse_ts(r["ts"]) else ""),
                esc(r["ticker"]), esct(r["setup_class"]), esct(r["book"]),
                snum(num(r, "entry")), snum(num(r, "stop")), snum(num(r, "size"), 0),
                money(num(r, "notional")), money(num(r, "risk_realized")),
                snum(num(r, "R_realized"), 2),
                tag(cls, {"none": "ok", "strategy": "", "infrastructure": "warn",
                          "broker": "bad", "unclassified": "bad"}[cls]),
                esct(r["rule_ref"])]

    def full_row(r):
        base = fmt_row(r)
        return [base[0], base[1], base[2], base[3], base[4], base[5],
                snum(num(r, "target")), snum(num(r, "RR"), 2), base[6], base[7], base[8],
                esct(r["exit_price"]), esct(r["exit_reason"]), base[9],
                money(contrib(r)[0]), base[10], base[11], esct(r["reason_if_rejected"])]

    by_class_rows = []
    for g in group_stats(closed, params, ["setup_class", "book"]):
        by_class_rows.append([esc(g["setup_class"]), esc(g["book"]), str(g["n"]),
                              snum(g["pf"], 3) if g["pf"] is not None else DASH, pct(g["win"]),
                              snum(g["exp_r"], 3) if g["exp_r"] is not None else DASH,
                              money(g["sum_usd"]), snum(g["worst_r"], 2)])

    reason_bars = []
    cls_of = {"strategy": "", "infrastructure": "warn", "broker": "bad", "unclassified": "bad"}
    reasons_bars_src = []
    for r in rows:
        c = reject_class_of(r)
        if c == "none":
            continue
        label = (r.get("rule_ref") or "?").strip()
        reasons_bars_src.append((label, c))
    tally = {}
    for label, c in reasons_bars_src:
        tally[(label, c)] = tally.get((label, c), 0) + 1
    for (label, c), n in sorted(tally.items(), key=lambda kv: (-kv[1], kv[0])):
        reason_bars.append((("%s [%s]" % (label, c[:4])), n, cls_of[c]))

    evidence_times = [(parse_ts(r["ts"]), "decision row event time") for r in rows]
    if broker["available"]:
        evidence_times.append((broker_timestamp(os.path.join(root, broker["source"])),
                               "saved broker snapshot filename (ET)"))
    latest = max(evidence_times, key=lambda item: item[0]) if evidence_times else None
    data_as_of = latest[0].astimezone(ET).strftime("%Y-%m-%d %H:%M") if latest else "unavailable"
    data_as_of_source = latest[1] if latest else "unavailable"

    universe_n = 0
    upath = os.path.join(REPO, "cloud", "universe", "sp500_moomoo.csv")
    if os.path.exists(upath):
        with open(upath, encoding="utf-8") as fh:
            universe_n = max(0, sum(1 for _ in fh) - 1)

    model = {
        "meta": {"session": session, "universe_n": universe_n, "data_as_of": data_as_of,
                 "data_as_of_source": data_as_of_source, "fixture": fixture,
                 "duplicates": dupes, "conflicts": conflicts,
                 "git": git_meta(REPO, args.no_git), "note": note, "n_rows": len(rows),
                 "next_fire": next_fire, "integrity": integrity, "unrecognized": unrecognized,
                 "built": "generated %s" % now_utc.strftime("%Y-%m-%d %H:%M:%SZ")},
        "clock": clk, "coverage": cov, "book": book, "broker": broker,
        "stats": {"closed": st_closed, "mix": mix, "by_class": by_class_rows,
                  "reasons": [[esc(k), str(v), tag(c, cls_of.get(c, ""))]
                              for (k, c), v in sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))],
                  "reasons_raw": reasons, "reason_bars": reason_bars,
                  "capacity_cost_r": capacity_cost},
        "equity": curve, "equity_basis": equity_basis, "race": race,
        "dd": max_drawdown(curve, params, initial_capital=equity_basis),
        "recent_rows": [fmt_row(r) for r in sorted(
            [r for r in rows if et_date_of(parse_ts(r["ts"])) == session],
            key=sort_key, reverse=True)[:25]],
        "all_rows": [full_row(r) for r in sorted(rows, key=sort_key, reverse=True)[:400]],
        "params": params, "rows": rows,
    }
    model["meta"]["warn"] = _warn(model, args)
    return model


def _warn(m, args):
    bits = []
    state = m["coverage"]["state"]
    if state == "FIRED, NO SHARD":
        bits.append("<b>The pipeline is alive but nothing is writing §4 decision CSVs.</b> Read "
                    "the run's own .md/.json output as evidence of life, and treat every number "
                    "here as contract-only until shards land.")
    elif state in ("MISSING FIRES", "PARTIAL FIRES"):
        bits.append("<b>Missing fires on a trading session</b>: pull and re-render before trusting "
                    "any zero below.")
    if m["stats"]["mix"].get("unclassified"):
        bits.append("%d reject rows the classifier could not place &mdash; teach "
                    "<code>INFRA_TOKENS</code>/<code>BROKER_TOKENS</code> in scripts/ledger_stats.py "
                    "rather than trusting the mix." % m["stats"]["mix"]["unclassified"])
    if m["stats"]["closed"]["n"] < INCONCLUSIVE_N:
        bits.append("Only %d closed bullets: PF/expectancy are indicative, not the &sect;2.6 "
                    "kill-switch reading." % m["stats"]["closed"]["n"])
    bits.append("Inputs: <code>DECISION_LOG.csv</code> + <code>runs/**</code> + "
                "<code>pam_params.csv</code> + <code>closed_dates.csv</code> + "
                "<code>event_blackout.csv</code> + <code>cloud/schedules/*.json</code>")
    return " &nbsp; ".join(bits)


# ---------------------------------------------------------------------------------------------
# fixture
# ---------------------------------------------------------------------------------------------

FIXTURE_SESSION = "2026-11-20"


def make_row(**kw):
    row = {c: "" for c in COLUMNS}
    row.update({k: (("%.*f" % (2, v)) if isinstance(v, float) else str(v)) for k, v in kw.items()})
    return row


def write_csv(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in COLUMNS})


def make_fixture(dest):
    """One deterministic fictional session that exercises every panel branch, including the
    failure branches: two deleted fires, one non-shard CSV, one open bullet, one degraded bullet,
    one broker reject, and rows that land inside a real blackout."""
    rng = random.Random(20261119)
    cal, _, _, _ = read_calendar(os.path.join(REPO, "cloud", "state", "inputs"))
    scheds = read_schedules(os.path.join(REPO, "cloud", "schedules"))
    fires = expected_fires(scheds, FIXTURE_SESSION, cal)
    tick_fires = [f for f in fires if _is_tick_schedule(f["schedule"])]
    if len(tick_fires) < 8:
        raise SystemExit("fixture refuses to build: only %d expected tick fires resolved for %s "
                         "(check cloud/schedules/)" % (len(tick_fires), FIXTURE_SESSION))

    def bar(i):
        f = tick_fires[min(i, len(tick_fires) - 1)]
        return f["fire_utc"]

    rows = []
    def add(i, **kw):
        r = make_row(ts=bar(i).strftime("%Y-%m-%dT%H:%M:%SZ"), tf="M15", **kw)
        rows.append(r)
        return r

    # 5 winners: +2R, +1.5R, +1R, +2R, +1R
    winners = [("AAPL", "FS-continuation", "strict", 245.10, 244.40, 246.50, 2.0),
               ("NVDA", "UR1", "strict", 180.20, 179.50, 181.60, 1.5),
               ("XOM", "DR1", "loose", 118.40, 117.90, 119.40, 1.0),
               ("JNJ", "FS-reversal", "strict", 152.30, 151.70, 153.50, 2.0),
               ("COST", "FS-continuation", "loose", 890.00, 888.20, 893.60, 1.0)]
    for i, (t, cls, book, entry, stop, target, R) in enumerate(winners):
        dist = round(abs(entry - stop), 2)
        size = int(math.floor(100.0 / dist))
        add(i, ticker=t, setup_class=cls, book=book, signal_bar=bar(i).strftime("%Y%m%d%H%M"),
            entry=entry, stop=stop, target=target, RR=round(abs(target - entry) / dist, 2),
            size=size, notional=round(size * entry, 2), risk_intended=100,
            risk_realized=round(size * dist, 2), gate_results="R1:pass|R3:pass|R6:pass",
            order_id=str(3300000 + i), fill_price=entry, exit_price=target, exit_reason="target",
            R_realized=R, pf_contrib=round(R * size * dist, 2), rule_ref="R1")

    # 4 stop-outs: -1R each
    for i, (t, cls, book, entry, stop) in enumerate([
            ("AMD", "FS-reversal", "strict", 122.50, 121.90),
            ("IBM", "DR1", "loose", 232.10, 231.50),
            ("KO", "UR1", "strict", 63.20, 62.80),
            ("TGT", "FS-continuation", "strict", 139.40, 138.70)], start=len(winners)):
        dist = round(abs(entry - stop), 2)
        size = int(math.floor(100.0 / dist))
        rr = round(-(size * dist) / 100.0, 3)
        add(i, ticker=t, setup_class=cls, book=book, signal_bar=bar(i).strftime("%Y%m%d%H%M"),
            entry=entry, stop=stop, target=round(entry + 2 * dist, 2), RR=2.0, size=size,
            notional=round(size * entry, 2), risk_intended=100, risk_realized=round(size * dist, 2),
            gate_results="R1:pass|R6:pass", order_id=str(3300010 + i), fill_price=entry,
            exit_price=stop, exit_reason="stop", R_realized=rr, pf_contrib=round(rr * size * dist, 2),
            rule_ref="R1")

    # degraded bullets (R2 clamp at the per-name cap), half the intended risk
    for i, (t, cls) in enumerate([("MSFT", "FS-continuation"), ("META", "UR1")], start=9):
        dist = 0.10
        size = 35000 // 420 if t == "MSFT" else 500
        add(i, ticker=t, setup_class=cls, book="strict", signal_bar=bar(i).strftime("%Y%m%d%H%M"),
            entry=420.0 if t == "MSFT" else 560.0, stop=(420.0 - dist) if t == "MSFT" else (560.0 - dist),
            target=420.30 if t == "MSFT" else 560.30, RR=3.0, size=size,
            notional=round(size * (420.0 if t == "MSFT" else 560.0), 2), risk_intended=100,
            risk_realized=round(size * dist, 2),
            gate_results="R1:pass|R2:degraded_bullet|R6:pass", order_id=str(3300020 + i),
            fill_price=420.0 if t == "MSFT" else 560.0, exit_price=420.05, exit_reason="flush",
            R_realized=-0.5, pf_contrib=round(-0.5 * size * dist, 2), rule_ref="R2")

    # 1 winner that is STILL OPEN at the flatten deadline
    add(11, ticker="WMT", setup_class="FS-reversal", book="strict",
        signal_bar=bar(11).strftime("%Y%m%d%H%M"), entry=92.40, stop=91.95, target=93.30, RR=2.0,
        size=222, notional=round(222 * 92.40, 2), risk_intended=100, risk_realized=99.9,
        gate_results="R1:pass|R6:pass|R8:pass", order_id="3300030", fill_price=92.40,
        R_realized="", pf_contrib="", rule_ref="R1")

    # 3 strategy rejects
    add(12, ticker="BIG", setup_class="UR1", book="strict", signal_bar=bar(12).strftime("%Y%m%d%H%M"),
        entry=40000.0, stop=39999.0, size=0, risk_intended=100,
        reason_if_rejected="R4 sized quantity 0 is under the 1-share minimum", rule_ref="R4")
    add(13, ticker="NVDA", setup_class="DR1", book="loose", signal_bar=bar(13).strftime("%Y%m%d%H%M"),
        entry=180.5, stop=180.5, reason_if_rejected="R1 stop equals entry, no risk distance",
        rule_ref="R1")
    add(14, ticker="AAPL", setup_class="FS-continuation", book="strict",
        signal_bar=bar(14).strftime("%Y%m%d%H%M"), entry=245.2, stop=244.6,
        reason_if_rejected="R6 AAPL already holds the full per-name cap", rule_ref="R6")

    # 2 infrastructure rejects (N7): displacement and the order ceiling
    add(15, ticker="INTC", setup_class="FS-reversal", book="strict",
        signal_bar=bar(15).strftime("%Y%m%d%H%M"), entry=31.2, stop=30.9,
        reason_if_rejected="reject: no_capacity - slot ceiling spent, held 3 bars then dropped",
        rule_ref="R3 concurrency")
    add(16, ticker="MU", setup_class="UR1", book="loose", signal_bar=bar(16).strftime("%Y%m%d%H%M"),
        entry=102.4, stop=101.9, reason_if_rejected="order_ceiling: 200 executed orders/day",
        rule_ref="order_ceiling")

    # 1 broker reject (N57) - quotes fine, order rejected
    add(17, ticker="PLD", setup_class="FS-reversal", book="strict",
        signal_bar=bar(17).strftime("%Y%m%d%H%M"), entry=108.2, stop=107.6,
        reason_if_rejected="sim_trade_input_order ret_code -5 backend business error (REIT "
                           "untradeable on 5830214)", rule_ref="R1")

    # 4 blackout-window rows, refused by the gate rather than by the strategy
    for i in range(4):
        add(18 + i, ticker=["SPG", "O", "V", "MA"][i], setup_class="DR1", book="loose",
            signal_bar=bar(18 + i).strftime("%Y%m%d%H%M"), entry=140.0 + i, stop=139.5 + i,
            reason_if_rejected="blackout window on the 14:00 ET hazard", rule_ref="blackout")

    # 1 row past the entry cutoff on the half-day (uses the real calendar semantics, our own rule_ref)
    add(22, ticker="PFE", setup_class="FS-continuation", book="strict",
        signal_bar=bar(min(22, len(tick_fires) - 1)).strftime("%Y%m%d%H%M"), entry=26.4, stop=26.1,
        reason_if_rejected="entries_stop_et passed (half-day session)", rule_ref="entry_window")

    rng.shuffle(rows)
    log_rows = rows[:14]
    write_csv(os.path.join(dest, "logs", "DECISION_LOG.csv"), log_rows)

    runs = os.path.join(dest, "runs", FIXTURE_SESSION)
    os.makedirs(runs, exist_ok=True)
    labels = [f["hhmm_et"] for f in tick_fires]
    # two fires deliberately removed => the missing-fire detector has something to find
    gone = {"1115", "1415"}
    written = 0
    for idx, lab in enumerate(labels):
        if lab in gone:
            continue
        chunk = [r for r in rows[14:] if r["ts"].startswith(bar(idx).strftime("%Y-%m-%dT%H:%M"))]
        write_csv(os.path.join(runs, "%s_decisions.csv" % lab), chunk[:2])
        written += 1
    # one fire that ran and found nothing, and one file that is not a decision shard
    write_csv(os.path.join(runs, "%s_decisions.csv" % labels[-1]), [])
    with open(os.path.join(runs, "%s_notes.csv" % labels[0]), "w", encoding="utf-8") as fh:
        fh.write("note,who\n%s,%s\n" % ("hand-annotated, not a shard", "florence"))
    with open(os.path.join(dest, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("# fixture\n\nSynthetic, seeded `random.Random(20261119)`, generated by\n"
                 "`python3 scripts/ledger_stats.py --make-fixture`. Never under `cloud/state/`: the\n"
                 "ownership table there says `runs/` belongs to the Template that ran, and fake\n"
                 "rows would poison pam-report's fold. %d rows, %d fire files (%d expected, 2\n"
                 "deleted on purpose), %s.\n" % (len(rows), written, len(labels), FIXTURE_SESSION))
    return len(rows), written, len(labels)


# ---------------------------------------------------------------------------------------------
# selftest
# ---------------------------------------------------------------------------------------------

def _row(**kw):
    return normalize_row(make_row(**kw))


def selftest(params):
    checks = []

    def case(name, got, want):
        checks.append((name, got == want, got, want))

    # 1. hand-checkable money: pf_contrib +200,-100,+100,-50 at $100 risk each
    mini = [_row(ticker="A", setup_class="UR1", book="strict", ts="2026-11-20T14:30:00Z",
                 exit_price="1", R_realized=2.0, risk_realized=100.0, pf_contrib=200.0,
                 order_id="1", size=10, entry=10.0, stop=9.9),
            _row(ticker="B", setup_class="DR1", book="strict", ts="2026-11-20T15:30:00Z",
                 exit_price="1", R_realized=-1.0, risk_realized=100.0, pf_contrib=-100.0,
                 order_id="2", size=10, entry=10.0, stop=9.9),
            _row(ticker="C", setup_class="UR1", book="loose", ts="2026-11-20T16:30:00Z",
                 exit_price="1", R_realized=1.0, risk_realized=100.0, pf_contrib=100.0,
                 order_id="3", size=10, entry=10.0, stop=9.9),
            _row(ticker="D", setup_class="FS-reversal", book="loose", ts="2026-11-20T17:30:00Z",
                 exit_price="1", R_realized=-0.5, risk_realized=100.0, pf_contrib=-50.0,
                 order_id="4", size=10, entry=10.0, stop=9.9)]
    s = stats(mini, params)
    case("GP/GL from four bullets", (s["gp"], s["gl"]), (300.0, 150.0))
    case("PF = 300/150 = 2.000", s["pf"], 2.0)
    case("win rate = 2/4", s["win"], 50.0)
    case("expectancy = (2-1+1-0.5)/4", s["exp_r"], 0.375)
    curve = equity_curve(mini, 99935.0)
    case("equity steps off NAV", [v for _, v in curve], [99935 + 200.0, 99935 + 100.0,
                                                        99935 + 200.0, 99935 + 150.0])
    dd = max_drawdown(curve, params)
    case("maxDD usd = 200-100", dd["usd"], 100.0)
    case("maxDD in R at $100/bullet", dd["r"], 1.0)

    # 2. an open bullet is not a result
    with_open = mini + [_row(ticker="E", setup_class="UR1", book="strict",
                             ts="2026-11-20T18:30:00Z", order_id="5", size=100, entry=92.4,
                             stop=91.95, notional=9240.0, risk_realized=45.0)]
    case("an entry with no exit_price is not closed", len([r for r in with_open if is_closed(r)]), 4)
    case("PF is unchanged by the open bullet", stats([r for r in with_open if is_closed(r)],
                                                     params)["pf"], 2.0)
    bk = build_book(with_open, params)
    case("the open bullet is in the reconstructed book", bk["open_by"].get("E"), 9240.0)
    case("one live bullet", bk["n_open"], 1)
    case("risk at open = size*|entry-stop|", bk["risk_at_open"], 45.0)

    # 3. N7 non-contamination
    with_infra = with_open + [
        _row(ticker="F", setup_class="FS-reversal", book="strict", ts="2026-11-20T19:00:00Z",
             reason_if_rejected="reject: no_capacity", rule_ref="R3 concurrency"),
        _row(ticker="G", setup_class="UR1", book="loose", ts="2026-11-20T19:15:00Z",
             reason_if_rejected="order_ceiling reached", rule_ref="order_ceiling")]
    s2 = stats([r for r in with_infra if is_closed(r)], params)
    case("infrastructure rejects never move PF", (s2["pf"], s2["win"], s2["exp_r"]),
         (s["pf"], s["win"], s["exp_r"]))
    case("but they are counted", reject_mix(with_infra)[0]["infrastructure"], 2)

    # 4. the classifier
    case("a row that carries an order_id is not a reject", reject_class_of(with_infra[0]), "none")
    case("blackout -> infrastructure", reject_class_of(_row(
        ticker="H", rule_ref="blackout", reason_if_rejected="14:00 ET hazard")), "infrastructure")
    case("R6 full cap -> strategy", reject_class_of(_row(
        ticker="H", rule_ref="R6", reason_if_rejected="R6 AAPL already holds the full cap")), "strategy")
    case("broker rejection -> broker", reject_class_of(_row(
        ticker="PLD", rule_ref="R1", reason_if_rejected="ret_code -5 backend business error")), "broker")
    case("degraded is a flag on a row that became an order", reject_class_of(_row(
        ticker="MSFT", rule_ref="R2", order_id="9", reason_if_rejected="")), "none")

    # 5. the mask trap: an SGT afternoon fire belongs to the previous ET session
    cal, blackouts, _, _ = read_calendar(os.path.join(REPO, "cloud", "state", "inputs"))
    scheds = read_schedules(os.path.join(REPO, "cloud", "schedules"))
    # Synthetic crons, not the live bodies: the live set changes (merge, relay) and a count read off
    # it is a snapshot, not a test. An ET cron keeps its own zone; an SGT afternoon cron lands on the
    # previous ET date.
    et_cron = [{"name": "pam-tick", "fields": "*/15 9-15 * * 1-5".split(), "tz": "America/New_York"}]
    case("28 ET-cron tick fires on a full Friday (09:00..15:45)",
         len(expected_fires(et_cron, "2026-11-20", cal)), 28)
    case("first ET-cron fire is 09:00 ET, not shifted by 13 h",
         expected_fires(et_cron, "2026-11-20", cal)[0]["hhmm_et"], "0900")
    sgt_cron = [{"name": "pam-tick-x", "fields": "30 2 * * 2-6".split(), "tz": "Asia/Singapore"}]
    case("SGT 02:30 Fri fire belongs to the Thursday ET session",
         [f["hhmm_et"] for f in expected_fires(sgt_cron, "2026-11-19", cal)], ["1330"])
    case("Thanksgiving expects zero", len(expected_fires(scheds, "2026-11-26", cal)), 0)
    half = [f for f in expected_fires(scheds, "2026-11-27", cal) if _is_tick_schedule(f["schedule"])]
    stop_min = hhmm_to_minutes(cal["2026-11-27"]["entries_stop_et"])
    after = [f for f in half if int(f["hhmm_et"][:2]) * 60 + int(f["hhmm_et"][2:]) > stop_min]
    case("the 27 Nov half day still gets scheduled fires after the cutoff", len(after) > 0, True)
    case("half-day cutoff read from the CSV, not prose", cal["2026-11-27"]["entries_stop_et"], "1245")

    # 6. clock from the calendar of record
    clk = clock(dt.datetime(2026, 11, 27, 18, 0, tzinfo=dt.timezone.utc), cal, blackouts, params,
                "2026-11-27")
    case("13:00 ET on the half day is past both cutoffs", clk["phase"],
         "after the flatten deadline")
    case("flatten deadline for 27 Nov", clk["close_out_et"], "1245")
    case("15:35 ET on a full day is entries-stopped, not flattened", clock(
        dt.datetime(2026, 11, 20, 20, 35, tzinfo=dt.timezone.utc), cal, blackouts, params,
        "2026-11-20")["phase"], "entries stopped - flatten only")
    case("26 Nov phase", clock(dt.datetime(2026, 11, 26, 15, 0, tzinfo=dt.timezone.utc), cal,
                               blackouts, params, "2026-11-26")["phase"], "market closed")

    # 7. the four health states
    tmp = os.path.join(REPO, "evaluation", "ledger_fixture")
    fixture_runs = os.path.join(tmp, "runs")
    per_date = {}
    if os.path.isdir(fixture_runs):
        _, _, _, per_date, _ = read_shards(fixture_runs)
    case("fixture fire files land in per_date", any(len(v["fires"]) > 5 for v in per_date.values()), True)
    case("the fixture's non-shard CSV is unrecognized, not silently skipped",
         any(n.endswith("_notes.csv") for n, _why in read_shards(fixture_runs)[2]), True)
    cov_closed = coverage(fixture_runs, cal, scheds, "2026-11-26", {}, 5, 5)
    case("closed day is not an alarm", cov_closed["state"], "CLOSED")
    cov_missing = coverage(fixture_runs, cal, scheds, "2026-11-23", {}, 5, 5)
    case("trading day with no files is an alarm", cov_missing["state"], "MISSING FIRES")
    cov_notstarted = coverage(fixture_runs, cal, scheds, "2026-11-20", {}, 0, 0)
    case("nothing anywhere reads as NOT STARTED", cov_notstarted["state"], "NOT STARTED")
    alive_but_silent = {"2026-11-20": {"fires": set(), "files": {"0930", "0945", "1000"},
                                       "rows": 0, "other": ["0930_scan.md", "0945_gate.json"]}}
    cov_noshard = coverage(fixture_runs, cal, scheds, "2026-11-20", alive_but_silent, 2, 2)
    case("files with no §4 shard read as FIRED, NO SHARD, not as a dead pipeline",
         cov_noshard["state"], "FIRED, NO SHARD")
    case("and it names the run files that prove life",
         "0930_scan.md" in cov_noshard["why"], True)
    if os.path.isdir(fixture_runs):
        cov_ok = coverage(fixture_runs, cal, scheds, FIXTURE_SESSION, per_date, 14, 40)
        case("fixture session is PARTIAL (2 fires deleted on purpose)", cov_ok["state"],
             "PARTIAL FIRES")
        case("and it names the missing count", cov_ok["present_n"] < cov_ok["expected"], True)

    same_ticker = [_row(ticker="A", ts="2026-11-18T15:00:00Z", order_id="open", notional=1000),
                   _row(ticker="A", ts="2026-11-18T16:00:00Z", order_id="closed", notional=1500,
                        exit_price=10, R_realized=-1)]
    same_book = build_book(same_ticker, params)
    case("a closed trade cannot subtract another open trade in the same ticker",
         same_book["open_by"], {"A": 1000.0})
    case("explicit empty session has zero logged entries",
         build_book(same_ticker, params, session="2026-11-19")["orders_today"], 0)
    case("default book activity still uses latest row session", same_book["orders_today"], 2)
    loss_curve = equity_curve([mini[1]], 100000.0)
    loss_dd = max_drawdown(loss_curve, params, initial_capital=100000.0)
    case("first loss draws down from initial capital", (loss_dd["usd"], loss_dd["pct"]), (100.0, 0.1))
    case("legacy one-point drawdown remains unchanged", max_drawdown(loss_curve, params)["usd"], 0.0)
    case("nonfinite numbers are unavailable", [num({"x": v}, "x") for v in ("nan", "inf", "-inf")],
         [None, None, None])

    from tempfile import TemporaryDirectory

    with TemporaryDirectory(prefix=".dashboard-selftest-", dir=os.path.join(REPO, "build")) as temp:
        header = ["read", "acc_id", "market", "record", "field", "value"]
        root = os.path.join(temp, "state")
        runs = os.path.join(root, "runs")
        day = os.path.join(runs, "2026-11-18")
        now = parse_ts("2026-11-18T20:30:00Z")

        def csv_file(path, columns, records):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(columns)
                writer.writerows(records)

        def evidence(read, record, field, value, account="5830214", market="100"):
            return ["sim_trade_" + read, account, market, record, field, value]

        def parsed(records):
            return parse_broker_snapshot(header, [dict(zip(header, record)) for record in records])

        def model_args(**kw):
            base = dict(fixture=False, fixture_root=None, root=root,
                        inputs=os.path.join(REPO, "cloud", "state", "inputs"),
                        schedules=os.path.join(REPO, "cloud", "schedules"), nav=None,
                        open_name=[], as_of=None, no_git=True, session="2026-11-18",
                        now_utc="2026-11-18T20:30:00Z")
            base.update(kw)
            return _Args(**base)

        cash = [evidence("cash_info", "cash", field, value) for field, value in
                (("total_asset", "100041.536"), ("balance", "100041.536"), ("hold", "0"),
                 ("long_mv", "0"), ("short_mv", "0"), ("mv", "0"))]
        position = [evidence("position_list", "<RAW&SYMBOL>", field, value) for field, value in
                    (("qty", "2"), ("mv", "30"), ("cost_price", "14.5"))]
        order = [evidence("history_order_list", "partial", field, value) for field, value in
                 (("symbol", "<RAW&SYMBOL>"), ("side", "2(SELL)"), ("status", "5(cancelled)"),
                  ("qty", "10"), ("cum_qty", "4"), ("price", "15"), ("avg_fill_price", "14.9"),
                  ("create_time_utc", "2026-11-17T15:00:00Z"),
                  ("update_time_utc", "2026-11-18T20:25:00Z"))]
        cancelled = [evidence("history_order_list", "cancelled", field, value) for field, value in
                     (("qty", "9"), ("cum_qty", "0"), ("status", "5(cancelled)"))]
        summary = [evidence("history_order_list", "ALL", "total_rows", "999")]
        valid = cash + position + order + order + cancelled + summary
        csv_file(os.path.join(day, "1500_broker_snapshot.csv"), header,
                 [evidence("cash_info", "cash", "balance", "100000"),
                  evidence("cash_info", "cash", "older_only", "10")])
        csv_file(os.path.join(day, "1530_broker_snapshot.csv"), header, valid)
        csv_file(os.path.join(day, "1545_broker_snapshot.csv"), header,
                 [evidence("cash_info", "cash", "balance", "999999")])
        csv_file(os.path.join(runs, "2026-11-19", "0930_broker_snapshot.csv"), header,
                 [evidence("cash_info", "cash", "balance", "888888")])
        broker = read_broker(runs, "2026-11-18", now)
        case("latest snapshot includes exact filename cutoff",
             (broker["source"], broker["as_of"]),
             ("runs/2026-11-18/1530_broker_snapshot.csv", "2026-11-18 15:30 ET"))
        case("saved cash is finite and preserves precision", broker["cash"],
             {"total_asset": 100041.536, "balance": 100041.536, "hold": 0.0,
              "long_mv": 0.0, "short_mv": 0.0, "mv": 0.0})
        case("snapshots never merge stale fields", "older_only" in broker["cash"], False)
        case("position names stay raw for the UI", broker["positions"],
             [{"symbol": "<RAW&SYMBOL>", "qty": 2.0, "mv": 30.0, "cost_price": 14.5}])
        partial = next(o for o in broker["orders"] if o["order_id"] == "partial")
        case("partially filled cancellations retain raw evidence", partial,
             {"order_id": "partial", "symbol": "<RAW&SYMBOL>", "side": "2(SELL)",
              "status": "5(cancelled)", "qty": 10.0, "cum_qty": 4.0, "price": 15.0,
              "avg_fill_price": 14.9, "created": "2026-11-17T15:00:00Z",
              "updated": "2026-11-18T20:25:00Z"})
        case("repeated IDs count once; ALL and unfilled cancels do not count",
             (len(broker["orders"]), broker["observed_filled_orders"]), (2, 1))
        case("future filename excluded even with old order create time",
             read_broker(runs, "2026-11-18", parse_ts("2026-11-18T20:29:59Z"))["cash"]["balance"],
             100000.0)
        case("selected session excludes next-day snapshots",
             read_broker(runs, "2026-11-18", parse_ts("2026-11-19T22:00:00Z"))["cash"]["balance"],
             999999.0)
        case("no snapshot before selected session is unavailable",
             read_broker(runs, "2026-11-17", now)["available"], False)
        case("missing snapshots have the entire empty broker contract",
             {k: v for k, v in read_broker(os.path.join(temp, "missing"), "2026-11-18", now).items()
              if k != "warnings"},
             {"available": False, "source": "", "as_of": "", "cash": {}, "positions": [],
              "orders": [], "observed_filled_orders": 0})
        for name, account, market in (("account", "5809095", "100"), ("market", "5830214", "1")):
            bad = parsed([evidence("cash_info", "cash", "balance", "1", account, market)])
            case("wrong %s is not broker evidence" % name, (bad["available"], bool(bad["warnings"])),
                 (False, True))
        mixed = parsed(valid + [evidence("cash_info", "cash", "balance", "1", "5809095"),
                                evidence("cash_info", "cash", "balance", "2", market="1")])
        case("other accounts and markets cannot conflict with chosen account", mixed["cash"], broker["cash"])
        for wrong_header in (header[:-1], header + ["extra"], list(reversed(header)),
                             [h.upper() for h in header]):
            case("only the exact long header is supported: %r" % wrong_header,
                 parse_broker_snapshot(wrong_header, [dict(zip(header, cash[0]))])["available"], False)
        malformed = parsed([evidence("cash_info", "cash", "balance", "nan"),
                            evidence("cash_info", "cash", "hold", "inf"),
                            evidence("position_list", "X", "qty", "broken"),
                            evidence("position_list", "X", "mv", "-inf"),
                            evidence("history_order_list", "bad", "cum_qty", "nan")])
        case("invalid numerics never become zero", (malformed["cash"], malformed["positions"][0]["qty"],
             malformed["positions"][0]["mv"], malformed["orders"][0]["cum_qty"]), ({}, None, None, None))
        case("every invalid numeric is warned", len(malformed["warnings"]), 5)
        conflicting = parsed(valid + [evidence("cash_info", "cash", "balance", "5"),
                                     evidence("position_list", "<RAW&SYMBOL>", "qty", "3"),
                                     evidence("history_order_list", "partial", "cum_qty", "5"),
                                     evidence("history_order_list", "partial", "status", "4(filled)")])
        case("duplicate field conflicts become unavailable, not last-write wins",
             ("balance" in conflicting["cash"], conflicting["positions"][0]["qty"],
              conflicting["orders"][1]["cum_qty"], conflicting["orders"][1]["status"],
              conflicting["observed_filled_orders"]), (False, None, None, "", 0))
        case("conflicts identify affected broker fields",
             sum("conflicting duplicate" in w for w in conflicting["warnings"]), 4)
        unsupported = parsed([evidence("mystery", "X", "qty", "3"),
                              evidence("position_list", "X", "unknown", "3")])
        case("unknown read and field schemas remain visible", len(unsupported["warnings"]) >= 2, True)
        csv_file(os.path.join(day, "1531_broker_snapshot.csv"), header,
                 [evidence("cash_info", "cash", "balance", "1", "5809095")])
        csv_file(os.path.join(day, "1532_broker_snapshot.csv"), header,
                 [evidence("cash_info", "cash", "balance", "1", market="1")])
        csv_file(os.path.join(day, "1533_broker_snapshot.csv"), ["unsupported"], [["x"]])
        csv_file(os.path.join(day, "1534_broker_snapshot.csv"), header,
                 [cash[0] + ["extra"], cash[1][:-1]])
        csv_file(os.path.join(day, "1535_broker_snapshot.csv"), header,
                 [evidence("cash_info", "cash", "balance", "nan")])
        csv_file(os.path.join(day, "2560_broker_snapshot.csv"), header, cash)
        with open(os.path.join(day, "1536_broker_snapshot.csv"), "w", encoding="utf-8") as fh:
            fh.write('read,acc_id,market,record,field,value\nsim_trade_cash_info,5830214,100,cash,balance,"2')
        case("unterminated CSV quoting is rejected",
             read_csv_any(os.path.join(day, "1536_broker_snapshot.csv"))[0], None)
        fallback = read_broker(runs, "2026-11-18", parse_ts("2026-11-18T20:40:00Z"))
        case("latest usable snapshot survives newer invalid files", fallback["source"], broker["source"])
        case("invalid snapshots and filenames stay visible", all(any(term in w for w in fallback["warnings"])
             for term in ("expected account", "unsupported", "malformed", "invalid numeric", "filename")), True)
        shard_data = read_shards(runs)
        case("saved snapshots are not counted as decision shards",
             (shard_data[0], shard_data[3]["2026-11-18"]["fires"], shard_data[3]["2026-11-18"]["rows"]),
             ([], set(), 0))
        case("valid broker headers are separate evidence, unsupported headers remain unrecognized",
             [name for name, why in shard_data[2]], ["2026-11-18/1533_broker_snapshot.csv"])
        case("malformed broker rows remain visible to shard diagnostics",
             any("expected 6 cells" in p for p in shard_data[1]), True)
        case("snapshot-only coverage still means FIRED, NO SHARD",
             coverage(runs, cal, scheds, "2026-11-18", shard_data[3], 0, 0)["state"], "FIRED, NO SHARD")

        prior = _row(ticker="PRIOR", ts="2026-11-17T15:00:00Z", order_id="prior", exit_price=10,
                     R_realized=-1, risk_realized=100, pf_contrib=-100)
        opened = _row(ticker="A", ts="2026-11-18T20:00:00Z", order_id="open", notional=1000)
        closed = _row(ticker="A", ts="2026-11-18T20:15:00Z", order_id="closed", notional=1500,
                      exit_price=10, R_realized=-0.25, risk_realized=100, pf_contrib=-25)
        late = _row(ticker="LATE", ts="2026-11-18T20:31:00Z", order_id="late", notional=5000)
        later = _row(ticker="LATER", ts="2026-11-19T15:00:00Z", order_id="later", exit_price=10,
                     R_realized=10, risk_realized=100, pf_contrib=1000)
        invalid = _row(ticker="INVALID", ts="not a date", order_id="invalid", notional=9000)
        write_csv(os.path.join(root, "logs", "DECISION_LOG.csv"), [prior, opened, closed, late, later, invalid])
        write_csv(os.path.join(day, "1530_decisions.csv"), [prior, dict(closed, pf_contrib="999")])
        model = build_model(model_args())
        case("book and stats exclude future and unparseable decision times",
             ([r["ticker"] for r in model["rows"]], model["book"]["open_by"],
              model["stats"]["closed"]["sum_usd"]), (["PRIOR", "A", "A"], {"A": 1000.0}, -125.0))
        case("recent rows and logged activity use selected session only",
             (len(model["recent_rows"]), model["book"]["orders_today"], model["book"]["focus_date"]),
             (2, 2, "2026-11-18"))
        case("folded-log precedence with visible conflicts",
             (model["meta"]["duplicates"], len(model["meta"]["conflicts"]),
              "pf_contrib" in model["meta"]["conflicts"][0], model["rows"][2]["pf_contrib"]),
             (2, 1, True, "-25"))
        case("saved NAV never replaces reconstructed NAV",
             (model["book"]["nav"], model["broker"]["cash"]["total_asset"]),
             (num(params, "initial_funding"), 100041.536))
        case("freshness uses filename time, never pull or file mtime",
             (model["meta"]["data_as_of"], model["meta"]["data_as_of_source"]),
             ("2026-11-18 15:30", "saved broker snapshot filename (ET)"))
        historical = build_model(model_args(session="2026-11-17"))
        case("explicit historical session filters later rows before stats",
             (len(historical["rows"]), len(historical["recent_rows"]), historical["stats"]["closed"]["sum_usd"],
              historical["broker"]["available"]), (1, 1, -100.0, False))
        case("row-only freshness is its actual event time", historical["meta"]["data_as_of"], "2026-11-17 10:00")
        default_session = build_model(model_args(session=None))
        case("future run folders cannot select a future default session",
             default_session["meta"]["session"], "2026-11-18")
        empty_session = build_model(model_args(session="2026-11-16"))
        case("no dated evidence reports unavailable freshness", empty_session["meta"]["data_as_of"], "unavailable")
        case("real mode is explicitly labelled", model["meta"]["fixture"], False)
        stamped = build_model(model_args(as_of="1530"))
        nav_manual = build_model(model_args(nav=123456.0, as_of="1530"))
        open_manual = build_model(model_args(open_name=["Z:2500"], as_of="1530"))
        both_manual = build_model(model_args(nav=123456.0, open_name=["Z:2500"], as_of="1530"))
        case("as-of without overrides cannot label reconstructed values manual",
             (stamped["book"]["nav_source"], stamped["book"]["open_source"]),
             ("params:static_nav_basis", "reconstructed:decision_log"))
        case("NAV override stamps only NAV provenance",
             (nav_manual["book"]["nav_source"], nav_manual["book"]["open_source"]),
             ("manual@1530", "reconstructed:decision_log"))
        case("open override stamps only open provenance",
             (open_manual["book"]["nav_source"], open_manual["book"]["open_source"], open_manual["book"]["open_by"]),
             ("params:static_nav_basis", "manual@1530", {"Z": 2500.0}))
        case("both explicit overrides retain independent stamps",
             (both_manual["book"]["nav_source"], both_manual["book"]["open_source"]),
             ("manual@1530", "manual@1530"))
        case("manual current NAV cannot move historical equity or drawdown",
             (nav_manual["equity"], nav_manual["equity_basis"], nav_manual["dd"]),
             (model["equity"], num(params, "initial_funding"), model["dd"]))
        case("equity uses the configured static basis", model["equity"][-1][1],
             num(params, "initial_funding") - 125.0)
        case("drawdown includes losses from initial capital", model["dd"]["usd"], 125.0)
        isolated = build_model(model_args(fixture=True, fixture_root=os.path.join(temp, "absent-fixture")))
        case("fixture root never falls back to a populated real root",
             (isolated["meta"]["fixture"], isolated["rows"], isolated["broker"]["available"]), (True, [], False))
        default_fixture = build_model(model_args(fixture=True))
        case("unset fixture root cannot select real saved snapshots", default_fixture["broker"]["available"], False)
        fixture_model = build_model(model_args(fixture=True, fixture_root=root))
        case("fixture snapshots are read only from their own root",
             (fixture_model["meta"]["fixture"], fixture_model["broker"]["source"]), (True, broker["source"]))
        case("broker numeric fields are JSON finite", bool(json.dumps(model["broker"], allow_nan=False)), True)
        custom_inputs = os.path.join(temp, "inputs")
        custom_params = dict(params, initial_funding="250000")
        csv_file(os.path.join(custom_inputs, "pam_params.csv"), ["key", "value"], custom_params.items())
        configured = build_model(model_args(inputs=custom_inputs, nav=500000.0))
        case("explicit initial funding remains the equity basis under a current NAV override",
             (configured["equity_basis"], configured["equity"][-1][1], configured["book"]["nav"]),
             (250000.0, 249875.0, 500000.0))
        custom_params["initial_funding"] = "nan"
        csv_file(os.path.join(custom_inputs, "pam_params.csv"), ["key", "value"], custom_params.items())
        unknown_basis = build_model(model_args(inputs=custom_inputs))
        case("nonfinite configured capital has a finite, explicitly unavailable baseline",
             (math.isfinite(unknown_basis["equity_basis"]), "initial_funding unavailable" in
              unknown_basis["meta"]["integrity"]), (True, True))

    # 8. render hygiene, twice, byte-identical
    if os.path.isdir(fixture_runs):
        args = _Args(fixture=True, fixture_root=tmp, root=os.path.join(REPO, "cloud", "state"),
                     inputs=os.path.join(REPO, "cloud", "state", "inputs"),
                     schedules=os.path.join(REPO, "cloud", "schedules"), nav=None,
                     open_name=[], as_of=None, no_git=True, session=FIXTURE_SESSION,
                     now_utc="2026-11-20T20:00:00Z")
        body1 = render(build_model(args))
        body2 = render(build_model(args))
        case("output is byte-stable", body1 == body2, True)
        stamped = ("generated 2026-11-20 20:00:00Z with commit abc1234 180 min ago "
                   "and account 5830214")
        shifted = ("generated 2026-12-31 23:59:59Z with commit abc1234 181 min ago "
                   "and account 5830214")
        drifted = shifted.replace("5830214", "5830215")
        case("--check tolerates a later build stamp and a shifted commit age",
             VOLATILE.sub("STAMP", stamped) == VOLATILE.sub("STAMP", shifted), True)
        case("but a changed account number still reads as drift",
             VOLATILE.sub("STAMP", stamped) == VOLATILE.sub("STAMP", drifted), False)
        case("the fixture renders real rows", "AAPL" in body1 and "FS-continuation" in body1, True)
        case("no nan leaks into the page", bool(re.search(r"\bnan\b", body1, re.I)), False)
        case("no None leaks into the page", ">None<" in body1, False)
        case("no Infinity leaks", "Infinity" in body1, False)
        case("under the size budget", len(body1.encode("utf-8")) < 400000, True)
        case("both views are present", all(x in body1 for x in ("id='s-console'", "id='s-report'")), True)
        case("the derived reject class is labelled as derived", "reject_class</code> is not a log column"
             in body1, True)
        case("all eleven contest clauses render", body1.count('class=\'rule\''), 11)
        case("static page has no scripts", "<script" in body1.lower(), False)
        case("fixture is unmistakably labeled", "SYNTHETIC FIXTURE" in body1, True)
        case("missing broker values remain unavailable", "No eligible broker snapshot" in body1, True)
        unsafe = build_model(args)
        unsafe["broker"]["positions"] = [{"symbol": '<script>alert("x")</script>', "qty": 1,
                                          "mv": 2, "cost_price": 2}]
        unsafe["broker"]["warnings"] = ['<img src=x onerror="alert(1)">']
        escaped = render(unsafe)
        case("broker evidence is escaped", "<script>" not in escaped and "<img " not in escaped
             and "&lt;script&gt;" in escaped and "&lt;img " in escaped, True)
        case("unverified quota is explicit", "Daily total unverified" in body1, True)
        case("stop level never claims protection", "A stop level is not a stop order." in body1, True)

    # 9. frozen-baseline race: modeled friction, shadow SPY, offline quote reader
    fm = friction_model({"stock_platform_fee": "0.99", "stock_sell_fee_per_share": "0.000166",
                         "stock_sell_fee_cap": "8.30"}, {})
    closed_long = _row(ticker="X", ts="2026-11-20T15:00:00Z", order_id="9", size=56,
                       entry=615.24, stop=613.835, exit_price=615.472, R_realized=0.165,
                       risk_realized=80.08, pf_contrib=13.22)
    case("friction = 2 platform fees + capped sell activity + bps slippage both legs",
         round(modeled_friction(closed_long, fm), 2), 36.45)
    case("a no-order row is never charged", modeled_friction(_row(ticker="N", exit_price="9",
         R_realized=-1.0, pf_contrib=-100.0, size=100, entry=10.0, stop=9.0), fm), 0.0)
    case("an open bullet accrues no friction yet", modeled_friction(_row(ticker="O", order_id="1",
         size=100, entry=10.0, stop=9.0), fm), 0.0)
    case("net curve subtracts the modeled cost", [v for _, v in net_pnl_curve([closed_long], fm)],
         [round(13.22 - modeled_friction(closed_long, fm), 2)])
    case("protocol supplies the slippage assumption",
         friction_model({}, {"modeled_friction": {"slippage_bps_per_fill": 7.5}})["bps"], 7.5)
    case("params beat protocol on fees",
         friction_model({"stock_platform_fee": "0.99"},
                        {"modeled_friction": {"platform_fee_usd_per_executed_order": 5.0}})["platform"],
         0.99)
    tt1 = dt.datetime(2026, 11, 18, 21, 0, tzinfo=ET)
    tt3 = dt.datetime(2026, 11, 20, 21, 0, tzinfo=ET)
    tt2 = dt.datetime(2026, 11, 19, 21, 0, tzinfo=ET)
    daily = [(tt1, 100.0), (tt2, 101.0), (tt3, 99.0)]
    pts, anchor = spy_shadow_curve(daily, 100000.0)
    case("shadow is flat at its anchor then tracks the close", [v for _, v in pts],
         [0.0, 1000.0, -1000.0])
    pts2, anchor2 = spy_shadow_curve(daily, 100000.0, tt2)
    case("window start anchors at the last prior close", anchor2, (tt1, 100.0))
    case("no capital means no shadow", spy_shadow_curve(daily, None)[0], [])
    with TemporaryDirectory(prefix=".dashboard-race-", dir=os.path.join(REPO, "build")) as qtemp:
        qpath = os.path.join(qtemp, "spy_daily.csv")
        with open(qpath, "w", newline="", encoding="utf-8") as fh:
            fh.write("# evaluation input fetched_at_utc=1999-01-01T00:00:00Z source=x\n")
            fh.write("date,time_key,open,high,low,close,volume\n")
            fh.write("20261118,1794978000000,733.37,735.06,726.795,730.2,51804809\n")
            fh.write("20261117,1794891600000,738.39,739.76,727,732.44,71636294\n")
        q = read_quotes(qtemp)
        case("read_quotes skips the stamp line and sorts bars", [c for _, c in q["daily"]],
             [732.44, 730.2])
        case("read_quotes keeps the capture stamp", q["fetched_at"], "1999-01-01T00:00:00Z")
        case("missing quotes read as None, not empty",
             read_quotes(os.path.join(qtemp, "nope")), None)
    svg = svg_race([("PAM net", "line", [(tt1, 5.0), (tt3, -5.0)]),
                    ("SPY shadow", "line2", [(tt1, 0.0), (tt3, 20.0)])])
    case("race draws one polyline per live series", svg.count("<polyline"), 2)
    case("race draws the cash zero line", 'class="line3"' in svg, True)
    case("one point is not a race", "empty" in svg_race([("a", "line", [(tt1, 1.0)])]), True)

    # 9b. N106 -- the anchor is the FROZEN cohort start, never the first observed trade
    case("cohort_start reads the protocol window",
         cohort_start({"window": {"cohort_first_session_et": "2026-11-20"}}),
         dt.datetime(2026, 11, 20, tzinfo=ET))
    case("cohort_start refuses junk rather than guessing",
         [cohort_start({"window": {"cohort_first_session_et": x}}) for x in ("", "2026-11", None)],
         [None, None, None])
    case("a real protocol freezes 2026-11-20",
         cohort_start(read_protocol(os.path.join(REPO, "evaluation", "protocol.json"))),
         dt.datetime(2026, 11, 20, tzinfo=ET))
    case("an anchor from a session whose flatten has not passed is provisional",
         anchor_is_provisional(dt.datetime(2026, 11, 19, 0, 0, tzinfo=ET),
                               parse_ts("2026-11-19T19:19:16Z"), "1545"), True)
    case("the same anchor settles once the flatten minute has passed",
         anchor_is_provisional(dt.datetime(2026, 11, 19, 0, 0, tzinfo=ET),
                               parse_ts("2026-11-19T21:30:00Z"), "1545"), False)
    case("but a journaled live capture keeps it provisional after our close-out",
         anchor_is_provisional(dt.datetime(2026, 11, 19, 0, 0, tzinfo=ET),
                               parse_ts("2026-11-19T21:30:00Z"), "1545", "live"), True)
    case("a journaled closed capture settles it even on the session's own day",
         anchor_is_provisional(dt.datetime(2026, 11, 19, 0, 0, tzinfo=ET),
                               parse_ts("2026-11-19T19:19:16Z"), "1545", "closed"), False)
    journal_dir = os.path.join(REPO, "evaluation", "ledger_fixture", "journal")
    os.makedirs(journal_dir, exist_ok=True)
    journal = os.path.join(journal_dir, "fetch_log.jsonl")
    with open(journal, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"kind": "spy_daily", "session": "2026-11-19",
                             "session_state": "closed", "fetched_at_utc": "1"}) + "\n")
        fh.write("not json at all\n")
        fh.write(json.dumps({"kind": "spy_daily", "session": "2026-11-19",
                             "session_state": "live", "fetched_at_utc": "2"}) + "\n")
        fh.write(json.dumps({"kind": "spy_daily", "session": "2026-11-19", "refused": True,
                             "session_state": "closed", "fetched_at_utc": "3"}) + "\n")
    case("the journal reads newest-first, skips junk and never counts a refusal",
         capture_session_state(journal_dir, "2026-11-19"), "live")
    case("a session with no capture has no state, so the calendar decides",
         capture_session_state(journal_dir, "2026-11-27"), None)
    os.remove(journal)
    os.rmdir(journal_dir)
    case("an anchor from another day is never provisional",
         anchor_is_provisional(dt.datetime(2026, 11, 18, 0, 0, tzinfo=ET),
                               parse_ts("2026-11-19T19:19:16Z"), "1545"), False)
    case("an unknown close-out on today's anchor defaults to still live",
         anchor_is_provisional(dt.datetime(2026, 11, 19, 0, 0, tzinfo=ET),
                               parse_ts("2026-11-19T19:19:16Z"), ""), True)
    case("no anchor is never provisional",
         anchor_is_provisional(None, parse_ts("2026-11-19T21:30:00Z"), "1545"), False)
    eight = [(dt.datetime(2026, 11, d, 21, 0, tzinfo=ET), 700.0 + d) for d in range(13, 21)]
    pts_f, anchor_f = spy_shadow_curve(eight, 100000.0, dt.datetime(2026, 11, 20, tzinfo=ET), True)
    case("frozen anchor uses the last close before the cohort, not the first bar",
         anchor_f, (dt.datetime(2026, 11, 19, 21, 0, tzinfo=ET), 719.0))
    case("a stray late entry cannot re-base the frozen shadow",
         spy_shadow_curve(eight, 100000.0, dt.datetime(2026, 11, 21, tzinfo=ET), True)[1],
         (dt.datetime(2026, 11, 20, 21, 0, tzinfo=ET), 720.0))
    after = [(dt.datetime(2026, 11, 20, 21, 0, tzinfo=ET), 720.0),
             (dt.datetime(2026, 11, 21, 21, 0, tzinfo=ET), 721.0)]
    case("no pre-cohort close means no shadow, not a silent rebase",
         spy_shadow_curve(after, 100000.0, dt.datetime(2026, 11, 20, tzinfo=ET), True),
         ([], (None, None)))
    big_net = [(dt.datetime(2026, 11, 20, 9, 30, tzinfo=ET)
                + dt.timedelta(minutes=15 * k + (k // 60) * 45), float(k % 97) - 48.0)
               for k in range(4000)]
    big_spy = [(dt.datetime(2026, 11, 20, 16, 0, tzinfo=ET) + dt.timedelta(days=k), 1000.0 + k)
               for k in range(8)]
    big_svg = svg_race([("PAM net", "line", big_net), ("SPY shadow", "line2", big_spy)])
    case("8 sessions and 4000 points stay one shared axis", big_svg.count("<polyline"), 2)
    case("the race labels both ends in ET", big_svg.count("ET</text>"), 2)
    case("gridlines carry money labels", big_svg.count("class=\"ax\">$"), 3)
    coords = re.findall(r'points="([^"]+)"', big_svg)[0].split()
    case("no coordinate escapes the viewBox",
         all(0.0 <= float(p.split(",")[0]) <= 760.0 for p in coords), True)
    case("--fixture defaults to the preview page, never over the live index",
         default_out("/repo", True), "/repo/build/ledger-preview.html")
    case("a plain render defaults to the live index",
         default_out("/repo", False), "/repo/build/ledger-index.html")
    return checks


class _Args(object):
    """Attribute bag that satisfies build_model for the selftest."""
    def __init__(self, **kw):
        for k in ("fixture", "fixture_root", "root", "inputs", "schedules", "nav", "open_name",
                  "as_of", "no_git", "session", "now_utc", "out", "max_bytes", "make_fixture",
                  "check", "selftest"):
            setattr(self, k, kw.get(k))


def default_out(repo, fixture):
    """Where a render lands when --out is absent. A fixture never lands on the live index: it reads
    evaluation/ledger_fixture/, so writing index.html would publish a 0-row 'outage' over the real console."""
    return os.path.join(repo, "build", "ledger-preview.html" if fixture else "ledger-index.html")


# ---------------------------------------------------------------------------------------------
# cli
# ---------------------------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="PAM decision-log dashboard (static HTML)")
    ap.add_argument("--root", default=os.path.join(REPO, "cloud", "state"))
    ap.add_argument("--inputs", default=os.path.join(REPO, "cloud", "state", "inputs"))
    ap.add_argument("--eval-inputs", help="dir of fetched baseline quotes (default evaluation/inputs)")
    ap.add_argument("--schedules", default=os.path.join(REPO, "cloud", "schedules"))
    ap.add_argument("--fixture-root", default=os.path.join(REPO, "evaluation", "ledger_fixture"))
    ap.add_argument("--out", help="render target (default: build/ledger-index.html, or "
                                  "build/ledger-preview.html with --fixture)")
    ap.add_argument("--session", help="ET session date to focus (default: latest with data)")
    ap.add_argument("--now-utc", help="ISO override for the clock, for reproducibility")
    ap.add_argument("--nav", type=float, help="paste an account NAV the MCP read (marks source=manual)")
    ap.add_argument("--open-name", action="append", default=[],
                    help="repeatable TICKER:USD override of what is open (skips reconstruction)")
    ap.add_argument("--as-of", help="HHMM stamp for a pasted --nav/--open value")
    ap.add_argument("--max-bytes", type=int, default=400000)
    ap.add_argument("--no-git", action="store_true")
    ap.add_argument("--fixture", action="store_true", help="render the synthetic session instead")
    ap.add_argument("--make-fixture", action="store_true")
    ap.add_argument("--check", action="store_true", help="rebuild and diff against --out")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.out is None:
        args.out = default_out(REPO, args.fixture)
    if args.fixture and not args.now_utc:
        print("note: --fixture pins session %s; without --now-utc the real clock is earlier, so "
              "coverage will read MISSING FIRES. Use --now-utc 2026-11-20T21:00:00Z, as the replay does."
              % FIXTURE_SESSION)

    if args.make_fixture:
        n, written, expected = make_fixture(args.fixture_root)
        print("fixture: %d rows, %d fire files written of %d expected tick fires (%s)"
              % (n, written, expected, FIXTURE_SESSION))
        return 0

    params = sizing.load_params(os.path.join(args.inputs, "pam_params.csv"))

    if args.selftest:
        checks = selftest(params)
        failures = 0
        for name, ok, got, want in checks:
            print("%s %s" % ("PASS" if ok else "FAIL", name))
            if not ok:
                print("     got=%r want=%r" % (got, want))
                failures += 1
        print("%d checks, %d failed" % (len(checks), failures))
        return 1 if failures else 0

    model = build_model(args)
    body = render(model)
    size = len(body.encode("utf-8"))
    if size > args.max_bytes:
        print("FAIL output is %d bytes, over --max-bytes %d" % (size, args.max_bytes))
        return 2

    if args.check:
        if not os.path.exists(args.out):
            print("FAIL %s does not exist yet" % args.out)
            return 2
        with open(args.out, encoding="utf-8") as fh:
            committed = fh.read()
        # VOLATILE (stamp, age, countdowns, next-fire minute) is the only thing allowed to differ --
        # every byte of derived evidence must match, which is the actual claim being tested.
        same = VOLATILE.sub("STAMP", committed) == VOLATILE.sub("STAMP", body)
        print("%s %s is %s to a rebuild" % ("PASS" if same else "FAIL", args.out,
                                            "identical" if same else "DIFFERENT"))
        return 0 if same else 2

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(body)
    cov, st = model["coverage"], model["stats"]["closed"]
    print("wrote %s (%d bytes) :: %d rows :: session %s :: %s :: closed %d, PF %s, exp %s R"
          % (args.out, size, model["meta"]["n_rows"], model["meta"]["session"], cov["state"],
             st["n"], st["pf"] if st["pf"] is not None else "-", st["exp_r"] if st["exp_r"] is not None else "-"))
    if cov["state"] in ("MISSING FIRES", "PARTIAL FIRES", "FIRED, NO SHARD", "UNLISTED DATE",
                        "NO SCHEDULE"):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
