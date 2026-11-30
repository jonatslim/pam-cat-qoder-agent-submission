# 1300A tick shard — 2026-11-27 (lead A, half A) — final bar of half-day session

## Clock / control
- `pam_state.sh --fetch-only` -> FETCHED 35a5c2458b623333ab0e4d0fad07d401a9ab8d81 = remote, mode=deepened kept=0.
- `compliance.py --mode clock`: now_et=2026-11-27T13:00:18-05:00, entries_allowed=false, reason=outside_entry_window,
  entries_stop_et=1245 (half day, market_closes_early_et=1300), flatten_due=true, blackout status=open. Session date 2026-11-27.
- Label from `wait_bar_close.py --half A`: `LABEL 1300A`. Bar not previously evaluated (no 1300A* in clone or /data/out).
- -> CLOSED-window tick: no klines, no scan, no gate, no executor entry. (Calendar flatten_due, already satisfied — not a halt.)

## Book (step-3 reads, acc_id <ACCOUNT_ID> market 100, sim_trade_* only)
- `sim_trade_position_list`: all 7 rows qty 0, mv 0 — **flat**. NFLX still flat from the 12:45-tick fill.
- `sim_trade_history_order_list` page 1 (newest 5): order 3315533 (watch-NFLX deadline flatten) now **status 4 FILLED, cum 179 @ 60.672**;
  COST/LIN/NEM watcher stops status 4; LIN 1115B entry status 4. No status 1/2/3 rows on the front page. Nothing placed or amended this tick.
- Close-out duty for the last contest session (27 Nov half day, close_out 1245) was completed at the 1245A tick and re-confirmed filled here.

## Stages
- pam-scan / pam-gate / pam-3-executor: NOT dispatched (clock CLOSED).
- pam-4-report: not dispatched — empty closed tick, no halt, no flatten flag new this tick, no unconfirmed readback, no persistence failure; heartbeat row folded by the next report stage (N52).
- reconcile: not dispatched — book verified flat by my own position+history reads; calendar cutoff, not a halt (memory: 1245-cutoff rule).

## Relay
- `pam_relay.py tick --half B --chain AB` -> **RELAY SENT <QCA_SESSION_ID> HTTP 200 age_m=24** (once, not retried).

## Halts / risk
- No halt reported by any stage; risk journal untouched (no approval issued). Daily close-out clean; next valid calendar session re-seeds its own baseline.
