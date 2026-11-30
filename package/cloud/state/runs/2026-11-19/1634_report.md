# pam-4-report — session close, ET 2026-11-19

Written 2026-11-19T21:34Z (16:34 ET). Role: bookkeeper and sole writer of
`cloud/state/logs/DECISION_LOG.csv`. No order tools were used and none were needed: this fire placed,
amended and cancelled nothing.

## 1. Clock and state of the session

`python3 scripts/compliance.py --mode clock` (fetched clone, 16:30:19 ET): `session_date_et 2026-11-19`,
`entries_allowed false`, `reason outside_entry_window`, `entries_stop_et 1530`, `close_out_et 1545`,
`flatten_due true`, exit 2. Blackout `status open`, `events []`, `entries_blocked false`. The session is
over for entry purposes; only reporting and risk-reducing management remained, and the book was already flat.

## 2. Fold of today's shards

`python3 scripts/pam_ledger.py --fold --log cloud/state/logs/DECISION_LOG.csv --shard-dir cloud/state/runs/2026-11-19`
→ **no conflicts**, **APPEND (7 row(s))**, all 7 appended (log 92 → 99 data rows). Re-fold with `--write`
against the staged log returned **APPEND (0 row(s))**, i.e. every appended row is already in canonical form
and re-publishing is a no-op, as the skill requires.

Verbatim, as printed by the fold:

```
  REFUSED cloud/state/runs/2026-11-19/1030_gate.csv [shard_row_ragged]: line 2 has 17 fields, not 23 — it was never a 23-column row and the fold will not guess which columns its prose occupies
skipped, not decision-log shards (3): cloud/state/runs/2026-11-19/1030_scan_slice.csv, cloud/state/runs/2026-11-19/scan_slice_2026-11-19.csv, cloud/state/runs/2026-11-19/scan_slice_2026-11-19_full60.csv
```

No `LEDGER CONFLICT` line was printed. `1030_gate.csv` remains unfolded and uncounted — its 17-field row 2
is lost to the audit trail unless its owner re-issues it as a 23-column shard. I did not guess its columns.

## 3. Evidence chain (collect → publish → refetch → check)

All reads via `sim_trade_*` only, `acc_id <ACCOUNT_ID>`, `market 100`. No `account_*` tool was called.

| Attempt | captured_at | Result |
|---|---|---|
| 1 | 2026-11-19T21:31:15+00:00 | `--mode book --record-risk` exit 2, `pass false`, reject `risk_observation_not_persisted` (pre-publish, not a halt). Observation `risk-153dc572…` + snapshot `pam4-213115-close-book-snapshot.json` pushed → `PUSHED 1314fb5b`. Refetch `FETCHED 1314fb5b == remote`. Post-publish re-check at 21:32:22 **expired** against `valid_until 21:32:15`: `incomplete_or_invalid_evidence: stale or future broker snapshot`, exit 2, book and report alike. |
| 2 | 2026-11-19T21:32:40+00:00 | Full re-collect, snapshot `pam4-213240-closeb-snapshot.json` (sha256 `2a8dbeb918ff6d5ece5cb0d40403738f1e89a473d99e75998915c8fc9dedce41`), record exit 2 pre-publish, push `PUSHED 8c3f8bba`, refetch `FETCHED 8c3f8bba == remote`, re-check **21:33:04, inside `valid_until 21:33:40`**: `--mode report` **exit 0, pass true**, `drawdown.observation_persisted true`, observation `risk-d668af40c0f9fefba82d3d25d49f0f071965c41b7c76a1143a6c9b7b9c4cace0`. |

Both observations and both raw snapshots are in the remote clone; neither was edited after publication, and
attempt 2 is a new complete batch rather than a reuse of expired evidence. `--now` was never supplied.
Two of three attempts used; no entry was ever at stake, so the third stays unused.

## 4. Post-publish report-mode book (the only NAV this section quotes)

- `nav 100041.536`; **frozen daily opening NAV `100041.536`**; `daily_net_pnl 0.000`;
  `daily_loss_fraction 0` vs limit `0.02`; `daily_halted false`; `daily_trip null`
- `portfolio_peak_nav 100041.536`; `portfolio_drawdown_fraction 0` vs limit `0.05`; `portfolio_halted false`;
  `portfolio_trip null`; `peak_basis: maximum observed broker NAV; unobserved historical intraday peaks are unknown`
- `flatten_required false`; `liquidity_alert false`; `open_positions 0`; `open_symbols []`; `pending_orders 0`
- `close_order_slots 200`; `executed_orders_lookback 0` for `quota_day 2026-11-19`; `baseline_eligible true`
- `corporate_action_adjustments null`; `broker_remaining_liquidity null`; `verified_fees null`;
  `verified_interest null`

The daily opening NAV was already frozen earlier in this session by a qualifying baseline, so this fire
recorded an observation against it rather than re-baselining. No missing baseline here: it exists, is
verified, and the post-publish check persisted — which is what permits the flat-at-close statement in §11.

## 5. Capital, broker NAV, strategy log and gross fills — four different numbers

| Measure | Value | Basis |
|---|---|---|
| Contest initial capital | **$100,000.00** | `pam_params.csv` `contest_initial_capital`. NOT `static_nav_basis 99935`, an R3/R8 sizing input only |
| Broker NAV now | **$100,041.536** | `sim_trade_cash_info` `total_asset`, identical across both batches |
| Broker account return since start | **+$41.536 / +0.04153600%** | compliance `account_net_change_since_start`, `account_return_since_start_pct`. Not all of it is this strategy |
| Strategy/log P&L (Σ `pf_contrib`, closed) | **+$65.36** | 2 closed trades, both booked ET 2026-11-18; keyed off entry **as sized** |
| Gross fill P&L, venue fills, equities | **+$110.162** | WMT short 158 × (127.435 fill − 126.82 cover) = +97.170; META long 56 × (615.472 − 615.240) = +12.992 |

Why the log says 65.36 and the fills say 110.162: the WMT **entry filled at 127.435 against a 127.15
as-sized entry** (a sell limit filled favourably above its price), and `R_realized`/`pf_contrib` are defined
on the as-sized entry. `risk_realized` stays gross (WMT 99.54, META 80.08, Σ 179.62) — friction never entered
those columns.

Reconciliation to broker NAV, offered as arithmetic and **not as verified charges**: equity gross fills
+110.162; the pre-policy ET 2026-11-17 SPXW option probe closed 6.10 → 5.50, i.e. **−60.00** assuming a
$1/point × 100 multiplier (assumption, not evidence); identifiable total **+50.162** against the broker's
**+41.536** leaves **−8.626 unexplained**. The params' own fee assumption (6 executed IDs × $0.99 plus
per-share sell fees ≈ $5.98) would still leave ≈ −2.65. `verified_fees` and `verified_interest` are null, so
**no part of this residual is booked as a fee, and a residual is not a fee**.

## 6. Executed-order count per quota day (N97: resets 17:00 SGT = 04:00 ET)

Unique executed (filled) order **IDs**, not rows and not fills:

- **Quota day 2026-11-19: 0.** Matches the script (`executed_orders_lookback 0`, `close_order_slots 200`).
  The only order created inside this window (`3301097`, DOC orderability probe, 09:26 ET) was cancelled
  unfilled with `cum_qty 0`, and unfilled cancels do not count.
- Quota day 2026-11-18: **4** — `3299772`, `3299774` (WMT), `3299822`, `3299828` (META).
- Quota day 2026-11-17: **2** — `3296204`, `3296313` (SPXW option probes, pre-dating the options-disable
  policy; retained as pushed history, not rewritten).
- Ceiling 200 per quota day; today's usage 0/200. No reservation was outstanding at the close.

## 7. Book comparison — `scripts/book_compare.py` output as printed

```
Book comparison from /data/out/cloud/state/logs/DECISION_LOG.csv (99 rows, --since 2026-11-17)

book=strict  rows=0  closed=0  open=0  passed_no_order=0  awaiting_gate=0  rejected=0  tick_notes=0
  win_rate=n/a  avg_R=n/a  profit_factor=n/a  total_pf_contrib=0.00 USD  total_R=0.000  (0 closed trades, INCONCLUSIVE under §2.6's 30)
  gross profit=0.00 USD  gross loss=0.00 USD
  rejects by reason: none
  no rows carry this book yet

book=loose  rows=99  closed=2  open=0  passed_no_order=8  awaiting_gate=6  rejected=71  tick_notes=12
  win_rate=100.0%  avg_R=0.345  profit_factor=n/a  total_pf_contrib=65.36 USD  total_R=0.690  (2 closed trades, INCONCLUSIVE under §2.6's 30)
  gross profit=65.36 USD  gross loss=0.00 USD
  rejects by reason: strict_equity_allowlist_required=48, outside_shortlist_cut=25, stale_or_breached_signal=13, gate_attempt_budget_exhausted=7, evidence-validity-window=4, degraded_bullet=3, duplicate_exposure=1, entry_above_market=1, fee_aware_sizing_or_book_limit=1, incomplete_or_invalid_evidence=1, lp_breached=1, risk-observation-not-persisted-remote=1

strict vs loose: no rows carry strict yet, nothing to compare
note: --since 2026-11-17: 99 rows kept, 0 outside the window or unparseable
```

Machine-readable copy written by the same script: `cloud/state/runs/2026-11-19/book_compare.json`.

**Reading, as the tool words it:** the LP filter's value is **not yet measurable**. `lp_verify.py` alone may
write `strict`, and zero rows carry it, so §12.1 — does the strict book earn its keep against the loose book
Florence's D3 amendment of 2026-11-20 set trading — is unanswered. The loose book's `win_rate 100.0%` and
`avg_R 0.345` rest on **2 closed trades, INCONCLUSIVE under §2.6's 30**: a sample, not a result. Nothing here
shows either book being better.

## 8. Session R-realized, profit factor and reject mix

Computed from the unchanged **gross `risk_realized`**, never `risk_intended`:

- ET **2026-11-19** — rows 94; closed trades **0**; Σ R_realized **0.000**; Σ pf_contrib **$0.00**;
  gross profit $0.00 / gross loss $0.00; **profit factor n/a** (no closed trade, so neither a ratio nor an
  infinity); Σ gross risk_realized **$0.00**. Today realised no risk because it executed nothing.
- ET **2026-11-18** — rows 5; closed 2; Σ R_realized **0.6891**; Σ pf_contrib **+$65.36**;
  Σ gross risk_realized **$179.62**; **profit factor n/a — gross loss 0.00**, undefined rather than infinite.
- Whole book to date: 99 rows, 2 closed, Σ R 0.690, Σ pf_contrib +$65.36, PF n/a, 0 losing closed trades.

**Strategy drawdown stays separate from broker NAV drawdown.** From the log's own realised series there is no
losing trade at all, so realised strategy drawdown is $0.00; the broker's NAV drawdown is 0.00% from a peak
of 100,041.536 and is what the two halts measure. Neither number substitutes for the other, and unobserved
intraday NAV peaks remain unknown.

**Reject mix for ET 2026-11-19, exactly as the single shared classifier (`pam_ledger.py --classify-reject`,
which `dashboard.py` delegates to) counts each row's `rule_ref` as written:**
`unclassified 90`, `strategy 2`, `infrastructure 2`, `broker 0`.

- strategy (2): `R4 + fee_aware_sizing_or_book_limit + evidence-validity-window`;
  `R4 + strict_equity_allowlist_required + valid_until_expired`
- infrastructure (2): `approval_lapsed_at_executor`; `entry_window + queue_serial_first_pass + R3 + R8 + lead_void`
- unclassified (90), by dominant code: `outside_shortlist_cut`+strict chains 25, `strict_equity_allowlist_required`
  18, `stale_or_breached_signal` 13, `gate_attempt_budget_exhausted` 6, `preliminary_sizing + spread_unobserved +
  awaiting_gate` 6, `no_candidates` 5, `stale_or_breached_signal + strict…` 4, `no_verified_htf_lp_confluence…` 5,
  `evidence-validity-window` 3, and one each of `lp_breached…`, `duplicate_exposure…`,
  `stop_cushion_0.22pct + entry_above_market`, `stage-crash-no-artifact`,
  `risk-observation-not-persisted-remote`, plus the clean-book note codes.

Verified by running the classifier token-by-token: `R1`–`R8` → strategy; `blackout`, `entry_window`,
`order_ceiling`, `no_capacity`, `degraded_bullet`, `displaced`, `approval_lapsed_at_executor` → infrastructure;
`broker_untradeable` → broker; and **every machine code this session actually used
(`strict_equity_allowlist_required`, `outside_shortlist_cut`, `stale_or_breached_signal`, `no_candidates`,
`gate_attempt_budget_exhausted`, `evidence-validity-window`, `lp_breached`, `duplicate_exposure`,
`entry_above_market`, `fee_aware_sizing_or_book_limit`) → `unclassified`**. Per N114 these are reported
unclassified and never defaulted to strategy. Consequence stated plainly: for 2026-11-19 the gate's work is
**not decomposable into strategy vs infrastructure**, so §2.4's capacity claim and N110's budget claim are
not falsifiable from this day's log, and only 2 of 94 rejects enter win-rate/expectancy. The fix is naming the
kind in `rule_ref` at write time, not restating prose after the fact.

## 9. Friction — shard estimates vs actual broker charges, kept apart

Estimates only, from today's triage-stage shard prose (all flagged `preliminary_sizing`, fee-only):
`estimated_total_loss_scan` ranged **69.937 (AAPL) – 98.963 (TSLA) – 99.605 (CRM)** inside the $100 R1
envelope, with `net_target_reward_scan` **166.163 – 216.877** and gross `risk_realized` 66.95 – 96.61. The
one-full-spread slippage inside those numbers is an **assumed scenario, not an empirical full-slippage
guarantee**; gaps and adverse fills can exceed $100, and these controls are agent-invoked, not a broker-side
interceptor. No R1 envelope was breached by an execution today because nothing executed.
**Actual** fees, interest and corporate actions remain **unknown** — `verified_fees null`,
`verified_interest null`, `corporate_action_adjustments null`; §5's residual is explicitly not a fee.

## 10. Discrepancies cited, not corrected

1. **META row (`order_id 3299822`, pushed ET 2026-11-18) carries `exit_reason stop` with an empty
   `reason_if_rejected`.** The close printed 615.472 — favourable to a 615.24 long and *above* its own
   613.835 trigger, i.e. a marketable close-side limit, which the skill (N84's META 3299828 example, N91)
   books as `flatten`; `stop` is reserved for a close a monitor actually fired and must name that session id.
   It is a pushed row and no shard offered a mechanism correction, so the fold printed none and **I did not
   relabel it**. Flagged for the deck's footnote instead.
2. `1030_gate.csv` was refused by the fold (17 fields, ragged); its evaluations appear in none of the tables
   above, so today's counts understate what was evaluated.
3. Earlier fires' rows report `close_order_slots 196` and `executed_orders_lookback 4` on the retired
   rolling-24h basis; today's script reports `200 / 0` on the N97 quota-day basis. Both left exactly as
   produced — history was not restated to match.
4. `cloud/state/runs/20261119/` (compact date form) holds two book snapshots that the dated-shard fold never
   reads, since `--shard-dir` takes `<date>` in `YYYY-MM-DD`. Not migrated here; flagged so a later fire can
   fold them under the right directory.
5. **My own first close-out row was refused, and here is the refusal verbatim:**

   ```
     REFUSED 2026-11-19T21:37:48Z NONE rule_ref=session_close_report [shard_field_misplaced]: shard column order_id holds 'clock:outside_entry_window(entries_allowed false entries_sto', which is not an order id
   ```

   `gate_results` was written one column to the right, into `order_id`. The fold would not place it for me, so
   the row was rebuilt by column name and re-folded at 21:38:04Z (`APPEND (1 row(s))`, `WROTE 1 row(s)`, log
   99 -> 100 data rows) with the refusal cited inside its own `reason_if_rejected`. Nothing pushed was
   touched; only my unpublished row was rebuilt.

## 11. Verdict for ET 2026-11-19

Book **flat at the close** on fresh, published, re-fetched, re-checked evidence: `--mode report` exit 0 with
`pass true` and `drawdown.observation_persisted true`, positions empty, all 20 history rows terminal, nothing
to cancel and no residual to close. Both halts untripped (daily 0 vs 0.02 from opening NAV 100,041.536;
portfolio 0 vs 0.05 from peak 100,041.536); `flatten_required false`; 0 unique executed order IDs on the
quota day; realised strategy loss $0.00. That is a **healthy but empty** session, not a productive one: 94
rows written, 0 trades, 90 of 94 rejects unclassifiable, and the strict-vs-loose question the LP filter
exists to answer is still unanswered because `lp_verify.py` has never labelled a strict row. Last-session
mapping for 27 Nov (13:00 ET) remains **provisional** pending organiser confirmation; weekly Friday 22:00 ET
is a valuation convention, not trading permission; options stay disabled.

## 12. EOD daily eval (N127) — best-effort, run after everything above was pushed

`python3 scripts/eod_daily_eval.py symbols --date 2026-11-19` printed 47 candidate symbols; 47
`quote_cur_kline` calls (ktype 7, num 370, autype 1, extended_time 0) were made in one turn and left on disk
for the collector, which I neither transcribed nor summarised. The collector:

```
eod daily eval 2026-11-19: report WRITTEN | steps shadow_replay=0, book_compare=0, d4_check=0, daily_report=0
```

Artifacts pushed and verified: `PUSHED b7ff5b7afd9c7ae5ddd09988e67adb775a5c8696`, then
`FETCHED b7ff5b7… == remote b7ff5b7…`, carrying `_temp/daily/2026-11-19/` (report.md, summary.json,
aggregate.json, results.csv, shadow_table.md, book_compare.json, eod_status.json, bars/) and
`cloud/state/risk/d4_status.json`.

### Live book: strict vs loose — as the daily report printed it

| metric | strict | loose |
|---|---|---|
| rows logged | 0 | 100 |
| closed trades | 0 | 2 |
| wins | 0 | 2 |
| win rate | n/a | 100.0% |
| avg R | n/a | 0.345 |
| profit factor | n/a | n/a |
| net PF contrib | $0.00 | $65.36 |
| gross profit | $0.00 | $65.36 |
| gross loss | $0.00 | $0.00 |
| rejects | 0 | 71 |
| rejects w/ unknown code | 0 | 0 |
| PF printable? | no | no |

- strict: no rows carry this book yet
- loose rejects by reason: strict_equity_allowlist_required x48, outside_shortlist_cut x25, stale_or_breached_signal x13, gate_attempt_budget_exhausted x7, evidence-validity-window x4, degraded_bullet x3, duplicate_exposure x1, entry_above_market x1
- **loose minus strict (the three numbers that decide if the LP filter earns its keep): "Not computable: no rows carry strict yet, nothing to compare"** — §7's verdict, the engine's words.

### Shadow variants — as printed

Candidates: 76 unique (7 duplicates dropped), 47/47 symbols with bars.

| variant | cand | fills | tgt/stop/flat | no-fill | unres | fill % | win % | avg R | PF | net (booked) | net (combined) | RR@work | open-thru |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| LT0 | 76 | 39 | 15/21/3 | 37 | 0 | 51.3 | 41.0 | -0.046 | 0.88 | 63.95 | -246.13 | 2.086 | 20 |
| MT0 | 76 | 76 | 50/22/4 | 0 | 0 | 100.0 | 67.1 | 0.681 | 2.51 | 4094.0 | 4406.16 | 0.995 | 0 |
| BT0 | 76 | 74 | 51/19/4 | 2 | 0 | 97.4 | 70.3 | 0.584 | 2.22 | 3779.28 | 3614.65 | 0.773 | 0 |
| LT1 | 76 | 39 | 13/22/4 | 37 | 0 | 51.3 | 38.5 | 0.094 | 1.15 | -158.87 | 328.56 | 2.0 | 20 |
| MT1 | 76 | 76 | 40/30/6 | 0 | 0 | 100.0 | 56.6 | 1.247 | 2.86 | 8693.1 | 7787.03 | 2.0 | 0 |
| BT1 | 76 | 74 | 37/28/9 | 2 | 0 | 97.4 | 56.8 | 1.255 | 2.68 | 8961.21 | 7813.68 | 2.0 | 0 |

Live-equivalent row, quoted as written — it is not a number I can stand up: *"net n/a on n/a rows, win rate
n/a%, avg R n/a, PF n/a"*, with the rule *"L for limit-era rows, M for market-era rows, target as logged
(T0)"* and *"era split: 456 limit-era, 0 market-era candidates; boundary 2026-11-19T19:43:25Z"*. These variants
test entry mechanics only; the report itself says they *"are not a P&L claim about the live account"*, so none
of the MT/BT nets above belong in §5's capital table.

### D4 per-family kill switch — as printed

| family | setups | samples n/floor | PF | status | closed | open fills | rejects | net PF contrib | avg R | as of |
|---|---|---|---|---|---|---|---|---|---|---|
| FS-continuation | FS-continuation | 1/50 | n/a | WATCH | 1 | 0 | 10 | $52.14 | 0.524 | 2026-11-18T19:37:38+00:00 |
| FS-reversal | FS-reversal | 1/50 | n/a | WATCH | 1 | 0 | 7 | $13.22 | 0.165 | 2026-11-18T20:15:27+00:00 |
| FS-sideways | FS-sideways | 0/50 | n/a | WATCH | 0 | 0 | 0 | $0.00 | n/a | n/a |
| UR1/DR1 | DR+DR1+UR+UR1 | 0/50 | n/a | WATCH | 0 | 0 | 54 | $0.00 | n/a | 2026-11-19T17:24:39+00:00 |

Every family is **WATCH**, and the report's own floor statement is quoted as written: *"below n = 50 the
reading is inconclusive, never a pass"*. Its decision prompt: *"D4: nothing retired, all families below or at
the floor with PF>=1.0."* Four "not enough data" lines follow it, one per family, e.g. *"not enough data for
D4 on UR1/DR1: n=0 of 50 realized samples — PF n/a is watching, not a pass and not a retirement"*. It also
flags that *"no published snapshot carries `candidate.setup_class` yet, so today the hook reports
`unattributed` rather than refusing"* — which is the same attribution gap as §8's 90 unclassified rejects.

### Cited discrepancies added by this step

1. The daily eval's `book_compare.py` read **100 rows / 13 tick_notes**; my §7 run with `--since 2026-11-17`
   read **99 rows / 12 tick_notes** and noted *"0 outside the window or unparseable"*. Closed trades, wins,
   avg R, PF, net PF contrib and the whole reject list are identical, so the difference is one non-trade row
   (the `ticker NONE` close-out row) and the window bound, not a disagreement about results. Not reconciled by
   editing either output.
2. The daily report's running total, *"1 day(s), 2 closed trades, gross profit $65.36 vs gross loss $0.00, PF
   n/a; shadow net -$246.13"*, files both closed trades under **2026-11-19**, while §8 books them at their own
   `ts`, ET **2026-11-18**. The dollars agree; the day label does not. I did not read the grouping code to
   find out why, so this is cited, not resolved, and neither output was edited.
3. No script in this step touched the log or the risk journal; `d4_status.json` is script-produced evidence
   and was published unmodified.
