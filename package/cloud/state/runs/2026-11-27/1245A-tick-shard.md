# 1245A tick shard — 2026-11-27 (lead A, half A)

## Clock / control (contests CONTEST_CONTROL_V2)
- `sh /data/workspace/pam_state.sh --fetch-only` -> FETCHED 254680698e5bf1b21e6d05923cdcf46813d4ea10 = remote, mode=ff kept=0.
- `python3 scripts/compliance.py --mode clock`: now_et=2026-11-27T12:45:17-05:00, session_date_et=2026-11-27,
  entries_allowed=false, reason=outside_entry_window, entries_stop_et=1245 (half day, market_closes_early_et=1300),
  flatten_due=true, blackout status=open (no >=3-star events). -> **CLOSED window: no klines, no scan, no gate, no entries.**
- Label from `wait_bar_close.py --half A`: `LABEL 1245A` (WAIT 12.2 s + 30 s).
- Bar 1245A not previously evaluated (no 1245A-scan.json in clone).

## Book at tick (step-3 read, acc_id <ACCOUNT_ID> market 100, sim_trade_* only)
- First read: NFLX short -159 live (mv -9643.35, entry 1000A), all other rows qty 0. **Not flat.**
- Live orders: exactly one — order 3315533, NFLX BUY 159 MARKET (status 2, order_trade_time_type 1),
  text "PAM watch-NFLX flatten deadline monitored market close x179 sess <QCA_SESSION_ID>",
  created ~12:40 ET by the **watch-NFLX session**, which owns this position's stop/flatten duty.
- Re-read after relay: NFLX qty 0, today_profit -36.971 -> watcher's flatten buy-to-cover FILLED. All positions qty 0. **Book flat.**
- History order page 1 reviewed: every other order status 4/5 (terminal). has_more=next_key 3306775 (older pages are prior days; not re-paged this tick — no orders placed this tick and the live-order question was answered by page 1 + positions).

## Stages
- pam-scan: NOT dispatched — clock CLOSED (procedure: no klines, no scan).
- pam-gate: NOT dispatched — no candidates (nothing scanned; entries forbidden).
- pam-3-executor: NOT dispatched — flatten already completed by the watch session; no residual quantity to close; I place no orders.
- pam-4-report: not dispatched, closed-window tick; heartbeat row folded by the next report stage (N52).
- reconcile: not dispatched — no order placed by me this tick; book verified flat by my own double read; watcher already owned the flatten and delivered it. Nothing unclean to audit.

## Relay
- `pam_relay.py tick --half B --chain AB` -> **RELAY SENT <QCA_SESSION_ID> HTTP 200 age_m=9** (once, not retried; sent right after the scan-stage decision, before heartbeat/shard).

## Evidence / halt state
- Heartbeat: 1245A_heartbeat.csv (entry_window CLOSED, names-scanned '?' — no scan ran; signal_bar 1795801500 = 12:45:00 ET bar end).
- No halt reported by any stage; no persistence failure this tick. Book flat at close-out: daily close-out duty for half A satisfied by the watch-NFLX session (12:40 order), confirmed by readback.
- Risk journal untouched this tick (no new entry evidence collected; no approval issued or used).
