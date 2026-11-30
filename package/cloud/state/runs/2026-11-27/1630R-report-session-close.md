# Session close - ET 2026-11-27 (last contest session)

Written by pam-4-report at 2026-11-27T21:30:39Z (16:30 ET), after the half-day close. No order tools in
this role: nothing was placed, amended or cancelled here, and the pam-monitor schedule was not touched
(Florence 2026-11-20: OFF by default; only the executor turns it on after a filled entry).

## 1. Clock (CONTEST_CONTROL_V2)

`python3 scripts/compliance.py --mode clock` from the fetched clone, verbatim headline fields:
`session_date_et 2026-11-27`, `now_et 2026-11-27T16:30:28-05:00`, `entries_allowed false`,
`reason outside_entry_window`, `entries_stop_et 1245`, `close_out_et 1245`, `flatten_due true`,
`blackout.status open` (no >=3-star event in window). closed_dates.csv row 2026-11-27: `half_day`,
NYSE shuts 13:00 ET, entries stop with the flatten deadline. No new entry was possible or proposed.

## 2. Evidence chain (collect -> publish -> refetch -> check)

| Step | Result |
|---|---|
| fetch | `FETCHED 2371c3558f6addf6b74e7c76125490a3e7d31bb1 remote=2371c355...` (SHA equal) |
| captured_at | `2026-11-27T21:30:39+00:00`, stamped immediately BEFORE the oldest broker call |
| raw calls | `sim_trade_cash_info`, `sim_trade_position_list`, `sim_trade_history_order_list` x2 pages (acc_id <ACCOUNT_ID>, market 100 only; no `account_*` tool called) |
| history_start | `2026-11-16T00:00:00+00:00` (time_begin 1794787200000000) - before now-24h; 98 order rows, `pagination.has_more=false` on page 2 |
| snapshot | `/data/out/cloud/state/runs/2026-11-27/1630R-close-snapshot.json`, file sha256 `d966da0d3e0b8c85229671df69a990f7c3d473fd1a122241c4a5174dcb0b0be0`, script `snapshot_sha256 d70326567f1a89d598ba9a3713638671fa905d8fb5331ce281f2c7b0df820732` |
| book + record-risk | `pass false`, `reject_reasons ["risk_observation_not_persisted"]` (not a halt), record `risk-d8f765efd1d7e42e58be565f9a81a556fb60a2d70abf70813906ed030baf3b99.json` |
| publish | `sh pam_state.sh 2026-11-27 1630R-close "risk observation" cloud/state/risk cloud/state/runs/2026-11-27/1630R-close-snapshot.json` -> `PUSHED 66ce91fea204c393613c4f4ffd528879fd5390f3` (journal + that exact snapshot file, 2092 lines) |
| refetch | `FETCHED 66ce91fea204c393613c4f4ffd528879fd5390f3 remote=66ce91fe...`; clone contains both the observation and the raw snapshot |
| rerun (clone journal, same snapshot, no --record-risk, no --now) | `--mode book` exit 0 `pass true` `reject_reasons []` `drawdown.observation_persisted true`; `--mode report` exit 0 `pass true` |
| freshness | checked 21:33-21:36Z against `valid_until 2026-11-27T21:38:39+00:00` (compliance_max_age_seconds 480) |

## 3. Risk state - as returned, not smoothed

| Field | Value |
|---|---|
| drawdown.observation_persisted | `true` (observation_sha256 d8f765ef...3b99) |
| frozen daily opening NAV | `99450.605` (baseline for 2026-11-27; the script recorded it, not this report) |
| broker NAV now | `99298.732` |
| daily net result | `-151.873` USD |
| daily loss fraction | `0.0015271199...` vs limit `0.02` -> **daily halt NOT tripped** (`daily_halted false`, `daily_trip null`) |
| maximum observed portfolio NAV | `100055.702` |
| portfolio drawdown fraction | `0.0075654858...` vs limit `0.05` -> **portfolio halt NOT tripped** (`portfolio_halted false`, `portfolio_trip null`, `flatten_required false`) |
| entry_allowed (report mode) | `true`; the clock still refuses entries (`outside_entry_window`), and the session is over |
| liquidity_alert | `false`; `close_order_slots 187`; `open_positions 0`; `pending_orders 0` |
| reset policy (script text) | daily: next valid session with verified opening NAV; portfolio: no automatic reset |

Nothing was reset, edited or deleted: the journal is append-only evidence and a latched portfolio halt has
no automatic reset on rollover, NAV recovery or schedule resume (review is not reset authority).
Peak basis caveat from the script: "maximum observed broker NAV; unobserved historical intraday peaks are
unknown". 2026-11-28 is not a contest session (contest_last_session 2026-11-27), so the next verified
baseline can only come from a future valid session.

## 4. Book at close - FLAT on fresh evidence

`sim_trade_position_list`: seven rows, every one `qty 0`, `qty_avbl 0`, `mv 0`, `unrealized_profit null`
(closed round P&L only): KO +69.67, JPM -38.885, STX -29.59, NEM -40.6, COST -48.95, LIN -9.568,
NFLX -36.971 -> **-134.894 gross from fills**. `sim_trade_cash_info`: balance/total_asset 99298.732,
hold 0, mv 0, `realized_profit null` (the paper API does not return a realized figure),
max_power_long 198597.464. History: 98 order rows in 2 pages, all status 4 (terminal) or 5 (cancelled);
0 pending. Quota day 2026-11-27 (N97 reset 17:00 SGT = 04:00 ET): **13 unique executed order IDs**
(3315177,3315178,3315180,3315181,3315209,3315224,3315283,3315352,3315362,3315365,3315369,3315412,3315533);
order 3315172 (NEM entry) is status 5 with `cum_qty 0` and does not count. Count is of unique executed
order IDs, not rows or partial fills.

## 5. Books kept apart

| Measure | Value | Source |
|---|---|---|
| Contest initial capital | 100000 (NOT static_nav_basis 99935) | pam_params.csv |
| Broker NAV / account return | 99298.732 / **-0.701268%** (-701.268) | compliance book+report |
| Broker-evidenced session fills (2026-11-27) | **-134.894** gross, 1 win / 6 losses, PF 0.341, win rate 14.3% | positions + order readbacks |
| Strategy/log P&L folded today | **-75.38** total pf_contrib, 2 closed, total_R -1.07, avg_R -0.537, PF 0.00 | folded log via book_compare |
| Whole-log strict | 21 closed, PF **0.601**, avg_R -0.252, total_R -5.30, total contrib -265.56, win 33.3% | book_compare (as printed) |
| Whole-log loose | 2 closed, PF n/a (gross loss 0), avg_R 0.345, total contrib +65.36 | book_compare (as printed) |

NAV moved -151.873 today while the fills account for -134.894: the -16.979 residual is **not verified
fees** - `verified_fees`, `verified_interest`, `corporate_action_adjustments` and
`broker_remaining_liquidity` are all `null` from the script, and NAV change is not attributable to this
strategy alone. Shard friction estimates remain a pre-trade scenario: 3 x $0.99 +
min(q x $0.000166, $8.30 x sell_order_cap_count) + one full spread per share inside the $100 R1 envelope;
one full spread is an assumption, NOT an empirical full-slippage guarantee - gaps and adverse fills can
exceed $100. On today's 13 executed IDs the standing fee assumption is roughly $12.87 plus cents of
per-share sell fee, i.e. an estimate, not a broker-verified charge.

## 6. Decision-log fold (I am the only writer)

`python3 scripts/pam_ledger.py --fold --log <index copy> --shard-dir cloud/state/runs/2026-11-27` -> exit 0,
`no conflicts`, **APPEND (43 row(s))**, **17 REFUSED**, 1 shard-level ragged refusal, 1 skipped file.
The fold aborted on the authoritative log first with
`LedgerError: ts '2026-11-25T15:29:55' has no timezone, so its instant is not knowable` - the same defect
disclosed on 2026-11-26 (two pushed rows, my own 2026-11-25 repair rows, lost their `Z`). Following that
fire's precedent I folded against a THROWAWAY index copy with those two ts suffixed `Z` and appended the
43 printed rows onto the untouched pushed bytes: prefix byte-exact, log 374 -> 417 csv rows, 43 rows dated
2026-11-27, ticker stored bare/upper. The two pushed rows were NOT rewritten and no duplicate corrective
row was added; the ruling is still requested.

REFUSED lines, verbatim (the fold's own wording; I do not repair another role's shard text):

```
REFUSED by pam_ledger (N89/N91): 17 shard row(s) are not foldable as written. The report must print this line in the session report; it may not drop the row quietly.
  REFUSED 2026-11-27T15:11:57.191138+00:00 NFLX rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-27T15:11:57.191138+00:00' is not a recognised time
  REFUSED 2026-11-27T15:11:57.191138+00:00 KO rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-27T15:11:57.191138+00:00' is not a recognised time
  REFUSED 2026-11-27T15:11:57.191138+00:00 JPM rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-27T15:11:57.191138+00:00' is not a recognised time
  REFUSED 2026-11-27T15:11:57.191138+00:00 STX rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-27T15:11:57.191138+00:00' is not a recognised time
  REFUSED 2026-11-27T15:10:39.462153+00:00 C rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-27T15:10:39.462153+00:00' is not a recognised time
  REFUSED 2026-11-27T15:10:39.462153+00:00 NEM rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-27T15:10:39.462153+00:00' is not a recognised time
  REFUSED 2026-11-27T10:13:10-05:00 STX rule_ref= [stop_without_monitor_session]: exit_reason=stop claims a monitor fired it; the shard must name that monitor session id
  REFUSED 2026-11-27T16:02:41.607469+00:00 LIN rule_ref=R1 [ts_unparseable]: ts '2026-11-27T16:02:41.607469+00:00' is not a recognised time
  REFUSED 2026-11-27T16:23:46.449504+00:00 COST rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-27T16:23:46.449504+00:00' is not a recognised time
  REFUSED 2026-11-27T16:31:56.225748+00:00 LIN rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-27T16:31:56.225748+00:00' is not a recognised time
  REFUSED 2026-11-27T11:34:41-05:00 NEM rule_ref= [stop_without_monitor_session]: exit_reason=stop claims a monitor fired it; the shard must name that monitor session id
  REFUSED 2026-11-27T17:17:13.387784+00:00 CMI rule_ref=entry_drift_beyond_collar [ts_unparseable]: ts '2026-11-27T17:17:13.387784+00:00' is not a recognised time
  REFUSED 2026-11-27T15:15:43.187444+00:00 JPM rule_ref=R6 + R1 + R8 [ts_unparseable]: ts '2026-11-27T15:15:43.187444+00:00' is not a recognised time
  REFUSED 2026-11-27T15:16:02.796956+00:00 KO rule_ref=evidence_unavailable [ts_unparseable]: ts '2026-11-27T15:16:02.796956+00:00' is not a recognised time
  REFUSED 2026-11-27T15:15:12.673754+00:00 NFLX rule_ref=R6 + R1 + R8 [ts_unparseable]: ts '2026-11-27T15:15:12.673754+00:00' is not a recognised time
  REFUSED 2026-11-27T15:14:54.255418+00:00 STX rule_ref=R6 + R1 + R8 [ts_unparseable]: ts '2026-11-27T15:14:54.255418+00:00' is not a recognised time
  REFUSED 2026-11-27T15:13:38.126993+00:00 NEM rule_ref=R6 [ts_unparseable]: ts '2026-11-27T15:13:38.126993+00:00' is not a recognised time
  REFUSED cloud/state/runs/2026-11-27/1000A_KO-entry.csv [shard_row_ragged]: line 2 has 22 fields, not 23 - it was never a 23-column row and the fold will not guess which columns its prose occupies
```

Consequence, stated rather than hidden: 15 of the 17 refusals are `ts_unparseable` because the shard wrote
microseconds (`...T15:11:57.191138+00:00`); two are `stop_without_monitor_session`, which a 23-column
shard structurally cannot satisfy (the contract has no monitor_session_id column); one whole shard
(`1000A_KO-entry.csv`) is 22-column. So the gate PASS rows for JPM/KO/NFLX/STX/C/LIN/COST, the
`symbol_already_open_or_pending_reconcile_first` rejections, `evidence_unavailable`, CMI
`entry_drift_beyond_collar`, the STX and NEM stop exits, the KO round and the COST exit are NOT in the
log. This role will not rewrite them: the shard owners re-issue (or the ledger vocabulary is amended),
and re-folding a shard that has already been pushed is forbidden, so the fix must come as new rows.

### Columns I own and filled

The fold left `R_realized`/`pf_contrib` empty on every row. Filled from the row's own (winning) prices and
the unchanged gross `risk_realized`, never from `risk_intended`:

- JPM (short 77, fill 322.51, exit 323.01, gross 60.22): pf_contrib **-38.50**, R_realized **-0.6393**
- NFLX (short 179, fill 60.466, exit 60.672, gross 84.85, `exit_reason eod`): pf_contrib **-36.88**, R_realized **-0.4346**
- LIN (short 46, fill 530.53, exit 530.73): the executor's `risk_realized` is BLANK in its only exit row, so
  R_realized is left BLANK - `dashboard.is_closed` therefore does not count it and today's log PF omits
  that loss. Broker-evidenced it is -9.568. No denominator invented.

## 7. Reject mix

`--classify-reject` (the single sanctioned classifier), on the 43 rows folded for 2026-11-27:
**none 42, unclassified 1** - the one unclassified row is the 17:51:30Z FLATTEN note
(`rule_ref close_out_deadline §0.2 (2026-11-27 special half session flatten 1245 ET)`), which is a
risk-reducing fire, not a reject. So the folded log shows 38 `NO CANDIDATES THIS TICK` notes and no
filed gate rejection for this session - because every gate reject/PASS row today is in the refused set.
Classifying those 17 refused rows for the record (not as log rows): strategy 5 (four
`symbol_already_open_or_pending_reconcile_first`, one `stop_on_wrong_side_of_entry|stop_inside_tick`),
none 2 (the two monitor-session stops), unclassified 10 (seven gate PASS rows plus `evidence_unavailable`,
`CMI entry_drift_beyond_collar`, one gate row).

## 8. Book comparison - as printed (§12.1)

`python3 scripts/book_compare.py --log <folded log> --json --out /data/out/2026-11-27/book_compare.json`,
whole log, rows=416, `inconclusive_below 30`:

- strict: rows=62 closed=21 open=13 passed_no_order=0 awaiting_gate=0 rejected=24 tick_note=4 win_rate=33.3%
  wins=7 avg_R=-0.252 total_R=-5.30 profit_factor=**0.601** total_pf_contrib=**-265.56**
  gross_profit=400.52 gross_loss=666.08 rejects_without_known_code=8
  top reject reasons: event_blackout 9, entry_drift_beyond_collar 4, incomplete_or_invalid_evidence 3,
  broker_untradeable 2, not_an_eligible_stock 2, risk-observation-not-persisted-remote 2,
  risk_observation_not_persisted 2, stop_on_wrong_side_of_entry 2, fee_aware_sizing_or_book_limit 1,
  stop_inside_tick 1
- loose: rows=316 closed=2 open=2 passed_no_order=9 awaiting_gate=6 rejected=92 tick_note=243 win_rate=100.0%
  avg_R=0.345 total_R=0.690 profit_factor=**n/a** total_pf_contrib=+65.36 gross_profit=65.36 gross_loss=0.0
- comparison (loose minus strict): win_rate +66.7 pp, avg_R +0.597, profit_factor -0.601;
  `strict_conclusive false`, `loose_conclusive false`

Session slice (`--since 2026-11-27`, 43 rows kept, 373 outside): strict closed=2 open=3 rejected=0
tick_note=0 PF 0.00 avg_R -0.537 total_R -1.07 contrib -75.38; loose closed=0 tick_note=38, and the script
prints `comparison.note: one book has no closed trades yet, so there is nothing to difference`.

Reading, as written: both arms are **INCONCLUSIVE** (21 and 2 closed trades against the 30 floor), so
neither profit factor is a result; the loose arm has stopped trading entirely under
`books_allowed=strict` (N113, Florence 2026-11-21), so the loose column is history and whether the LP
filter earns its keep is not answerable from this sample. Only `scripts/lp_verify.py` may write
`book=strict`; this report changed no book label (38 of today's rows arrive labelled `loose` as a shard
default, not a permission).

## 9. Today's rounds, broker-evidenced (separate from the log, because the log is incomplete)

| Ticker | Direction | Qty | Entry fill | Exit | Exit reason | Gross $ | Gross R filed | R |
|---|---|---|---|---|---|---|---|---|
| KO | long | 255 | 97.167 | 97.44 | target | +69.67 | shard ragged | n/a |
| JPM | short | 77 | 322.505 | 323.01 | monitored stop | -38.885 | 60.22 | -0.6457 |
| STX | short | 11 | 488.06 | 490.75 | monitored stop | -29.59 | 49.56 | -0.5971 |
| NEM | short | 200 | 105.352 | 105.555 | monitored stop | -40.60 | 45.60 | -0.8904 |
| COST | short | 22 | 1093.93 | 1096.155 | monitored stop | -48.95 | 17.88 | -2.7377 |
| LIN | short | 46 | 530.525 | 530.733 | monitored stop | -9.568 | blank | n/a |
| NFLX | short | 179 | 60.466 | 60.672 | calendar deadline (1245 flatten) | -36.971 | 84.85 | -0.4357 |

Net -134.894 on 7 rounds, 1 winner; PF 69.67/204.564 = 0.341; sum of the computable R = -5.51 (COST's -2.74
is an artefact of a $17.88 gross stop risk on a 22-share high-priced short, which is what fee-aware sizing
produces - it is not a data error). The 12:47 ET FLATTEN fire and the 12:45 watch flattens left the book
flat: no position survived the close, and nothing was carried into 2026-11-28 (a half day closed at 13:00
ET with no contest session on Nov 28).

## 10. Terms and disclosures carried forward

- Final contest valuation uses the final competition day's REGULAR close, not after-hours fills. Nov 27
  13:00 ET as the last-session mapping remains PROVISIONAL until the organiser confirms it and conflicts
  with closed_dates.csv (entries stop / flatten 1245); cited, not reconciled by this role.
- Weekly Friday 22:00 ET is a valuation convention, not permission to trade. Options remain disabled;
  no expiry trading, no feature or journal resets, no account revival (<ACCOUNT_ID> paper only, read with
  `sim_trade_*`).
- Pre-existing log defects cited, not repaired: one 22-column pushed row at csv index 248
  (2026-11-25T15:09:50Z) and the two naive-ts rows above.
- Strategy drawdown (log P&L) is kept separate from broker NAV drawdown (99298.732 vs peak 100055.702);
  one is not evidence of the other.
