# Tick 1500A (lead A, HALF=A) — 2026-11-25

- Transport: `sh /data/workspace/pam_state.sh --fetch-only` -> FETCHED 2258b559a05fcb4f39531fa534607d7c9ae95b01 = remote 2258b559a05fcb4f39531fa534607d7c9ae95b01 (mode=ff). No 1500A shard pre-existed in the clone.
- Label: `wait_bar_close.py --half A` -> `WAIT 13.9 s for the 1500 bar + 30 s (now 15:00:16 ET)`, `LABEL 1500A` (bar ending 15:00 ET, signal_bar epoch 1795636800).
- Clock (CONTEST_CONTROL_V2, `compliance.py --mode clock` at 15:00:34 ET): `entries_allowed=false`, `reason=outside_entry_window`,
  `session_date_et=2026-11-25` special early-flatten session (`entries_stop_et=1300`, `close_out_et=1345`, `flatten_due=true`),
  blackout `status=open`, 0 events, `entries_blocked=false`. CLOSED-window tick per procedure: **no klines, no scan, no lp_verify, no gate, no executor**.
- Relay chain AB: ONE call -> `RELAY SENT <QCA_SESSION_ID> HTTP 200 age_m=15` (lead B woken; never retried).
- Book evidence (fresh read-only calls, acc_id <ACCOUNT_ID> market 100, sim_trade_* family only):
  `sim_trade_position_list` -> CRWD/TSLA/NVDA all `qty=0 mv=0` (closed residue; profit -74.893 TSLA / -185.658 NVDA / +6.705 CRWD),
  `sim_trade_history_order_list` (wide window, page_size 50) -> `orders: []`, `has_more: false` — no resting or unfilled order.
  Book FLAT; deadline flatten at close_out 1345 already confirmed terminal on the 1415A read. Nothing placed or amended this tick.
- Heartbeat: `1500A_heartbeat.csv` (entry-window CLOSED, names-scanned '?', no scan run).
- reconcile: not dispatched — no order this tick, clean flat book, no halt, no flatten flag, no persistence failure, no stage error.
- report: not dispatched, closed-window tick, heartbeat row folded by the next report stage (EOD fold covers DECISION_LOG).
