# Tick shard 0930A — 2026-11-27 (lead A, HALF=A)

produced_by: pam-2-lead (inline scan + inline gate, no scan/gate children)
fire_time_utc: 2026-11-27T14:30:26Z  (09:30:26 ET)
heartbeat_ts: 2026-11-27T14:35:04Z
fetched_sha: c0f3c30a7a75494536387d827460b4d0804dfe7b (remote equal, mode=tip, kept=0)
label_source: scripts/wait_bar_close.py --half A -> LABEL 0930A (WAIT 3.2 s for the 0930 bar + 30 s)

## Clock (scripts/compliance.py --mode clock)

entries_allowed=true, reason=entry_window, session_date_et=2026-11-27, close_out_et=1245,
entries_stop_et=1245, flatten_due=false, blackout status=open / entries_blocked=false / events=[] / min_stars=3 /
window_minutes=15. Today is the contest last session and an early-close half day (market_closes_early_et=1300).
No halt flag from the clock stage.

## Scan (scripts/scan_slice.py, inline)

- Block: `--half A --print-names` = 60 names (ranks 1-60 of the frozen 120-name slice
  cloud/state/runs/2026-11-27/scan_slice_2026-11-27.csv, frozen 09:15 ET).
- Data calls: 60 x quote_cur_kline (ktype 7, num 370, autype 1). First burst returned 30 of 60; ranks 31-60
  failed with `ret_code -11 rate limit exceeded / too many requests, retry after 57-58s`. Repaired after one
  40 s backoff in two rounds of 15 (all clean). Total kline calls issued: 60 for 60 names, zero leftovers.
- Coverage: `screened 60 / not screened 418 of 478 orderable names`, names_missing_bars=[], scanned=60, missing=0.
- signal_bar_time_key_ms = 1795640400000 = 2026-11-25 16:00:00 ET — the FIRST tick of the session evaluates the
  prior session's close bar (26 Nov was closed, Thanksgiving). Expected; noted because any entry would have faced
  the drift collar from a two-day-old bar.
- candidate_count = 4, rejects = 56 (reject_breakdown: no_setup_pattern_completed=40,
  current_bar_is_not_an_EXE_sign=15; the two lists total 55 names because BRK.B is recorded as "B").
- Gross of the 4 signals: notional 71930.19 USD, realized risk 340.63 USD, nav_usd 99935 (static_nav_basis echoed
  by the scan shard, NOT a fresh broker NAV read — no cash_info call was made this tick, see gate section).
- Shards: 0930A-scan.json, 0930A-candidates.json

## LP verify (scripts/lp_verify.py, inline)

- HTF pulls: quote_cur_kline per candidate, daily (ktype 2, num 250, autype 1) and H1 (ktype 9, num 370, autype 1),
  8 calls, all returned as files, run in a turn holding ONLY those calls; lp_verify ran in the following turn.
- Result: **0 strict / 4 loose of 4**. No bars=0 defect reported on any frame.
  - LITE long loose — no live unbreached low swing of daily/H1 intersects the signal bar or sits within 1 x ATR20
  - MRK  short loose — no live unbreached high swing ... same condition
  - STX  long loose — same condition
  - DE   short loose — same condition
- books_allowed=strict (strict-only), so all four are in `deferred_not_gated` with why=loose and none may be gated.
- Shard: 0930A-candidates-lp.json

## Gate — NOT DISPATCHED

Reason: lp_verify returned 0 strict candidates under strict-only, which is the empty-tick short path. There was
nothing to size, price or capacity-check, so the three gate_batch calls (plan / broker batch / decide) did not run
and no plan, order-book, max-buy-sell or gate-decision shard exists for this tick. Consequently no rule-15
collect->publish->refetch->check entry-evidence batch was run: no entry was being approved, and compliance.py
--mode clock reported no halt and no flatten_due. This is the same treatment as the 2026-11-26 empty ticks.

Disagreement record (per N113 / the classify rule): the scan labelled all four setups `book=loose` and lp_verify
agreed, so there is no gate-vs-classify conflict to log — no rejection cited an absent HTF LP confluence as a
veto of a strict candidate; strict-only simply has no strict candidates this bar.

## Executor — NOT DISPATCHED

No candidate reached the gate, so there is no hand-off and no `dispatch_ready`. Nothing was placed, amended or
cancelled this tick.

## Reconcile — NOT DISPATCHED

Book is flat on the lead's own step-3 reads: sim_trade_position_list (acc <ACCOUNT_ID>, market 100) returned
`{"positions":[]}`, and sim_trade_history_order_list returned two pages (page 1 has_more=true next_key=3305495,
page 2 has_more=false) in which EVERY row is terminal (status 4 filled or 5 cancelled) with the newest
create_time 1795632327000000 = 2026-11-25 13:45 ET. No resting order exists, nothing was sent this tick, and no
stage reported a halt, flatten flag, unconfirmed readback or persistence failure.
reconcile: not dispatched, no order placed, book flat on direct read; stops are owned by pam-watch per position.

## Report — NOT DISPATCHED

report: not dispatched, empty tick, heartbeat row folded by the next report stage (pam_ledger.py --fold is
idempotent, so the evaluation still gets its DECISION_LOG row per N52).

## Relay (SERIAL CHAIN AB)

Fired immediately after lp_verify returned, before heartbeat/shard/gate, exactly once, not retried:
`python3 /data/workspace/pam_relay.py tick --half B --chain AB --tick-file /data/workspace/tick_prompt.txt`
-> `RELAY SENT <QCA_SESSION_ID> HTTP 200 age_m=17`

## Corrections and flags for the report stage

1. The heartbeat row written by scripts/tick_heartbeat.py is boilerplate and is WRONG on two counts for this tick:
   it prints "scan signals 0 of 60 names" and "empty candidate file". Truth: the scan produced 4 signals and a
   non-empty candidate file; the tick became an empty-GATE tick at lp_verify (0 strict under strict-only), not at
   the scan. The flat-book clause is accurate this tick. Do not re-edit the heartbeat CSV (appends reset the
   journal); this shard is the correction of record.
2. Tool-name rule conflict (again): the role card's first rule demands bare broker names and states
   `mcp__moomoo-mcp__...` does not exist in this session. On this fire it is inverted — bare
   `sim_trade_position_list` returned `Tool 'sim_trade_position_list' does not exist in this session's tool set`,
   while `mcp__moomoo-mcp__*` resolved every call. All 68 broker/quote calls this tick used the registered
   prefixed form.
3. Params source: /data/workspace/pam_params.csv now LEADS the fetched clone (scan_slice_size 480,
   pipeline_leads 8, pipeline_slots 2, slot_pct_nav 6, gate_max_candidates 2, lp_pool_size 20) while tip
   c0f3c30a holds scan_slice_size 120, no pipeline_leads, pipeline_slots 5, slot_pct_nav 25,
   gate_max_candidates 5, lp_pool_size 12. The clone was used (rule 5), consistent with the 120-row freeze and
   with 2026-11-26 having only A/B shards. If the 8-lead cut is meant for today it has to reach the clone first.
4. Signal-bar caveat for anything read off this tick: the evaluated bar is the 2026-11-25 16:00 ET close, two
   sessions stale, so this tick was never a realistic entry opportunity regardless of the LP result.
