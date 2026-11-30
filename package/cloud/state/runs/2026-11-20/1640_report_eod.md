# Session close report - ET 2026-11-20 (EOD fire, ~16:39 ET) - pam-4-report

CONTEST_CONTROL_V2. Paper acc <ACCOUNT_ID> market 100 only, `sim_trade_*` family only; no `account_*` call was made. This role placed no orders and touches no schedule.

## 1. Evidence chain (collect / publish / refetch / check)
- FETCHED 0ad5b9f75139c486e54f628dba2c66b08ede14ba == remote (opening fetch).
- captured_at 2026-11-20T16:31:41-05:00 (21:31:41Z) stamped immediately before the oldest call; `sim_trade_cash_info` + `sim_trade_position_list` + ALL `sim_trade_history_order_list` pages (history_start 2026-11-16T00:00:00+00:00 = time_begin 1794787200000000, before contest inception 2026-11-17 and >24h back; page 1 = 50 rows has_more true, page 2 = 0 rows has_more false; status mix 29 filled / 21 cancelled; every row terminal).
- Raw batch: cloud/state/runs/2026-11-20/pam4-close-1633-snapshot.json, sha256 0f124305b1247bca7d930be8dd5af678cef891ad7c2cb49f98330b805014aeba.
- `compliance --mode book --record-risk` (pre-publish): exit 2, pass false, single reject risk_observation_not_persisted, record risk-a34354491de269cccecfaa24ab61c0650623dba32ad6f27e7e656a72d1519833.json.
- PUSHED eb57e27e5a6e089d8f85d6cb3536f2e13f0a90be (journal + exact snapshot) -> FETCHED eb57e27e5a6e089d8f85d6cb3536f2e13f0a90be == remote; the recheck ran on the clone journal, never on staging.
- `--mode book` same snapshot from clone: exit 0, pass=true, drawdown.observation_persisted=true, valid_until 2026-11-20T21:39:41Z.
- `--mode report` SAME fresh snapshot: exit 0, pass=true, reject_reasons []. One complete attempt; no retry needed.

## 2. Halts and NAV (report mode, verbatim from JSON)
- drawdown.observation_persisted: true. observation_sha256: a34354491de269cc...1519833.
- Frozen daily opening NAV 2026-11-20: 100041.536 (the morning fire's daily_opening_nav_missing is RESOLVED - a qualifying 09:0x baseline exists).
- Daily net result -554.774 USD; daily loss fraction 0.005545 (0.5545%) vs limit 0.02 -> daily_halted=false, daily_trip=null.
- Maximum observed broker NAV (peak) 100055.702; portfolio drawdown fraction 0.005686 (0.5686%) vs limit 0.05 -> portfolio_halted=false, portfolio_trip=null. Peak basis: maximum OBSERVED broker NAV; unobserved historical intraday peaks are unknown.
- flatten_required=false; liquidity_alert=false; open_positions=0; pending_orders=0; close_order_slots=177.
- Neither halt latched; nothing to reduce; reset policies unchanged (daily: next valid session with verified baseline; portfolio: manual review only, NO auto reset).

## 3. The four numbers, kept distinct
- Initial capital: 100000.00 USD (contest terms; distinct from static_nav_basis 99935, which is used by neither figure here).
- Broker NAV at close: 99486.762 USD; account change since start -513.238 = -0.513238% (compliance). Broker NAV movement is NOT all this strategy.
- Strategy/log closed-trade P&L (folded DECISION_LOG, gross risk_realized basis): 3 closed trades contest-wide: META 3299822 R +0.16512 / +13.22; WMT 3299772 R +0.524 / +52.14; NXPI 3306655 (today) R -0.99 / -84.62. Sum pf_contrib -19.26 USD; sum R_realized -0.3009; profit factor 0.772 as a raw ratio (65.36 / 84.62) - a SAMPLE, not a result: n=3 vs dashboard.INCONCLUSIVE_N=30 -> INCONCLUSIVE under §2.6.
- Gross fill P&L per broker position fields (this snapshot, 9 zero-qty rows): sum(profit) -455.710, sum(today_turnover) -530.814. Broker-computed columns, quoted as-is.
- Reconciliation gap, NOT attributed: broker daily -554.774 vs broker position-row sums -455.71 / -530.81 vs log-only closed rows -84.62 (today). verified_fees=null, verified_interest=null, corporate_action_adjustments=null - a residual is not verified fees; no fee, interest or corporate action is claimed.

## 4. Today's round-trips as executed evidence vs as log rows
Broker history for quota day 2026-11-20 (resets 17:00 SGT = 04:00 ET) shows 23 unique executed order IDs (cap 200), all round-trips closed flat: GOOGL 3305471->3305516 -98.088; V 3305351->3305423 -13.39; META 3305491->3305800 -147.75; DELL 3305336->3305413 -75.29 plus unintended short 3305417->3305425 -4.986 (duplicate-fill note in order text); WMT short 3306195->3306319 +180.23; INTC 3306610->3306775 -195.926; SNPS 3306745->3306803 -89.76; NXPI 3306612->3306655 -87.1 (logged R -0.99); AAPL probes 3306123/3306128/3306129/3306130/3306131 netting +1.06 (operator plumbing, not strategy bullets).
Only the NXPI pair folded to closed-trade log rows. The other exit rows exist in shards but were REFUSED by pam_ledger (see §5) and stay OUTSIDE the log: the fold refuses, I do not rewrite another role's shard, and the counts above are broker-evidenced facts, not log rows. book_compare's loose "open=2" (DELL, V entries) is this artifact - the broker book is flat.

## 5. Fold (N89 script, --shard-dir cloud/state/runs/2026-11-20, staged copy of the pushed log)
APPEND 14 rows (LRCX/KLAC approval-lapse, DELL entry, V entry, LRCX R8 reject, LLY approval-lapse, 6 no_candidates ticks, 1459 reconcile audit, NXPI closed trade, 1545A/B ticks); no LEDGER CONFLICT was printed; 3 files skipped as non-decision shards (displaced_queue.csv, scan_slice_2026-11-20.csv, universe_validation_2026-11-20.csv).
REFUSED 56 shard rows, printed verbatim below - the log cannot silently drop them:

    REFUSED 2026-11-20T14:34:47.334551+00:00 AVGO rule_ref=entry_drift_beyond_collar + R1 [ts_unparseable]: ts '2026-11-20T14:34:47.334551+00:00' is not a recognised time
    REFUSED 2026-11-20T14:34:47.334551+00:00 DIS rule_ref=R1 + entry_drift_beyond_collar [ts_unparseable]: ts '2026-11-20T14:34:47.334551+00:00' is not a recognised time
    REFUSED 2026-11-20T14:51:01.764039+00:00 CRWD rule_ref=entry_drift_beyond_collar [ts_unparseable]: ts '2026-11-20T14:51:01.764039+00:00' is not a recognised time
    REFUSED 2026-11-20T14:51:01.764039+00:00 LRCX rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T14:51:01.764039+00:00' is not a recognised time
    REFUSED 2026-11-20T14:51:01.764039+00:00 MA rule_ref=entry_drift_beyond_collar [ts_unparseable]: ts '2026-11-20T14:51:01.764039+00:00' is not a recognised time
    REFUSED 2026-11-20T14:51:01.764039+00:00 KLAC rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T14:51:01.764039+00:00' is not a recognised time
    REFUSED 2026-11-20T15:20:50.814452+00:00 ORCL rule_ref=entry_drift_beyond_collar [ts_unparseable]: ts '2026-11-20T15:20:50.814452+00:00' is not a recognised time
    REFUSED 2026-11-20T15:20:50.814452+00:00 NOW rule_ref=R6 [ts_unparseable]: ts '2026-11-20T15:20:50.814452+00:00' is not a recognised time
    REFUSED 2026-11-20T15:49:56.077888+00:00 NOW rule_ref=entry_drift_beyond_collar [ts_unparseable]: ts '2026-11-20T15:49:56.077888+00:00' is not a recognised time
    REFUSED 2026-11-20T15:49:56.077888+00:00 CRM rule_ref=entry_drift_beyond_collar [ts_unparseable]: ts '2026-11-20T15:49:56.077888+00:00' is not a recognised time
    REFUSED 2026-11-20T16:09:21.703112+00:00 CRWD rule_ref=entry_drift_beyond_collar [ts_unparseable]: ts '2026-11-20T16:09:21.703112+00:00' is not a recognised time
    REFUSED 2026-11-20T16:09:21.703112+00:00 DELL rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T16:09:21.703112+00:00' is not a recognised time
    REFUSED 2026-11-20T16:09:21.703112+00:00 V rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T16:09:21.703112+00:00' is not a recognised time
    REFUSED 2026-11-20T16:09:21.703112+00:00 LRCX rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T16:09:21.703112+00:00' is not a recognised time
    REFUSED 2026-11-20T16:31:18.026517+00:00 GOOGL rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T16:31:18.026517+00:00' is not a recognised time
    REFUSED 2026-11-20T16:31:18.026517+00:00 TSLA rule_ref=R1 + entry_drift_beyond_collar [ts_unparseable]: ts '2026-11-20T16:31:18.026517+00:00' is not a recognised time
    REFUSED 2026-11-20T16:31:18.026517+00:00 META rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T16:31:18.026517+00:00' is not a recognised time
    REFUSED 2026-11-20T16:31:18.026517+00:00 COHR rule_ref=R1 + entry_drift_beyond_collar [ts_unparseable]: ts '2026-11-20T16:31:18.026517+00:00' is not a recognised time
    REFUSED 2026-11-20T16:31:18.026517+00:00 XOM rule_ref=entry_drift_beyond_collar [ts_unparseable]: ts '2026-11-20T16:31:18.026517+00:00' is not a recognised time
    REFUSED 2026-11-20T16:13:54+00:00 DELL rule_ref= [stop_without_monitor_session]: exit_reason=stop claims a monitor fired it; the shard must name that monitor session id
    REFUSED 2026-11-20T16:49:25.216220+00:00 AVGO rule_ref=R1 [ts_unparseable]: ts '2026-11-20T16:49:25.216220+00:00' is not a recognised time
    REFUSED 2026-11-20T17:10:57.075421+00:00 AAPL rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T17:10:57.075421+00:00' is not a recognised time
    REFUSED 2026-11-20T17:10:57.075421+00:00 SNDK rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T17:10:57.075421+00:00' is not a recognised time
    REFUSED 2026-11-20T17:10:57.075421+00:00 GOOGL rule_ref=displaced [ts_unparseable]: ts '2026-11-20T17:10:57.075421+00:00' is not a recognised time
    REFUSED 2026-11-20T17:10:57.075421+00:00 GOOG rule_ref=displaced [ts_unparseable]: ts '2026-11-20T17:10:57.075421+00:00' is not a recognised time
    REFUSED 2026-11-20T17:10:57.075421+00:00 INTC rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T17:10:57.075421+00:00' is not a recognised time
    REFUSED 2026-11-20T17:23:17.901647+00:00 LLY rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T17:23:17.901647+00:00' is not a recognised time
    REFUSED 2026-11-20T17:23:17.901647+00:00 XOM rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T17:23:17.901647+00:00' is not a recognised time
    REFUSED 2026-11-20T17:23:17.901647+00:00 PG rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T17:23:17.901647+00:00' is not a recognised time
    REFUSED 2026-11-20T17:23:17.901647+00:00 PEP rule_ref=displaced [ts_unparseable]: ts '2026-11-20T17:23:17.901647+00:00' is not a recognised time
    REFUSED 2026-11-20T17:22:19+00:00 META rule_ref= [stop_without_monitor_session]: exit_reason=stop claims a monitor fired it; the shard must name that monitor session id
    REFUSED 2026-11-20T17:32:54.056805+00:00 KO rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T17:32:54.056805+00:00' is not a recognised time
    REFUSED 2026-11-20T17:51:15.573991+00:00 LLY rule_ref=§2.1 R1-R8 [ts_unparseable]: ts '2026-11-20T17:51:15.573991+00:00' is not a recognised time
    REFUSED 2026-11-20T17:49:04.608804+00:00 LLY rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T17:49:04.608804+00:00' is not a recognised time
    REFUSED 2026-11-20T17:49:04.608804+00:00 STX rule_ref=broker_untradeable [ts_unparseable]: ts '2026-11-20T17:49:04.608804+00:00' is not a recognised time
    REFUSED 2026-11-20T18:35:53.140566+00:00 WMT rule_ref= [ts_unparseable]: ts '2026-11-20T18:35:53.140566+00:00' is not a recognised time
    REFUSED 2026-11-20T13:33:55.237307-05:00 GOOG rule_ref=no_capacity [ts_unparseable]: ts '2026-11-20T13:33:55.237307-05:00' is not a recognised time
    REFUSED 2026-11-20T13:33:55.237307-05:00 GOOGL rule_ref=no_capacity [ts_unparseable]: ts '2026-11-20T13:33:55.237307-05:00' is not a recognised time
    REFUSED 2026-11-20T18:33:55.237307+00:00 WMT rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T18:33:55.237307+00:00' is not a recognised time
    REFUSED 2026-11-20T14:06:33.441797-05:00 GOOG rule_ref=no_capacity [ts_unparseable]: ts '2026-11-20T14:06:33.441797-05:00' is not a recognised time
    REFUSED 2026-11-20T14:06:33.441797-05:00 GOOGL rule_ref=no_capacity [ts_unparseable]: ts '2026-11-20T14:06:33.441797-05:00' is not a recognised time
    REFUSED 2026-11-20T19:06:33.441797+00:00 WMT rule_ref=R6 + entry_drift_beyond_collar + R1 [ts_unparseable]: ts '2026-11-20T19:06:33.441797+00:00' is not a recognised time
    REFUSED 2026-11-20T18:35:53.140566+00:00 WMT rule_ref= [ts_unparseable]: ts '2026-11-20T18:35:53.140566+00:00' is not a recognised time
    REFUSED 2026-11-20T14:51:51.678311-05:00 GOOG rule_ref=no_capacity [ts_unparseable]: ts '2026-11-20T14:51:51.678311-05:00' is not a recognised time
    REFUSED 2026-11-20T14:51:51.678311-05:00 GOOGL rule_ref=no_capacity [ts_unparseable]: ts '2026-11-20T14:51:51.678311-05:00' is not a recognised time
    REFUSED 2026-11-20T19:51:51.678311+00:00 MSFT rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T19:51:51.678311+00:00' is not a recognised time
    REFUSED 2026-11-20T19:51:51.678311+00:00 INTC rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T19:51:51.678311+00:00' is not a recognised time
    REFUSED 2026-11-20T19:51:51.678311+00:00 NXPI rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T19:51:51.678311+00:00' is not a recognised time
    REFUSED 2026-11-20T15:21:01.578786-05:00 GOOG rule_ref=no_capacity [ts_unparseable]: ts '2026-11-20T15:21:01.578786-05:00' is not a recognised time
    REFUSED 2026-11-20T15:21:01.578786-05:00 GOOGL rule_ref=no_capacity [ts_unparseable]: ts '2026-11-20T15:21:01.578786-05:00' is not a recognised time
    REFUSED 2026-11-20T20:21:01.578786+00:00 NKE rule_ref=entry_drift_beyond_collar [ts_unparseable]: ts '2026-11-20T20:21:01.578786+00:00' is not a recognised time
    REFUSED 2026-11-20T20:21:01.578786+00:00 SNPS rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-20T20:21:01.578786+00:00' is not a recognised time
    REFUSED 2026-11-20T15:37:14.198014-05:00 GOOG rule_ref=no_capacity [ts_unparseable]: ts '2026-11-20T15:37:14.198014-05:00' is not a recognised time
    REFUSED 2026-11-20T15:37:14.198014-05:00 GOOGL rule_ref=no_capacity [ts_unparseable]: ts '2026-11-20T15:37:14.198014-05:00' is not a recognised time
    REFUSED 2026-11-20T20:37:14.198014+00:00 HD rule_ref=entry_drift_beyond_collar + R1 [ts_unparseable]: ts '2026-11-20T20:37:14.198014+00:00' is not a recognised time
    REFUSED 2026-11-20T20:32:20+00:00 SNPS rule_ref= [stop_without_monitor_session]: exit_reason=stop claims a monitor fired it; the shard must name that monitor session id
    REFUSED cloud/state/runs/2026-11-20/1142_watch-googl-stop.csv [shard_row_ragged]: line 2 has 24 fields, not 23 - it was never a 23-column row and the fold will not guess which columns its prose occupies
    REFUSED cloud/state/runs/2026-11-20/1515B-executor.csv [shard_row_ragged]: line 2 has 24 fields, not 23 - it was never a 23-column row and the fold will not guess which columns its prose occupies

Refused classes: 51 ts_unparseable (fractional-second/offset ts forms the fold will not guess), 3 stop_without_monitor_session (DELL/META/SNPS exit rows naming stop exits without the monitor session id), 2 ragged rows (1142_watch-googl-stop.csv, 1515B-executor.csv). Owners should re-emit canonical shards; nothing here was resolved by choosing numbers.
Pre-existing disclosed defect unchanged: the morning session_close_report row (ts 2026-11-20T12:35:07Z) is byte-identical at lines 102 and 107 from the known double-fold incident; rows are append-only, it stays, and row counts across the repo carry that +1.

## 6. Reject mix (folded log; refused rows excluded, counted from the log itself)
Contest-wide dispositions (120 data rows): rejected-class reasons led by strict_equity_allowlist_required=48(+25 paired outside_shortlist_cut), stale_or_breached_signal=13, gate_attempt_budget_exhausted=7, evidence-validity-window=4, degraded_bullet=3, no_capacity rows mostly sit in REFUSED set, broker_cash_buffer=1, duplicate_exposure=1, fee_aware_sizing_or_book_limit=1, lp_breached=1, risk-observation-not-persisted-remote=1, incomplete_or_invalid_evidence=1; approval_lapsed_at_executor=4 (3 of them today: LRCX, KLAC, LLY); no_candidates ticks=15 (10 today). book_compare flags "rejects with no known code: 2" - quoted as printed, not patched.
Session-2026-11-20 folded dispositions: 10 no_candidates, 3 approval_lapsed_at_executor, 1 broker_cash_buffer (LRCX R8), 1 reconcile_book_audit, 1 closed (NXPI), 2 entries (DELL, V), 2 session_close_report rows (morning + this), per §5 of the fold APPEND list.
Clock at close: outside_entry_window (entries_stop_et 1600, close_out_et 1545 printed by the script, hold_overnight=true -> flatten_due false); blackout open, no >=3-star events. 23 unique executed IDs vs cap 200 for quota day 2026-11-20 (resets 04:00 ET).

## 7. Book comparison (scripts/book_compare.py on the consolidated log, as printed)
JSON persisted at cloud/state/runs/2026-11-20/book_compare_eod.json; this supersedes nothing - the morning book_compare.json stands in history.

    Book comparison from /data/out/cloud/state/logs/DECISION_LOG.csv (120 rows)

    book=strict  rows=1  closed=1  open=0  passed_no_order=0  awaiting_gate=0  rejected=0  tick_notes=0
      win_rate=0.0%  avg_R=-0.990  profit_factor=0.000  total_pf_contrib=-84.62 USD  total_R=-0.990  (1 closed trades, INCONCLUSIVE under §2.6's 30)
      gross profit=0.00 USD  gross loss=84.62 USD
      rejects by reason: none

    book=loose  rows=119  closed=2  open=2  passed_no_order=9  awaiting_gate=6  rejected=74  tick_notes=26
      win_rate=100.0%  avg_R=0.345  profit_factor=n/a  total_pf_contrib=65.36 USD  total_R=0.690  (2 closed trades, INCONCLUSIVE under §2.6's 30)
      gross profit=65.36 USD  gross loss=0.00 USD
      rejects by reason: strict_equity_allowlist_required=48, outside_shortlist_cut=25, stale_or_breached_signal=13, gate_attempt_budget_exhausted=7, evidence-validity-window=4, degraded_bullet=3, broker_cash_buffer=1, duplicate_exposure=1, entry_above_market=1, fee_aware_sizing_or_book_limit=1, incomplete_or_invalid_evidence=1, lp_breached=1, risk-observation-not-persisted-remote=1
      rejects with no known code: 2 (add the code to REASON_CODES rather than letting it vanish)

    strict vs loose (loose minus strict): win_rate 100.0 pp, avg_R 1.335, profit_factor 0

Reading as written: both books are far below the 30-trade INCONCLUSIVE_N - a book under INCONCLUSIVE_N closed trades is INCONCLUSIVE and its profit factor is a sample, not a result. Today's execution evidence (8 strategy round-trips, only 1 foldable closed row) shows why the ledger and the broker book must both be read: the strict-vs-loose question (§12.1, does the LP filter earn its keep) cannot be answered on 1 strict trade; the mid-afternoon lp_verify drops ("dropped all 10 as loose under books_allowed=strict" at 1415/1430 ticks) are the filter visibly binding, recorded in the folded no_candidates rows.

## 8. Friction vs actual costs
Shard friction estimates only: $0.99/executed-order + $0.000166/sold-share capped $8.30/sell-order, 3 executed orders reserved per entry, 1.0 spread slippage scenario - all pre-trade ESTIMATES; a spread scenario is not an empirical full-slippage guarantee and $100 stop risk is a scenario bound, not enforceable by us. Actual broker fees/interest/corporate actions: UNKNOWN (verified_fees, verified_interest, corporate_action_adjustments all null); the -435 to -530 USD residuals between NAV deltas and gross fill sums are NOT attributed to fees.

## 9. Policy state
Books: pam_params books_allowed=strict (N113) effective; today traded under D3 loose per the shards; not retro-judged. hold_overnight=1 (N126 staged) - book is flat anyway. Options/ETFs disabled; no expiry trading; no feature resets. pam-monitor schedule untouched (OFF by default; only executor turns it on after a filled entry). Initial capital, NAV, account return, log P&L and gross fills kept separate above; no healthy/CLEAN claim beyond what the persisted observation evidences.
