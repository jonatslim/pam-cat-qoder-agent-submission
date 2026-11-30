#!/usr/bin/env python3
"""N96: reconcile what the broker actually holds against what this pipeline approved.

Read-only against the broker. This script never calls the MCP, never places, modifies or cancels an
order, never starts a session and never spends quota. It reads (a) an already-saved raw broker
snapshot — the same `*-snapshot.json` object a run had to fetch anyway — (b) the run shards the
roles already push to git, (c) `logs/DECISION_LOG.csv`, and (d) `cloud/state/risk/override.json`
from N50.

Per order id in the broker history it answers:
  * is there an approval record that could have authorised this order — same symbol, same leg,
    quantity and price inside the approved range, create time inside the approval's evidence window?
  * is the quantity or price outside what that approval authorised?
  * is there a second opening order on the same symbol in the same session (the double-send a race
    between two sessions produces)?
  * was an opening order sent while a human override blocked entries (halt/flatten)? Under `manual`
    the same order is expected — manual exists to let Florence trade — so it is noted, not flagged.

On a violation it writes the report and then sets the override to `halt` through `override_state`,
so the interceptor stops the bleeding even though it could not prevent the first send. Exits are
never violations: an order that reduces exposure is legal under every mode (N80).

Honest scope, restated inside the output so nobody reads more into it than is there: this is
detection after the fact, not a broker-side guarantee. `--verify-approval` is the pre-submit half —
it re-reads the broker history and refuses when an order appeared after the gate's evidence was
captured, or when an order is already resting on the symbol. That is the deterministic version of
"any intervening order invalidates approval", and the broker's own book is the lock, so no shared
file and no extra session are needed.
"""

import argparse
import csv
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from compliance import DEFAULT_PARAMS, ET, ROOT, UNIVERSE, symbol, timestamp
from override_state import ENTRY_BLOCKING, read_override, render, save
from sizing import load_params, price_tick

RUNS = ROOT / "cloud/state/runs"
DECISION_LOG = ROOT / "cloud/state/logs/DECISION_LOG.csv"
AUDIT_PATH = ROOT / "cloud/state/risk/order_audit.json"
OVERRIDE_PATH = ROOT / "cloud/state/risk/override.json"

SIDES = {1: "buy", 2: "sell"}
ORDER_TYPES = {1: "limit", 3: "market"}
TERMINAL = (4, 5)          # 4 filled, 5 cancelled: nothing further can fill
SCHEMA = 1

# A shard authorises an order only if it says it SENT that id. These are the keys that mean that.
PLACEMENT_KEYS = ("orders_placed", "orders_cancelled", "orders_modified", "exits", "closes_sent",
                  "entries_placed", "targets_placed", "cancels_sent", "orders_this_tick",
                  "actions", "trades", "order_id")
# Keys that echo a broker read back. An id inside one of them was observed, not authorised: if the
# audit counted those, every order in history would "approve itself" and the check would be blind.
ECHO_KEYS = ("snapshot", "snapshots", "evidence", "evidence_integrity", "broker", "order_pages",
             "positions", "cash", "quotes", "order_book", "raw", "kline", "fills", "log_fragment",
             "result", "caveats", "unused_draft_note", "actions_not_taken")

VIOLATIONS = ("unapproved_entry_order", "entry_order_before_evidence", "quantity_outside_approval",
              "price_outside_approval", "order_type_outside_approval",
              "direction_outside_approval", "duplicate_entry_order",
              "entry_order_during_override", "foreign_market_order")

# Which leg field failed -> which violation. An opening order is checked against the approval's
# ENTRY legs only: a target or stop leg is a close, and letting one authorise an opening would turn
# every restated leg into a blank cheque.
LEG_FAILURE = {"qty": "quantity_outside_approval", "price": "price_outside_approval",
               "order_type": "order_type_outside_approval", "side": "direction_outside_approval"}

# An OCC-style derivative ticker (SPXW261117C7460000) or a bond/fund share class is not something
# this pipeline can name: scan_slice works the S&P 500 list, sizing emits whole-share stock orders,
# and no Template holds an option-order tool. Such an order is reported and not halted, because
# halting automation for a trade automation cannot have made would punish the wrong actor.
DERIVATIVE = re.compile(r"^[A-Z]{1,5}\d{2}[A-Z]?\d{4}[CP]\d{1,8}$")
EQUITY_LIKE = re.compile(r"^[A-Z][A-Z.\-]{0,9}$")

RESIDUAL_WINDOWS = (
    "Detection follows the send: the earliest a violation can be seen is the next audit run — daily "
    "eval/EOD today, plus pre-submit for any executor that calls --verify-approval.",
    "The history read is the snapshot a run already fetched, so an order placed after that "
    "snapshot's captured_at is invisible until a fresh snapshot is saved.",
    "Leg matching is tolerant by --price-ticks because placement_plan rounds a planned entry onto the "
    "tick grid; a drift inside the tolerance is accepted without a matching leg.",
    "Two sessions that both passed compliance can still both send. --verify-approval closes the "
    "window between the gate's evidence and the send; it cannot close the milliseconds between the "
    "executor's own fresh read and the broker's accept.",
    "N113: a clone behind origin/main serves stale approval shards. pam_state.sh --fetch-only fails "
    "closed on that, but only for runs that use it.",
    "A hand trade under override=manual is legal by design, so the audit records it and cannot "
    "distinguish it from an automation send that ignored the override; the DECISION_LOG row is what "
    "makes it attributable.",
)


# ---------------------------------------------------------------- helpers


def as_decimal(value, field):
    if value in (None, ""):
        return Decimal(0)
    try:
        return Decimal(str(value).strip())
    except Exception:
        raise ValueError("unreadable %s: %r" % (field, value))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def iso(value):
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = timestamp(value)
        except Exception:
            return value
    return value.astimezone(timezone.utc).isoformat() if value.tzinfo else value.isoformat()


def safe_timestamp(value):
    try:
        return timestamp(value)
    except Exception:
        return None


def code_of(row):
    """US-scoped symbol for a broker row; None when the name is outside this book's scope."""
    try:
        return symbol(row.get("symbol"))
    except ValueError:
        return None


# ---------------------------------------------------------------- broker side


def load_snapshot(path):
    data = json.loads(Path(path).read_text())
    if not isinstance(data, dict) or "order_pages" not in data:
        raise ValueError("%s is not a raw broker snapshot (no order_pages)" % path)
    return data


def broker_orders(snapshot, source):
    """Every distinct order row in the history pages, keyed by order id."""
    orders = {}
    pages = snapshot.get("order_pages")
    if not isinstance(pages, list):
        raise ValueError("%s: order_pages is not a list" % source)
    for page in pages:
        if page.get("ret_code") not in (0, None):
            raise ValueError("%s: order-history read failed (ret_code %r)" % (source, page.get("ret_code")))
        for row in (page.get("data") or {}).get("orders") or []:
            oid = str(row.get("order_id") or "")
            if not oid:
                raise ValueError("%s: order row without an id" % source)
            if oid in orders and orders[oid] != row:
                raise ValueError("%s: conflicting readbacks for order %s" % (source, oid))
            if oid not in orders:
                orders[oid] = dict(row, _source=source)
    return orders


def position_book(snapshot):
    """symbol -> signed open quantity, so a close can be told from an opening."""
    book = {}
    for row in ((snapshot.get("positions") or {}).get("data") or {}).get("positions") or []:
        code = code_of(row)
        if code is None:
            continue
        qty = as_decimal(row.get("qty"), "position qty")
        side = str(row.get("pstn_side") or row.get("side") or "").lower()
        if qty == 0 and side in ("short", "2", "-1"):
            qty = Decimal(-1)
        book[code] = book.get(code, Decimal(0)) + qty
    return {code: qty for code, qty in book.items() if qty != 0}


# ---------------------------------------------------------------- approval side


def harvest_ids(node, keys=(), found=None):
    """Order ids a shard claims to have SENT, from placement keys only (never an echoed read)."""
    found = {} if found is None else found
    if any(key in ECHO_KEYS for key in keys):
        return found
    if isinstance(node, dict):
        value = node.get("order_id")
        if (isinstance(value, (str, int)) and str(value).strip().isdigit()
                and any(key in PLACEMENT_KEYS for key in keys)):
            found.setdefault(str(value).strip(), []).append(".".join(keys[-3:]))
        for key, child in node.items():
            harvest_ids(child, keys + (key,), found)
    elif isinstance(node, list):
        for child in node:
            harvest_ids(child, keys, found)
    return found


def legs_of(approval):
    """The exact orders a PASS verdict authorised: (role, side, order_type, price, qty)."""
    legs = []
    plan = approval.get("plan") or {}
    for role in ("entry_leg", "target_leg", "stop_leg"):
        leg = plan.get(role) or {}
        for node, node_role in ((leg, role), (leg.get("on_breach") or {}, role + "_on_breach")):
            if not node or node.get("place") == "never":
                continue
            if node.get("side") not in ("buy", "sell"):
                continue
            quantity = node.get("quantity")
            residual = quantity == "fresh_residual_open_qty_from_position_list"
            legs.append({"role": node_role, "side": node["side"],
                         "order_type": node.get("order_type"),
                         "price": None if node.get("price") in (None, "") else str(node["price"]),
                         "qty": None if residual or quantity in (None, "") else str(quantity),
                         "residual": residual})
    order = approval.get("approved_order") or {}
    if order and not any(leg["role"] == "entry_leg" for leg in legs):
        direction = str(order.get("direction") or approval.get("direction") or "").lower()
        legs.append({"role": "entry_leg", "side": "sell" if direction == "short" else "buy",
                     "side_inferred": direction not in ("long", "short"),
                     "order_type": order.get("order_type"),
                     "price": None if order.get("price") in (None, "") else str(order["price"]),
                     "qty": None if order.get("quantity") in (None, "") else str(order["quantity"]),
                     "residual": False})
    for leg in legs:
        leg.setdefault("side_inferred", False)
    return legs


def approval_window(approval, params):
    evidence = approval.get("evidence") or {}
    start = evidence.get("captured_at") or approval.get("captured_at") or approval.get("evaluated_et")
    end = evidence.get("valid_until") or approval.get("valid_until")
    if not start:
        return None, None
    if not end:
        end = (timestamp(start) + timedelta(seconds=float(params["compliance_max_age_seconds"])))
    return timestamp(start), timestamp(end)


def approvals_from_shard(path, params):
    """One approval record per gate/executor shard that authorised or sent something."""
    data = json.loads(Path(path).read_text())
    if not isinstance(data, dict):
        return None
    verdict = str(data.get("verdict") or "").upper() or None
    plan = data.get("only_prices_executor_may_send")
    order = data.get("approved_order")
    ids = harvest_ids(data)
    authorised = isinstance(plan, dict) or isinstance(order, dict)
    if verdict is not None and not verdict.startswith("PASS") and not ids:
        return None      # a REFUSE/FAIL verdict is not an approval, whatever leg text it carries
    if not authorised and not ids and verdict not in ("PASS", "PASSED"):
        return None
    candidate = data.get("approved_candidate") or {}
    approval = {"source": str(path), "kind": "shard", "verdict": verdict,
                "authorised": authorised,
                "symbol": (order or {}).get("symbol") or candidate.get("symbol") or data.get("symbol"),
                "direction": (order or {}).get("direction") or candidate.get("direction"),
                "tick": data.get("tick_label") or data.get("tick") or data.get("mode"),
                "session": data.get("et_session_date") or data.get("session_date_et"),
                "evaluated_et": data.get("evaluated_et"),
                "captured_at": data.get("captured_at"), "valid_until": data.get("valid_until"),
                "evidence": data.get("evidence") if isinstance(data.get("evidence"), dict) else {},
                "plan": plan if isinstance(plan, dict) else None,
                "approved_order": order if isinstance(order, dict) else None,
                "recorded_order_ids": sorted(ids), "id_paths": ids,
                "snapshot_sha256": (data.get("evidence") or {}).get("snapshot_sha256")
                or data.get("snapshot_sha256")}
    approval["verdict_id"] = "%s:%s:%s" % (
        "gate" if authorised else "actor", approval["tick"],
        (approval["snapshot_sha256"] or "")[:12] or "no-sha")
    approval["legs"] = legs_of(approval)
    approval["window_start"], approval["window_end"] = approval_window(approval, params)
    return approval


def approvals_from_decision_log(path):
    """Rows carrying an order_id: the report role's own statement that this trade was worked."""
    approvals = []
    if not Path(path).exists():
        return approvals
    with open(path, newline="") as source:
        for row in csv.DictReader(source):
            oid = (row.get("order_id") or "").strip()
            if not oid.isdigit():
                continue
            captured = safe_timestamp(row.get("ts"))
            approval = {"source": "%s:%s" % (path, oid), "kind": "decision_log",
                        "verdict": "LOGGED", "authorised": True,
                        "symbol": code_of({"symbol": row.get("ticker")}),
                        "verdict_id": "DECISION_LOG:%s:%s" % (row.get("ts"), oid),
                        "tick": row.get("tf"), "session": None,
                        "captured_at": row.get("ts"),
                        "evidence": {"captured_at": row.get("ts")},
                        "recorded_order_ids": [oid], "id_paths": {oid: ["order_id"]},
                        "approved_order": {"quantity": row.get("size") or None,
                                           "price": row.get("entry") or None},
                        "plan": None, "direction": None, "snapshot_sha256": None}
            approval["legs"] = legs_of(approval)
            # A log row is written after the fill, so it cannot bound the order's create time from
            # below. It is a whole-session record: ET midnight to ET midnight around its own stamp.
            start = captured.astimezone(ET).replace(hour=0, minute=0, second=0, microsecond=0) \
                if captured else None
            approval["window_start"] = start
            approval["window_end"] = start + timedelta(days=1) if start else None
            approvals.append(approval)
    return approvals


def collect_approvals(runs_dir, decision_log, params):
    approvals = list(approvals_from_decision_log(decision_log))
    shards = sorted(p for p in Path(runs_dir).glob("*/*.json")) if Path(runs_dir).is_dir() else []
    skipped = 0
    for shard in shards:
        try:
            record = approvals_from_shard(shard, params)
        except (ValueError, OSError):
            skipped += 1
            continue
        if record:
            approvals.append(record)
    return approvals, [str(shard) for shard in shards], skipped


# ---------------------------------------------------------------- reconcile


def net_curve(orders):
    """Net open qty per symbol over time, replayed from the fills inside the same read.

    `cum_qty` is cumulative as of the read, so each fill is attributed to its order's update_time —
    the moment the position became real. That is what makes a target or stop leg recognisable as a
    close even though the book is already flat by the time the snapshot was taken.
    """
    events = {}
    for row in orders.values():
        code = code_of(row)
        filled = as_decimal(row.get("cum_qty"), "cum_qty")
        if code is None or filled == 0:
            continue
        when = safe_timestamp(row.get("update_time")) or safe_timestamp(row.get("create_time"))
        if when is None:
            continue
        sign = Decimal(1) if SIDES.get(int(row.get("side") or 0)) == "buy" else Decimal(-1)
        events.setdefault(code, []).append((when, sign * filled))
    curves = {}
    for code, points in events.items():
        points.sort()
        running = Decimal(0)
        curve = []
        for when, delta in points:
            running += delta
            curve.append((when, running))
        curves[code] = curve
    return curves


def net_at(curves, code, at, book):
    """Position on `code` just before `at`: replay if the history reaches, else the read's book."""
    curve = curves.get(code)
    net = None
    if curve:
        net = Decimal(0)
        for when, running in curve:
            if when < at:
                net = running
            else:
                break
    current = book.get(code, Decimal(0))
    return net, current


def exposure_of(row, curves, book):
    """risk_reducing / risk_adding / none_cancelled / foreign_market, judged at the order's own time."""
    qty, filled = as_decimal(row.get("qty"), "qty"), as_decimal(row.get("cum_qty"), "cum_qty")
    status = int(row.get("status") or 0)
    code = code_of(row)
    if code is None:
        return None, "foreign_market", qty, filled, status, None, None
    direction = Decimal(1) if SIDES.get(int(row.get("side") or 0)) == "buy" else Decimal(-1)
    if status == 5 and filled == 0:
        return code, "none_cancelled", qty, filled, status, None, book.get(code, Decimal(0))
    before, current = net_at(curves, code, timestamp(row.get("create_time")), book)

    def reduces(held):
        return (held is not None and held != 0
                and direction != held / abs(held))
    if reduces(before) or reduces(current):
        kind = "risk_reducing"
    else:
        kind = "risk_adding"
    return code, kind, qty, filled, status, before, current


def find_approval(row, code, approvals, created, grace_seconds=120):
    """The approval that could have authorised this order: its own id, then symbol + window."""
    # An id recorded under a placement key is attribution on its own terms: order ids are unique,
    # and an actor shard that names the id but not the symbol still says "this pipeline sent that".
    own = [a for a in approvals if str(row.get("order_id")) in a["recorded_order_ids"]
           and (not a.get("symbol") or str(a["symbol"]).upper().endswith(code))]
    if own:
        return own[0], "order_id_record", None
    candidates = [a for a in approvals if a.get("symbol") and str(a["symbol"]).upper().endswith(code)]
    inside = [a for a in candidates
              if a["window_start"] is not None and a["window_start"] <= created
              and (a["window_end"] is None or created <= a["window_end"] + timedelta(seconds=grace_seconds))]
    if inside:
        return max(inside, key=lambda a: a["window_start"]), "window", None
    earlier = [a for a in candidates if a["window_start"] is not None and a["window_start"] > created]
    if earlier:
        return min(earlier, key=lambda a: a["window_start"]), "outside_window", True
    other = [a for a in candidates if a["window_start"] is not None]
    if other:
        return max(other, key=lambda a: a["window_start"]), "outside_window", False
    return None, None, None


def leg_matches(row, leg, tick, price_ticks):
    """Does this broker row look like this authorised leg? Returns (ok, which_field_failed)."""
    if not leg.get("side_inferred") and leg["side"] != SIDES.get(int(row.get("side") or 0)):
        return False, "side"
    if leg["order_type"] is not None and int(row.get("order_type") or 0) != int(leg["order_type"]):
        return False, "order_type"
    if leg["price"] is not None:
        drift = abs(as_decimal(row.get("price"), "price") - as_decimal(leg["price"], "leg price"))
        if drift > tick * Decimal(price_ticks):
            return False, "price"
    if leg["qty"] is not None and as_decimal(row.get("qty"), "qty") > as_decimal(leg["qty"], "leg qty"):
        return False, "qty"
    return True, None


def best_leg(row, approval, tick, price_ticks):
    """Check an opening order against the approval's entry legs and name the most specific failure."""
    legs = [leg for leg in approval["legs"] if leg["role"] == "entry_leg"]
    failures = []
    for leg in legs:
        ok, why = leg_matches(row, leg, tick, price_ticks)
        if ok:
            return True, None
        if why:
            failures.append(why)
    for field in ("qty", "price", "order_type", "side"):
        if field in failures:
            return False, field
    return False, "no_leg"


def mode_at(windows, at):
    for start, end, mode in windows:
        if start <= at and (end is None or at <= end):
            return mode
    return None


def override_windows(override):
    """[(start, end, mode)] from the append-only history, so 'was a halt on then' is answerable."""
    marks = []
    for row in override.get("history") or []:
        stamp = safe_timestamp(row.get("at_utc"))
        if stamp is not None and row.get("mode"):
            marks.append((stamp, row["mode"]))
    if not marks and override.get("set_at_utc"):
        stamp = safe_timestamp(override.get("set_at_utc"))
        if stamp is not None:
            marks.append((stamp, override.get("mode")))
    marks.sort()
    windows = []
    for index, (start, mode) in enumerate(marks):
        windows.append((start, marks[index + 1][0] if index + 1 < len(marks) else None, mode))
    return windows


def describe(code, row, approval, why):
    if code == "foreign_market_order":
        return "symbol %r is outside the US-only scope of this book (ground rule 13)" % row.get("symbol")
    if code == "duplicate_entry_order":
        return "a second opening order for this symbol in the same ET session; one approval authorises one"
    if code == "entry_order_during_override":
        return "created while a human override was blocking entries (halt/flatten)"
    if code in LEG_FAILURE:
        return "outside what %s authorised (entry-leg check failed on %s)" % (
            (approval or {}).get("verdict_id"), why)
    if code == "entry_order_before_evidence":
        return ("created before the nearest approval's evidence was captured (%s) — an approval "
                "written after a trade is not an approval" % (approval or {}).get("verdict_id"))
    return "no approval record (gate verdict, actor shard or DECISION_LOG row) covers this order"


def instrument_class(code):
    """equity / derivative / other, from the ticker alone: what this pipeline could have sent."""
    if not code:
        return "other"
    bare = str(code).upper().split(".")[-1]
    if DERIVATIVE.match(bare):
        return "derivative"
    if EQUITY_LIKE.match(bare):
        return "equity"
    return "other"


def read_universe(path):
    """The names this pipeline can even trade: an order in any other instrument was not sent by it."""
    codes = set()
    if not Path(path).exists():
        return codes
    with open(path, newline="") as source:
        for row in csv.DictReader(source):
            code = code_of({"symbol": row.get("moomoo_symbol") or row.get("ticker")})
            if code:
                codes.add(code)
    return codes


def audit(orders, approvals, book, override, params, now=None, price_ticks=2, window=None,
          universe=()):
    tick = price_tick(params)
    curves = net_curve(orders)
    windows = override_windows(override)
    rows, violations, notes = [], [], []
    openings = {}
    outside_window = 0
    for oid, row in sorted(orders.items(), key=lambda item: (str(item[0]))):
        created = timestamp(row.get("create_time"))
        code, kind, qty, filled, status, before, current = exposure_of(row, curves, book)
        if window and not (window[0] <= created < window[1]):
            outside_window += 1
            notes.append({"order_id": oid, "symbol": code, "note": "outside_contest_window",
                          "detail": "created %s, before this book's first audited instant, so no "
                                    "approval of this pipeline could ever have covered it"
                                    % iso(created)})
            rows.append({"order_id": oid, "symbol": code or str(row.get("symbol")),
                         "side": SIDES.get(int(row.get("side") or 0), str(row.get("side"))),
                         "qty": str(qty), "filled": str(filled), "price": str(row.get("price")),
                         "order_type": ORDER_TYPES.get(int(row.get("order_type") or 0),
                                                        str(row.get("order_type"))),
                         "status": status, "exposure": "outside_contest_window",
                         "created_at_utc": iso(created), "source": row.get("_source"),
                         "matched_by": None, "approving": None, "violations": []})
            continue
        why = None
        codes = []
        approval = None
        matched_by = None
        if code is None:
            codes.append("foreign_market_order")
        else:
            approval, matched_by, before_evidence = find_approval(row, code, approvals, created)
        if code is not None and kind == "risk_adding":
            covered = approval is not None and matched_by in ("order_id_record", "window")
            if not covered:
                codes.append("entry_order_before_evidence" if approval and before_evidence
                             else "unapproved_entry_order")
            elif approval["plan"] is not None and approval["legs"]:
                # Tolerance needs a leg plan. A DECISION_LOG row attributes an order id to the
                # pipeline but its `entry` column is the planned edge, not the price the executor
                # was authorised to send, so checking drift against it would flag every trade.
                leg_ok, why = best_leg(row, approval, tick, price_ticks)
                if not leg_ok:
                    codes.append(LEG_FAILURE.get(why, "unapproved_entry_order"))
            else:
                notes.append({"order_id": oid, "symbol": code, "note": "approval_without_leg_plan",
                              "detail": "%s attributes this order to the pipeline but records no leg "
                                        "plan, so quantity and price are unchecked"
                                        % approval["verdict_id"]})
        equity = instrument_class(code) == "equity" if code else False
        if "unapproved_entry_order" in codes and not equity:
            codes.remove("unapproved_entry_order")
            notes.append({"order_id": oid, "symbol": code,
                          "note": "unapproved_order_not_a_tradable_instrument",
                          "detail": "%s is a %s, not a US equity share class: no Template in this "
                                    "pipeline holds an option-order tool and scan works the S&P 500 "
                                    "list, so this is a human or a pre-existing position. Reported, "
                                    "not halted." % (code, instrument_class(code))})
        elif "unapproved_entry_order" in codes and universe and code not in universe:
            notes.append({"order_id": oid, "symbol": code, "note": "order_symbol_outside_universe",
                          "detail": "a US equity ticker that is not in the %d-name allowlist this "
                                    "pipeline works from — still a violation, since a stale or "
                                    "spoofed shard could name anything" % len(universe)})
        if kind == "risk_adding":
            session = created.astimezone(ET).date().isoformat()
            openings.setdefault((code, session), []).append(oid)
            if len(openings[(code, session)]) > 1:
                codes.append("duplicate_entry_order")
        # Under halt/flatten no opening order may exist at all, approved or not: an approval that
        # was granted before the override does not survive it. Under manual the same order is
        # expected, because manual exists to let Florence trade by hand.
        override_mode = mode_at(windows, created) if kind == "risk_adding" and equity else None
        if override_mode == "manual":
            notes.append({"order_id": oid, "symbol": code, "note": "manual_order",
                          "detail": "sent while override=manual, which authorises hand trades"})
        elif override_mode in ENTRY_BLOCKING:
            codes.append("entry_order_during_override")
        if kind == "none_cancelled" and not codes:
            notes.append({"order_id": oid, "symbol": code, "note": "cancelled_no_exposure",
                          "detail": "cancelled unfilled: never created exposure, legal under every mode"})
        if kind == "risk_reducing" and not codes:
            notes.append({"order_id": oid, "symbol": code, "note": "exit_needs_no_approval",
                          "detail": "close-side order against an open position: never blocked (N80)"})
        for name in codes:
            violations.append({"code": name, "order_id": oid, "symbol": code,
                               "side": SIDES.get(int(row.get("side") or 0), str(row.get("side"))),
                               "qty": str(qty), "filled": str(filled), "price": str(row.get("price")),
                               "order_type": ORDER_TYPES.get(int(row.get("order_type") or 0),
                                                              str(row.get("order_type"))),
                               "created_at_utc": iso(created),
                               "approving": None if approval is None else {
                                   "verdict_id": approval["verdict_id"],
                                   "source": Path(approval["source"]).name,
                                   "window_start": iso(approval["window_start"]),
                                   "window_end": iso(approval["window_end"])},
                               "detail": describe(name, row, approval, why)})
        rows.append({"order_id": oid, "symbol": code or str(row.get("symbol")),
                     "instrument": instrument_class(code),
                     "position_evidence": None if code is None else
                     {"net_before_order": None if before is None else str(before),
                      "net_at_read": str(current)},
                     "side": SIDES.get(int(row.get("side") or 0), str(row.get("side"))),
                     "qty": str(qty), "filled": str(filled), "price": str(row.get("price")),
                     "order_type": ORDER_TYPES.get(int(row.get("order_type") or 0),
                                                   str(row.get("order_type"))),
                     "status": status, "exposure": kind, "created_at_utc": iso(created),
                     "update_time_utc": iso(safe_timestamp(row.get("update_time"))),
                     "source": row.get("_source"), "matched_by": matched_by,
                     "approving": None if approval is None else {
                         "verdict_id": approval["verdict_id"], "verdict": approval["verdict"],
                         "source": Path(approval["source"]).name, "tick": approval["tick"],
                         "approved_at_utc": iso(approval["window_start"]),
                         "valid_until_utc": iso(approval["window_end"])},
                     "violations": codes})
    verdict = "VIOLATION" if violations else "CLEAN"
    return {"schema": SCHEMA, "kind": "order_audit", "generated_at_utc": iso(now),
            "verdict": verdict, "orders_read": len(rows),
            "orders_outside_contest_window": outside_window,
            "audited_window": None if not window else [iso(window[0]), iso(window[1])],
            "violations": violations, "notes": notes,
            "override_at_audit_time": {"mode": override.get("mode"),
                                       "entry_blocked": bool(override.get("entry_blocked")),
                                       "fail_closed": bool(override.get("fail_closed"))},
            "halt_worthy": bool(violations), "residual_windows": list(RESIDUAL_WINDOWS),
            "enforcement": ("detected after the send. Prevention comes from the compiled tool "
                            "surface (only pam-3-executor holds sim_trade_input_order) and from "
                            "--verify-approval immediately before the send; neither is a "
                            "broker-side guarantee."),
            "rows": rows}


# ---------------------------------------------------------------- pre-submit half


def verify_approval(approval_path, snapshot_paths, params, now, price_ticks=2):
    """Is this approval still true? For the executor to call in the same shell as the send."""
    result = {"check": "verify_approval", "pass": False, "reject_reasons": [],
              "approval": None, "intervening_orders": [], "orders_in_flight": []}
    try:
        raw = json.loads(Path(approval_path).read_text())
        verdict = str(raw.get("verdict") or "").upper() if isinstance(raw, dict) else None
    except (ValueError, OSError) as exc:
        result["reject_reasons"].append("approval_shard_unreadable: %s" % exc)
        return result
    if verdict and not verdict.startswith("PASS"):
        result["reject_reasons"].append("verdict_not_pass")
    approval = approvals_from_shard(approval_path, params)
    if approval is None:
        result["reject_reasons"].append("approval_shard_has_no_approved_order")
        return result
    if approval["verdict"] not in ("PASS", "PASSED"):
        result["reject_reasons"].append("verdict_not_pass")
    if approval["window_start"] is None:
        result["reject_reasons"].append("approval_evidence_uncaptured")
    if result["reject_reasons"]:
        return result
    orders = {}
    for path in snapshot_paths:
        try:
            orders.update(broker_orders(load_snapshot(path), str(path)))
        except (ValueError, KeyError, OSError) as exc:
            result["reject_reasons"].append("broker_history_incomplete: %s" % exc)
    if result["reject_reasons"]:
        return result
    tick = price_tick(params)
    code = str(approval["symbol"] or "").upper()
    for oid, row in sorted(orders.items()):
        created = timestamp(row.get("create_time"))
        status = int(row.get("status") or 0)
        # The broker's own book is the lock: anything resting on this symbol that is not this
        # approval's own recorded id means somebody else is already in this trade.
        if code and str(row.get("symbol") or "").upper().endswith(code.split(".")[-1]) \
                and status not in TERMINAL and oid not in approval["recorded_order_ids"]:
            result["orders_in_flight"].append({"order_id": oid, "status": status,
                                               "created_at_utc": iso(created)})
        if oid in approval["recorded_order_ids"]:
            continue
        leg_ok = any(leg_matches(row, leg, tick, price_ticks)[0] for leg in approval["legs"])
        if leg_ok and created >= approval["window_start"]:
            continue
        if created > approval["window_start"]:
            result["intervening_orders"].append({
                "order_id": oid, "symbol": code_of(row) or str(row.get("symbol")),
                "created_at_utc": iso(created),
                "side": SIDES.get(int(row.get("side") or 0), str(row.get("side"))),
                "qty": str(row.get("qty")), "price": str(row.get("price")),
                "status": status})
    if approval["window_end"] is not None and now > approval["window_end"]:
        result["reject_reasons"].append("approval_window_expired")
    if result["intervening_orders"]:
        result["reject_reasons"].append("intervening_order_since_evidence")
    if result["orders_in_flight"]:
        result["reject_reasons"].append("duplicate_exposure")
    result["approval"] = {"verdict_id": approval["verdict_id"], "source": str(approval["source"]),
                          "symbol": approval["symbol"], "legs": approval["legs"],
                          "approved_at_utc": iso(approval["window_start"]),
                          "valid_until_utc": iso(approval["window_end"]),
                          "snapshot_sha256": approval["snapshot_sha256"]}
    result["pass"] = not result["reject_reasons"]
    return result


# ---------------------------------------------------------------- writing


def contest_window(params, date_from=None, date_to=None):
    """Audit only orders inside the contest's own sessions: an older order in the account is not
    something this pipeline could ever have approved, and calling it a violation would be noise."""
    first = date_from or params.get("contest_first_session")
    last = date_to or params.get("contest_last_session")
    if not first or not last:
        return None
    start = datetime.fromisoformat(str(first)).replace(tzinfo=ET)
    end = datetime.fromisoformat(str(last)).replace(tzinfo=ET) + timedelta(days=1)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def build_report(runs_dir, snapshots, decision_log, override_path, params, price_ticks,
                 session_date, now, window=None, universe=()):
    orders, evidence, incomplete = {}, [], []
    book = {}
    for path in snapshots:
        try:
            data = load_snapshot(path)
            orders.update(broker_orders(data, str(path)))
            book.update(position_book(data))
            evidence.append({"path": str(path), "sha256": sha256(path),
                             "captured_at": data.get("captured_at"),
                             "history_start": data.get("history_start"),
                             "account_id": data.get("account_id")})
        except (ValueError, KeyError, OSError) as exc:
            incomplete.append("%s: %s" % (path, exc))
    approvals, shards, skipped = collect_approvals(runs_dir, decision_log, params)
    if session_date:
        window = window or contest_window(params, session_date, session_date)
        approvals = [a for a in approvals if not a.get("session") or a["session"] == session_date]
    override = read_override(override_path)
    report = audit(orders, approvals, book, override, params, now=now, price_ticks=price_ticks,
                   window=window, universe=universe)
    report["evidence"] = {"snapshots": evidence, "shards_read": len(shards), "shards_unreadable": skipped,
                          "approvals_read": len(approvals), "runs_dir": str(runs_dir),
                          "decision_log": str(decision_log),
                          "universe_size": len(universe),
                          "override_path": str(override_path)}
    report["incomplete_reads"] = incomplete
    if incomplete and not orders:
        report["verdict"] = "INCOMPLETE"
        report["halt_worthy"] = False
        report["next_step"] = ("no readable broker history, so the audit cannot clear anything. "
                               "Re-run against a fresh *-snapshot.json. Entries are unaffected: "
                               "compliance.py reads order_pages itself and raises on the same "
                               "failure, so a blind history already refuses an entry.")
    return report


def apply_halt(report, override_path, halt):
    report["halt_applied"] = False
    if not halt:
        return
    if not report["halt_worthy"]:
        return
    current = read_override(override_path)
    if current["mode"] == "halt" and current["fail_closed"]:
        report["halt_note"] = "override already fail-closed to halt; nothing changed"
        return
    try:
        previous = json.loads(Path(override_path).read_text())
    except (OSError, ValueError):
        previous = {"mode": current.get("mode"), "history": current.get("history") or []}
    codes = sorted({row["code"] for row in report["violations"]})
    record = render("halt", "unapproved_order_detected: order_audit found %d violation(s) [%s]"
                    % (len(report["violations"]), ",".join(codes)),
                    "order_audit.py (N96)", previous, source="order_audit.json")
    save(record, override_path)
    report["halt_applied"] = True
    report["halt_override_path"] = str(override_path)
    report["halt_warning"] = ("automation entries are refused from the moment this file is committed "
                              "and pushed. Review cloud/state/risk/order_audit.json, then "
                              "scripts/p178_override.sh resume.")


# ---------------------------------------------------------------- cli


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs-dir", default=str(RUNS))
    parser.add_argument("--snapshot", action="append", default=[],
                        help="raw broker snapshot with order_pages; repeatable")
    parser.add_argument("--latest", type=int, default=0,
                        help="also read the N newest *snapshot*.json under --runs-dir (default 0)")
    parser.add_argument("--decision-log", default=str(DECISION_LOG))
    parser.add_argument("--override", default=str(OVERRIDE_PATH))
    parser.add_argument("--universe", default=str(UNIVERSE),
                        help="names this pipeline can trade; an order in any other instrument is "
                             "reported but is not an automation breach")
    parser.add_argument("--params", default=str(DEFAULT_PARAMS))
    parser.add_argument("--price-ticks", type=int, default=2,
                        help="ticks an approved leg price may drift before it is flagged")
    parser.add_argument("--session-date", default=None, help="YYYY-MM-DD (ET) to restrict approvals to")
    parser.add_argument("--date-from", default=None, help="audit orders from this ET date "
                                                          "(default: contest_first_session)")
    parser.add_argument("--date-to", default=None, help="audit orders up to this ET date "
                                                        "(default: contest_last_session)")
    parser.add_argument("--all-orders", dest="window_all", action="store_true",
                        help="audit every order in the history, including pre-contest ones")
    parser.add_argument("--now", default=None, help="ISO instant for the audit stamp (default: real UTC now)")
    parser.add_argument("--out", default=str(AUDIT_PATH))
    parser.add_argument("--halt-on-violation", dest="halt", action="store_true", default=True)
    parser.add_argument("--no-halt-on-violation", dest="halt", action="store_false")
    parser.add_argument("--print-only", action="store_true",
                        help="report to stdout, write nothing, change no override (tests and drills)")
    parser.add_argument("--verify-approval", metavar="SHARD.json", default=None,
                        help="pre-submit mode: needs --snapshot; prints pass/reject, exits 0/2")
    args = parser.parse_args(argv)
    params = load_params(args.params)
    now = timestamp(args.now) if args.now else datetime.now(timezone.utc).replace(microsecond=0)

    if args.verify_approval:
        if not args.snapshot:
            parser.error("--verify-approval needs at least one --snapshot")
        result = verify_approval(args.verify_approval, [Path(p) for p in args.snapshot], params,
                                 now, args.price_ticks)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["pass"] else 2

    snapshots = [Path(p) for p in args.snapshot]
    if args.latest:
        found = sorted((p for p in Path(args.runs_dir).glob("*/*snapshot*.json")), key=lambda p: p.name)
        for path in found[-args.latest:]:
            if path in snapshots:
                continue
            try:
                load_snapshot(path)
            except (ValueError, OSError):
                continue
            snapshots.append(path)
    if not snapshots:
        parser.error("no readable broker snapshot: pass --snapshot, or --latest N")
    window = None if args.window_all else contest_window(params, args.date_from, args.date_to)
    report = build_report(Path(args.runs_dir), snapshots, args.decision_log, args.override,
                          params, args.price_ticks, args.session_date, now, window=window,
                          universe=read_universe(args.universe))
    apply_halt(report, args.override, args.halt and not args.print_only)
    report["print_only"] = bool(args.print_only)
    if args.print_only:
        report["written"] = None
    else:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        report["written"] = str(args.out)
    print(json.dumps({key: report.get(key) for key in
                      ("verdict", "orders_read", "violations", "halt_worthy", "halt_applied",
                       "written", "print_only", "incomplete_reads")}, indent=2, sort_keys=True))
    return 0 if report["verdict"] == "CLEAN" else 2


if __name__ == "__main__":
    sys.exit(main())
