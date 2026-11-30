# Tick shard 1000B (lead B) — 2026-11-27

- label: 1000B (from `wait_bar_close.py --half B`, printed `NOWAIT` + `LABEL 1000B`)
- signal_bar_time_key_ms: 1795791600000 = 2026-11-27 10:00:00 ET
- clock (`compliance.py --mode clock`, fetched tip 06215a34): entries_allowed=True reason=entry_window status=open, blackout events [], entries_stop_et=1245 (half day), flatten_due=false
- params: /data/clone/cloud/state/inputs/pam_params.csv (books_allowed=strict, entry_order_type=market, gate_max_candidates=5, lp_pool_size=12, pipeline_slots=5, slot_pct_nav=25, exec_fast_path=1, executor_budget_seconds=240, compliance_max_age_seconds=480)
- block: `scan_slice.py --half B --print-names` = 60 names (my first read was truncated by my own `tail -35`; the scan was completed on the full 60-name block)

## Scan (inline)
- Data calls: 60 x quote_cur_kline ktype 7 num 370 autype 1 (30 + 25 + retries), 1 x quote_market_snapshot (35 codes), sim_trade_position_list, sim_trade_history_order_list.
- Throttle: 5 of the first 35 kline calls returned verbatim: `{"ret_code":-11,"ret_msg":"rate limit exceeded","error":{"code":"rate_limited","message":"too many requests, retry after 58s"}}` (NEM, COP, MPC, SHW, COF), repaired after a 52 s backoff; the 12 HTF calls first all returned the same -11 (`retry after 5s`) and were repaired after a 35 s backoff in 4-call batches.
- First scan run: `scanned=35 missing=25 signals=2` EXIT 3 (my own truncated name list, not a data outage) — rerun after the remaining 25 name pulls:
  `scan_slice: screened 60 / not screened 418 of 478 orderable names`; `signal_bar=1795791600000 scanned=60 missing=0 signals=6 rejected_names=54`
- candidates (6, scan order): US.TJX UR short, US.C UR short, US.HOOD UR short, US.DASH UR short, US.NEM UR short, US.COP DR long
- totals: candidate_count 6, gross_notional_usd 131531.76, gross_risk_realized_usd 536.51, nav_usd 99935 (static basis)
- note: `no usable kline_list in mcp_fa7fed420376e492db596f06.txt` (the 35-name snapshot payload, expected — it is a snapshot, not klines)

## Book read at step 3 (flatness evidence)
- sim_trade_position_list (acc <ACCOUNT_ID>, market 100): `{"positions":[]}`; sim_trade_history_order_list (window from 2026-11-24): 7 rows, every one status 4 (terminal), has_more=false -> book FLAT.

## lp_verify (strict-only)
- HTF pulls: per candidate 1 daily (ktype 2, num 250, autype 1) + 1 H1 (ktype 9, num 370, autype 1), no start/end — 12 calls, all ret_code 0.
- `2 strict / 4 loose of 6; strict-only: 2 go to the gate, 4 dropped or deferred`
  - strict: US.C (LP 115.37), US.NEM (LP 104.9)
  - loose (deferred, never gated): US.TJX, US.HOOD, US.DASH, US.COP — "no live unbreached high/low swing of daily/H1 intersects the signal bar or sits within 1 x ATR20 of it"

## Gate (inline gate_batch, captured_at 2026-11-27T15:09:57.788353+00:00, 8 broker calls, plan_sha256 8fc1bd84f8a7bd21f98f778b0fec7c16988742bcbc1a0b01871a4ddf6e506cf1)
- payloads saved verbatim 01..08 under /tmp/gate (both sim_trade_max_buy_sell files named after their ticker); decide ran inside the 480 s window.
- summary: candidates 2, compliance_pass 2, dispatchable 2, displaced 0, evidence_not_persisted 0, expired_at_check 0, orders_placed_by_gate 0, dispatch_ready true
- US.C: PASS approved_order US.C x159 at 115.37, valid_until 2026-11-27T15:17:57.788353+00:00
- US.NEM: PASS approved_order US.NEM x225 at 105.25, valid_until 2026-11-27T15:17:57.788353+00:00
- gate shard: cloud/state/runs/2026-11-27/1000B.json (+ 1000B-plan.json, 1000B-handoff.json, 1000B-gate.csv, c-a1-snapshot.json, nem-a1-snapshot.json, 3 risk observations in cloud/state/risk)
- cash at plan: total_asset 99450.605, balance 99450.605, mv 0

## Executor US.C (sthr_00wrron4gmtq8c2x8at7) — no order
- exec_fast exit 2 verbatim: `{"verdict":"REFUSE","reasons":["entry_drift_beyond_collar"],"drift":0.425,"collar_atr20":0.38005}` — drift 0.425 = planned_entry 115.565 minus its own live best bid 115.14 (short reference), collar = 0.5 x ATR20 0.7601; confirmation quote read last 115.11 (drift 0.455), so not a single-book artifact. The approval's own reference_price 115.37 was only 0.23 away, i.e. the fresh-read rule is what caught this.
- Executor flagged DISAGREE with the gate PASS (tape moved ~0.56 ATR past the sized entry, market entry has no price to correct). Recorded, not silently overridden: US.C stays a live candidate only with a fresh gate capture; this approval is not carried forward.
- verified: true — no US.C position, no resting order; position list [] at 15:11Z, history page 1 all 50 rows terminal; max_sell_short_qty 1439 >= 159.
- shard: cloud/state/runs/2026-11-27/1000B-C_executor.json, PUSHED f2f4a4c77433fc3c0822aefea8693fb3564fe872
- rule_ref entry_drift_beyond_collar remains UNCLASSIFIED in the log schema (known gap, not a halt).

## Executor US.NEM (sthr_00wrron8tyfi8ls21wvz) — entry placed
- ORDER 3315172, market SELL short, qty sent 225 exactly, order_type 3, order_trade_time_type 1, ret_code 0, broker create_time 15:11:33Z (10:11:33 ET); F1 quote 15:11:24Z -> create 15:11:33Z = 9 s, inside the 30 s bound; approval unexpired (valid_until 15:17:57.788Z).
- exec_fast verdict PLACE, drift 0.02 vs collar_atr20 0.5384, from its own live reads (best bid 105.2, max_sell_short_qty 1574, position 0, resting 0).
- FILL 200 of 225 @ avg 105.352 (pstn_id 727316, qty -200, mv -21032); the unfilled 25-share remainder was cancelled, status 5 confirmed by re-read, position still -200 after the cancel. Fill vs approval reference 105.25 = +0.102/share favourable; vs planned entry 105.18 = +0.172. Sized risk therefore rests on 200 shares, not 225.
- verified: true (position readback + history window 2026-11-26->27 has_more=false shows only 3315172 status 5, nothing resting or pending).
- protection: cloud/state/protection/US_NEM.json (short, open_qty 200, entry_fill 105.352, stop_trigger 105.58, target_price 104.2, target_order_id null, session pam-exec-2026-11-27-1000B-NEM), PUSHED e9393e08b5dd128c…; watcher `WATCH STARTED <QCA_SESSION_ID>` HTTP 200 (watch session is the stop mechanism; no native stop order exists on this API).
- post-fill independent recheck (F4, flag-only): captured_at 15:12:34.887366Z, snapshot cloud/state/runs/2026-11-27/nem-a2-snapshot.json sha256 ba7fd74edd4acd6ca956d9ec58abef5ae062ea35af5ac9f769ef2f3552d43bd5, decide exit 2 pass=false rule_ref R6 action=no_entry — the expected already-open/cap-spent artifact after a fill, FLAGGED, nothing cancelled or retried. Same-snapshot book rerun: pass=true, NAV 99487.982, opening_nav 99450.605, daily_halted false, portfolio_halted false, drawdown 0.567% of peak 100055.702, flatten_required false, liquidity_alert false, pending_orders 0, close_order_slots 200, observation_persisted true, valid_until 15:20:34Z.
- blackout self-check: mounted event_blackout.csv has only 2026-11-27T13:00,macro,1 (NYSC early close); no star>=3 window within +/-15 min of 10:11 ET.
- executor disclosed one payload defect of its own (stray key in its 04_quote_market_snapshot.json) fixed by re-saving verbatim, not by patching.
- shards: cloud/state/runs/2026-11-27/1000B-NEM_executor.json PUSHED 3d6803421ea3f82b…, exec-1000B-NEM.json / exec-1000B-NEM-plan.json / exec-1000B-NEM-gate.csv.

## Tick disposition
- book after tick: 1 open position — US.NEM short 200 @ 105.352, stop 105.58, target 104.2, owned by pam-watch session <QCA_SESSION_ID>; 1 slot of 5 used by my half.
- reconcile: not dispatched, executor verified, watcher owns stops
- report: not dispatched — no halt, no flatten flag, no unconfirmed readback, no persistence failure; rows fold from this shard plus the executor and gate shards at the next report/EOD (`pam_ledger.py --fold`)
- halts: daily_halted false, portfolio_halted false, flatten_required false, drawdown 0.567% of peak
- entries remaining this session: window open to 1245 ET (half day).
