# 1500 RECONCILE — 2026-11-18T20:00Z / 15:00:55 ET

**Role:** pam-3-executor · **Account:** <ACCOUNT_ID> / market 100 `Moomoo x Qoder AI Paper Trading Agent Challenge` (account_type 2, confirmed via `sim_trade_account_list`) · **Family:** `sim_trade_*` only; no `account_*` call.
**Scope:** reconcile the LIVE paper book against (a) the staged 1430 run artifacts in `/data/out` and (b) `cloud/state/logs/DECISION_LOG.csv` at repo head `c5d9326`. Read-only — no order placed, amended or cancelled, nothing to flatten.

## Headline

The book is **FLAT** and **clean**. Exactly one order pair is new since the 1315 tick: the **WMT short FS-continuation round trip** from the 1430 tick. The broker truth matches the staged `1430_exec.*` record on every order field. **Three reconciliation gaps are non-order** (staged-not-pushed, a missing DECISION_LOG row, and a never-placed stop leg) and are listed below.

## Broker state at 15:00:55 ET (verbatim source rows in `1500_broker_snapshot.csv`)

| Read | Result |
|---|---|
| `sim_trade_cash_info` | total_asset **100,030.534**, balance 100,030.534, hold 0, mv 0, long_mv 0, short_mv 0 |
| `sim_trade_position_list` | WMT row only: **qty 0**, qty_avbl 0, mv 0, cost 0, today_turnover/profit **97.17** → flat |
| `sim_trade_history_order_list` (16 rows, 11-16→11-18) | all terminal — status 4 (filled) or 5 (cancelled). **Zero resting/working orders.** |
| WMT orders | 3299772 SELL 158 LIMIT 127.15 → filled 158 @ **127.435**; 3299774 BUY 158 LIMIT 126.82 → filled 158 @ **126.82**. No third WMT order of any type. |

## Reconciliation checks

| # | Check | Verdict |
|---|---|---|
| 1 | Account identity = <ACCOUNT_ID> / market 100 / type 2 | **MATCH** |
| 2 | Book flat, no working orders | **CONFIRMED** (qty 0; 0 non-terminal orders) |
| 3 | Entry order 3299772 id/qty/limit/fill vs exec record | **MATCH** (158 @ 127.15, fill 127.435) |
| 4 | Target order 3299774 id/qty/limit/fill vs exec record | **MATCH** (158 @ 126.82, fill 126.82) |
| 5 | Cash bridge 99,935.37 → 100,030.534 | **CONSISTENT**: +95.164 net; position P&L +97.17 gross; residual **2.006 = fees** (API does not itemize; not verified against a fee schedule) |
| 6 | Entry within §6 zone [127.15, 127.465] | **YES** — fill 127.435 ≤ upper bound 127.465 |
| 7 | Entry inside 09:30–15:30 and outside 13:45–14:15 blackout | **YES** — entry created 14:38:30 ET, filled 14:38:39 ET |

## Discrepancies (no order-side repair possible or needed)

### D1 — Stop leg 127.78 was never placed (`null`), so `risk_realized 99.54` is designed, not realized
`sim_trade_input_order` on <ACCOUNT_ID> exposes only `order_type` 1=LIMIT / 3=MARKET and no `aux_price`/trigger field, so a **BUY STOP** protection leg is not representable. The position was naked above 127.78 for the whole 14:38:39–14:56:27 hold (~18 min), protected only by active polling. The log row's `stop 127.78` / `risk_realized 99.54` are therefore the **sized** risk, not a live-risk figure. This is STRATEGY §11 ("short bracket = entry + Limit BTC target + Buy Market protection") unmet by API, not by discretion. Flag for the standing-constraint item N55.

### D2 — Favorable fill makes the logged R multiple understate the trade by ~3.4×
Entry filled **127.435**, i.e. 0.285 **better** than the 127.15 sell limit. The schema's `entry` is "as sized", so the row is internally correct, but on a fill basis:

| | logged (sized: entry 127.15) | fill basis (entry 127.435) |
|---|---|---|
| risk = 158 × |entry−stop| | 99.54 | **54.51** (158 × 0.345) |
| R_realized | 0.524 | **1.783** (0.615 / 0.345) |
| pf_contrib (R × risk) | 52.14 | **97.17** (equals gross P&L) |
| notional | 20,089.70 | 20,134.73 |

Recommendation (lead's call, not done unilaterally): keep the row as written but have pam-report note both bases, or adopt fill-based realized R for the R-stats. The 1430 row has **not been pushed**, so this can still be settled before it enters `DECISION_LOG.csv`.

### D3 — The executed WMT trade is not yet in `DECISION_LOG.csv`, and the 1430 artifacts are not on origin
- `DECISION_LOG.csv` at head `c5d9326` holds **only** the two 1315 rejects (GOOG, LLY). The WMT executed row exists only as the staged shard `/data/out/.../1430_exec_log.csv`. **pam-report must fold it in** or the round trip is unlogged.
- `/data/out/cloud/state/runs/2026-11-18/1430_{scan,gate,exec}.*` exist on the local stage but **not on origin**: head `c5d9326` was committed 14:03 ET, before the 14:38 entry, and is only a docs/prompt patch. The 1430 run's commit has not landed.
- Per delegation, this session did **not** run the push stage; the lead owns the single push of the staged 1430 set plus this reconcile note.

### Superseded, not a live discrepancy
- The 09:15 pam-health snapshot's cash **99,333.39** is stale/superseded by the gate's 99,935.37 and today's live 100,030.534; its two "resting" AAPL test orders (3298464, 3298460) are status 5 cancelled (verified again this read).

## Flatten / close-out
Nothing to flatten — book is flat with no working orders. The 15:45 ET flatten duty is a **no-op** unless a new position opens before then.

## Files
- This report: `cloud/state/runs/2026-11-18/1500_reconcile.md`
- Broker truth: `cloud/state/runs/2026-11-18/1500_broker_snapshot.csv`
