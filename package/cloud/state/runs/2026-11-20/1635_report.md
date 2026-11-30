# pam-4-report — session close, ET date 2026-11-20 (verdict 2026-11-20T12:35:07Z / 07:35 ET, pre-market)

Role: bookkeeper + single writer of `cloud/state/logs/DECISION_LOG.csv`. No order tools used, none placed.
Transport: `FETCHED b6ba59bc00ec…` at start (== remote) → observation `PUSHED 72d187e89be0…` →
`FETCHED 72d187e89be0… == remote` → recheck on the clone journal. Account: **<ACCOUNT_ID> / market 100**,
`sim_trade_*` family only; no `account_*` call was made.

## 1. Evidence batch (raw, published)

| Item | Value |
|---|---|
| Snapshot | `cloud/state/runs/2026-11-20/pam4-203132-close-book-snapshot.json` |
| snapshot_sha256 | `3d59f72337eab421c1b4a7b32a187c793aac5557daadae61ddf7668a349580c7` |
| Observation (script-produced) | `risk-88c524f3cc763a9a61420b006ff18743f1ed30292ab733552e50f9333fc14ef7.json` |
| captured_at | `2026-11-20T07:31:32-05:00` (stamped immediately before the oldest call) |
| history_start | `2026-11-16T00:00:00Z` (before contest inception 2026-11-17, >24h back) |
| History | 22 rows, 1 page, `has_more=false`; 6 filled (status 4), 16 cancelled (status 5), 0 live |
| Positions | empty (`{"positions":[]}`) |
| Cash | `total_asset 100041.536`, `hold 0`, `mv 0`, `max_power_long 200083.072` |
| Void attempt 1 | `pam4-201130-close-book-snapshot.json` (captured 07:29:12 ET) — raw responses identical, **not published**: the 60-second evidence window had elapsed before publication could complete. Retained unmodified. A transcription slip in that void file (`qty` written `1` instead of `"1"` on order 3296204) was corrected before any publication; the published batch holds the unmodified responses. |

## 2. compliance.py verdicts (verbatim keys)

| Check | rc | pass | reject_reasons | observation_persisted |
|---|---|---|---|---|
| `--mode clock` | 2 | entries_allowed **false** | `outside_entry_window` (entries_stop_et 1600, close_out_et 1545, flatten_due false, hold_overnight true) | n/a |
| `--mode book --record-risk` (pre-publish) | 2 | false | `daily_opening_nav_missing`, `risk_observation_not_persisted` | false |
| `--mode book` (post-publish, clone journal) | 2 | false | `daily_opening_nav_missing` | **true** |
| `--mode report` (same snapshot) | 2 | false | `daily_opening_nav_missing` | **true** |

Drawdown block (report mode): `nav 100041.536`, `opening_nav null`, `daily_loss_fraction null`
(limit 0.02), `daily_net_pnl null`, `daily_trip null`, `daily_halted false`,
`portfolio_peak_nav 100041.536`, `portfolio_drawdown_fraction 0` (limit 0.05), `portfolio_trip null`,
`portfolio_halted false`, `flatten_required false`, `liquidity_alert false`, `close_order_slots 200`,
`executed_orders_lookback 0`, `quota_day 2026-11-20`, `peak_basis "maximum observed broker NAV;
unobserved historical intraday peaks are unknown"`, `reset_policy "daily: next valid session with
verified opening NAV; portfolio: no automatic reset"`, `verified_fees null`, `verified_interest null`,
`corporate_action_adjustments null`, `broker_remaining_liquidity null`,
`account_net_change_since_start 41.536`, `account_return_since_start_pct 0.04153600`.

**State, not health:** the 2026-11-20 daily opening NAV is **unknown** — the script records a baseline
only on a valid session at/after 09:00 ET with a flat book, no pending orders and no fills since ET
midnight, and this close ran at 07:31 ET. So the daily net result and daily loss fraction are **unknown**,
this book is **not** claimed healthy or CLEAN, and no halt is asserted or cleared against a missing
baseline. Portfolio side is evidenced (drawdown 0 vs 0.05, not halted). Nothing to liquidate: 0 positions,
0 pending orders, `flatten_required false`.

## 3. Ledger fold (N89)

`python3 scripts/pam_ledger.py --fold --write --log cloud/state/logs/DECISION_LOG.csv
--shard-dir cloud/state/runs/2026-11-20 --shard …/1633_report.csv`

* `WROTE 5 row(s)`; `no conflicts`; **no `LEDGER CONFLICT`, no `DERIVED RECOMPUTE REQUIRED`, no `REFUSED` line.**
* Skipped (not a decision shard): `cloud/state/runs/2026-11-20/scan_slice_2026-11-20.csv` — header is not the §4 23-column contract.
* Appended: 4 heartbeat rows (0430 / 0515 / 0530 / 0700 ET ticks, `rule_ref no_candidates`) + this fire's
  `session_close_report` row. Log is now 106 lines (105 rows).
* Owner split respected: shard rows kept their venue facts (signal_bar/prices/fills/exit_reason); this
  report owns derived `RR / R_realized / pf_contrib / gate_results / book / tf / setup_class` and did not
  rewrite any pushed row.

## 4. Session numbers (R from unchanged gross `risk_realized`)

* **Today (2026-11-20): 0 executed orders, 0 closed trades, ΣR_realized 0, profit factor n/a.**
  Today's 5 rows are 4 tick notes + this close row.
* Contest-wide closed trades in the log: 2 — META `3299822` R +0.16512 on gross risk_realized 80.08
  (pf_contrib 13.22, exit 615.472, logged `exit_reason stop`); WMT `3299772` R +0.524 on 99.54
  (pf_contrib 52.14, exit 126.82, `target`). ΣR_realized +0.68912, avg_R +0.345, Σrisk_realized 179.62.
* Gross profit 65.36 / gross loss 0.00 → **profit factor undefined** (no losing closed trade yet);
  `book_compare` prints `profit_factor: null`, `pf_conclusive: false`.
* Unique **executed order IDs** count per quota day (resets 17:00 SGT = 04:00 ET): quota day
  2026-11-20 → **0**; the 6 filled IDs in the fetched range are 2 on 2026-11-17 and 4 on 2026-11-18.
  Counted by order ID, not rows or fills.

### Reject mix (this log, 105 rows)

book_compare dispositions (loose): rejected 71, tick_note 18, passed_no_order 8, awaiting_gate 6,
closed 2, open 0. `rejects_by_reason` as printed: strict_equity_allowlist_required 48,
outside_shortlist_cut 25, stale_or_breached_signal 13, gate_attempt_budget_exhausted 7,
evidence-validity-window 4, degraded_bullet 3, duplicate_exposure 1, entry_above_market 1,
fee_aware_sizing_or_book_limit 1, incomplete_or_invalid_evidence 1, lp_breached 1,
risk-observation-not-persisted-remote 1 (codes overlap within rows).

Kind mix over all 103 non-executed rows, classified by `pam_ledger --classify-reject` (the dashboard's
single classifier): **strategy 23, infrastructure 59, none 21**. Only the 23 strategy rejects enter
win-rate/expectancy. Today's own 4 rejects classify as `none` (`no_candidates` is a tick note, not a
strategy refusal — no name ever reached R1–R8 because the entry window was closed).

## 5. Money split, kept distinct

| Layer | Value | Status |
|---|---|---|
| Contest initial capital | 100,000.00 | NOTES.md supplied terms; NOT `static_nav_basis` (99,935), which was used by neither figure here |
| Broker NAV / account | 100,041.536 = +41.536 (+0.0415%) | compliance `account_net_change_since_start` / `account_return_since_start_pct`, on max-observed-NAV basis; covers all activity on this book, not only this strategy |
| Strategy/log P&L (closed) | +65.36 pf_contrib, ΣR +0.68912 over 2 trades | folded from unchanged gross `risk_realized` |
| Residual | ≈ −23.82 | **not** verified fees/interest/corporate actions — `verified_fees null`, `verified_interest null`, `corporate_action_adjustments null`. A residual is not verified fees. |
| Friction (shard estimates) | 0.99/order + 0.000166/sold share capped 8.30/sell-order, 3 orders reserved, 1 full spread/share slippage scenario | **estimates only**; the one-spread figure is a scenario, not an empirical guarantee — gaps/adverse fills can exceed $100 |

Strategy drawdown stays separate from broker-NAV drawdown: portfolio drawdown 0 (peak 100,041.536,
only observed values; unobserved historical intraday peaks are unknown), daily drawdown unknown (no baseline).

## 6. Book comparison (§12.1) — `scripts/book_compare.py` output, as printed

```
inconclusive_below: 30      rows: 105
book    rows  closed  wins  win_rate  total_R  avg_R   gross_profit  gross_loss  profit_factor  pf_conclusive  rejects
loose   105   2       2     100.0%    0.69     0.345   65.36         0.00        null           false          71
strict  0     0       0     null      0.00     null    0.00          0.00        null           false          0
comparison: "no rows carry strict yet, nothing to compare"
```

Reading as written: the LP filter is **not yet tested** — no `strict` row exists, so nothing shows that
`book=strict` earns its keep against the loose book that Florence's D3 amendment of 2026-11-20 set
trading. Both books are under `inconclusive_below = 30` closed trades, so every profit factor here is a
**sample, not a result** (0 closed trades on 2026-11-20; 2 contest-wide).
Copy archived at `cloud/state/runs/2026-11-20/book_compare.json` (staged also at
`/data/out/2026-11-20/book_compare.json`).

## 7. Policy notes

Options and ETFs remain disabled; no expiry trading, no feature/account reset, no reset tool, no
schedule change — `pam-monitor` is OFF by default and only the executor turns it on after a filled
entry. Nov 27 13:00 ET remains the provisional last-session mapping until the organiser confirms it;
weekly Friday 22:00 ET is a valuation convention, not trading permission. Final contest valuation uses
the final competition day's **regular close**, not after-hours fills. `hold_overnight=1` (N126) is read
from `pam_params.csv` as staged, not as my authority to change it. History rows for KO/DOC/SPY/AAPL
plumbing tests were filed by other roles and are reported as read-only facts.

## 8. Friction / limitations

Controls are agent-invoked, not broker-side enforcement. Cross-session races, gaps and unobserved NAV
moves remain limitations; no guaranteed loss bound is claimed. This fire observed a 60-second-window
void batch and a still-missing daily baseline for 2026-11-20 — the baseline must be recorded by the
09:00 ET+ monitor path, not reconstructed here.

## 9. Addendum (same fire, 2026-11-20T12:39 ET) — fold defect: my own row was appended twice

`book_compare` was re-run against the pushed log and is republished beside this report.

* Cause: the first push of this fire committed the shard `cloud/state/runs/2026-11-20/1633_report.csv`
  into the repo. After the refetch the fold then saw that shard **twice** — once inside
  `--shard-dir cloud/state/runs/2026-11-20` (now remote content) and once from my explicit
  `--shard /data/out/.../1633_report.csv` — and neither copy existed in the log yet, so N89's
  "identical after normalisation is a no-op" rule could not collapse them: `WROTE 6 row(s)` instead of 5.
* Effect: `DECISION_LOG.csv` lines 102 and 107 are **byte-identical** (5,945 bytes each) — one duplicate
  row key `2026-11-20T12:35:07Z,NONE,,loose`. This fire's own row is the only duplicate in the log
  (106 rows, 1 duplicated key).
* What this does **not** change: no executed order, no fill, no `risk_realized`, no `pf_contrib` and no
  closed trade is involved — the duplicated row carries no R and no money column, so ΣR +0.68912,
  gross profit 65.36 / gross loss 0.00, the 2 closed trades, the reject-kind mix
  (strategy 23 / infrastructure 59 / none 21 → **none 22 counting the duplicate**) and both halts are
  unaffected. Row and disposition counts shift by one `none`-class tick-note-like row only.
* Handling: the duplicate is **left in place**. Pushed rows are append-only and no deletion or rewrite of
  pushed state is permitted, so this addendum is the correction record rather than a silent fix.
  A re-fold of the same shard is now a no-op (both keys exist).
* Prevention for later fires: when the shard being folded has already been pushed, fold with
  `--shard-dir` alone — do not also pass it as `--shard`.

## 10. EOD daily eval (N127, best-effort, run after every push above)

* `eod_daily_eval.py symbols --date 2026-11-20 --log /data/out/cloud/state/logs/DECISION_LOG.csv`
  exited 0 and **printed no symbols** (`/data/out/symbols.txt` empty) → no kline turn, no `quote_cur_kline`
  calls, nothing transcribed.
* `eod_daily_eval.py run` exit 0: `steps shadow_replay=1, book_compare=0, d4_check=0, daily_report=0`,
  `report WRITTEN`. Artifacts published at `_temp/daily/2026-11-20/` + `cloud/state/risk/d4_status.json`
  (`PUSHED 84af9830f8bb…`, refetch `FETCHED 84af9830f8bb… == remote`).
* strict-vs-loose, as written in `_temp/daily/2026-11-20/report.md`: strict 0 rows / 0 closed / PF n/a;
  loose 106 rows / 2 closed / win rate 100.0% / avg R 0.345 / PF n/a / net PF contrib $65.36 /
  gross profit $65.36 vs gross loss $0.00 / rejects 71. "loose minus strict … **Not computable: no rows
  carry strict yet, nothing to compare**."
* Shadow variants: "**No shadow replay this day** … it needs the day's M15 bars, which
  `scripts/p178_daily_eval.sh --fetch` pulls." RR-at-working-price: "Nothing to compare this day: 0 LT0 rows."
* D4: FS-continuation n=1/50 WATCH, FS-reversal n=1/50 WATCH, FS-sideways n=0/50 WATCH, UR1/DR1 n=0/50
  WATCH — "below the floor a family is WATCH and inconclusive — **inconclusive is not a pass**"; nothing retired.
* Its own warnings, quoted: "not enough data on loose results: 2 closed trades (below the repo's own 30
  display threshold) — win rate 100.0% and avg R 0.345 are not a verdict"; "loose PF is not printable
  yet: it needs at least one closed loss and one closed winner".
* Daily-eval eval of the folded log used 106 rows, including the duplicated report row disclosed in §9.
  Nothing in this section changes any duty above; its failure would have been one line here.
