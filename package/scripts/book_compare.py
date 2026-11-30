#!/usr/bin/env python3
"""Strict book vs loose book, read straight out of the decision log.

N113 (Part 3), the last piece of Florence's D3 amendment of 2026-11-20: "let the loose book trade now,
then build the LP verifier so qualifying setups get book=strict, then compare loose vs strict and adopt
or ignore strict accordingly." The comparison is the whole point of the amendment, and until this script
existed nothing in the repo could answer it: `pam-lp-levels` promised `scripts/book_compare.py` by name
and the log had a `book` column nobody aggregated.

Design rules, each one here because the alternative broke in the 19 Nov post-mortem:

1. Every number comes from `ledger_stats.py`'s own definitions (`stats`, `contrib`, `is_closed`,
   `is_entry`, `read_log`), so this table can never disagree with the dashboard. `ledger_stats.py` is read,
   not modified - it stays the §4 contract authority.
2. Reject reasons bucket on compliance.py's real code names. The composite `strict_equity_allowlist_required`
   is in the list on purpose: 52 rows carry it and the comparison has to count the pre-amendment trades,
   not hide them.
3. A book bucket is only as good as its closed trades, so `closed_trades` and a `pf_conclusive` flag read
   against §2.6's INCONCLUSIVE_N print next to every statistic. Two closed trades prove nothing, and the
   honest output says so instead of showing a profit factor of 1.99.
4. Rows with ticker NONE are tick notes, not setups. They keep their row count but get their own
   disposition so they cannot inflate either book's reject mix.

Read-only: no market data, no account, no order. Stdlib only.

    python3 scripts/book_compare.py --selftest
    python3 scripts/book_compare.py
    python3 scripts/book_compare.py --since 2026-11-20 --json
"""

import argparse
import json
import os
import re
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import ledger_stats  # noqa: E402  (the §4 reader and every statistic below - reused, not reimplemented)
import sizing  # noqa: E402

DEFAULT_LOG = os.path.join(REPO, "cloud", "state", "logs", "DECISION_LOG.csv")
BOOKS = ("strict", "loose")
BLANK = "(blank)"
UNCLASSIFIED = "unclassified"

# The codes that have actually been written into reason_if_rejected / rule_ref: compliance.py's
# entry-mode refusals, plus the names the gate used before the 2026-11-20 split. Add to this list when a
# new code ships, otherwise the row silently lands in `unclassified`.
REASON_CODES = (
    "strict_equity_allowlist_required", "book_not_permitted", "equity_allowlist_required",
    "no_verified_htf_lp_confluence", "outside_shortlist_cut", "stale_or_breached_signal",
    "lp_breached", "entry_price_far_above_market", "target_already_traversed",
    "valid_until_expired", "no_candidates", "no_capacity", "degraded_bullet",
    "risk_observation_not_persisted", "event_blackout", "outside_contest",
    "closed_or_unknown_session", "position_limit_with_pending_openings",
    "order_quota_requires_exit_headroom", "broker_order_capacity",
    "concentration_both_denominators", "gross_book_and_cash_buffer", "broker_cash_buffer",
    "initial_margin_buffer", "stop_inside_tick", "fee_aware_sizing_or_book_limit",
    "price_below_contest_floor", "company_below_market_cap_floor", "not_an_eligible_stock",
    "security_not_tradable", "symbol_already_open_or_pending_reconcile_first",
    "position_limit_already_exceeded", "executed_order_limit_already_exceeded",
    "liquidity_or_maintenance_alert", "held_security_outside_equity_allowlist",
    "pending_security_outside_equity_allowlist", "stop_on_wrong_side_of_entry", "flatten_due",
    # N125 (Florence 2026-11-20): the ENTRY leg became a market order and these two guards came with it.
    # A comparison that filed them as `unclassified` would hide the reason nothing was bought.
    "entry_drift_beyond_collar", "market_entry_outside_regular_hours", "adverse_drift_toward_stop",
    # The codes the post-amendment log actually carries, measured 2026-11-19 on origin/main: once the book
    # stopped refusing, these are what stopped the fills. They are the gate's and lead's own names, not
    # compliance.py's, so the vocabulary test cannot discover them - they had to be read off the rows.
    "gate_attempt_budget_exhausted", "evidence_validity_window", "evidence-validity-window",
    "risk-observation-not-persisted-remote", "duplicate_exposure", "entry_above_market",
    "queue_serial_first_pass", "incomplete_or_invalid_evidence", "stage-crash-no-artifact",
    "broker_untradeable",
    # D4's per-family kill switch (scripts/d4_check.py -> cloud/state/risk/d4_status.json). A strategy-governance
    # refusal: the signal was not judged on merit and the venue did not answer, so it belongs in neither the
    # edge maths nor the infrastructure count. Unclassified by ledger_stats.py's token tables until their owner
    # adds it (N114's scope limit), which is the honest answer - but it must never count as `unclassified`
    # *code*, or the comparison would hide that a retired family stopped trading.
    "family_retired_d4",
    # N50 (scripts/p178_override.sh -> cloud/state/risk/override.json): a human took the wheel. Neither
    # an edge result nor an infrastructure fault - the setup was not wrong - but it must be countable
    # as its own reason, or a day spent halted would read as a batch of unexplained refusals.
    "human_override_halt",
)
_CODE_RE = {code: re.compile(r"\b%s\b" % re.escape(code)) for code in REASON_CODES}

# Phrases, not codes: the log's own prose for "the gate said yes and nothing was bought". That outcome is
# neither a reject nor a trade and must not be counted as either (18 Nov rows 1-2).
PASSED_NO_ORDER = ("no order placed", "gate pass", "not worked")
AWAITING_GATE = ("awaiting_gate", "candidate from pam-1-scan")


def book_of(row):
    label = (row.get("book") or "").strip().lower()
    return label or BLANK


def disposition(row):
    """One of closed / open / passed_no_order / awaiting_gate / rejected / tick_note / no_reason."""
    if (row.get("ticker") or "").strip().upper() in ("", "NONE"):
        return "tick_note"
    if ledger_stats.is_closed(row):
        return "closed"
    if ledger_stats.is_entry(row):
        return "open"
    text = (row.get("reason_if_rejected") or "").strip().lower()
    if not text:
        return "no_reason"
    if any(phrase in text for phrase in PASSED_NO_ORDER):
        return "passed_no_order"
    if any(phrase in text for phrase in AWAITING_GATE):
        return "awaiting_gate"
    return "rejected"


def reasons_of(row):
    """Every known code the row cites; a row may legitimately carry two (e.g. triage + book refusal)."""
    blob = "%s %s" % (row.get("reason_if_rejected") or "", row.get("rule_ref") or "")
    return [code for code in REASON_CODES if _CODE_RE[code].search(blob)]


def summarize(rows, params):
    closed = [row for row in rows if disposition(row) == "closed"]
    st = ledger_stats.stats(closed, params)
    counts = Counter(disposition(row) for row in rows)
    rejected = [row for row in rows if disposition(row) == "rejected"]
    reasons = Counter()
    unclassified = 0
    for row in rejected:
        codes = reasons_of(row)
        if not codes:
            unclassified += 1
        reasons.update(codes)
    return {
        "rows": len(rows),
        "dispositions": {key: counts.get(key, 0) for key in
                         ("closed", "open", "passed_no_order", "awaiting_gate", "rejected",
                          "tick_note", "no_reason")},
        "closed_trades": len(closed),
        "wins": round(st["win"] * st["n"] / 100.0) if st["n"] else 0,
        "win_rate_pct": st["win"],
        "avg_R": st["exp_r"],
        "profit_factor": st["pf"],
        "total_pf_contrib_usd": st["sum_usd"],
        "total_R": st["sum_r"],
        "gross_profit_usd": st["gp"],
        "gross_loss_usd": st["gl"],
        "pf_conclusive": len(closed) >= ledger_stats.INCONCLUSIVE_N,
        "rejects": len(rejected),
        "rejects_by_reason": [[code, n] for code, n in
                              sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))],
        "rejects_without_known_code": unclassified,
    }


def compare(books):
    """Loose-minus-strict deltas on the three numbers that decide whether the LP filter earns its keep."""
    strict, loose = books["strict"], books["loose"]
    if not strict["rows"] or not loose["rows"]:
        absent = [label for label in BOOKS if not books[label]["rows"]]
        return {"note": "no rows carry %s yet, nothing to compare" % " and ".join(absent)}
    if not strict["closed_trades"] or not loose["closed_trades"]:
        return {"note": "one book has no closed trades yet, so there is nothing to difference"}

    def delta(key, dp=3):
        return round((loose[key] or 0) - (strict[key] or 0), dp)

    return {"win_rate_pct_loose_minus_strict": delta("win_rate_pct", 1),
            "avg_R_loose_minus_strict": delta("avg_R"),
            "profit_factor_loose_minus_strict": delta("profit_factor"),
            "strict_conclusive": strict["pf_conclusive"], "loose_conclusive": loose["pf_conclusive"]}


def build(log_path=DEFAULT_LOG, since=None, params=None):
    notes = []
    if params is None:
        try:
            params = sizing.load_params()
        except (OSError, KeyError) as exc:
            params = {}
            notes.append("pam_params.csv unreadable (%s), stats fall back to the log's own dollars" % exc)
    rows, read_notes = ledger_stats.read_log(log_path)
    notes.extend(read_notes)
    if since:
        kept = []
        dropped = 0
        for row in rows:
            when = ledger_stats.parse_ts(row.get("ts"))
            day = ledger_stats.et_date_of(when) if when else None
            if day and day >= since:
                kept.append(row)
            else:
                dropped += 1
        notes.append("--since %s: %d rows kept, %d outside the window or unparseable" % (
            since, len(kept), dropped))
        rows = kept
    books = {}
    for row in rows:
        books.setdefault(book_of(row), []).append(row)
    table = {}
    for label in list(BOOKS) + [key for key in sorted(books) if key not in BOOKS]:
        table[label] = summarize(books.get(label, []), params)
        if label not in books:
            table[label]["note"] = "no rows carry this book yet"
    for label in sorted(books):
        if label in ("strict", "loose"):
            continue
        notes.append("unexpected book value %r on %d row(s); a strict label only ever comes from "
                     "scripts/lp_verify.py" % (label, len(books[label])))
    return {"schema": 1, "kind": "book_compare", "log": log_path, "since": since,
            "rows": len(rows), "inconclusive_below": ledger_stats.INCONCLUSIVE_N,
            "books": table, "comparison": compare(table), "notes": notes}


def _fmt(value, dp=2, suffix=""):
    if value is None:
        return "n/a"
    return ("%.*f%s" % (dp, value, suffix)) if isinstance(value, float) else str(value)


def render(doc):
    lines = ["Book comparison from %s (%d rows%s)" % (
        doc["log"], doc["rows"], ", --since " + doc["since"] if doc["since"] else "")]
    for label, book in doc["books"].items():
        lines.append("")
        lines.append("book=%s  rows=%d  closed=%d  open=%d  passed_no_order=%d  awaiting_gate=%d  "
                     "rejected=%d  tick_notes=%d" % (
                         label, book["rows"], book["dispositions"]["closed"],
                         book["dispositions"]["open"], book["dispositions"]["passed_no_order"],
                         book["dispositions"]["awaiting_gate"], book["dispositions"]["rejected"],
                         book["dispositions"]["tick_note"]))
        lines.append("  win_rate=%s  avg_R=%s  profit_factor=%s  total_pf_contrib=%s USD  total_R=%s  "
                     "(%d closed trades, %s under §2.6's %d)" % (
                         _fmt(book["win_rate_pct"], 1, "%"), _fmt(book["avg_R"], 3),
                         _fmt(book["profit_factor"], 3), _fmt(book["total_pf_contrib_usd"]),
                         _fmt(book["total_R"], 3), book["closed_trades"],
                         "conclusive" if book["pf_conclusive"] else "INCONCLUSIVE",
                         doc["inconclusive_below"]))
        lines.append("  gross profit=%s USD  gross loss=%s USD" % (
            _fmt(book["gross_profit_usd"]), _fmt(book["gross_loss_usd"])))
        if book["rejects_by_reason"]:
            lines.append("  rejects by reason: " + ", ".join(
                "%s=%d" % (code, n) for code, n in book["rejects_by_reason"]))
        else:
            lines.append("  rejects by reason: none")
        if book["rejects_without_known_code"]:
            lines.append("  rejects with no known code: %d (add the code to REASON_CODES rather than "
                         "letting it vanish)" % book["rejects_without_known_code"])
        if book.get("note"):
            lines.append("  " + book["note"])
    lines.append("")
    cmp_ = doc["comparison"]
    if "note" in cmp_:
        lines.append("strict vs loose: " + cmp_["note"])
    else:
        lines.append("strict vs loose (loose minus strict): win_rate %s pp, avg_R %s, "
                     "profit_factor %s" % (_fmt(cmp_["win_rate_pct_loose_minus_strict"], 1),
                                           _fmt(cmp_["avg_R_loose_minus_strict"], 3),
                                           _fmt(cmp_["profit_factor_loose_minus_strict"], 3)))
    for note in doc["notes"]:
        lines.append("note: " + note)
    return "\n".join(lines)


def _synthetic_log(path, keep=None):
    """A log whose every clause gets exercised: both books, a closed win and loss in each, an
    open bullet, a passed-but-not-worked row, a tick note, and rejects citing two codes at once.
    `keep` prunes the row list so a variant can hit one branch of the comparison."""
    header = ",".join(ledger_stats.COLUMNS)
    rows = [
        # strict, closed winner
        dict(book="strict", ticker="AMD", ts="2026-11-20T15:00:00Z", order_id="101", fill_price="538.70",
             exit_price="544.00", exit_reason="target", R_realized="1.40", pf_contrib="140.00"),
        # strict, closed loser
        dict(book="strict", ticker="MU", ts="2026-11-20T15:15:00Z", order_id="102", fill_price="640.00",
             exit_price="635.00", exit_reason="stop", R_realized="-1.00", pf_contrib="-100.00"),
        # loose, two closed: +0.9 / -1.1
        dict(book="loose", ticker="JNJ", ts="2026-11-20T15:30:00Z", order_id="103", fill_price="270.00",
             exit_price="271.00", exit_reason="target", R_realized="0.90", pf_contrib="90.00"),
        dict(book="loose", ticker="WMT", ts="2026-11-20T15:45:00Z", order_id="104", fill_price="127.00",
             exit_price="126.00", exit_reason="stop", R_realized="-1.10", pf_contrib="-110.00"),
        # an entry still open, and a gate pass that was never worked
        dict(book="loose", ticker="NVDA", ts="2026-11-20T16:00:00Z", order_id="105", fill_price="180.00",
             gate_results="R1 P"),
        dict(book="loose", ticker="GOOG", ts="2026-11-18T18:39:00Z",
             reason_if_rejected="gate PASSED but NO ORDER PLACED - the pre-blackout window lapsed",
             rule_ref="§0.3 rule 1 (blackout)"),
        # rejects: the retired composite code, and a two-code triage row
        dict(book="loose", ticker="BE", ts="2026-11-19T15:18:00Z",
             reason_if_rejected="GATE REJECT - verbatim reason strict_equity_allowlist_required",
             rule_ref="§1 D3"),
        dict(book="loose", ticker="MSFT", ts="2026-11-19T15:45:00Z",
             reason_if_rejected="REJECTED at triage: stale_or_breached_signal and "
                                "strict_equity_allowlist_required", rule_ref="§12.1"),
        dict(book="loose", ticker="AMD", ts="2026-11-19T15:52:00Z",
             reason_if_rejected="REJECTED at gate Phase-2: no_verified_htf_lp_confluence",
             rule_ref="§12.1"),
        dict(book="loose", ticker="GOOG", ts="2026-11-19T15:52:00Z",
             reason_if_rejected="REJECTED at ranking: outside_shortlist_cut", rule_ref="D9"),
        dict(book="loose", ticker="SNDK", ts="2026-11-19T15:52:00Z",
             reason_if_rejected="no_verified_htf_lp_confluence + book_not_permitted", rule_ref="§12.1"),
        # a row whose reason cites no known code at all, and the tick note
        dict(book="loose", ticker="MA", ts="2026-11-19T15:45:00Z",
             reason_if_rejected="REJECTED: the level sat 6.4 ATR away", rule_ref="§12.1"),
        dict(book="loose", ticker="NONE", ts="2026-11-19T15:30:00Z",
             reason_if_rejected="NO CANDIDATES THIS TICK", rule_ref="entry_window"),
    ]
    if keep:
        rows = [row for row in rows if keep(row)]
    with open(path, "w", newline="") as fh:
        fh.write(header + "\n")
        for row in rows:
            fh.write(",".join('"%s"' % (row.get(col, "") or "").replace('"', "'")
                              for col in ledger_stats.COLUMNS) + "\n")
    return len(rows)


def selftest():
    import csv
    import tempfile

    failures = []
    checks = [0]

    def case(name, ok, detail=""):
        checks[0] += 1
        if not ok:
            failures.append("%s %s" % (name, detail))

    with tempfile.TemporaryDirectory() as where:
        log = os.path.join(where, "DECISION_LOG.csv")
        n = _synthetic_log(log)
        doc = build(log, params={})
        strict, loose = doc["books"]["strict"], doc["books"]["loose"]
        case("synthetic rows all parsed", doc["rows"] == n, doc["rows"])
        case("strict book separated", strict["rows"] == 2 and loose["rows"] == n - 2, strict["rows"])
        case("strict pf = 140/100", abs(strict["profit_factor"] - 1.4) < 1e-9, strict["profit_factor"])
        case("strict win rate 50", abs(strict["win_rate_pct"] - 50.0) < 1e-9, strict["win_rate_pct"])
        case("strict avg R 0.2", abs(strict["avg_R"] - 0.2) < 1e-9, strict["avg_R"])
        case("strict total 40", abs(strict["total_pf_contrib_usd"] - 40.0) < 1e-9,
             strict["total_pf_contrib_usd"])
        case("loose pf = 90/110", loose["profit_factor"] == round(90.0 / 110.0, 3),
             loose["profit_factor"])
        case("both books below the threshold report inconclusive",
             not strict["pf_conclusive"] and not loose["pf_conclusive"])
        case("sample size printed with every stat", strict["closed_trades"] == 2 and
             loose["closed_trades"] == 2)
        case("open bullet is not a closed trade", loose["dispositions"]["open"] == 1)
        case("gate-pass-not-worked is not a reject",
             loose["dispositions"]["passed_no_order"] == 1 and loose["rejects"] == 6, loose["rejects"])
        case("tick note kept out of the reject mix", loose["dispositions"]["tick_note"] == 1)
        codes = dict(loose["rejects_by_reason"])
        case("retired composite code still counts", codes.get("strict_equity_allowlist_required") == 2,
             codes)
        case("two-code row lands in both buckets", codes.get("stale_or_breached_signal") == 1 and
             codes.get("no_verified_htf_lp_confluence") == 2, codes)
        case("book_not_permitted is its own code", codes.get("book_not_permitted") == 1, codes)
        case("unknown reason counted, never dropped", loose["rejects_without_known_code"] == 1,
             loose["rejects_without_known_code"])
        case("6 reject rows, 7 code hits and 1 unknown",
             sum(codes.values()) == 7 and loose["rejects"] == 6, (sum(codes.values()), loose["rejects"]))
        cmp_ = doc["comparison"]
        case("comparison differences both books", cmp_ and "note" not in cmp_, cmp_)
        case("delta sign is loose minus strict",
             cmp_["avg_R_loose_minus_strict"] == round(-0.1 - 0.2, 3) and
             cmp_["win_rate_pct_loose_minus_strict"] == 0.0, cmp_)
        # --since drops the 18 Nov row and everything before the boundary
        cut = build(log, since="2026-11-19", params={})
        case("--since filters by ET date of the log timestamp", cut["rows"] == n - 1, cut["rows"])
        case("--since explains itself in notes", any(note.startswith("--since") for note in cut["notes"]))
        # an empty log and a missing log both say so instead of crashing
        open(os.path.join(where, "empty.csv"), "w").write(",".join(ledger_stats.COLUMNS) + "\n")
        empty = build(os.path.join(where, "empty.csv"), params={})
        case("empty log yields both books at zero",
             empty["books"]["strict"]["rows"] == 0 and empty["books"]["loose"]["rows"] == 0,
             empty["rows"])
        case("empty log says which books are absent",
             "no rows carry strict and loose yet" in empty["comparison"]["note"], empty["comparison"])
        case("empty log prints n/a rather than a division", "win_rate=n/a" in render(empty))
        one_sided = os.path.join(where, "strict_only.csv")
        _synthetic_log(one_sided, keep=lambda row: row["book"] == "strict")
        sided = build(one_sided, params={})
        case("one book only: the table still prints both buckets",
             sided["books"]["loose"]["rows"] == 0 and
             "no rows carry loose yet" in sided["comparison"]["note"], sided["comparison"])
        no_closed = os.path.join(where, "no_closed.csv")
        _synthetic_log(no_closed, keep=lambda row: not (row["book"] == "loose" and
                                                        row.get("exit_price")))
        nc = build(no_closed, params={})
        case("both books trading but none closed is its own answer",
             nc["books"]["strict"]["closed_trades"] == 2 and nc["books"]["loose"]["closed_trades"] == 0 and
             "no closed trades" in nc["comparison"]["note"], nc["comparison"])
        case("a book with no rows says so in its own line",
             "no rows carry this book yet" in render(sided), render(sided))
        missing = build(os.path.join(where, "absent.csv"), params={})
        case("missing log is a note, not a stack trace",
             any("missing" in note for note in missing["notes"]), missing["notes"])
        # a book value nobody wrote (a hand-edited strict, a typo) surfaces instead of vanishing
        odd = os.path.join(where, "odd.csv")
        _synthetic_log(odd)
        with open(odd, "a", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["2026-11-20T16:15:00Z", "CRWD", "M15", "FS-reversal", " Strict "] +
                            [""] * 18)
            writer.writerow(["2026-11-20T16:16:00Z", "DASH", "M15", "FS-reversal", ""] +
                            [""] * 18)
        weird = build(odd, params={})
        case("book labels are matched case- and whitespace-insensitively",
             weird["books"]["strict"]["rows"] == 3, weird["books"]["strict"]["rows"])
        blanked = build(odd, params={})
        case("a row with no book gets its own bucket", blanked["books"][BLANK]["rows"] == 1 and
             any("unexpected book" in note for note in blanked["notes"]), blanked["notes"])
        case("json output round-trips", json.loads(json.dumps(doc, sort_keys=True))["kind"] ==
             "book_compare")
    print("book_compare selftest: %d checks, %d failed" % (
        checks[0], len(failures)), file=sys.stderr)
    for line in failures:
        print("FAIL " + line, file=sys.stderr)
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--log", default=DEFAULT_LOG, help="DECISION_LOG.csv path")
    parser.add_argument("--since", help="count only rows on or after this ET date (YYYY-MM-DD)")
    parser.add_argument("--json", action="store_true", help="machine-readable instead of the table")
    parser.add_argument("--out", help="write the document to this path as well")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    doc = build(args.log, since=args.since)
    if args.out:
        directory = os.path.dirname(os.path.abspath(args.out))
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(args.out, "w") as fh:
            json.dump(doc, fh, indent=2, sort_keys=True)
            fh.write("\n")
    print(json.dumps(doc, indent=2, sort_keys=True) if args.json else render(doc))
    return 1 if any("missing" in note or "unreadable" in note or "drifted" in note
                    for note in doc["notes"]) else 0


if __name__ == "__main__":
    sys.exit(main())
