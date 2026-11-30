# PAM session report — 2026-11-19 10:30 ET M15 tick (r5, pam-4-report)

## Verdict, one line
A candidate queue fired, the gate PASSED one name (NVDA short 52), and the LEAD VOIDED that pass — this tick has NO ENTRY and NO ORDER. Not healthy-by-execution, not a merit reject.

## Lead clock (verbatim, from sha 96c3c2565c35b2e19880aedfc276318737a5aade = remote, exit 0, 10:30:15 ET)
entries_allowed=true, reason=entry_window, entries_stop_et=1530, close_out_et=1545, flatten_due=false, session_date_et=2026-11-19.
event_blackout.csv has one 2026-11-19 row: 10:00 ET macro star 2 — below the >=3-star blackout threshold, so no blackout bound the bar or the decision.

## pam-1-scan (1030_scan.json / 1030_scan_slice.csv)
- Signal bar time_key 1795101300000 (10:15->10:30 ET); forming bar 1795102200000 dropped. 60 of 478 orderable names screened.
- Broad risk-off bar: 46/60 bearish EXE sign after a +3-8% gap-up open; 30 qualifying setups (27 UR short, 1 FS-continuation, 2 FS-reversal, 1 DR long=WMT).
- 8 sized preliminary — fee-only, NO spread observed, NO account reads (role had no sim_trade tools; static_nav_basis 99935 is NOT initial capital): NVDA qty 53 risk 96.41; MU 4/78.16; AMD 8/89.04; META 16/94.40; AAPL 100/90.00 (flags degraded_bullet, qty_floor_shortfall_pct 0.2686; notional 34906.00 within 94 of the 35000 per-ticker cap); SNDK 4/94.87; MSFT 30/95.70; AMZN 58/95.99. Sum open notional 94,870.27.
- 22 further qualifying setups capacity-blocked verbatim "R3/R8 notional $X plus estimated fee reserve $2.9x exceeds spendable $64.73 (binding limit: cash_floor)": GOOGL GOOG LITE PLTR MRNA AMAT LRCX GEV WMT CRWD QCOM PANW CAT TXN GS HOOD CSCO CRM KLAC NOW ADI MCD. CAPACITY BLOCKS, NOT merit rejects.

## pam-2-gate (1030_gate.json / 1030_gate.csv)
- Strictly serial queue, STOPPED at first PASS -> candidates 2-8 (MU, AMD, META, AAPL, SNDK, MSFT, AMZN) were NEVER EVALUATED.
- PASS on NVDA short: approved_order {"account_id":"<ACCOUNT_ID>","market":100,"symbol":"US.NVDA","direction":"short","quantity":"52","price":"154.66","order_type":1}; target 153.59; stop TRIGGER 156.47 (no native stop; on breach order_type 3 MARKET); risk_at_placed 94.12. sizing.size 52 corrects scan's 53: under spread 0.02 the R1 $100 inclusive scenario at 53 = 100.4457 > 100.
- Friction ESTIMATES (never actual fees): gross_stop_risk 94.588; estimated_fees 2.978632; assumed one-full-spread slippage 1.04; estimated_total_loss 98.606632; net_target_reward 51.153368; net reward/risk 0.51876; delivered RR 0.583 (no 2R floor applied). A spread scenario is an assumption, not an empirical slippage guarantee; gaps can exceed $100.
- Attempt 1 rejected verbatim "incomplete_or_invalid_evidence: stale or future broker snapshot" (89s > 60s), never published. Attempt 2 PASSED: snapshot 105242-nvda-gate-entry-snapshot.json sha256 abe35e1ba4cca8d552e8d7fd5f9a97e0e880db6010d2057bc22037cdb6f2ef2a; observation risk-cc17914b4b4a61d83791dab3122b7117b67c7a5e857a4308842bb492c31f12f6.json; PUSHED b0165f5, shards c3126c37 + amended 76ba401c; valid_until 2026-11-19T15:53:42+00:00.
- Gate's own disclosures: NVDA last 154.66 vs market mid already ~2.65 points below the sized sell limit (edge thinner than at signal); the book=strict provenance conflict; its post-publish --fetch-only printed "FAIL clone has local changes or unpublished risk records; no entry permitted", masked by its `| tail -1`.

## LEAD DECISION (the lead's, recorded as the lead's)
Approval VOIDED; nothing executed.
1. The PASS depends on candidate.book="strict" and no producer in this build emits a strict/loose label: scan.py/sizing.py emit no such field, compliance.py admits entry only on strict, and the honest log label per our conventions is loose. The label came from the dispatch mandate, not independent LP-level evidence; asserting it to convert a rejection is relabeling and forbidden (rule 14). The gate itself flagged its PASS as conditional pending the user/build settling which label the producer emits.
2. valid_until had expired and the signal bar closed 31 minutes before the executor cycle began, with 2 of 3 permitted evidence attempts already spent.

## pam-3-executor RECONCILE (verbatim from its shard)
RECONCILE=CLEAN open=0 resting=0. Snapshot 160642-reconcile-snapshot.json captured_at 16:06:42Z, file sha256 6ff361410f221915749ef08c7c307f630336cf1676132d36d867919a647aafbd, compliance snapshot_sha256 6d11f2264a9f800809f488adca147737ddbd830d4d66e50b7692e7e6412a1ac8, observation risk-defc95f7cd59822f653703c9c9594ef61c7f006716a59502a055e7fd764289c8.json, PUSHED c309359; final book exit 0 pass=true reject_reasons=[] observation_persisted=true daily_halted=false portfolio_halted=false flatten_required=false daily_net_pnl 0.000 opening_nav 100041.536 portfolio_peak_nav 100041.536 close_order_slots 196 executed_orders_lookback 4 pending_orders 0 open_positions 0 liquidity_alert=false, valid_until 16:07:42Z checked 16:07:30Z (48s). Book verbatim: positions []; cash total_asset/balance 100041.536, mv 0, max_power_long 200083.072, realized/unrealized null; history 1 page has_more=false, 20 rows all terminal [4,5]. Shard persisted in PUSHED df129446435b2ea26dce9dabcb4e47e556c3111e. Stale attempt-1 snapshot 160457-reconcile-snapshot.json (77s > 60s, no paired observation) is committed immutable evidence, NOT an approval. pam-monitor's 160559_monitor_executor.json already covered the book. Order 3301097 (DOC probe, other fire) already status 5 cum_qty 0; nothing cancelled.

## r5 report cycle (this fire, verbatim outputs)
- Fetch: FETCHED 3bb4898f51035cd04451779ec339ba9435e62fcb remote=3bb4898... (drift from concurrent fires accepted; clone never reset).
- Collect 16:15:56Z: sim_trade_cash_info total_asset 100041.536; positions []; history 1 page 20 rows has_more=false, time_begin 1794787200000000 (2026-11-16T00:00Z, at/before Nov-17 inception AND at/before now-24h). Snapshot: cloud/state/runs/2026-11-19/20261119-161556-r5-report-snapshot.json, sha256 3ba0eecb01344b8f62aa57f8ffeacceb749d355fca001f3695216c404c49be80 (compliance value).
- book --mode book --record-risk: exit 2, reject_reasons ["risk_observation_not_persisted"] — an observation NOT YET persisted, not a halt. risk_record_path risk-190f2cce7822cc84b0bfd79731b4b8b25140e0dbd383151149ac4e27457547ab.json; pass=false at that stage only for that reason; everything else healthy (daily_net_pnl 0.000, opening_nav 100041.536, both halts false, flatten_required false, close_order_slots 196, executed_orders_lookback 4).
- Publish (mounted transport): PUSHED 268c506fe1f186ebd7842a9adccb099daa0e69b3. Refetch: FETCHED 268c506... = remote; clone contains the observation and raw snapshot.
- report --mode report on the SAME snapshot from the clone, no --record-risk, no --now: exit 0, pass=true, drawdown.observation_persisted=true, daily_halted=false, portfolio_halted=false, flatten_required=false, daily_net_pnl 0.000, opening_nav 100041.536, portfolio_peak_nav 100041.536, executed_orders_lookback 4, close_order_slots 196, valid_until 2026-11-19T16:16:56+00:00, checked 16:16:38Z (42s from oldest call). Clock at check: entries_allowed=true reason=entry_window.

## Numbers, kept distinct (rule 15)
- Initial capital (contest terms): $100,000. static_nav_basis 99935 is a sizing basis, NOT initial capital.
- Broker NAV (fresh read, identical all session): 100,041.536. Account net change since start +41.536 = +0.041536% (script value account_return_since_start_pct 0.04153600). This NAV change is NOT attributed wholly to this strategy.
- Strategy/log R for the contest so far (23-column log, 2 settled round trips): sum R_realized 0.689 (META +0.16512 on risk 80.08; WMT +0.524 on risk 99.54); sum risk_realized 179.62; gross profit 65.38; gross loss 0.00; profit factor UNDEFINED (zero gross loss); today's own strategy P&L 0.00 (no fills today).
- Gross fill P&L from raw broker averages: WMT (127.435 avg in, 126.82 avg out, 158) = +97.17; META (615.24 in, 615.472 out, 56) = +12.99; total +110.16.
- Residual vs broker NAV change: 41.536 - 110.16 = -68.63 UNEXPLAINED. A residual is NOT verified fees. Actual broker fees, interest and corporate actions remain UNKNOWN unless individually evidenced; 4.8%/6.0% financing figures are assumptions.
- Shard friction estimates (NVDA, estimates only): see gate section; never broker-confirmed charges.
- Quota: conservative rolling 24h window has 4 unique executed order IDs (script count, not rows/fills); close_order_slots 196; cap 200 pending organiser clarification; 3 slots reserved per proposed entry (reservation is not execution).

## Drawdown / halt state (fresh, this fire)
Frozen daily opening NAV 100041.536 (verified baseline for 2026-11-19; opening NAV would be unknown without one). Daily net 0.000, loss fraction 0 of 0.02 limit. Maximum OBSERVED portfolio NAV 100041.536 (peak seeded by initial capital; unobserved intraday peaks are unknown, not reconstructed). Drawdown fraction 0 of 0.05 limit. daily_halted=false, portfolio_halted=false, no trips, flatten_required=false. Reset policy: daily on next valid session with own verified baseline; portfolio halt has NO auto reset and manual review is not reset authority.

## Open escalation (structural — for user/build)
Entries are structurally blocked until the user/build decides whether a genuine strict-LP producer is wired into the candidate JSON. Asserting the label is not evidence (rule 14): compliance admits entry only on book=strict, no producer emits it, so either a real LP-confluence evidence path exists and the label becomes earned, or the admission rule must change — this role does not pick policy, and every PASS obtained by relabeling stays voided.

## Discrepancies carried (cited, not resolved — scripts' answers win)
- pam_state.sh commits are signed "(pam-unknown)" via the TEMPLATE default.
- compliance.py --mode book emits no strict/loose field (the producer gap above).
- Concurrent fires commit to the same remote mid-cycle (observed drifts 2176f96 -> df12944 during one fire; df12944 -> 3bb4898 -> b41fdb6 -> 268c506 during this one). My FETCHED SHA equaled remote at every required point.
- A prior --fetch-only inside this sandbox printed "FAIL clone has local changes or unpublished risk records" masked by a `| tail -1` in that role's pipeline; this fire never pipes a git step through tail and reports every exit verbatim.
- On my first collect, my own transcription of order 3299822's price was wrong before publishing; caught, corrected in-draft, and re-collected a FRESH complete batch rather than publishing stale or mismatched evidence (documented here rather than silently smoothed).

## Conventions on record
Final contest valuation uses the final competition day's REGULAR close, not after-hours fills. Nov 27 13:00 ET is the working last-session mapping — labeled PROVISIONAL until the organiser confirms. Weekly Friday 22:00 ET is a valuation convention, not trading permission. Options remain disabled; no expiry trading or reset features. Efficient model retained for this role.
