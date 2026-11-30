# pam-4-report — M15 tick 2026-11-19 10:00 ET (signal bar 1795100400 = 09:45→10:00 CLOSED)

## Verdict

**No entries. 13 of 13 gate rejects on one structural blocker. Book FLAT and healthy.**
Report-stage evidence routine completed and `--mode report` returned **exit 0 / pass=true /
`drawdown.observation_persisted=true`** against the freshly refetched clone journal.

## Key finding (session-defining)

`scripts/compliance.py:268` admits an entry only when `candidate.book == "strict"`. pam-1-scan emits no
strict/loose label, the long-lookback LP level finder does not exist in this build, and the gate refused
to relabel its own loose read as strict. I verified independently that **all 13 names are in
`cloud/universe/sp500_moomoo.csv` (503 entries)**, so the operative failure is the missing strict label —
*not* an unknown ticker. Until an LP-level process produces genuine `book=strict` evidence, every M15 tick
rejects 100% of candidates on this reason. The log will show rejects with no trades; that is a pipeline
gap to fix, not a statement about the market.

Scan covered **60 of 478** orderable names (N12 provisional cap) — absence of a candidate is not absence
of a setup. 0 of 3 entry attempts consumed. No orders placed or cancelled by this tick.

## Gate rejects (all `rule_ref=strict_equity_allowlist_required`, `book=loose`, ts = gate evidence capture 15:18:49Z)

| ticker | class | dir | entry | stop | target | RR |
|---|---|---|---|---|---|---|
| META | DR1 | long | 629.06 | 623.24 | 631.54 | 0.426 |
| WMT | DR1 | long | 125.61 | 124.31 | 126.79 | 0.908 |
| BE | DR1 | long | 184.51 | 181.32 | 185.68 | 0.367 |
| PEP | DR1 | long | 138.2499 | 137.55 | 138.67 | 0.60 |
| PLTR | UR1 | short | 164.0901 | 166.72 | 162.98 | 0.422 |
| AMAT | UR1 | short | 361.3116 | 366.1405 | 359.5995 | 0.355 |
| CAT | FS-continuation | short | 559.18 | 563.36 | 557.26 | 0.459 |
| MA | UR1 | short | 633.885 | 637.74 | 631.94 | 0.505 |
| OKTA | UR1 | short | 209.2225 | 213.72 | 206.49 | 0.608 |
| TXN | UR1 | short | 297.4 | 300.94 | 294.5962 | 0.792 |
| NOW | UR1 | short | 92.49 | 93.26 | 92.18 | 0.403 |
| CSCO | UR1 | short | 97.58 | 98.73 | 96.71 | 0.757 |
| CRM | UR1 | short | 191.7807 | 194.85 | 188.75 | 0.987 |

`size/notional/risk_intended/risk_realized` are **blank** on all 13 rows: the pam-log rule is that an
evaluation which became no order carries no approved size. The scanner's preliminary figures (gross
notional 123 942.26, gross stop risk 1 243.42 if all 13 were taken — which would itself breach R3, since
123 942.26 > NAV 100 041.536) are **estimates preserved in the scan shard, never an approval**. Take-all
was never on the table; each name only passed "in isolation".

## Session numbers — 2026-11-19

| Measure | Value |
|---|---|
| Fills this session | 0 · R_realized 0.00 · gross risk_realized 0.00 |
| Profit factor | **undefined** (no fills, gross loss 0.00) — not infinity |
| Reject mix | 13 strict_equity_allowlist_required + 1 no-candidates (09:30 bar-not-closed tick) |
| Entry attempts consumed | 0 of 3 |

Cumulative through 19 log rows: 2 completed round trips, **Σ R_realized 0.68912 R**, **Σ pf_contrib
+65.36 USD**, gross profit 65.36 / gross loss 0.00 → PF **undefined**.

## Money kept distinct (`--mode report` verbatim fields)

- Initial capital **100 000** (never `static_nav_basis` 99 935).
- Broker NAV **100 041.536**; account net change **+41.536** (+0.04153600%) — *not* attributed to this strategy.
- Gross fills P&L from readbacks **100.68** = META 56×(615.472−615.24)=12.99 + WMT 158×(127.435−126.82)=87.69.
- Log R/P&L (gross risk_realized basis) **65.36**.
- **Residual 59.14 UNEXPLAINED. This is NOT verified fees** — `verified_fees`, `verified_interest`,
  `corporate_action_adjustments` are all `null`. Unevidenced candidates (Nov 17 SPXW test fills ≈ −2.50,
  platform-fee *estimates* ≈ 3.96+0.04) are listed as possibilities only. A residual is not a fee.
- Shard friction (scan: fee-only, **no live spread**; 1-full-spread slippage is an assumed *scenario*, not
  an empirical guarantee) stays **separate** from actual broker charges.

## Halts / drawdown (all from the persisted journal)

Daily opening NAV **100 041.536** (frozen, verified) · daily net **0.000** · daily loss fraction **0** vs
limit 0.02 · `daily_halted=false` · `daily_trip=null`. Peak observed NAV **100 041.536** · drawdown **0** vs
limit 0.05 · `portfolio_halted=false` · `portfolio_trip=null` · `flatten_required=false` ·
`liquidity_alert=false` · `observation_persisted=true` · reset policy: *daily = next valid session with
verified opening NAV; portfolio = NO automatic reset*. `broker_remaining_liquidity=null` (direct liquidity
unknown; margin headroom is an estimate). Quota: **4 unique executed order IDs** in the rolling 24h window
(counted by order ID, not rows/fills), **196 close_order_slots** of 200, 0 of 100 positions, 0 pending.
Clock: `entries_allowed=true`, entries stop 15:30 ET, flatten 15:45 ET.

## Evidence routine (3 attempts — the limit)

| Attempt | captured_at | Outcome |
|---|---|---|
| 1 | 15:34:00.659702Z | exit 2 `stale or future broker snapshot` — record-risk ran 116s later. No record path, nothing published. Kept at `/data/diag/`, never in the repo. |
| 2 | 15:36:22.965732Z | `risk-a35a3d18…` staged → **PUSHED** (`3765d97`) → but post-publish recheck at 91s failed freshness. Observation + raw snapshot remain persisted evidence. |
| 3 | 15:40:25.098637Z | `risk-03df1435…` → **PUSHED 942a0ce** → **FETCHED 942a0ce = remote** → book exit 0 pass=true persisted=true → report exit 0 pass=true, all inside `valid_until` 15:41:25. |

`IDENTITY_ASSERT_OK`: cash/positions/20 order rows byte-identical across the 15:27:24Z (executor),
15:34:00Z, 15:36:22Z and 15:40:25Z reads of a flat book; each snapshot reuses that verified-identical
**unmodified** broker payload with only `captured_at` set to its own real collection time. Nothing
filtered, edited or invented; no `--now` used. Tools used: `sim_trade_*` on acc_id <ACCOUNT_ID> / market 100
only — **no `account_*` call was made**.

## Discrepancies cited (history not changed — rule 14/16)

1. **Two remote forced updates during this fire.** Transport reported
   `+ 96c3c25...db78f4f main -> origin/main (forced update)`, and my `942a0ce` landed on top of `e595338`.
   My first push `3765d97` is **no longer an ancestor of HEAD**, but its *content* (`risk-a35a3d18` +
   `20261119-153622-r4-report-snapshot.json`) **is present at HEAD**. All **41** risk records incl. the
   single bootstrap `1c9780c8` and the 7-line DECISION_LOG survived. I reset nothing.
2. **Evidence regression:** `1000_scan.json` / `1000_scan.md` are **untracked** at HEAD (present on disk
   only via the transport's `cp -a` overlay). The 13 candidates' numbers survive remotely because this
   shard reproduces them. **Lead: re-push those two paths.**
3. **Orphan snapshot:** `20261119-m4-book-snapshot.json` (pushed `96c3c25`, subject "risk observation")
   carries `captured_at "2026-11-19T15:29:53"` with **no timezone offset** and canonical hash
   `eedee647…` matching **no** journal record. Left as inert evidence.
4. Gate-disclosed anomaly retained: `1019-gate-book-book-snapshot.json` future-dated `captured_at`
   (checker refused, exit 2, no observation). Not deleted.
5. WMT log row derives `R_realized 0.524` from the *sized* entry 127.15, not the fill 127.435
   (gross 87.69 vs pf_contrib 52.14). Cited only — another role's row is never rewritten (R5).
6. Tick `ts` = gate's published evidence capture 15:18:49Z because the gate left **no decision shard**
   under `cloud/state/runs/`; bar time is in `signal_bar`.
7. `/data/out` hygiene: the transport copies the **entire** staging tree on *any* push, so other roles'
   un-pushed files dirty tracked `scan_slice_2026-11-19.csv` and made `--fetch-only` fail once. I parked
   them to `/data/out_hold/2026-11-19/stage-orig` and restored them byte-for-byte. **Recommend: each role
   clears its staging paths post-push, or the lead pushes in one pass.**

## Standing constraints

Entries 09:30–15:30 ET, flatten 15:45 ET (risk reduction is never blocked by a halt). **Nov 27 13:00 ET
is the working last-session mapping — PROVISIONAL until the organiser confirms.** Weekly Friday 22:00 ET is
a **valuation convention only**, not permission to trade then. Final contest valuation uses the **final
competition day's regular close**, not after-hours fills. Options disabled; no expiry trading, no reset
features. Controls are agent-invoked, not broker-side — no guaranteed loss bound is claimed.

## Staged (not pushed by this role — lead owns the shard push)

- `cloud/state/logs/DECISION_LOG.csv` — 19 rows (6 prior preserved byte-identical + 13 appended)
- `cloud/state/runs/2026-11-19/1000_report.md`
- `cloud/state/runs/2026-11-19/1000-tick-report.json` (embeds verbatim `--mode report` / book JSON)
