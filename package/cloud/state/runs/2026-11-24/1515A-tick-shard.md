# Tick shard 1515A — half A — 2026-11-24

## Transport
- `pam_state.sh --fetch-only` at tick start: `FETCHED 520823a7c8bf9f42fe19063df2a67b0b3981d283 remote=520823a7… mode=deepened`.
- Risk observation publish: `PUSHED 842efbe00660993aa75c5b09b2a7a22c0b7ff5e7`; refetch `FETCHED 842efbe… remote=842efbe…` (SHA = remote).

## Clock / label
- `compliance.py --mode clock`: status open, `entries_blocked=false`, blackout events none, `close_out_et=1545`, window_minutes 15.
- Label taken from `wait_bar_close.py --half A` → `LABEL 1515` (bar that ended 15:15 ET, signal_bar_time_key_ms 1795551300000 = 2026-11-24 15:15:00 ET). `1515A-scan.json` did not pre-exist, so the bar was not already evaluated.

## Slice
- Frozen slice `cloud/state/runs/2026-11-24/scan_slice_2026-11-24.csv`, 120 rows; `scan_slice.py --half A --print-names` under HEAD 520823a7 returns **60 names** (ranks 1–60). No `pipeline_leads` row in params, so `half_of(..., leads=int(params.get("pipeline_leads") or 2))` = 2 leads.

## Scan — one EXIT-3 repair (data failure, not a tape)
- First `scan_slice.py --tick 1515A-scan --half A` returned exit 3 with `scanned=20 missing=40`: the name block had been read at setup HEAD `15c7781` (20-name view), so 40 of the 60 A-block names had no M15 payload. Per the rule that a short scan is never a clean tape, the 40 missing `quote_cur_kline` (ktype 7, num 370, autype 1) calls were pulled and the SAME command rerun with `--payload/--snapshot-payload '/tmp/tool-outputs/mcp_*.txt'`.
- Shared-login quote throttle `ret_code -11` hit whole rounds (lead B woke from the relay and pulled concurrently); repaired with a 35–40 s backoff in 5-name rounds.
- Final clean scan: `screened 60 / not screened 418 of 478 orderable names`, `signal_bar=1795551300000 scanned=60 missing=0 signals=5 rejected_names=55`; reject tally `no_setup_pattern_completed=50`, `current_bar_is_not_an_EXE_sign=5`.
- Scan note carried verbatim: `no usable kline_list in mcp_f55cbb3f5747342f222bab7e.txt` (that payload is the quote_market_snapshot answer fed to the kline glob — harmless).

## Candidates (scan order) and lp_verify
| symbol | setup | entry | stop | target | qty | risk | prelim book |
|---|---|---|---|---|---|---|---|
| US.NVDA | FS-reversal long | 152.475 | 151.96 | 153.9804 | 163 | 84.76 | loose |
| US.QCOM | FS-continuation long | 165.2675 | 164.38 | 167.87 | 109 | 97.01 | loose |
| US.KO | FS-continuation long | 97.6825 | 97.625 | 97.795 | 255 | 16.58 | loose |
| US.STX | FS-reversal long | 484.545 | 482.99 | 489.01 | 51 | 79.56 | loose |
| US.BRK.B | FS-continuation long | 576.33 | 575.71 | 577.6502 | 43 | 26.66 | loose |

- HTF evidence: `quote_cur_kline` daily (ktype 2, num 250, autype 1) + H1 (ktype 9, num 370, autype 1) for all five names, no start/end; pulled in two batches, second batch after a 45 s `-11` backoff.
- `lp_verify.py` → **0 strict / 5 loose of 5**; reason for every name: `no live unbreached low swing of daily/H1 intersects the signal bar or sits within 1 x ATR20 of it`. With `books_allowed=strict` the strict-only pool is empty, so **nothing was handed to the gate** and the 5 names are recorded here as loose / `lp_verified=false` rather than silently dropped.
- Note: the first lp run had been computed from the earlier short-scan candidates file (1 candidate, WDC); it is superseded by this run on the clean 60-name file.

## Gate
- Not run: `gate_batch.py --phase plan` with 0 strict candidates prints 0 broker calls, so `--phase decide` was skipped per the empty-plan rule (no `/tmp/gate` payload reused, no fabricated decide).

## Book (lead A's own read, acc_id <ACCOUNT_ID> market 100)
- `sim_trade_position_list`: US.NVDA long 11 @164.715, US.CRWD short 9 @205.54, US.TSLA long 7 @388.46 (plus a zero-qty TTWO row).
- `sim_trade_history_order_list`: 2 pages (50 + 29 orders), every status terminal (4/5) → **0 resting orders**.
- `sim_trade_cash_info`: total_asset 99567.883, balance 94074.079, mv 2460.30, max_power_long 192504.398.
- Book is NOT flat, so the empty-tick short path boilerplate was overwritten: the heartbeat row states the actual evidence (5 signals / 0 strict, open positions) instead of its template "scan signals 0 … flat book".

## Risk routine
- `compliance.py --mode book --snapshot …/1515A-book-snapshot.json --record-risk /data/out/cloud/state/risk` → `pass=false`, `reject_reasons=["risk_observation_not_persisted"]`, `risk_record_path=risk-d7473a81f738b59ff1a9498cd89c01ecce7a7748d3b9b0f4b9f2946d1dfee996.json`, `snapshot_sha256=97c8ff30…`, `captured_at 2026-11-24T20:28:02Z`, `valid_until 2026-11-24T20:36:02Z`, nav 99567.883, opening_nav 99562.854, `daily_halt_latched=false`, `baseline_eligible=false`.
- Published the record + that exact snapshot (`PUSHED 842efbe`), refetched (`FETCHED 842efbe`, SHA = remote), reran the SAME snapshot from the clone journal → `pass=true`, `reject_reasons=[]`, `observation_persisted=true`, `daily_halted=false`, `portfolio_halted=false`.

## Parameters disagreement recorded (not resolved silently)
- `pam_params.csv` says `pipeline_slots=5` × `slot_pct_nav=25` and its text says "two leads (halves A and B)"; the TICK message describes up to 8 leads with 2 slots of 6.25 %. Scripts' numbers win; with no `pipeline_leads` row the slice cut ran at 2 leads (A = ranks 1–60). Flagged for pam-4-report / Florence.
- `lp_pool_size=12` (lowered 20→12 today), `gate_max_candidates=5`, `books_allowed=strict`, `hold_overnight=1` (no flatten due; `close_out_et=1545` is the clock's own field, entries allowed to 15:30).

## Relay (serial chain AB)
- Fired exactly once, immediately after lp_verify returned, never retried:
  `RELAY SKIPPED_BUSY <QCA_SESSION_ID> status=running age_m=38`
- Consequence: half B did not receive this tick from the relay; recorded per the known SKIPPED_BUSY behaviour, no retry.

## Dispositions
- report: not dispatched (no halt, no flatten flag, no unconfirmed readback, no persistence failure; 0 strict candidates meant nothing to gate or execute). The scan/candidates/lp/heartbeat/tick shards pushed here are the evidence; the next report stage and the EOD report fold them into DECISION_LOG.csv with `pam_ledger.py --fold`.
- reconcile: not dispatched — nothing was placed or amended this tick, and the open positions already have their own `pam-watch` sessions owning the stops.
- executor: not dispatched (no candidate ready).
