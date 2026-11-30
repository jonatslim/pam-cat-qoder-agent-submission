# Session close — ET date 2026-11-24 (pam-4-report, 21:55Z / 16:55 ET)

CONTEST_CONTROL_V2. Account <ACCOUNT_ID> "Moomoo x Qoder AI Paper Trading Agent Challenge", market 100,
`sim_trade_*` only — no `account_*` call was made this fire. No order tools, no entry, no trade.
Options/ETFs disabled; the pam-monitor schedule was not touched.

## 1. Transport and evidence chain (ground rule 15)

| step | result |
|---|---|
| fetch (open) | `FETCHED 3341f903… == remote` (previous observation commit), work in `/data/clone` |
| collect 21:31 batch | `captured_at 2026-11-24T21:30:45.164+00:00` set BEFORE the oldest call; cash + positions + history pages 50+31, `has_more=false`; `history_start 2025-11-16T00:00:00+00:00` |
| snapshot 1 | `cloud/state/runs/2026-11-24/report-close-2131-snapshot.json`, file sha256 `9a8b2a32957de63ed10703e85a021798df56b535bfadd94ad3019d2432a1d106`, script `snapshot_sha256 eb23df9cbb4364462a3e55208e081117b18d0005bef9873cf81411a7b5f518d7` |
| `--mode book --record-risk` (pre-publish) | exit 2, `pass false`, `reject_reasons ["risk_observation_not_persisted"]` — an unpersisted observation, not a halt |
| publish | `PUSHED 3341f903…` (journal dir + the exact snapshot filename, one invocation) |
| refetch | `FETCHED 3341f903… == remote`, observation + snapshot present in clone |
| re-check same snapshot | exit 0, `pass true`, `observation_persisted true` |

Second batch (this close, because the 21:31 evidence had aged past `compliance_max_age_seconds=480`):

| step | result |
|---|---|
| collect | `captured_at 2026-11-24T21:48:19.422292+00:00` before the oldest call; `sim_trade_cash_info` + `sim_trade_position_list` + `sim_trade_history_order_list` pages 50 + 31 (81 unique order IDs) through `has_more=false`, acc <ACCOUNT_ID> / market 100 |
| fidelity check of my transcription | compared with the pushed 21:31 snapshot: 81 IDs both sides, 0 missing, 0 extra, 0 field differences |
| snapshot 2 | `cloud/state/runs/2026-11-24/close-2148-snapshot.json`, script `snapshot_sha256 0a393e64b494a285e7a000d48e2a39d9fe3a91975e7819d2bf55f77ce9f847fe` |
| `--mode book --record-risk` | exit 2 `risk_observation_not_persisted`; observation `risk-79cc547ab35e7156ca2e5ff0c63e12ae9c6aa1e0882278bc1b54f3cd33e8d6b0.json`, `valid_until 2026-11-24T21:56:19.422292+00:00` |
| publish | `PUSHED b5c459d4f32aed8955c813077cf06252627bdb6b` (journal + exact snapshot filename) |
| refetch | `FETCHED b5c459d4f32aed8955c813077cf06252627bdb6b remote=b5c459d4…` (equal), snapshot sha matched staging |
| `--mode book` on the clone copy | exit 0, `pass true`, `drawdown.observation_persisted true`, `reject_reasons []` |
| `--mode report` on the SAME snapshot | exit 0, `pass true`, `reject_reasons []`, `observation_sha256 79cc547a…` — full JSON in `close-2148-report-mode.json` |

## 2. Clock and blackout (compliance --mode clock/report)

`now_et 2026-11-24T16:52:56-05:00`, `session_date_et 2026-11-24`, `entries_allowed false`,
`reason outside_entry_window`, `entries_stop_et 1600`, `close_out_et 1545`, `flatten_due false`,
`hold_overnight true` (N126 staged switch — ordinary session, no forced flatten). Blackout
`status open`, `events []`, `entries_blocked false`, `min_stars 3`, `window_minutes 15`.
No new entry was possible or attempted; risk-reducing duty only, and none was required.

## 3. Book, NAV and halts (`--mode report`, same 21:48 snapshot)

| item | value |
|---|---|
| broker NAV | 99,516.452 |
| frozen daily opening NAV | 99,562.854 (verified baseline present; `baseline_eligible false` on this observation) |
| daily net P&L | −46.402 |
| daily loss fraction / limit | 0.00046606 / 0.02 → `daily_halted false`, `daily_trip null` |
| maximum observed broker NAV (peak seeded by initial capital) | 100,055.702 |
| portfolio drawdown fraction / limit | 0.00538950 / 0.05 → `portfolio_halted false`, `portfolio_trip null` |
| `flatten_required` | false |
| `liquidity_alert` | false |
| `drawdown.observation_persisted` | **true** (`79cc547a…`) |
| positions | 3 open: US.NVDA +11 @164.715 (cur 153.735, −120.78), US.CRWD −9 @205.54 (cur 210.00, −40.14), US.TSLA +7 @388.46 (cur 384.12, −30.38); TTWO and DASH rows at qty 0 with realized +88.2 / −79.05 |
| pending orders | 0 |
| close_order_slots | 196 |
| quota day / executed orders | 2026-11-24 (resets 17:00 SGT = 04:00 ET) / `executed_orders_lookback 4` unique executed order IDs: 3311247, 3311293, 3311366, 3311378 |
| margin estimates | initial IM 3,323.9625, MM 2,696.97, headroom 96,819.482 (script estimates, not broker-verified) |

Both halts are clear, so no reconciliation flatten was ordered; the book is deliberately carried
overnight under `hold_overnight=1`. Neither halt is latched, so no manual review is owed by this close.

## 4. Four different money numbers, kept apart

| measure | value | basis |
|---|---|---|
| initial capital | 100,000 | `contest_initial_capital` (NOT `static_nav_basis` 99,935) |
| broker NAV / account return since start | 99,516.452 / −0.483548 % (`account_net_change_since_start −483.548`) | broker cash read, all activity on this account, not only this strategy |
| strategy/log realized P&L, contest life | +128.15 gross pf_contrib (strict +62.79 over 16 closed rounds, loose +65.36 over 2 closed rounds) | folded `DECISION_LOG.csv`, unchanged gross `risk_realized` |
| today's closed rounds | +9.15 net (TTWO +88.20, DASH −79.05) | 2 closed rounds |
| open-position mark-to-market today | −191.30 (NVDA −120.78, CRWD −40.14, TSLA −30.38) | broker positions, unrealized |
| verified fees / interest / corporate actions | **null / unknown** | the paper feed exposes no per-order fee line; `corporate_action_adjustments null` |

The residual −483.548 (broker) − +128.15 (log closed rounds) = −611.698 is **not** verified fees: it is
open-position unrealized MTM, probe/diagnostic orders that never became logged strategy rounds, and any
unobservable simulated charges. It is reported as unattributed, not explained away.

Friction **estimates** from the executor shards (scenario, not empirical guarantee, not broker charges):
DASH `estimated_fees 2.990418`, `friction_order_reserve 3`, `gross_stop_risk 75.645`,
`estimated_total_loss 99.545418`, `net_target_reward 22.224582`, `net_reward_risk 0.22326072`,
`friction_spread_used 0.19` (basis: "Conservative pre-trade estimate; not verified realized charges").
TTWO `friction {}` — the executor recorded no estimate, only `friction_spread_used 0.46`. Actual charges:
unknown (above).

## 5. Fold (N89/N91) — `python3 scripts/pam_ledger.py --fold`

Folded `cloud/state/runs/2026-11-24` (55 shards) plus one repair shard
(`close-2131-repair.csv`) built for the rows that could not fold as written. Verbatim outcome:

```
no conflicts
REFUSED by pam_ledger (N89/N91): 18 shard row(s) are not foldable as written. The report must print this line in the session report; it may not drop the row quietly.
APPEND (55 row(s)):
WROTE 55 row(s) to /data/out/cloud/state/logs/DECISION_LOG.csv
before bytes 204863 after 230828 append_only True
rows 229
bad_len []
skipped, not decision-log shards (1): cloud/state/runs/2026-11-24/scan_slice_2026-11-24.csv
```

Full verbatim REFUSED block (17 originals + 3 ragged files + the one row I had to place by hand) is in
`close-2131-fold-output.txt`; summary of the codes: `[ts_unparseable]` ×17 (source shards wrote
microsecond-offset ISO `2026-11-24T15:15:10.039505+00:00` instead of canonical `…Z`),
`[shard_row_ragged]` ×3 (`1000B-DHR-tick.csv`, `1515-exec.csv`, `1555-DASH-watch-exit.csv` — line 2 has
22 fields, not 23), and:

```
  REFUSED 2026-11-24T20:31:17Z DASH rule_ref=fold_gap_repair_from_1515-exec.csv_and_1555-DASH-watch-exit.csv;classify_exit=stop [stop_without_monitor_session]: exit_reason=stop claims a monitor fired it; the shard must name that monitor session id
```

Ledger after the fold and the direct append: **230 rows**, 56 rows on 2026-11-24 (the pushed journal now carries 231 rows / 57 today, the extra row being this fire's `session_close_report` row), all 23
fields, append-only re-verified after the direct append (`append_only True`, 231,035 → 231,925 bytes),
0 duplicate (ts,ticker) keys. `DERIVED RECOMPUTE REQUIRED` was not printed; no derived value had to be
recomputed. No `LEDGER CONFLICT` was printed — the fold reported "no conflicts".

Direct append (1 row, mine to own): the DASH closed round, `exit_reason=stop`, `risk_realized 54.25`,
`R_realized −1.4571`, `pf_contrib −79.05`, monitor session `<QCA_SESSION_ID>` cited in the row
text. It was placed by hand only because the §4 23-column contract has no `monitor_session_id` column,
so no 23-column shard can ever fold a `stop` exit (`pam_ledger.py:735` reads
`shard.get("monitor_session_id", MISSING)`; an extra header trips `shard_header_mismatch`). The prices in
it are the executor's unchanged values (159.95 in, 159.44 out) — I invented no number.

Disclosed discrepancy, not rewritten: the folded TTWO exit row carries `exit_reason=flatten` while its
own `rule_ref` says `classify_exit=target`. Cause is the same structural gap —
`pam_ledger.py:718,730` "Direction is read from the shard and defaults to long", and the 23-column
contract has no `direction` column, so a short target fill (223.5 in, 222.1 against target 222.45) is
evaluated as a long and falls to `flatten`. Evidence in the row itself is unambiguous (short entry
"market entry short x63", target leg fired by monitor session `<QCA_SESSION_ID>`), so the
mechanism was a target; `R_realized 0.8805` and `pf_contrib 88.2` are unaffected. Left as written for
the executor to re-emit with the missing fields rather than silently edited by me.

## 6. Today's closed rounds

| ts (Z) | ticker | dir | qty | entry | fill | exit fill | planned stop | planned target | exit_reason | risk_realized | R_realized | pf_contrib |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-11-24T18:57:48Z | TTWO | short | 63 | 224.15 | 223.5 (3311247) | 222.1 (3311293) | 225.09 | 222.45 | flatten (evidence = target, see §5) | 100.17 | +0.8805 | +88.20 |
| 2026-11-24T20:31:17Z | DASH | long | 155 | 159.87 | 159.95 (3311366) | 159.44 (3311378) | 159.52 | 160.50 | stop | 54.25 | −1.4571 | −79.05 |

Denominator note (carried from the repair shard): TTWO `risk_realized` is the report's derivation
abs(223.5 − 225.09) × 63 = 100.17 from raw broker order 3311247, while DASH uses the executor shard's
planned-entry-vs-stop basis 54.25. The two R figures are therefore not on one denominator convention and
are reported as such.

Session totals from the folded log, unchanged gross `risk_realized`:
**sum R_realized −0.5766**, **sum pf_contrib +9.15**, **profit factor 88.20 / 79.05 = 1.1157**
(book_compare prints 1.116), win rate 50 %, **2 closed trades**. `inconclusive_below = 30`, so this
profit factor is a **sample, not a result**.

## 7. Reject mix and gate behaviour (folded log, since 2026-11-24)

56 rows today: 34 book=loose tick notes (`no_candidates` ×33, `no_strict_candidates` ×1 — lp_verify found
0 strict of the candidates the scanner produced, and with `books_allowed=strict` nothing reached the
gate), 22 book=strict rows: 2 closed, 1 open/awaiting readback (the entry row for a round still live),
19 rejects.

`book_compare.py --since 2026-11-24` reject breakdown, as printed:
`event_blackout 9, entry_drift_beyond_collar 4, incomplete_or_invalid_evidence 3, broker_untradeable 2,
not_an_eligible_stock 2, fee_aware_sizing_or_book_limit 1, risk-observation-not-persisted-remote 1,
risk_observation_not_persisted 1, stop_inside_tick 1, stop_on_wrong_side_of_entry 1` — and
`rejects_without_known_code: 5` (add the codes to REASON_CODES rather than letting them vanish).
The drift collar (N125, `entry_max_drift_atr 0.5`) refused DHR, RTX and AMD-class entries; the
`risk_observation_not_persisted`/`incomplete_or_invalid_evidence` rejects are the gate refusing to
approve against stale or unpersisted evidence — refusals to record, not losses.

## 8. Book comparison (§12.1) — `python3 scripts/book_compare.py`

Since 2026-11-24 (`--json --out /data/out/2026-11-24/book_compare.json`): `rows 56`, `note
"--since 2026-11-24: 56 rows kept, 174 outside the window or unparseable"`.

```
book=strict  rows=22  closed=2  open=1  passed_no_order=0  awaiting_gate=0  rejected=19  tick_notes=0
  win_rate=50.0%  avg_R=-0.288  profit_factor=1.116  total_pf_contrib=9.15 USD  total_R=-0.58
  (2 closed trades, INCONCLUSIVE under §2.6's 30; pf_conclusive false)
  gross profit=88.20 USD  gross loss=79.05 USD
book=loose   rows=34  closed=0  open=0  passed_no_order=0  awaiting_gate=0  rejected=0  tick_notes=34
  profit_factor=n/a  (no closed trades: with books_allowed=strict the loose book did not trade)
comparison: "one book has no closed trades yet, so there is nothing to difference"
```

Full-history table for context, exactly as printed:

```
Book comparison from /data/out/cloud/state/logs/DECISION_LOG.csv (230 rows)

book=strict  rows=48  closed=16  open=10  passed_no_order=0  awaiting_gate=0  rejected=21  tick_notes=1
  win_rate=37.5%  avg_R=-0.198  profit_factor=1.190  total_pf_contrib=62.79 USD  total_R=-3.170  (16 closed trades, INCONCLUSIVE under §2.6's 30)
  gross profit=393.77 USD  gross loss=330.98 USD
  rejects by reason: event_blackout=9, entry_drift_beyond_collar=4, incomplete_or_invalid_evidence=3, broker_untradeable=2, not_an_eligible_stock=2, fee_aware_sizing_or_book_limit=1, risk-observation-not-persisted-remote=1, risk_observation_not_persisted=1, stop_inside_tick=1, stop_on_wrong_side_of_entry=1
  rejects with no known code: 7 (add the code to REASON_CODES rather than letting it vanish)

book=loose  rows=182  closed=2  open=2  passed_no_order=9  awaiting_gate=6  rejected=74  tick_notes=89
  win_rate=100.0%  avg_R=0.345  profit_factor=n/a  total_pf_contrib=65.36 USD  total_R=0.690  (2 closed trades, INCONCLUSIVE under §2.6's 30)
  gross profit=65.36 USD  gross loss=0.00 USD
  rejects by reason: strict_equity_allowlist_required=48, outside_shortlist_cut=25, stale_or_breached_signal=13, gate_attempt_budget_exhausted=7, evidence-validity-window=4, degraded_bullet=3, broker_cash_buffer=1, duplicate_exposure=1, entry_above_market=1, fee_aware_sizing_or_book_limit=1, incomplete_or_invalid_evidence=1, lp_breached=1, risk-observation-not-persisted-remote=1
  rejects with no known code: 2 (add the code to REASON_CODES rather than letting it vanish)

strict vs loose (loose minus strict): win_rate 62.5 pp, avg_R 0.543, profit_factor -1.190
```

Both books are far under `dashboard.INCONCLUSIVE_N = 30` closed trades, so no statement about whether
the LP filter earns its keep is supportable yet; the comparison is reported as printed, inconclusive.

## 9. Open items carried into 2026-11-25

- Book carries 3 open positions under `hold_overnight=1`; their stops/targets belong to the pam-watch
  sessions, not to this fire. 0 resting orders of ours.
- Unknown: `broker_remaining_liquidity null`, `verified_fees null`, `verified_interest null`,
  `corporate_action_adjustments null`.
- Structural gaps for the owner of `pam_ledger.py` (not mine to change): the 23-column shard contract
  carries no `direction` and no `monitor_session_id`, so a short target exit is mislabelled `flatten`
  and a monitor-fired `stop` cannot fold at all (§5).
- 2026-11-25 is `early_flatten` (1300/1345 per `closed_dates.csv`); 2026-11-26 closed; 2026-11-27
  half_day 1245, and Nov 27 13:00 ET remains the working last-session mapping, labelled provisional
  until the organiser confirms it.
- Contest valuation convention: final competition day's **regular close**, not after-hours fills; the
  weekly Friday 22:00 ET valuation is a separate convention, not permission to trade then.
