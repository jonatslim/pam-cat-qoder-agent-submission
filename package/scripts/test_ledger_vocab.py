#!/usr/bin/env python3
"""N89 + N91 — the ledger's column ownership, canonical forms and exit mechanisms (W-ledger).

Plain `python3 scripts/test_ledger_vocab.py`, no external deps, no network. Every case cites the row it
was measured from:

  * the META collision: `cloud/state/runs/2026-11-18/1445_executor.csv` row 2 vs
    `cloud/state/logs/DECISION_LOG.csv` row 4 (N89) and `1445_executor.json` `orders[1]` = order
    3299828, a SELL limit filed 613.835 that filled 615.472 seven seconds after the entry (N84/N91);
  * the NVDA/NONE rows: `DECISION_LOG.csv` rows 6-7 use `;` inside `gate_results` where the shard uses
    `|`, and rows 2-3 write `rule_ref` as `§0.3 rule 1 (blackout) + §2.1 R1-R8 (passed)` where rows 8-58
    write bare ids;
  * the malformed gate row: `cloud/state/runs/2026-11-19/1030_gate.csv` is a 23-column header over a
    17-field row whose `order_id` holds ~1,900 chars of prose and whose `fill_price` holds the string
    `R4` (`_temp/W-evidence_result.md` §5), which is the row a fold must refuse instead of laundering.

Every case that names a §4 column asserts the same order `scripts/ledger_stats.py:41` writes, so the ledger
policy and the deck cannot drift apart.

Statuses: PASS/FAIL only — this file pins behaviour that must never regress, it has no XFAIL cases.
Exits non-zero on any FAIL.
"""

import csv
import datetime
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
import pam_ledger as led  # noqa: E402

_results = []

pam_ledger_error = led.LedgerError


def case(name, cond, detail=""):
    # `detail` is only ever shown on a FAIL: the CLI checks below need the subprocess output to be
    # diagnosable, and a green suite must stay one line per check.
    _results.append((name, ("PASS" if cond else "FAIL") + (("  " + detail.replace("\n", " | "))
                                                           if not cond and detail else "")))


def refuses(name, fn, exc=pam_ledger_error):
    """The rule is a REFUSAL, so the test passes only if the call raises and nothing is returned."""
    try:
        value = fn()
    except exc:
        _results.append((name, "PASS"))
        return
    except Exception as e:  # wrong error type = the guard is not the one we filed
        _results.append((name, "FAIL  (%s raised instead of %s)" % (type(e).__name__, exc.__name__)))
        return
    _results.append((name, "FAIL  (no refusal, returned %r)" % (value,)))


# ---------------------------------------------------------------- N91 — the exit_reason vocabulary
def test_enum():
    case("N91 §4/skill: the allowed set is target|stop|flush|eod|flatten, in that documented order",
         led.EXIT_REASONS == ("target", "stop", "flush", "eod", "flatten"))
    case("N91: 'flatten' is a legal exit_reason", "flatten" in led.EXIT_REASONS)
    refuses("N91: an invented label is refused (the live prompt's 'stop_monitored' is not in the schema)",
            lambda: led.check_exit_reason("stop_monitored"))


# ---------------------------------------------------------------- N91 — mechanism, not leg
def test_meta_flatten():
    # 1445_executor.json: order 3299828, side sell, order_type limit, price 613.835, filled 615.472.
    # A SELL limit below the market is marketable, so the position was flattened: never stopped (N84).
    got = led.classify_exit(leg="stop", direction="long", trigger=613.835, exit_price=615.472,
                            market_at_file=615.40)
    case("N91 META 3299828: a sell-limit 'stop' that filled above its own trigger is a flatten",
         got == "flatten")
    case("N91 META: the flatten carries the mechanism in its evidence line",
         led.explain_exit(leg="stop", direction="long", trigger=613.835, exit_price=615.472,
                          market_at_file=615.40).startswith("flatten:"))
    # Short mirror: a BUY limit at/above market is the same mistake mirrored.
    case("N91 short mirror: a buy-limit 'stop' at or above market is a flatten",
         led.classify_exit(leg="stop", direction="short", trigger=166.90, exit_price=165.20,
                           market_at_file=165.00) == "flatten")
    # A stop leg that filled THROUGH its trigger (market ran to it) is still not a monitored stop
    # unless a monitor fired it — see test_stop_needs_session.
    case("N91: a stop leg that filled on the adverse side of its trigger is a mechanism stop, "
         "and still needs the monitor's evidence",
         led.classify_exit(leg="stop", direction="long", trigger=613.835, exit_price=613.10,
                           market_at_file=613.00,
                           monitor_session_id="sess_monitor_1") == "stop")


def test_monitor_fired_stop():
    got = led.classify_exit(leg="stop", direction="long", trigger=613.835, exit_price=611.02,
                            market_at_file=611.40, monitor_session_id="sess_00vwmonitor1")
    case("N91: a close the monitor actually fired is 'stop' and cites the session",
         got == "stop")
    case("N91: the monitor's session id is carried in the evidence, not lost",
         "sess_00vwmonitor1" in led.explain_exit(leg="stop", direction="long", trigger=613.835,
                                                 exit_price=611.02, market_at_file=611.40,
                                                 monitor_session_id="sess_00vwmonitor1"))
    refuses("N91: 'stop' is refused when the shard names no monitor session id",
            lambda: led.classify_exit(leg="stop", direction="long", trigger=613.835,
                                      exit_price=611.02, monitor_session_id=None))
    refuses("N91: an empty string is not a monitor session id either",
            lambda: led.classify_exit(leg="stop", direction="long", trigger=613.835,
                                      exit_price=611.02, monitor_session_id="  "))
    refuses("N91: a row already labelled stop is refused by check_row without a session id",
            lambda: led.check_row({"ts": "2026-11-19T15:00:00Z", "ticker": "META", "tf": "M15",
                                   "setup_class": "UR1", "book": "loose", "exit_reason": "stop",
                                   "signal_bar": "1795100400", "rule_ref": "§2.1 R1-R8"},
                                  monitor_session_id=None))


def test_target_and_forced_exits():
    case("N91: a target leg that filled at its own target stays 'target', not a flatten",
         led.classify_exit(leg="target", direction="short", trigger=126.82, exit_price=126.80,
                           market_at_file=127.10) == "target")
    case("N91: a long's target that filled above the target price stays 'target'",
         led.classify_exit(leg="target", direction="long", trigger=616.01, exit_price=616.44,
                           market_at_file=616.30) == "target")
    case("N91: a drawdown/halt close is 'flush' and needs no monitor session",
         led.classify_exit(leg="halt", direction="long", trigger=613.835,
                           exit_price=611.00) == "flush")
    case("N91: the calendar flatten deadline is 'eod'",
         led.classify_exit(leg="flatten_deadline", direction="long", trigger=613.835,
                           exit_price=611.00) == "eod")
    case("N91: a target leg filed on the marketable side of the market is a flatten, not a target "
         "(the N84 mirror: the leg said target, the fill said nothing to do with the level)",
         led.classify_exit(leg="target", direction="long", trigger=616.01, exit_price=615.472,
                           market_at_file=616.60) == "flatten")


def test_row_check():
    row = {"ts": "2026-11-18T20:15:27Z", "ticker": "META", "tf": "M15", "setup_class": "FS-reversal",
           "book": "loose", "signal_bar": "1795031100", "exit_reason": "flatten"}
    case("N91: check_row accepts a flatten row and returns it unchanged",
         led.check_row(row)["exit_reason"] == "flatten")
    refuses("N91: check_row refuses a blank exit_reason on a closed trade",
            lambda: led.check_row({"ticker": "META", "exit_price": "615.472", "exit_reason": ""}))
    refuses("N91: check_row refuses an unknown setup_class rather than guessing",
            lambda: led.check_row({"ticker": "META", "setup_class": "UR2", "exit_reason": "target"}))
    case("N91: a reject row (no exit) needs no exit_reason",
         led.check_row({"ticker": "NONE", "reason_if_rejected": "no candidates"}) is not None)


# ---------------------------------------------------------------- N89 — canonical forms
def test_signal_bar():
    # The log's own META value 1795031100 == the shard's 2026-11-18T14:45:00-0500, same instant.
    case("N89: an epoch-seconds signal_bar passes through as int seconds",
         led.normalise_signal_bar("1795031100") == 1795031100)
    case("N89: the shard's ISO-with-offset form normalises to the log's epoch seconds",
         led.normalise_signal_bar("2026-11-18T14:45:00-0500") == 1795031100)
    case("N89: a UTC ISO form normalises too",
         led.normalise_signal_bar("2026-11-18T19:45:00Z") == 1795031100)
    case("N89: moomoo's millisecond bar time (1445 shard, quote_cur_kline) normalises to seconds",
         led.normalise_signal_bar(1795031100000) == 1795031100)
    case("N89: the dashboard fixture's compact ET form 202611181445 normalises to the same instant",
         led.normalise_signal_bar("202611181445") == 1795031100)
    refuses("N89: a bare date with no bar time is refused, not guessed",
            lambda: led.normalise_signal_bar("2026-11-18"))
    refuses("N89: free text is refused", lambda: led.normalise_signal_bar("the 14:45 bar"))
    case("N89: normalise_row rewrites only the signal_bar field of the META shard row",
         led.normalise_row({"ticker": "META", "signal_bar": "2026-11-18T14:45:00-0500",
                            "gate_results": "R1:pass|R3:pass", "rule_ref": "R1-R8"})["signal_bar"]
         == "1795031100")


def test_separators_and_rule_ref():
    # DECISION_LOG.csv rows 6-7 use ';' inside gate_results; 1445_executor.csv uses '|'.
    case("N89: ';' is normalised to the canonical '|' inside gate_results",
         led.normalise_gate_results("R1 P;R2 clamp-off 0.4321;R8 P") == "R1 P|R2 clamp-off 0.4321|R8 P")
    case("N89: an already-canonical value is byte-identical (idempotent)",
         led.normalise_gate_results("R1:pass|R3:pass|R7:n-a") == "R1:pass|R3:pass|R7:n-a")
    case("N89: '|' is canonical and ';' is not (documented, and the fold normalises it)",
         led.INTRA_FIELD_SEPARATOR == "|" and ";" not in led.INTRA_FIELD_SEPARATOR)
    # rule_ref: DECISION_LOG.csv rows 8-58 write bare ids; rows 2-3 write '§0.3 ... + §2.1 R1-R8 ...'.
    case("N89: a bare R# id takes its §2.1 prefix",
         led.normalise_rule_ref("R1-R8") == "§2.1 R1-R8")
    case("N89: several ids join with ' + ' and each gets its documented section",
         led.normalise_rule_ref("R4 + strict_equity_allowlist_required")
         == "§2.1 R4 + strict_equity_allowlist_required")
    case("N89: entry_window is a §0.2 id", led.normalise_rule_ref("entry_window") == "§0.2 entry_window")
    case("N89: blackout is a §0.3 id", led.normalise_rule_ref("blackout") == "§0.3 blackout")
    case("N89: order_ceiling is a §0.4 id",
         led.normalise_rule_ref("order_ceiling") == "§0.4 order_ceiling")
    case("N89: an already-prefixed ref is left exactly as written",
         led.normalise_rule_ref("§0.3 rule 1 (blackout) + §2.1 R1-R8 (passed)")
         == "§0.3 rule 1 (blackout) + §2.1 R1-R8 (passed)")
    unpinned = led.normalise_rule_ref("strict_equity_allowlist_required")
    case("N89: an id the plan does not place is passed through UNPINNED, never invented",
         unpinned == "strict_equity_allowlist_required"
         and led.rule_ref_unpinned("strict_equity_allowlist_required") == ["strict_equity_allowlist_required"])
    case("N89: comma-joined ids normalise as well as ' + '-joined ones",
         led.normalise_rule_ref("R3, order_ceiling") == "§2.1 R3 + §0.4 order_ceiling")


# ---------------------------------------------------------------- N89 — a shard row is a row, not prose
def test_shard_shape():
    # 1030_gate.csv: the gate wrote ~1,900 chars into `order_id` and `R4` into `fill_price`.
    prose = ("NO REJECTION - approval with two disclosures. (1) Quantity corrected down from the "
             "dispatched 53 to the compliance sizing.size 52")
    refuses("N89: prose in the order_id column is refused, never folded (1030_gate.csv shape)",
            lambda: led.check_shard_row({"ts": "2026-11-19T15:53:30Z", "order_id": prose,
                                         "fill_price": "R4"}))
    refuses("N89: a non-numeric fill_price is refused rather than carried into the deck",
            lambda: led.check_shard_row({"ts": "2026-11-19T15:53:30Z", "fill_price": "R4"}))
    case("N89: the refusal reaches fold, so a malformed shard cannot append a fake row",
         (lambda folded: folded["append"] == [] and
          folded["refused"][0]["error"] == "shard_field_misplaced")(
             led.fold([], [{"ts": "2026-11-19T15:53:30Z", "ticker": "NVDA", "tf": "M15",
                            "setup_class": "UR1", "book": "loose", "order_id": prose,
                            "fill_price": "R4"}])))
    clean = led.fold([], [{"ts": "2026-11-19T15:53:30Z", "ticker": "NVDA", "tf": "M15",
                           "setup_class": "UR1", "book": "loose", "order_id": "3300123",
                           "fill_price": "152.01", "entry": "152.00", "stop": "153.20"}])
    case("N89: a well-shaped executor row folds with no refusal",
         not clean["refused"] and len(clean["append"]) == 1)
    case("N89: a documented placeholder order id (a pre-broker attempt) is not prose",
         led.check_shard_row({"ts": "2026-11-19T15:53:30Z", "order_id": "target-attempt-1"}) is not None)
    refuses("N89: a ts that is not the UTC ISO evaluation time is refused",
            lambda: led.check_shard_row({"ts": "yesterday afternoon"}))
    # The ';' that real gate evidence carries inside parentheses is content, not a separator.
    case("N89: ';' inside a gate_result's parenthesised evidence is left alone; only the top-level "
         "separator becomes '|'",
         led.normalise_gate_results("R1 P(size 52; scenario total 98.606632 of 100);R8 P")
         == "R1 P(size 52; scenario total 98.606632 of 100)|R8 P")
    case("N89: parenthesised evidence means the NVDA gate row's own dialect is not a conflict",
         led._gate_canonical("R1 P(a;b)|R8 P(c)") == led._gate_canonical("R1 P(a;b);R8 P(c)"))
    import tempfile
    handle, path = tempfile.mkstemp(suffix=".csv")
    try:
        with os.fdopen(handle, "w") as stream:
            stream.write(",".join(led.COLUMNS) + "\n")
            stream.write("2026-11-19T15:53:30Z,NVDA,M15,UR1,loose,1795101300,154.66,156.47,153.59,"
                         "0.583,52,8041.85,100,94.59,R1 P(a; b),"
                         "\"NO REJECTION - approval with two disclosures\",R4\n")
        good, ragged = led.read_shard(path)
        case("N89: a 17-field row in a 23-column shard is reported ragged and NOT folded from None-padding",
             good == [] and len(ragged) == 1 and ragged[0]["fields"] == 17)
    finally:
        os.unlink(path)
    for name, header, ledger in (
            ("broker snapshot", "captured_at,acc_id,total_asset,cash", False),
            ("truncated ledger header", "ts,ticker,tf,setup_class,book,signal_bar,exit_reason", True)):
        handle, path = tempfile.mkstemp(suffix=".csv")
        try:
            with os.fdopen(handle, "w") as stream:
                stream.write(header + "\n2026-11-19T15:00:00Z,NVDA,M15,UR1,loose,1,2\n")
            case("N89: is_ledger_shard names the %s the way the fold needs (%s)" % (name, ledger),
                 led.is_ledger_shard(path) is ledger)
            if ledger:
                refuses("N89: a shard that claims the §4 columns and does not carry them is refused "
                        "whole, never column-re-mapped", lambda: led.read_shard(path))
        finally:
            os.unlink(path)


# ---------------------------------------------------------------- N89 — fold, ownership, conflicts
def meta_pair():
    """The two real writers' rows for the same bullet, straight from the repo files."""
    log = {"ts": "2026-11-18T20:15:27Z", "ticker": "META", "tf": "M15", "setup_class": "FS-reversal",
           "book": "loose", "signal_bar": "1795031100", "entry": "615.24", "stop": "613.835",
           "target": "616.0108", "RR": "0.549", "size": "56", "notional": "34454.84",
           "risk_intended": "100.00", "risk_realized": "80.08",
           "gate_results": "R1 P;R2 clamp-off 0.4321;R3 P;R4 P;R6 P;R7 n/b;R8 P;blackout P;"
                           "entry_window OPEN",
           "order_id": "3299822", "fill_price": "615.24", "exit_price": "615.472",
           "exit_reason": "stop", "R_realized": "0.16512", "pf_contrib": "13.22",
           "reason_if_rejected": "", "rule_ref": "§2.1 R1-R8"}
    shard = {"ts": "2026-11-18T20:15:27Z", "ticker": "META", "tf": "M15", "setup_class": "FS-reversal",
             "book": "loose", "signal_bar": "2026-11-18T14:45:00-0500", "entry": "615.265",
             "stop": "613.835", "target": "616.0108", "RR": "0.522", "size": "56",
             "notional": "34454.84", "risk_intended": "100", "risk_realized": "80.08",
             "gate_results": "R1:pass|R2:clamp-not-filter|R3:pass|R4:pass|R6:pass|R7:n-a|R8:pass|"
                             "blackout:pass|entry_window:open",
             "order_id": "3299822", "fill_price": "615.24", "exit_price": "615.472",
             "exit_reason": "stop", "R_realized": "0.14", "pf_contrib": "11.59",
             "reason_if_rejected": "", "rule_ref": "R1-R8"}
    return log, shard


def test_ownership_split():
    log, shard = meta_pair()
    case("N89: the executor column set is fills, entry price and the raw leg numbers it read back",
         led.EXECUTOR_COLUMNS == ("signal_bar", "entry", "stop", "target", "size", "notional",
                                  "risk_realized", "gate_results", "order_id", "fill_price",
                                  "exit_price", "exit_reason"))
    case("N89: the report column set is the derived risk arithmetic",
         led.REPORT_COLUMNS == ("RR", "risk_intended", "R_realized", "pf_contrib",
                                "reason_if_rejected", "rule_ref"))
    case("N89: the two sets do not overlap and together with the shared key columns cover all 23",
         not (set(led.EXECUTOR_COLUMNS) & set(led.REPORT_COLUMNS))
         and len(set(led.EXECUTOR_COLUMNS) | set(led.REPORT_COLUMNS) | set(led.ROW_KEY)
                 | set(led.SHARED_COLUMNS)) == 23)


def test_fold_conflict():
    log, shard = meta_pair()
    folded = led.fold([log], [shard])
    case("N89: the META collision is detected on the dashboard's row key (ts,ticker,setup_class,book)",
         len(folded["conflicts"]) == 1 and folded["conflicts"][0]["key"] == led.row_key(log))
    fields = folded["conflicts"][0]["fields"]
    case("N89: the conflict names every field that differs, after normalisation",
         {"entry", "RR", "R_realized", "pf_contrib", "rule_ref"} <= set(fields))
    case("N89: normalisation removes the separator and signal_bar differences from the conflict list "
         "— they are formatting, not a two-writer disagreement",
         "gate_results" not in fields and "signal_bar" not in fields)
    case("N89: the conflict flag is visible text, not a silent pick",
         led.format_conflicts(folded["conflicts"]).startswith("LEDGER CONFLICT"))
    case("N89: the conflict says which side wins, per the ownership rule (shard owns entry/fills, "
         "report owns the derived arithmetic)",
         fields["entry"].winner == "executor shard"
         and fields["R_realized"].winner == "report"
         and fields["pf_contrib"].winner == "report")
    case("N89: fold does not rewrite the already-pushed log row",
         folded["log_rows"] == [log] and all(c["proposed"] is None for c in folded["conflicts"]))
    case("N89: the correction is an APPENDED row that cites the old order_id, per the skill's rule",
         len(folded["append"]) == 1 and "3299822" in folded["append"][0]["reason_if_rejected"])
    case("N89: the appended correction row carries the canonical forms",
         folded["append"][0]["signal_bar"] == "1795031100"
         and "|" in folded["append"][0]["gate_results"]
         and folded["append"][0]["rule_ref"].startswith("§"))
    case("N89: the appended META row's exit_reason is 'flatten' (the mechanism), not the log's 'stop'",
         folded["append"][0]["exit_reason"] == "flatten")
    case("N89: the fold names the report columns the winning shard prices have invalidated",
         folded["conflicts"][0]["stale_derived"] == ("RR", "R_realized", "pf_contrib"))
    case("N89: the correction text demands the recompute instead of quoting a stale R",
         "RECOMPUTE" in folded["append"][0]["reason_if_rejected"]
         and "RECOMPUTE" in led.format_conflicts(folded["conflicts"]))
    case("N89: an exit_reason the shard merely re-mechanises is flagged as the N91 half",
         folded["conflicts"][0]["fields"]["exit_reason"].resolved_by == "mechanism (N91)")


def test_fold_new_row():
    log = []
    shard = {"ts": "2026-11-19T15:52:00Z", "ticker": "US.MU", "tf": "M15", "setup_class": "FS-reversal",
             "book": "loose", "signal_bar": 1795101300000,
             "gate_results": "R1:pass;R6:pass", "rule_ref": "R6", "reason_if_rejected": "R6 cap reached"}
    folded = led.fold(log, [shard])
    case("N89: an unseen key appends exactly one row and reports no conflict",
         len(folded["append"]) == 1 and not folded["conflicts"])
    out = folded["append"][0]
    case("N90/N89: the appended row is normalised — ticker bare/upper, signal_bar epoch seconds, "
         "'|' separator, §-prefixed rule_ref",
         out["ticker"] == "MU" and out["signal_bar"] == "1795101300"
         and out["gate_results"] == "R1:pass|R6:pass" and out["rule_ref"] == "§2.1 R6")
    case("N89: the appended row has the 23 §4 columns in the fixed order",
         list(out.keys()) == led.COLUMNS)


def test_fold_reads_legacy_log_row_without_offset():
    legacy = {"ts": "2026-11-25T15:29:55", "ticker": "GE", "tf": "M15", "setup_class": "DR", "book": "strict",
              "signal_bar": 1795619700, "gate_results": "R1:fail", "rule_ref": "R1", "reason_if_rejected": "x"}
    shard = {"ts": "2026-11-27T15:52:00Z", "ticker": "US.MU", "tf": "M15", "setup_class": "FS-reversal",
             "book": "loose", "signal_bar": 1795101300000,
             "gate_results": "R1:pass;R6:pass", "rule_ref": "R6", "reason_if_rejected": "R6 cap reached"}
    folded = led.fold([legacy], [shard])
    case("2026-11-28: a pushed log row whose ts has no offset no longer stops the fold (keyed as UTC, row untouched)",
         len(folded["append"]) == 1 and folded["legacy_ts"] == ["2026-11-25T15:29:55"]
         and folded["log_rows"][0]["ts"] == "2026-11-25T15:29:55")
    try:
        led.fold([dict(legacy, ts="not a time")], [shard])
        raised = False
    except led.LedgerError:
        raised = True
    case("2026-11-28: any other defect in a log row is still refused, not guessed", raised)


def test_watch_evidence_from_sibling_json():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        shard_path = os.path.join(tmp, "1025-STX-watch-exit.csv")
        row = dict((c, "") for c in led.COLUMNS)
        row.update(ts="2026-11-27T10:13:10-05:00", ticker="STX", tf="M15", setup_class="UR", book="strict",
                   signal_bar="1795791600", entry="486.50", stop="491.00", target="477.38", fill_price="488.06",
                   exit_price="491.60", exit_reason="stop")
        with open(shard_path, "w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=led.COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerow(row)
        good, _ = led.read_shard(shard_path)
        case("2026-11-28: with no sibling JSON a stop shard carries no monitor session id (so it is still refused)",
             "monitor_session_id" not in good[0])
        with open(os.path.join(tmp, "1025-STX-watch-exit.json"), "w") as handle:
            json.dump({"mode": "WATCH", "session_id": "sess_x", "direction": "short"}, handle)
        good, _ = led.read_shard(shard_path)
        case("2026-11-28: the watcher's sibling JSON supplies the monitor session id and the short direction",
             good[0].get("monitor_session_id") == "sess_x" and good[0].get("direction") == "short")
        prepared = led._prepare_shard(good[0])
        case("2026-11-28: a short stopped out through its trigger folds as `stop` with that evidence",
             prepared["exit_reason"] == "stop" and "monitor_session_id" not in prepared)


def test_fold_refuses_stop_without_evidence():
    log = []
    shard = {"ts": "2026-11-19T15:52:00Z", "ticker": "META", "tf": "M15", "setup_class": "UR1",
             "book": "loose", "signal_bar": "1795101300", "exit_price": "611.00",
             "exit_reason": "stop", "fill_price": "625.26", "entry": "625.26", "stop": "628.21"}
    folded = led.fold(log, [shard])
    case("N91: a shard row labelled 'stop' with no monitor session id is refused, not folded",
         folded["refused"] and folded["refused"][0]["error"] == "stop_without_monitor_session")
    case("N91: the refusal is surfaced as a line the report must print",
         "REFUSED" in led.format_refused(folded["refused"]))
    ok = led.fold(log, [dict(shard, monitor_session_id="sess_00vwmonitor9")])
    case("N91: the same row folds once the shard names the monitor fire",
         not ok["refused"] and ok["append"][0]["exit_reason"] == "stop")


def test_dashboard_key_agreement():
    """The row key must be the key scripts/ledger_stats.py dedupes on, or the deck and the fold disagree."""
    import re
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ledger_stats.py")
    src = open(path).read()
    match = re.search(r"def row_key\(r\):\n\s*return \((.*)\)\n", src)
    columns = re.findall(r'r\.get\("([^"]+)"', match.group(1)) if match else []
    case("N89: pam_ledger.row_key is the same 4-tuple ledger_stats.py's row_key dedupes on",
         columns == list(led.ROW_KEY))
    block = re.search(r"^COLUMNS = \[(.*?)\]", src, re.M | re.S)
    case("N89: the 23-column order matches the header the dashboard writes byte-for-byte",
         block is not None and re.findall(r'"([^"]+)"', block.group(1)) == list(led.COLUMNS))


def _log_rows():
    """Every real DECISION_LOG row, so a rule that only works on invented fixtures is not a rule."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "cloud", "state", "logs", "DECISION_LOG.csv")
    return led._read_csv(path) if os.path.exists(path) else []


def test_reject_kinds():
    """N89 vocabulary: the non-strategy reject kinds W-followups/N110 add must classify, and the ledger
    must classify them the same way the console does — one classifier, not two dialects."""
    import ledger_stats
    expect = {"no_capacity": "infrastructure", "degraded_bullet": "infrastructure",
              "event_blackout": "infrastructure", "entry_window": "infrastructure",
              "order_ceiling": "infrastructure", "broker_untradeable": "broker",
              "displaced": "infrastructure", "approval_lapsed_at_executor": "infrastructure"}
    for kind, want in sorted(expect.items()):
        case("N89: reject kind %r has a class and it is %s, never 'unclassified' or 'strategy'"
             % (kind, want), led.reject_class_of({"rule_ref": kind}) == want)
    case("N89: every non-strategy kind the contract names is also a class the console gives it",
         set(led.NON_STRATEGY_REJECT_KINDS) <= set(expect)
         and all(led.reject_class_of({"rule_ref": k}) != "strategy"
                 for k in led.NON_STRATEGY_REJECT_KINDS))
    case("N89: pam_ledger.reject_class_of delegates to the dashboard's own classifier",
         all(led.reject_class_of({"rule_ref": kind}) == ledger_stats.reject_class_of({"rule_ref": kind})
             for kind in expect))
    rows = _log_rows()
    case("N89: the real log is non-empty, so the agreement checks below are not vacuous", len(rows) >= 60)
    case("N89: on every real DECISION_LOG row the ledger and the console give the same reject class",
         all(led.reject_class_of(r) == ledger_stats.reject_class_of(r) for r in rows))
    case("N89: a strategy reject still classifies as strategy, so the new kinds did not swallow it",
         led.reject_class_of({"rule_ref": "§2.1 R3"}) == "strategy")
    case("N89: a row with no reason at all is reported unclassified rather than defaulted to strategy",
         led.reject_class_of({"rule_ref": "", "reason_if_rejected": ""}) == "unclassified")
    skill = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "skills", "pam-log", "SKILL.md")
    if os.path.exists(skill):
        with open(skill, encoding="utf-8") as handle:
            text = handle.read()
        # No exclusions: N117's three gaps are closed in the skill text, so if a kind is dropped from the
        # documentation again this suite goes red on purpose.
        missing = [k for k in led.NON_STRATEGY_REJECT_KINDS
                   if led.REJECT_DOC_IDS.get(k, k) not in text]
        case("N89: every non-strategy kind this contract names is documented in skills/pam-log (%s)"
             % ("missing: " + ", ".join(missing) if missing else "all present"), not missing)
        case("N91: skills/pam-log documents the five-value exit_reason set, flatten included",
             "flatten" in text and "| `eod` | `flatten`" in text.replace("\\|", "|"))
        case("N89: the skill pins signal_bar to epoch seconds, the form this module stores",
             "epoch seconds" in text)
        case("N89: the skill names | as the canonical intra-field separator and forbids rewriting history",
             "canonical intra-field separator" in text and "never rewrites pushed history" in text)
        case("N89: the skill pins the rule_ref section form and keeps reason codes bare",
             "§2.1 R#" in text and "never fabricated for a code" in text)
        case("N89: the skill states the ownership split and the visible-conflict rule, not silent picking",
             "the shard wins the venue facts, the report wins the derived numbers" in text
             and "DERIVED RECOMPUTE REQUIRED" in text)


def test_ts_canonical():
    """`ts` is a key column, so its written form is not cosmetic (measured 2026-11-19: 85 `Z` rows and 6
    `+00:00` rows in the live log)."""
    case("N89: a +00:00 ts normalises to the canonical Z form",
         led.normalise_ts("2026-11-19T17:05:21+00:00") == "2026-11-19T17:05:21Z")
    case("N89: a non-UTC offset resolves to the same instant, it is not re-stated as a different wall time",
         led.normalise_ts("2026-11-20T01:05:21+08:00") == "2026-11-19T17:05:21Z")
    case("N89: an already-canonical ts is byte-identical (idempotent)",
         led.normalise_ts(led.normalise_ts("2026-11-19T17:05:21Z")) == "2026-11-19T17:05:21Z")
    refuses("N89: a ts with no zone is refused, because its instant is not knowable",
            lambda: led.normalise_ts("2026-11-19 17:05:21"))
    refuses("N89: free text in ts is refused, not coerced", lambda: led.normalise_ts("yesterday pm"))
    row_z = {"ts": "2026-11-19T17:05:21Z", "ticker": "nvda", "setup_class": "UR1", "book": "loose"}
    row_off = dict(row_z, ts="2026-11-19T17:05:21+00:00")
    case("N89: the two forms of one instant share ONE row key, so a fold cannot append a duplicate",
         led.row_key(row_z) == led.row_key(row_off), str((led.row_key(row_z), led.row_key(row_off))))
    case("N89: normalise_row canonicalises ts as well as signal_bar",
         led.normalise_row(row_off)["ts"] == "2026-11-19T17:05:21Z")
    case("N89: an unparseable ts keeps its written form in the key rather than raising there",
         led.row_key(dict(row_z, ts="not a time")) == ("not a time", "nvda", "UR1", "loose"))
    real = led._read_csv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                      "cloud", "state", "logs", "DECISION_LOG.csv"))
    keys = [led.row_key(row) for row in real]
    case("N89: on the real log, canonicalising ts introduces no duplicate key (%d rows)" % len(real),
         len(set(keys)) == len(set(tuple(r[c] for c in led.ROW_KEY) for r in real))
         and len(set(keys)) >= 1)
    case("N89: every real log row has a ts that normalises, or is a known legacy offset-less row the fold keys as UTC",
         all(_ts_ok(r) or _legacy_no_offset(r) for r in real))


def _legacy_no_offset(row):
    try:
        led.normalise_row(row)
    except led.LedgerError as error:
        return error.code == 'ts_no_offset'
    return False


def _ts_ok(row):
    try:
        led.normalise_ts(row.get("ts"))
        return True
    except led.LedgerError:
        return False


def test_cli_robustness():
    """`--fold` is what the report agent runs, so a weird file in the tree must degrade, not crash.

    Measured 2026-11-19: one non-UTF-8 `.csv` under a runs directory raised `UnicodeDecodeError` out of
    `is_ledger_shard`, so the whole fold died and the report saw a traceback instead of a ledger. A
    discovered file is now skipped-and-listed; a file named on the command line is refused-and-named.
    """
    import subprocess
    tree = tempfile.mkdtemp(prefix="pam-cli-")
    binary = os.path.join(tree, "1450_shard.csv")
    with open(binary, "wb") as fh:
        fh.write(b"\x00\x86\x00\x01\x02\x03")
    text = os.path.join(tree, "1450_scan_slice.csv")
    with open(text, "w") as fh:
        fh.write("captured_at,acc_id,total_asset,cash\n2026-11-19T14:50:00Z,1,2,3\n")
    log = os.path.join(tree, "log.csv")
    with open(log, "w") as fh:
        fh.write(",".join(led.COLUMNS) + "\n")

    def run(argv):
        proc = subprocess.run([sys.executable, "-B", os.path.join(HERE, "pam_ledger.py")] + argv,
                              capture_output=True, text=True, timeout=120)
        return proc.returncode, proc.stdout + proc.stderr

    rc, out = run(["--fold", "--log", log, "--shard-dir", tree])
    case("--shard-dir over a tree holding a non-UTF-8 csv exits 0 instead of raising", rc == 0,
         "rc=%d %s" % (rc, out[-260:]))
    case("--shard-dir lists the files it did not fold, so a skip is visible",
         "skipped, not decision-log shards (2)" in out, out[:300])
    rc, out = run(["--fold", "--log", log, "--shard", binary])
    case("a non-UTF-8 shard named on the command line is refused by name and code",
         rc == 0 and "REFUSED" in out and "shard_undecodable" in out, "rc=%d %s" % (rc, out[:300]))
    rc, out = run(["--fold", "--log", log, "--shard", text])
    case("a broker snapshot named on the command line is refused, not silently skipped",
         rc == 0 and "REFUSED" in out and "shard_header_mismatch" in out, "rc=%d %s" % (rc, out[:300]))
    rc, out = run(["--fold", "--log", log, "--shard", os.path.join(tree, "absent.csv")])
    case("a named shard that does not exist is reported, not tracebacked",
         rc == 0 and "REFUSED" in out and "absent.csv" in out, "rc=%d %s" % (rc, out[:240]))
    shutil.rmtree(tree, ignore_errors=True)


def test_prompt_contract():
    """The three roles that write the log have to say so the same way the scripts enforce it, or the prompt
    is a second, contradicting copy of the contract. Checked against the built bodies, not the .json files,
    so a forgotten regeneration cannot pass."""
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "cloud", "templates"))
    import build_templates as bt

    def built(name):
        return " ".join(bt.body(name, bt.ROLES[name])["system"].replace("`", "").split()).lower()

    roles = list(bt.ROLES)
    report, executor = built("pam-4-report"), built("pam-3-executor")

    for needle in ("scripts/pam_ledger.py --fold", "--log cloud/state/logs/decision_log.csv",
                   "--shard-dir cloud/state/runs/", "the fold is a script, not a judgement",
                   "only writer of decision_log.csv", "ledger conflict", "refused",
                   "derived recompute required", "never rewrite a pushed row",
                   "the executor shard owns signal_bar/prices/fills/exit_reason",
                   "you own rr/risk_intended/r_realized/pf_contrib"):
        case("N89: pam-4-report instructs the fold and the conflict rule (%s)" % needle[:48],
             needle in report)

    # A sole-writer claim in a role that is not the writer is how two writers appear.
    for name in roles:
        if name != "pam-4-report":
            case("N89: %s does not claim the log" % name, "only writer of decision_log.csv" not in built(name))

    for needle in ("exit_reason is one of target|stop|flush|eod|flatten",
                   "it records the mechanism that closed the trade, not the leg you filed",
                   "the level never traded: write flatten",
                   "stop is reserved for a close a monitor fired and names that fire's session id"):
        case("N91: executor prompt teaches the mechanism vocabulary (%s)" % needle[:46],
             needle in executor)
    case("N91: no executor instruction still asks for the retired stop_monitored label",
         "report exit_reason stop_monitored" not in executor)

    # N83's cheap fire: what it may skip, what it may never skip, and the count it cites.
    for needle in ("monitor=clean open=0 resting=0 baseline=frozen",
                   "stop at the transport's pushed answer",
                   "skip the second --fetch-only, the recheck of the snapshot you just published and the "
                   "per-fire shard push",
                   "write no shard file: the published observation is this fire's record",
                   "any of those six conditions failing",
                   "the observation itself is never skipped"):
        case("N83: monitor step 0 states the cheap path and its limit (%s)" % needle[:52],
             needle in executor)
    case("N83: step 0b still publishes the observation on its cheap path",
         "publish the observation" in executor and "record-risk on that one snapshot" in executor)
    case("N83: the stale five-condition count is gone from the MONITOR text",
         "all five of its conditions" not in executor and "step 0's five conditions" not in executor)

    # The heading's "the observation itself is never skipped" is no longer unqualified: 60fb2bf added a step 0a
    # early exit that persists nothing on a proven-flat book. Pinning the *guard* and the *named substitute
    # recorder* is what keeps that exemption from silently widening, so a future edit that drops either condition
    # fails here instead of quietly moving the kill-switch evidence somewhere nobody reads.
    for needle in ("early exit is only ever for a book you have just proven flat",
                   "the tick's gate and the eod report record the risk observations on a flat book"):
        case("N83: step 0a's exemption is bounded by its guard and its named recorder (%s)" % needle[:52],
             needle in executor)

    # The rule 4/15 exception is executor-only: rules 4 and 15 are a shared block, so a leak would rewrite
    # what scan, gate, health and lead believe about persistence.
    for name in roles:
        if name != "pam-3-executor":
            case("N83: %s keeps rules 4 and 15 unqualified" % name,
                 "flat monitor/reconcile fires are not exceptions, with one exception" not in built(name)
                 and "except monitor step 0's duplicate refetch" not in built(name))


def main():
    for fn in [test_enum, test_meta_flatten, test_monitor_fired_stop, test_target_and_forced_exits,
               test_row_check, test_signal_bar, test_separators_and_rule_ref, test_shard_shape,
               test_ownership_split, test_fold_conflict, test_fold_new_row,
               test_fold_reads_legacy_log_row_without_offset, test_watch_evidence_from_sibling_json,
               test_fold_refuses_stop_without_evidence, test_dashboard_key_agreement,
               test_reject_kinds, test_ts_canonical, test_cli_robustness, test_prompt_contract]:
        fn()
    bad = [r for r in _results if not r[1].startswith("PASS")]
    for name, status in _results:
        print("%-4s %s" % ("ok" if status == "PASS" else status[:4], name)
              + ("" if status == "PASS" else "\n       %s" % status[5:]))
    print("\n%d checks, %d failed" % (len(_results), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
