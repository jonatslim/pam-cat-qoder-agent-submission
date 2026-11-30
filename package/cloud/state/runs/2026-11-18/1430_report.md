# 1430 TICK REPORT — 2026-11-18 (M15, normal full session)

**Role:** pam-4-report — sole writer of `cloud/state/logs/DECISION_LOG.csv`. No order tools used, no order placed, amended or cancelled by this role.
**Account of record:** <ACCOUNT_ID> / market 100 `Moomoo x Qoder AI Paper Trading Agent Challenge` (account_type 2, paper). All reads in this tick were `sim_trade_*`; no `account_*` tool was called.
**Repo head at fold-in:** `c5d9326` (DECISION_LOG carried header + 2 rows: the 1315 GOOG and LLY rejects).
**Stage rule:** everything below was read from and written to `/data/out` only. `/data/workspace/pam_state.sh` was NOT run — the lead owns the single push.

## 1. Outcome in one line

One signal (WMT, FS-continuation short) → gate PASS on all of R1–R8 → entry `SELL 158 @ 127.15` filled **127.435**, target `BUY 158 @ 126.82` filled **126.82**, book **FLAT**, broker-realized P&L **97.17 USD**, NAV **100,030.534**. Protective stop leg **never placed** (API limitation, D1 below). One row appended to the log; the two 1315 rows were not touched.

## 2. Scan coverage — 20/20, no gaps

- Source: `1430_scan.json` / `.md`, fire 2026-11-18T19:30:00Z (14:30 ET), M15, `signal_bar` 1795030200 s (14:30 ET bar-END label covering 14:15→14:30).
- Universe: `quote_stock_screen` (US, mktcap ≥ 1.5e14, sort by mktcap desc, limit 25) paginated with `has_more=true, next_key=25, total=119`, intersected with `cloud/universe/sp500_moomoo.csv`, **first 20 by cap rank**.
- `names_scanned_count` = **20**, `names_not_scanned_cap_prefix` = **[]** — no member was dropped, no scan budget shortfall, no tool error.
- **5 cap-prefix names were skipped as non-members** of the universe file (verbatim from scan): `US.SPCX (SpaceX)`, `US.TSM (Taiwan Semiconductor)`, `US.BRK.A (Berkshire Hathaway-A)`, `US.SKHY (SK hynix)`, `US.ASML (ASML Holding)`.
- Bars: all 20 names returned **60 closed M15 bars**, cadence 900000 ms verified; no still-forming bar taken; §2 floors all pass (min close 127.30 WMT; smallest 50-day average volume ≈ 3.02M/day).
- `errors` = `[]`.

## 3. The one signal — WMT short

`scan.py --stop-mode bar --target-rr 2.0` (verbatim JSON is in `1430_scan.md` and `1430_scan.json`):

| Field | Value |
|---|---|
| class / direction | `FS-continuation` / short (bear) |
| level (group_bars 6, k 5) | 127.365 |
| entry_zone | [127.15, 127.465] → entry used **127.15** (bear → zone low) |
| stop (`bar` candidate) | **127.78** (atr candidate 127.8043, swing null) |
| target | **126.82** |
| delivered RR | **0.524** vs nominal `target_rr` 2.0 |
| close / ATR20_exp / SMA50 | 127.30 / 0.5043 / 127.3776 |
| flow / exe_sign | down / bearish |

Other 19 names produced no signal for structural reasons recorded per name in `1430_scan.md` (`no_setup_pattern_completed` ×15, `current_bar_is_not_an_EXE_sign` ×4).

Sizing (`scripts/sizing.py`, NAV 99,935 static): size **158** (qty_raw 158.7302, floor shortfall 0.46%), notional **20,089.70**, `risk_intended` 100.00, `risk_realized` **99.54**, flags `[]`, `pass: true`.

## 4. Gate verdict — PASS

Source: `1430_gate.json` / `.md`. **Gate read 2026-11-18T19:37:38Z (14:37:38 ET)** — this timestamp is the row's `ts`.

| Rule | Adjudication |
|---|---|
| R1 | PASS — risk 99.54 ≤ 100 (stop distance 0.63, 158.7302 floored to 158) |
| R2 | CLAMP OFF (clamp, not filter) — atr20 0.3962% ≥ 0.29% threshold; flags [] |
| R3 | PASS — projected open notional 20,089.70 ≤ book_cap 99,935.37 (100% live NAV) |
| R4 | PASS — 158 ≥ 1 share |
| R6 | PASS — 20,089.70 ≤ 35,000 per-name cap; broker short capacity 1306 |
| R7 | DOES NOT BIND — 1-name book $20,089.70, far under the $70,000 ≤2-name trigger |
| R8 | PASS — cash after fill 79,845.67 ≥ 5,000 floor |
| blackout | PASS — see §7 |
| entry_window | OPEN — normal session, entries_stop 15:30, close_out 15:45 |

Gate sizing re-run against the **live** flat book (NAV 99,935.37) was arithmetically identical to scan's: size 158 / notional 20,089.70 / risk 99.54 / RR 0.524 / flags [] / pass true. The only delta was the NAV basis ($0.37), which changed no cap state.

## 5. Execution sequence

Source: `1430_exec.json` / `.md` / `1430_exec_log.csv`, reconciled against `1500_reconcile.md` + `1500_broker_snapshot.csv`.

| # | Leg | Order | Result |
|---|---|---|---|
| 1 | Entry | `sim_trade_input_order` SELL 158 US.WMT LIMIT 127.15 → **3299772**, ret_code 0 | FILLED 158 @ **127.435**, 14:38:39 ET |
| 2 | Target | `sim_trade_input_order` BUY 158 US.WMT LIMIT 126.82 → **3299774**, ret_code 0 | FILLED 158 @ **126.82**, 14:56:27 ET — this order *is* the exit |
| 3 | Stop 127.78 | **never placed** — see D1 | n/a |

- The entry fill 127.435 is **better** (higher) than the 127.15 sell limit; the bid was above the limit when the order landed. It is not worse than the sized edge and it is inside the §6 entry zone [127.15, 127.465].
- Hold time 14:38:39 → 14:56:27 ET ≈ 18 minutes. `exit_reason` = `target`.
- Post-fill state: `sim_trade_position_list` WMT qty 0; `sim_trade_cash_info` mv 0, long_mv 0, short_mv 0, hold 0; `sim_trade_history_order_list` non_terminal_order_count **0**, 16 rows all terminal.

### D1 — the protective stop leg at 127.78 was NEVER placed (recorded, not hidden)

`sim_trade_input_order` on <ACCOUNT_ID> exposes only `order_type` **1 = LIMIT / 3 = MARKET** and **no stop/trigger (`aux_price`) field**. A native BUY STOP at 127.78 is therefore **not representable** on this API. The short was unprotected above 127.78 for the whole ~18-minute hold, protected only by active quote monitoring (the executor's stated plan was a BUY MARKET flatten on a 127.78 breach). The target filled first, so no manual stop-out was required and no loss occurred.

Consequences for the log:

- `stop 127.78` and `risk_realized 99.54` are the **designed / sized** values, not a live-risk measurement of what was actually resting on the book.
- This is STRATEGY §11 ("short bracket = entry + Limit BTC target + Buy Market protection") unmet by API capability, not by discretion. It is carried on the row's `rule_ref` as `§11 protective stop leg unrepresentable on sim_trade_input_order (N55)`.
- It is **not** in `reason_if_rejected`: nothing was rejected and the trade executed. Putting a capability gap in the reject column would misstate the gate's behaviour.

## 6. The two inconsistent numbers in `1430_exec_log.csv` — resolved

### 6.1 `R_realized`: 0.524 → **0.9762** (sized basis)

The shard had written `0.524`, which is the **nominal delivered reward:risk** of the limit edge — `(126.82 − 127.15) / (127.15 − 127.78)` — and not a realized R-multiple at all. The row's own sized basis gives:

actual gross P&L 97.17 / `risk_realized` 99.54 = **0.9762**.

Both bases, shown so nothing is smoothed:

| Basis | Risk denominator | R_realized | Arithmetic |
|---|---|---|---|
| **(a) sized basis — used in the column** | 99.54 (158 × 0.63, entry 127.15 / stop 127.78) | **0.9762** | 97.17 / 99.54 = 0.976190… |
| (b) fill basis | 54.51 (158 × 0.345, fill 127.435 / stop 127.78) | 1.7826 | 97.17 / 54.51 = 0.615 / 0.345 |

**Why the sized basis:** the pam-log schema defines `risk_realized` as `size × |entry − stop|` on the three prices **as sized**, and `R_realized` is the companion realized multiple on that same denominator; `entry` is explicitly "as sized", not the fill. Using the sized basis keeps `R_realized × risk_realized` internally exact and keeps one denominator per row. The fill basis is recorded here and in `1430_report.json` because it is the honest measure of capital actually at risk (the favorable fill cut per-share risk from 0.63 to 0.345), and it shows the trade was ~1.8R in reality rather than the 0.52R the nominal RR implies.

### 6.2 `pf_contrib`: 52.14 → **97.17**

`pam-log` defines `pf_contrib = R_realized × risk_realized`. The shard's `52.14` is that formula applied to the **wrong** `R_realized` (0.524 × 99.54 = 52.16) and therefore reports a phantom profit that never hit the account. With the corrected `R_realized` 0.9762 the formula yields **97.17**, which equals the venue's realized P&L exactly — the two definitions agree, so there is no schema conflict to trade off. `pf_contrib` on the row is **97.17 USD**, matching `1500_broker_snapshot.csv` `today_turnover = 97.17` and `1430_exec.json` `realized_pnl_usd = 97.17`. The 52.14 is superseded and explained here.

### 6.3 Cash bridge (context for the P&L figure)

NAV 99,935.37 (gate read) → 100,030.534 (15:00:55 ET) = **+95.164 net**. Gross position P&L 97.17; residual **2.006 USD = fees** (the API does not itemize; not verified against a fee schedule). The row logs the **gross** figure, as the schema's `pf_contrib` asks for R-based contribution.

## 7. Session context

- `closed_dates.csv` 2026-11-18 = **normal** full session: entries_stop 15:30 ET, close_out 15:45 ET.
- The **13:45–14:15 ET blackout had already passed** (FOMC October minutes, `event_blackout.csv` star 5) at the 14:37:38 ET gate read — 22 minutes past its end. The next blackout row is 16:00 ET star 1, after entries_stop, so it cannot affect an entry.
- **Entries were open at 14:37** with 53 minutes of window left; the fill at 14:38:39 ET was inside 09:30–15:30 and outside all blackout windows.
- No flatten was required: the target closed the position at 14:56:27 ET, 49 minutes before close_out. The 15:45 duty was a no-op.

## 8. Fold-in decisions (and why)

| Column | Value | Reason |
|---|---|---|
| `ts` | `2026-11-18T19:37:38Z` | Schema: UTC of the **evaluation**. The gate read at 19:37:38Z is when the decision was made — not the 19:30 fire time and not the 19:30 signal-bar close. |
| `ticker` | `WMT` | Normalized bare + upper. The venue echoes `WMT` for a `US.WMT` send; joining on `US.WMT` would silently produce zero matches. |
| `book` | `loose` | `scan.py`'s level 127.365 (group_bars 6 / k 5) is the scanner's own read; no independently-found LP confluence was verified. Per the skill, almost every cloud row is `loose` — the honest value. |
| `entry` | `127.15` | The sized limit edge, **not rounded** to 127.20 or to the fill. Rounding would silently change size, risk and RR. |
| `signal_bar` | `1795030200` | Seconds. Scan emits ms (`1795030200000`); the column convention in the two existing rows is seconds. |
| `fill_price` | `127.435` | Verbatim venue `avg_fill_price`. Kept at 3 decimals rather than forced to 2: rounding to 127.44 would falsify a readback value and break the 97.17 reconciliation. |
| `gate_results` | `R1 P;R2 clamp-off 0.3962;R3 P;R4 P;R6 P;R7 n/b;R8 P` | Matches the terse style of the two existing rows. R2 is a clamp, not a veto; R7 does not bind. |
| `reason_if_rejected` | empty | Executed. D1 lives in `rule_ref` + this report, not here. |
| `rule_ref` | `§2.1 R1-R8 passed; §11 protective stop leg unrepresentable on sim_trade_input_order (N55)` | Names both the pass and the capability gap. |

## 9. Log state written

`cloud/state/logs/DECISION_LOG.csv`: header (23 cols) + **2 pre-existing rows, byte-identical to head c5d9326** + **1 appended WMT row**. No existing row was edited, re-quoted or reordered. Data rows total **3**.

## 10. Files

- `cloud/state/logs/DECISION_LOG.csv`
- `cloud/state/runs/2026-11-18/1430_report.md` (this file)
- `cloud/state/runs/2026-11-18/1430_report.json`
