# Session close report — ET 2026-11-25 (pam-4-report, 21:31Z / 16:31 ET)

Role: bookkeeper, sole writer of `cloud/state/logs/DECISION_LOG.csv`. No order tools; nothing was
traded, cancelled or scheduled by this fire. Options disabled; pam-monitor schedule untouched
(Florence 2026-11-20: off by default, only the executor turns it on after a filled entry).

## 1. Transport and evidence chain (all commands from the fetched clone)

| Step | Result |
|---|---|
| `pam_state.sh --fetch-only` | `FETCHED 5fd091584787ac3a836bbf79193ab8549874b5e9 remote=5fd09158...` (tip) |
| raw batch | `cloud/state/runs/2026-11-25/2131R-close-snapshot.json`, `captured_at 2026-11-25T21:31:55+00:00` taken immediately BEFORE the oldest call; `history_start 2026-11-24T17:00:00+00:00` (covers the whole quota day); acc `<ACCOUNT_ID>` / market `100`; `sim_trade_cash_info` + `sim_trade_position_list` + `sim_trade_history_order_list` page 1 of 50 orders, `pagination.has_more=false` (1 page, complete) |
| `compliance.py --mode book --record-risk` | exit 2, `pass=false`, reject `risk_observation_not_persisted`; record `risk-aaa00b2f596316a94e7f1d99a5ba1ab6015b33e47f2934946574df9bb0d5c671.json`, snapshot sha `1613c5589c180bc475be851342908f6bff634b28eea494f45ef150d177f9a746` |
| publish both explicit paths | `PUSHED d92b63ccc578dc3b94fa7096d84ba42e02ee12e6` |
| `--fetch-only` again | `FETCHED d92b63cc... remote=d92b63cc...`; observation **and** raw snapshot verified present in the clone |
| rerun same snapshot from clone | `--mode book` exit 0, `pass=true`, `drawdown.observation_persisted=true`; `--mode report` exit 0 — both inside `valid_until 2026-11-25T21:39:55+00:00`. No `--now` used; `--risk-dir` left at the clone journal |

## 2. Broker book (raw evidence) versus strategy P&L — four separate numbers

| Quantity | Value | Source |
|---|---|---|
| Initial contest capital | **100,000.000** | `contest_initial_capital` (NOT `static_nav_basis` 99,935 — different thing) |
| Broker NAV now | **99,450.605** (`total_asset`, `balance` 99,450.605, `mv` 0, `hold` 0) | `sim_trade_cash_info` |
| Broker account return since start | **-549.395 = -0.5494%** | compliance `account_net_change_since_start` |
| Strategy / log P&L today (3 closes) | **-252.97 pf_contrib / -1.0558 R** | folded log rows, report-derived |
| Gross fill P&L today (broker position rows) | **-253.846** (TSLA -74.893, NVDA -185.658, CRWD +6.705) | `sim_trade_position_list` `profit` fields |

NAV change is **not** attributable to this strategy alone: unaccounted fills, fees, interest and
corporate actions are individually unevidenced, and this account also carries decoy wallets
(5809095 etc.) that were never touched.

Drawdown block, from `--mode report` on the SAME snapshot:

| Field | Value |
|---|---|
| `drawdown.observation_persisted` | **true** |
| Frozen daily opening NAV | **99,303.696** (2026-11-25 baseline; conflict resolved — see §6) |
| Daily net result / loss fraction | **+146.909 / 0** vs limit 0.02 → `daily_halted=false`, `daily_trip=null` |
| Maximum observed portfolio NAV | **100,055.702** (peak seeded by initial capital; unobserved intraday peaks unknown) |
| Portfolio drawdown fraction | **0.0060476014 (0.6048%)** vs limit 0.05 → `portfolio_halted=false`, `portfolio_trip=null` |
| `flatten_required` | false; `liquidity_alert` false; `open_positions` 0; `pending_orders` 0 |
| Trip evidence | no trip recorded; no halt to clear, therefore no reset authority was exercised |
| Quota day 2026-11-25 (resets 17:00 SGT = 04:00 ET, N97) | **3 unique executed order IDs** (3313026, 3313032, 3313044), `close_order_slots` 197, `executed_orders_lookback` 3 — counted by order ID, not rows or partial fills |
| Clock | `session_date_et 2026-11-25`, `entries_stop_et 1300`, `close_out_et 1345`, `entries_allowed false` (`outside_entry_window`), `flatten_due true`; blackout `open`, 0 events ≥3 stars |
| Unknown, not healthy-claimed | `verified_fees=null`, `verified_interest=null`, `corporate_action_adjustments=null`, `broker_remaining_liquidity=null`, `realized_profit=null` on every broker row |

## 3. The three trades that closed today

Entered 2026-11-23 and carried overnight (`hold_overnight=1`); all three were closed by the
date-specific 13:45 ET early-flatten deadline of this special session, so `exit_reason` is `eod`
(calendar deadline) — not `stop` (no monitor fired a stop) and not `flatten`.

| Ticker | Entry order | Fill | Stop | Exit order | Exit px | R_realized | pf_contrib |
|---|---|---|---|---|---|---|---|
| TSLA (long 7) | 3309393 | 388.46 | 354.97 | 3313032 | 377.761 | -0.3195 | -74.07 |
| NVDA (long 11) | 3309536 | 164.715 | 142.63 | 3313044 | 147.837 | -0.7642 | -185.65 |
| CRWD (short 9) | 3309394 | 205.54 | 232.20 | 3313026 | 204.795 | +0.0279 | +6.75 |

Sum R **-1.0558**; gross profit 6.75, gross loss 259.72 → **today's profit factor 0.026**,
n=3 — a sample, not a result. Derived by the report as
`R = (exit - fill) / (fill - stop)`, `pf_contrib = R × risk_realized` with `risk_realized` left at the
executor's unchanged gross. The fill is used as the entry edge because that is what the broker attests
(it reproduces the position-row gross to within rounding) and it matches the existing TTWO row
(0.8805). Using the logged plan `entry` column instead would give -0.3119 / -0.7778 / +0.0927; that
variant is recorded here and **not** substituted.

## 4. Book comparison — output of `scripts/book_compare.py --json`, as printed

```
book=strict  rows=55  closed=19  open=10  passed_no_order=0  awaiting_gate=0  rejected=24  tick_notes=2
  win_rate=36.8%  avg_R=-0.222  profit_factor=0.678  total_pf_contrib=-190.18 USD  total_R=-4.220
  (19 closed trades, INCONCLUSIVE under §2.6's 30)  gross profit=400.52  gross loss=590.70
book=loose  rows=263  closed=2  open=2  passed_no_order=9  awaiting_gate=6  rejected=92  tick_notes=152
  win_rate=100.0%  avg_R=0.345  profit_factor=n/a  total_pf_contrib=65.36 USD  total_R=0.690
  (2 closed trades, INCONCLUSIVE under §2.6's 30)  gross profit=65.36  gross loss=0.00
strict vs loose (loose minus strict): win_rate 63.2 pp, avg_R 0.567, profit_factor -0.678
```

Deduplicated by unique entry order id (the honest round count, because two rounds carry two derived
exit rows each — `3309379` LOW and `3309522` PSX, both from earlier fires, not today):

| Book | Unique closed rounds | Wins | Win rate | avg R | PF |
|---|---|---|---|---|---|
| strict | 17 | 7 | 41.2% | -0.2068 | 0.701 |
| loose | 2 | 2 | 100.0% | +0.3446 | n/a (no losers) |

Reading, quoted as written and not turned into a verdict: **both books are `INCONCLUSIVE`
(`inconclusive_below: 30`)** — strict `pf_conclusive=false`, loose `pf_conclusive=false`. Whether the
LP filter earns its keep is therefore **not yet answerable** from this log; profit factor at n=17 and
n=2 is a sample. Note also `books_allowed=strict` (N113, Florence 2026-11-21) — the loose book no
longer trades, so the loose column is history only, and the D3 amendment of 2026-11-20 that set both
books trading is no longer the live setting.

## 5. Fold result (`scripts/pam_ledger.py --fold`, run ONCE against the staged copy)

`FOLD_EXIT=0`, `APPEND (68 row(s))`, `WROTE 68 row(s) to /data/out/cloud/state/logs/DECISION_LOG.csv`
(248 → 316 rows), `skipped, not decision-log shards (1): cloud/state/runs/2026-11-25/scan_slice_2026-11-25.csv`.
Append-only verified: every previously pushed row is byte-identical and first in the file.

`LEDGER CONFLICT (N89): 7 row(s) already in DECISION_LOG.csv were folded against an executor shard
that disagrees; nothing was picked silently and no pushed row was rewritten; each conflict is resolved
by the named owner and corrected by an appended row.` Resolutions printed by the fold (verbatim):

```
key=2026-11-25T14:39:37Z / TTWO / FS-reversal / loose -> rule_ref: report wins (ownership)
key=2026-11-25T14:42:12Z / NONE /  / loose -> rule_ref / reason_if_rejected: report wins (ownership)
key=2026-11-25T14:55:35Z / NONE /  / loose -> gate_results: executor shard wins (ownership);
    reason_if_rejected + rule_ref: report wins (ownership)
key=2026-11-23T18:14:58Z / TSLA / CAT-catalyst / strict -> exit_price: log='' shard='377.761' executor
    shard wins; exit_reason: log='' shard='eod' executor shard wins; reason_if_rejected: shard text
    wins; rule_ref: log='recheck_budget_exhausted' shard='' report wins
key=2026-11-23T18:15:06Z / CRWD / FS-sideways / strict -> gate_results: shard wins; exit_price
    log='' shard='204.795' shard wins; exit_reason log='' shard='eod' shard wins;
    rule_ref log='fold_refused_shard' shard='close_out_deadline §0.2 ...' report wins
```
(the full untruncated block is preserved in `2131R-fold-output.txt` in this runs directory)

`REFUSED by pam_ledger (N89/N91): 2 shard row(s) are not foldable as written` — verbatim:

```
REFUSED 2026-11-25T15:29:55.463367+00:00 GE rule_ref=risk_state_unavailable + risk-observation-not-persisted-remote [ts_unparseable]: ts '2026-11-25T15:29:55.463367+00:00' is not a recognised time
REFUSED 2026-11-25T16:12:43.207154+00:00 CEG rule_ref=compliance_pass [ts_unparseable]: ts '2026-11-25T16:12:43.207154+00:00' is not a recognised time
```

Both were repaired as **new** rows (ts normalised to whole-second UTC, `signal_bar` ms→s, every other
field copied verbatim, the refusal cited inside the row), so the gate's GE reject and the gate's CEG
approval now exist in the log. No `DERIVED RECOMPUTE REQUIRED` was printed. No conflict was resolved by
choosing a number: the fold assigned each field to its owner.

Disclosures, because a duplicate cannot be deleted after push:
- 5 of the 68 appended rows reuse a key already present in the pushed log (`2026-11-25T14:39:37Z TTWO`;
  `2026-11-25T14:42:12Z NONE` ×2; `2026-11-25T14:55:35Z NONE` ×2; `2026-11-23T18:14:58Z TSLA`;
  `2026-11-23T18:15:06Z CRWD`). For TSLA/CRWD the two keys are entry-row vs exit-row of one round —
  only the exit row carries R, so the closed-trade count is unaffected; for the three tick dispositions
  the shard and the writer-corrected disposition share a key. Trade counts above are deduped by
  order id for exactly this reason.
- One **already-pushed** row is ragged: log line 249, `ts 2026-11-25T15:09:50Z, ticker NONE` has 22
  fields, not 23. Cited, not edited.
- The report-owned columns `R_realized`/`pf_contrib` were blank on the three fold-appended exit rows
  (blank ≠ conflicting value, so no `DERIVED RECOMPUTE REQUIRED`); they were filled before this push
  by the derived-column owner. Exactly 3 lines changed, all other lines byte-identical.

## 6. What the gate did today (reject mix, classified by `pam_ledger.py --classify-reject`)

84 rows carry ts date 2026-11-25 (81 labelled `loose`, 3 `strict`). Dispositions: **zero rows with an
order id, zero sized-and-sent** — no new entry was placed all session; the only executed order IDs in
the quota day are the three deadline closes.

| Class | Rows today |
|---|---|
| strategy (R1–R8) | **0** |
| infrastructure | **1** (`risk_state_unavailable + risk-observation-not-persisted-remote`, GE) |
| broker | **0** |
| none (tick notes / `no_candidates`) | **48** |
| unclassified | **35** |

The gate's dominant outcome was fail-closed on infrastructure, not on signal quality: from the 0945
tick onward the account carried **two conflicting persisted opening-NAV baselines** (99,303.696 from a
14:36:08Z capture vs 99,288.746 from a 14:40:39Z capture, both `baseline_eligible=true`, account <ACCOUNT_ID>,
market 100 — attributed in the shards to the two parallel leads), so `compliance` refused entries with
`risk_state_unavailable` and the leads correctly stopped dispatching. The second baseline now lives in
`cloud/state/risk_quarantine/risk-fb4ca30f4e9890acd0b3c3764d38ad5a39d9a918f519c1262154d7afbba400bb.json`
and today's frozen baseline is **99,303.696**. Nothing was edited, deleted or re-bootstrapped by this
role; review is not reset authority, and a portfolio halt (not tripped today) has no automatic reset.
The one genuinely reviewed candidate on the strict book (CEG, 11:00 tick) was refused by the executor
before sending an order because the tape had fallen through the stop level
(`stop_on_wrong_side_of_entry`) — an executor refuse, correctly recorded as
`unclassified` because that string is not in the classifier's lists.

35 of the reject rows carry prose rather than a machine code, so **the reject-class statistic for today
is weak by construction** (N114): it is reported as `unclassified` rather than defaulted to strategy.

## 7. Friction — estimates in shards vs actual broker charges (kept apart)

Shard-side estimates (estimates only, never broker charges): `risk_per_bullet` $100 gross stop risk +
`$0.99 × 3` executed-order reserve + `min(q × 0.000166, 8.30 × sell caps)` + one current full spread per
share as the slippage scenario (`stop_slippage_spreads=1.0`), e.g. the 0930B TTWO shard printed
`estimated_fees 2.988592`, `net_reward_risk 1.6616`, and labelled `risk_intended 100.00 / risk_realized
96.32` at an upper-bound quantity of 112 with spread unknown — preliminary sizing, never an approval.

Actual charges: **unknown**. `verified_fees`, `verified_interest` and `corporate_action_adjustments` are
null in this snapshot and `realized_profit` is null on every broker row, so the residual between broker
NAV and log P&L is **not** verified fees, and one full spread is a scenario, **not** an empirical
full-slippage guarantee — gaps and adverse fills can exceed $100. These controls are agent-invoked, not
a broker-side interceptor; cross-session races and unobserved NAV moves remain limitations.

## 8. Standing caveats

- **Nov 27 13:00 ET remains the working last-session mapping and is labelled provisional** until the
  organiser confirms it. Final contest valuation uses the final competition day's **regular close**, not
  after-hours fills; the weekly Friday 22:00 ET figure is a valuation convention, not permission to trade.
- Options remain disabled; no expiry trading, no reset feature, no account revival.
- Environment deviation recorded by the leads and not fixed here: bare broker tool names (`quote_cur_kline`)
  were rejected as not in the tool set; only `moomoo-mcp__*` names resolve in this harness.
- This role read the paper account with `sim_trade_*` only and never called an `account_*` tool.
