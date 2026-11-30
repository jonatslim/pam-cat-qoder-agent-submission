# M15 tick shard - 2026-11-27 1545A (lead A, block A of the frozen slice)

## Outcome
NO NEW ENTRY - entry window closed (half-day 1245 cutoff, final contest session 2026-11-27). CLOSED heartbeat
row written and pushed. No klines, no scan, no lp_verify, no gate, no executor, no report child, no reconcile.
Normal, complete tick - not a scan failure and not a halt.

## Transport (rule 1)
- `sh /data/workspace/pam_state.sh --fetch-only` -> `FETCHED 7e00f785062e41526627b3ea4a92537287c8c3fa remote=7e00f785062e41526627b3ea4a92537287c8c3fa mode=ff kept=0`
  (FETCHED SHA = remote SHA). files: closed_dates.csv event_blackout.csv fileprobe.csv pam_params.csv.
  pam_state.sh sha256 `161b56be5fee6fdf359d88fba99675380f970a43a26fc31a21893f93b4437c05`.

## Clock (rule 12, CONTEST_CONTROL_V2)
`python3 scripts/compliance.py --mode clock` from the fetched clone, no --now:
- `now_et 2026-11-27T15:45:17.485376-05:00`, `session_date_et 2026-11-27`
- `entries_allowed: false`, `reason: outside_entry_window`, `entries_stop_et 1245`, `close_out_et 1245`,
  `flatten_due: true`
- blackout `status open`, `entries_blocked false`, `events []`, `min_stars 3`, `window_minutes 15`
The block is the calendar half-day cutoff, not a blackout, not a closed date, not a drawdown trip.

## Tick label
One call `python3 scripts/wait_bar_close.py --half A` -> `WAIT 10.0 s for the 1545 bar + 30 s (now 15:45:20 ET)`
/ `LABEL 1545A`. Label taken from it, not hand-derived. signal_bar epoch 1795812300 (2026-11-27T20:45:00Z),
continuing the 1515=1795810500 / 1530=1795811400 series at 900 s steps.
Duplicate check before writing: `cloud/state/runs/2026-11-27/` held no `1545A-scan.json` and no `1545A_*`
(only my 1530A pair at the top of the 15xx range), so this bar had not been evaluated.

## Book read (flatness evidence, read-only, acc <ACCOUNT_ID> market 100, bare tool names worked this fire)
- `sim_trade_position_list`: 7 rows, every one `qty 0`, `qty_avbl 0`, `mv 0`, `cost_price 0`,
  `buy_avg_price 0` (NEM, KO, JPM, STX, COST, NFLX, LIN) -> FLAT (residual zero-quantity rows only).
- `sim_trade_history_order_list` (time_begin 1795725940000000, time_end 1795812400000000, page_size 50):
  14 orders on page 1, `pagination.has_more: false` -> every page read. 13 x `status 4` (filled),
  1 x `status 5` (cancelled NEM 3315172); no NEW / PENDING / PENDING_TRIGGER / PARTIAL_FILLED row -> no
  resting order. Newest is still NFLX 3315533 "watch-NFLX flatten deadline monitored market close x179",
  update_time 1795801563000000 (13:26:03 ET) - identical to the 1530A read, so no lead placed anything
  between the two ticks.
- Nothing placed, amended or cancelled by this tick; this session holds no order-family tool and none was called.
- `flatten_due: true` is the calendar 1245 half-day cutoff: the read shows qty=0/mv=0 with the last legs closed
  at 13:26 ET, so there is no residual quantity to flatten and no safe-reduction duty outstanding.

## Chain relay (serial AB)
One call `python3 /data/workspace/pam_relay.py tick --half B --chain AB --tick-file /data/workspace/tick_prompt.txt`,
run immediately after the scan-equivalent point and before the heartbeat/shard, not retried. Verbatim output:
`RELAY PREWARMED <QCA_SESSION_ID> HTTP 200 age_m=29; replacement <QCA_SESSION_ID> setup message HTTP 200`
(the sibling was already warmed from the 1530A wake; the relay handed a replacement session). It only wakes lead B.

## Stage decisions
- pam-scan: not dispatched and not needed - clock closed, so no klines and no scan per procedure step 1.
- lp_verify / pam-gate: not dispatched (no candidate file; entries forbidden).
- pam-3-executor: not dispatched (no gate PASS).
- report: not dispatched, empty tick, heartbeat row folded by the next report stage (EOD `pam_ledger.py --fold`).
- reconcile: not dispatched - book flat on my own read above, nothing placed this tick; the pam-watch sessions
  own stops and every leg is terminal.
- No rule-15 risk snapshot collected this tick: that cycle binds gate, executor and report, and none of them ran.

## Params note (recorded, not acted on)
`diff cloud/state/inputs/pam_params.csv /data/workspace/pam_params.csv` still non-empty, unchanged from the
1530A tick: the clone (authority, rule 5) carries scan_slice_size 120, gate_max_candidates 5, lp_pool_size 12,
pipeline_slots 5, slot_pct_nav 25, books_allowed strict, entry_order_type market and NO `pipeline_leads` row;
the mounted copy is ahead (480 / 2 / 20 / 2 / 6, plus `pipeline_leads,8`). With no `pipeline_leads` row the
slice cuts 2 ways, so `scan_slice.py --half A --print-names` returns 60 names (ranks 1-60 of the frozen
120-name slice) - re-verified this fire, not reused from a prior tick. Nothing this tick depended on those
rows and I overrode none of them.
