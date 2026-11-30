# PAM Executor Report — 2026-11-18 1445 ET

- **Role:** pam-executor
- **Tick:** 2026-11-18 14:45 ET (label `1445`)
- **Account:** <ACCOUNT_ID> / market 100 (paper)
- **Symbol:** US.META (META)
- **Direction:** long
- **Setup class:** FS-reversal

## Approved trade

| Field | Value |
|-------|-------|
| Entry limit | 615.265 |
| Qty | 56 |
| Stop | 613.835 |
| Target | 616.0108 |
| Approx. notional | $34,454.84 |
| Approx. risk | $80.08 |

## Orders placed

| # | Order ID | Side | Type | Qty | Price | Status | Avg fill | Create ET | Fill/Cancel ET |
|---|----------|------|------|-----|-------|--------|----------|-----------|----------------|
| 1 | `3299822` | Buy | LIMIT | 56 | 615.265 | FILLED | 615.24 | 15:17:40 | 15:19:09 |
| 2 | `3299828` | Sell | LIMIT | 56 | 613.835 | FILLED | 615.472 | 15:19:44 | 15:19:51 |
| 3 | *target-attempt-1* | Sell | LIMIT | 56 | 616.0108 | REJECTED | — | 15:19:44 | — |
| 4 | `3299829` | Sell | LIMIT | 56 | 616.01 | CANCELED | — | 15:19:58 | 15:20:19 |

## Fills and exits

- **Entry fill:** 56 shares at **615.24** (order `3299822`) — notional $34,453.44.
- **Exit fill:** 56 shares at **615.472** (order `3299828`, stop leg) — notional $34,466.432.
- **Realized P&L:** **+$12.992** (~+$0.232/share). The stop-limit sell filled above the entry because a sell-limit executes at the limit price or better.
- **OCO action:** Target order `3299829` was canceled after the stop leg filled.

## Errors / notes

- The target order at the approved 4-decimal price **616.0108** was rejected:
  - `ret_code: -5`
  - `ret_msg: "backend business error"`
  - detail: `backend_biz_error: backend business error`
- It was re-placed at the broker-accepted 2-decimal price **616.01** as order `3299829`, which was later canceled when the stop leg filled.

## Final state

- META position qty: **0**
- Cash balance: **$100,041.536**
- Hold: **0**
- Total asset: **$100,041.536**

## Output files

- `/data/out/cloud/state/runs/2026-11-18/1445_executor.json`
- `/data/out/cloud/state/runs/2026-11-18/1445_executor.md`
- `/data/out/cloud/state/runs/2026-11-18/1445_executor.csv`
