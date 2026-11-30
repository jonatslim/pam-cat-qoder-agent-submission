# Session report — tick m15-1145 (M15 bar close 2026-11-19 11:45:00 ET)

Role: pam-4-report (sole writer of `cloud/state/logs/DECISION_LOG.csv`). Account `<ACCOUNT_ID>`, market `100`,
`sim_trade_*` only — no `account_*` tool was called. This role placed, cancelled and amended **no orders**.
Folded shards: `m15-1145-scan.json`, `m15-1145-candidates.json`, `1145_scan.csv`, `m15-1145-gate.json`,
`m15_1145_gate.csv`, `m15-1145-reconcile-report.json`, `m15-1145-reconcile2-b-reconcile.json`, plus the six
`*-a1-snapshot.json` gate batches and my own `m15-1145-report-{a1,b,c}-snapshot.json`.

## Headline — the strict blocker was lifted mid-fire

`compliance.py` no longer hard-requires `candidate.book == "strict"`. N113 replaced it with
`allowed_books(params)` + `DEFAULT_BOOKS = "strict|loose"` (scripts/compliance.py:32-34, :301-305). The gate
ran the same bar's six candidates across that line: NVDA and AMZN were refused
`strict_equity_allowlist_required` (verdicts cite checker HEADs `32e6171` and `35af740`), while DELL, DIS,
AMAT and CRM returned checker `pass=true` minutes later on the loosened build. Gate's own words: the flip
"landed on origin/main between the amzn-a1 check (17:11:55Z, still refused) and the dell-a1 check
(17:17:03Z, passed)". Entries are now reachable on a book where every prior tick rejected 100%.

Two precision corrections to the dispatch wording:

1. `books_allowed` **now exists** in params. `cloud/state/inputs/pam_params.csv` carries
   `books_allowed,strict|loose,books,N113` (introduced by commit `742cf42`, 2026-11-19 17:21:30Z — after the
   gate). At the gate's own HEADs the row was absent, so those passes rested on the `DEFAULT_BOOKS`
   fallback, not on an explicit params grant. `scripts/pam_state.sh` aside, the rollback knob is
   `books_allowed = strict`. The mounted `/data/workspace/pam_params.csv` still lacks the row (grep count 0)
   and is therefore older than the repo copy — read params from the clone only (ground rule 5).
2. **Checker HEAD is not safely auditable from this sandbox.** The clone is shallow
   (`git rev-parse --is-shallow-repository` = `true`, ~6 reachable commits). My initial claim that HEADs
   `f44a7ec`, `88e9217` and `2aaa66b` "are not ancestors of HEAD" is **retracted as unproven** —
   `merge-base --is-ancestor` cannot answer in a shallow clone. Independent of ancestry, the two
   `(forced update)` lines in the gate's verbatim errors (`32e6171...189a1eb`, `35af740...717b8b8`) are
   direct textual evidence that origin/main was force-moved during the tick. Practical rule for the next
   fire: re-read `compliance.py`'s entry block every fire and attest the journal by recomputing record
   content hashes, never by git SHA.

## No entry shipped despite four checker passes

Orders placed this tick by any role: **0**. Causes, each evidenced in the shards:

| Cause | Evidence |
|---|---|
| 60 s evidence window vs ~30 min scan→gate latency | DELL/DIS/CRM `valid_until` 17:16:23Z / 17:17:43Z / 17:18:53Z, all lapsed before hand-off; bar closed 11:45 ET |
| Stale 11:45 geometry at gate time | `entry_vs_last_pct`: NVDA 3.254, AMZN 2.438, DELL 3.812, DIS 0.598, AMAT 4.781, CRM 1.515. Four shorts sit *above* the market and AMZN long above; DIS is the only near-tape entry |
| Publish-at-check-time not satisfied | AMAT `pass` VOID: mandatory remote publish failed, so no approval existed *at check time* |
| No R3 selection order when approved notional exceeds NAV | gate `r3_basket_never_tested`; every `--mode entry` ran against a FLAT book (`open_symbols=[]`), so basket concurrency was never tested as a set |

Recommendations: (a) gate within minutes of the bar; (b) keep live-book re-sizing (it cut scan quantities
15–20%: NVDA 167→159, AMZN 101→94, DELL 45→38, AMAT 48→39, CRM 184→154; DIS 286→286 was the only quantity
match, and R4 requires exact equality); (c) define the R3 selection order — see the arithmetic dispute
below before assuming it binds; (d) re-read `compliance.py` each fire.

**Operational fix, proven this cycle.** My first two report cycles died exactly like the gate and both
reconciles: batch `a1` (captured_at 17:29:36Z) → `incomplete_or_invalid_evidence: stale or future broker
snapshot` at 89 s; batch `b` (17:32:33Z) recorded and *published* observation `3169faa8…` (`PUSHED
12d1c45`, FETCHED = remote) but its post-publish rerun failed the same way at 127 s, because
publish+refetch consumed the window. Chaining record-risk → publish → refetch → check inside **one** shell
call fixed it: batch `c` captured_at 17:36:02Z, `--mode report` exit **0 / pass=true** at 17:36:54Z (52 s),
observation `d97cd5b95b3db6ff7c0ea929ea325f23c7637d7f266ec68c074317acec83da71`, snapshot
`d0bbfb24888192829fccaa2b3110109823183df3064f2f2c262676744f147fd5`. Adopt the single-call chain. Cycle `c`'s
`valid_until` 2026-11-19T17:37:02Z has lapsed and grants nothing; no entry was sought by this role.

## Persistence failure — reported and self-healed (verdict still void)

Gate's `amat-a1` push died verbatim: `fatal: unable to auto-detect email address (got
'root@ack-agent-sandbox-set-pwmll.(none)')`, then `FAIL rebase conflict ... leaving the commit local` — and
the transport **still printed `PUSH_RC=0`** (silent-success bug). Its refetch then failed
`fatal: Not possible to fast-forward, aborting.` with `REFETCH_RC=0`, clone left `[ahead 1, behind 1]`.
Root cause: `scripts/pam_state.sh` supplies identity only at line 120
(`git -c user.email=pam@qoder.cloud -c user.name="$TEMPLATE"`); the rebase/merge-commit path carries no
`-c user.*` and the sandbox has no `user.email`/`user.name` configured. **Owner/Mac-side fix — this role
changed no git config and did not edit the transport.**

Self-heal confirmed at HEAD `a7a59d15`: `cloud/state/risk/risk-e9dfdd3b…json` **is** present on the remote
together with `cloud/state/runs/2026-11-19/amat-a1-snapshot.json`, so the failed publish lost no evidence.
The AMAT verdict nonetheless **stays VOID**: persistence must be proven at check time, not retrospectively.
Do not upgrade it to an approval. (The gate's own `transport_log` says the observation "is NOT in the remote
journal" — that was true at 17:19:30Z and is superseded by the present remote state.)

## reconcile-#2 audit (folded, independently verified)

Verdict: **CLEAN** — flat book, 0 resting/pending orders, post-publish `--mode book` exit 0 `pass=true` with
`drawdown.observation_persisted=true`; shard `m15-1145-reconcile2-b-reconcile.json`, raw batch
`m15-1145-reconcile2-b-snapshot.json` (captured_at 17:27:31Z, snapshot `eafa6964…`, observation
`risk-3199053c…`). Book re-read twice (17:24:45Z, 17:27:31Z) byte-identical; 1 history page, 20 rows,
`has_more=false`, statuses only [4 FILLED, 5 CANCELLED]; latest row `3301097` = CANCELLED DOC probe. It
cancelled, closed and opened nothing. **Attempts: 2 — one burned on the clock** (attempt 1 stale at 95 s,
`incomplete_or_invalid_evidence`, no `risk_record_path`, no record fabricated; dead snapshot retained as
commit `9bba25e`).

* **Template hazard for the next fire:** its attempt-1 snapshot wrongly inherited the gate's `1100`
  `_provenance` block via template copy; corrected in attempt 2, attempt-1 file kept unmodified (rule 14).
  Do not build a raw snapshot by copying another batch's file.
* **Journal integrity: PASS on hash recomputation, UNPROVEN via git history.** 84/84 records satisfied
  filename == `"risk-"+sha256(canonical json)`, exactly one bootstrap (2026-11-18T20:30:00Z, nav
  100041.536) sorting first, 0 non-monotonic `captured_at` pairs, `schema==1` and `account_id==<ACCOUNT_ID>`
  throughout, no future records, every observation NAV 100041.536. Because the clone is shallow, append-only
  cannot be attested by SHA ancestry (see headline correction 2).
* **Flag for owner review under rule 14 (evidence completeness, not tampering):** 4 of 84 records do not
  resolve to a raw snapshot under `runs/` via compliance.py:356's digest — the bootstrap plus `0a95d6e5`
  (15:04:06Z), `5a2acb62` (15:14:47Z), `50b48cfd` (16:35:33Z); all three predate this tick. 80/84 resolve.
* **Counts are point-in-time, never standing totals:** 83 records at `1ed72f2` (my first fetch), 85 at
  `12d1c45`, 87 at `a7a59d15`; reconcile-#2 attested 84 mid-flight. pam-monitor appends continuously.

## Discrepancies recorded, not repaired (rule 14 / rule 7)

1. **atr20 provenance mismatch.** Gate snapshots carry `atr20` DIS 1.2809 / AMAT 6.1897 / CRM 1.5925 while
   `m15-1145-candidates.json` carries DIS 0.6399 / AMAT 4.5136 / CRM 1.5555 (NVDA 1.5796, AMZN 1.7582,
   DELL 5.0001 agree). Materiality none: `atr20` feeds only `atr20_pct_of_close` and a `below_atr_floor`
   flag that cannot fire (params has no `atr_floor_pct` row), so no size or verdict could change. Fix next
   fire: read `atr20` only from the candidate file.
2. **The gate's basket figure does not reproduce.** `r3_basket_never_tested` states "sum of the four
   approved notionals = 114767.90 vs NAV 100041.536". From the gate's own published rows, the four
   `pass=true` names sum to **90,470.67** (DELL 12,419.73 + DIS 34,883.42 + AMAT 13,931.78 + CRM 29,235.74)
   = 90.44% of NAV — i.e. **under** the R3 100%-of-NAV cap, with 9,570.87 cash left above the 5,000 R8
   floor. All six = 140,134.70 (over cap); scan-stage gross 154,442.69 reproduces exactly. No subset of the
   six notionals equals 114,767.90. So "R3 is never satisfiable for this set" is **not established** for the
   four-name basket, and R3 selection order may not have been the binding constraint this tick. Verify
   before the deck asserts it.
3. **Stage disagreement over the clone override.** The scan stage reported `/data/clone` diverged at
   `2aaa66b` and used `PAM_WORK=/data/clone-rec`. Verifiable now: `/data/clone` fast-forwards clean and
   `/data/clone-rec` sits at `d2aab26`, stale against remote `a7a59d15` — so that override must not be
   trusted by future fires. Whether `2aaa66b` is or is not an ancestor of HEAD, and whether the unpushed
   `6490b1c` (docs N93/N97/N100) survives, are **unprovable from a shallow clone**; both remain owner-side
   follow-up on the Mac.
4. **Ledger dialects.** The committed log is CRLF; `m15_1145_gate.csv` arrived LF and its `ts` uses
   `+00:00` / `signal_bar` uses `-05:00`, while prior rows use `Z` + epoch bar seconds. I folded the six gate
   rows **byte-verbatim** (never rewrite another role's row) and authored my own row in the dominant dialect.
   Normalizing the file's dialect is an owner-side decision, not a report-role edit.

## Money — four measures kept distinct

| Measure | Value | Basis |
|---|---|---|
| Contest initial capital | 100000.00 | params `contest_initial_capital`; **not** `static_nav_basis` (99935) |
| Broker NAV / account return | 100041.536 / +41.536 / +0.04153600% | `sim_trade_cash_info` (balance == total_asset, mv 0, hold 0), re-read this cycle |
| Strategy/log realized | 2 closed rows, sum R 0.6891, `pf_contrib` +65.36, gross loss 0.00 → **profit factor undefined** (no losing closed trade exists, so no ratio can be quoted) | DECISION_LOG `R_realized`/`pf_contrib`; neither number is a NAV delta |
| Gross fill P&L, actual fees, interest, corporate actions | **unknown — not individually evidenced** | checker returns `verified_fees` null, `verified_interest` null, `corporate_action_adjustments` null, `broker_remaining_liquidity` null |

The +41.536 broker move must not be attributed to this strategy: the 24 h history also contains non-PAM
traffic (SPXW mech-test fills, DOC/SPY/KHC/AAPL/NVDA probes). This tick's strategy contribution is **zero
filled orders**.

**Friction estimates (shard-side, never actual charges).** Per-name `estimated_fees` 2.976308–3.017476;
one-full-spread slippage scenario 4.77 (NVDA) / 6.58 (AMZN) / 15.20 (DELL) / 8.58 (DIS) / 19.11 (AMAT) /
23.10 (CRM); `estimated_total_loss` 83.097476–99.986394 against the 100 budget; `net_target_reward`
108.368526–252.993606; `net_reward_risk` 1.089115 (AMAT) – 2.530280 (NVDA). A spread scenario is an assumed
conservative scenario, **not** an empirical full-slippage guarantee — gaps and adverse fills can exceed 100.
Gross `risk_realized` (71.50–92.22) stays gross in the log per R5; no friction columns were added.

## Risk state, clock and quota (report cycle `c`, captured_at 17:36:02Z, checked 17:36:54Z)

`nav` 100041.536 · frozen `opening_nav` 100041.536 (this session's verified baseline; opening NAV would be
unknown without it) · `daily_net_pnl` 0.000 · `daily_loss_fraction` 0 (limit 0.02) · `daily_halted` false ·
`portfolio_peak_nav` 100041.536 · `portfolio_drawdown_fraction` 0 (limit 0.05) · `portfolio_halted` false ·
`daily_trip`/`portfolio_trip` null · `flatten_required` false · `entry_allowed` true ·
**`observation_persisted` true** (`d97cd5b9…`) · `open_positions` 0 · `pending_orders` 0 · `liquidity_alert`
false. Reset policy verbatim: "daily: next valid session with verified opening NAV; portfolio: no automatic
reset" — a portfolio halt needs manual review, which is not itself reset authority. Peak basis: maximum
observed broker NAV; unobserved historical intraday peaks are unknown. These controls are agent-invoked, not
broker-side, and bound no loss with certainty.

Clock: `entries_allowed` true, reason `entry_window`, window 0930–1530 ET, `close_out_et` 1545,
`flatten_due` false; blackout **open**, `entries_blocked` false, 0 events, 15-min/≥3-star rule inactive.
Nov 27 13:00 ET remains the *provisional* last-session mapping until the organiser confirms it; the weekly
Friday 22:00 ET valuation is a valuation convention, not trading permission; final contest valuation uses the
final competition day's regular close, not after-hours fills. Options stay disabled — no expiry or
reset tooling was added.

Quota: **4 unique executed order IDs** in the conservative rolling 24 h window (3299772/3299774 WMT,
3299822/3299828 META — all pre-today), counted by order ID rather than rows or fills; `close_order_slots`
196 of 200; positions 0 of 100. Reservations are not executions.

## Log fold for this tick

`DECISION_LOG.csv` 66 → 73 lines, append-only (first 66 verified byte-identical), all rows 23 columns,
uniform CRLF. Added: six gate-stage rows (`ts` 17:05:21Z–17:17:53Z, live-book sizes/notionals, verbatim from
`m15_1145_gate.csv`) — reject mix 3 × `evidence-validity-window`, 2 × `strict_equity_allowlist_required`,
1 × `risk-observation-not-persisted-remote` — plus one `ticker=NONE` row recording the crashed stage-1.
Together with the six scan rows already committed at 16:56:22Z, every evaluation this tick has exactly one
row. The crashed-stage row is flagged in-file as unevidenced: grep for `Model response stream` across
`cloud/state/runs/2026-11-19/` returns **zero hits**, so its `ts` is when I established the absence, not the
crash time. No prior row was rewritten, re-sorted or deleted; R-realized, PF and fills are unaffected
because nothing traded.
