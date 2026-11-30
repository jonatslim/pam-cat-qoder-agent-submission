# M15 tick shard - 2026-11-27 1530A (lead A, block A of the frozen slice)

## Outcome
NO NEW ENTRY - entry window still closed (half-day 1245 cutoff, final contest session). CLOSED heartbeat row
written and pushed. No klines, no scan, no lp_verify, no gate, no executor, no report child, no reconcile.
Normal, complete tick - not a scan failure.

## Transport (rule 1)
- `sh /data/workspace/pam_state.sh --fetch-only` -> `FETCHED b52bcf281a337790c3dcbb489b3ed97c73cc79ec remote=b52bcf281a337790c3dcbb489b3ed97c73cc79ec mode=ff kept=0`
  (tip had moved past my 1515A push `3a460c42`; other leads pushed in between). files: closed_dates.csv
  event_blackout.csv fileprobe.csv pam_params.csv. pam_state.sh sha256 `161b56be...437c05`.

## Clock (rule 12, CONTEST_CONTROL_V2)
`python3 scripts/compliance.py --mode clock` from the fetched clone, no --now:
- `now_et 2026-11-27T15:30:15.632446-05:00`, `session_date_et 2026-11-27`
- `entries_allowed: false`, `reason: outside_entry_window`, `entries_stop_et 1245`, `close_out_et 1245`,
  `flatten_due: true`
- blackout `status open`, `entries_blocked false`, `events []`

## Tick label
One call `python3 scripts/wait_bar_close.py --half A` -> `WAIT 11.1 s for the 1530 bar + 30 s (now 15:30:18 ET)`
/ `LABEL 1530A`. Label taken from it; signal_bar epoch 1795811400 (2026-11-27T20:30:00Z), continuing the
1515=1795810500 / 1500=1795809600 series at 900 s steps.
Duplicate check: `cloud/state/runs/2026-11-27/` holds no `1530A-scan.json` (grep of the 15xx rows returned
only my 1515A pair and lead B's 1515B pair), so this bar was not already evaluated.

## Book read (flatness evidence, read-only, acc <ACCOUNT_ID> market 100)
- `sim_trade_position_list`: 7 rows, every one `qty 0`, `qty_avbl 0`, `mv 0`, `cost_price 0` (NEM, KO, JPM,
  STX, COST, NFLX, LIN) -> FLAT (residual zero-quantity rows only).
- `sim_trade_history_order_list` (time_begin 1795564800000000, time_end 1795813500000000, page_size 50):
  17 orders on page 1, `has_more: false` -> all pages read. 16 x `status 4` (filled), 1 x `status 5`
  (cancelled NEM 3315172); no NEW/PENDING/PARTIAL row -> no resting order. Identical set to the 1515A read:
  newest is still NFLX 3315533 "watch-NFLX flatten deadline ... x179" filled 1795801563000000 (13:26:03 ET).
  No other lead placed anything between the two ticks.
- Nothing placed, amended or cancelled by this tick; no order-family tool exists in this session and none
  was called.
- `flatten_due: true` is the calendar 1245 half-day cutoff, not a halt or drawdown trip: the read shows
  qty=0/mv=0 and the last legs closed at 13:26 ET, so there is no residual quantity to flatten.

## Chain relay (serial AB)
One call `python3 /data/workspace/pam_relay.py tick --half B --chain AB --tick-file /data/workspace/tick_prompt.txt`,
verbatim: `RELAY SENT <QCA_SESSION_ID> HTTP 200 age_m=14`. Run before the heartbeat/shard, not
retried; it only wakes lead B.

## Stage decisions
- pam-scan: not dispatched and not needed - clock closed, so no klines and no scan per procedure step 1.
- lp_verify / pam-gate: not dispatched (no candidate file exists).
- pam-3-executor: not dispatched (no gate PASS; entries forbidden).
- report: not dispatched, empty tick, heartbeat row folded by the next report stage (EOD `pam_ledger.py --fold`).
- reconcile: not dispatched - book flat on my own step-3 read, nothing placed this tick; the watch sessions
  own stops and their legs are all terminal.
- No rule-15 risk snapshot collected: that cycle binds gate, executor and report, and none ran.

## Params note (recorded, not acted on)
`diff cloud/state/inputs/pam_params.csv /data/workspace/pam_params.csv` still non-empty, unchanged from the
1515A tick: the clone (authority, rule 5) carries scan_slice_size 120, gate_max_candidates 5, lp_pool_size
12, pipeline_slots 5, slot_pct_nav 25, books_allowed strict, entry_order_type market and NO
`pipeline_leads` row; the mounted copy is ahead (480 / 2 / 20 / 2 / 6, plus `pipeline_leads,8`). Nothing
this tick depended on those rows and I overrode none of them.
