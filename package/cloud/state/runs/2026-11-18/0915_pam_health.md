# pam-health pre-open check — 2026-11-18 09:15 ET (22:15 SGT)

VERDICT: 5/5 checks pass. FINDING: two PAM-labeled orders are resting pre-open (order_ids 3298464, 3298460) — book is flat on positions but NOT clear on orders. No repair attempted, no order placed or cancelled.

## 1. Quote / OAuth token — OK
quote_stock_quote(["US.MMM","US.AAPL"]) -> ret_code: 0, ret_msg: success.
- US.MMM last 181.5198 (data_time 1795024934471, 2026-11-18)
- US.AAPL last 353.42 (data_time 1795025005969, 2026-11-18)

## 2. Account <ACCOUNT_ID> readable — OK
sim_trade_account_list: <ACCOUNT_ID> = "Moomoo x Qoder AI Paper Trading Agent Challenge", market_id 100, account_type 2 (paper). Decoys 5809095/5809096/5809097/5809100/5809101/5809102/5809103 not touched.
sim_trade_cash_info(acc_id=<ACCOUNT_ID>): ret_code 0 —
- NAV (total_asset): 99,935.37 USD (matches pam_params static_nav_basis 99,935)
- Cash (balance): 99,333.39 USD
- hold: 601.98, mv: 0, long_mv: 0, short_mv: 0, max_power_long: 199,266.78

## 3. Active-order list — OK (read), FINDING: resting PAM orders
sim_trade_position_list(<ACCOUNT_ID>, market=100): positions: [] — book flat.
sim_trade_history_order_list(<ACCOUNT_ID>, market=100, 2026-11-16T00:00Z .. now): ret_code 0, 14 records, has_more=false.
Resting candidates (status 2, cum_qty 0, no cancel/expiry update):
- order_id 3298464 — AAPL BUY 1 @ 300 limit, text "PAM GTC-TEST-B tts1 intraday-only", created 1795007342000000 us
- order_id 3298460 — AAPL BUY 1 @ 300 limit, text "PAM control recheck", created 1795007295000000 us
All other records are terminal: status 4 filled (3296313 sell 1@5.5, 3296204 buy 1@6.1), status 5 cancelled/rejected probes.
Per duty the book is supposed to be flat pre-open; these two PAM-labeled orders are a finding. Not cancelled (no tools, policy).

## 4. Transport + clone contents — OK
sh /data/workspace/pam_state.sh --fetch-only ->
FETCHED de9ea5f8a04526aa31d29fcc2d32c052253ca5ea remote=de9ea5f8a04526aa31d29fcc2d32c052253ca5ea files=closed_dates.csv event_blackout.csv fileprobe.csv pam_params.csv
SHA matches origin/main. Clone /data/clone contains:
- cloud/universe/ (sp500_moomoo.csv, sp500_raw.csv)
- cloud/state/inputs/pam_params.csv (1171 bytes)

## 5. Five tables in /data/workspace — OK
closed_dates.csv (781 B), DECISION_LOG.csv (210 B), event_blackout.csv (633 B), pam_params.csv (1171 B), sp500_moomoo.csv (43349 B) — all present.

---
Run: pam-health, 22:15 SGT firing; params read from cloud/state/inputs/pam_params.csv; no scripts reimplemented; no credentials printed.
