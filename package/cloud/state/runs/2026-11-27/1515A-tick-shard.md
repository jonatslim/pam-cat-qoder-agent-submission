# M15 tick shard - 2026-11-27 1515A (lead A, block A of the frozen slice)

## Outcome
NO NEW ENTRY - entry window closed. Heartbeat row written and pushed; no klines, no scan, no lp_verify,
no gate, no executor, no report child, no reconcile. This is a normal, complete tick, not a failed scan.

## Transport (rule 1)
- `sh /data/workspace/pam_state.sh --fetch-only` -> `FETCHED 65374adc5ce29e4e672063587a6fe0394464e35a remote=65374adc5ce29e4e672063587a6fe0394464e35a mode=ff kept=0`
  STATUS `FETCHED 65374adc... kept=0` - fetched SHA equals remote SHA. files: closed_dates.csv event_blackout.csv fileprobe.csv pam_params.csv
- pam_state.sh sha256 `161b56be5fee6fdf359d88fba99675380f970a43a26fc31a21893f93b4437c05`

## Clock (rule 12, CONTEST_CONTROL_V2)
`python3 scripts/compliance.py --mode clock` (run from the fetched clone, no --now):
- `now_et 2026-11-27T15:15:21.996649-05:00`, `session_date_et 2026-11-27`
- `entries_allowed: false`, `reason: outside_entry_window`, `entries_stop_et: 1245`, `close_out_et: 1245`,
  `flatten_due: true`
- blackout `status: open`, `entries_blocked: false`, `events: []`, min_stars 3, window 15 min
- 2026-11-27 is `contest_last_session` and a half day (params: `market_closes_early_et 1300`, and the
  staged `hold_overnight=1` switch explicitly does NOT apply to special sessions).
Procedure step 1 therefore closes the tick: heartbeat with `--entry-window CLOSED`, no scan.

## Tick label
One call `cd /data/clone && python3 scripts/wait_bar_close.py --half A` ->
`NOWAIT the latest bar closed more than 30 s ago` / `LABEL 1515A`. Label and `signal_bar` epoch taken from
that output (1515 -> 1795810500 = 2026-11-27T20:15:00Z), matching the 1500A row (1795809600).

## Book read (flatness evidence, read-only, acc <ACCOUNT_ID> market 100)
- `sim_trade_position_list`: 7 rows, every one `qty 0`, `qty_avbl 0`, `mv 0`, `cost_price 0` (KO, JPM, STX,
  COST, NFLX, LIN, NEM). Zero-quantity residual rows only -> FLAT.
- `sim_trade_history_order_list` (time_begin 1795564800000000, time_end 1795812000000000, page_size 50):
  17 orders on page 1, `has_more: false` -> every page read. All `status 4` (filled) or `status 5`
  (cancelled); no PENDING/NEW/PARTIAL row -> no resting order. Latest activity: NFLX order 3315533
  "PAM watch-NFLX flatten deadline monitored market close x179" filled 1795801563000000
  (2026-11-27 18:26:03Z = 13:26:03 ET); before that COST 3315412 stop close filled 13:10 ET, LIN 3315369
  12:56 ET, NEM 3315365 12:54 ET.
- Nothing placed, amended or cancelled by this tick; no order-family tool was called at all.
- `flatten_due: true` is the calendar 1245 half-day cutoff, not a halt: the read already shows qty=0/mv=0
  and the last trade legs closed at 13:26 ET via the watch sessions, so there is no residual to flatten and
  no reconciliation trigger.

## Chain relay (serial AB)
One call `python3 /data/workspace/pam_relay.py tick --half B --chain AB --tick-file /data/workspace/tick_prompt.txt`,
verbatim output: `RELAY PREWARMED <QCA_SESSION_ID> HTTP 200 age_m=30; replacement <QCA_SESSION_ID> setup message HTTP 200`.
Not retried. It only wakes lead B.

## Stage decisions
- pam-scan: not dispatched (clock closed - no klines, no scan per the procedure; this is not a scan failure).
- lp_verify / pam-gate: not dispatched (no candidate file exists to gate).
- pam-3-executor: not dispatched (no gate PASS; entries forbidden this tick).
- report: not dispatched, empty tick, heartbeat row folded by the next report stage (EOD `pam_ledger.py --fold`).
- reconcile: not dispatched, book flat and verified by my own step-3 read, nothing placed this tick;
  the watch sessions own any stops (all legs already terminal).

## Params note (recorded, not acted on)
`diff cloud/state/inputs/pam_params.csv /data/workspace/pam_params.csv` is non-empty - the MOUNTED copy is
AHEAD of the committed clone copy: scan_slice_size 120 -> 480, gate_max_candidates 5 -> 2, lp_pool_size
12 -> 20, pipeline_slots 5 -> 2, slot_pct_nav 25 -> 6, and a new row `pipeline_leads,8` (8 parallel leads
A-H). All scripts ran against the clone copy (rule 5), which is what the fetched tip carries. No parameter
was overridden by me. Nothing this tick depended on those rows; the slice on disk for 2026-11-27 is still
the 120-name freeze, so the 480-size / 8-lead cut would only take effect at the next freeze (a new session).

## Evidence
- `cloud/state/runs/2026-11-27/1515A_heartbeat.csv` (this tick's row; ts = evaluation time, book column
  left `loose` by the script template with no setup_class, size blank, gate_results all n-e plus
  `entry_window CLOSED`).
- No risk snapshot collected this tick: rule 15's collect/publish/refetch/check cycle binds gate, executor
  and report, and none ran.
