#!/usr/bin/env python3
"""The decision log's column ownership, canonical forms and exit mechanisms (N89 + N91).

Why this file exists: `DECISION_LOG.csv` has always had more than one writer's dialect in it, and the
read side picked one silently. `cloud/state/logs/DECISION_LOG.csv` row 4 (META) and
`cloud/state/runs/2026-11-18/1445_executor.csv` row 2 are the same bullet and disagree on `entry`, `RR`,
`R_realized`, `pf_contrib`, `signal_bar`, the `gate_results` separator and `rule_ref`; `ledger_stats.py:400`
keys them and keeps the first. Nothing in the repo could say which side was *entitled* to be right.

This module is that statement, executable:

  * `EXECUTOR_COLUMNS` / `REPORT_COLUMNS` — one owner per column set (N89);
  * `normalise_*` — the canonical forms pinned in `skills/pam-log/SKILL.md` (N89);
  * `classify_exit` — `exit_reason` records the mechanism that closed the trade, and `stop` needs the
    monitor's session id as evidence (N91);
  * `fold` — what `pam-report` does with a shard: normalise, detect, flag, and correct by APPENDING.
    It never rewrites a pushed row, and it never picks a winner silently.

Read-only by default: `--fold` prints, `--fold --write` is the only path that touches the log, and the
only writer allowed to use it is `pam-report`. Tests: `python3 scripts/test_ledger_vocab.py`.
"""

import csv
import datetime
import io
import json
import os
import re
import sys

# ---------------------------------------------------------------------------------
# the contract (CONTEST_PLAN.md §4, skills/pam-log/SKILL.md)
# ---------------------------------------------------------------------------------

COLUMNS = [
    "ts", "ticker", "tf", "setup_class", "book", "signal_bar", "entry", "stop", "target", "RR",
    "size", "notional", "risk_intended", "risk_realized", "gate_results", "order_id", "fill_price",
    "exit_price", "exit_reason", "R_realized", "pf_contrib", "reason_if_rejected", "rule_ref",
]

# N89 — the executor writes its own shard and owns what the broker told it: the instant the signal was
# computed, the three prices as filed, the fills, the close, the mechanism, and the per-limit gate
# verdicts it read back. Nobody else may write these.
EXECUTOR_COLUMNS = ("signal_bar", "entry", "stop", "target", "size", "notional", "risk_realized",
                    "gate_results", "order_id", "fill_price", "exit_price", "exit_reason")

# N89 — the report owns the arithmetic derived from those numbers, plus the reject narrative. It is also
# the ONLY writer of DECISION_LOG.csv; every other role writes a shard and lets the report fold it.
REPORT_COLUMNS = ("RR", "risk_intended", "R_realized", "pf_contrib", "reason_if_rejected", "rule_ref")

# Key columns the deck dedupes on (ledger_stats.py:400) and one column no writer disputes.
ROW_KEY = ("ts", "ticker", "setup_class", "book")
SHARED_COLUMNS = ("tf",)

# N89 — '|' is canonical inside a field. Real `DECISION_LOG.csv` rows were written with ';'; the fold
# normalises them, and pushed history is never rewritten to match.
INTRA_FIELD_SEPARATOR = "|"

SETUP_CLASSES = ("UR1", "DR1", "FS-reversal", "FS-continuation", "FS-sideways")

# N91 — `flatten` is the new member: the position was closed by a leg that crossed at the market, not by
# a level that traded or a monitor that fired. It joins the enum; nothing is relabelled in history.
EXIT_REASONS = ("target", "stop", "flush", "eod", "flatten")

# Reject kinds that are not a strategy judgement (N7/N110/N111 vocabulary, kept in step with
# skills/pam-log). They are only named here as the contract the ledger must keep classifiable; the
# classifier itself is the dashboard's, so a kind can never be infrastructure in one file and broker in
# another — see `reject_class_of`.
NON_STRATEGY_REJECT_KINDS = ("no_capacity", "broker_untradeable", "degraded_bullet", "displaced",
                             "approval_lapsed_at_executor",
                             "event_blackout", "entry_window", "order_ceiling")

# The code a producer writes and the id `skills/pam-log` documents are not always the same string:
# `compliance.py` emits `event_blackout`, the skill's rule_ref vocabulary says `blackout`. Pin the pair so a
# reader cannot conclude the vocabulary disagrees with the code.
REJECT_DOC_IDS = {"event_blackout": "blackout"}

# N89 — the documented home of each rule_ref id. An id the plan does not place stays unpinned rather than
# being given a section nobody wrote. Measured on the live log (65 rows, 2026-11-19): 60 of them are pure
# machine reason codes (`strict_equity_allowlist_required`, `outside_shortlist_cut`), so the §-prefix is
# required only when the row cites a plan rule, never invented for a reject code.
RULE_REF_SECTIONS = {"entry_window": "§0.2", "blackout": "§0.3", "order_ceiling": "§0.4"}
SIZING_LIMIT = re.compile(r"^R[1-8]\b|^R[1-8]-R[1-8]\b")

# Raw leg labels the roles have actually written, mapped to the mechanism family they belong to.
LEG_FAMILIES = {
    "stop": "stop", "stop_loss": "stop", "stop_monitored": "stop", "sl": "stop",
    "target": "target", "tp": "target", "profit_target": "target",
    "flush": "flush", "halt": "flush", "risk_halt": "flush", "daily_halt": "flush",
    "portfolio_halt": "flush", "drawdown_halt": "flush", "unmanaged": "flush",
    "eod": "eod", "flatten_deadline": "eod", "close_deadline": "eod", "close_out": "eod",
    "flatten": "flatten",
}

# Verdict words are dialect; a different outcome is not. Four canonical outcomes collapse the synonyms the
# two writers actually used, and `n-e` stays separate because "never evaluated" is a real disagreement.
GATE_VERDICTS = {
    "p": "pass", "pass": "pass", "passed": "pass", "ok": "pass",
    "f": "fail", "fail": "fail", "failed": "fail", "refused": "fail",
    "clamp": "clamp", "clamp-off": "clamp", "clamped": "clamp",
    "clamp-not-filter": "clamp", "clamp-not-binding": "clamp",
    "n-a": "n-a", "n/a": "n-a", "na": "n-a", "n-b": "n-a", "n/b": "n-a", "nb": "n-a",
    "not-applicable": "n-a", "not-bound": "n-a",
    "n-e": "n-e", "n/e": "n-e", "ne": "n-e", "not-evaluated": "n-e",
    "open": "open", "closed": "closed",
}

ET_ZONE_NAME = "America/New_York"
MISSING = object()


def reject_class_of(row):
    """`strategy` / `infrastructure` / `broker` / `unclassified`, exactly as the console reports it.

    The token lists live in `scripts/ledger_stats.py`, so this delegates instead of keeping a second copy:
    two classifiers is how one reject kind ends up infrastructure here and broker there. Lazy import keeps
    this module loadable where the dashboard is not mounted.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    from ledger_stats import reject_class_of as classify
    return classify(dict(row))


class LedgerError(Exception):
    """A row that cannot be written honestly. `code` is machine-readable so a shard can cite it."""

    def __init__(self, message, code):
        Exception.__init__(self, message)
        self.code = code


# ---------------------------------------------------------------------------------
# N89 — canonical forms
# ---------------------------------------------------------------------------------

def normalise_ticker(value):
    """`US.MU` -> `MU`: the log stores the bare upper symbol because the readback returns `MU` (D2)."""
    if value is None:
        return ""
    text = str(value).strip().upper()
    for prefix in ("US.", "HK.", "SG.", "JP.", "SZ.", "SH."):
        if text.startswith(prefix):
            return text[len(prefix):]
    # A bare "US" or an empty value is not a symbol; pass it through rather than inventing one.
    return text


def _from_compact(text):
    # The dashboard fixture and some shard labels write `YYYYMMDDHHMM` in ET. Zoneinfo is the only place
    # the offset comes from; a machine without the tz database gets a refusal, not a guessed instant.
    if len(text) != 12 or not text.isdigit():
        return None
    try:
        import zoneinfo
        naive = datetime.datetime.strptime(text, "%Y%m%d%H%M")
        aware = naive.replace(tzinfo=zoneinfo.ZoneInfo(ET_ZONE_NAME))
    except Exception:
        raise LedgerError("signal_bar %r needs the ET tz database, which is not available here" % text,
                          "signal_bar_unparseable")
    return int(aware.timestamp())


def _instant(text, field):
    """Parse the shapes the two writers have actually produced and return integer epoch seconds.

    Accepts epoch seconds, epoch milliseconds (moomoo's `quote_cur_kline`), ISO-8601 with an offset,
    ISO-8601 in UTC, and the compact ET `YYYYMMDDHHMM`. Refuses a bare date and free text: a guessed time is
    the same error as a guessed price.
    """
    if re.match(r"^\d+$", text):
        if len(text) == 13:
            return int(text) // 1000
        if len(text) == 10:
            return int(text)
        compact = _from_compact(text)
        if compact is not None:
            return compact
        raise LedgerError("%s %r is not epoch seconds, epoch ms or YYYYMMDDHHMM" % (field, text),
                          "%s_unparseable" % field)
    # 2026-11-28: gate and executor rows stamp `...:57.191138+00:00` (fractional seconds); 17 of the day's shard rows
    # were refused as "not a recognised time". The fraction is dropped, never rounded: the instant is whole seconds.
    text = re.sub(r"(\d{2}:\d{2}:\d{2})\.\d+(?=Z|[+-]\d{2}:?\d{2}$|$)", r"\1", text)
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(:\d{2})?"
                   r"(Z|[+-]\d{2}:?\d{2})?$", text)
    if not iso:
        raise LedgerError("%s %r is not a recognised time" % (field, text), "%s_unparseable" % field)
    if not iso.group(4):
        raise LedgerError("%s %r has no timezone, so its instant is not knowable" % (field, text),
                          "%s_no_offset" % field)
    fmt = "%Y-%m-%d %H:%M:%S" if iso.group(3) else "%Y-%m-%d %H:%M"
    naive = datetime.datetime.strptime(iso.group(1) + " " + iso.group(2)
                                       + (iso.group(3) or ""), fmt)
    if iso.group(4) == "Z":
        aware = naive.replace(tzinfo=datetime.timezone.utc)
    else:
        offset = iso.group(4).replace(":", "")
        sign = 1 if offset[0] == "+" else -1
        delta = datetime.timedelta(hours=int(offset[1:3]), minutes=int(offset[3:5]))
        aware = naive.replace(tzinfo=datetime.timezone(sign * delta))
    return int(aware.timestamp())


def normalise_signal_bar(value):
    """Return the bar time as integer epoch seconds — the canonical form for the `signal_bar` column."""
    if value is None or str(value).strip() == "":
        raise LedgerError("signal_bar is empty", "signal_bar_missing")
    text = str(int(value)) if isinstance(value, (int, float)) else str(value).strip()
    return _instant(text, "signal_bar")


def normalise_ts(value):
    """Canonical `ts` text: the same instant, written `YYYY-MM-DDTHH:MM:SSZ`.

    Measured 2026-11-19 on the live log: 85 rows in `Z` form and 6 in `+00:00` form, for instants that are
    otherwise identical. `row_key` compares `ts` as text, so two writers can describe one trade and the fold
    keys them apart and appends a duplicate. Offsets resolve to UTC before the text is formed.
    """
    if value is None or str(value).strip() == "":
        raise LedgerError("ts is empty", "ts_missing")
    text = str(value).strip()
    return datetime.datetime.fromtimestamp(_instant(text, "ts"),
                                          datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _split_gate_tokens(value):
    """Split on the intra-field separator only OUTSIDE parentheses: gate evidence quotes free text."""
    tokens, depth, current = [], 0, ""
    for char in str(value):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        if char in "|;" and depth == 0:
            tokens.append(current)
            current = ""
        else:
            current += char
    tokens.append(current)
    return [token.strip() for token in tokens if token.strip()]


def normalise_gate_results(value):
    """Rewrite the intra-field separator to canonical '|', leaving verdict words and evidence as written."""
    if value is None:
        return ""
    return INTRA_FIELD_SEPARATOR.join(_split_gate_tokens(value))


def _gate_canonical(value):
    """Reduce `gate_results` to `id:outcome` pairs so separator and wording dialects compare equal."""
    if not value:
        return ""
    out = []
    for token in _split_gate_tokens(value):
        parts = re.split(r"[:\s]+", token, maxsplit=1)
        ident = parts[0].strip().lower()
        verdict = parts[1].strip() if len(parts) > 1 else ""
        verdict = re.sub(r"\(.*?\)", "", verdict)
        verdict = re.sub(r"[-_ ]?\d[\d.]*$", "", verdict).strip(" -_").lower()
        out.append("%s:%s" % (ident, GATE_VERDICTS.get(verdict, verdict or "n-e")))
    return INTRA_FIELD_SEPARATOR.join(out)


def _rule_ref_tokens(value):
    return [t.strip() for t in re.split(r"\s*\+\s*|,", str(value)) if t.strip()]


def rule_ref_unpinned(value):
    """Ids in a `rule_ref` that the plan does not place in a section — reported, never invented."""
    if value is None or str(value).strip() == "":
        return []
    loose = []
    for token in _rule_ref_tokens(value):
        if "§" in token or SIZING_LIMIT.match(token) or token in RULE_REF_SECTIONS:
            continue
        loose.append(token)
    return loose


def normalise_rule_ref(value):
    """Pin the canonical form `§2.1 R#`: an R-limit id takes its §2.1 prefix, the four documented
    operational ids take theirs, an already-prefixed ref is left exactly as written, and an id the plan
    does not place is passed through unpinned rather than given a section."""
    if value is None:
        return ""
    text = str(value).strip()
    if text == "":
        return ""
    joined = []
    for token in _rule_ref_tokens(text):
        if "§" in token:
            joined.append(token)
        elif SIZING_LIMIT.match(token):
            joined.append("§2.1 " + token)
        elif token in RULE_REF_SECTIONS:
            joined.append("%s %s" % (RULE_REF_SECTIONS[token], token))
        else:
            joined.append(token)
    return " + ".join(joined)


def normalise_row(row):
    """Canonicalise the fields of one writer's row. Keys not present are not invented."""
    out = {}
    for key, value in row.items():
        if value is None or str(value).strip() == "":
            out[key] = ""
            continue
        if key == "signal_bar":
            out[key] = str(normalise_signal_bar(value))
        elif key == "ts":
            out[key] = normalise_ts(value)
        elif key == "gate_results":
            out[key] = normalise_gate_results(value)
        elif key == "rule_ref":
            out[key] = normalise_rule_ref(value)
        elif key == "ticker":
            out[key] = normalise_ticker(value)
        else:
            out[key] = str(value).strip()
    return out


def full_row(row):
    """One row padded to the 23 §4 columns in the fixed order, so a writer cannot shuffle the header."""
    return {column: row.get(column, "") for column in COLUMNS}


# ---------------------------------------------------------------------------------
# N91 — the mechanism, not the leg
# ---------------------------------------------------------------------------------

def check_exit_reason(value):
    """The §4 enum plus `flatten`. Anything else is refused: writers inventing labels is the bug."""
    text = "" if value is None else str(value).strip().lower()
    if text not in EXIT_REASONS:
        raise LedgerError("exit_reason %r is not one of %s" % (value, "|".join(EXIT_REASONS)),
                          "exit_reason_unknown")
    return text


def _leg_family(leg):
    text = "" if leg is None else str(leg).strip().lower()
    if text not in LEG_FAMILIES:
        raise LedgerError("exit leg %r is not a leg this rule knows" % leg, "leg_unknown")
    return LEG_FAMILIES[text]


def _number(value, what):
    if value is None or str(value).strip() == "":
        raise LedgerError("%s is needed to name the mechanism that closed the trade" % what,
                          "price_missing")
    try:
        return float(value)
    except (TypeError, ValueError):
        raise LedgerError("%s %r is not a number" % (what, value), "price_unparseable")


def _favourable(direction, exit_price, trigger):
    """True when the fill sits at or on the good-for-the-seller/buyer side of the leg's own level."""
    if str(direction).strip().lower() == "short":
        return exit_price <= trigger          # a buy-to-cover filled at or below its limit
    if str(direction).strip().lower() == "long":
        return exit_price >= trigger          # a sell filled at or above its limit
    raise LedgerError("direction %r must be long or short" % direction, "direction_unknown")


def classify_exit(leg, direction, trigger, exit_price, market_at_file=None,
                  monitor_session_id=MISSING):
    """Name the mechanism that closed the trade, from the leg that was filed and where it filled.

    A `stop` leg is supposed to fill *through* its trigger, because the market has to travel to it. A fill
    at or on the favourable side of the trigger means the level never traded: the limit was marketable when
    it was filed and the position was flattened. That is order 3299828 (META, sell limit 613.835, filled
    615.472) — booked `stop` in the log and never a stop (N84/N91).

    A `target` leg is the mirror: it is supposed to fill at or better than its level, so filling on the
    adverse side of the target means the target did not trade either.

    `flush` and `eod` are mechanisms the executor declares directly (halt/drawdown/liquidity close, and the
    calendar flatten deadline); only `stop` needs outside evidence, because only `stop` claims a fire by
    another session.
    """
    family = _leg_family(leg)
    if family == "flush":
        return "flush"
    if family == "eod":
        return "eod"
    filled = _number(exit_price, "exit_price")
    level = _number(trigger, "the leg's trigger")
    if family == "flatten":
        return "flatten"
    crossed = _favourable(direction, filled, level)
    if family == "target":
        return "target" if crossed else "flatten"
    if crossed:
        return "flatten"
    return _require_monitor_session(monitor_session_id)


def _require_monitor_session(monitor_session_id):
    """`stop` is the one exit_reason that claims a fire by another session, so it must cite it (N91)."""
    if monitor_session_id is MISSING or monitor_session_id is None:
        raise LedgerError("exit_reason=stop claims a monitor fired it; the shard must name that "
                          "monitor session id", "stop_without_monitor_session")
    if str(monitor_session_id).strip() == "":
        raise LedgerError("exit_reason=stop was given an empty monitor session id",
                          "stop_without_monitor_session")
    return "stop"


def explain_exit(leg, direction, trigger, exit_price, market_at_file=None,
                 monitor_session_id=MISSING):
    """The one-line evidence the shard and the report both cite: mechanism, then why."""
    mechanism = classify_exit(leg, direction, trigger, exit_price, market_at_file, monitor_session_id)
    filled = _number(exit_price, "exit_price")
    detail = "%s filled %s" % (str(leg).strip().lower(), _fmt(filled))
    if market_at_file is not None:
        detail += " with market %s at file" % _fmt(_number(market_at_file, "market_at_file"))
    if mechanism == "flatten":
        return "flatten: %s, at or on the favourable side of its own trigger %s, so the level never " \
               "traded and the position was flattened" % (detail, _fmt(_number(trigger, "trigger")))
    if mechanism == "stop":
        return "stop: %s through its trigger %s, fired by monitor session %s" % (
            detail, _fmt(_number(trigger, "trigger")), str(monitor_session_id).strip())
    if mechanism == "target":
        return "target: %s at or better than its target %s" % (detail, _fmt(_number(trigger, "trigger")))
    return "%s: %s" % (mechanism, detail)


def _fmt(value):
    text = ("%.6f" % float(value)).rstrip("0").rstrip(".")
    return text or "0"


def check_row(row, monitor_session_id=None):
    """Validate one row against the schema before it is written, and refuse what cannot be honest."""
    out = dict(row)
    setup = str(out.get("setup_class") or "").strip()
    if setup and setup not in SETUP_CLASSES:
        raise LedgerError("setup_class %r is not defined in CONTEST_PLAN §4" % setup,
                          "setup_class_unknown")
    reason = str(out.get("exit_reason") or "").strip()
    closed = str(out.get("exit_price") or "").strip() != ""
    if reason:
        out["exit_reason"] = check_exit_reason(reason)
        if out["exit_reason"] == "stop":
            _require_monitor_session(monitor_session_id)
    elif closed:
        raise LedgerError("a row with an exit_price must name its exit_reason", "exit_reason_missing")
    if out.get("signal_bar"):
        out["signal_bar"] = str(normalise_signal_bar(out["signal_bar"]))
    if out.get("gate_results"):
        out["gate_results"] = normalise_gate_results(out["gate_results"])
    if out.get("rule_ref"):
        out["rule_ref"] = normalise_rule_ref(out["rule_ref"])
    if out.get("ticker"):
        out["ticker"] = normalise_ticker(out["ticker"])
    return out


# A shard writer that puts its narrative in a price or id column is not a second opinion, it is a broken
# row: 2026-11-19/1030_gate.csv wrote ~1,900 chars of gate prose into `order_id` and the string `R4` into
# `fill_price`, and a fold that carries that on produces a row that cites a nonexistent order.
ORDER_ID_SHAPE = re.compile(r"^[0-9]{3,20}$|^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
SHARD_NUMERIC = ("entry", "stop", "target", "RR", "size", "notional", "risk_intended", "risk_realized",
                 "fill_price", "exit_price", "R_realized", "pf_contrib")


def check_shard_row(row):
    """Refuse a shard row whose columns do not hold what the §4 header says they hold."""
    for column in SHARD_NUMERIC:
        value = row.get(column)
        if value is None or str(value).strip() == "":
            continue
        try:
            float(value)
        except (TypeError, ValueError):
            raise LedgerError("shard column %s holds %r, which is not a number; the narrative belongs in "
                              "reason_if_rejected" % (column, str(value)[:60]), "shard_field_misplaced")
    order_id = str(row.get("order_id") or "").strip()
    if order_id and not ORDER_ID_SHAPE.match(order_id):
        raise LedgerError("shard column order_id holds %r, which is not an order id" % order_id[:60],
                          "shard_field_misplaced")
    ts = str(row.get("ts") or "").strip()
    if ts and not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", ts):
        raise LedgerError("shard column ts %r is not the UTC ISO evaluation time" % ts[:40],
                          "shard_field_misplaced")
    return row


def is_ledger_shard(path):
    """Does this CSV claim to be a decision-log row set? Broker snapshots and scan slices are not.

    A file that is not UTF-8 at all (a stray binary in a runs directory) answers "no" rather than raising:
    `--shard-dir` walks a tree this pass does not own, and one accidental binary must not stop a fold.
    """
    try:
        with open(path, newline="", encoding="utf-8") as handle:
            header = next(csv.reader(handle), [])
    except (OSError, csv.Error, UnicodeDecodeError):
        return False
    names = [name.strip().lower() for name in header]
    return ("exit_reason" in names or "rule_ref" in names or "gate_results" in names
            or names[:len(ROW_KEY)] == list(ROW_KEY))


def read_shard(path):
    """Read one shard CSV, refusing the whole file if its header is not the §4 contract.

    Returns `(rows, ragged)` where `ragged` names rows whose field count does not match the header — the
    1030 shape that sat unfoldable — so the report sees them instead of folding None-padded columns.
    """
    try:
        with open(path, newline="", encoding="utf-8") as handle:
            reader = csv.reader(handle)
            rows = list(reader)
    except FileNotFoundError:
        raise LedgerError("shard path does not exist", "shard_missing")
    except UnicodeDecodeError as exc:
        # Named on the command line, so the caller meant it to be read: say why it cannot be, do not
        # guess at a decoding that would silently rewrite bytes into plausible-looking fields.
        raise LedgerError("shard is not UTF-8 decodable (%s), so no field of it can be read honestly"
                          % exc.reason, "shard_undecodable")
    if not rows:
        return [], []
    header = [column.strip() for column in rows[0]]
    if header != COLUMNS:
        raise LedgerError("the shard header is not the 23-column §4 contract, so no column of it can be "
                          "trusted", "shard_header_mismatch")
    good, ragged = [], []
    for number, fields in enumerate(rows[1:], start=2):
        if len(fields) != len(COLUMNS):
            ragged.append({"line": number, "fields": len(fields)})
            continue
        good.append(dict(zip(COLUMNS, fields)))
    evidence = _watch_evidence(path)
    if evidence:
        for row in good:
            if str(row.get("exit_reason") or "").strip():
                row.update(evidence)
    return good, ragged


def _watch_evidence(path):
    """The monitor fire a `stop` exit has to cite (N91), read from the watcher's own sibling JSON.

    2026-11-28: a 23-column CSV has no column for it, so every `stop` shard the watchers wrote was refused with
    `stop_without_monitor_session` and never folded (STX, NEM). The watcher already writes `<shard>.json` with its
    `session_id`, `mode: WATCH` and the position's `direction` (top level or in its `record`) (direction included, which the classifier needs to
    judge a short). Only that file counts; nothing is inferred when it is absent.
    """
    sibling = os.path.splitext(path)[0] + ".json"
    try:
        with open(sibling, encoding="utf-8") as handle:
            doc = json.load(handle)
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict) or not doc.get("session_id"):
        return {}
    watcher = str(doc.get("mode") or "").upper() == "WATCH" or "watch" in str(doc.get("kind") or "").lower()
    if not watcher:
        return {}
    out = {"monitor_session_id": str(doc["session_id"])}
    direction = doc.get("direction") or (doc.get("record") or {}).get("direction")
    if direction not in ("long", "short"):
        qty = (doc.get("protection") or {}).get("open_qty")        # a protection record keeps shorts as a negative qty
        try:
            direction = "short" if float(qty) < 0 else ("long" if float(qty) > 0 else None)
        except (TypeError, ValueError):
            direction = None
    if direction in ("long", "short"):
        out["direction"] = direction
    return out


# ---------------------------------------------------------------------------------
# N89 — the fold: one owner per column set, a visible flag, correction by appending
# ---------------------------------------------------------------------------------

class FieldConflict(object):
    def __init__(self, field, log_value, shard_value, winner, resolved_by):
        self.field = field
        self.log_value = log_value
        self.shard_value = shard_value
        self.winner = winner
        self.resolved_by = resolved_by

    def __repr__(self):
        return "<FieldConflict %s log=%r shard=%r winner=%s>" % (
            self.field, self.log_value, self.shard_value, self.winner)


def row_key(row):
    """The four columns that name a trade, in text form — and the ts half is resolved to UTC first.

    A key that compares `...T17:05:21+00:00` against `...T17:05:21Z` as different strings turns one trade
    into two log rows, so both writers land on the canonical form here. A ts that cannot be parsed stays as
    written: refusing it is `check_row`'s job, not the key's.
    """
    values = []
    for column in ROW_KEY:
        text = str(row.get(column, "") or "").strip()
        if column == "ts" and text:
            try:
                text = normalise_ts(text)
            except LedgerError:
                pass
        values.append(text)
    return tuple(values)


def owner_of(column):
    if column in EXECUTOR_COLUMNS:
        return "executor shard"
    if column in REPORT_COLUMNS:
        return "report"
    if column in ROW_KEY:
        return "row key"
    return "report"


NUMERIC_COLUMNS = ("entry", "stop", "target", "RR", "size", "notional", "risk_intended",
                   "risk_realized", "fill_price", "exit_price", "R_realized", "pf_contrib")


def _same_number(left, right):
    try:
        return float(left) == float(right)
    except (TypeError, ValueError):
        return False


def _differs(column, log_value, shard_value):
    """Would a judge get a different number out of these two rows? Formatting dialects say no.

    `signal_bar` and `gate_results` are compared after the canonical form this module pins, because the
    two writers rendered the same instant and the same verdicts differently and N89 settles that by
    declaration rather than by conflict. A numeric column is compared as a number, so `100` and `100.00`
    are not a disagreement. `rule_ref` is compared as written: a shard that cites a rule without the
    canonical `§` prefix is a policy violation the report has to see, even though normalisation would
    paper over it.
    """
    left, right = str(log_value or ""), str(shard_value or "")
    if left == right:
        return False
    if column == "signal_bar":
        try:
            return normalise_signal_bar(left) != normalise_signal_bar(right)
        except LedgerError:
            return True
    if column == "gate_results":
        return _gate_canonical(left) != _gate_canonical(right)
    if column in NUMERIC_COLUMNS:
        return not _same_number(left, right)
    return True


def _conflict_fields(log_row, shard_row, mechanism=None):
    fields = {}
    for column in COLUMNS:
        if column in ROW_KEY:
            continue
        log_value, shard_value = log_row.get(column, ""), shard_row.get(column, "")
        if _differs(column, log_value, shard_value):
            resolved = "canonical form" if column == "rule_ref" and (
                normalise_rule_ref(log_value) == normalise_rule_ref(shard_value)) else "ownership"
            fields[column] = FieldConflict(column, log_value, shard_value, owner_of(column), resolved)
    # N91: the log may quote the same word the shard wrote and still be wrong, because the shard wrote the
    # leg it filed and the column is supposed to hold the mechanism that closed the trade.
    if mechanism and "exit_reason" not in fields and str(log_row.get("exit_reason") or "") != mechanism:
        fields["exit_reason"] = FieldConflict("exit_reason", log_row.get("exit_reason", ""), mechanism,
                                              "executor shard", "mechanism (N91)")
    return fields


# When the shard wins a price, these report-owned columns of the same row are arithmetic over the OLD price
# and must not be quoted until the report recomputes them.
DERIVED_FROM_PRICES = ("RR", "R_realized", "pf_contrib")
PRICE_COLUMNS = ("entry", "stop", "target", "fill_price", "exit_price", "size", "risk_realized")


def stale_derived(fields):
    """Which report-owned columns a collision has invalidated, even though the report wins them."""
    if not any(column in fields for column in PRICE_COLUMNS):
        return ()
    return tuple(column for column in DERIVED_FROM_PRICES if column in fields)


def _correction_row(log_row, shard_row, stale=()):
    """The appended row: the shard's numbers for the executor's columns, the report's for its own."""
    merged = {}
    for column in COLUMNS:
        if column in EXECUTOR_COLUMNS:
            merged[column] = shard_row.get(column, "")
        else:
            merged[column] = log_row.get(column, "")
    for column in ROW_KEY + SHARED_COLUMNS:
        merged[column] = merged.get(column) or shard_row.get(column, "")
    merged["exit_reason"] = shard_row.get("exit_reason", "") or merged.get("exit_reason", "")
    order_id = str(shard_row.get("order_id") or log_row.get("order_id") or "").strip()
    cite = "LEDGER CORRECTION (N89): the shard folded from the executor is the source of truth for " \
           "signal_bar/prices/fills/exit_reason; the report's derived arithmetic is kept unchanged. "
    if order_id:
        cite += "Cites order_id %s; the previously pushed row is not rewritten." % order_id
    if stale:
        cite += " DERIVED RECOMPUTE REQUIRED before quoting %s: the executor's prices moved under them " \
                "and this fold does not do the report's arithmetic for it." % ", ".join(stale)
    merged["reason_if_rejected"] = (str(log_row.get("reason_if_rejected") or "").strip() + " "
                                    + cite).strip()
    return merged


def _refused(shard_row, error):
    return {"ts": shard_row.get("ts", ""), "ticker": shard_row.get("ticker", ""),
            "rule_ref": shard_row.get("rule_ref", ""), "error": error.code,
            "message": str(error)}


def fold(log_rows, shard_rows):
    """Fold executor shards into the log the way N89 says it must be folded.

    Returns `log_rows` untouched (a pushed row is never rewritten — `pam-log`'s own rule), `append` (the
    rows the report should write: new shards plus a correction row for every collision), `conflicts`
    (field by field, naming the winner) and `refused` (shards that cannot be folded honestly).
    """
    index = {}
    legacy = []
    for row in log_rows:
        try:
            keyed = normalise_row(row)
        except LedgerError as error:
            # 2026-11-28: two pushed rows (GE refusals, 2026-11-25) carry a `ts` with no offset. Both writers of the
            # day stamped UTC (the same tick's neighbours are `...Z`), but the fold refused to read the whole log and
            # the day's exits never got folded. A pushed row is never rewritten, so the repair is on the read side:
            # a legacy log row whose only defect is a missing offset is KEYED as UTC and reported, never changed.
            if error.code != "ts_no_offset":
                raise
            repaired = dict(row)
            repaired["ts"] = str(row.get("ts", "")).strip() + "Z"
            keyed = normalise_row(repaired)
            legacy.append(str(row.get("ts", "")).strip())
        index.setdefault(row_key(keyed), row)
    out = {"log_rows": list(log_rows), "append": [], "conflicts": [], "refused": [], "legacy_ts": legacy}
    for shard in shard_rows:
        try:
            prepared = _prepare_shard(shard)
        except LedgerError as error:
            out["refused"].append(_refused(shard, error))
            continue
        key = row_key(prepared)
        existing = index.get(key)
        if existing is None:
            out["append"].append(full_row(prepared))
            continue
        fields = _conflict_fields(existing, shard, prepared.get("exit_reason") or None)
        if fields:
            stale = stale_derived(fields)
            out["conflicts"].append({"key": key, "fields": fields, "proposed": None,
                                     "stale_derived": stale})
            out["append"].append(full_row(_correction_row(normalise_row(existing), prepared, stale)))
    return out


def _prepare_shard(shard):
    """Normalise one executor row and give its exit the mechanism, not the leg.

    The executor writes the leg it filed, so the fold re-labels from the fill: a stop leg that filled on
    the favourable side of its own trigger is a `flatten`; a `stop` that is left standing must name the
    monitor fire. Direction is read from the shard and defaults to long — the fold does not infer a short
    from price order, because inventing a direction is how a wrong mechanism gets certified.
    """
    check_shard_row(shard)
    row = normalise_row({key: value for key, value in shard.items() if key in COLUMNS})
    reason = str(shard.get("exit_reason") or "").strip().lower()
    if not reason:
        return row
    family = _leg_family(reason)
    if family in ("flush", "eod", "flatten"):
        row["exit_reason"] = family
        return row
    direction = str(shard.get("direction") or "long").strip().lower()
    trigger = shard.get("stop") if family == "stop" else shard.get("target")
    row["exit_reason"] = classify_exit(
        reason, direction, trigger, shard.get("exit_price"),
        market_at_file=shard.get("market_at_exit_file"),
        monitor_session_id=shard.get("monitor_session_id", MISSING))
    return row


def format_conflicts(conflicts):
    """The visible flag the report must print — N89's answer to a silent dedupe."""
    if not conflicts:
        return ""
    lines = ["LEDGER CONFLICT (N89): %d row(s) already in DECISION_LOG.csv were folded against an "
             "executor shard that disagrees; nothing was picked silently and no pushed row was rewritten;"
             " each conflict is resolved by the named owner and corrected by an appended row." % len(conflicts)]
    for conflict in conflicts:
        lines.append("  key=%s" % " / ".join(conflict["key"]))
        for field in COLUMNS:
            if field not in conflict["fields"]:
                continue
            item = conflict["fields"][field]
            lines.append("    %s: log=%r shard=%r -> %s wins (%s)" % (
                item.field, item.log_value, item.shard_value, item.winner, item.resolved_by))
        if conflict.get("stale_derived"):
            lines.append("    DERIVED RECOMPUTE REQUIRED: %s are the report's columns computed over the "
                         "old executor prices" % ", ".join(conflict["stale_derived"]))
    return "\n".join(lines)


def format_refused(refused):
    """Rows the fold could not honestly write, as a line the report has to print rather than skip."""
    if not refused:
        return ""
    lines = ["REFUSED by pam_ledger (N89/N91): %d shard row(s) are not foldable as written. The report "
             "must print this line in the session report; it may not drop the row quietly." % len(refused)]
    for row in refused:
        lines.append("  REFUSED %s %s rule_ref=%s [%s]: %s" % (
            row["ts"], row["ticker"], row["rule_ref"], row["error"], row["message"]))
    return "\n".join(lines)


# ---------------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------------

def _read_csv(path):
    with open(path, newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def main(argv):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fold", action="store_true",
                        help="fold executor shards against the decision log and print what the report "
                             "should append, plus every conflict and refusal")
    parser.add_argument("--log", default="cloud/state/logs/DECISION_LOG.csv")
    parser.add_argument("--shard", action="append", default=[],
                        help="a shard CSV (repeatable)")
    parser.add_argument("--shard-dir", help="directory tree of run shards to fold; every CSV in it is read, "
                                            "and the ones whose header is not the §4 contract are skipped")
    parser.add_argument("--write", action="store_true",
                        help="append the folded rows to --log (pam-report is the only writer allowed to)")
    parser.add_argument("--classify-exit", metavar="JSON",
                        help='print the mechanism for one exit, e.g. '
                             '\'{"leg":"stop","direction":"long","trigger":613.835,'
                             '"exit_price":615.472,"market_at_file":615.40}\'')
    parser.add_argument("--classify-reject", metavar="JSON",
                        help='print the reject class of a row the way the console counts it, e.g. '
                             '\'{"rule_ref":"broker_untradeable"}\'')
    args = parser.parse_args(argv[1:])

    if args.classify_reject:
        print(reject_class_of(json.loads(args.classify_reject)))
        return 0

    if args.classify_exit:
        spec = json.loads(args.classify_exit)
        print(explain_exit(spec.get("leg"), spec.get("direction", "long"), spec.get("trigger"),
                           spec.get("exit_price"), spec.get("market_at_file"),
                           spec.get("monitor_session_id", MISSING)))
        return 0

    shards = list(args.shard)
    if args.shard_dir:
        if not os.path.isdir(args.shard_dir):
            parser.error("--shard-dir %s is not a directory" % args.shard_dir)
        for root, _, names in os.walk(args.shard_dir):
            shards.extend(os.path.join(root, name) for name in sorted(names) if name.endswith(".csv"))
    if not args.fold or not shards:
        parser.error("--fold needs at least one --shard or a --shard-dir")
    log_rows = _read_csv(args.log) if os.path.exists(args.log) else []
    shard_rows, unreadable, skipped = [], [], []
    # A path named on the command line is an instruction to read it, so it is never silently "skipped":
    # read_shard's refusals put it in the report instead. Only paths *discovered* by --shard-dir get the
    # not-a-ledger-shard filter, because that tree contains other roles' CSVs (broker snapshots, scan
    # slices) and, measured 2026-11-19, one non-UTF-8 file that used to raise straight out of main().
    explicit = set(args.shard)
    for path in shards:
        if path not in explicit and not is_ledger_shard(path):
            skipped.append(path)
            continue
        try:
            good, ragged = read_shard(path)
        except LedgerError as exc:
            unreadable.append((path, exc.code, str(exc)))
            continue
        for bad in ragged:
            unreadable.append((path, "shard_row_ragged",
                               "line %d has %d fields, not %d — it was never a 23-column row and the "
                               "fold will not guess which columns its prose occupies" % (
                                   bad["line"], bad["fields"], len(COLUMNS))))
        shard_rows.extend(good)
    result = fold(log_rows, shard_rows)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, lineterminator="\n")
    for row in result["append"]:
        writer.writerow(row)
    report = format_conflicts(result["conflicts"])
    if result.get("legacy_ts"):
        print("legacy log rows keyed as UTC (ts had no offset, rows NOT rewritten): %s" % ", ".join(result["legacy_ts"]))
    refused = format_refused(result["refused"])
    print(report or "no conflicts")
    print(refused or "")
    for path, code, message in unreadable:
        print("  REFUSED %s [%s]: %s" % (path, code, message))
    if skipped:
        print("skipped, not decision-log shards (%d): %s" % (len(skipped), ", ".join(skipped)))
    print("APPEND (%d row(s)):" % len(result["append"]))
    print(buffer.getvalue(), end="")
    if args.write and result["append"]:
        if not os.path.exists(args.log):
            with open(args.log, "w", newline="") as handle:
                csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n").writeheader()
        with open(args.log, "a", newline="") as handle:
            out = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
            for row in result["append"]:
                out.writerow(row)
        print("WROTE %d row(s) to %s" % (len(result["append"]), args.log))
    elif args.write:
        print("nothing to write")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
