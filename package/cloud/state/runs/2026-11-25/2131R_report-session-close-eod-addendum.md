# pam-4-report — EOD DAILY EVAL addendum, session 2026-11-25 (N127)

Best-effort step, run AFTER the main close was pushed and verified
(`df57d627d8ad621654e48b226f4c90b90c3f7813`, see
`2131R_report-session-close.md`). No script source was read. No order tool was
called; nothing here trades. Written as a separate shard because the main report
was already pushed and pushed rows/files are not rewritten.

## Steps, as executed

1. `python3 scripts/eod_daily_eval.py symbols --date 2026-11-25 --log
   /data/out/cloud/state/logs/DECISION_LOG.csv --out /data/out/symbols.txt`
   -> `SYMBOLS_EXIT=0`, 19 candidate symbols:
   `US.TTWO US.NVDA US.MU US.AMD US.MSFT US.TSLA US.GOOGL US.AVGO US.AMZN
   US.SNDK US.INTC US.META US.GOOG US.NFLX US.KO US.APP US.CVX US.CEG US.GE`
2. One assistant turn, 19 `quote_cur_kline` calls (ktype 7, num 370, autype 1,
   extended_time 0). Every response returned `ret_code:0` and was persisted by
   the harness to `/tmp/tool-outputs/mcp_*.txt`; none transcribed, catted or
   summarised here. `eod_status.json` confirms `bars.collected=19, missing=[]`.
3. `python3 scripts/eod_daily_eval.py run --date 2026-11-25 --log
   /data/out/cloud/state/logs/DECISION_LOG.csv --stage /data/out` -> printed line
   verbatim:

   ```
   eod daily eval 2026-11-25: report WRITTEN | steps shadow_replay=0, book_compare=0, d4_check=0, daily_report=0
   RUN_EXIT=0
   ```

4. `sh /data/workspace/pam_state.sh 2026-11-25 eod-daily "daily eval"
   _temp/daily/2026-11-25 cloud/state/risk/d4_status.json` ->

   ```
   PUSHED a603f0189665bb97c92fb74a00c8e1c29053cc15 a603f01 run 2026-11-25 eod-daily (pam-unknown): daily eval
   STATUS PUSHED a603f0189665bb97c92fb74a00c8e1c29053cc15
   ```

   Verified by `--fetch-only`: `FETCHED a603f0189665bb97c92fb74a00c8e1c29053cc15
   remote=a603f0189665bb97c92fb74a00c8e1c29053cc15` — FETCHED SHA = remote SHA,
   and the fetched clone holds `_temp/daily/2026-11-25/{report.md,book_compare.json,
   shadow_table.md,results.csv,aggregate.json,summary.json,eod_status.json,bars/}`
   plus `cloud/state/risk/d4_status.json`. Log on remote unchanged at 322 physical
   lines / 319 logical rows; the main close commit `df57d62` is the parent.

## Headline lines from `_temp/daily/2026-11-25/report.md` — quoted as printed

Live book, strict vs loose:

| metric | strict | loose |
|---|---|---|
| rows logged | 56 | 263 |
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

> loose minus strict (the three numbers that decide if the LP filter earns its keep)
> - win rate +63.2 pp, avg R +0.567, PF -0.68; strict conclusive: False, loose conclusive: False

Both books are below `dashboard.INCONCLUSIVE_N = 30` closed trades, so both are
INCONCLUSIVE — the report states it as:

> not enough data on strict results: 19 closed trades (below the repo's own 30 display threshold) — win rate 36.8% and avg R -0.222 are not a verdict
> not enough data on loose results: 2 closed trades (below the repo's own 30 display threshold) — win rate 100.0% and avg R 0.345 are not a verdict
> loose PF is not printable yet: it needs at least one closed loss and one closed winner (currently gross profit $65.36 vs gross loss $0.00)

Shadow variants (18 unique candidates, 1 duplicate dropped, 18/18 with bars):

| variant | cand | fills | tgt/stop/flat | no-fill | unres | fill % | win % | avg R | PF | net (booked) | net (combined) | RR@work | open-thru |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| LT0 | 18 | 18 | 3/15/0 | 0 | 0 | 100.0 | 16.7 | -0.534 | 0.38 | 0.0 | -936.71 | 2.427 | 0 |
| MT0 | 18 | 18 | 4/14/0 | 0 | 0 | 100.0 | 22.2 | -1.079 | 0.23 | 0.0 | -1900.63 | 0.996 | 0 |
| BT0 | 18 | 14 | 4/10/0 | 4 | 0 | 77.8 | 28.6 | -1.167 | 0.19 | 0.0 | -1595.98 | 0.714 | 0 |
| LT1 | 18 | 18 | 4/14/0 | 0 | 0 | 100.0 | 22.2 | -0.354 | 0.56 | 0.0 | -614.65 | 2.0 | 0 |
| MT1 | 18 | 18 | 1/17/0 | 0 | 0 | 100.0 | 5.6 | -1.544 | 0.08 | 0.0 | -2733.49 | 2.0 | 0 |
| BT1 | 18 | 14 | 1/13/0 | 4 | 0 | 77.8 | 7.1 | -1.592 | 0.15 | 0.0 | -2187.74 | 2.0 | 0 |

(The live-equivalent row is `net n/a on n/a rows, win rate n/a%, avg R n/a, PF n/a`
— quoted as written; era split 0 limit-era / 108 market-era candidates, boundary
`2026-11-19T19:43:25Z`.)

RR as logged vs RR at the worked price, over the 18 candidates:

> mean 2.42 -> 2.43 (gap 0.01) over 18 candidates; 1 understated, 1 overstated. Both signs appear, which is why this is a log-field proposal (`rr_at_entry`) and not a constant to subtract.

D4 per-family kill switch (`cloud/state/risk/d4_status.json`), all WATCH, none retired:

| family | setups | samples n/floor | PF | status | closed | open fills | rejects | net PF contrib | avg R | as of |
|---|---|---|---|---|---|---|---|---|---|---|
| FS-continuation | FS-continuation | 1/50 | n/a | WATCH | 1 | 1 | 12 | $52.14 | 0.524 | 2026-11-18T19:37:38+00:00 |
| FS-reversal | FS-reversal | 14/50 | 0.98 | WATCH | 14 | 8 | 21 | -$6.10 | -0.261 | 2026-11-24T20:31:17+00:00 |
| FS-sideways | FS-sideways | 1/50 | n/a | WATCH | 1 | 1 | 0 | $6.75 | 0.028 | 2026-11-23T18:15:06+00:00 |
| UR1/DR1 | DR+DR1+UR+UR1 | 3/50 | 3.15 | WATCH | 3 | 0 | 75 | $82.11 | 0.216 | 2026-11-23T15:54:10+00:00 |

> inconclusive and therefore NOT a pass: UR1/DR1, FS-reversal, FS-continuation, FS-sideways
> not enough data for D4 on FS-reversal: n=14 of 50 realized samples — PF 0.98 is watching, not a pass and not a retirement

`d4_check` also reported: `setup_class values outside the family map: CAT-catalyst, correction`,
and the compliance hook is `armed, nothing to refuse — entry-only, fails open on a missing or
unreadable file (and says so in the reject list)`, with the note that no published snapshot
carries `candidate.setup_class` yet, so the hook reports `unattributed` rather than refusing.

Running totals: `1 day(s), 21 closed trades, gross profit $465.88 vs gross loss $590.70, PF n/a; shadow net -$936.71`.
Absences: `none: all three engines published for this day`.

## Bookkeeper notes / discrepancies cited (not repaired)

- The daily-eval `book_compare.json` for today agrees with the close-report book
  comparison (strict closed=19 PF 0.68/0.678 rounding, loose closed=2 PF n/a), so
  the two computations did not diverge.
- Log structure: 322 physical lines = 1 header + 319 logical rows + 2 continuation
  lines produced by an embedded newline inside the quoted `reason_if_rejected`
  field of two rows — row 190 (`2026-11-24T18:33:59Z`, TTWO, pre-existing) and row
  317 (`2026-11-25T15:29:55`, GE — my own `REFUSED-ROW REPAIR` re-emission, which
  carried the newline through verbatim because the repair rule is "all other
  fields verbatim"). Both parse as valid 23-column rows under RFC-4180 csv; a
  naive line-splitting consumer sees them as mangled. Not rewritten (no pushed row
  may be rewritten, and a corrective row would double-count a reject). Flagged for
  W-ledger.
- One pre-existing ragged row remains at logical row 248
  (`2026-11-25T15:09:50Z`, 22 fields) — cited in the main close report, untouched.
- No trade, no order, no schedule change, no reset of any feature; the
  portfolio/daily halt state from the main close is unchanged
  (`observation_persisted=true`, both halts clear, no authority exercised).
