# EOD DAILY EVAL addendum — ET 2026-11-26 (pam-4-report, 1631R-eod)

Best-effort N127 step, run **after** the session close was pushed (`PUSHED d1ab742b7c93b5750e63b2fdabe6d67e45b40751`).
It changes none of the close duties. Every quoted line below is copied verbatim from
`_temp/daily/2026-11-26/report.md` and was checked to appear in that file character-for-character.

## How the eval ran

1. `python3 scripts/eod_daily_eval.py symbols --date 2026-11-26 --log <folded log> --out /data/out/symbols.txt`
   -> exit 0, **0 symbols printed** (`symbols.txt` is empty, `eod_status.json` records `"symbols": 0`,
   `"bars": {"collected": 0, "missing": []}`). Per the template this means **no kline turn**: no
   `quote_cur_kline` call was made and nothing was transcribed.
2. `python3 scripts/eod_daily_eval.py run --date 2026-11-26 --log <same log> --stage /data/out`
   -> `eod daily eval 2026-11-26: report WRITTEN | steps shadow_replay=1, book_compare=0, d4_check=0, daily_report=0`
   (`shadow_replay` rc=1 with the engine's own reason: `none of the 0 candidates has bars under
   /data/out/_temp/daily/2026-11-26/bars - fetch them first`; the other three engines exited 0).
3. `sh /data/workspace/pam_state.sh 2026-11-26 eod-daily "daily eval" _temp/daily/2026-11-26 cloud/state/risk/d4_status.json`
   -> `PUSHED 614ba125dc33b90783248c75a4aeb8304eaf1f1f`.

A closed market (Thanksgiving, no US session) is exactly the case with nothing to replay: 0 candidate
symbols, 0 bars, no shadow variants. That is reported as an absence, not as a result.

## Live book: strict vs loose (as printed)

| metric | strict | loose |
|---|---|---|
| rows logged | 57 | 316 |
| closed trades | 19 | 2 |
| wins | 7 | 2 |
| win rate | 36.8% | 100.0% |
| avg R | -0.222 | 0.345 |
| profit factor | 0.68 | n/a |
| net PF contrib | -$190.18 | $65.36 |
| gross profit | $400.52 | $65.36 |
| gross loss | $590.70 | $0.00 |
| rejects | 24 | 92 |
| rejects w/ unknown code | 8 | 20 |
| PF printable? | no | no |

- strict rejects by reason: event_blackout x9, entry_drift_beyond_collar x4, incomplete_or_invalid_evidence x3, broker_untradeable x2, not_an_eligible_stock x2, risk-observation-not-persisted-remote x2, risk_observation_not_persisted x2, stop_on_wrong_side_of_entry x2
- loose rejects by reason: strict_equity_allowlist_required x48, outside_shortlist_cut x25, stale_or_breached_signal x13, gate_attempt_budget_exhausted x7, evidence-validity-window x4, degraded_bullet x3, broker_cash_buffer x1, duplicate_exposure x1

- strict rejects by reason: event_blackout x9, entry_drift_beyond_collar x4, incomplete_or_invalid_evidence x3, broker_untradeable x2, not_an_eligible_stock x2, risk-observation-not-persisted-remote x2, risk_observation_not_persisted x2, stop_on_wrong_side_of_entry x2
- loose rejects by reason: strict_equity_allowlist_required x48, outside_shortlist_cut x25, stale_or_breached_signal x13, gate_attempt_budget_exhausted x7, evidence-validity-window x4, degraded_bullet x3, broker_cash_buffer x1, duplicate_exposure x1

### loose minus strict (the three numbers that decide if the LP filter earns its keep)
- win rate +63.2 pp, avg R +0.567, PF -0.68; strict conclusive: False, loose conclusive: False

## Shadow variants

No shadow replay this day: the shadow replay did not run (no aggregate.json): it needs the day's M15 bars, which scripts/p178_daily_eval.sh --fetch pulls


## D4 per-family status (as printed)

## D4: per-family kill switch

| family | setups | samples n/floor | PF | status | closed | open fills | rejects | net PF contrib | avg R | as of |
|---|---|---|---|---|---|---|---|---|---|---|
| FS-continuation | FS-continuation | 1/50 | n/a | WATCH | 1 | 1 | 12 | $52.14 | 0.524 | 2026-11-18T19:37:38+00:00 |
| FS-reversal | FS-reversal | 14/50 | 0.98 | WATCH | 14 | 8 | 21 | -$6.10 | -0.261 | 2026-11-24T20:31:17+00:00 |
| FS-sideways | FS-sideways | 1/50 | n/a | WATCH | 1 | 1 | 0 | $6.75 | 0.028 | 2026-11-23T18:15:06+00:00 |
| UR1/DR1 | DR+DR1+UR+UR1 | 3/50 | 3.15 | WATCH | 3 | 0 | 75 | $82.11 | 0.216 | 2026-11-23T15:54:10+00:00 |

- rule: CONTEST_PLAN D4 + §2.6: PF < 1.0 at n >= 50 realized outcomes retires the family for the contest; below n = 50 the reading is inconclusive, never a pass
- sample: a row with exit_price and R_realized (dashboard.is_closed); an open fill is counted in filled_open and is not a sample
- floors: 50 realized samples per family to adjudicate, PF < 1.0 to retire. Below the floor a family is WATCH and inconclusive — inconclusive is not a pass.
- log rows read: 373 (21 realized outcomes, 205 rows without a setup_class)
- compliance hook: armed, nothing to refuse — entry-only, fails open on a missing or unreadable file (and says so in the reject list). Note that no published snapshot carries `candidate.setup_class` yet, so today the hook reports `unattributed` rather than refusing: passing that key is a one-key change in gate_batch.candidate_from_plan, which belongs to W-gate.


## Running totals (as printed)

## Running totals across days

1 day(s), 21 closed trades, gross profit $465.88 vs gross loss $590.70, PF n/a; shadow net $0.00. sum(gross profit)/sum(gross loss) over the days, not a mean of daily factors.

| date | closed | gross + | gross - | shadow net | absent books |
|---|---|---|---|---|---|
| 2026-11-26 | 21 | $465.88 | $590.70 | $0.00 | - |

| family | samples across days | latest PF | latest status |
|---|---|---|---|
| FS-continuation | 1/50 | n/a | WATCH |
| FS-reversal | 14/50 | n/a | WATCH |
| FS-sideways | 1/50 | n/a | WATCH |
| UR1/DR1 | 3/50 | n/a | WATCH |

The per-family n above is the CURRENT published reading (the log is cumulative), not a sum of daily deltas; the across-days n is shown only to make it visible when a day republishes fewer samples.


## What the eval itself says is undecidable (as printed)

- not enough data for D4 on FS-continuation: n=1 of 50 realized samples — PF n/a is watching, not a pass and not a retirement
- not enough data for D4 on FS-reversal: n=14 of 50 realized samples — PF 0.98 is watching, not a pass and not a retirement
- not enough data for D4 on FS-sideways: n=1 of 50 realized samples — PF n/a is watching, not a pass and not a retirement
- not enough data for D4 on UR1/DR1: n=3 of 50 realized samples — PF 3.15 is watching, not a pass and not a retirement
- not enough data on loose results: 2 closed trades (below the repo's own 30 display threshold) — win rate 100.0% and avg R 0.345 are not a verdict
- loose PF is not printable yet: it needs at least one closed loss and one closed winner (currently gross profit $65.36 vs gross loss $0.00)
- not enough data on strict results: 19 closed trades (below the repo's own 30 display threshold) — win rate 36.8% and avg R -0.222 are not a verdict
- strict PF is not printable yet: it needs at least one closed loss and one closed winner (currently gross profit $400.52 vs gross loss $590.70)
- strict-vs-loose this day: win rate +63.2 pp, avg R +0.567, PF -0.68 (loose minus strict, on closed trades only) — decide from the running totals, not one day
- D4: nothing retired, all families below or at the floor with PF>=1.0. The switch is live in code (compliance --mode entry); a family is only retired at n>=50 with PF<1.0 and stays retired for the contest.
- shadow variants: not replayed this day — they test the ENTRY MECHANICS (limit vs market vs both sides, logged vs 2R target) that the book cannot answer; they are not a P&L claim about the live account.

## Reading

- The daily report's own headline is **inconclusive on every axis**, and it is quoted as written: both books
  are under the repo's 30-trade display threshold (strict 19 closed, loose 2), all four D4 families are WATCH
  at n = 1, 14, 1 and 3 of a required 50, and no shadow variant ran. **No verdict is being manufactured from
  this** — in particular the loose win rate of 100.0 % and the UR1/DR1 PF 3.15 are sub-floor samples.
- The strict-vs-loose deltas from the close report reproduce exactly here (win rate +63.2 pp, avg R +0.567,
  PF -0.68), so §12.1 stays unanswered: the LP filter's value is still unevidenced while `books_allowed=strict`
  keeps the loose arm out of trading.
- New item this eval surfaced, and it belongs to other roles rather than to me: the D4 compliance hook
  reports `unattributed` because **no published snapshot carries `candidate.setup_class`** - the report
  attributes the one-key fix to `gate_batch.candidate_from_plan` (W-gate); and it flags
  `setup_class values outside the family map: CAT-catalyst, correction` (W-ledger vocabulary).
- The daily report also logs `205 rows without a setup_class` and counts **373 data rows** in the folded
  journal, which matches this close's 372 + the `session_close_report` row (the close report's own csv count
  of 374 includes the header row).
