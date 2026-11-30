# CLOSE-OUT SUMMARY — ET session date 2026-11-18 (pam-4-report, fired ~16:31 ET / 21:31 UTC)

**Transport:** `sh /data/workspace/pam_state.sh --fetch-only` -> `FETCHED fc9fa9f9b80a7b96c4353d6dce47cef13954e2c3`
(remote verified identical). Log push this fire: `NO_LOCAL_CHANGES HEAD=fc9fa9f9 remote_verified=fc9fa9f9` —
every decision-bearing shard row was already in `cloud/state/logs/DECISION_LOG.csv`; appending again would
double-count fills. No committed row was rewritten, reordered or re-quoted.

**Account of record:** <ACCOUNT_ID> / market 100, `Moomoo x Qoder AI Paper Trading Agent Challenge`,
account_type 2 (paper). Read-only via `sim_trade_*` only; no `account_*` call; no order placed/amended/
cancelled; decoy wallets not queried.

## 1. Fold audit — runs/2026-11-18/* vs the 23-column log

| shard | decision content | disposition |
|---|---|---|
| `1315_report.json` | GOOG, LLY gate-pass-but-unplaced rejects (ts 18:39:00Z) | in log verbatim (rows 1–2) |
| `1430_exec_log.csv` / `1430_report.json` | WMT short round trip 3299772/3299774 | folded verbatim at 1545 (row 4) |
| `1445_report.json` | META long, consolidated with fills/exits (R 0.16512, pf 13.22) | in log (row 3) |
| `1445_executor.csv` | raw META variant (R 0.14, pf 11.59, entry 615.265 pre-fill) | superseded by consolidated row; not re-appended |
| `1545_report_log.csv` | ticker=NONE, entry_window closed at 15:30 ET | in log (row 5) |
| `0915_pam-health.csv`, `1500/1530_broker_snapshot.csv`, `*_scan/gate/exec/reconcile` md+json | health checks, readbacks, pipeline evidence | not decision rows; stay as audit shards |

Log final state: header + **5 data rows**, tickers bare-upper (GOOG LLY META WMT NONE).

## 2. Live reconcile this fire (21:31Z, sim_trade_* on <ACCOUNT_ID>)

- `sim_trade_cash_info`: balance = total_asset **100041.536**, hold 0, mv 0 — unchanged since 1530/1545/1605
  reads; nothing moved after close_out. Cash floor 5000 (R8) headroom 95041.536.
- `sim_trade_position_list`: 2 rows, **both qty=0** (WMT profit 97.17, META profit 12.992) — book **FLAT**.
- `sim_trade_history_order_list` (1794787200000000–1795132800000000, has_more=false): 19 rows, **all
  terminal, zero resting**. Strategy legs match the log: 3299772 SELL158@fill 127.435; 3299774 BUY158@126.82;
  3299822 BUY56@615.24; 3299828 SELL56@615.472; 3299829 cancelled 0-fill. 8 `PAM probe/control/GTC-TEST`
  rows (AAPL/KHC/NVDA/SPY, qty 1, all cancelled, cum_qty 0) are smoke tests, not strategy evaluations —
  no log rows; 2026-11-17 SPXW rows are pre-session mechanism tests.
- **Closed: flat, zero resting, zero unresolved fills.**

## 3. Session economics — computed from the log's `risk_realized` column (never `risk_intended`)

| metric | value | basis |
|---|---|---|
| Closed trades | 2 (both winners) | WMT target exit; META stop-class exit |
| **R_realized (sum)** | **+0.68912** | 0.524 (WMT) + 0.16512 (META) |
| Realized P&L (pf_contrib sum) | **+65.36** | 52.14 + 13.22 (log basis) |
| Realized P&L (broker gross) | **+110.162** | today_turnover 97.17 + 12.992, re-read live |
| risk_realized sized onto trades | **179.62** | vs 200.00 intended (META size capped by the 35000 per-ticker notional limit: 56 shares, risk 80.08) |
| **Profit factor** | **undefined** (65.36 / 0.00) | zero losing bullets — reported as undefined, not infinity |
| **Maximum drawdown** (realized cumulative, ts-ordered 52.14 -> 65.36) | **$0.00 / 0.00%** | monotonic path; n=2 — statistically meaningless at this sample size |

## 4. Reject mix per setup_class (reject = evaluation with no fill)

| setup_class | evaluations | executed | rejects | reject rule |
|---|---|---|---|---|
| UR1 | 0 | 0 | 0 | — |
| DR1 | 0 | 0 | 0 | — |
| FS-reversal | 2 (GOOG, META) | 1 | **1 (GOOG)** | §0.3 rule 1 blackout working-window lapse — R1–R8 all passed |
| FS-continuation | 2 (LLY, WMT) | 1 | **1 (LLY)** | §0.3 rule 1 blackout working-window lapse — R1–R8 all passed |
| FS-sideways | 0 | 0 | 0 | — |
| (NONE tick) | 1 | 0 | 0 rule-rejects | entry_window closed pre-scan; not a setup reject |

**R1–R8 refused 0 setups; both gate-passes lost to the clock, not to a risk limit.** Scan-side structural
non-signals (42 across 1315/1430/1445) remain out of the log by the lead's scoping decision; they exist
only in the scan shards.

## 5. Standing flags (reported, not repaired — rows belong to other roles)

1. **WMT dual basis** — log R 0.524/52.14 (sized-price formula) vs broker-realized 97.17 (fill basis
   R 1.783). Settling needs a correction row citing order 3299772; lead's call.
2. **N91** — committed META row carries `exit_reason=stop` though the exit leg filled 0.232 **above** entry
   (+12.992). Correction would move win/loss attribution; lead's call.
3. **N55** — no native stop representable via `sim_trade_input_order`; logged stops are sizing constructs.
4. **Fees** — NAV uplift 106.536 vs log-basis 65.36 / broker 110.162 leaves ~3.626 unitemized residual;
   API does not itemize.
5. **Coverage** — scans were slices (13/20/13 of 503 names); absence of signals is claimed only for the
   scanned slice.
