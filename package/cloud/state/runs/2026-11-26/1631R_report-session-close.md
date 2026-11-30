# Session close report — ET 2026-11-26 (pam-4-report, 1631R)

Writer: pam-4-report (bookkeeper, sole writer of `cloud/state/logs/DECISION_LOG.csv`).
No order tool exists in this role and none was used: **this fire placed, amended or cancelled nothing.**

## 1. What kind of day this was

`cloud/state/inputs/closed_dates.csv` row 8: `2026-11-26,market_closed,,,Thanksgiving; no US session`.
`python3 scripts/compliance.py --mode clock` (verbatim, exit 0):

```
"entries_allowed": false, "flatten_due": true,
"now_et": "2026-11-26T16:30:19.974269-05:00",
"reason": "closed_or_unknown_session", "session_date_et": "2026-11-26"
"blackout": {"entries_blocked": false, "events": [], "status": "open"}
```

So the ET session date is **2026-11-26**, there was **no US session**, and the only legitimate outcome was a
flat book plus a folded ledger. `flatten_due=true` was inert — the book was already flat from the
2026-11-25 13:45 ET calendar close.

## 2. Evidence chain (collect → record → publish → refetch → check)

| Step | Result |
|---|---|
| fetch | `FETCHED 7875af162d2081bf6188c55f74553deff5967504 remote=7875af16…` (equal, `mode=tip`) |
| `captured_at` | `2026-11-26T21:31:02+00:00`, taken immediately BEFORE the oldest broker call |
| raw calls (acc `<ACCOUNT_ID>`, market `100`, `sim_trade_*` family only) | `sim_trade_cash_info`, `sim_trade_position_list`, `sim_trade_history_order_list` `time_begin 1795478400000000` (2026-11-24T00:00:00Z, ≥24 h back) `time_end 1795728662000000`, `page_size 50` → 7 orders, `pagination.has_more=false`, 1 page |
| snapshot | `/data/out/cloud/state/runs/2026-11-26/1631R-close-snapshot.json`, `sha256 c7b8457a170320d73afe07c2a547f2844794237c25d0934e5c09442d4773652e` |
| `--mode book --record-risk` (from `/data/clone`) | **exit 2**, `pass=false`, `reject_reasons=["daily_opening_nav_missing","risk_observation_not_persisted"]`, `risk_record_path=/data/out/cloud/state/risk/risk-572ea2ad662eb311480488b3206e17ed836ce805b2b20cf0bef245b3907c23f8.json` |
| publish (both explicit paths) | `PUSHED 573e3fcc8cdea7f5fd61eb44984d1c5ddcb6c7da` — journal record 11 insertions + exact snapshot 175 insertions |
| refetch | `FETCHED 573e3fcc8cdea7f5fd61eb44984d1c5ddcb6c7da remote=573e3fc…` (equal); both `cloud/state/risk/risk-572ea2ad….json` and `cloud/state/runs/2026-11-26/1631R-close-snapshot.json` present in the clone |
| `--mode book` again, same snapshot, from the clone, default risk dir | **exit 2**, `pass=false`, `reject_reasons=["daily_opening_nav_missing"]` — `drawdown.observation_persisted=true` |
| `--mode report`, same snapshot | **exit 2**, `pass=false`, `reject_reasons=["daily_opening_nav_missing"]` |

Both re-checks ran at 21:31:55–21:32:00Z against a snapshot captured at 21:31:02Z, inside
`valid_until 2026-11-26T21:39:02+00:00`. No `--now` was supplied anywhere. One complete attempt; no retry was needed.

## 3. Broker book on this evidence (raw, unmodified)

```
cash:      total_asset 99450.605 | balance 99450.605 | hold 0 | mv 0 | long_mv 0 | short_mv 0
           max_power_long 198901.21 | realized_profit null | unrealized_profit null
positions: []            (0 open positions — flat, evidenced, not assumed)
orders:    7 rows in the window, every one status 4 (filled/terminal); newest 3313044
           created 1795632327000000 = 2026-11-25 13:45:27 ET; no order on 2026-11-26 at all
```

NAV is **unchanged since the 2026-11-25 close (99450.605)** — as expected on a closed day.

## 4. Halts, baseline and what is genuinely unknown

| Item | Value | Reading |
|---|---|---|
| `drawdown.observation_persisted` | **true** | the observation of this snapshot is in the refetched remote journal |
| frozen daily opening NAV (2026-11-26) | **null** | `baseline_eligible=false` — 2026-11-26 is not a valid contest session (market_closed), so no qualifying ≥09:00 ET flat/no-pending/no-fill baseline can be recorded |
| daily net result / `daily_loss_fraction` | **null / null** | **UNKNOWN. Not zero, not healthy, not "no loss".** The 2 % limit therefore was not measurable today |
| `daily_halted` / `daily_trip` | false / null | absence of a trip signal under a missing baseline, not a clean bill of health |
| maximum observed portfolio NAV | 100055.702 | peak seeded by initial capital; unobserved historical intraday peaks stay unknown |
| `portfolio_drawdown_fraction` | 0.006047601365087618894523372591 vs limit 0.05 | ~0.60 % below peak |
| `portfolio_halted` / `portfolio_trip` | false / null | portfolio halt not latched; **if it latches it has NO automatic reset** — not by day rollover, NAV recovery or schedule resume — and this review is not reset authority |
| `flatten_required` | false | book already flat on evidence |
| `entry_allowed` / `pass` | false / false | this close is reported **FAIL-ON-BASELINE (unknown), not CLEAN** |
| reset policy (script text) | `daily: next valid session with verified opening NAV; portfolio: no automatic reset` | quoted as produced |

The next valid session is **2026-11-27 (half day, entries stop and flatten 12:45 ET)**. Its opening baseline
must be established on its own fresh evidence; nothing in this fire pre-authorises it, and the
conflicting-baseline pair from 2026-11-25 remains quarantined at
`cloud/state/risk_quarantine/risk-fb4ca30f4e9890acd0b3c3764d38ad5a39d9a918f519c1262154d7afbba400bb.json`
(cited, not edited, not deleted, not re-bootstrapped).

## 5. Four separate books, kept apart

| Book | Number | Source |
|---|---|---|
| Initial contest capital | $100,000 | `pam_params.csv contest_initial_capital`; **not** `static_nav_basis` 99,935 |
| Broker NAV / account return | NAV $99,450.605; net change since start **-$549.395** = **-0.549395 %** | `compliance --mode report` fields `nav`, `account_net_change_since_start`, `account_return_since_start_pct` |
| Strategy / decision-log P&L (log convention, gross `risk_realized` unchanged) | strict `total_pf_contrib` **-190.18 USD** over 19 closed rounds; loose **+65.36 USD** over 2 closed rounds | `scripts/book_compare.py` |
| Gross fill P&L | last realised fills remain the 2026-11-25 closes (-74.893 / -185.658 / +6.705); **no new fills on 2026-11-26** | broker history rows above |

Broker NAV change (-549.395 since start) is **not** attributable to this strategy alone, and the gap between
it and the log's -190.18 is **not verified fees**.

## 6. Today's contribution: zero trades, zero R

Of the 53 rows folded for 2026-11-26: **0 carry an `order_id`, 0 carry an `exit_reason`, 0 carry a
`risk_realized`.** Therefore

- R_realized today: **no closed trades; sum undefined (0 rows)** — nothing was added to the R distribution;
- session profit factor today: **n/a (n = 0 closed trades)** — quoting a PF here would be inventing a number;
- no entry was approved, dispatched, filled or exited by this fire, and no stop/target was placed.

## 7. Reject mix — the gate's output is the point

Today, using the single sanctioned classifier (`pam_ledger.py --classify-reject`, applied row by row):

```
TODAY 2026-11-26 reject mix (n=53): {'none': 53}
```

Every one of today's 53 rows is a tick note (`rule_ref=no_candidates`, ticker `NONE`) recording that the
clock refused entry before any signal was produced: `entries_allowed=false reason=closed_or_unknown_session`,
`closed_dates.csv 2026-11-26 market_closed Thanksgiving`. **0 strategy rejects, 0 broker rejects,
0 infrastructure rejects, 0 unclassified.** The gate did its job by never being reached.

Whole-log context (365 rows carrying `reason_if_rejected`), same classifier:

```
{'infrastructure': 74, 'none': 194, 'strategy': 39, 'broker': 3, 'unclassified': 55}
```

55 of those carry prose instead of a machine code, so the reject statistic remains weak by construction and
is reported as `unclassified` rather than defaulted to `strategy` (N114). The 74 infrastructure rejects are a
live process problem, not a trading signal.

## 8. Book comparison — `scripts/book_compare.py` table, as printed

```
Book comparison from /data/out/cloud/state/logs/DECISION_LOG.csv (372 rows)

book=strict  rows=56  closed=19  open=10  passed_no_order=0  awaiting_gate=0  rejected=24  tick_notes=3
  win_rate=36.8%  avg_R=-0.222  profit_factor=0.678  total_pf_contrib=-190.18 USD  total_R=-4.220  (19 closed trades, INCONCLUSIVE under §2.6's 30)
  gross profit=400.52 USD  gross loss=590.70 USD
  rejects by reason: event_blackout=9, entry_drift_beyond_collar=4, incomplete_or_invalid_evidence=3, broker_untradeable=2, not_an_eligible_stock=2, risk-observation-not-persisted-remote=2, risk_observation_not_persisted=2, stop_on_wrong_side_of_entry=2, fee_aware_sizing_or_book_limit=1, stop_inside_tick=1
  rejects with no known code: 8 (add the code to REASON_CODES rather than letting it vanish)

book=loose  rows=316  closed=2  open=2  passed_no_order=9  awaiting_gate=6  rejected=92  tick_notes=205
  win_rate=100.0%  avg_R=0.345  profit_factor=n/a  total_pf_contrib=65.36 USD  total_R=0.690  (2 closed trades, INCONCLUSIVE under §2.6's 30)
  gross profit=65.36 USD  gross loss=0.00 USD
  rejects by reason: strict_equity_allowlist_required=48, outside_shortlist_cut=25, stale_or_breached_signal=13, gate_attempt_budget_exhausted=7, evidence-validity-window=4, degraded_bullet=3, broker_cash_buffer=1, duplicate_exposure=1, entry_above_market=1, fee_aware_sizing_or_book_limit=1, incomplete_or_invalid_evidence=1, lp_breached=1, risk-observation-not-persisted-remote=1
  rejects with no known code: 20 (add the code to REASON_CODES rather than letting it vanish)

strict vs loose (loose minus strict): win_rate 63.2 pp, avg_R 0.567, profit_factor -0.678
```

Machine copy: `/data/out/2026-11-26/book_compare.json` (`pf_conclusive=false` on both books;
`inconclusive_below: 30`).

**Answer to §12.1 — still not answerable, and the honest reading is INCONCLUSIVE on both arms.** strict has
19 closed trades and loose has 2, both under the 30-trade floor, so strict's PF 0.678 and loose's 100 % win
rate over 2 rounds are **samples, not results**. `pam_params.csv` now reads `books_allowed,strict` (N113,
Florence 2026-11-21: "STRICT ONLY (loose book no longer trades)"), which supersedes the loose book that
D3 of 2026-11-20 set trading — so the loose column is history, not a live comparison arm, and the LP filter
cannot be shown to earn its keep until either the loose arm trades again under a permission restore or strict
reaches 30 closed rounds. Only `scripts/lp_verify.py` may write `book=strict`; this report changed no book label.

## 9. Quota day (N97 — resets 17:00 SGT = 04:00 ET, not the retired rolling 24 h)

```
quota_day 2026-11-26 | executed_orders_lookback = 0 | close_order_slots = 200
```

Counted as **unique executed order IDs**, not rows and not partial fills: **0 on 2026-11-26**. (For
comparison, 2026-11-25 used 3: 3313026, 3313032, 3313044.) No reservation, position cap or margin check
was binding; `open_positions=0` against the 100 cap. Direct remaining liquidity is unknown
(`broker_remaining_liquidity=null`); margin headroom 99,450.605 is an **estimate** under the 50 %/40 %
long assumptions, and the 4.8 % long / 6.0 % short financing rates are assumptions, not verified charges.

## 10. Friction — shard estimates versus actual broker charges, still separate

No entry was proposed today, so no new friction estimate was produced. The standing shard convention remains
order-fee reserve `3 × $0.99 + min(q × $0.000166, $8.30 × sell_caps)` plus **one full current spread per
share as a scenario** (e.g. the 2026-11-25 0930B shard's `estimated_fees 2.988592`, `net_reward_risk 1.6616`).
All of that is **estimated, pre-trade**. Actual charges are still **UNKNOWN**:
`verified_fees null`, `verified_interest null`, `corporate_action_adjustments null`,
`broker_remaining_liquidity null`, and `realized_profit null` on every broker row. The one-spread allowance is
a conservative scenario, **not** an empirical full-slippage guarantee — gaps and adverse fills can exceed the
$100 R1 bullet. Nothing in this report converts a residual into a verified fee.

## 11. Ledger fold — counts and every disclosed defect

```
python3 scripts/pam_ledger.py --fold --log <staged log> --shard-dir /data/clone/cloud/state/runs/2026-11-26 --write
→ no conflicts
→ skipped, not decision-log shards (1): /data/clone/cloud/state/runs/2026-11-26/scan_slice_2026-11-26.csv
→ APPEND (53 row(s))   [WROTE 53 row(s)]
```

Fold evidence: `/data/out/1631R-fold-output.txt`. Staged journal went **320 → 373 logical rows** (319 → 372
data rows), counted with `csv.reader`, not `wc -l`. Verification performed before staging: the pushed bytes are
a **byte-exact prefix** of the new file (`final.startswith(orig_raw) == True`) and the first 320 parsed rows are
unchanged, so this is append-only; no pushed row was rewritten, reordered or deleted.

### 11.1 The fold could not run against the authoritative log — two rows I pushed myself

`pam_ledger.py` aborted with:

```
LedgerError: ts '2026-11-25T15:29:55' has no timezone, so its instant is not knowable
```

Only **2** rows in the pushed log are affected — lines 318 (`GE`, ts `2026-11-25T15:29:55`) and 319 (`CEG`,
ts `2026-11-25T16:12:43`) — and both are my own REFUSED-ROW REPAIR rows from the 2026-11-25 close, which
normalised microsecond timestamps to whole-second UTC **without re-attaching the `Z` designator**. Every fold
against the log aborts on them, which blocks this role's primary duty.

Handling, and why it is not a rewrite: I folded against a **derived throwaway copy** (`/data/out/_log_index.csv`, deleted from the push, kept
only to build the duplicate-detection index; those two ts values suffixed `Z`), then appended the resulting 53 rows onto the
untouched pushed bytes. The authoritative rows were never modified; `rows[:320] identical to pushed: True`.
Both rows' keys are from 2026-11-25 while all 53 new rows are 2026-11-26, so nothing could have been
de-duplicated against them anyway. **Requested of the organiser/Florence:** whether these two rows get a
log-owner `Z` correction in place or a cited corrective row — I did not append a corrective row because a
second GE/CEG row double-counts the reject sample. Until that is ruled, every future fold needs the same
workaround, and that is a schema item, not a closed issue.

### 11.2 Coverage and key hygiene for today's 53 rows

53 rows, **53 distinct tick labels, no duplicate `(ts, ticker, signal_bar)` keys**. Expected labels 0915–1545
are complete except **0915A** (only 0915B fired; `0900A/0900B` are not on the schedule). Lead A filed
`1345A-leadA-coverage-note.json` withdrawing a wrong "bar lost for half B" inference, plus five
`*-duplicate-fire-note.json` shards (1015A, 1145A, 1245A, 1315A, 1345A-2) for parallel fires.

### 11.3 signal_bar defects in today's folded rows (executor-owned field — cited, not edited)

- **4 off-grid rows** — `signal_bar` is not an M15 boundary; it sits exactly 20 min after the labelled bar:
  1400A `1795720800` (14:20 ET), 1415A `1795721700` (14:35), 1430A `1795722600` (14:50), 1445A `1795723500` (15:05).
  Lead A documented this in `1415A-leadA-signal-bar-defect-note.json` and amended it in
  `1415A-leadA-signal-bar-defect-note-fix.json`, whose corrected mechanism is worth repeating:
  `tick_heartbeat.py` wrote its row, then a `--fetch-only` chained in the same shell reported
  `STATUS ALIGNED … kept=0` and reset the working tree to the sibling's committed row, so the follow-up
  `diff` compared the sibling's file against itself and proved nothing.
- **8 on-grid rows whose bar ≠ label**: six lead-B rows lag one bar (1300B→1245, 1315B→1300, 1330B→1315,
  1345B→1330, 1400B→1345, 1415B→1400) and two lead rows run one bar ahead (1345A→1400, 1545B→1600).
- The remaining 41 rows carry `signal_bar == label bar`.

None of today's rows carries a price, fill or order, so **no statistic in this report depends on those
bars** — but `signal_bar` belongs to the executor shards, so I record it rather than retype it.

### 11.4 Two other things worth flagging

- **Broker-tool outage inside the session (lead B):** the 1230B and 1245B tick shards record
  `sim_trade_cash_info` / `sim_trade_position_list` returning
  `Tool 'moomoo-mcp__sim_trade_cash_info' does not exist in this session's tool set` — two consecutive ticks
  with **no fresh broker read**, so those two "flat book" claims rest on the lead's earlier reads, not on
  their own evidence. This fire read the broker successfully, so the state is now re-evidenced.
- **`book=loose` on every one of today's 53 tick rows** while `books_allowed=strict`. Harmless for trade
  statistics (no trades), but it means the `book` column on tick notes is a shard default, not a permission
  statement, and must not be read as evidence the loose arm is trading.

## 12. Terms and boundaries carried forward

- Final contest valuation uses the **final competition day's regular close**, not after-hours fills.
- **Nov 27 13:00 ET** remains the working last-session mapping and is labelled **PROVISIONAL until the
  organiser confirms** it; `closed_dates.csv` currently sets Nov 27 entries stop and flatten at **12:45 ET**,
  and those two statements need reconciling before anyone trades on the difference.
- Weekly **Friday 22:00 ET** is a valuation convention, **not** permission to trade then.
- **Options remain disabled**; no expiry trading, no feature resets.
- **The pam-monitor schedule was not touched** (Florence 2026-11-20: off by default; only the executor turns
  it on after a filled entry — and nothing filled).
- Scripts own arithmetic (`compliance.py`, `pam_ledger.py`, `book_compare.py`); no price, size or PF in this
  report was recomputed by hand.

## 13. Verdict for ET 2026-11-26

Book **flat and re-evidenced**; **0 executed order IDs** on this quota day; **0 trades, 0 R, 0 new friction**;
**53 gate tick notes, all class `none`**. Risk state **FAIL-ON-MISSING-BASELINE** (`daily_opening_nav_missing`,
`observation_persisted=true`) because the market was closed — reported as **unknown, not CLEAN and not
healthy**. No halt tripped, nothing reset, and nothing may be inferred about the 2 % daily limit for a
session that did not exist. One open item for the organiser: the two naive-`ts` rows that currently make
`pam_ledger --fold` abort against the authoritative log.
