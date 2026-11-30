# pam-4-report — M15 tick 2026-11-19 09:45 ET (signal bar 1795099500 = 09:30→09:45 CLOSED)

Nominal fire 09:45:11 ET; actual chain 10:26–10:55 ET (per-turn latency; gate verdict ~10:47,
executor reconcile 10:55:35 ET). Delegated tick: this shard is staged under /data/out and pushed by
the lead, per delegated-tick ownership.

## Verdict

**NO ENTRY — 8 of 8 preliminary candidates rejected at gate triage, zero Phase-2 entry cycles run.
Book FLAT and healthy at the last persisted observation.** This is a normal, complete outcome.
Fills this tick: 0. Orders placed/cancelled: 0. Log: 8 reject rows folded into
`cloud/state/logs/DECISION_LOG.csv` (ts = 2026-11-19T15:45:00Z, the gate evaluation time; existing
19 rows preserved byte-identical, appended, not re-sorted).

## Reporting evidence basis (no fresh re-collection on this delegated tick)

Per instruction, reporting cites the executor's **persisted RECONCILE evidence at 15:55:30Z** instead
of re-collecting. That batch completed the full collect→record→publish→refetch→check routine:
snapshot `cloud/state/runs/2026-11-19/155530r-snapshot.json` (compliance snapshot_sha256
`719ad72d9c1f0c7ea0534a2d3b79f93642924784ac8855450664913c8699eb43`, file sha256
`4c0ee9e09148119b3838ecf74f70f9c0fe2cc9588a5206846af8a5a31a0f59da`), observation
`cloud/state/risk/risk-105f8989a094e8fdbadd761be853c8b05e0eb0ccc13fa7a87b75e3391bfeb0ff.json`,
recheck exit 0 / pass=true / `drawdown.observation_persisted=true` with ~55 s margin inside the 60 s
window, `valid_until` 2026-11-19T15:56:30Z; pushes `d853cef` (observation) then `2ce98a1` (shard) —
`2ce98a1` is the HEAD this report was built against. No account action has occurred since (0 fills,
0 orders in the terminal history at read time), so the state is unchanged, not merely stale-cited.
Caveat reported honestly: that observation's 60 s freshness window has lapsed; the next fire's roles
must collect their own batch (skill rule: fresh evidence per decision). Nothing in this report
depends on a new approval.

## Tick timeline

| ET | Event | Artifact |
|---|---|---|
| 09:45:11 | nominal tick label (dispatch said 09:45; wall clock at fire was 10:26) | scan-0945.json `tick_et` |
| ~10:26–10:31 | pam-1-scan: first scannable in-session bar 1795099500000; top-20 mcap slice of 503 names; 8 fee-only candidates | scan-0945.json / scan-0945.md / size-0945-*.json |
| 10:41:19–21 | gate triage live quotes (quote_market_snapshot, update_time 15:41:19–21Z) | 1043_gate.json `live_quotes_triage` |
| 10:41:20Z | gate book routine attempt 1 — STALE (check 74 s after captured_at > 60 s cap; nothing published; reported as a failed attempt) | 20261119-154120-m2-gate-book-snapshot.json |
| 10:43:09Z | attempt 2: snapshot 20261119-154309 → record risk-b5ca6b44 → PUSHED a984354 → refetch → recheck **exit 0 pass=true observation_persisted=true**, valid_until 15:44:09Z | 1043_gate.json `risk_routine` |
| 10:47 | gate verdict NO ENTRY (8/8), fragment pushed (lead cites ff44195 — see consistency notes) | 1043_gate.csv / 1043_gate.json |
| 10:55:30Z | executor RECONCILE: CLEAN flat; 3rd evidence batch (15:51:52 batch stale, 155152r pushed without record; single-shell chain at 15:55:30 passed, ~55 s margin) | 155530r-snapshot.json, risk-105f8989, 155535_reconcile_executor.json |
| ~10:56 | this report shard staged (delegated — lead pushes) | 0945_report.md, DECISION_LOG.csv |

## Scan (pam-1-scan)

20-name cap-rank slice (not the full 503-name universe; absence of a candidate is not absence of a
setup). signal_bar 1795099500000 (09:45:00 ET close). 8 qualifying setups, all fee-only PRELIMINARY
sizing passes — never approvals:

| dir | ticker | class | entry | stop | size |
|---|---|---|---|---|---|
| long | MSFT | DR1 | 524.795 | 518.41 | 15 |
| long | NVDA | DR1 | 158.109 | 152.54 | 17 |
| long | AVGO | DR1 | 369.09 | 361.64 | 13 |
| long | MU | DR1 | 753.51 | 731.24 | 4 |
| short | BRK.B | UR1 | 568.21 | 573.14 | 19 |
| short | JNJ | UR1 | 267.26 | 270.61 | 28 |
| short | MA | UR1 | 633.775 | 641.01 | 13 |
| short | ABBV | UR1 | 281.56 | 286.0588 | 21 |

Adverse-edge convention; RR as sized (0.465–0.966 delivered vs nominal target_rr 2.0 — known scan.py
gap measuring target off the signal-bar close). Friction figures in the shards are estimates, separate
from actual broker fees/interest/corporate actions, which remain unknown without individual evidence.

## Gate triage verdicts (all 8 rejected; full text in 1043_gate.csv, folded verbatim)

- **MSFT / NVDA / AVGO / MU (longs)** — `stale_or_breached_signal + strict_equity_allowlist_required`.
  At the 15:41:19–21Z quotes every last was below its sized bar stop: MSFT 516.26 (−2.15), NVDA 151.73
  (−0.81), AVGO 353.275 (−8.37), MU 712.02 (−19.22). Structure dead before economics mattered.
- **BRK.B, MA, ABBV (shorts)** — `strict_equity_allowlist_required`. Structure intact and spread-aware
  economics PASS (BRK.B size 18 net 69.21; MA size 13 net 38.56 — thinnest; ABBV size 20 net 64.20),
  but no independently-found unbreached H1/daily LP confluence exists for any of them (BRK.B level
  576.17 is 3.89 ATR20 away, untested; MA 644.275 breached by H1 644.705 and daily 649.57; ABBV
  286.819 is an M15 session-end cluster high, 3.67 ATR20 from close, no intersection).
- **JNJ** — `lp_breached + strict_equity_allowlist_required`: gate's own H1 read shows 274.305 above
  the claimed LP 273.96, and distance fails anyway (5.02 ATR20).

Binding rule: `scripts/compliance.py` entry mode (line 267) hard-requires `candidate.book == 'strict'`
(reason `strict_equity_allowlist_required`). Scanner levels were all 3.67–5.49 ATR20 from the signal
close with no range intersection; labeling any candidate strict would have been fabricated evidence
(rule 14 / pam-lp-levels), so no Phase-2 cycle could have ended otherwise.

## Systemic blocker (3rd consecutive fire, unchanged)

scan.py §5 (expansion ≥ 4×ATR20 from level) is by construction incompatible with pam-lp-levels'
near-LP test (close within 1 ATR20 / range intersection): any candidate that passes §5 is ≥4 ATR from
the only level the scanner knows. Consequence: **every M15 tick rejects 100% of UR/DR candidates**
until an LP-level process exists. Evidence chain: 2026-11-18 GOOG/LLY hit the same wall (logged
loose, no order — rows 2–3 of the log); 2026-11-19 1000-fire: 13/13 rejects on
`strict_equity_allowlist_required` (log rows 8–20); this fire: 8/8. This is a build/policy decision
above any run role — flagged for the user; nothing changed here.

## Book state (from persisted 15:55:30Z observation — cited, not re-derived)

| Measure | Value |
|---|---|
| Positions / resting orders | 0 / 0 (history 20 rows, 1 page, has_more=false; 6 filled + 14 cancelled; statuses [4,5] only) |
| Broker NAV / cash | 100041.536 / 100041.536 |
| Initial capital (distinct) | 100000 — account return since start +0.041536%; NAV excess is a carry of prior fills, not attributed to this strategy alone |
| Frozen daily opening NAV | 100041.536 (baseline_eligible=true; first persisted qualifying baseline) |
| Daily net / loss fraction | 0.000 / 0 · daily_halted false |
| Max observed portfolio NAV / drawdown | 100041.536 / 0 · portfolio_halted false |
| flatten_required / liquidity_alert | false / false |
| observation_persisted | **true** (risk-105f8989) |
| Executed unique order IDs, rolling 24h (conservative) | **4** (3299822, 3299828, 3299772, 3299774 — META/WMT round trips of 2026-11-18) |
| close_order_slots | 196 |
| Clock | normal session, entries_allowed true, entries_stop_et 1530, close_out_et 1545, flatten_due false |

Session R-stats (2026-11-19, this log): 0 fills, 0 exits, R_realized sum 0.00, profit factor
**undefined (no closed trades — not a claim of zero risk)**, gross risk_realized 0.00. Gross
`risk_realized` remains the pre-friction column of the fixed 23-column schema; friction estimates
(live-spread sizing rerun at 10:41 ET: BRK.B/JNJ/MA/ABBV all pass net-reward tests) stay in the
shards and are **not** actual fees. This tick's rejection was evidentiary, not economic.

## Incidents (verbatim record, per persistence)

1. **Credential exposure (rule 8 violation).** pam-1-scan echoed a GitHub PAT value into its
   transcript this tick — recorded in scan-0945.json `errors[0]`: "a diagnostic env listing echoed
   the value of a GitHub PAT … the value is deliberately NOT reproduced here. Rotate the token."
   No market-data/classification impact. **Action for user: rotate the token.** The value appears
   nowhere in cloud/state.
2. **Shallow-clone fetch failure, self-healed.** Opening `--fetch-only` hit "refusing to merge
   unrelated histories" (local HEAD fe153fa fell outside the depth-5 window after ~10 commits landed
   in 35 min). No manual reset/re-clone: the sanctioned pam_state.sh push path realigned the clone
   and the next FETCHED = remote a984354. A bare `git ls-remote` hung on credentials and was
   abandoned (only pam_state.sh handles auth — rule 8). Recorded in 1043_gate.json
   `transport_notes`.
3. **Stale tick label / latency.** Dispatch said 09:45:11 ET; wall clock at fire was 10:26 ET. The
   0945 bars were 56+ minutes old — precisely why all four longs had already run through their
   stops. Gate stage-1 evidence also went stale at 74 s (>60 s cap, attempt 1) before the successful
   15:43:09Z batch.

## Open items

- **Concurrency item (NOT this tick's action):** commit `c3126c3` (concurrent 1030-ET fire) contains
  GATE verdict **PASS NVDA short 52 @ 154.66** (book "strict" claimed there; evidence batch
  105242-nvda-gate-entry-snapshot.json, captured_at 15:52:42Z, **valid_until 15:53:42Z — expired**).
  At the 15:55:30Z reconcile evidence there is **no execution footprint**: no 52@154.66 order or fill
  anywhere in history (the only NVDA row is old cancelled tradability probe 3298462, 1@130, status 5,
  created 2026-11-18). Monitor / next fire must confirm someone owns this verdict. If it is still
  unexecuted, its approval is expired and grants no authority — only that fire's own chain may act,
  and only after collecting a NEW complete evidence batch (≤3 attempts).
- Systemic strict-blocker: user/build policy decision (ship lp_levels.py, or explicitly decide on
  loose-evidence entries with documented rationale).
- PAT rotation (incident 1).
- Nov 27 13:00 ET last-session mapping remains **provisional** until the organiser confirms; Friday
  22:00 ET weekly valuation is a convention, not trading permission; Nov 25/27 special cutoffs are in
  the clock controls. Options/expiry trading remain disabled.

## Evidence citations

| Item | Path (cloud/state/…) | Hash |
|---|---|---|
| Scan | runs/2026-11-19/scan-0945.json / .md + size-0945-*.json | in-shard |
| Gate fragment (8 reject rows, source of the fold-in) | runs/2026-11-19/1043_gate.csv / 1043_gate.json | — |
| Gate book snapshot (used) | runs/2026-11-19/20261119-154309-m2-gate-book-snapshot.json | 0c8b9497c8457c506f758b93747c13007b23601b48f09688b9732ace3e26fcd2 (file) |
| Gate snapshot attempt 1 (stale, retained) | runs/2026-11-19/20261119-154120-m2-gate-book-snapshot.json | bca38c22fb9fbee6393cf1e48eb327fac44c06b334bdd2bb39a54caf6744bf64 |
| Gate observation | risk/risk-b5ca6b444eecc72856f79ddb575072d0b2903d6b4d02f7ce02a8c2537ce872ea.json | snapshot_sha256 7afa27109c33b81e…596075; valid_until 15:44:09Z |
| Reconcile snapshot / observation / shard | runs/…/155530r-snapshot.json · risk/risk-105f8989…eb0ff.json · runs/…/155535_reconcile_executor.json | 719ad72d… (compliance), 4c0ee9e0… (file); captured 15:55:30Z |
| Concurrent 1030 PASS (open item) | runs/…/1030_gate.json, commit c3126c3, snapshot 105242-nvda-gate-entry-snapshot.json | abe35e1ba4cca8d5…6f2ef2a |
| This report's base HEAD | clone @ 2ce98a1475c368db0f30251f2dd15d14972229b6 (= remote) | — |

## Consistency notes (lead stage facts vs persisted artifacts — reported, not silently fixed)

- Lead cited triage quotes as "10:41:21Z"; artifacts say update_time 15:41:19–21Z (= 10:41:19–21 ET)
  and the gate CSV text says "10:41:21 ET". Same clock reading, timezone label off in the lead's
  shorthand.
- Lead cited "Gate pushes: a984354 then ff44195". a984354 is attested inside 1043_gate.json
  (PUSHED/FETCHED lines). **ff44195 appears in no persisted artifact**, and the shallow clone
  (depth 5: b12d495→2ce98a1) contains neither SHA, so it cannot be independently verified here;
  the gate fragments themselves are present at HEAD, so their persistence is established
  regardless.
- Lead said "no NVDA order in fresh history"; strictly history contains NVDA probe order 3298462
  (cancelled 2026-11-18, 1@130). No 52@154.66 order/fill exists — the substance (no execution
  footprint of the PASS) holds.
- Fold-in rows render MA entry 633.775→633.78 and ABBV stop 286.0588→286.06 per pam-log 2-dp
  formatting, and gate CSV shows spread-aware sizes 18/20 vs scan fee-only 19/21 for BRK.B/ABBV —
  both transformations are documented inside the gate artifacts.
