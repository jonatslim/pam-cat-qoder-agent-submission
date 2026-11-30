# pam-4-report — tick 1400 shard, ET session 2026-11-19 (REPORTING ONLY)

Model: Efficient. No order tools were available or used. Every account read was `sim_trade_*` on
`acc_id=<ACCOUNT_ID>`, `market=100`. **No `account_*` call was made.**

## 1. Verdict

`NO_CANDIDATES` at the 14:00:00 ET M15 bar → gate and executor were never dispatched → **no order placed,
amended or cancelled this tick**. Book flat. The checker says so, not an adjective: the post-publish
`--mode report` leg exited 0 with `pass=true` and `drawdown.observation_persisted=true`, with
`open_positions=0`, `pending_orders=0`, `flatten_required=false`, `daily_halted=false`,
`portfolio_halted=false`, `liquidity_alert=false`. That is the only combination under which a flat book
may be called CLEAN, and this tick meets it.

## 2. Clock and pipeline

| Stage | Result |
|---|---|
| lead `compliance.py --mode clock` | exit 0 at 14:00:16 ET: entries_allowed=true, reason=entry_window, entries_stop_et=1530, close_out_et=1545, flatten_due=false, blackout open, events=[] |
| pam-1-scan `scripts/scan_slice.py` | exit 0; names_scanned=60, missing_bars=0, **signals=0**, rejected_names=60 (29 `current_bar_is_not_an_EXE_sign`, 31 `no_setup_pattern_completed`), candidate_count=0; signal bar 1795114800000 = 14:00:00 ET |
| `scripts/lp_verify.py` | exit 0; "0 strict / 0 loose of 0"; notes=[] — no hand-written book label |
| pam-2-gate | NOT dispatched (chain stops when a stage returns nothing). No name reached R1–R8. |
| pam-3-executor | NOT dispatched. 0 orders. Monitor owns every stop. |
| reconcile | not dispatched by the lead; this fire performed the equivalent independent read-only check and it passed |

Coverage honesty: the 60 names are a frozen liquidity-slice **cap**, not a ranking — 418 of the 478
orderable names were never screened at 14:00. "signals 0" means none of those 60 completed a setup on
the 14:00 bar, not "the tape had nothing".

Scan's first attempt used the tool name without the `mcp__` prefix and every call returned verbatim
`Tool 'moomoo-mcp__quote_cur_kline' does not exist in this session's tool set`; 60 bars came from
`--payload`, `answer_files_harvested=0`.

## 3. Raw evidence and the collect→publish→refetch→check cycle

| Item | Value |
|---|---|
| snapshot | `/data/out/cloud/state/runs/2026-11-19/pam4-191246-1400-book-snapshot.json` |
| snapshot sha256 (bytes) | see `raw_evidence.snapshot_bytes_sha256` in `pam4-1400-report.json` |
| snapshot sha256 (compliance canonical) | `c390f7ffe778026ae6e2594f0660382b3061094af658bf528569e1a5abf3f61e` |
| observation | `cloud/state/risk/risk-8e7473a6806e9b700aa359835baed08e07dad1eadaca588f409bfcc8a37ea5bb.json` |
| captured_at | 2026-11-19T19:12:46+00:00 (real `date -u`, immediately before the repeated in-window reads) |
| book leg | checked at 19:13:10Z (age 24 s) |
| report leg | checked at 19:13:41Z (age 55 s), inside `valid_until` 19:13:46Z by **5 s** |
| pages | one page; `pagination.has_more=false`, `next_key=0`; history unfiltered from 1794614400000000 (2026-11-14T00:00Z) |
| re-read proof | cash, positions and all 20 history rows returned byte-identical after the stamp |

Transport, stated plainly:

1. `pam_state.sh --fetch-only` **failed on the first leg**: `+ 868e5de...6aea132 main -> origin/main (forced update)`
   then `fatal: refusing to merge unrelated histories` — no `FETCHED` line. This is the known shallow-clone
   force-move failure, not an outage.
2. Before touching anything I proved the stale clone held **zero local-only content** (`comm -23` of the
   `cloud/state/risk` trees main vs origin/main = 0 records; `git status --porcelain` empty;
   `git diff --stat main origin/main -- cloud/state` = additions only on the remote side). It was moved
   aside to `/tmp/clone-stale-868e5de` so the transport re-cloned itself. No hand reset was performed.
3. `FETCHED 6aea132f9a307e4ac8df293791fca9d3119030ce remote=6aea132...` — equal SHAs.
4. `--mode book --record-risk` returned exit 2 `pass=false` `reject_reasons=[risk_observation_not_persisted]`
   **with** a `risk_record_path`. That is a not-yet-persisted observation, **not a halt**.
5. Pushed exactly my own two paths: `PUSHED 3d5cbc97ed2e71fb85f35d3aa9be7e3c62707bda` (11 + 21 lines:
   the observation and that exact snapshot filename).
6. `--fetch-only` again: `FETCHED 3d5cbc97... remote=3d5cbc97...`; both files verified **in the committed
   tree at that SHA** (blobs `a3ae28c5…` snapshot, `295580d5…` observation); journal = 114 records at
   SHA 3d5cbc97 (a time-and-SHA-scoped count, not a standing total).
7. `--mode report` rerun on the SAME snapshot from the clone journal (default `--risk-dir`, never staging):
   exit 0, `pass=true`, `observation_persisted=true`. No `--now` was supplied anywhere.

## 4. Risk state as the checker reported it

| Field | Value |
|---|---|
| initial capital (parameter) | 100000 USD — not NAV, not a static basis |
| broker NAV | 100041.536 USD |
| account net change / return since start | +41.536 USD / +0.04153600 % |
| frozen daily opening NAV | 100041.536 (`baseline_eligible=true` on this observation) |
| daily net P&L / loss fraction / limit | 0.000 / 0 / 0.02 |
| daily halt | false, trip null |
| max observed portfolio NAV / drawdown / limit | 100041.536 / 0 / 0.05 |
| portfolio halt | false, trip null — and it has **no automatic reset** if it ever latches |
| flatten_required / liquidity_alert | false / false |
| executed unique order IDs (rolling lookback) | 4 → `close_order_slots` 196 of 200 |
| open positions | 0 of 100 |
| verified fees / interest / corporate actions | null / null / null — a residual is not a fee |
| broker remaining liquidity | unknown (null); margin headroom is an estimate |

The +41.536 NAV move since inception is broker-level and includes the two logged round trips
(gross fills 65.36) plus unverified charges; it is **not** attributed to this strategy alone. Friction
estimates from scan shards (fee-only, `static_nav_basis 99935`, no live NBBO) stay in those shards and
are estimates, not broker charges; one full spread is a scenario, not a slippage guarantee.

## 5. Book comparison (§12.1) — `scripts/book_compare.py` on the consolidated log, as printed

```
Book comparison from /data/out/cloud/state/logs/DECISION_LOG.csv (92 rows)

book=strict  rows=0  closed=0  open=0  passed_no_order=0  awaiting_gate=0  rejected=0  tick_notes=0
  win_rate=n/a  avg_R=n/a  profit_factor=n/a  total_pf_contrib=0.00 USD  total_R=0.000  (0 closed trades, INCONCLUSIVE under §2.6's 30)
  gross profit=0.00 USD  gross loss=0.00 USD
  rejects by reason: none
  no rows carry this book yet

book=loose  rows=92  closed=2  open=0  passed_no_order=8  awaiting_gate=6  rejected=70  tick_notes=6
  win_rate=100.0%  avg_R=0.345  profit_factor=n/a  total_pf_contrib=65.36 USD  total_R=0.690  (2 closed trades, INCONCLUSIVE under §2.6's 30)
  gross profit=65.36 USD  gross loss=0.00 USD
  rejects by reason: strict_equity_allowlist_required=48, outside_shortlist_cut=25, stale_or_breached_signal=13, gate_attempt_budget_exhausted=7, evidence-validity-window=4, degraded_bullet=3, duplicate_exposure=1, entry_above_market=1, fee_aware_sizing_or_book_limit=1, lp_breached=1, risk-observation-not-persisted-remote=1

strict vs loose: no rows carry strict yet, nothing to compare
```

Reading: the LP filter has **not yet earned or lost its keep** — no committed row carries `book=strict`,
so strict-vs-loose is undefined, exactly as the tool prints. Both books are INCONCLUSIVE (2 closed trades
against `dashboard.INCONCLUSIVE_N = 30`), so the loose profit factor is a sample, not a result.
Profit factor is **undefined** because gross loss is 0.00 (2/2 winners: META stop +0.16512 → pf_contrib
13.22 on risk_realized 80.08, order 3299822; WMT target +0.524 → pf_contrib 52.14 on risk_realized 99.54,
order 3299772); it is never reported as 0, 1.0 or infinity. Summed `R_realized` 0.68912.

The reject mix is token-counted per reason and therefore sums above the 70 rejected rows; 48 of them cite
`strict_equity_allowlist_required`, i.e. the refusals that predates the N113/Florence D3 loosening.

## 6. Decision-log row appended (one row, no collision)

Precedent followed: the committed 09:30 row (`2026-11-19T14:34:58Z`, `ticker=NONE`,
`rule_ref=no_candidates`). `grep '1400'` on the refetched remote blob returned nothing, so no row
existed for this tick and none was duplicated.

```
ts=2026-11-19T19:07:05Z  ticker=NONE  tf=M15  setup_class=  book=loose  signal_bar=1795114800
entry/stop/target/RR/size/notional/risk_realized/risk_intended = blank (no bullet was ever sized;
  risk_realized is size x |entry-stop| by definition, so filling it would invent a trade)
gate_results = R1 n-e;R2 n-e;R3 n-e;R4 n-e;R6 n-e;R7 n-e;R8 n-e (no name reached the limits - zero
  candidates); entry_window OPEN; blackout OPEN; scan 0 signals of 60 names (29 EXE-sign + 31 no-setup);
  lp_verify 0 strict / 0 loose of 0; gate/executor/reconcile not dispatched; report leg pass true with
  observation risk-8e7473a6… persisted; nav 100041.536 opening_nav 100041.536; both halts false
reason_if_rejected = NO CANDIDATES THIS TICK … (NOT a rule reject on any name; full text in the staged row)
rule_ref = no_candidates
```

Fold mechanics: base = the refetched remote blob at `FETCHED 3d5cbc97` (115607 bytes); staged = 119272
bytes; `staged.startswith(base) == True` (append-only proved); all 93 lines exactly 23 columns; 0 lines
missing `CR` (row re-serialised with `csv.writer(lineterminator="\r\n")` because the log is CRLF and role
fragments are LF). `ts` is the lp_verify verdict time (19:07:05Z), not the bar time; the bar time lives in
`signal_bar`.

## 7. Staged for pam-lead to push (this role pushed only its observation + snapshot)

- `cloud/state/runs/2026-11-19/pam4-1400-report.json`
- `cloud/state/runs/2026-11-19/pam4-1400-report.md`
- `cloud/state/logs/DECISION_LOG.csv` (folded, append-only)
- already on origin at 3d5cbc97 (pushed by me, as required mid-cycle):
  `cloud/state/risk/risk-8e7473a6….json` + `cloud/state/runs/2026-11-19/pam4-191246-1400-book-snapshot.json`
- `/data/out/2026-11-19/book_compare.json` sits **outside** `cloud/state` — do not sweep it with a broad
  path argument; it is a derived artifact, not evidence.

## 8. Limits of this statement

Between 14:00:16 ET and 19:12:46Z this fire cannot see other sandboxes; the scan/LP figures are quoted
from the lead's own shard, while the book state and both compliance legs were collected and verified here.
`origin/main` moved twice more during this fire (6aea132 → 859764a → 3d5cbc97 push target), so record and
journal counts are "at SHA 3d5cbc97", and a later force-move can still drop content. Options and ETFs
remain disabled; expiry trading and reset features were not added. Weekly Friday 22:00 ET remains a
valuation convention, not trading permission, and the Nov 27 13:00 ET last-session mapping is still
provisional pending the organiser.
