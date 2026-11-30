# tick 1300B (lead B) 2026-11-24

## transport
- fetch-only: FETCHED 2248e6d9379eef01e2faa2baef2f8bd66c21c182 = remote, mode=ff
- risk publish: PUSHED 42d40850041c18fd88d58895afa522cebe9acafc
- refetch after publish: FETCHED 42d40850041c18fd88d58895afa522cebe9acafc = remote (journal + snapshot in clone)
- final shards: pushed at the end of this tick (see below)

## clock (scripts/compliance.py --mode clock)
entries_allowed=true reason=entry_window now_et=2026-11-24T13:05:42-05:00 window 0930-1600 close_out=1545
flatten_due=false hold_overnight=true blackout status=open entries_blocked=false events=[] min_stars=3
label from scripts/wait_bar_close.py --half B: NOWAIT (latest bar closed >30 s ago) / LABEL 1300B

## slice
cloud/state/runs/2026-11-24/scan_slice_2026-11-24.csv = 120 names, half B block = 60 names via
scripts/scan_slice.py --half B --print-names

## data calls
- step 3: 60x quote_cur_kline ktype 7 num 370 autype 1 -> first 30 returned, 30 hit ret_code -11
  "rate limit exceeded, retry after 45s" (shared-login throttle); repaired in 3 rounds of 10 names with
  40-42 s backoff, all 30 succeeded. 1x quote_market_snapshot (60 names) ok.
  sim_trade_position_list + sim_trade_history_order_list (acc <ACCOUNT_ID> market 100) ok.
- step 5 HTF: 2x quote_cur_kline per candidate (daily ktype 2 num 250; H1 ktype 9 num 370; autype 1,
  no start/end) for COIN ETN NEE ELV VZ - 10 calls, all ret_code 0, no -11, no -12.

## scan (scripts/scan_slice.py)
signal_bar=1795543200000 (2026-11-24 13:00:00 ET) scanned=60 missing=0 signals=5 rejected_names=55
screened 60 / not screened 418 of 478 orderable names
sizing from the scan shard (broker tick, no re-rounding):
- COIN FS-continuation short entry=103.79 zone=[103.29,103.79] stop=104.29 target=102.47 qty=193 risk=96.50 pass=True
- ETN  FS-continuation short entry=320.8925 zone=[319.675,320.8925] stop=322.11 target=318.59 qty=77 risk=93.94 pass=True
- NEE  FS-reversal short entry=84.78 zone=[84.64,84.78] stop=84.92 target=84.3844 qty=294 risk=41.16 pass=True
- ELV  FS-reversal short entry=394.3201 zone=[393.9501,394.3201] stop=394.69 target=393.39 qty=63 risk=23.31 pass=True
- VZ   FS-reversal short entry=47.3238 zone=[47.27,47.3238] stop=47.3775 target=47.2225 qty=527 risk=30.30 pass=True

## lp_verify (scripts/lp_verify.py)
0 strict / 5 loose of 5; strict-only: 0 go to the gate, 5 dropped or deferred
every name: "no live unbreached high swing of daily/H1 intersects the signal bar or sits within 1 x ATR20 of it"
deferred_not_gated = COIN, ETN, NEE, ELV, VZ (book=loose, why=loose) - never gated under books_allowed=strict
all 5 frames returned bars (no bars=0), so no rerun was needed.

## gate (scripts/gate_batch.py --phase plan)
plan_sha256 3e84705f93488a378c2fff7150d9bebd7273dbbbf60122090f43b47ab8820b46
"gate_batch plan: 0 candidates, 0 broker calls, captured_at 2026-11-24T18:11:10.495858+00:00,
history from 2026-11-23T17:11:10.495858+00:00" --held US.NVDA,US.CRWD,US.TSLA
decide NOT run: with 0 broker calls there is no payload to feed it (same finding as 1245B);
the lead's own persisted book evidence stands in for the gate's.

## book evidence (lead-collected, raw, unedited)
snapshot cloud/state/runs/2026-11-24/1300B-book-snapshot.json snapshot_sha256 b034a29fedc4c10587eb00b852b9306963a64cdfd80264855f85ea3e7dac4857
captured_at 2026-11-24T18:11:16.277058+00:00, history_start 2026-11-23T00:00:00+00:00 (covers the
2026-11-24 quota day, which opens 2026-11-24T09:00Z); 1 history page, 27 orders, has_more=false,
every row terminal (status 4 or 5), none executed in quota day 2026-11-24 -> 0 executed orders today.
cash balance 93930.0098 / total_asset 99457.211 / max_power_long 192227.9596 / mv 2435.838
positions 3 (NOT flat, none of them half-B): NVDA long 11 @164.715, CRWD short 9 @205.54, TSLA long 7 @388.46
pending_orders 0; half B slots used 0 of 5.
compliance --mode book first run: pass=false reject risk_observation_not_persisted, risk_record_path
cloud/state/risk/risk-8bd96c78bd84ef6e57881baafc5da18483fc48010b0207e5b4d77ded0bfc1e6c.json
-> published (PUSHED 42d4085) -> refetched -> rerun of the SAME snapshot from the clone:
pass=true reject_reasons=[] drawdown: daily_loss_fraction 0.0010611 vs 0.02 limit, daily_net_pnl -105.643,
portfolio_drawdown_fraction 0.0059816 vs 0.05 limit, peak 100055.702, daily_halted=false portfolio_halted=false
flatten_required=false entry_allowed=true observation_persisted=true valid_until 2026-11-24T18:19:16.277058+00:00

## stages
- executor: not dispatched, no gate candidate reached dispatch_ready (0 strict under books_allowed=strict)
- reconcile: not dispatched, no order was placed or amended this tick, book reads confirmed directly from
  sim_trade_position_list/history_order_list; pam-watch owns the NVDA/CRWD/TSLA stops
- report: not dispatched, 0 gate candidates and no halt/flatten/unconfirmed-readback/persistence failure;
  heartbeat row 1300B_heartbeat.csv folded by the next report stage via pam_ledger.py --fold
