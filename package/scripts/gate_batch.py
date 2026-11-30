#!/usr/bin/env python3
"""The gate in one process: plan the evidence, fetch it once, decide every candidate, hand off.

N116 (W-gate; applies CONTEST_PLAN §2.4 / D9 and closes the validity-expiry hole reported in
`DECISION_LOG.csv` rows 60-73). Before this module the gate ran one candidate at a time, which made
every approval expire before the executor saw it: `approved_order` lives `compliance_max_age_seconds`
(60 s) from the batch's own `captured_at`, and six serial evidence cycles take ~25 min, so the head of
the queue always died. **That window is a safety control and nothing here lengthens, bypasses or
weakens it** — the fix is ordering: collect all evidence in one batched turn, and compute each approval
as the LAST thing before dispatch. The cost it removes: 54 model turns, 132 tool calls, 1 469 s for 6
candidates (`_temp/W-gate_profile.md`).

Three rules the shape of this file exists to honour:

1. `compliance.check` is the only authority. It is imported and called — once per candidate, in
   `mode=entry`, on the snapshot bytes that were published and refetched. Nothing here re-derives a
   cap, a quota or a sizing number: the batch reads compliance's own `sizing.size` to set
   `candidate.quantity` (the diagnostic ground rule 15 names explicitly) and compliance re-checks it.
2. A batch may only ever hand off a PREFIX of what compliance approved. `m15-1145-gate.json`
   (`findings.r3_basket_never_tested`) approved four bullets summing to 114,767.90 against a NAV of
   100,041.54 because each check ran against the book as it stood — flat. The walk applies R3/R6/R7/R8
   and the order-slot reserve to the basket being created and DISPLACES the tail instead of re-judging
   merit (D9: capacity displaces, never vetoes). The queue row goes to `capacity.py`, which carries
   identity only and never a remembered price; its single `no_capacity` log row comes at expiry.
3. Publish failure = no entry, and only for the candidates whose evidence did not land
   (`skills/pam-risk:104` "No returned record path or failed publication means no entry"). One
   candidate's dropped publication must not silently cancel another candidate's valid entry, and no
   path here falls back to the staging journal to obtain an approval.

Offline by construction: `--transport none` publishes nothing and marks the whole batch
non-dispatchable, which is what the test suite and any replay use; the cloud default is
`pam_state.sh`.

Usage — the tick makes exactly three calls:

    python3 scripts/gate_batch.py --phase plan --candidates /tmp/candidates.json \
        --out /tmp/gate-plan.json
    ... one batched turn issuing every call the plan prints ...
    python3 scripts/gate_batch.py --phase decide --plan /tmp/gate-plan.json \
        --day 2026-11-19 --label m15-1145-gate --attempt 1 --queue \
        /data/out/cloud/state/runs/2026-11-19/displaced_queue.csv

This module places no order, mutates no account, and writes only under `cloud/state/`.
"""

import argparse
import csv
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

import capacity
import compliance
import pam_ledger
import risk_state
import scan_slice
import sizing
from compliance import ET, UTC

MARKET = 100
ANSWER_TOOLS = ("sim_trade_cash_info", "sim_trade_position_list", "sim_trade_history_order_list",
                "quote_market_snapshot", "quote_order_book", "sim_trade_max_buy_sell")
HARVEST_TOOL_PREFIX = "moomoo-mcp_"
MAX_COMPLETE_ATTEMPTS = 3
CAPACITY_TOKEN = "no_capacity"
DISPLACED_TOKEN = "displaced"
EVIDENCE_TOKEN = "evidence_unavailable"
VALIDITY_TOKEN = "evidence-validity-window"
PUBLISH_TOKEN = "risk-observation-not-persisted-remote"

# Each compliance reason code, the token CONTEST_PLAN §"Reject vocabulary" cites it by, and its class.
# `pam_ledger.NON_STRATEGY_REJECT_KINDS` is the line between a merit record and a mechanical one, so
# a code that is not named there stays strategy; a code with no documented token keeps its own name and
# classifies `unclassified` rather than being given a bucket nobody wrote (N114).
REASON_TOKENS = [
    ("order_quota_requires_exit_headroom", "order_ceiling", "infrastructure"),
    ("executed_order_limit_already_exceeded", "order_ceiling", "infrastructure"),
    ("position_limit_already_exceeded", "order_ceiling", "infrastructure"),
    ("position_limit_with_pending_openings", "order_ceiling", "infrastructure"),
    ("event_blackout", "blackout", "infrastructure"),
    ("entry_window", "entry_window", "infrastructure"),
    ("risk_observation_not_persisted", PUBLISH_TOKEN, "infrastructure"),
    ("stale or future broker snapshot", VALIDITY_TOKEN, "infrastructure"),
    ("stale or future market quote", VALIDITY_TOKEN, "infrastructure"),
    ("stale or future bid/ask", VALIDITY_TOKEN, "infrastructure"),
    ("daily_loss_halt", "daily_loss_halt", "infrastructure"),
    ("portfolio_drawdown_halt", "portfolio_drawdown_halt", "infrastructure"),
    ("daily_opening_nav_missing", "daily_opening_nav_missing", "infrastructure"),
    # compliance's umbrella for evidence that cannot be read at all, which is exactly what an
    # unattributable or absent broker answer produces: the machine never saw the number, so a human
    # must. Not a merit judgement, and not the broker's fault either.
    ("incomplete_or_invalid_evidence", EVIDENCE_TOKEN, "infrastructure"),
    (EVIDENCE_TOKEN, EVIDENCE_TOKEN, "infrastructure"),
    ("broker_untradeable", "broker_untradeable", "broker"),
    ("security_not_tradable", "broker_untradeable", "broker"),
    ("not_an_eligible_stock", "broker_untradeable", "broker"),
    ("degraded_bullet", "degraded_bullet", "infrastructure"),
    ("fee_aware_sizing_or_book_limit", "R1", "strategy"),
    ("stop_inside_tick", "R1", "strategy"),
    ("stop_on_wrong_side_of_entry", "R1", "strategy"),
    ("concentration_both_denominators", "R6", "strategy"),
    ("symbol_already_open_or_pending_reconcile_first", "R6", "strategy"),
    ("gross_book_and_cash_buffer", "R8", "strategy"),
    ("broker_cash_buffer", "R8", "strategy"),
    ("initial_margin_buffer", "R8", "strategy"),
    ("liquidity_or_maintenance_alert", "R8", "strategy"),
    ("equity_allowlist_required", "equity_allowlist_required", "strategy"),
    ("held_security_outside_equity_allowlist", "equity_allowlist_required", "strategy"),
    ("pending_security_outside_equity_allowlist", "equity_allowlist_required", "strategy"),
    ("book_not_permitted", "book_not_permitted", "strategy"),
    # N125 (Florence 2026-11-20): the entry leg became a market order and these two guards came with it.
    # The collar is a merit judgement about THIS price (strategy); the hours assert is a venue fact the
    # operator can fix by waiting, so it joins the infrastructure class beside the evidence window.
    ("entry_drift_beyond_collar", "entry_drift_beyond_collar", "strategy"),
    ("adverse_drift_toward_stop", "R1", "strategy"),
    ("market_entry_outside_regular_hours", "market_entry_outside_regular_hours", "infrastructure"),
]


class GateBatchError(Exception):
    """A batch that must not be trusted. `code` is machine-readable so the shard can cite it."""

    def __init__(self, message, code=EVIDENCE_TOKEN):
        Exception.__init__(self, message)
        self.code = code


# ---------------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------------

def money(value):
    return compliance.decimal(value)


def iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def parse(value):
    return compliance.timestamp(value)


def now_utc():
    return datetime.now(UTC)


def bare(value):
    return capacity._ticker(value)


def plan_sha256(plan):
    body = {key: value for key, value in plan.items() if key != "plan_sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def signal_bar_et(doc):
    """The bar clock the queue holds against, ET-aware: `capacity.py` subtracts it from `now`, so a
    naive string would raise instead of displacing."""
    key = doc.get("signal_bar_time_key_ms")
    if isinstance(key, (int, float)) and key:
        return datetime.fromtimestamp(float(key) / 1000.0, UTC).astimezone(ET)
    text = doc.get("signal_bar_et")
    if text:
        try:
            parsed = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed.replace(tzinfo=ET) if parsed.tzinfo is None else parsed.astimezone(ET)
    return None


def require_number(row, key):
    value = row.get(key)
    try:
        amount = compliance.decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        raise GateBatchError("candidate %s carries %s=%r, which is not a number"
                             % (row.get("symbol"), key, value), "malformed_candidates")
    if amount <= 0:
        raise GateBatchError("candidate %s carries %s=%s, which is not positive"
                             % (row.get("symbol"), key, amount), "malformed_candidates")
    return amount


def order_ticket(row):
    """What a passing candidate's executor needs to PLACE, printed on the decide stdout so its next action is the
    order. 2026-11-20 11:00 ET, DELL: the verdict printed only 'PASS', the executor opened the shard to find
    `approved_order`, looked at the wrong key, spent ~50 s and lapsed the 30 s approval-to-order bound (a whole
    second evidence round). Everything below is copied from the row, nothing is computed here."""
    if not row.get("dispatchable") or not row.get("approved_order"):
        return {}
    legs = row.get("legs") or {}
    return {"approved_order": row["approved_order"],
            "target_limit": (legs.get("target") or {}).get("price"),
            "stop_trigger": (legs.get("stop") or {}).get("trigger"),
            "next_action": "place approved_order with sim_trade_input_order NOW, in your very next turn; the 30 s "
                           "approval-to-order bound runs from this verdict; read no shard first"}


def build_plan(doc, params, captured_at=None, history_start=None, account_id=None, held=None, half=None, half_symbols=None):
    """-> the exact call list of ONE batched evidence turn, plus what each answer must pair to.

    The capacity read is asked for at `sizing.placement_plan`'s entry price, which is tick-quantised
    from the scan's entry/stop/target alone and carries no spread term — that is what makes the whole
    batch fetchable before any live read exists. `captured_at` is stamped here, immediately before the
    oldest call, exactly as ground rule 15 requires, and is never edited afterwards.
    """
    rows = doc.get("candidates")
    if not isinstance(rows, list):
        raise GateBatchError("the candidates file carries no candidates list", "malformed_candidates")
    if not rows:
        # An empty list is a NO-SIGNAL TICK, the normal outcome of a scan that found nothing (the lead's
        # own word for it), not a broken input: the loop below plans zero broker calls and decide reports
        # zero verdicts, so nothing is fetched, published or handed off and no reject row is invented for
        # a candidate that does not exist. The shape of the file is still refused above.
        pass
    when = parse(captured_at) if captured_at else now_utc()
    account = str(account_id or params.get("sim_account_id") or "")
    if not account:
        raise GateBatchError("pam_params.csv carries no sim_account_id", "malformed_params")
    lookback = timedelta(hours=float(params["quota_lookback_hours"]))
    begin = parse(history_start) if history_start else when - lookback - timedelta(hours=1)
    if begin > when - lookback:
        raise GateBatchError("history_start %s would not cover the %s h quota lookback"
                             % (iso(begin), params["quota_lookback_hours"]), "malformed_candidates")
    planned, codes, dropped = [], [], []
    for row in rows:
        code = compliance.symbol(row.get("symbol"))
        # One candidate per symbol, whoever wrote the file: a symbol twice plans identical capacity and order-book
        # calls whose answers cannot be told apart (2026-11-20 10:30 tick, UNH: unpairable by mtime AND by name, and the
        # twin order-book answers disagreed). The first row is gated; the twin is recorded in the plan, never silent.
        if code in codes:
            dropped.append({"symbol": code, "setup_class": row.get("setup_class"),
                            "direction": row.get("direction"), "why": "duplicate_symbol"})
            continue
        direction = str(row.get("direction") or "").strip().lower()
        if direction not in ("long", "short"):
            raise GateBatchError("candidate %s carries direction=%r" % (code, row.get("direction")),
                                 "malformed_candidates")
        entry = require_number(row, "entry")
        stop = require_number(row, "stop")
        target = require_number(row, "target")
        atr20 = require_number(row, "atr20")
        legs = sizing.placement_plan(params, direction, entry, stop, target)
        quantity = row.get("preliminary_quantity") or row.get("quantity") or 0
        codes.append(code)
        planned.append({"symbol": code, "ticker": bare(code), "direction": direction,
                        "setup_class": row.get("setup_class") or "",
                        "book": str(row.get("book") or "").strip().lower(),
                        "entry": str(entry), "stop": str(stop), "target": str(target),
                        "atr20": str(atr20), "quantity": int(quantity or 0),
                        "entry_order_type": sizing.entry_order_type(params),
                        # N125 (Florence 2026-11-20): a market leg places no price, so this stays the
                        # on-grid estimate the plan could compute before the tape was touched. It is
                        # numeric in BOTH arms, because every notional and validation reader below treats
                        # it as a number; the compliance-side reference is the live ask/bid, not this.
                        "entry_place": str(sizing.fill_price(legs)),
                        "stop_trigger": str(legs["stop"]["trigger"]),
                        "target_place": str(legs["target"]["price"]),
                        "legs_flags": legs.get("flags", []),
                        "signal_bar_time_key_ms": row.get("signal_bar_time_key_ms"),
                        "lp_verified": row.get("lp_verified"), "lp_level": row.get("lp_level"),
                        "lp_source": row.get("lp_source"),
                        "lp_distance_atr": row.get("lp_distance_atr"),
                        "trend_state": row.get("trend_state"),
                        "target_atr_distance": str(abs(target - entry) / atr20) if atr20 else None,
                        "scan_notional": row.get("notional"), "rationale": row.get("rationale")})
    calls = [{"tool": "sim_trade_cash_info", "args": {"acc_id": account}},
             {"tool": "sim_trade_position_list", "args": {"acc_id": account, "market": MARKET}},
             {"tool": "sim_trade_history_order_list",
              "args": {"acc_id": account, "market": MARKET,
                       "time_begin": int(begin.timestamp() * 1000000),
                       "time_end": int(when.timestamp() * 1000000), "next_key": ""}},
             # `held`: every symbol with an open position or a resting order, from the lead's own book read. The
             # plan is stamped before the book is known to this script, and decide refuses ("no quote row for
             # US.META") when a held name is missing, which cost a whole attempt at the 2026-11-20 12:00 ET tick.
             {"tool": "quote_market_snapshot",
              "args": {"code_list": sorted(set(codes) | {compliance.symbol(c) for c in (held or [])})}}]
    if not codes:
        # A no-signal tick has nothing to price, so it needs no broker read at all - not an empty
        # `code_list` snapshot, and not an account batch whose answer no check will ever read. The role
        # spends zero turns on evidence and `decide` writes the empty shard.
        calls = []
    calls.extend({"tool": "quote_order_book", "args": {"code": row["symbol"], "num": 1}}
                 for row in planned)
    calls.extend({"tool": "sim_trade_max_buy_sell", "args": capacity_probe(account, row)}
                 for row in planned)
    bar = signal_bar_et(doc)
    plan = {"schema": 1, "produced_by": "gate_batch", "phase": "plan",
            "tick_label": doc.get("tick_label") or "gate",
            "et_session_date": doc.get("et_session_date") or when.astimezone(ET).date().isoformat(),
            "signal_bar_et": iso(bar) if bar else None,
            "signal_bar_time_key_ms": doc.get("signal_bar_time_key_ms"),
            "captured_at": iso(when), "history_start": iso(begin),
            "account_id": account, "market": MARKET,
            "compliance_max_age_seconds": params["compliance_max_age_seconds"],
            "candidates": planned, "duplicate_symbols_dropped": dropped, "calls": calls,
            "half": half, "half_symbols": sorted(half_symbols) if half_symbols else [],
            "held_symbols": sorted(held or []),
            "evidence_rules": [
                "captured_at is stamped by this plan, immediately before the oldest call below; never "
                "edit it afterwards",
                "issue every call in `calls` in one turn, in the order listed",
                "sim_trade_max_buy_sell answers carry no symbol echo, so pairing is positional: the "
                "Nth answer file by mtime belongs to the Nth candidate; a shortfall is read as the "
                "tail calls having failed",
                "quote_order_book answers are merged by code",
                "fetch every order-history page until pagination.has_more is false",
                "if a held or pending name has no quote row, decide asks for exactly those codes and "
                "this attempt buys nothing"]}
    plan["plan_sha256"] = plan_sha256(plan)
    return plan


def validate_plan(plan):
    if not isinstance(plan, dict):
        raise GateBatchError("the plan file is not an object", "malformed_plan")
    if "plan_sha256" not in plan or plan["plan_sha256"] != plan_sha256(plan):
        raise GateBatchError("the plan signature does not match its contents: a plan is immutable "
                             "once written, so regenerate it instead of editing it", "malformed_plan")
    for key in ("captured_at", "history_start", "candidates", "calls", "tick_label"):
        if key not in plan:
            raise GateBatchError("the plan carries no %s" % key, "malformed_plan")
    rows = plan["candidates"]
    if not isinstance(rows, list):
        raise GateBatchError("the plan carries no candidates list, so this tick would silently gate "
                             "nothing: point --plan at the plan of THIS tick's scan file",
                             "malformed_plan")
    if not rows and plan.get("calls"):
        raise GateBatchError("the plan names no candidate but still demands broker calls, so it is not "
                             "the plan this scan file produced: regenerate it rather than reuse one",
                             "malformed_plan")
    for row in rows:
        for key in ("entry", "stop", "target", "atr20", "entry_place"):
            require_number(row, key)
        if str(row.get("direction")) not in ("long", "short"):
            raise GateBatchError("plan candidate %s has direction=%r"
                                 % (row.get("symbol"), row.get("direction")), "malformed_plan")
    return plan


def read_plan(path):
    with open(path) as handle:
        return validate_plan(json.load(handle))


# ---------------------------------------------------------------------------------
# evidence
# ---------------------------------------------------------------------------------

def classify(doc):
    """Which broker answer this is, from its shape rather than its filename."""
    if not isinstance(doc, dict):
        return None
    data = doc.get("data")
    if isinstance(data, dict):
        if "total_asset" in data and "balance" in data:
            return "cash"
        if "positions" in data:
            return "positions"
        if "orders" in data:
            return "orders"
        if "snapshot_list" in data:
            return "quotes"
        if "max_cash_buy_qty_round_lot" in data or "max_sell_short_qty" in data:
            return "capacity"
    if isinstance(data, list) and data and isinstance(data[0], dict) and "books" in data[0]:
        return "order_book"
    return None


def resolve_payload(target):
    """(label, doc) for a file, glob, inline JSON or a harness pointer — the same resolution
    `scan_slice` uses, with its kline-only filter skipped. A pattern that matches no file yields
    nothing rather than an error, so the caller's "no payload at all" refusal still fires."""
    if isinstance(target, str) and any(char in target for char in "*?["):
        return [(path, doc) for path in scan_slice._expand(target)
                for label, doc in scan_slice.resolve_pointers(path) if doc is not None]
    return [(label, doc) for label, doc in scan_slice.resolve_pointers(target) if doc is not None]


def harvest_dirs(extra=None):
    roots = list(scan_slice.HARVEST_DIRS) + list(extra or [])
    out = []
    for pattern in roots:
        out.extend(scan_slice._expand(pattern))
    return out


def auto_harvest(extra_dirs=None):
    """Answer files this sandbox left behind, oldest first, so positional pairing means call order."""
    found = []
    for root in harvest_dirs(extra_dirs):
        if not os.path.isdir(root):
            continue
        for path in glob.glob(os.path.join(root, HARVEST_TOOL_PREFIX + "*")):
            try:
                with open(path) as handle:
                    doc = json.load(handle)
            except (OSError, ValueError):
                continue
            if classify(doc):
                found.append((path, doc))
    return sorted(found, key=lambda item: (os.path.getmtime(item[0]), item[0]))


def pair_capacity_by_name(codes, files):
    """File names in candidate order when EACH capacity answer file names exactly one distinct candidate, else None.

    `sim_trade_max_buy_sell` answers carry no symbol, so the only honest attribution is one the lead states
    itself in the file name. The ticker must appear as a whole token (`AVGO` in `07_max_buy_sell_AVGO.json`,
    not inside `AVGOX`); anything not exactly one-to-one returns None and the mtime logic decides.
    """
    if not codes or len(files) != len(codes):
        return None

    def norm(text):
        return "_" + re.sub(r"[^A-Z0-9]+", "_", text.upper()).strip("_") + "_"

    tickers = {code: norm(code.split(".", 1)[-1]) for code in codes}
    hits = {}
    for name in files:
        stem = norm(os.path.splitext(name)[0])
        matched = [code for code, tick in tickers.items() if tick in stem]
        if len(matched) != 1:
            return None
        hits[name] = matched[0]
    if len(set(hits.values())) != len(codes):
        return None
    by_code = {code: name for name, code in hits.items()}
    return [by_code[code] for code in codes]


def gather_evidence(plan, docs, params, universe):
    """-> evidence dict + pairing audit + the codes whose quote is missing.

    Fails closed loudly where the answer cannot be attributed: `sim_trade_max_buy_sell` echoes no
    symbol, so a pairing that cannot be recovered buys nothing rather than approving a size the broker
    never quoted for that name.
    """
    captured = parse(plan["captured_at"])
    items = []
    for source in docs:
        path, doc = source
        kind = classify(doc)
        if kind is None:
            continue
        stamp = os.path.getmtime(path) if isinstance(path, str) and os.path.exists(path) else None
        items.append((kind, path, stamp, doc))
    stale = sorted({os.path.basename(str(path)) for kind, path, stamp, doc in items
                    if stamp is not None and stamp + 1.0 < captured.timestamp()})
    usable = [item for item in items if os.path.basename(str(item[1])) not in stale]
    by_kind = {}
    for kind, path, stamp, doc in usable:
        by_kind.setdefault(kind, []).append((stamp if stamp is not None else 0.0, str(path), doc))
    for rows in by_kind.values():
        rows.sort(key=lambda item: (item[0], item[1]))

    def single(kind):
        rows = by_kind.get(kind) or []
        if not rows:
            missing.append(kind)
            return {"ret_code": -1, "ret_msg": "gate_batch: no %s answer reached this batch" % kind,
                    "data": {}}
        return rows[-1][2]

    missing = []
    evidence = {"captured_at": iso(captured), "cash": single("cash"),
                "positions": single("positions"), "quotes": None,
                "order_pages": [doc for _, _, doc in by_kind.get("orders") or []],
                "order_books": {}, "capacity_answers": [],
                "sources": [{"kind": kind, "count": len(rows),
                             "files": [os.path.basename(path) for _, path, _ in rows]}
                            for kind, rows in sorted(by_kind.items())],
                "rejected_before_captured": stale, "stale_answers": stale,
                "missing": missing, "notes": []}
    if not evidence["order_pages"]:
        missing.append("orders")
    if not "quotes" in by_kind:
        missing.append("quotes")
    quoted = {}
    for _, path, doc in by_kind.get("quotes") or []:
        for row in (doc.get("data") or {}).get("snapshot_list") or []:
            quoted[compliance.symbol(row["code"])] = row
    evidence["quotes"] = {"ret_code": 0, "ret_msg": "success",
                          "data": {"snapshot_list": [quoted[code] for code in sorted(quoted)]}}
    for _, path, doc in by_kind.get("order_book") or []:
        for row in doc.get("data") or []:
            code = compliance.symbol(row["code"])
            envelope = evidence["order_books"].setdefault(
                code, {"ret_code": doc.get("ret_code", 0), "ret_msg": doc.get("ret_msg", "success"),
                       "data": []})
            envelope["data"].append(row)
    codes = [row["symbol"] for row in plan["candidates"]]
    answers = [doc for _, _, doc in by_kind.get("capacity") or []]
    files = [os.path.basename(path) for _, path, _ in by_kind.get("capacity") or []]
    stamps = [stamp for stamp, _, _ in by_kind.get("capacity") or []]
    pairing = {"mode": "positional", "answers": files}
    named = pair_capacity_by_name(codes, files)
    if named is not None:
        # N132: when every capacity answer file names exactly one candidate (`..._max_buy_sell_AVGO.json`),
        # the name is the pairing. The 2026-11-20 dry run saved both answers in one shell command, got one
        # mtime for both, and the gate (correctly) refused: a lead that follows the same habit live would
        # lose every two-candidate tick. mtime stays the fallback for unnamed files.
        order = [files.index(name) for name in named]
        answers = [answers[i] for i in order]
        stamps = [stamps[i] for i in order]
        files = [files[i] for i in order]
        by_kind["capacity"] = [by_kind["capacity"][i] for i in order]
        pairing = {"mode": "by_name", "answers": files}
        pairing["audit"] = [{"symbol": code, "file": name, "paired_by": "file name"}
                            for code, name in zip(codes, files)]
    elif len(answers) > len(codes):
        pairing["mode"] = "ambiguous"
        pairing["why"] = "%d capacity answers for %d candidates: the surplus cannot be attributed, " \
                         "and a wrong pairing approves a size the broker never quoted" \
                         % (len(answers), len(codes))
    elif len(set(stamps)) < len(stamps):
        pairing["mode"] = "ambiguous"
        pairing["why"] = "two capacity answers share one mtime, so the call order cannot be recovered"
    elif len(answers) < len(codes):
        pairing["mode"] = "incomplete"
        pairing["unpaired"] = codes[len(answers):]
        pairing["why"] = "%d of %d capacity answers arrived; the tail of the call list is read as " \
                        "unanswered" % (len(answers), len(codes))
    else:
        pairing["audit"] = [{"symbol": code, "file": name,
                             "mtime": iso(datetime.fromtimestamp(stamp, UTC))}
                            for code, name, stamp in zip(codes, files, stamps)]
    evidence["capacity_pairing"] = pairing["mode"]
    evidence["capacity_answers"] = [doc for _, _, doc in by_kind.get("capacity") or []]
    evidence["capacity_audit"] = pairing.get("audit") or [{"why": pairing.get("why", "")}]
    evidence["capacity_unpaired"] = pairing.get("unpaired") or []
    evidence["capacity_why"] = pairing.get("why") or ""
    # A held or pending name needs a quote row before compliance can price the book. This is a
    # diagnostic only — the authority still derives the exposure itself — so it can demand a fetch and
    # can never soften a refusal.
    need = set()
    for row in (evidence["positions"].get("data") or {}).get("positions") or []:
        if money(row["qty"]) != 0:
            need.add(compliance.symbol(row["symbol"]))
    for page in evidence["order_pages"]:
        for row in (page.get("data") or {}).get("orders") or []:
            if int(row["status"]) not in (4, 5) and money(row["cum_qty"]) < money(row["qty"]):
                need.add(compliance.symbol(row["symbol"]))
    need.update(codes)
    evidence["missing_quote_codes"] = sorted(need - set(quoted))
    return evidence


# ---------------------------------------------------------------------------------
# snapshots
# ---------------------------------------------------------------------------------

def entry_mode(row):
    """N125 (Florence 2026-11-20): which entry leg this candidate was planned for, read off the plan row.

    `entry_order_type` in pam_params.csv is the whole switch and its default is `market`, so a row written
    before the field existed is read as the decision rather than silently rolling back. `limit` restores
    the priced, resting entry exactly as the 19 Nov record had it. The key carries the params row's own
    name: `entry_style` already means something else in this repo (W-daily's L/M shadow marker), and one
    spelling must not mean two things in the log vocabulary.
    """
    mode = str(row.get("entry_order_type") or "").strip().lower()
    return mode if mode in sizing.ENTRY_ORDER_TYPES else sizing.DEFAULT_ENTRY_ORDER_TYPE


def capacity_probe(account, row, market=MARKET):
    """`sim_trade_max_buy_sell` arguments in the shape of the candidate's own entry leg.

    A limit is probed at the price it will rest at, because compliance cross-checks that equality — which
    is how a positional mispairing becomes visible instead of expensive. A market order names no price and
    neither does its probe, so the answer is about the order actually being sent.
    """
    mode = entry_mode(row)
    args = {"acc_id": str(account), "market": int(market), "symbol": row["symbol"],
            "order_type": sizing.ENTRY_ORDER_TYPES[mode]}
    if mode == "limit":
        args["price"] = str(row["entry_place"])
    return args


def candidate_from_plan(row, quantity=None):
    return {"symbol": row["symbol"], "direction": row["direction"],
            "order_type": sizing.ENTRY_ORDER_TYPES[entry_mode(row)],
            "quantity": str(int(row["quantity"] if quantity is None else quantity)),
            "entry": str(row["entry"]), "stop": str(row["stop"]), "target": str(row["target"]),
            "atr20": str(row["atr20"]), "book": row["book"]}


def build_snapshot(row, evidence, history_start, captured_at, account_id, market=MARKET):
    """One compliance-shaped snapshot from the answers this batch actually got.

    `order_book` is the per-code envelope (compliance filters one merged answer by code, so the same
    fresh answer serves every candidate), `capacity` is the positionally paired answer, and
    `capacity_request` is the call that produced it — compliance refuses unless that request matches
    the placeable entry, which is how a mispairing becomes visible instead of expensive.
    """
    code = row["symbol"]
    book = evidence["order_books"].get(code) or \
        {"ret_code": -1, "ret_msg": "no order book answer for %s" % code, "data": []}
    answer = row.get("capacity_answer") or \
        {"ret_code": -1, "ret_msg": "no capacity answer for %s" % code, "data": {}}
    return {"account_id": str(account_id), "market": int(market),
            "captured_at": str(captured_at), "history_start": str(history_start),
            "cash": evidence["cash"], "positions": evidence["positions"],
            "order_pages": evidence["order_pages"], "quotes": evidence["quotes"],
            "order_book": book, "capacity": answer,
            "capacity_request": capacity_probe(account_id, row, market),
            "candidate": candidate_from_plan(row)}


def recorded_evidence(snapshot):
    """Split a published snapshot back into the raw answers a batch would have received."""
    codes = set()
    rows = (snapshot["quotes"].get("data") or {}).get("snapshot_list") or []
    for row in rows:
        codes.add(compliance.symbol(row["code"]))
    books = {}
    for row in snapshot["order_book"].get("data") or []:
        code = compliance.symbol(row["code"])
        codes.add(code)
        envelope = books.setdefault(code, {"ret_code": snapshot["order_book"].get("ret_code", 0),
                                           "ret_msg": snapshot["order_book"].get("ret_msg", "success"),
                                           "data": []})
        envelope["data"].append(row)
    capacity_envelope = {"ret_code": snapshot["capacity"].get("ret_code", 0),
                         "ret_msg": snapshot["capacity"].get("ret_msg", "success"),
                         "data": snapshot["capacity"]["data"]}
    return {"cash": snapshot["cash"], "positions": snapshot["positions"],
            "quotes": snapshot["quotes"], "order_pages": snapshot["order_pages"],
            "order_books": books,
            "capacity": {code: dict(capacity_envelope) for code in codes},
            "capacity_answers": [snapshot["capacity"]], "missing_quote_codes": [],
            "rejected_before_captured": [], "notes": []}


def snapshot_from_recorded(snapshot):
    """Rebuild a published snapshot from its own evidence, so the builder's shape is proved against
    bytes the checker really read."""
    if "candidate" not in snapshot or "capacity_request" not in snapshot:
        raise GateBatchError("the recorded %s carries no candidate: a MONITOR/RECONCILE/REPORT "
                             "snapshot has no entry evidence to rebuild"
                             % snapshot.get("kind", "snapshot"), "not_an_entry_snapshot")
    candidate, request = snapshot["candidate"], snapshot["capacity_request"]
    # N125: rebuild the leg shape the published evidence describes, so a replay of a limit-era snapshot
    # reproduces the limit-era bytes and a market-era one reproduces the market-era probe.
    mode = ("limit" if int(candidate.get("order_type") or 0) == sizing.ENTRY_ORDER_TYPES["limit"]
            else "market")
    row = {"symbol": compliance.symbol(candidate["symbol"]), "ticker": bare(candidate["symbol"]),
           "direction": candidate["direction"], "setup_class": "", "entry_order_type": mode,
           "book": str(candidate.get("book") or "").strip().lower(),
           "entry": candidate["entry"], "stop": candidate["stop"], "target": candidate["target"],
           "atr20": candidate["atr20"], "quantity": int(candidate["quantity"]),
           "entry_place": request.get("price") or candidate["entry"],
           "capacity_answer": snapshot["capacity"]}
    return build_snapshot(row, recorded_evidence(snapshot), snapshot["history_start"],
                          snapshot["captured_at"], snapshot["account_id"], snapshot["market"])


def load_universe(path=None):
    with open(str(path or compliance.UNIVERSE), newline="") as handle:
        return {row["moomoo_symbol"] for row in csv.DictReader(handle)}


def replay_snapshot(snapshot, params, now=None, records=None, events=None, universe=None,
                    calendar=None):
    """The authority's own answer for one published snapshot — the yardstick every batch verdict is
    compared against in `test_gate_batch.py`."""
    return compliance.check(snapshot, params, calendar or compliance.read_calendar(
        str(compliance.CALENDAR)), universe if universe is not None else load_universe(),
        now or now_utc(), "entry", list(records or []), blackout_events=events)


# ---------------------------------------------------------------------------------
# decide
# ---------------------------------------------------------------------------------

def classify_reasons(reasons):
    tokens, classes = [], set()
    for reason in reasons or []:
        matched = None
        for needle, token, kind in REASON_TOKENS:
            if needle in reason:
                matched = (token, kind)
                break
        if matched is None:
            matched = ((reason.split(":", 1)[0].strip() or "compliance_reject"), "unclassified")
        if matched[0] not in tokens:
            tokens.append(matched[0])
        classes.add(matched[1])
    for kind in ("broker", "infrastructure", "strategy"):
        if kind in classes:
            return " + ".join(tokens), kind
    return " + ".join(tokens) or "compliance_reject", "unclassified"


def base_row(row_plan, evidence=None):
    return {"symbol": row_plan["symbol"], "ticker": row_plan["ticker"],
            "setup_class": row_plan.get("setup_class") or "", "book": row_plan.get("book") or "",
            "direction": row_plan["direction"], "entry": row_plan["entry"],
            "stop": row_plan["stop"], "target": row_plan["target"], "atr20": row_plan["atr20"],
            "quantity": row_plan.get("quantity"), "entry_place": row_plan.get("entry_place"),
            "lp_verified": row_plan.get("lp_verified"), "lp_level": row_plan.get("lp_level"),
            "lp_source": row_plan.get("lp_source"), "lp_distance_atr": row_plan.get("lp_distance_atr"),
            "trend_state": row_plan.get("trend_state"),
            "target_atr_distance": row_plan.get("target_atr_distance"),
            "signal_bar_time_key_ms": row_plan.get("signal_bar_time_key_ms"),
            "compliance_pass": False, "reject_reasons": [], "class": "infrastructure",
            "rule_ref": EVIDENCE_TOKEN, "compliance": {}, "sizing": {}, "drawdown": {},
            "clock": {}, "blackout": {}, "friction": {}, "diagnostic": {}, "live_evidence": {},
            "approved_order": None, "notional": "0", "fees": "0", "dispatchable": False,
            "displaced": False, "published": False, "expired_at_check": False,
            "valid_until": None, "snapshot_path": None, "snapshot_sha256": None,
            "observation_persisted": False, "reason_if_rejected": "", "gate_results": ""}


def outcome_row(plan_row, out):
    out = out or {}
    reasons = list(out.get("reject_reasons") or [])
    rule_ref, kind = classify_reasons(reasons)
    sizing_out = out.get("sizing") or {}
    row = base_row(plan_row)
    row.update({"compliance_pass": bool(out.get("pass")), "reject_reasons": reasons,
                "class": kind, "rule_ref": rule_ref if reasons else "",
                "compliance": {key: out.get(key) for key in
                               ("pass", "reject_reasons", "approved_order", "valid_until", "nav",
                                "close_order_slots", "pending_orders", "executed_orders_lookback",
                                "open_positions", "open_symbols", "snapshot_sha256",
                                "captured_at")},
                "sizing": {key: (str(value) if isinstance(value, Decimal) else value)
                           for key, value in sizing_out.items()
                           if key in ("size", "notional", "risk_realized", "risk_intended", "pass",
                                      "flags", "per_name_cap_remaining")},
                "legs": sizing_out.get("legs"),
                "drawdown": out.get("drawdown") or {}, "clock": out.get("clock") or {},
                "blackout": out.get("blackout") or {}, "friction": out.get("friction") or {},
                "approved_order": out.get("approved_order"),
                "notional": str(sizing_out.get("notional") or 0),
                "fees": str((out.get("friction") or {}).get("estimated_fees") or 0),
                "valid_until": out.get("valid_until"),
                "snapshot_sha256": out.get("snapshot_sha256"),
                "observation_persisted": bool((out.get("drawdown") or {}).get(
                    "observation_persisted"))})
    return row


def live_evidence(plan_row, evidence, params):
    """What the tape said, kept beside the verdict: `entry_vs_last_pct` is the `tape_dislocation`
    number the gate shard used to report by hand."""
    quoted = {compliance.symbol(row["code"]): row for row in
              (evidence["quotes"].get("data") or {}).get("snapshot_list") or []}
    quote = quoted.get(plan_row["symbol"]) or {}
    best_bid = best_ask = None
    times = []
    for entry in (evidence["order_books"].get(plan_row["symbol"]) or {}).get("data") or []:
        for level in entry.get("books") or []:
            if level.get("exchange_data_time_ms") is not None:
                times.append(level["exchange_data_time_ms"])
            if level.get("bid_list"):
                best_bid = level["bid_list"][0]["price"]
            if level.get("ask_list"):
                best_ask = level["ask_list"][0]["price"]
    last = quote.get("last_price")
    out = {"quote_last_price": last, "order_book_best_bid": best_bid, "order_book_best_ask": best_ask,
           "exchange_data_time_ms": sorted(times, reverse=True)[:4],
           "quote_update_time_ms": quote.get("update_time"), "sec_status": quote.get("sec_status"),
           "suspension": quote.get("suspension"), "total_market_val": quote.get("total_market_val"),
           "capacity": (plan_row.get("capacity_answer") or {}).get("data"),
           "capture_source": "gate_batch: " + ",".join(ANSWER_TOOLS),
           "friction_spread_used": None, "entry_vs_last_pct": None}
    if last:
        out["entry_vs_last_pct"] = round(abs(float(plan_row["entry"]) - float(last))
                                         / float(last) * 100, 3)
        if best_bid is not None and best_ask is not None:
            out["friction_spread_used"] = float(best_ask) - float(best_bid)
    return out


def half_symbols(slice_file, half, leads=2):
    """Symbols of one half of the frozen slice (A = first half by rank, B = the rest); None when not in half mode."""
    if not half or not slice_file:
        return None
    codes = scan_slice.read_slice(slice_file)
    return set(scan_slice.half_of(codes, half, leads))


def slots_free_for(plan, params):
    """Slots this half still has: pipeline_slots minus the open or resting names that belong to it. None = no
    slot limit (single-lead mode, or an executor's one-symbol re-gate)."""
    slots = int(float(params.get("pipeline_slots") or 0))
    if not slots or not plan.get("half"):
        return None
    mine = set(plan.get("half_symbols") or [])
    used = len({compliance.symbol(s) for s in plan.get("held_symbols") or []} & {compliance.symbol(s) for s in mine})
    return max(0, slots - used)


def capacity_walk(rows, params, nav, evidence, slots_free=None):
    """The basket compliance cannot see: each entry was approved against the book as it stood, so the
    batch adds them one at a time in the scan's own order and displaces the tail.

    It only ever REDUCES the dispatch set — `test_gate_batch` asserts the prefix property. Tokens are
    §2.4's: `displaced` now, one `no_capacity` row when `capacity_hold_bars` fires pass (`capacity.py`).
    """
    cash_floor = money(params["cash_floor"])
    max_orders = int(params["contest_max_orders"])
    reserve = int(params["new_trade_order_reserve"])
    name_cap = min(money(params["max_per_name_usd"]),
                   money(params["contest_name_fraction"]) * money(params["contest_initial_capital"]),
                   money(params["contest_name_fraction"]) * nav)
    slot_pct = params.get("slot_pct_nav")
    if slot_pct not in (None, ""):
        name_cap = min(name_cap, money(slot_pct) * nav / 100)
    executed = int(evidence.get("quota_executed") or 0)
    pending = int(evidence.get("quota_pending") or 0)
    positions = int(evidence.get("quota_positions") or 0)
    budget = nav - cash_floor
    spent = Decimal(0)
    per_ticker, tickers, notes = {}, set(), []
    for row in rows:
        if not row["compliance_pass"] or not row["approved_order"] or not row["dispatchable"]:
            continue
        notional = money(row["notional"]) or (money(row["quantity"]) * money(row["entry_place"]))
        ceiling = None
        # Only ceilings the deployed rules already state, applied to the basket instead of to the flat
        # book: R8's $5,000 cash buffer, R3's 100% of NAV, R6's per-name cap and the order-slot
        # reserve. R7 needs no clause here — with the per-name cap at $35,000, exceeding $70,000 gross
        # requires three names, exactly as CONTEST_PLAN says it is implied rather than enforced.
        if slots_free is not None and len(tickers) >= slots_free:
            ceiling = "slots"
        elif spent + notional > budget:
            ceiling = "R8"
        elif spent + notional > nav:
            ceiling = "R3"
        elif per_ticker.get(row["ticker"], Decimal(0)) + notional > name_cap:
            ceiling = "R6"
        elif executed + pending + positions + len(tickers) + 1 + reserve > max_orders:
            ceiling = "order_ceiling"
        if ceiling:
            row["displaced"] = True
            row["dispatchable"] = False
            row["capacity_ceiling"] = ceiling
            row["approved_order"] = None
            row["rule_ref"] = DISPLACED_TOKEN
            row["class"] = "infrastructure"
            row["reason_if_rejected"] = "reject: %s - %s ceiling spent by this batch: basket %s + %s " \
                                        "= %s against %s available (this bullet passed compliance " \
                                        "against the book as it stood, so it is displaced, not vetoed" \
                                        " — D9/§2.4)" % (CAPACITY_TOKEN, ceiling, spent, notional,
                                                         spent + notional, budget)
            notes.append({"symbol": row["symbol"], "ceiling": ceiling,
                          "basket_before": str(spent), "notional": str(notional)})
            continue
        spent += notional
        per_ticker[row["ticker"]] = per_ticker.get(row["ticker"], Decimal(0)) + notional
        tickers.add(row["ticker"])
        row["basket_notional_before"] = str(spent - notional)
        row["basket_notional_after"] = str(spent)
    return {"budget": str(budget), "spent": str(spent), "nav": str(nav),
            "per_ticker_cap": str(name_cap), "tickers": sorted(tickers), "displaced": notes}


def ledger_row(row, now):
    """One §4 row per candidate, rejects included (N52). The gate places nothing, so the executor's
    columns stay empty, and `rule_ref` carries the token while the mechanism stays in
    `reason_if_rejected` (§"Reject vocabulary": the class rides in `rule_ref`, not in prose)."""
    reasons = [str(reason)[:300] for reason in row["reject_reasons"]]
    entry, stop, target = money(row["entry"]), money(row["stop"]), money(row["target"])
    risk = abs(entry - stop)
    verdict = "P" if row["dispatchable"] else ("clamp" if row["displaced"] else "F")
    gate = ["compliance %s(%s)" % ("P" if row["compliance_pass"] else "F",
                                   "approved" if row["compliance_pass"] else "|".join(reasons)[:160]),
            "sizing %s" % ("F" if row["sizing"].get("pass") is False else "P"),
            "basket %s" % ("P" if not row["displaced"] else "F(%s)" % row.get("capacity_ceiling", "")),
            "book %s(%s)" % ("P" if row["book"] else "n-a", row["book"] or ""),
            "dispatch %s" % verdict]
    return {"ts": iso(now), "ticker": row["ticker"], "tf": "M15",
            "setup_class": row["setup_class"] or "", "book": row["book"] or "",
            "signal_bar": str(row.get("signal_bar_time_key_ms") or ""),
            "entry": str(row["entry"]), "stop": str(row["stop"]), "target": str(row["target"]),
            "RR": str(round(float(abs(target - entry) / risk), 3)) if risk else "",
            "size": "", "notional": "", "risk_intended": "", "risk_realized": "",
            "gate_results": "|".join(gate), "order_id": "", "fill_price": "", "exit_price": "",
            "exit_reason": "", "R_realized": "", "pf_contrib": "",
            "reason_if_rejected": row["reason_if_rejected"] or " | ".join(reasons) or
            ("PASS - approved_order emitted, not placed by the gate" if row["dispatchable"] else ""),
            "rule_ref": row["rule_ref"] or ("compliance_pass" if row["dispatchable"] else "")}


def transport_publish(kind, stage, clone, day, label, rel_paths, subject, runner=None,
                      drop_snapshots=0):
    """One push for the whole batch, then one refetch. Returns (log, ok).

    `none` exists for offline replays and the test suite; the cloud path is `pam_state.sh`, and any
    result that is not PUSHED/NO_LOCAL_CHANGES followed by FETCHED is a hard refusal for the
    candidates whose evidence did not land (ground rule 15 step 3). Nothing here ever resets, rebases
    by hand or writes to a staging journal to obtain an approval.
    """
    if kind in ("none", "stub-none"):
        return ["transport %s: nothing published, so this batch cannot be dispatched" % kind], False
    if kind == "pam_state.sh":
        script = os.environ.get("PAM_STATE", "/data/workspace/pam_state.sh")
        run = runner or (lambda argv, cwd: subprocess.run(argv, cwd=cwd, capture_output=True,
                                                          text=True, timeout=180))
        got = run(["sh", script, day, label, subject] + list(rel_paths), clone)
        log = ["push: %s %s" % ((got.stdout or "").strip(), (got.stderr or "").strip())]
        if got.returncode or not ("PUSHED" in got.stdout or "NO_LOCAL_CHANGES" in got.stdout):
            return log, False
        got = run(["sh", script, "--fetch-only"], clone)
        log.append("fetch: %s %s" % ((got.stdout or "").strip(), (got.stderr or "").strip()))
        return log, bool(got.returncode == 0 and "FETCHED" in got.stdout)
    ok = kind in ("stub-ok", "stub-drop-one")
    shutil.copytree(os.path.join(stage, "cloud", "state", "risk"),
                    os.path.join(clone, "cloud", "state", "risk"), dirs_exist_ok=True)
    snapshots = [path for path in rel_paths if path != "cloud/state/risk"]
    dropped = snapshots[len(snapshots) - drop_snapshots:] if (drop_snapshots and ok) else []
    copied = []
    for relative in snapshots:
        if relative in dropped:
            continue
        source = os.path.join(stage, relative)
        if not os.path.exists(source):
            continue
        target = os.path.join(clone, relative)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(source, target)
        copied.append(relative)
    log = ["%s stub: records=%d snapshots=%d" % ("PUSHED" if ok else "FAIL transport refused",
                                                 len(copied) + 1, len(copied))]
    if dropped:
        log.append("FAIL snapshot commit dropped for %s; leaving the commit local"
                   % ",".join(os.path.basename(path) for path in dropped))
    if not ok:
        log.append("FAIL rebase conflict in cloud/state/risk; leaving the commit local")
    return log, ok


def journal(directory):
    """The remote risk journal, or nothing. An absent journal is not an error here: compliance refuses
    every entry without a verified opening baseline, and a batch that invented `[]` into a ValueError
    would hide which of the two cases it is."""
    try:
        return risk_state.load_records(directory)
    except (ValueError, OSError):
        return []


def lp_status(rows=()):
    """W-books' Part 2: an LP level is a label, never a veto. The level finder lives in the SCAN
    (`lp_verify.py` publishes `<HHMM>-candidates-lp.json`); the batch reads those fields and carries
    them, because a level this script derived from the two bars in the shard is the 19 Nov failure."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lp_verify.py")
    labelled = sum(1 for row in rows if row.get("lp_verified") is not None)
    status = {"present": os.path.exists(path), "candidates_labelled": labelled,
              "candidates_total": len(list(rows)), "vetoes": 0,
              "note": "book and lp fields are carried verbatim from the scan file; an unverified "
                      "level downgrades the label to loose and the trade still proceeds if R1-R8 pass"}
    if not status["present"]:
        status["note"] = "scripts/lp_verify.py is not in the clone: every candidate keeps the scan's " \
                         "book label and no level is hand-built here"
    return status


def refuse_all(plan, reason, code=EVIDENCE_TOKEN, kind="infrastructure"):
    rows = []
    for row_plan in plan["candidates"]:
        row = base_row(row_plan)
        row["reject_reasons"] = [reason]
        row["rule_ref"] = code
        row["class"] = kind
        row["reason_if_rejected"] = reason
        rows.append(row)
    return rows


def next_snapshot_path(stage_runs, clone, day, ticker, attempt):
    """First `<ticker>-a<N>-snapshot.json` (N >= attempt) free in BOTH the stage and the fetched clone.

    N130: the old inline loop re-checked the clone for the ORIGINAL attempt's filename forever, so a ticker
    gated twice on one ET day (an earlier tick had pushed `<ticker>-a1-snapshot.json`) spun at 100% CPU until
    the 30-minute ceiling killed the tick. Found by the 2026-11-20 dry-run test (DIS, day 2026-11-19).
    """
    stem = ticker.lower().replace(".", "")
    n = attempt
    while True:
        name = "%s-a%s-snapshot.json" % (stem, n)
        if not (os.path.exists(os.path.join(stage_runs, name))
                or os.path.exists(os.path.join(clone, "cloud", "state", "runs", day, name))):
            return os.path.join(stage_runs, name), n
        n += 1


def decide(plan_path=None, plan=None, payload_paths=(), payloads=None, params=None,
           params_path=None, stage=None, clone=None, day=None, label=None, attempt=1,
           transport="pam_state.sh", queue_path=None, events=None, universe=None, now=None,
           quiet=True, runner=None, harvest_extra=None, write=False):
    """One process, every candidate, in the scan's own order: diagnose the sizing, stage the
    observations, publish once, refetch, ask `compliance.check` for each entry, then walk the basket."""
    params = params or sizing.load_params(params_path or sizing.DEFAULT_PARAMS)
    plan = plan if plan is not None else read_plan(plan_path)
    validate_plan(plan)
    now = now if isinstance(now, datetime) else (parse(now) if now else now_utc())
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    stage = stage or os.environ.get("PAM_STAGE") or tempfile.mkdtemp(prefix="gate-stage-")
    clone = clone or os.environ.get("PAM_WORK") or stage
    day = day or plan["et_session_date"]
    label = label or plan["tick_label"]
    universe = load_universe() if universe is None else universe
    if events is None:
        events, blackout_error = compliance.load_blackout(str(compliance.BLACKOUT))
    else:
        blackout_error = None
    calendar = compliance.read_calendar(str(compliance.CALENDAR))
    stage_runs = os.path.join(stage, "cloud", "state", "runs", day)
    stage_risk = os.path.join(stage, "cloud", "state", "risk")
    clone_risk = os.path.join(clone, "cloud", "state", "risk")
    os.makedirs(stage_runs, exist_ok=True)
    os.makedirs(stage_risk, exist_ok=True)
    docs = list(payloads or [])
    for path in payload_paths or []:
        docs.extend(resolve_payload(path))
    if not docs:
        docs = auto_harvest(harvest_extra)
    if not docs and plan["candidates"]:
        raise GateBatchError("decide received no broker payload: pass --payload for every answer of "
                             "the batched turn. No payload means no evidence and no entry, never a "
                             "silently empty tick.", EVIDENCE_TOKEN)
    report = {"schema": 1, "stage": "gate", "produced_by": "gate_batch", "tick_label": label,
              "session_date_et": day, "signal_bar_et": plan.get("signal_bar_et"),
              "signal_bar_time_key_ms": plan.get("signal_bar_time_key_ms"),
              "captured_at": plan["captured_at"], "history_start": plan["history_start"],
              "attempt": int(attempt), "written_at_utc": iso(now), "transport": transport,
              "account": {"acc_id": plan["account_id"], "market": plan["market"], "nav": None,
                          "book": None},
              "plan": {"plan_sha256": plan["plan_sha256"], "candidates": len(plan["candidates"]),
                       "calls": len(plan["calls"])},
              "evidence": {}, "transport_log": [], "candidates": [], "findings": [],
              "errors_verbatim": [], "queue": {"held": [], "expired": [], "path": queue_path},
              "lp_verify": lp_status(), "ledger_rows": [], "basket": {},
              "handoff": {"orders": [], "tick_label": label, "produced_by": "gate_batch"},
              "dispatch_ready": False, "action": "decide", "summary": {},
              "ground_rule_15": [
                  "compliance.check(mode=entry) on the published, refetched bytes is the only "
                  "authority for an approval",
                  "approved_order is produced in the LAST phase before dispatch",
                  "a publish failure voids the entry of the candidate whose evidence did not land, "
                  "and no other",
                  "the batch hands off at most a prefix of what compliance approved",
                  "the 60-second validity window is read, never widened"]}
    if blackout_error:
        report["errors_verbatim"].append(blackout_error)

    # The queue is read before anything else: an expired displaced setup owes the log its one row now,
    # and a held one is re-priced from THIS bar (its remembered numbers never exist).
    hold = params.get("capacity_hold_bars")
    if queue_path:
        if hold is None:
            report["findings"].append({"id": "capacity_hold_bars_absent",
                                       "text": "pam_params.csv carries no capacity_hold_bars row, so a "
                                               "displaced setup expires on sight (N15 is still "
                                               "Florence's open decision). capacity.py documents N=0 "
                                               "as the degenerate no-queue case; this module does not "
                                               "invent a hold"})
        state = capacity.due(queue_path, now.astimezone(ET), int(hold or 0))
        report["queue"].update({"held": [row["ticker"] for row in state["held"]],
                               "expired": [row["ticker"] for row in state["expired"]],
                               "dropped_duplicates": state["dropped_duplicates"],
                               "hold_bars": int(hold or 0), "error": state["error"]})
        for expired in state["expired"]:
            report["ledger_rows"].append(capacity.log_row(expired, now.astimezone(ET)))
        if state["error"]:
            report["errors_verbatim"].append("displaced queue: " + state["error"])

    def finish(rows, action, published=False, summary_extra=None):
        report["candidates"] = rows
        report["ledger_rows"] = report["ledger_rows"] + [ledger_row(row, now) for row in rows]
        for row in report["ledger_rows"]:
            pam_ledger.check_shard_row(row)
        dispatch = [row for row in rows if row["dispatchable"]]
        report["dispatch_ready"] = bool(published and dispatch)
        report["handoff"].update({"captured_at": plan["captured_at"],
                                 "dispatch_ready": report["dispatch_ready"],
                                 "orders": [dict(row["approved_order"],
                                                 snapshot_path=row["snapshot_path"],
                                                 snapshot_sha256=row["snapshot_sha256"],
                                                 valid_until=row["valid_until"], entry=row["entry"],
                                                 stop=row["stop"], target=row["target"],
                                                 setup_class=row["setup_class"], book=row["book"],
                                                 lp_verified=row["lp_verified"],
                                                 lp_level=row["lp_level"],
                                                 lp_source=row["lp_source"],
                                                 lp_distance_atr=row["lp_distance_atr"])
                                            for row in dispatch if row["approved_order"]],
                                 "not_dispatched": [{"symbol": row["symbol"],
                                                     "rule_ref": row["rule_ref"],
                                                     "class": row["class"]} for row in rows
                                                    if not row["dispatchable"]],
                                 "executor_commands": executor_commands(plan_path, plan, dispatch, day, label),
                                 "note": "the executor repeats the whole rule-15 cycle on its own "
                                        "evidence; a gate PASS is not reusable (skills/pam-risk:126)"})
        if not report["dispatch_ready"]:
            report["handoff"]["orders"] = []
        report["action"] = action
        summary = {"candidates": len(rows),
                   "compliance_pass": sum(1 for row in rows if row["compliance_pass"]),
                   "dispatchable": len(dispatch) if report["dispatch_ready"] else 0,
                   "displaced": sum(1 for row in rows if row["displaced"]),
                   "evidence_not_persisted": sum(1 for row in rows if not row["published"]),
                   "expired_at_check": sum(1 for row in rows if row["expired_at_check"]),
                   "orders_placed_by_gate": 0,
                   "refusal_code": summary_extra.get("refusal_code") if summary_extra else None}
        summary.update(summary_extra or {})
        report["summary"] = summary
        if write:
            write_shards(report, stage, day, label, params=params, clone=clone, runner=runner)
        if not quiet:
            print(json.dumps({"tick_label": label, "action": report["action"],
                              "summary": report["summary"],
                              "candidates": [dict({"symbol": row["symbol"],
                                                   "pass": row["compliance_pass"],
                                                   "dispatchable": row["dispatchable"],
                                                   "rule_ref": row["rule_ref"]}, **order_ticket(row))
                                             for row in rows]},
                             indent=1, sort_keys=True))
        return report

    if not plan["candidates"]:
        # The scan found no setup on this bar. That is the system's normal answer, not a failure, and the
        # batch must not turn it into one: no broker read is demanded, nothing is published, no hand-off
        # exists, and N52's row-per-candidate duty is satisfied by zero candidates rather than by an
        # invented reject row (D9 forbids a screen nobody wrote).
        report["findings"].append({"id": "no_candidates_this_fire",
                                   "text": "the candidates file carried an empty list, so this fire gates "
                                           "nothing: 0 broker calls demanded, 0 verdicts, 0 publish, 0 "
                                           "hand-off"})
        return finish([], "no_entry", summary_extra={"no_candidates": True})

    try:
        evidence = gather_evidence(plan, docs, params, universe)
    except GateBatchError as exc:
        report["evidence"] = {"error": str(exc), "capacity_pairing": "missing"}
        rows = refuse_all(plan, "%s: %s" % (exc.code, exc))
        return finish(rows, "refetch_evidence", summary_extra={"refusal_code": exc.code})
    report["evidence"] = {key: evidence[key] for key in
                          ("captured_at", "sources", "capacity_pairing", "capacity_audit",
                           "missing_quote_codes", "rejected_before_captured", "missing",
                           "capacity_why")}
    if evidence["missing"]:
        rows = refuse_all(plan, "%s: this batch never received %s, so the book cannot be priced and "
                               "no candidate can be checked; re-issue every call of the plan "
                               "(complete attempt %s of %s)"
                           % (EVIDENCE_TOKEN, ",".join(sorted(set(evidence["missing"]))), attempt,
                              MAX_COMPLETE_ATTEMPTS))
        return finish(rows, "refetch_evidence", summary_extra={"refusal_code": EVIDENCE_TOKEN})
    if evidence["capacity_pairing"] == "ambiguous":
        report["evidence"]["capacity_why"] = evidence["capacity_why"]
        rows = refuse_all(plan, "%s: %s" % (EVIDENCE_TOKEN, evidence["capacity_why"]))
        return finish(rows, "refetch_evidence", summary_extra={"refusal_code": EVIDENCE_TOKEN})
    if evidence["rejected_before_captured"]:
        reason = "%s: these answers predate this plan's captured_at %s and belong to an earlier " \
                 "attempt: %s" % (EVIDENCE_TOKEN, plan["captured_at"],
                                  ",".join(evidence["rejected_before_captured"]))
        rows = refuse_all(plan, reason)
        return finish(rows, "refetch_evidence", summary_extra={"refusal_code": EVIDENCE_TOKEN})
    if evidence["missing_quote_codes"]:
        report["errors_verbatim"].append("quote_market_snapshot did not cover held/pending names: %s"
                                         % ",".join(evidence["missing_quote_codes"]))
        rows = refuse_all(plan, "%s: no quote row for %s — fetch exactly those codes and try "
                               "again (attempt limit still applies)"
                          % (EVIDENCE_TOKEN, ",".join(evidence["missing_quote_codes"])))
        return finish(rows, "refetch_quotes", summary_extra={"refusal_code": EVIDENCE_TOKEN})

    nav = money(evidence["cash"]["data"]["total_asset"])
    report["account"]["nav"] = str(nav)
    positions = (evidence["positions"].get("data") or {}).get("positions") or []
    report["account"]["book"] = "%d positions, %d pending" % (len(positions), 0)
    try:
        executed_set, pending_list = compliance.order_book(
            {"history_start": plan["history_start"], "order_pages": evidence["order_pages"]},
            now, params)
        evidence["quota_executed"] = len(executed_set)
        evidence["quota_pending"] = len(pending_list)
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        evidence["quota_executed"] = evidence["quota_pending"] = 0
        report["errors_verbatim"].append(
            "order history is unreadable, so the quota walk cannot reserve slots: %s" % exc)
    evidence["quota_positions"] = len(positions)
    report["account"]["executed_orders_lookback"] = evidence["quota_executed"]
    report["account"]["pending_orders"] = evidence["quota_pending"]

    answers = list(evidence["capacity_answers"])
    paired = []
    for index, row_plan in enumerate(plan["candidates"]):
        row = dict(row_plan)
        row["capacity_answer"] = answers[index] if index < len(answers) else None
        paired.append(row)

    # Pass A: compliance's own sizing diagnostic sets candidate.quantity (the scan's size is an upper
    # bound because its spread was unknown). Pass B: the FINAL snapshot's observation is staged, so the
    # identity that gets published is the identity the entry check will be asked about. Both passes
    # read the journal as it stands BEFORE this batch publishes, exactly as the hand-run routine did.
    records_before = journal(clone_risk)
    for row in paired:
        row["snapshot"] = build_snapshot(row, evidence, plan["history_start"], plan["captured_at"],
                                         plan["account_id"], plan["market"])
        first = compliance.check(row["snapshot"], params, calendar, universe, now, "entry",
                                 list(records_before), blackout_events=events)
        size = (first.get("sizing") or {}).get("size")
        row["diagnostic"] = {"pass": first.get("pass"), "reasons": first.get("reject_reasons"),
                             "size": str(size) if size is not None else None,
                             "scan_quantity": row["quantity"]}
        if size is not None and money(size) >= 1 and str(size) != str(row["quantity"]):
            row["quantity"] = int(money(size))
            row["snapshot"] = build_snapshot(row, evidence, plan["history_start"],
                                             plan["captured_at"], plan["account_id"], plan["market"])
        book = compliance.check(row["snapshot"], params, calendar, universe, now, "book",
                                list(records_before), blackout_events=events)
        row["risk_observation"] = book.get("risk_observation")
        path, next_attempt = next_snapshot_path(stage_runs, clone, day, row["ticker"], attempt)
        row["attempt_used"] = next_attempt
        row["snapshot_relative"] = os.path.relpath(path, stage)
        with open(path, "w") as handle:
            json.dump(row["snapshot"], handle, indent=1, sort_keys=True)
        if row["risk_observation"]:
            risk_state.save_record(stage_risk, row["risk_observation"])
        else:
            report["errors_verbatim"].append(
                "%s: no risk observation was derived, so nothing was published for it and it cannot "
                "be approved" % row["symbol"])

    rel_paths = ["cloud/state/risk"] + [row["snapshot_relative"] for row in paired]
    drop = 1 if transport == "stub-drop-one" else 0
    log, published = transport_publish(transport, stage, clone, day, label, rel_paths,
                                      "gate batch: %d observations + snapshots" % len(paired),
                                      runner=runner, drop_snapshots=drop)
    report["transport_log"] = log
    records = journal(clone_risk)

    rows = []
    for row in paired:
        clone_path = os.path.join(clone, row["snapshot_relative"])
        if not os.path.exists(clone_path):
            out = compliance_out = {"pass": False,
                                    "reject_reasons": ["risk_observation_not_persisted: the published "
                                                       "snapshot %s is not in the refetched clone, so "
                                                       "the rule-15 chain is incomplete and the "
                                                       "verdict is void, not an approval"
                                                       % row["snapshot_relative"]],
                                    "approved_order": None, "sizing": {}, "drawdown": {}}
        else:
            with open(clone_path) as handle:
                published_snapshot = json.load(handle)
            compliance_out = compliance.check(published_snapshot, params, calendar, universe, now,
                                              "entry", records, blackout_events=events)
        persisted = bool((compliance_out.get("drawdown") or {}).get("observation_persisted"))
        if not os.path.exists(clone_path):
            persisted = False
        item = outcome_row(row, compliance_out)
        item["snapshot_path"] = clone_path if os.path.exists(clone_path) else None
        item["live_evidence"] = live_evidence(row, evidence, params)
        item["diagnostic"] = row["diagnostic"]
        item["attempt_used"] = row["attempt_used"]
        item["snapshot_relative"] = row["snapshot_relative"]
        valid_until = compliance_out.get("valid_until")
        item["expired_at_check"] = bool(valid_until and now >= parse(valid_until))
        if not published or not persisted:
            if not any("risk_observation_not_persisted" in reason
                       for reason in item["reject_reasons"]):
                item["reject_reasons"].append(
                    "risk_observation_not_persisted: the observation of this snapshot is not in the "
                    "refetched remote journal (transport said: %s)" % " ".join(log)[:200])
                item["rule_ref"], item["class"] = classify_reasons(item["reject_reasons"])
            item["compliance_pass"] = False
            item["approved_order"] = None
        elif item["compliance_pass"] and not item["expired_at_check"]:
            item["dispatchable"] = True
        item["published"] = bool(published and persisted)
        item["observation_persisted"] = persisted
        rows.append(item)

    report["lp_verify"] = lp_status(rows)
    if report["lp_verify"]["candidates_labelled"] == 0 and rows:
        report["findings"].append({"id": "lp_labels_absent",
                                   "text": "the scan named no <HHMM>-candidates-lp.json, so every row "
                                           "keeps its scan book label with lp_verified absent; that is "
                                           "a label downgrade under N113, never a rejection"})
    walk = capacity_walk(rows, params, nav, evidence, slots_free=slots_free_for(plan, params))
    report["basket"] = walk
    bar = signal_bar_et(plan) or now.astimezone(ET)
    if walk["displaced"]:
        if queue_path:
            for note in walk["displaced"]:
                item = next(row for row in rows if row["symbol"] == note["symbol"])
                item["queue_state"] = capacity.hold_state(bar, now.astimezone(ET), int(hold or 0))
                capacity.append(queue_path, capacity.queue_row(note["symbol"], bar, note["ceiling"],
                                                             item["reason_if_rejected"],
                                                             added_at=now.astimezone(ET)))
        report["findings"].append({"id": "r3_basket_walk",
                                   "text": "%d bullet(s) passed compliance against the book as it "
                                           "stood and were displaced by this batch's own basket: %s"
                                           % (len(walk["displaced"]), json.dumps(walk["displaced"],
                                                                                  default=str))})
    for row in rows:
        if row["dispatchable"] and not row["reason_if_rejected"]:
            order = row["approved_order"] or {}
            # N125: a market approval names no price, so the note quotes what it was sized on. The
            # executor hands THIS number to the daily evaluation as the reference it slipped against.
            priced = order.get("price") or order.get("reference_price") or order.get("estimated_fill")
            row["reason_if_rejected"] = "PASS approved_order %s x%s at %s, valid_until %s; the gate " \
                                        "places nothing" % (row["symbol"], order.get("quantity"),
                                                            priced, row["valid_until"])
        elif row["compliance_pass"] and row["expired_at_check"]:
            row["reason_if_rejected"] = "checker pass=true but valid_until %s lapsed at %s: the batch " \
                                        "was too slow, which is the safety control refusing, not a " \
                                        "bug to widen" % (row["valid_until"], iso(now))
            row["rule_ref"], row["class"] = classify_reasons(row["reject_reasons"] or
                                                             [VALIDITY_TOKEN])
            row["reject_reasons"].append("valid_until %s lapsed before hand-off" % row["valid_until"])
    return finish(rows, "dispatch" if rows and any(r["dispatchable"] for r in rows) else "no_entry",
                  published=published)


# ---------------------------------------------------------------------------------
# shards
# ---------------------------------------------------------------------------------

def write_shards(report, stage, day, label, params=None, push=False, clone=None, runner=None):
    """`<label>.json` + the 23-column `<label>-gate.csv` + `<label>-handoff.json`, under
    `cloud/state/runs/<day>/`. The report role folds the CSV into DECISION_LOG.csv (N89/N52): the gate
    never writes that file, and never edits a published snapshot."""
    runs = os.path.join(stage, "cloud", "state", "runs", day)
    os.makedirs(runs, exist_ok=True)
    written = []
    for name, payload in (("%s.json" % label, report),
                          ("%s-handoff.json" % label, report["handoff"])):
        if name.endswith("handoff.json") and not report["dispatch_ready"]:
            continue
        path = os.path.join(runs, name)
        with open(path, "w") as handle:
            json.dump(payload, handle, indent=1, sort_keys=True, default=str)
        written.append(path)
    csv_path = os.path.join(runs, "%s-gate.csv" % label)
    with open(csv_path, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(pam_ledger.COLUMNS)
        for row in report["ledger_rows"]:
            writer.writerow([row.get(column, "") for column in pam_ledger.COLUMNS])
    written.append(csv_path)
    if push:
        rel = [os.path.relpath(path, stage) for path in written]
        log, ok = transport_publish("pam_state.sh", stage, clone or stage, day, label, rel,
                                   "gate shard: %d candidates" % len(report["candidates"]), runner)
        report["transport_log"] = list(report["transport_log"]) + ["shard: " + line for line in log]
        if not ok:
            report["errors_verbatim"].append("shard push did not land: %s" % " ".join(log)[:300])
    return written


def executor_commands(plan_path, plan, dispatch, day, label):
    """One command set PER SYMBOL, every path filled in. 2026-11-20 13:05 and 13:34 ET the executor read prose,
    hand-wrote candidate files and skipped --exec-guard twice; the hand-off is the first file it opens. Executors run
    in parallel (one per ticker) inside the lead's sandbox, so every file, directory and guard is keyed by the ticker."""
    plan_file = plan_path or "/data/out/cloud/state/runs/%s/%s-plan.json" % (day, label)
    out = {}
    for row in dispatch:
        sym = row["symbol"]
        tag = "%s-%s" % (label, row.get("ticker") or sym.replace("US.", ""))
        guard = "/data/out/%s/exec-%s.guard.json" % (day, tag)
        out[sym] = {
            "guard": guard, "tmp_dir": "/tmp/exec/%s" % tag,
            "fast": "cd /data/clone && python3 scripts/exec_fast.py --handoff /data/out/cloud/state/runs/%s/%s-handoff.json "
                    "--plan %s --symbol %s --label %s --position-qty <signed qty you hold in %s now, 0 if none> "
                    "--resting-orders <count of non-terminal orders for %s> --ref-price <live ask for a long / bid for a "
                    "short> --max-qty <max_cash_buy_qty_round_lot for a long / max_sell_short_qty for a short>"
                    % (day, label, plan_file, sym, tag, sym, sym),
            "plan": "cd /data/clone && python3 scripts/gate_batch.py --phase plan --candidates %s --only %s "
                    "--held <OTHER open/resting symbols from your book read, or drop --held when flat> "
                    "--exec-guard %s --out /data/out/cloud/state/runs/%s/exec-%s-plan.json"
                    % (plan_file, sym, guard, day, tag),
            "decide": "cd /data/clone && python3 scripts/gate_batch.py --phase decide --plan "
                      "/data/out/cloud/state/runs/%s/exec-%s-plan.json --payload '/tmp/exec/%s/*.json' --stage /data/out "
                      "--clone /data/clone --day %s --label exec-%s --exec-guard %s --queue "
                      "cloud/state/runs/%s/displaced_queue.csv" % (day, tag, tag, day, tag, guard, day)}
    return {"run_verbatim": True, "per_symbol": out,
            "rules": "You own ONE symbol; use only its commands and its /tmp/exec/<tag> directory (other executors run "
                     "at the same time in this sandbox). Never write a candidate file. Exit 4 = place nothing, end. "
                     "Exit 3 = rewrite only the named files verbatim. Do the protection record + watch-start BEFORE "
                     "any post-entry write-up."}


EXEC_BUDGET_EXIT = 4
PAYLOAD_INVALID_EXIT = 3


def exec_guard(path, params):
    """None while the executor is inside its budget (the first call stamps the start); else (elapsed, budget).
    2026-11-20 13:05 ET: an executor re-planned and re-gated for 17 minutes after its approval lapsed because
    nothing in code ended it; the prose limit of one repeat was ignored. This ends it."""
    budget = float(params.get("executor_budget_seconds") or 0)
    now = now_utc()
    try:
        with open(path) as handle:
            started = parse(json.load(handle)["started_at"])
    except (OSError, ValueError, KeyError):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w") as handle:
            json.dump({"started_at": now.isoformat(), "budget_seconds": budget}, handle)
        return None
    elapsed = (now - started).total_seconds()
    return (round(elapsed), budget) if budget > 0 and elapsed > budget else None


def invalid_payload_files(patterns):
    """Saved broker answers that look like JSON but do not parse, with where and why. `decide` only says
    evidence_unavailable for these, which cost an executor six minutes of retries in 2026-11-20 (retyped order
    books and the market snapshot missing their closing brackets)."""
    bad = []
    for pattern in patterns:
        for path in scan_slice._expand(pattern) if any(c in pattern for c in "*?[") else [pattern]:
            try:
                with open(path, encoding="utf-8") as handle:
                    text = handle.read()
            except OSError:
                continue
            if not text.lstrip()[:1] in ("{", "["):
                continue
            try:
                json.loads(text)
            except ValueError as exc:
                opens = text.count("{") + text.count("[")
                closes = text.count("}") + text.count("]")
                bad.append({"file": path, "error": str(exc), "length": len(text),
                            "tail": text[-40:], "unclosed_brackets": opens - closes})
    return bad


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--phase", choices=("plan", "decide"))
    parser.add_argument("--check-payload", action="append", default=[],
                        help="no phase: report which saved answers do not parse (exit 3) - for the post-entry book too")
    parser.add_argument("--candidates", help="scan_slice --candidates-out file")
    parser.add_argument("--plan", help="the file --phase plan wrote")
    parser.add_argument("--held", action="append", default=[],
                        help="plan phase: comma-separated symbols with an open position or resting order, so the quote "
                             "snapshot call includes them (decide needs a quote row for every held name)")
    parser.add_argument("--out", help="where to write the plan JSON")
    parser.add_argument("--payload", action="append", default=[],
                        help="an answer of the batched turn: file, glob, inline JSON or the harness "
                             "pointer text; repeat per answer. Omit to harvest the sandbox's own "
                             "externalised answers.")
    parser.add_argument("--harvest", action="append", default=[],
                        help="extra directory to harvest externalised answers from")
    parser.add_argument("--params", default=sizing.DEFAULT_PARAMS)
    parser.add_argument("--day", help="ET session date, from the bar clock, never the sandbox date")
    parser.add_argument("--label", help="tick label, e.g. m15-1145-gate")
    parser.add_argument("--shard-label", help="shard filename prefix (defaults to --label)")
    parser.add_argument("--attempt", type=int, default=1,
                        help="complete ground-rule-15 attempt, 1-3; a fourth buys NO ENTRY")
    parser.add_argument("--queue", help="this ET day's displaced_queue.csv")
    parser.add_argument("--transport", default="pam_state.sh", choices=("pam_state.sh", "none"),
                        help="none publishes nothing and marks the batch non-dispatchable")
    parser.add_argument("--captured-at", help="replay only: the plan's evidence stamp")
    parser.add_argument("--history-start", help="replay only: the declared history range start")
    parser.add_argument("--now", help="replay only: never set in production (ground rule 15)")
    parser.add_argument("--stage", default=os.environ.get("PAM_STAGE"))
    parser.add_argument("--clone", default=os.environ.get("PAM_WORK"))
    parser.add_argument("--no-push", action="store_true", help="write shards without committing")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--only", action="append", default=[],
                        help="plan phase: keep only these symbols (comma-separated); --candidates may be the "
                             "gate's own plan file, so the executor builds its plan from the hand-off in ONE "
                             "command and never hand-writes a candidate file")
    parser.add_argument("--half", choices=tuple("ABCDEFGH"), help="multi-lead mode: this plan's slot limit counts only this half's names")
    parser.add_argument("--slice-file", help="the frozen slice CSV, to know which names belong to --half")
    parser.add_argument("--exec-guard",
                        help="executor time budget file: the first call stamps started_at, every later plan or "
                             "decide call past `executor_budget_seconds` exits 4 EXEC_BUDGET_EXHAUSTED")
    args = parser.parse_args(argv)
    params = sizing.load_params(args.params)
    if args.check_payload and not args.phase:
        bad = invalid_payload_files(args.check_payload)
        print(json.dumps({"action": "PAYLOAD_INVALID" if bad else "PAYLOAD_OK", "files": bad}, indent=1))
        return PAYLOAD_INVALID_EXIT if bad else 0
    if not args.phase:
        parser.error("--phase is required unless --check-payload is given")
    if args.exec_guard:
        spent = exec_guard(args.exec_guard, params)
        if spent is not None:
            print(json.dumps({"action": "EXEC_BUDGET_EXHAUSTED", "dispatch_ready": False,
                              "elapsed_seconds": spent[0], "budget_seconds": spent[1],
                              "instruction": "place NOTHING, log approval_lapsed_at_executor (infrastructure "
                                             "reject, the 480 s window), end the turn; the next tick re-evaluates. "
                                             "Do not rebuild plans, refetch the clone or retry."}, indent=1))
            return EXEC_BUDGET_EXIT
    if args.phase == "plan":
        if not args.candidates:
            raise SystemExit("--phase plan needs --candidates (the scan's candidates file)")
        with open(args.candidates) as handle:
            doc = json.load(handle)
        only = {s.strip().upper() for item in args.only for s in item.split(",") if s.strip()}
        if only:
            doc = dict(doc, candidates=[c for c in doc.get("candidates", [])
                                        if str(c.get("symbol", "")).upper() in only
                                        or "US." + str(c.get("ticker", "")).upper() in only])
            if not doc["candidates"]:
                raise SystemExit("--only %s matched no candidate in %s" % (",".join(sorted(only)), args.candidates))
        held_list = [h.strip() for item in args.held for h in item.split(",") if h.strip()]
        plan = build_plan(doc, params, captured_at=args.captured_at, history_start=args.history_start,
                          held=held_list, half=args.half,
                          half_symbols=half_symbols(args.slice_file, args.half, int(float(params.get("pipeline_leads") or 2))))
        if args.out:
            with open(args.out, "w") as handle:
                json.dump(plan, handle, indent=1, sort_keys=True)
        if not args.quiet:
            print(json.dumps(plan, indent=1, sort_keys=True))
        print("gate_batch plan: %d candidates, %d broker calls, captured_at %s, history from %s"
              % (len(plan["candidates"]), len(plan["calls"]), plan["captured_at"],
                 plan["history_start"]))
        for call in plan["calls"]:
            print("  %s %s" % (call["tool"], json.dumps(call["args"], sort_keys=True)))
        return 0
    if not args.plan:
        raise SystemExit("--phase decide needs --plan (the file --phase plan wrote), plus the "
                         "payloads of the batched turn via --payload or the sandbox's harvested "
                         "answer files")
    if args.attempt > MAX_COMPLETE_ATTEMPTS:
        raise SystemExit("ground rule 15 caps this at %d complete attempts; attempt %d means NO "
                         "ENTRY and must be reported as exhaustion, never retried"
                         % (MAX_COMPLETE_ATTEMPTS, args.attempt))
    bad = invalid_payload_files(args.payload)
    if bad:
        print(json.dumps({"action": "PAYLOAD_INVALID", "dispatch_ready": False, "files": bad,
                          "instruction": "these saved answers are not valid JSON (a hand-typed copy dropped "
                                         "closing brackets or was cut off). Rewrite ONLY the named files from "
                                         "the broker answers you already hold, verbatim, then rerun decide. "
                                         "Nothing was checked and no attempt was spent."}, indent=1))
        return PAYLOAD_INVALID_EXIT
    payloads = []
    for pattern in args.payload:
        payloads.extend(resolve_payload(pattern))
    report = decide(plan_path=args.plan, payloads=payloads, params=params, stage=args.stage,
                    clone=args.clone, day=args.day, label=args.label, attempt=args.attempt,
                    transport=args.transport, queue_path=args.queue,
                    now=parse(args.now) if args.now else None, harvest_extra=args.harvest,
                    write=True, quiet=True)
    label = args.shard_label or args.label or report["tick_label"]
    if not report["dispatch_ready"] and not report["candidates"]:
        write_shards(report, args.stage or os.environ.get("PAM_STAGE") or tempfile.mkdtemp(),
                     args.day or report["session_date_et"], label, params=params)
    summary = json.dumps({"tick_label": report["tick_label"], "action": report["action"],
                          "dispatch_ready": report["dispatch_ready"],
                          "summary": report["summary"],
                          "candidates": [{"symbol": row["symbol"], "pass": row["compliance_pass"],
                                          "dispatchable": row["dispatchable"],
                                          "rule_ref": row["rule_ref"],
                                          "reason": row["reason_if_rejected"][:200]}
                                         for row in report["candidates"]]}, indent=1, sort_keys=True)
    print(summary)
    return 0 if report["summary"].get("dispatchable") else 2


if __name__ == "__main__":
    sys.exit(main())
