# EOD REPORT — ET session date 2026-11-18 (manual close-out, fired 2026-11-18T21:05:00Z / 16:05 ET)

**Role:** pam-4-report (single writer of `cloud/state/logs/DECISION_LOG.csv`). Read-only on accounts:
`sim_trade_account_list` / `sim_trade_cash_info` / `sim_trade_position_list` / `sim_trade_history_order_list`
only; no `account_*` call, no order placed/amended/cancelled, no schedule or code touched.
**Account of record:** <ACCOUNT_ID> / market 100 `Moomoo x Qoder AI Paper Trading Agent Challenge`,
account_type 2 (paper). Re-read live this fire and confirmed. The login also lists 5809095
`US Margin Account [Paper Trading]` (account_type 1) and HK/SG/JP/KR/Futures wallets — decoys, not touched.
**Transport:** `pam_state.sh --fetch-only` → `FETCHED 8f9a1426cf1c6d6f7293ddf1d1b6da7d327d189b
remote=8f9a1426cf1c6d6f7293ddf1d1b6da7d327d189b`.
**Session gate:** `closed_dates.csv` 2026-11-18 = normal, entries_stop 15:30 ET, close_out 15:45 ET.

## 1. Fold-in result — DECISION_LOG.csv, 5 data rows, zero appended this fire

Every `runs/2026-11-18/*` decision-bearing shard row is already in `cloud/state/logs/DECISION_LOG.csv`
(23-column header, fixed order, tickers bare-upper). Appending any of them again would double-count fills.

| shard | row | disposition |
|---|---|---|
| `1430_exec_log.csv` | WMT FS-continuation short, order 3299772/3299774 | already folded verbatim at head 8f9a142 |
| `1445_executor.csv` | META FS-reversal long, order 3299822 | same trade already in log as consolidated row (ts 20:15:27Z, gate-size basis entry 615.24, R 0.16512, pf 13.22); raw-shard variant (R 0.14/pf 11.59) superseded, not re-appended |
| `1545_report_log.csv` | ticker NONE, entry-window-closed tick | already folded at head 8f9a142 |
| `1500/1530_broker_snapshot.csv`, `0915_pam-health.csv` | readback/health tables | not decision rows; no schema mapping — stay as audit shards |
| GOOG/LLY 13:39 gate-pass-but-unplaced rejects | in log rows 2–3 since the 1315 fold | untouched |

No committed row was rewritten, re-quoted or reordered.

## 2. Independent broker reconciliation (read-only, this fire, 21:05Z)

- `sim_trade_position_list` (acc <ACCOUNT_ID>, market 100): **2 rows, both qty=0** — WMT `profit/today_turnover`
  **97.17**, META **12.992** → book **FLAT**, matches parent-side finding.
- `sim_trade_history_order_list` 1794787200000000..1795120000000000, `has_more=false`: 19 rows, **all
  terminal — zero status 2 (resting)**. Strategy fills exactly the logged legs: 3299772 SELL 158 filled
  127.435; 3299774 BUY 158 filled 126.82; 3299822 BUY 56 filled 615.24; 3299828 SELL 56 filled 615.472;
  3299829 (META target re-placement) cancelled 0-fill.
- **Probes, not trades:** 8 pre/intra-session `PAM probe/control/smoke/GTC-TEST` orders (AAPL/KHC/NVDA/SPY,
  qty 1) all cancelled with `cum_qty 0` → zero fills, zero P&L, no log rows (not strategy evaluations;
  cleanup recorded in `1330_cancel-probe-orders.md`). 6 SPXW option rows on 2026-11-17 are pre-session
  mechanism tests, outside this session date.
- `sim_trade_cash_info`: balance = total_asset **100041.536**, hold 0, mv 0 → NAV matches the 1530/1545
  snapshots exactly; nothing moved after close_out. R8 cash floor 5000 satisfied (headroom 95041.536).
- **Flat-book/open-order status: CLOSED — flat, zero resting, zero unresolved fills. 15:45 flatten was a
  no-op confirmed by two prior reads and this one.**

## 3. Session economics — computed from `risk_realized` (never `risk_intended`), log basis

Closed trades: **2** (WMT 14:38→14:56 ET, ~18 min; META 15:19:09→15:19:51 ET). Both winners.

| metric | value | basis |
|---|---|---|
| Realized P&L (log `pf_contrib` sum) | **+65.36** | WMT 52.14 + META 13.22 |
| Realized P&L (broker gross) | **+110.162** | WMT +97.17 + META +12.992 (`today_turnover`, re-read live) |
| NAV uplift | +106.536 | 100041.536 − static_nav_basis 99935; residual **~3.626 = unitemized fees** (API does not itemize — residual, not a verified fee figure) |
| R_realized (sum) | **0.68912** | WMT 0.524 + META 0.16512 |
| risk_realized actually sized onto trades | **179.62** | WMT 99.54 + META 80.08 (vs 200.00 intended — R5) |
| Profit factor | **undefined** | gross profit 65.36 / gross loss 0.00 — zero losing bullets; reported as undefined, not infinity |
| Max drawdown (realized equity path) | **$0.00 (0.00%)** | cumulative +52.14 → +65.36 (log) and +97.17 → +110.162 (broker) are both monotonic; n=2 trades — statistically meaningless at this sample size |
| Executed order count | 4 fills + 1 cancel of strategy legs | vs ceiling 200 executed/day — 2% used |

Alternate bases carried so nothing is smoothed over (all documented in shards, log not rewritten):
WMT fill-basis R **1.783** / pf_contrib 97.17 = broker gross (`1500_reconcile.md` D2); WMT sized-P&L basis
R **0.9762** / 97.17 (`1430_report.md` §6, staged correction that never reached the committed row — the
1545 fold deliberately committed the raw schema-formula row instead); META recompute from actual fill
(615.24) gives risk 78.68 vs logged gate value 80.08 (`1445_report.md`).

## 4. Reject mix per setup_class (decision-log rows; a reject = evaluation without a fill)

| setup_class | evaluations | rejects | executed | reject rule |
|---|---|---|---|---|
| UR1 | 0 | 0 | 0 | — |
| DR1 | 0 | 0 | 0 | — |
| FS-reversal | 2 (GOOG, META) | **1 (GOOG)** | 1 | §0.3 rule 1 blackout working-window lapse — gate R1–R8 all passed |
| FS-continuation | 2 (LLY, WMT) | **1 (LLY)** | 1 | §0.3 rule 1 blackout working-window lapse — gate R1–R8 all passed |
| FS-sideways | 0 | 0 | 0 | — |
| (no setup — 1545 NONE row) | 1 tick | 0 rule-rejects | 0 | entry_window closed before scan; R1–R8 never evaluated — not a setup reject |

**R1–R8 refused exactly 0 setups. Both non-traded gate-passes died on the clock, not on a risk limit.**
Scan-side structural non-signals were deliberately scoped out of the log (lead decision, recorded in
`1315/1430/1445_report.md`): 42 total across the three scanned ticks (1315: 11, 1430: 19, 1445: 12; reasons
`no_setup_pattern_completed` / `current_bar_is_not_an_EXE_sign`), present only in the scan shards.

## 5. Reconciliation gaps and source-data flags (not repaired — reported)

1. **WMT dual basis** (log 0.524/52.14 vs broker-realized 97.17): committed row matches the schema formula
   on sized prices; the corrected-basis row from `1430_report` was never pushed and the 1545 fold chose the
   raw row. Settling this means appending a correction row citing order 3299772 — flagged for the lead,
   not done unilaterally.
2. **N91** — committed META row carries `exit_reason=stop` although the stop leg filled 0.232 **above**
   entry (+12.992). A flatten counted as stop performance; correction would move win/loss attribution —
   lead's call, row untouched.
3. **N55 / §11** — no native stop order is representable via `sim_trade_input_order` (LIMIT/MARKET only,
   no trigger field). WMT's 127.78 protective leg was never placed; logged stop/risk are sizing constructs,
   not resting protection. META's stop was a resting sell-limit that marketably filled at 615.472.
4. **Coverage** — scans were slices: 13/503 (1315), 20/503 (1430), 13/503 (1445) names; 490+ names
   unscanned at 1315/1445. Absence of further signals is only claimed for the scanned slice.
5. **Fees** — ~3.626 implied today; API does not itemize.
6. Minor: committed WMT `pf_contrib` reads 52.14; R×risk recomputes to 52.16 (2-cent rounding in the
   folded row, flagged only).

## 6. Files

- Consolidated log: `cloud/state/logs/DECISION_LOG.csv` — re-staged byte-identical (`STAGE_LOG_IDENTICAL`);
  no append was due.
- This report: `cloud/state/runs/2026-11-18/1605_eod_report.md`.
- Push: `/data/workspace/pam_state.sh` run this fire; PUSHED / NO_LOCAL_CHANGES evidence and remote SHA reported in the run output.
