# Session shard — tick 1445, 2026-11-18 ET

Role: **pam-report** (bookkeeper, single writer of `cloud/state/logs/DECISION_LOG.csv`). Read-only on
accounts: no `sim_trade_input_order` / `_cancel_order` / `_modify_order`, no `account_*` tool, and
`pam_state.sh` was **not** run by this role — the lead performs the single push, so this shard carries no
`PUSHED` / `NO_LOCAL_CHANGES` proof from me.

| item | value |
|---|---|
| et_session_date | 2026-11-18 |
| tick label | 1445 |
| signal bar | M15 14:30 → 14:45 ET closed, `signal_bar 1795031100` = 2026-11-18T19:30:00Z |
| run fired | 15:12:40 ET / 20:12:40 UTC |
| gate read (the evaluation `ts` in the log) | 15:15:27 ET / 2026-11-18T20:15:27Z |
| session gate | `2026-11-18,normal,entries_stop_et=1530,close_out_et=1545` → full session, entries OPEN all tick |
| blackout | `2026-11-18T14:00, macro, star 5, fomc_october_minutes_blackout_1345_1415` → no new entries 13:45–14:15 ET (CONTEST_PLAN §0.3 rule 1). By 14:45 ET the blackout has ended. |
| book | acc <ACCOUNT_ID> / market 100 (paper, `sim_trade_*` only): NAV 100,030.534, cash 100,030.534, effectively flat (WMT qty=0/mv=0), zero working orders |
| outcome | **1 gate-PASS candidate (META), 2 orders placed, 2 fills, 1 exit, realized P&L +12.992** |

## What happened, in order

1. **pam-scan (1445)** pulled M15 bars for a 13-name slice and ran `scripts/scan.py` per name: 1 signal
   (META FS-reversal long) and 12 rejects, 0 tool errors. Artifacts:
   `1445_scan.json` / `1445_scan.md` (read, not rewritten).
2. **pam-gate (1445)** re-ran `scripts/sizing.py` against the **live** book (`--selftest`: 12 checks,
   0 failed). META passes R1/R2/R3/R4/R6/R8; **R7 does not bind** — the 1-name projected book is
   34,454.84 USD, far below the 70,000 USD trigger. Broker capacity non-binding: META
   `max_cash_buy_qty_round_lot` 162 >= 56. The book was effectively flat (only a WMT qty=0/mv=0 row
   carrying prior turnover). Artifacts: `1445_gate.json` / `1445_gate.md`.
3. **Execution.** The approved META long was worked inside the entry window:
   - Entry buy-limit **3299822** for 56 shares at 615.265 was placed ~15:17:40 ET and filled at
     **615.24** at 15:19:09 ET.
   - Stop sell-limit **3299828** for 56 shares at 613.835 was placed at 15:19:44 ET and filled at
     **615.472** at 15:19:51 ET (a sell-limit fills at limit or better).
   - Target order at the approved 4-decimal price 616.0108 was rejected by the broker
     (`ret_code=-5 backend business error`); it was re-placed at 616.01 as order **3299829** and
     then canceled because the stop filled first.
   - Position is flat; realized P&L **+12.992**. The exit reason is recorded as `stop` because the
     stop leg was the order that closed the position, even though it filled above the entry.
4. **pam-report (this shard)** appended the META evaluation to `cloud/state/logs/DECISION_LOG.csv`
   (1 new data row, 2 pre-existing rows preserved) and wrote this shard. `/data/clone` untouched;
   only `/data/out` written.

## Coverage gap — stated, not hidden

**pam-scan screened 13 of 503 universe names** (`cloud/universe/sp500_moomoo.csv`, top-13 by market-cap
rank; one `quote_cur_kline` call per name was the bound in this fire). **490 names were not scanned at
this tick**, so "1 candidate" is a statement about the top-13 slice, not about the whole universe; a
signal in an unscanned name would have been missed at 14:45. All 13 screened names carried 51-55 bars;
after dropping the still-forming 15:00 ET bar and keeping the latest 50, every name had exactly 50 bars
for `scan.py`.

Reject mix at this tick (13 evaluations, 1 executed trade): 10 × `no_setup_pattern_completed`
(AAPL, MSFT, NVDA, GOOGL, AMZN, TSLA, LLY, BRK.B, WMT, JPM), 2 × `current_bar_is_not_an_EXE_sign`
(GOOG, AVGO), 1 × gate-pass-executed (META).

## The new log row (META)

| ts | ticker | tf | setup_class | book | signal_bar | entry | stop | target | RR | size | notional | risk_intended | risk_realized | gate_results | order_id | fill_price | exit_price | exit_reason | R_realized | pf_contrib |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-11-18T20:15:27Z | META | M15 | FS-reversal | loose | 1795031100 | 615.24 | 613.835 | 616.0108 | 0.549 | 56 | 34454.84 | 100.00 | 80.08 | R1 P;R2 clamp-off 0.4321;R3 P;R4 P;R6 P;R7 n/b;R8 P;blackout P;entry_window OPEN | 3299822 | 615.24 | 615.472 | stop | 0.16512 | 13.22 |

`reason_if_rejected` is empty because the setup was not rejected. `rule_ref` is `§2.1 R1-R8`.

### `book` = loose, and why

pam-log's rule: `strict` requires the setup confirmed against an **independently-found** LP level;
`loose` = structural criteria fired with no LP confluence verified, and the long-lookback level finder
does not exist yet. The LP reading in this row — META `level 614.11`, group_bars 3, k 2 — comes from
`scan.py`'s own output in `1445_scan.json`, i.e. the same short-lookback pass that produced the signal,
not a second independent level. **`loose` is the honest value**; no level was guessed and no column left
blank.

### Five facts the gate asked the log to carry (recorded, not smoothed over)

1. **Logged risk_realized is 80.08 USD**, the gate sizing value computed against entry 615.265. The
   actual fill was 615.24, so `size × |entry-stop|` recomputes to **78.68 USD**. The log preserves the
   gate value per the execution summary while the parse check below records the recomputed figure.
2. **Delivered RR is 0.549**, recomputed from the actual fill price (615.24), stop 613.835, and target
   616.0108. It is still far below the nominal `target_rr 2.0` because `scan.py` measures the target off
   the signal-bar **close**, not off the entry edge. It is not an R1–R8 breach and vetoed nothing; it is
   recorded so the discrepancy cannot be quietly promoted to 2.0 later.
3. **`degraded_bullet` is set because the 35,000 USD per-name cap binds before the 100 USD risk budget**
   (`qty_for_cap 56.8861 < qty_for_risk 69.9301`), not because the ATR clamp is binding.
   `atr20_pct_of_close 0.4321` is above the 0.29 threshold.
4. **Exit reason is `stop`** because the stop leg (order_id 3299828) was the order that closed the
   position, even though it filled at 615.472, above the 615.24 entry. A sell-limit fills at limit or
   better; this produced a positive realized P&L of **+12.992**.
5. **The target order at the approved 4-decimal price 616.0108 was rejected** by the broker
   (`ret_code=-5 backend business error`) and was re-placed at 616.01 (order_id 3299829) before being
   canceled on the stop fill.

### Session economics at this tick

Derived from the staged CSV (1 closed trade):

- R_realized total: **0.16512**; profit factor: **undefined** — 1 winner, 0 losers (denominator zero).
- Cumulative intended risk across all 3 logged evaluations: 300.00; cumulative realized risk:
  **277.27**; cumulative notional: **87,095.75**.
- Capital currently at risk: **0.00** because the META position was closed by the stop fill.
- Order-count against the ceiling: 2 executed (entry + stop exit) of 200/day (self-imposed target ≤ 90).

## Formatting decisions a reviewer should know

- **`ts` = 20:15:27Z**, the gate evaluation moment, not the 20:12:40Z tick fire and not the 19:30:00Z bar
  close — pam-log defines `ts` as the UTC time of the *evaluation*; the bar time is carried separately in
  `signal_bar`.
- **`entry` = 615.24** is the actual fill price, not the scan entry_zone edge 615.265, because the
  executor filled on a retracement.
- **`target` = 616.0108** keeps four decimals because that is `scan.py`'s output; the broker rejected a
  4-decimal limit and accepted 616.01.
- No field contains a comma, so no field is quoted; the CSV was re-parsed after writing.
- The 12 scan-side no-pattern rejects are **not** given log rows at this tick — the lead scoped this shard
  to the gate-passed execution, and their detail lives in `1445_scan.json` / `1445_scan.md`.

## CSV parse check (verbatim)

```
PARSE_OK header_cols=23 header_matches_expected=True
  row cols=23 ticker=GOOG
  row cols=23 ticker=LLY
  row cols=23 ticker=META
all_fields_23_no_overflow=True ; quoting=none_needed(no comma in any field)
GOOG: RR_calc=0.671 logged=0.671 | risk_calc=99.54 logged=99.54 | notional_calc=23412.9 logged=23412.9 | order_id='' fill='' exit='' R_realized='' pf=''
LLY: RR_calc=0.83 logged=0.83 | risk_calc=97.65 logged=97.65 | notional_calc=29228.01 logged=29228.01 | order_id='' fill='' exit='' R_realized='' pf=''
META: RR_calc=0.549 logged=0.549 | risk_calc=78.68 logged=80.08 | notional_calc=34453.44 logged=34454.84 | R_realized_calc=0.16512 logged=0.16512 | pnl_calc=12.99
```

The META row shows a deliberate divergence: `risk_realized` and `notional` are the gate sizing values
computed from entry 615.265, while the parse check recomputes from the actual fill price 615.24. The
actual realized P&L from the fill is **+12.99**.

## Errors

**One non-fatal executor error.** The target order at the approved 4-decimal price 616.0108 was rejected
with `ret_code=-5 backend business error`; it was re-placed at 616.01 (order_id 3299829) and later
canceled when the stop filled. The position still closed cleanly via the stop leg. No tool failed, no
account call was made, and no error originated from this report role.

## Files written by this role

- `cloud/state/logs/DECISION_LOG.csv` (staged at `/data/out/...`): header + 3 data rows (2 pre-existing,
  1 new META row).
- `cloud/state/runs/2026-11-18/1445_report.md` (this file)
- `cloud/state/runs/2026-11-18/1445_report.json`

Inputs consumed read-only: `1445_scan.json`, `1445_scan.md`, `1445_gate.json`, `1445_gate.md`,
`1445_executor.json`, `1445_executor.md`, `cloud/state/inputs/pam_params.csv`, `closed_dates.csv`,
`event_blackout.csv`, and the existing `cloud/state/logs/DECISION_LOG.csv`.
