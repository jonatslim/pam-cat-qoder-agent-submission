#!/usr/bin/env python3
"""Contest checks with fee-aware sizing and persistent broker-NAV drawdown evidence."""

import argparse
import copy
import csv
import hashlib
import json
import sys
import tempfile
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from sizing import (DEFAULT_PARAMS, ENTRY_ORDER_TYPES, entry_order_type, fill_price,
                    evaluate as size_candidate, load_params, round_reference)
from risk_state import assess as assess_risk, load_records, save_record
from override_state import read_override, render as render_override

RISK_DIRECTORY = Path(__file__).resolve().parents[1] / "cloud/state/risk"
# N50: the one file a human writes to take control. Read on the entry branch only (see `check`).
OVERRIDE_STATE = RISK_DIRECTORY / "override.json"
# --selftest must stay hermetic: a live `halt` on the machine would otherwise fail every entry case
# for a reason the selftest is not testing. Its parent directory does not exist, so `read_override`
# takes the FileNotFoundError arm and answers `none` deterministically.
SELFTEST_NO_OVERRIDE = str(Path(tempfile.gettempdir()) / "p178-selftest-absent" / "override.json")

ROOT = Path(__file__).resolve().parents[1]
CALENDAR = ROOT / "cloud/state/inputs/closed_dates.csv"
BLACKOUT = ROOT / "cloud/state/inputs/event_blackout.csv"
UNIVERSE = ROOT / "cloud/universe/sp500_moomoo.csv"
UNTRADEABLE = ROOT / "cloud/universe/untradeable_2026-11-19.csv"
# D4's per-family verdict, published by scripts/d4_check.py from the committed decision log.
D4_STATUS = str(RISK_DIRECTORY / "d4_status.json")
D4_META_KEY = "meta"
D4_RETIRED = "RETIRED"
D4_REFUSE_REASON = "family_retired_d4"
ET = ZoneInfo("America/New_York")
UTC = timezone.utc

# §0.3 rule 1, verbatim: "no new entries within ±15 min of a star >= 3 print".
BLACKOUT_MIN_STARS = 3
BLACKOUT_WINDOW_MINUTES = 15

# N113: the fallback when pam_params.csv carries no books_allowed row. strict alone was D3's wording and
# it refused every bullet the pipeline ever produced, because nothing could yet find an LP level.
DEFAULT_BOOKS = "strict|loose"


def timestamp(value):
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
        value = float(value)
        if value > 100000000000000:
            value /= 1000000
        elif value > 100000000000:
            value /= 1000
        return datetime.fromtimestamp(value, UTC)
    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timestamps must include an offset")
    return result.astimezone(UTC)


def decimal(value):
    if isinstance(value, bool):
        raise ValueError("boolean is not a financial number")
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError("non-finite financial number")
    return result


def nonnegative(value):
    result = decimal(value)
    if result < 0:
        raise ValueError("negative quantity or balance")
    return result


def symbol(value):
    value = str(value).strip().upper()
    if value.startswith("US."):
        return value
    if any(value.startswith(p) for p in ("HK.", "SG.", "CN.", "MY.", "JP.", "AU.")):
        raise ValueError("non-US symbol")
    return "US." + value


def read_calendar(path):
    with open(path, newline="") as source:
        return {row["et_session_date"]: row for row in csv.DictReader(source)}


def minutes_of_day(value):
    """closed_dates.csv and pam_params.csv store deadlines as HHMM; None when a session has none."""
    if value in (None, ""):
        return None
    digits = str(value).strip()
    if not digits.isdigit():
        raise ValueError("invalid HHMM deadline")
    return int(digits) // 100 * 60 + int(digits) % 100


def earnings_window(when):
    """§0.3 rule 4 for a per-ticker earnings print (W10). A US large-cap prints pre-open or after the
    close, where a +/-15 min window around `ts_et` holds no entry minute and the row would be inert. So
    the name's NEW entries are barred for the whole session the print gaps: the print day for a
    pre-open/intraday release; for a post-close one the print day too (with hold_overnight an entry that
    day would be carried through the print) AND the next weekday, through its 16:00 ET. Exits are never
    gated here. A holiday after a post-close print is not known to
    this function (read_blackout has no calendar); the window then ends on the closed day and the gap
    session is not covered, which a row for that case must state in `source`."""
    day = when.replace(hour=0, minute=0, second=0, microsecond=0)
    if when.hour < 16:
        return day, day.replace(hour=16)
    nxt = day + timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += timedelta(days=1)
    return day, nxt.replace(hour=16)


def read_blackout(path):
    """Parse the §0.3 event table. `ts_et` is naive ET (§0.3 header: slide times are ET)."""
    with open(path, newline="") as source:
        reader = csv.DictReader(source)
        if not {"ts_et", "ticker_or_macro", "star", "kind"} <= set(reader.fieldnames or ()):
            raise ValueError("event_blackout.csv requires ts_et, ticker_or_macro, star, kind")
        events = []
        for row in reader:
            when = datetime.fromisoformat(str(row["ts_et"]).strip())
            if when.tzinfo is not None:
                raise ValueError("event_blackout ts_et must be naive ET")
            when = when.replace(tzinfo=ET)
            label = str(row["ticker_or_macro"]).strip()
            kind = str(row["kind"]).strip()
            is_earnings = label.lower() != "macro" and kind.startswith("earnings")
            if is_earnings:
                window_start, window_end = earnings_window(when)
            else:
                window_start = when - timedelta(minutes=BLACKOUT_WINDOW_MINUTES)
                window_end = when + timedelta(minutes=BLACKOUT_WINDOW_MINUTES)
            events.append({
                "ts_et": str(row["ts_et"]).strip(), "at": when, "earnings": is_earnings,
                "ticker_or_macro": label, "star": int(str(row["star"]).strip()),
                "kind": str(row["kind"]).strip(), "source": str(row.get("source") or "").strip(),
                "symbol": None if label.lower() == "macro" else symbol(label),
                "window_start": window_start, "window_end": window_end})
    return events


def load_blackout(path):
    """Fail closed: an unreadable table is an error the entry path must refuse on (N79)."""
    try:
        return read_blackout(path), None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [], "event_blackout_unavailable: " + str(exc)


def read_untradeable(path):
    """Parse the names the venue will not accept at all (N8/N57: the 25 ETF-flagged REITs that answer
    `ret_code -5` on 5830214). A row may be named by `moomoo_symbol` (`US.WY`) or by the bare ticker the
    §4 log stores (`WY`); both normalise through `symbol()` to the key this module compares on, because
    a list that matches nothing is indistinguishable from a list that is empty."""
    with open(path, newline="") as source:
        reader = csv.DictReader(source)
        fields = set(reader.fieldnames or ())
        if "moomoo_symbol" not in fields and "ticker" not in fields:
            raise ValueError("untradeable CSV needs a moomoo_symbol or ticker column")
        names = set()
        for row in reader:
            for column in ("moomoo_symbol", "ticker"):
                value = str(row.get(column) or "").strip()
                if value:
                    names.add(symbol(value))
    return names


def load_untradeable(path):
    """Fail OPEN, deliberately the opposite of `load_blackout`: an absent list must not veto every entry,
    because D9 says take every qualifying setup. The cost of getting this wrong is one broker reject and
    one log row, not a frozen book."""
    try:
        return read_untradeable(path), None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return set(), "untradeable_list_unavailable: " + str(exc)


def read_d4_status(path):
    """Parse D4's verdict file (CONTEST_PLAN D4, §2.6; written by scripts/d4_check.py): family records
    at the top level beside a reserved `meta` block. `status` is the one field this module needs, and a
    record without it is not a verdict, so it is dropped rather than guessed at. Family membership comes
    from the file's own `setup_classes`/`setup_spellings` lists: a second copy of §2.6's grouping here is
    how one setup ends up retired in one file and traded in another."""
    with open(path) as source:
        doc = json.load(source)
    if not isinstance(doc, dict):
        raise ValueError("d4_status.json holds %s, not an object" % type(doc).__name__)
    families = {key: value for key, value in sorted(doc.items())
                if key != D4_META_KEY and isinstance(value, dict) and value.get("status")}
    if not families:
        raise ValueError("d4_status.json carries no family record with a status")
    return families


def load_d4_status(path):
    """Fail OPEN, the same discipline as `load_untradeable` and the opposite of `load_blackout`: a kill
    switch that cannot be read must not veto every entry. D4 exists to retire one strategy that has
    proved itself a loser on fifty realized outcomes; an unreadable file freezing the whole book would be
    a worse outcome than one more trade in a family that maybe should have stopped."""
    try:
        return read_d4_status(path), None
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return {}, "d4_status_unavailable: " + str(exc)


def d4_family_for(families, setup_class):
    """The D4 family a proposed entry belongs to, or None when the evidence cannot be attributed."""
    want = str(setup_class or "").strip().upper()
    if not want:
        return None
    for family, record in families.items():
        spellings = set()
        for column in ("setup_classes", "setup_spellings"):
            spellings.update(str(member).strip().upper() for member in (record.get(column) or []))
        if want in spellings:
            return family
    return None


def blackout_status(events, code, now, error=None):
    """§0.3 rule 1 windows, [print − 15 min, print + 15 min) — the same closed-start/open-end
    convention clock() uses for the day's entry window. Feeds NEW entries only."""
    local = now.astimezone(ET)
    hits = [] if error else [event for event in events
                             if event["star"] >= BLACKOUT_MIN_STARS
                             and event["symbol"] in (None, code)
                             and event["window_start"] <= local < event["window_end"]]
    return {"status": "unavailable" if error else ("blocked" if hits else "open"),
            "error": error, "min_stars": BLACKOUT_MIN_STARS,
            "window_minutes": BLACKOUT_WINDOW_MINUTES, "checked_at_et": local.isoformat(),
            "entries_blocked": bool(hits),
            "events": [{"ts_et": event["ts_et"], "ticker_or_macro": event["ticker_or_macro"],
                        "star": event["star"], "kind": event["kind"], "source": event["source"],
                        "window_start_et": event["window_start"].isoformat(),
                        "window_end_et": event["window_end"].isoformat()} for event in hits]}


def audit_blackout(events, params, calendar):
    """N25 — walk every row against the flatten deadline, not only the entry gate. An entry-only
    blackout is worse than none when it leaves the book open across a print that is followed by a
    closed day (§0.3 rule 2's original bug). Exits are exempt by construction, so only that carry
    fails; `flatten_minute_inside_window` is a flag for the prompts, never a veto."""
    rows = []
    open_at = minutes_of_day(params["entry_window_start_et"])
    first, last = params["contest_first_session"], params["contest_last_session"]
    for event in events:
        day = event["at"].date()
        key = day.isoformat()
        session_row = calendar.get(key, {})
        session = (first <= key <= last
                   and session_row.get("kind") in ("normal", "early_flatten", "half_day"))
        stop = minutes_of_day(session_row.get("entries_stop_et")) if session else None
        flatten = minutes_of_day(session_row.get("close_out_et")) if session else None
        print_at = event["at"].hour * 60 + event["at"].minute
        window_start = event["window_start"].hour * 60 + event["window_start"].minute
        window_end = event["window_end"].hour * 60 + event["window_end"].minute
        following = calendar.get((day + timedelta(days=1)).isoformat(), {})
        gated = session and event["star"] >= BLACKOUT_MIN_STARS and stop is not None and print_at < stop
        flags = {
            "below_star_threshold": event["star"] < BLACKOUT_MIN_STARS,
            "no_session_entry_window": not session,
            "print_after_flatten": bool(flatten is not None and flatten <= print_at),
            "print_before_open": bool(session and print_at <= open_at),
            "stranded_exits_into_closed_day": bool(gated and flatten is not None and flatten > print_at
                                                   and print_at >= open_at
                                                   and following.get("kind") == "market_closed"),
            "flatten_minute_inside_window": bool(flatten is not None and not event.get("earnings")
                                                 and window_start <= flatten < window_end),
        }
        rows.append({"ts_et": event["ts_et"], "ticker_or_macro": event["ticker_or_macro"],
                    "star": event["star"], "kind": event["kind"], "source": event["source"],
                    "session_date_et": key, "session_kind": session_row.get("kind"),
                    "entries_stop_et": session_row.get("entries_stop_et"),
                    "close_out_et": session_row.get("close_out_et"),
                    "next_session_date_et": (day + timedelta(days=1)).isoformat(),
                    "next_session_kind": following.get("kind"),
                    "no_entry_window_et": [event["window_start"].isoformat(),
                                           event["window_end"].isoformat()],
                    "exits_exempt_from_blackout": True,
                    **flags, "ok": not flags["stranded_exits_into_closed_day"]})
    return rows


HOLD_OVERNIGHT_ENTRIES_STOP = 1600  # the regular close, ET HHMM: entries are allowed through 15:59


def hold_overnight(params):
    """N126: the staged switch. Anything other than the literal string "1" is OFF, so a missing, blank or
    malformed row keeps today's behaviour (entries stop at the calendar's entries_stop_et, flatten at
    close_out_et)."""
    return str((params or {}).get("hold_overnight", "0")).strip() == "1"


def baseline_is_eligible(held, pending, fills_today, hour, session_kind, in_contest, nav, params):
    """May this observation freeze the day's opening NAV? Today's rule: the book is FLAT, nothing pending, no
    fill since ET midnight, 09:00 ET or later, a trading session inside the contest, NAV > 0.
    N126: with hold_overnight a position (and its resting target) carried from an earlier session must not
    make the baseline impossible - otherwise tomorrow's daily_opening_nav_missing refuses every entry and the
    monitors report FAIL even when nothing is wrong. Then 'flat' and 'nothing pending' are not required; the
    rest is unchanged, in particular NO FILL SINCE ET MIDNIGHT: a baseline can never be taken after the
    day's own trading has begun, so the 2% daily threshold is still measured from the true session opening."""
    carried_ok = hold_overnight(params) or (not held and not pending)
    return bool(carried_ok and not fills_today and hour >= 9
                and session_kind in ("normal", "early_flatten", "half_day") and in_contest and nav > 0)


def clock(now, params, calendar, blackout=None):
    def finish(result):
        # A blackout can only ever take entries away. flatten_due is calendar-driven and is
        # never gated here, so no event window can hold the book past the deadline (N25).
        if blackout is not None:
            result["blackout"] = blackout
            if result["entries_allowed"] and blackout["status"] != "open":
                result["entries_allowed"] = False
                result["reason"] = ("event_blackout" if blackout["status"] == "blocked"
                                    else "event_blackout_unavailable")
        return result

    local = now.astimezone(ET)
    day = local.date().isoformat()
    row = calendar.get(day)
    result = {"session_date_et": day, "now_et": local.isoformat(),
              "entries_allowed": False, "flatten_due": True, "reason": "unknown_session"}
    if not params["contest_first_session"] <= day <= params["contest_last_session"]:
        result["reason"] = "outside_contest"
        return finish(result)
    if not row or row["kind"] not in ("normal", "early_flatten", "half_day"):
        result["reason"] = "closed_or_unknown_session"
        return finish(result)
    if not row["entries_stop_et"] or not row["close_out_et"]:
        return finish(result)
    start = int(params["entry_window_start_et"])
    stop, flatten = int(row["entries_stop_et"]), int(row["close_out_et"])
    if not start <= stop <= flatten:
        raise ValueError("invalid session deadlines")
    hhmm = local.hour * 100 + local.minute
    if hold_overnight(params) and row["kind"] == "normal":
        # N126 (Florence 2026-11-20): NO entry cutoff and NO forced close on an ORDINARY session - positions
        # are carried overnight to their stop/target. Entries run to the regular close (the 15:45 ET tick must
        # be able to enter) and the calendar never makes flatten_due true. Special sessions (early_flatten,
        # half_day: 25 Nov Beige Book, 27 Nov final day) keep their own rows untouched.
        stop = HOLD_OVERNIGHT_ENTRIES_STOP
        result.update(entries_allowed=start <= hhmm < stop, flatten_due=False,
                      entries_stop_et=str(stop), close_out_et=row["close_out_et"], hold_overnight=True,
                      reason="entry_window" if start <= hhmm < stop else "outside_entry_window")
        return finish(result)
    result.update(entries_allowed=start <= hhmm < stop, flatten_due=hhmm >= flatten,
                  entries_stop_et=row["entries_stop_et"], close_out_et=row["close_out_et"],
                  reason="entry_window" if start <= hhmm < stop else "outside_entry_window")
    return finish(result)


def response(snapshot, key):
    result = snapshot[key]
    if not isinstance(result, dict) or result.get("ret_code") != 0:
        raise ValueError(key + " broker read failed")
    if not isinstance(result.get("data"), dict):
        raise ValueError(key + " has no broker data")
    return result["data"]


# N97 (Florence 2026-11-20, reading the organiser's SGT calendar committed as
# _temp/organiser_calendar_sgt_2026-11-20.png): the 200-executed-order "per day" is the
# pre-market-to-after-hours window of ONE US trading date — 17:00 SGT through 09:00 SGT(+1d), which is
# 04:00-20:00 ET — so the counter RESETS at 17:00 SGT. That retires the conservative rolling-24h window
# counted while the boundary was unclear. SGT is UTC+8 with no DST, so every quota day opens at 09:00 UTC;
# subtracting that anchor leaves the UTC date, which for the whole EST contest is the same date the ET
# session key of `--mode clock` and `closed_dates.csv` already uses. 27 Nov's half day needs no special
# case: its last after-hours print (06:00 SGT 28 Nov) still keys 27 Nov.
QUOTA_RESET_PARAM = "quota_day_reset_sgt"
QUOTA_RESET_DEFAULT = "1700"
SGT_OFFSET_HOURS = 8


def quota_reset_utc_hour(params):
    """The UTC hour at which the quota day resets, read off `quota_day_reset_sgt` rather than hard-coded."""
    raw = str(params.get(QUOTA_RESET_PARAM) or QUOTA_RESET_DEFAULT).strip()
    if not raw.isdigit() or len(raw) not in (3, 4):
        raise ValueError("%s must be HHMM in SGT, not %r" % (QUOTA_RESET_PARAM, raw))
    hour = int(raw[:-2])
    if hour > 23:
        raise ValueError("%s is not an hour of the day: %r" % (QUOTA_RESET_PARAM, raw))
    return (hour - SGT_OFFSET_HOURS) % 24


def quota_day_key(moment, params):
    """The quota day containing `moment`: the session date whose 17:00 SGT reset opened it (N97)."""
    return (moment.astimezone(UTC) - timedelta(hours=quota_reset_utc_hour(params))).date()


def quota_day_window(day, params):
    """`[open, close)` of quota day `day` as aware UTC datetimes: one reset to the next, exactly 24h."""
    opened = datetime.combine(day, time(0, 0), tzinfo=UTC)
    opened += timedelta(hours=quota_reset_utc_hour(params))
    return opened, opened + timedelta(days=1)


def order_book(snapshot, now, params):
    start = timestamp(snapshot["history_start"])
    day = quota_day_key(now, params)
    begin, end = quota_day_window(day, params)
    if start > begin:
        raise ValueError("order history does not cover the current quota day")
    pages = snapshot["order_pages"]
    if not isinstance(pages, list) or not pages:
        raise ValueError("missing order-history pages")
    orders = {}
    for index, page in enumerate(pages):
        if page.get("ret_code") != 0:
            raise ValueError("order-history read failed")
        pagination = page.get("pagination", {})
        if pagination.get("has_more") is not (index < len(pages) - 1):
            raise ValueError("order history pagination incomplete")
        rows = page.get("data", {}).get("orders")
        if not isinstance(rows, list):
            raise ValueError("missing order rows")
        for row in rows:
            oid = str(row["order_id"])
            if not oid:
                raise ValueError("empty order id")
            if oid in orders and orders[oid] != row:
                raise ValueError("conflicting readbacks for order " + oid)
            orders[oid] = row
    executed, pending = set(), []
    for oid, row in orders.items():
        qty, filled = nonnegative(row["qty"]), nonnegative(row["cum_qty"])
        if filled > qty:
            raise ValueError("filled quantity exceeds order quantity")
        updated = timestamp(row["update_time"])
        if updated > now + timedelta(seconds=5):
            raise ValueError("future order timestamp")
        if filled > 0 and begin <= updated < end:
            executed.add(oid)
        status = int(row["status"])
        if status == 4 and filled != qty:
            raise ValueError("filled status contradicts quantity")
        if status not in (1, 2, 3, 4, 5):
            raise ValueError("unverified broker order status")
        if status not in (4, 5) and filled < qty:
            pending.append((oid, row, qty - filled))
    return executed, pending


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def quoted_spread(snapshot, code, now, params):
    """The candidate's own top-of-book. The spread sizes the friction scenario; the two touches ARE the
    market entry's reference price (N125), so all three come back rather than a caller re-reading the book.
    Returns `(spread, bid, ask)`; every element is a Decimal and none of them may be invented."""
    raw = snapshot["order_book"]
    if not isinstance(raw, dict) or raw.get("ret_code") != 0 or not isinstance(raw.get("data"), list):
        raise ValueError("bid/ask read failed")
    rows = [row for row in raw["data"] if symbol(row["code"]) == code]
    if len(rows) != 1 or not rows[0]["books"]:
        raise ValueError("missing candidate order book")
    bids, asks = [], []
    books = rows[0]["books"]
    # A venue book that carries NO exchange timestamp (exchange_data_time_ms 0: the venue has no data for the name, as
    # ARCA did for LLY and NASDAQ for UNH on 2026-11-20) cannot be aged, and was rejecting the whole candidate as
    # "stale" although the other venue's book was live. It is left OUT of the touch, not accepted: only timestamped
    # books price the entry, each still held to the window. If NO book is timestamped the old refusal stands.
    timed = [b for b in books if _number(b.get("exchange_data_time_ms")) > 0]
    if timed:
        books = timed
    for book in books:
        age = (now - timestamp(book["exchange_data_time_ms"])).total_seconds()
        if not 0 <= age <= float(params["compliance_max_age_seconds"]):
            raise ValueError("stale or future bid/ask")
        if book["bid_flag"] != 1 or book["ask_flag"] != 1:
            raise ValueError("bid/ask unavailable")
        for key, prices in (("bid_list", bids), ("ask_list", asks)):
            levels = book[key]
            if not levels or decimal(levels[0]["price"]) <= 0 or decimal(levels[0]["volume"]) <= 0:
                raise ValueError("empty bid/ask liquidity")
            prices.append(decimal(levels[0]["price"]))
    spread = min(asks) - max(bids)
    if spread < 0:
        raise ValueError("crossed bid/ask")
    return spread, max(bids), min(asks)


def allowed_books(params):
    """N113 (Florence 2026-11-20, D3 amendment): which `candidate.book` values may open a position.
    Read from pam_params.csv `books_allowed`; a missing or blank row means both, so the params file that
    predates the amendment keeps the loosened behaviour and `books_allowed = strict` is the rollback knob."""
    raw = str(params.get("books_allowed") or DEFAULT_BOOKS)
    return {book.strip().lower() for book in raw.replace(",", "|").split("|") if book.strip()}


DEFAULT_COLLAR_ATR = Decimal("0.5")
DEFAULT_ADVERSE_STOP_FRACTION = Decimal("0.5")
# The exchange's own session. The contest's entry window is narrower (and Nov 25/27 narrower still), but
# `entries_allowed` is a strategy rule; this is the venue rule that a market order must never leave the
# book outside regular hours, and it holds even if pam_params.csv is edited to widen the contest window.
REGULAR_HOURS_ET = (930, 1600)


def entry_mode(params):
    """`market` (Florence's 2026-11-20 decision, and the default) or `limit` (the rollback). Same row
    compliance's sizing import reads, so one CSV value moves the leg, the evidence contract and this
    refusal together. An unusable row raises, and the raise lands in `incomplete_or_invalid_evidence`."""
    return entry_order_type(params)


def collar_atr(params):
    """N125's one new risk guard, in ATR20 units: how far the live reference may have run from the
    signal's zone price before the zone is no longer the trade. Blank/missing takes the conservative
    default; zero or negative disables it (an operator who wants the bare market order says so in a row)."""
    raw = str(params.get("entry_max_drift_atr") or "").strip()
    if not raw:
        return DEFAULT_COLLAR_ATR
    try:
        return decimal(raw)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("entry_max_drift_atr must be a nonnegative number of ATR20 units, not %r" % raw)


def adverse_stop_fraction(params):
    """2026-11-28: how much of the signal-to-stop distance the market may already have eaten, TOWARD the stop,
    before the zone is no longer the trade. The collar is symmetric, so a long whose ask had run 94 percent of the
    way down to its stop (CEG 2026-11-25; AMD 2026-11-24; LIN 2026-11-27) still passed the gate and died at the
    executor. Blank takes 0.5; zero or negative switches the guard off."""
    raw = str(params.get("entry_max_adverse_stop_fraction") or "").strip()
    if not raw:
        return DEFAULT_ADVERSE_STOP_FRACTION
    try:
        return decimal(raw)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("entry_max_adverse_stop_fraction must be a fraction of the stop distance, not %r" % raw)


def adverse_drift_toward_stop(direction, entry, stop, reference, params):
    """True when the live reference has moved toward the stop by at least the configured share of the
    entry-to-stop distance. A favourable move never trips it (the collar owns that side)."""
    fraction = adverse_stop_fraction(params)
    distance = abs(decimal(entry) - decimal(stop))
    if fraction <= 0 or distance <= 0:
        return False
    adverse = (decimal(entry) - decimal(reference)) if direction == "long" else (decimal(reference) - decimal(entry))
    return adverse >= fraction * distance


def regular_hours_now(now):
    """True inside the exchange session, so no market order can be sent into a thin book or an auction."""
    local = now.astimezone(ET)
    return REGULAR_HOURS_ET[0] <= local.hour * 100 + local.minute < REGULAR_HOURS_ET[1]


def check(snapshot, params, calendar, universe, now, mode="entry", risk_records=None,
          blackout_events=None, blackout_path=BLACKOUT, untradeable_path=UNTRADEABLE,
          d4_status_path=D4_STATUS, override_path=OVERRIDE_STATE):
    out = {"pass": False, "mode": mode, "reject_reasons": [],
           "clock": clock(now, params, calendar), "broker_remaining_liquidity": None}
    reasons = out["reject_reasons"]
    try:
        if str(snapshot["account_id"]) != params["sim_account_id"] or snapshot["market"] != 100:
            raise ValueError("wrong paper account or account market")
        captured = timestamp(snapshot["captured_at"])
        age = (now - captured).total_seconds()
        if not 0 <= age <= float(params["compliance_max_age_seconds"]):
            raise ValueError("stale or future broker snapshot")
        cash = response(snapshot, "cash")
        positions = response(snapshot, "positions")["positions"]
        if not isinstance(positions, list):
            raise ValueError("missing position rows")
        nav, balance = decimal(cash["total_asset"]), decimal(cash["balance"])
        frozen = nonnegative(cash["hold"])
        long_mv, short_mv = abs(decimal(cash["long_mv"])), abs(decimal(cash["short_mv"]))
        held, quantities, position_ids = {}, {}, set()
        for position in positions:
            qty = abs(decimal(position["qty"]))
            if not qty:
                continue
            pid = str(position["pstn_id"])
            if pid in position_ids:
                raise ValueError("duplicate position id")
            position_ids.add(pid)
            code = symbol(position["symbol"])
            if code not in universe:
                reasons.append("held_security_outside_equity_allowlist")
            mv = abs(decimal(position["mv"]))
            if mv <= 0:
                raise ValueError("open position has no market value")
            held[code] = held.get(code, Decimal(0)) + mv
            quantities[code] = quantities.get(code, Decimal(0)) + qty
        if bool(held) != bool(long_mv + short_mv):
            raise ValueError("cash and position exposure disagree")
        executed, pending = order_book(snapshot, now, params)
        if any(symbol(row["symbol"]) not in universe for oid, row, remaining in pending):
            reasons.append("pending_security_outside_equity_allowlist")
        pending_unexecuted = sum(oid not in executed for oid, row, remaining in pending)
        max_orders = int(params["contest_max_orders"])
        maintenance = long_mv * decimal(params["long_maintenance_margin"]) + short_mv * decimal(params["short_maintenance_margin"])
        initial_margin = long_mv * decimal(params["long_initial_margin"]) + short_mv * decimal(params["short_initial_margin"])
        liquidity_alert = nav <= 0 or nav - maintenance <= 0 or balance - frozen < 0
        out.update(account_id=params["sim_account_id"], captured_at=captured.isoformat(),
                   snapshot_sha256=hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest(),
                   valid_until=(captured + timedelta(seconds=float(params["compliance_max_age_seconds"]))).isoformat(),
                   nav=str(nav), initial_capital=params["contest_initial_capital"],
                   account_net_change_since_start=str(nav - decimal(params["contest_initial_capital"])),
                   account_return_since_start_pct=str((nav / decimal(params["contest_initial_capital"]) - 1) * 100),
                   daily_net_pnl=None, verified_fees=None, verified_interest=None, corporate_action_adjustments=None,
                   executed_orders_lookback=len(executed), pending_orders=len(pending),
                   open_positions=len(position_ids), open_symbols=sorted(held),
                   maintenance_requirement_estimate=str(maintenance),
                   maintenance_headroom_estimate=str(nav - maintenance),
                   initial_margin_requirement_estimate=str(initial_margin), liquidity_alert=liquidity_alert,
                   close_order_slots=max(0, max_orders - len(executed) - pending_unexecuted),
                   # The field keeps its `lookback` name because gate_batch's 23-column CSV and the
                   # dashboards read it; it now counts the quota day named by `quota_day`, not a window.
                   quota_day=quota_day_key(now, params).isoformat(),
                   quota_basis="unique filled order IDs executed in the quota day that resets 17:00 SGT "
                               "= 04:00 ET; partial fills of one ID count once, unfilled cancels and "
                               "amendments do not")
        if len(executed) > max_orders:
            reasons.append("executed_order_limit_already_exceeded")
        if len(position_ids) > int(params["contest_max_positions"]):
            reasons.append("position_limit_already_exceeded")
        if liquidity_alert:
            reasons.append("liquidity_or_maintenance_alert")
        local = captured.astimezone(ET)
        day = local.date().isoformat()
        midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
        fills_today = any(nonnegative(row["cum_qty"]) > 0 and timestamp(row["update_time"]) >= midnight
                          for page in snapshot["order_pages"] for row in page["data"]["orders"])
        baseline_eligible = baseline_is_eligible(
            held, pending, fills_today, local.hour, calendar.get(day, {}).get("kind"),
            params["contest_first_session"] <= day <= params["contest_last_session"], nav, params)
        observation = {"schema": 1, "kind": "observation", "account_id": params["sim_account_id"],
                       "captured_at": captured.isoformat(), "nav": str(nav),
                       "baseline_eligible": baseline_eligible, "snapshot_sha256": out["snapshot_sha256"]}
        out["risk_observation"] = observation
        try:
            initial_risk = assess_risk(risk_records, observation, params, calendar, now)
            observation.update(opening_nav=initial_risk["opening_nav"], daily_halt_latched=initial_risk["daily_halted"])
            out["drawdown"] = assess_risk(risk_records, observation, params, calendar, now)
            out["daily_net_pnl"] = out["drawdown"]["daily_net_pnl"]
            reasons.extend(out["drawdown"]["reject_reasons"])
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            reasons.append("risk_state_unavailable: " + str(exc))
        # N79: the event table is read at the place the order is born. Filling out["blackout"] for
        # every mode is information only — the refusals below sit on the entry branch, past the
        # non-entry return, so a blackout can never gate an exit or the flatten deadline (N25).
        events = blackout_events
        blackout_error = None
        if events is None:
            events, blackout_error = load_blackout(blackout_path)
        out["blackout"] = blackout_status(events, None, now, blackout_error)
        if mode != "entry":
            out["pass"] = not reasons
            return out
        # N50: the human override, read on the entry branch only — same construction as N79 above.
        # read_override() fails CLOSED: a corrupt or unreadable file means mode "halt"; a missing
        # file means "none", so an unset override cannot freeze the book either. Sitting below the
        # non-entry return is what keeps `--mode book`/`clock`/`report` — the exit and flatten paths —
        # unable to see it, so an override can never block a risk-reducing close (N80).
        override = read_override(override_path)
        out["override"] = {"mode": override["mode"], "status": override["status"],
                           "reason": override.get("reason"), "by": override.get("by"),
                           "set_at_utc": override.get("set_at_utc")}
        if override["entry_blocked"]:
            reasons.append("human_override_halt")
        if not out["clock"]["entries_allowed"]:
            reasons.append(out["clock"]["reason"])
        candidate = snapshot["candidate"]
        code = symbol(candidate["symbol"])
        out["blackout"] = blackout_status(events, code, now, blackout_error)
        if blackout_error:
            reasons.append(blackout_error)
        elif out["blackout"]["entries_blocked"]:
            reasons.append("event_blackout")
        if code not in universe:
            reasons.append("equity_allowlist_required")
        if str(candidate.get("book") or "").strip().lower() not in allowed_books(params):
            reasons.append("book_not_permitted")
        # D4 (CONTEST_PLAN D4 + §2.6): a family that has already retired itself on fifty realized outcomes
        # cannot open a new position. This is the place an order is born, so this is where the verdict is
        # read. Two disciplines come with it. It is ENTRY-only: nothing above this point and nothing in the
        # exit or flatten path reads the file, because refusing an exit is how a retired strategy's risk
        # gets carried overnight. And it fails OPEN (see `load_d4_status`): an absent or unparseable file
        # costs one un-retired trade, while a hard failure would cost the whole book.
        setup = str(candidate.get("setup_class") or snapshot.get("setup_class") or "").strip()
        d4_families, d4_error = load_d4_status(d4_status_path)
        d4_family = None if d4_error else d4_family_for(d4_families, setup)
        d4_record = d4_families.get(d4_family) if d4_family else None
        out["d4"] = {"status": "unavailable" if d4_error else (d4_record or {}).get("status")
                             if d4_family else ("unattributed" if not setup else "unknown_setup"),
                     "error": d4_error, "setup_class": setup or None, "family": d4_family,
                     "n": (d4_record or {}).get("n"), "pf": (d4_record or {}).get("pf"),
                     "floor": (d4_record or {}).get("floor"),
                     "retire_below": (d4_record or {}).get("retire_below"),
                     "rule_ref": "D4", "source": str(d4_status_path)}
        if d4_record is None and not d4_error:
            out["d4"]["note"] = ("no family in %s claims setup_class %r, so D4 cannot judge this entry; "
                                 "the entry evidence has to carry setup_class for the gate to bite"
                                 % (Path(str(d4_status_path)).name, setup or "(absent)"))
        if (d4_record or {}).get("status") == D4_RETIRED:
            reasons.append("family_retired_d4: " + d4_family)
        # N110 (implements N7): the venue answers one code, `ret_code -5`, for several causes, so a name it
        # will not take at all is refused HERE, before the order is born, and is never a merit reject. The
        # class is `broker` (ledger_stats.py's BROKER_TOKENS), a third bucket that stays out of both the
        # strategy edge maths and the infrastructure count.
        names, untradeable_error = load_untradeable(untradeable_path)
        out["untradeable"] = {"status": "unavailable" if untradeable_error else "loaded",
                              "error": untradeable_error, "names": len(names),
                              "listed": code in names, "source": str(untradeable_path)}
        if code in names:
            reasons.append("broker_untradeable")
        # N125: the evidence must describe the order the mode actually wants. A market candidate carrying a
        # resting limit's order_type, or the other way round, is evidence about a different trade.
        mode_entry = entry_mode(params)
        if candidate.get("direction") not in ("long", "short"):
            raise ValueError("entry must be a directional order")
        if candidate.get("order_type") != ENTRY_ORDER_TYPES[mode_entry]:
            raise ValueError("entry candidate is order_type %r; pam_params entry_order_type=%s wants %r"
                             % (candidate.get("order_type"), mode_entry, ENTRY_ORDER_TYPES[mode_entry]))
        qty, entry, stop = nonnegative(candidate["quantity"]), decimal(candidate["entry"]), decimal(candidate["stop"])
        if qty < 1 or qty != qty.to_integral_value() or entry <= 0 or stop <= 0:
            raise ValueError("invalid entry quantity or prices")
        if (candidate["direction"] == "long" and stop >= entry) or (candidate["direction"] == "short" and stop <= entry):
            reasons.append("stop_on_wrong_side_of_entry")
        quotes = response(snapshot, "quotes")["snapshot_list"]
        by_code = {}
        for quote in quotes:
            quote_code = symbol(quote["code"])
            if quote_code in by_code:
                raise ValueError("duplicate quote")
            quote_age = (now - timestamp(quote["update_time"])).total_seconds()
            if not 0 <= quote_age <= float(params["compliance_max_age_seconds"]):
                raise ValueError("stale or future market quote")
            if decimal(quote["last_price"]) <= 0:
                raise ValueError("nonpositive market quote")
            by_code[quote_code] = quote
        quote = by_code[code]
        if quote.get("equity_valid") is not True or quote.get("option_valid") is not False or quote.get("trust_valid") is not False:
            reasons.append("not_an_eligible_stock")
        if quote.get("sec_status") != "NORMAL" or quote.get("suspension") is not False:
            reasons.append("security_not_tradable")
        last = decimal(quote["last_price"])
        if min(entry, last) < decimal(params["contest_min_price"]):
            reasons.append("price_below_contest_floor")
        if decimal(quote["total_market_val"]) < decimal(params["contest_min_market_cap"]):
            reasons.append("company_below_market_cap_floor")
        exposure = {s: max(value, quantities[s] * decimal(by_code[s]["last_price"]))
                    for s, value in held.items()}
        pending_symbols = set()
        for oid, order, remaining in pending:
            other = symbol(order["symbol"])
            pending_symbols.add(other)
            current = decimal(by_code[other]["last_price"])
            price = max(decimal(order["price"]), current)
            if price <= 0:
                raise ValueError("unpriced pending order")
            exposure[other] = exposure.get(other, Decimal(0)) + remaining * price
        if code in held or code in pending_symbols:
            reasons.append("symbol_already_open_or_pending_reconcile_first")
        projected_positions = len(position_ids) + len(pending_symbols - set(held)) + (0 if code in held or code in pending_symbols else 1)
        if projected_positions > int(params["contest_max_positions"]):
            reasons.append("position_limit_with_pending_openings")
        reserved = (pending_unexecuted + len(position_ids) + len(pending_symbols - set(held))
                    + int(params["new_trade_order_reserve"]))
        if len(executed) + reserved > max_orders:
            reasons.append("order_quota_requires_exit_headroom")
        spread, bid, ask = quoted_spread(snapshot, code, now, params)
        target = decimal(candidate["target"])
        # N125: a market order names no price of its own, so the trade is guarded on the touch it will
        # actually pay — the offer for a buy, the bid for a sell — and that same number is what sizing runs
        # on. Round against the trader first, so R1's distance, R4's share floor, R6's cap and the book and
        # cash notionals below all read the conservative fill the legs carry, never a hoped-for mid.
        atr20 = decimal(candidate["atr20"])
        est_ref = sized_entry = None
        if mode_entry == "market":
            if not regular_hours_now(now):
                reasons.append("market_entry_outside_regular_hours")
            est_ref = round_reference(ask if candidate["direction"] == "long" else bid,
                                      candidate["direction"], mode_entry, params=params)
            # The stop side is re-tested at the reference, not re-derived: a zone price below the stop is
            # already refused above, and this is the same rule catching the case where the MARKET has moved
            # through it while the bullet sat in the queue. One code, already in the reason vocabulary.
            if ((candidate["direction"] == "long" and stop >= est_ref)
                    or (candidate["direction"] == "short" and stop <= est_ref)):
                reasons.append("stop_on_wrong_side_of_entry")
            # A market order chases: the zone price is the signal's, and only a bounded move out of it is
            # still that trade. This is the ONE new numeric guard N125 adds. `entry_max_drift_atr` is in
            # ATR20 units, 0.5 by default; 0 refuses any move off the zone and a negative row switches the
            # guard off. A limit entry never reaches here, because it cannot fill worse than its own price.
            collar = collar_atr(params)
            if collar >= 0 and abs(est_ref - entry) > collar * atr20:
                reasons.append("entry_drift_beyond_collar")
            if adverse_drift_toward_stop(candidate["direction"], entry, stop, est_ref, params):
                reasons.append("adverse_drift_toward_stop")
            sized_entry = est_ref
        else:
            collar = None
            # The rollback arm sizes on exactly the price it did before this change, byte for byte.
            sized_entry = entry
        sizing = size_candidate(params, code, sized_entry, stop, atr20,
                                last, nav, exposure, candidate["direction"], spread=spread, target=target)
        out["sizing"] = sizing
        # N92: only a tick-aligned price is placeable here, and N84: the leg plan is the only place a
        # stop is ever written down, so it is written as a trigger the monitor holds rather than an order.
        legs = sizing["legs"]
        if "stop_inside_tick" in legs["flags"]:
            reasons.append("stop_inside_tick")
        # The price the venue will be asked to hold: a resting limit's own price, or for a market order the
        # reference it was sized on — which is what a capacity probe against a market order must echo.
        entry_place = decimal(fill_price(legs, fallback=entry))
        if not sizing["pass"] or qty != decimal(sizing["size"]):
            reasons.append("fee_aware_sizing_or_book_limit")
        fees = decimal(sizing["friction"]["estimated_fees"])
        out["friction"] = sizing["friction"]
        name_cap = min(decimal(params["max_per_name_usd"]),
                       decimal(params["contest_name_fraction"]) * decimal(params["contest_initial_capital"]),
                       decimal(params["contest_name_fraction"]) * nav)
        # R6/R3/R8 notionals are judged on the fill an order would take, not the zone it was signalled in.
        new_notional = qty * max(sized_entry, last)
        if exposure.get(code, Decimal(0)) + new_notional > name_cap:
            reasons.append("concentration_both_denominators")
        if sum(exposure.values(), Decimal(0)) + new_notional + fees > nav - decimal(params["cash_floor"]):
            reasons.append("gross_book_and_cash_buffer")
        if balance - frozen - fees < decimal(params["cash_floor"]):
            reasons.append("broker_cash_buffer")
        request = snapshot["capacity_request"]
        # The capacity read has to be evidence about the order being sent. A limit is probed AT its price;
        # a market order has no price to probe with, and a probe taken the other way is not this trade.
        # `price: null` means "argument omitted", which is what `sim_trade_max_buy_sell` takes for
        # order_type 3, and what `sim_trade_input_order` takes too (N125).
        probe_priced = request.get("price") not in (None, "")
        if (str(request["acc_id"]) != params["sim_account_id"] or request["market"] != 100
                or symbol(request["symbol"]) != code or request["order_type"] != ENTRY_ORDER_TYPES[mode_entry]
                or (mode_entry == "limit" and (not probe_priced
                                               or decimal(request["price"]) != entry_place))
                or (mode_entry == "market" and probe_priced)):
            raise ValueError("capacity read does not match the proposed order")
        capacity = response(snapshot, "capacity")
        capacity_key = "max_cash_buy_qty_round_lot" if candidate["direction"] == "long" else "max_sell_short_qty"
        if qty > nonnegative(capacity[capacity_key]):
            reasons.append("broker_order_capacity")
        pending_notional = sum(exposure.values(), Decimal(0)) - sum(held.values(), Decimal(0))
        worst_margin = max(decimal(params["long_initial_margin"]), decimal(params["short_initial_margin"]))
        required = initial_margin + (pending_notional + new_notional) * worst_margin
        if nav - required - fees < decimal(params["cash_floor"]):
            reasons.append("initial_margin_buffer")
        out.update(projected_positions=projected_positions, order_slots_reserved=reserved,
                   concentration_cap=str(name_cap), projected_initial_margin_estimate=str(required),
                   approved_order={"account_id": params["sim_account_id"], "market": 100, "symbol": code,
                                   "direction": candidate["direction"], "quantity": str(qty),
                                   "price": legs["entry"]["price"],
                                   "order_type": ENTRY_ORDER_TYPES[mode_entry]})
        # N125: what the approved size was priced against, and the era marker the daily evaluation reads.
        # It sits outside `approved_order` so a refusal carries it too, and it is derived from the same
        # numbers sizing used — never a second, prettier account of the same trade.
        out["entry_basis"] = {
            "mode": mode_entry,
            "order_type": ENTRY_ORDER_TYPES[mode_entry],
            "planned_entry": str(candidate["entry"]),
            "reference_price": None if est_ref is None else format(est_ref, "f"),
            "estimated_fill": legs["entry"].get("estimated_fill"),
            "bid": None if bid is None else format(bid, "f"),
            "ask": None if ask is None else format(ask, "f"),
            "drift_atr": None if est_ref is None or atr20 <= 0 else
                         round(float(abs(est_ref - entry) / atr20), 4),
            "collar_atr": None if collar is None else float(collar),
            "sized_on": sizing.get("entry"),
        }
        if mode_entry == "market":
            # `price: None` means the argument is omitted on the wire; `order_trade_time_type: 1` is
            # "Intraday only", the paper API's regular-hours-only binding, so the venue itself cannot take
            # this order into a thin book. The stop's market close has carried this pair all along.
            out["approved_order"].update(price=None, order_trade_time_type=1,
                                         reference_price=legs["entry"]["reference_price"],
                                         estimated_fill=legs["entry"]["estimated_fill"],
                                         planned_entry=out["entry_basis"]["planned_entry"])
        out["pass"] = not reasons
        if not out["pass"]:
            out.pop("approved_order", None)
    except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError) as exc:
        reasons.append("incomplete_or_invalid_evidence: " + str(exc))
        out.pop("approved_order", None)
    return out


def selftest(params, calendar, universe, blackout_path=str(BLACKOUT)):
    params = dict(params, slot_pct_nav="")   # slot cap is covered in test_two_leads; these fixtures use the 35k per-name cap
    now = timestamp("2026-11-19T15:00:00Z")
    snapshot = {
        "account_id": "5830214", "market": 100, "captured_at": now.isoformat(),
        "history_start": (now - timedelta(hours=24)).isoformat(),
        "cash": {"ret_code": 0, "data": {"total_asset": "100000", "balance": "100000", "hold": "0", "long_mv": "0", "short_mv": "0"}},
        "positions": {"ret_code": 0, "data": {"positions": []}},
        "order_pages": [{"ret_code": 0, "data": {"orders": []}, "pagination": {"has_more": False}}],
        "quotes": {"ret_code": 0, "data": {"snapshot_list": [{"code": "US.AAPL", "update_time": int(now.timestamp() * 1000), "last_price": 100, "total_market_val": 500000000, "equity_valid": True, "option_valid": False, "trust_valid": False, "suspension": False, "sec_status": "NORMAL"}]}},
        "capacity": {"ret_code": 0, "data": {"max_cash_buy_qty_round_lot": "1000", "max_sell_short_qty": "1000"}},
        # N125: the fixture is the shape the shipped `entry_order_type=market` asks for — a market order
        # names no price, and `sim_trade_max_buy_sell` is therefore probed without one (price: null means
        # "argument omitted" on the wire). The limit rollback is pinned separately below.
        "capacity_request": {"acc_id": "5830214", "market": 100, "symbol": "US.AAPL", "price": None, "order_type": 3},
        "order_book": {"ret_code": 0, "data": [{"code": "US.AAPL", "books": [{"bid_flag": 1, "ask_flag": 1, "exchange_data_time_ms": int(now.timestamp() * 1000), "bid_list": [{"price": "99.99", "volume": 1000}], "ask_list": [{"price": "100", "volume": 1000}]}]}]},
        "candidate": {"symbol": "US.AAPL", "quantity": "96", "entry": "100", "stop": "99", "target": "102", "atr20": "1", "direction": "long", "book": "strict", "order_type": 3}}
    seed = {"schema": 1, "kind": "bootstrap", "account_id": "5830214", "captured_at": "2026-11-18T20:30:00+00:00",
            "nav": "100000", "baseline_eligible": False, "snapshot_sha256": "0" * 64}
    opening = dict(seed, kind="observation", captured_at="2026-11-19T14:00:00+00:00", baseline_eligible=True)
    tests = []
    def case(name, value):
        tests.append((name, bool(value)))
    def changed(path, value):
        result = copy.deepcopy(snapshot)
        node = result
        for part in path[:-1]:
            node = node[part]
        node[path[-1]] = value
        return result

    def timed(value, at):
        result = copy.deepcopy(value)
        result["captured_at"] = at.isoformat()
        result["history_start"] = (at - timedelta(hours=25)).isoformat()
        millis = int(at.timestamp() * 1000)
        result["quotes"]["data"]["snapshot_list"][0]["update_time"] = millis
        result["order_book"]["data"][0]["books"][0]["exchange_data_time_ms"] = millis
        return result
    def outcome(value, mode="entry", at=now, events=None, path=blackout_path, with_params=None,
                override=SELFTEST_NO_OVERRIDE):
        limits = params if with_params is None else with_params
        records = [seed, opening]
        first = check(value, limits, calendar, universe, at, mode, records,
                      blackout_events=events, blackout_path=path, override_path=override)
        if first.get("risk_observation"):
            records.append(first["risk_observation"])
        return check(value, limits, calendar, universe, at, mode, records,
                    blackout_events=events, blackout_path=path, override_path=override)
    case("valid long entry at market-cap boundary", outcome(snapshot)["pass"])
    short = changed(["candidate", "direction"], "short")
    short["candidate"].update(stop="101", target="98")
    # N125: a short is sized on the bid it will receive, so this book is quoted around 100 rather than the
    # long fixture's 99.99/100 — the same 96 shares, now earned from the sell side of the spread.
    short["order_book"]["data"][0]["books"][0].update(
        bid_list=[{"price": "100", "volume": 1000}], ask_list=[{"price": "100.01", "volume": 1000}])
    case("valid short uses broker short capacity", outcome(short)["pass"])
    # N113 (Florence 2026-11-20): D3's loose-shadow wording, enforced here as book==strict, had been
    # refusing every bullet the pipeline produced, because nothing could yet confirm an LP level.
    # Florence 2026-11-21 set the shipped row to STRICT ONLY, so this pins the permission on the
    # strict|loose arm (the rollback) and the shipped row separately.
    stale_s = int(float(params["compliance_max_age_seconds"])) + 1  # one second past the shipped freshness bound
    both_books = dict(params, books_allowed="strict|loose")
    loose_entry = outcome(changed(["candidate", "book"], "loose"), with_params=both_books)
    case("the loose book trades when books_allowed is strict|loose",
         loose_entry["pass"] and "book_not_permitted" not in loose_entry["reject_reasons"]
         and allowed_books(both_books) == {"strict", "loose"})
    strict_only = outcome(changed(["candidate", "book"], "loose"))
    case("the shipped params row is strict only and refuses the loose book",
         allowed_books(params) == {"strict"} and "book_not_permitted" in strict_only["reject_reasons"])
    case("books_allowed is the whole rollback knob",
         "loose" not in allowed_books(dict(params, books_allowed="strict"))
         and allowed_books(dict(params, books_allowed=" strict, loose ")) == {"strict", "loose"}
         and allowed_books({}) == {"strict", "loose"}
         and "strict" in allowed_books({}))
    # N125 (Florence 2026-11-20): this list used to refuse `order_type 3` outright — "entry must be a
    # directional limit order" — because D-era risk assumed a resting entry. The decision reversed that for
    # the ENTRY leg only, after W-shadow measured the live retrace limit at 29 fills averaging RR 0.985
    # (22 under 1R, realised -0.17R) against RR 2.81 on the 26 candidates that never filled. So the same
    # tuple now refuses the leftover LIMIT candidate: evidence must describe the order the mode wants.
    for name, path, value in [
        ("wrong account", ["account_id"], "5809095"), ("wrong account market", ["market"], 1),
        ("stale snapshot", ["captured_at"], (now - timedelta(seconds=stale_s)).isoformat()),
        ("future snapshot", ["captured_at"], (now + timedelta(seconds=1)).isoformat()),
        ("naive timestamp", ["captured_at"], "2026-11-19T15:00:00"),
        ("short history", ["history_start"], now.isoformat()),
        ("unfetched pages", ["order_pages", 0, "pagination", "has_more"], True),
        ("unknown book", ["candidate", "book"], "mystery"),
        ("missing book", ["candidate", "book"], None),
        ("outside allowlist", ["candidate", "symbol"], "US.SPY"),
        ("non-US symbol", ["candidate", "symbol"], "HK.00700"),
        ("limit-era candidate under the market decision", ["candidate", "order_type"], 1),
        ("fractional shares", ["candidate", "quantity"], "0.5"),
        ("oversized entry", ["candidate", "quantity"], "101"),
        ("wrong-side stop", ["candidate", "stop"], "101"),
        ("nonfinite input", ["candidate", "entry"], "NaN"),
        ("sub-dollar stock", ["quotes", "data", "snapshot_list", 0, "last_price"], 0.99),
        ("small company", ["quotes", "data", "snapshot_list", 0, "total_market_val"], 499999999),
        ("missing market cap", ["quotes", "data", "snapshot_list", 0, "total_market_val"], None),
        ("option security", ["quotes", "data", "snapshot_list", 0, "option_valid"], True),
        ("ETF security", ["quotes", "data", "snapshot_list", 0, "trust_valid"], True),
        ("suspended", ["quotes", "data", "snapshot_list", 0, "suspension"], True),
        ("old quote", ["quotes", "data", "snapshot_list", 0, "update_time"], int((now - timedelta(seconds=stale_s)).timestamp() * 1000)),
        ("cash floor", ["cash", "data", "balance"], "4999"),
        ("no broker capacity", ["capacity", "data", "max_cash_buy_qty_round_lot"], "95"),
        ("failed cash read", ["cash", "ret_code"], -1),
        ("capacity for wrong symbol", ["capacity_request", "symbol"], "US.MSFT"),
        ("capacity probed at a price a market order does not have", ["capacity_request", "price"], "99")]:
        case(name + " refuses entry", not outcome(changed(path, value))["pass"])
    def order(oid, filled="1", status=4):
        return {"order_id": str(oid), "symbol": "AAPL", "qty": "1", "cum_qty": filled,
                "status": status, "price": "100", "update_time": str(int(now.timestamp() * 1000000))}
    rows = changed(["order_pages", 0, "data", "orders"], [order(i) for i in range(197)])
    case("197 executions leaves three reserved slots", outcome(rows)["pass"])
    rows["order_pages"][0]["data"]["orders"].append(order(197))
    case("198 executions refuses another entry", not outcome(rows)["pass"])
    duplicate = changed(["order_pages", 0, "data", "orders"], [order(1), order(1)])
    case("same order counted once", outcome(duplicate, "report")["executed_orders_lookback"] == 1)
    cancelled = changed(["order_pages", 0, "data", "orders"], [order(1, "0", 5), order(2, "1", 5)])
    case("unfilled cancellation excluded; partial cancellation counted", outcome(cancelled, "report")["executed_orders_lookback"] == 1)
    partial = order(1, "1", 3)
    partial["qty"] = "2"
    pending = changed(["order_pages", 0, "data", "orders"], [partial])
    case("partial remainder blocks duplicate entry", not outcome(pending)["pass"])
    case("partial has one executed ID and one pending order", (outcome(pending, "book")["executed_orders_lookback"], outcome(pending, "book")["pending_orders"]) == (1, 1))
    old = order(1)
    old["update_time"] = str(int((now - timedelta(hours=25)).timestamp() * 1000000))
    case("old completed order excluded", outcome(changed(["order_pages", 0, "data", "orders"], [old]), "book")["executed_orders_lookback"] == 0)
    old.update(status=3, qty="2")
    old_pending = outcome(changed(["order_pages", 0, "data", "orders"], [old]), "book")
    case("old partial pending order reserves a future slot", old_pending["close_order_slots"] == 199)
    pages = copy.deepcopy(snapshot)
    pages["order_pages"] = [
        {"ret_code": 0, "data": {"orders": [order(1)]}, "pagination": {"has_more": True}},
        {"ret_code": 0, "data": {"orders": [order(1), order(2)]}, "pagination": {"has_more": False}}]
    case("complete multi-page history deduplicates", outcome(pages, "book")["executed_orders_lookback"] == 2)
    drift = copy.deepcopy(snapshot)
    drift["positions"]["data"]["positions"] = [{"pstn_id": "1", "symbol": "AAPL", "qty": "450", "mv": "45000"}]
    drift["cash"]["data"].update(long_mv="45000", balance="55000")
    case("passive concentration drift is not liquidation", outcome(drift, "book")["pass"])
    drift["cash"]["data"]["total_asset"] = "17000"
    case("maintenance deficit raises risk reduction alert", outcome(drift, "book")["liquidity_alert"])
    unknown = order(1)
    unknown["status"] = 99
    case("unknown status refuses evidence", not outcome(changed(["order_pages", 0, "data", "orders"], [unknown]), "book")["pass"])
    many = copy.deepcopy(snapshot)
    many["positions"]["data"]["positions"] = [{"pstn_id": str(i), "symbol": "MSFT", "qty": "1", "mv": "1"} for i in range(100)]
    many["cash"]["data"]["long_mv"] = "100"
    msft = copy.deepcopy(snapshot["quotes"]["data"]["snapshot_list"][0])
    msft.update(code="US.MSFT", last_price=1)
    many["quotes"]["data"]["snapshot_list"].append(msft)
    case("100 positions blocks entry 101", "position_limit_with_pending_openings" in outcome(many)["reject_reasons"])
    low_nav = changed(["cash", "data", "total_asset"], "20000")
    case("current-NAV concentration tightens cap", "concentration_both_denominators" in outcome(low_nav)["reject_reasons"])
    for name, at, allowed, due in [
        ("entry cutoff", "2026-11-19T20:30:00Z", False, False),
        ("normal flatten", "2026-11-19T20:45:00Z", False, True),
        ("pre-open", "2026-11-19T14:29:00Z", False, False),
        ("special early flatten", "2026-11-25T18:45:00Z", False, True),
        ("Thanksgiving", "2026-11-26T15:00:00Z", False, True),
        ("half-day flatten", "2026-11-27T17:45:00Z", False, True),
        ("after contest", "2026-11-30T15:00:00Z", False, True),
        ("outside-window calendar row", "2026-12-24T15:00:00Z", False, True)]:
        # entry cutoff / normal flatten are the hold_overnight=0 behaviour; the shipped row is 1 (N126)
        got = clock(timestamp(at), dict(params, hold_overnight="0") if name in ("entry cutoff", "normal flatten") else params, calendar)
        case(name, (got["entries_allowed"], got["flatten_due"]) == (allowed, due))
    held = clock(timestamp("2026-11-19T20:30:00Z"), dict(params, hold_overnight="1"), calendar)
    case("hold_overnight=1: no entry cutoff and no forced close on an ordinary session",
         (held["entries_allowed"], held["flatten_due"]) == (True, False))
    report = outcome(snapshot, "report")
    case("initial capital distinct from static NAV", report["initial_capital"] == "100000" and report["account_net_change_since_start"] == "0")
    case("verified fees unknown; daily PnL uses persisted opening NAV", report["verified_fees"] is None and report["daily_net_pnl"] == "0")
    unpublished = check(snapshot, params, calendar, universe, now, "entry", [seed, opening])
    case("unpublished observation blocks entry", "risk_observation_not_persisted" in unpublished["reject_reasons"])
    case("missing risk journal blocks entry", not check(snapshot, params, calendar, universe, now)["pass"])
    for label, path, value in [
        ("missing bid/ask", ["order_book"], None),
        ("stale bid/ask", ["order_book", "data", 0, "books", 0, "exchange_data_time_ms"], int((now - timedelta(seconds=stale_s)).timestamp() * 1000)),
        ("crossed market", ["order_book", "data", 0, "books", 0, "bid_list", 0, "price"], "101"),
        ("no bid liquidity", ["order_book", "data", 0, "books", 0, "bid_list", 0, "volume"], 0),
        ("cost-dominated target", ["candidate", "target"], "100.001")]:
        case(label + " refuses entry", not outcome(changed(path, value))["pass"])
    case("fee-inclusive loss bounded by100", outcome(snapshot)["friction"]["estimated_total_loss"] <= 100)
    # N92: the broker answered `ret_code -5` on the 4-decimal target 616.0108 and took the same order at
    # 616.01, so the approval must carry a placeable price; N84: and it must never look like a stop order.
    # N125 pins these on the ROLLBACK arm: a market order places no price, so the number the tick governs
    # there is its estimated fill, which the next two cases check instead.
    rolled = dict(params, entry_order_type="limit")
    off_tick = changed(["candidate", "entry"], "100.001")
    off_tick["candidate"].update(stop="98.999", quantity="95", order_type=1)
    off_tick["capacity_request"].update(order_type=1, price="100.00")
    placed = outcome(off_tick, with_params=rolled)
    case("an off-tick candidate approves at a price on the tick",
         (placed["pass"], placed["approved_order"]["price"],
          placed["approved_order"]["price"] == placed["sizing"]["legs"]["entry"]["price"])
         == (True, "100.00", True))
    case("the approved entry price is representable on the 0.01 tick",
         decimal(placed["approved_order"]["price"]) ==
         decimal(placed["approved_order"]["price"]).quantize(Decimal("0.01")))
    case("approval never proposes a stop as an orderable leg",
         (placed["sizing"]["legs"]["stop"]["place"], placed["sizing"]["legs"]["stop"]["order_type"],
          placed["sizing"]["legs"]["stop"]["trigger"],
          placed["sizing"]["legs"]["stop"]["on_breach"]["order_type"])
         == ("never", None, "99.00", 3))
    case("capacity must be read at the price that will actually be sent",
         not outcome(changed(["capacity_request", "price"], "100.001"))["pass"])
    case("a market order's capacity read may not carry a price",
         not outcome(changed(["capacity_request", "price"], "100.00"),
                     with_params=dict(params, entry_order_type="market"))["pass"])
    # N125: one params row moves the leg, so the rollback is pinned on the artefacts a market order
    # cannot produce, and the two guards a market order needs are pinned on the way out.
    limit_shape = copy.deepcopy(off_tick)
    limit_shape["candidate"].update(entry="100", stop="99", quantity="96")
    limit_shape["capacity_request"]["price"] = "100.00"
    limit_resting = outcome(limit_shape, with_params=rolled)
    case("the rollback rests a priced limit and carries none of the market-only fields",
         (limit_resting["pass"], limit_resting["approved_order"]["order_type"],
          limit_resting["approved_order"]["price"],
          "order_trade_time_type" in limit_resting["approved_order"],
          "reference_price" in limit_resting["sizing"]["legs"]["entry"],
          limit_resting["entry_basis"]["mode"])
         == (True, 1, "100.00", False, False, "limit"))
    market_approval = outcome(snapshot)
    case("the market approval is a price-less, regular-hours order on its reference",
         (market_approval["pass"], market_approval["approved_order"]["order_type"],
          market_approval["approved_order"]["price"],
          market_approval["approved_order"]["order_trade_time_type"],
          market_approval["approved_order"]["reference_price"],
          market_approval["approved_order"]["estimated_fill"])
         == (True, 3, None, 1, "100.00", "100.00"))
    case("the approval records the style and the number it sized on",
         (market_approval["entry_basis"]["mode"], market_approval["entry_basis"]["planned_entry"],
          market_approval["entry_basis"]["reference_price"], market_approval["entry_basis"]["ask"],
          market_approval["entry_basis"]["bid"], market_approval["entry_basis"]["collar_atr"],
          market_approval["entry_basis"]["sized_on"])
         == ("market", "100", "100.00", "100", "99.99", 0.5, 100.0))
    runaway = changed(["order_book", "data", 0, "books", 0, "ask_list", 0, "price"], "100.60")
    case("the drift collar refuses a market entry that has left its zone",
         "entry_drift_beyond_collar" in outcome(runaway)["reject_reasons"])
    case("the collar is inert on the rollback path",
         "entry_drift_beyond_collar" not in outcome(runaway, with_params=rolled)["reject_reasons"])
    case("the collar is one params row",
         "entry_drift_beyond_collar" not in outcome(runaway, with_params=dict(
             params, entry_max_drift_atr="1"))["reject_reasons"]
         and "entry_drift_beyond_collar" in outcome(runaway, with_params=dict(
             params, entry_max_drift_atr="0"))["reject_reasons"])
    through = copy.deepcopy(snapshot)
    through["order_book"]["data"][0]["books"][0].update(
        bid_list=[{"price": "98.49", "volume": 1000}], ask_list=[{"price": "98.50", "volume": 1000}])
    case("a reference through the stop is the stop rule, not a new one",
         "stop_on_wrong_side_of_entry" in outcome(through)["reject_reasons"])
    after_hours = timestamp("2026-11-19T21:00:00Z")
    case("a market order is never sent outside regular hours, whatever the calendar says",
         "market_entry_outside_regular_hours" in outcome(timed(snapshot, after_hours), at=after_hours)["reject_reasons"]
         and "market_entry_outside_regular_hours" not in outcome(
             timed(limit_shape, after_hours), at=after_hours, with_params=rolled)["reject_reasons"])
    sub_tick = changed(["candidate", "stop"], "99.995")
    sub_tick["candidate"]["quantity"] = "350"
    case("a stop the tick cannot represent refuses entry",
         "stop_inside_tick" in outcome(sub_tick)["reject_reasons"])
    halted = changed(["cash", "data", "total_asset"], "98000")
    case("daily halt retains close capacity", outcome(halted, "book")["drawdown"]["flatten_required"] and outcome(halted, "book")["close_order_slots"] == 200)
    after = copy.deepcopy(snapshot)
    after["captured_at"] = "2026-11-19T20:45:00Z"
    after["history_start"] = "2026-11-18T20:45:00Z"
    case("entry cutoff does not disable book checks", outcome(after, "book", timestamp(after["captured_at"]))["pass"])
    case("unknown calendar fails closed", not clock(now, params, {})["entries_allowed"])
    # N79/N21/N25 — the §0.3 event blackout, enforced here rather than in a prompt.
    committed, committed_error = load_blackout(blackout_path)
    case("committed blackout table reads", committed_error is None and bool(committed))
    fomc = [event for event in committed if event["ts_et"] == "2026-11-18T14:00"]
    case("rule 1 reproduces the 13:45-14:15 ET window",
         len(fomc) == 1 and fomc[0]["window_start"].strftime("%H:%M") == "13:45"
         and fomc[0]["window_end"].strftime("%H:%M") == "14:15")
    case("star below the threshold opens entries",
         not blackout_status(committed, "US.AAPL", timestamp("2026-11-19T14:30:00Z"))["entries_blocked"])
    minor = [row for row in committed if row["ts_et"] == "2026-11-19T10:00"]
    case("below-threshold row is recorded but never gates",
         len(minor) == 1 and minor[0]["star"] < BLACKOUT_MIN_STARS)
    open_book = copy.deepcopy(snapshot)
    open_book["positions"]["data"]["positions"] = [{"pstn_id": "1", "symbol": "AAPL", "qty": "10", "mv": "1000"}]
    open_book["cash"]["data"].update(long_mv="1000", balance="99000")
    with tempfile.TemporaryDirectory() as scratch:
        table = Path(scratch) / "event_blackout.csv"
        table.write_text("ts_et,ticker_or_macro,star,kind,source\n"
                         "2026-11-19T14:00,macro,5,synthetic_minutes,selftest\n"
                         "2026-11-19T14:00,GOOG,3,synthetic_earnings,selftest\n"
                         "2026-11-25T11:30,macro,3,synthetic_strand,selftest\n")
        synthetic = read_blackout(table)
        minutes = [event for event in synthetic if event["symbol"] is None and event["kind"] == "synthetic_minutes"]
        earnings = [event for event in synthetic if event["symbol"] == "US.GOOG"]
        strand = [event for event in synthetic if event["kind"] == "synthetic_strand"]
        for label, iso, want_reason, want_pass in [
            ("minute before the window", "2026-11-19T18:44:00Z", None, True),
            ("window start minute", "2026-11-19T18:45:00Z", "event_blackout", False),
            ("inside the window", "2026-11-19T19:05:00Z", "event_blackout", False),
            ("window end minute", "2026-11-19T19:15:00Z", None, True)]:
            at = timestamp(iso)
            result = outcome(timed(snapshot, at), at=at, events=minutes)
            case("blackout: " + label, (want_reason in result["reject_reasons"], result["pass"])
                 == (bool(want_reason), want_pass))
        at = timestamp("2026-11-19T19:05:00Z")
        case("refusal carries the matching event row",
             outcome(timed(snapshot, at), at=at, events=minutes)["blackout"]["events"][0]["kind"]
             == "synthetic_minutes")
        case("a per-ticker print blocks only its own name",
             (outcome(timed(snapshot, at), at=at, events=earnings)["pass"],
              blackout_status(earnings, "US.GOOG", at)["entries_blocked"]) == (True, True))
        case("blackout never blocks the flatten path",
             outcome(timed(open_book, at), "book", at, events=minutes)["pass"]
             and outcome(timed(open_book, at), "report", at, events=minutes)["pass"])
        case("a blocked window is reported to the flatten path but never refuses it",
             outcome(timed(open_book, at), "book", at, events=minutes)["blackout"]["entries_blocked"]
             and not any("blackout" in reason
                         for reason in outcome(timed(open_book, at), "book", at,
                                               events=minutes)["reject_reasons"]))
        case("an unavailable table refuses entry",
             any(reason.startswith("event_blackout_unavailable")
                 for reason in outcome(snapshot, path=str(Path(scratch) / "absent.csv"))["reject_reasons"]))
        junk = Path(scratch) / "junk.csv"
        junk.write_text("ts_et,ticker_or_macro,star,kind\n2026-11-19T14:00,macro,,unparseable\n")
        case("an unparseable table refuses entry",
             outcome(snapshot, path=str(junk))["blackout"]["status"] == "unavailable")
        columns = Path(scratch) / "columns.csv"
        columns.write_text("ts_et,ticker_or_macro,kind\n2026-11-19T14:00,macro,no_star_column\n")
        case("a table missing the star column refuses entry",
             outcome(snapshot, path=str(columns))["blackout"]["status"] == "unavailable")
        case("an unavailable table never blocks the flatten path",
             outcome(timed(open_book, at), "book", at,
                     path=str(Path(scratch) / "absent.csv"))["pass"])
        at_flatten, at_flatten_later = "2026-11-25T18:45:00Z", "2026-11-25T18:50:00Z"
        for label, iso in (("25 Nov 13:45 ET", at_flatten), ("25 Nov 13:50 ET", at_flatten_later)):
            early_at = timestamp(iso)
            early = clock(early_at, params, calendar, blackout_status(committed, None, early_at))
            case(label + " flattens inside the Beige Book window",
                 early["flatten_due"] and not early["entries_allowed"]
                 and early["blackout"]["entries_blocked"])
        blind_at = timestamp(at_flatten_later)
        blind = clock(blind_at, params, calendar,
                      blackout_status([], None, blind_at, "event_blackout_unavailable: gone"))
        case("an unavailable table still lets the flatten run",
             blind["flatten_due"] and not blind["entries_allowed"])
        short_at = timestamp("2026-11-27T17:45:00Z")
        half = clock(short_at, params, calendar, blackout_status(committed, None, short_at))
        case("27 Nov half-day flatten survives its event row",
             half["flatten_due"] and not half["entries_allowed"])
        audit = audit_blackout(committed, params, calendar)
        case("N25 audit walks every committed row and finds none stranded",
             len(audit) == len(committed) and all(row["ok"] for row in audit))
        beige = [row for row in audit if row["ts_et"] == "2026-11-25T14:00"]
        case("25 Nov is flat before the print and the flatten minute sits in the window",
             len(beige) == 1 and beige[0]["print_after_flatten"] and beige[0]["flatten_minute_inside_window"]
             and beige[0]["exits_exempt_from_blackout"])
        stranded_audit = audit_blackout(strand, params, calendar)
        case("a print stranded into a closed day fails the audit",
             stranded_audit[0]["stranded_exits_into_closed_day"] and not stranded_audit[0]["ok"])
        case("audit survives an empty table", audit_blackout([], params, calendar) == [])
        # N50: the human override. Same place as the blackout cases because it is the same kind of
        # rule — an entry-only refusal whose exit path must be proven untouched.
        halt_file = Path(scratch) / "halt.json"
        halt_file.write_text(json.dumps(render_override("halt", "selftest", "selftest"),
                                        sort_keys=True) + "\n")
        manual_file = Path(scratch) / "manual.json"
        manual_file.write_text(json.dumps(render_override("manual", "selftest", "selftest"),
                                          sort_keys=True) + "\n")
        bad_file = Path(scratch) / "bad.json"
        bad_file.write_text("{")
        absent_file = Path(scratch) / "absent.json"
        case("override halt blocks entry",
             "human_override_halt" in outcome(snapshot, override=str(halt_file))["reject_reasons"])
        case("override manual blocks entry",
             "human_override_halt" in outcome(snapshot, override=str(manual_file))["reject_reasons"])
        case("override missing is not a halt",
             "human_override_halt" not in outcome(snapshot, override=str(absent_file))["reject_reasons"]
             and outcome(snapshot, override=str(absent_file))["pass"])
        case("override corrupt fails closed",
             "human_override_halt" in outcome(snapshot, override=str(bad_file))["reject_reasons"])
        at_ov = timestamp("2026-11-19T19:05:00Z")
        case("override never blocks the exit or report path",
             outcome(timed(open_book, at_ov), "book", at_ov, override=str(halt_file))["pass"]
             and outcome(timed(open_book, at_ov), "report", at_ov, override=str(halt_file))["pass"])
    for name, passed in tests:
        print(("PASS " if passed else "FAIL ") + name)
    print(f"{len(tests)} checks, {sum(not ok for name, ok in tests)} failed")
    return 0 if all(ok for name, ok in tests) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--params", default=DEFAULT_PARAMS)
    parser.add_argument("--calendar", default=str(CALENDAR))
    parser.add_argument("--blackout", default=str(BLACKOUT))
    parser.add_argument("--universe", default=str(UNIVERSE))
    parser.add_argument("--untradeable", default=str(UNTRADEABLE),
                        help="N110: names the venue refuses outright (ret_code -5); entry rejects them as broker_untradeable")
    parser.add_argument("--d4-status", default=D4_STATUS,
                        help="D4: scripts/d4_check.py's per-family verdict; entry refuses a RETIRED family as "
                             "family_retired_d4 and fails open when the file is missing or unreadable")
    parser.add_argument("--snapshot")
    parser.add_argument("--risk-dir", default=str(RISK_DIRECTORY))
    parser.add_argument("--override", default=str(OVERRIDE_STATE),
                        help="N50: cloud/state/risk/override.json, set by scripts/p178_override.sh. "
                             "Entry refuses with human_override_halt under halt/flatten/manual; "
                             "missing = none, unreadable = halt (fails closed); exits never blocked")
    parser.add_argument("--record-risk", help="Stage an immutable observation; push it before requesting entry approval")
    parser.add_argument("--mode", choices=("entry", "book", "clock", "report"), default="entry")
    parser.add_argument("--now")
    parser.add_argument("--blackout-audit", action="store_true",
                        help="N25: walk every event row against its session flatten deadline; exit 2 if any strands exits into a closed day")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    try:
        params = load_params(args.params)
        calendar = read_calendar(args.calendar)
        if args.blackout_audit:
            rows = audit_blackout(read_blackout(args.blackout), params, calendar)
            ok = all(row["ok"] for row in rows)
            print(json.dumps({"ok": ok, "rows": rows}, indent=2, sort_keys=True))
            return 0 if ok else 2
        with open(args.universe, newline="") as source:
            universe = {row["moomoo_symbol"] for row in csv.DictReader(source)}
        if args.selftest:
            return selftest(params, calendar, universe, args.blackout)
        now = timestamp(args.now) if args.now else datetime.now(UTC)
        if args.mode == "clock":
            events, blackout_error = load_blackout(args.blackout)
            result = clock(now, params, calendar,
                           blackout_status(events, None, now, blackout_error))
        else:
            if not args.snapshot:
                parser.error("--snapshot is required outside clock mode")
            with open(args.snapshot) as source:
                snapshot = json.load(source)
            try:
                records = load_records(args.risk_dir)
            except (OSError, ValueError, TypeError):
                records = []
            result = check(snapshot, params, calendar, universe, now, args.mode, records,
                           blackout_path=args.blackout, untradeable_path=args.untradeable,
                           d4_status_path=args.d4_status, override_path=args.override)
            if args.record_risk and result.get("risk_observation"):
                result["risk_record_path"] = save_record(args.record_risk, result["risk_observation"])
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result.get("pass", result.get("entries_allowed", False)) else 2
    except (OSError, KeyError, ValueError, TypeError, InvalidOperation, OverflowError) as exc:
        print(json.dumps({"pass": False, "reject_reasons": ["input_error: " + str(exc)]}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
