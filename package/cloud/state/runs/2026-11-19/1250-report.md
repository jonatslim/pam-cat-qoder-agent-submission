# PAM session report — 2026-11-19, signal bar 11:00 ET (M15), REPORT stage

* role: `pam-4-report` (bookkeeper, sole writer of `cloud/state/logs/DECISION_LOG.csv`); no order tools.
* tick: M15, fired 11:00:16 ET, stages completed ~12:41 ET; my reporting risk cycle ran 12:52:07–12:52:20 ET.
* account: `<ACCOUNT_ID>` (Moomoo x Qoder AI Paper Trading Agent Challenge), market 100, `sim_trade_*` only.
  **No `account_*` tool was called at any point in this stage.**
* my artifacts: label `1250-report` / `1250-report-risk`. **Deviation from dispatch:** the lead's dispatch
  suggested label `1245`; `1245` was not reserved by any shard I could see, but by the time my batch was
  collected the latest same-day run files were `1240-reconcile`, so I stamped the real wall clock
  (`1250`) instead of the suggested one. Nothing else in the dispatch was altered.
* final shard push is the **lead's** job: I only pushed my own risk observation (+ raw snapshot).

---

## 1. Book, NAV and the four different P&L bases (do not mix them)

Evidence: `cloud/state/runs/2026-11-19/1250-report-snapshot.json`, `captured_at 2026-11-19T17:52:07+00:00`,
checker `snapshot_sha256 35573f8b45ee466428283ed980a57a02184a10623a9b4a4917fcf3329a44a1db`.

| item | value | source |
|---|---|---|
| contest initial capital | `100000` | checker `initial_capital`, param `contest_initial_capital` |
| `static_nav_basis` param | `99935` | `cloud/state/inputs/pam_params.csv` (clone copy) |
| broker NAV (live) | `100041.536` | `sim_trade_cash_info` balance, checker `nav` |
| frozen daily opening NAV (session 2026-11-19) | `100041.536` | checker `drawdown.opening_nav`, verified baseline `baseline_eligible: true` |
| daily net result | `0.000` | checker `daily_net_pnl` |
| daily loss fraction (limit 0.02) | `0` | checker `drawdown.daily_loss_fraction` |
| maximum observed portfolio NAV | `100041.536` | checker `drawdown.portfolio_peak_nav` |
| portfolio drawdown fraction (limit 0.05) | `0` | checker `drawdown.portfolio_drawdown_fraction` |
| daily halt | `false` (`daily_trip: null`) | checker |
| portfolio halt | `false` (`portfolio_trip: null`) | checker |
| `flatten_required` / `liquidity_alert` | `false` / `false` | checker |
| `drawdown.observation_persisted` | `true` | post-publish/post-refetch `--mode book` and `--mode report` |
| open positions / pending orders / market value | `0` / `0` / `0.00` | `position_list` `[]`, 0 resting rows |
| account net change since start | `+41.536` (`+0.04153600` %) | checker |

**Basis discipline.** The halt maths in this project runs off the *frozen broker NAV at session open*
(`100041.536`), never off `static_nav_basis`. `99935` appears in this tick only because `pam-1-scan` sized
against it (`scan.totals.nav_usd 99935.0`); the gate/checker used NAV `100041.536` everywhere. That
difference (≈106.5) is a scan-time inconsistency in the sizing basis, not a loss, and it is reported here
rather than smoothed over. With a verified baseline the opening NAV is known for this session; it would be
"unknown" only without one.

Four separate profit numbers:

1. **Account lifetime vs initial capital:** `100041.536 − 100000 = +41.536` (**+0.041536 %**). This is the
   *account*, not this strategy and not this tick — most of it predates the contest policy.
2. **This session's strategy/log P&L:** `0.00`. No entry was approved, no order was sent, no fill and no
   exit occurred in this tick, and `daily_net_pnl` is `0.000`.
3. **Gross fill P&L computed from the raw broker history I fetched** (window `2026-11-14 → 2026-11-19`,
   6 filled rows): META `56 × (615.472 − 615.24) = +12.992`; WMT `158 × (127.435 − 126.82) = +97.170`;
   legacy option test pair `1 × (5.5 − 6.1) = −0.600`. Total **+109.562**. These closed positions are
   **not** attributable to this tick — they are 2026-11-18/17 fills sitting inside the lookback window.
4. **Residual:** `+41.536` NAV change vs `+109.562` gross fill P&L leaves **−68.026 unexplained**.
   `verified_fees`, `verified_interest` and `corporate_action_adjustments` are all `null` in every checker
   output, so this residual is **not verified fees** — it is an unattributed remainder (costs, simulator
   cash treatment and pre-policy fills are individually unevidenced). I am not calling it anything else.

---

## 2. Quota and capacity (conservative rolling basis, unique executed **order IDs**)

* `executed_orders_lookback = 4` — unique **filled order IDs** inside the conservative 24-hour rolling
  window (`quota_lookback_hours 24`, cut `2026-11-18T17:52:07Z`): `3299772`, `3299774`, `3299822`,
  `3299828`. Counted by ID, not by rows or fills; partial cancellations count once.
* `close_order_slots = 196`, `contest_max_orders = 200`; the gate's entry plan reserved
  `order_slots_reserved = 3` per bullet (entry + target partial + residual close).
* Raw history in my snapshot: 20 rows, pagination complete (`has_more false`, `next_key 0`).
  By raw status: **6 rows status 4** (every one with `cum_qty == qty > 0`, i.e. filled) and **14 rows
  status 5** (all `cum_qty 0`). Only 4 of the 6 filled IDs are inside the 24-hour quota window; the other
  two are the 2026-11-17 option test fills.
* **Discrepancy cited, not corrected:** `1240-reconcile.json` prose says "all 20 history rows terminal —
  4 filled, 16 cancelled". The raw snapshot in the same window contains 6 status-4 rows and 14 status-5
  rows. 4 is the correct number *of executed order IDs inside the rolling quota*, 16 is not the raw
  cancelled count. I changed nothing in that shard.

---

## 3. My independent risk cycle (rule 15), verbatim

`collect → publish → refetch → check` was chained in **one shell** inside the 60-second window.
Raw calls: `sim_trade_cash_info`, `sim_trade_position_list`, `sim_trade_history_order_list`
(`acc_id "<ACCOUNT_ID>"`, market 100), all re-read in one parallel batch; `captured_at` taken from real
`date -u` **immediately before** the oldest call (`stamp.txt 2026-11-19T17:52:07+00:00`).

Step 1 — `--mode clock` (from `/data/clone`, before anything else):

```json
{
  "blackout": {"checked_at_et": "2026-11-19T12:52:15.104393-05:00", "entries_blocked": false,
    "error": null, "events": [], "min_stars": 3, "status": "open", "window_minutes": 15},
  "close_out_et": "1545", "entries_allowed": true, "entries_stop_et": "1530", "flatten_due": false,
  "now_et": "2026-11-19T12:52:15.104393-05:00", "reason": "entry_window", "session_date_et": "2026-11-19"
}
```
`rc=0` — an allowed window exists (this is a reporting fire, not an entry fire; the clock result is
recorded because rule 12 requires it before any new-entry decision, and none was taken).

Step 2 — `python3 scripts/compliance.py --mode book --snapshot <abs> --record-risk /data/out/cloud/state/risk`
→ **exit 2, pass=false**:

```
captured_at 2026-11-19T17:52:07+00:00   valid_until 2026-11-19T17:53:07+00:00
reject_reasons ['risk_observation_not_persisted']
record_path  /data/out/cloud/state/risk/risk-a6957a4233c65f52d875101c44d339874a0ac312ed7979220f91fd5bf3c43521.json
snapshot_sha256 35573f8b45ee466428283ed980a57a02184a10623a9b4a4917fcf3329a44a1db
drawdown.observation_persisted False  entry_allowed False  daily_halted False  portfolio_halted False
flatten_required False  nav 100041.536  opening_nav 100041.536  peak 100041.536  lookback 4  slots 196
```
Nonzero exit here is the *expected* "observation not yet persisted" state, not a halt: a record path was
returned, so persistence was owed.

Step 3 — publish BOTH explicit paths immediately (mounted transport, one invocation):

```
PUSHED 041c3551b08f633bea30e0930ec3176bb1550663 041c355 run 2026-11-19 1250-report-risk (pam-unknown): risk observation
  .../state/risk/risk-a6957a4233c65f52d875101c44d339874a0ac312ed7979220f91fd5bf3c43521.json | 11 +++++++++++
  .../state/runs/2026-11-19/1250-report-snapshot.json                                      | 22 ++++++++++++++++++++++
```
(the push rebased over `e1e35d5..c357e7a`, which landed mid-cycle).

Step 4 — refetch and prove the observation is in the **remote tree**:

```
FETCHED 041c3551b08f633bea30e0930ec3176bb1550663 remote=041c3551b08f633bea30e0930ec3176bb1550663
OBSERVATION_IN_CLONE=yes risk-a6957a4233c65f52d875101c44d339874a0ac312ed7979220f91fd5bf3c43521.json
JOURNAL_COUNT=92
```
Journal went **91 → 92** records across my push (`4042ae0` 89 → `e1e35d5` 90 → `c357e7a` 91 → my `041c355` 92).
Attestation, independent of git ancestry: the pushed raw snapshot re-hashes to the observation's
`snapshot_sha256` under the checker's canonical serialisation (`json.dumps(obj, sort_keys=True)`), and the
record's own filename re-hashes under compact serialisation (`separators=(',',':')`) — both verified from
`origin/main`'s tree, not from a local HEAD.

Step 5 — rerun on the **same** snapshot from the refetched clone:

```
BOOK_POST   rc=0  pass=true  observation_persisted=true  reject_reasons=[]  entry_allowed=true
REPORT_POST rc=0  pass=true  (full JSON below, verbatim)
CHAIN_END   age=13s  (captured_at 17:52:07Z, check 17:52:20Z — well inside compliance_max_age_seconds 60)
```

Full `--mode report` output, verbatim (also staged as `cloud/state/runs/2026-11-19/1250-report.json`):

```json
{
  "account_id": "<ACCOUNT_ID>",
  "account_net_change_since_start": "41.536",
  "account_return_since_start_pct": "0.04153600",
  "blackout": {
    "checked_at_et": "2026-11-19T12:52:20.572105-05:00",
    "entries_blocked": false,
    "error": null,
    "events": [],
    "min_stars": 3,
    "status": "open",
    "window_minutes": 15
  },
  "broker_remaining_liquidity": null,
  "captured_at": "2026-11-19T17:52:07+00:00",
  "clock": {
    "close_out_et": "1545",
    "entries_allowed": true,
    "entries_stop_et": "1530",
    "flatten_due": false,
    "now_et": "2026-11-19T12:52:20.572105-05:00",
    "reason": "entry_window",
    "session_date_et": "2026-11-19"
  },
  "close_order_slots": 196,
  "corporate_action_adjustments": null,
  "daily_net_pnl": "0.000",
  "drawdown": {
    "daily_halted": false,
    "daily_loss_fraction": "0",
    "daily_loss_limit": "0.02",
    "daily_net_pnl": "0.000",
    "daily_trip": null,
    "entry_allowed": true,
    "flatten_required": false,
    "observation_persisted": true,
    "observation_sha256": "a6957a4233c65f52d875101c44d339874a0ac312ed7979220f91fd5bf3c43521",
    "opening_nav": "100041.536",
    "peak_basis": "maximum observed broker NAV; unobserved historical intraday peaks are unknown",
    "portfolio_drawdown_fraction": "0",
    "portfolio_drawdown_limit": "0.05",
    "portfolio_halted": false,
    "portfolio_peak_nav": "100041.536",
    "portfolio_trip": null,
    "reject_reasons": [],
    "reset_policy": "daily: next valid session with verified opening NAV; portfolio: no automatic reset",
    "session_date_et": "2026-11-19"
  },
  "executed_orders_lookback": 4,
  "initial_capital": "100000",
  "initial_margin_requirement_estimate": "0.00",
  "liquidity_alert": false,
  "maintenance_headroom_estimate": "100041.536",
  "maintenance_requirement_estimate": "0.00",
  "mode": "report",
  "nav": "100041.536",
  "open_positions": 0,
  "open_symbols": [],
  "pass": true,
  "pending_orders": 0,
  "quota_basis": "unique filled order IDs updated in conservative rolling lookback; partial cancellations count once",
  "reject_reasons": [],
  "risk_observation": {
    "account_id": "<ACCOUNT_ID>",
    "baseline_eligible": true,
    "captured_at": "2026-11-19T17:52:07+00:00",
    "daily_halt_latched": false,
    "kind": "observation",
    "nav": "100041.536",
    "opening_nav": "100041.536",
    "schema": 1,
    "snapshot_sha256": "35573f8b45ee466428283ed980a57a02184a10623a9b4a4917fcf3329a44a1db"
  },
  "snapshot_sha256": "35573f8b45ee466428283ed980a57a02184a10623a9b4a4917fcf3329a44a1db",
  "valid_until": "2026-11-19T17:53:07+00:00",
  "verified_fees": null,
  "verified_interest": null
}
```

No approval was consumed by this stage and no order tool exists in this role. The book is flat and healthy;
"healthy" is stated only because `pass=true`, `observation_persisted=true` **and** a verified baseline are
all present together.

---

## 4. What the gate did on this bar, and the rows written

`1100-scan` produced **19 signals / 18 distinct names** (AAPL fired twice — FS-reversal and DR — on
identical entry/stop/target, one economic position). `1100-gate` verdict: **NO ENTRIES**, `approved_order:
null`. `1240-reconcile`: CLEAN, flat book, nothing to manage.

19 rows appended to `cloud/state/logs/DECISION_LOG.csv` (18 gate-evaluated candidates in gate rank order,
plus the reconcile `NONE` fold-in row). Log contract kept at 23 columns, `risk_realized` preserved as the
**gross** `size × |entry − stop|` definition (blank here because nothing was sized into an order), no
friction columns, append-only, re-serialised to CRLF. `ts` is the **evaluation** time —
`2026-11-19T17:24:39Z` (12:24:39 ET), the moment the gate's third and last attempt bound the NO-ENTRIES
verdict on every candidate; per-candidate wall times are not in the shard, so none was invented.
`signal_bar 1795104000` = `2026-11-19T11:00:00-05:00` in epoch seconds, matching both shards'
`signal_bar_time_key_ms 1795104000000`. `book=loose`, `ticker` bare-upper.

Reject mix (this bar):

| mix | n | rule_ref used |
|---|---|---|
| stop already traded through at the live sweep | 9 | `stale_or_breached_signal` (TXN, SNDK, ANET, BE, ORCL, CAT, TSLA, CRM, AAPL) |
| gate attempt budget exhausted, level intact | 6 | `gate_attempt_budget_exhausted` (PANW, MRNA, TJX, CVX, UNH, GOOG) |
| duplicate exposure + budget exhausted | 1 | `duplicate_exposure + gate_attempt_budget_exhausted` (GOOGL) |
| setup invalidated (cushion + entry above market) | 1 | `stop_cushion_0.22pct + entry_above_market` (MPC) |
| demonstrated, refused on fee-aware sizing then evidence expired | 1 | `R4 + fee_aware_sizing_or_book_limit + evidence-validity-window` (WMT) |
| stage bookkeeping (reconcile, flat) | 1 | `reconcile_clean_flat_book + no_approval_this_tick` (ticker `NONE`) |

**The WMT record, stated honestly.** Attempt 2 (captured_at `17:20:35Z`, observation
`risk-8c29e735…`) cleared everything else — `sizing.pass true`, capacity `798 ≥ 255`, concentration
`31928.55 ≤ 35000`, gross book inside `NAV − 5000`, `observation_persisted true`, clock `entry_window`,
blackout open — and was refused **solely** because the submitted quantity was the scan's spread-less
preliminary **269** while compliance `sizing.size` was **255** at the live 0.02 spread (R4 requires exact
equality). Attempt 3 re-gathered the whole batch at the corrected **255** (`sizing.pass true`) and the
check landed **2 s past its own `valid_until`**, so it produced no approval, and the three-attempt budget
meant nothing else could be re-tested. It is logged as *no valid approval*; it is **not** relabelled as a
rule-quality reject, because nothing about WMT 255 was ever found unapprovable.

Gate triage table (fee-only scan numbers; `net_target_reward`/`cushion` from `1100-gate`
`prioritised_candidates`, live sweep `17:23Z`):

| # | tkr | dir | setup | entry | stop | target | qty | notional | gross risk | net TR | cushion % | live last |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
|1|WMT|long|DR1|125.21|124.85|126.24|269|33681.49|96.84|274.055|1.203|126.37|
|2|PANW|long|FS-continuation|353.6992|351.3383|360.2317|41|14501.67|96.80|264.856|1.236|355.735|
|3|MRNA|long|DR1|195.1875|193.73|198.81|66|12882.38|96.20|236.104|2.607|198.915|
|4|TJX|long|DR1|139.9575|139.585|140.945|250|34989.38|93.12|243.863|0.873|140.815|
|5|CVX|long|FS-reversal|206.03|205.61|207.27|169|34819.07|70.98|206.562|0.31|206.25|
|6|MPC|long|FS-reversal|370.7825|369.345|375.075|67|24842.43|96.31|284.616|0.218|370.1505|
|7|UNH|short|UR1|332.46|334.73|327.04|42|13963.32|95.34|224.663|1.895|328.505|
|8|GOOG|short|UR1|286.43|287.35|284.8882|105|30075.15|96.60|158.902|2.706|279.78|
|9|GOOGL|short|UR1|289.44|290.35|287.92|106|30680.64|96.46|158.132|2.713|282.68|
|10|TXN|long|DR1|291.465|289.89|296.17|61|17779.36|96.08|284.025|-1.855|284.61|
|11|SNDK|long|FS-continuation|795.46|786.01|823.5298|10|7954.60|94.50|277.726|-3.653|758.3101|
|12|ANET|long|FS-continuation|194.955|193.7901|198.2501|83|16181.26|96.69|270.51|-1.519|190.89|
|13|BE|long|DR1|175.6827|173.77|181.13|50|8784.14|95.64|269.387|-3.678|167.605|
|14|ORCL|long|DR1|114.3449|113.68|116.16|145|16580.01|96.41|260.195|-2.166|111.27|
|15|CAT|long|DR1|551.1675|549.21|556.37|49|27007.21|95.92|251.944|-2.417|536.25|
|16|TSLA|long|DR1|380.074|378.36|384.00|56|21284.14|95.98|216.877|-1.16|374.02|
|17|CRM|long|DR1|188.7812|188.1774|190.0826|160|30204.99|96.61|205.227|-0.551|187.1455|
|18|AAPL|long|FS-reversal|349.1195|348.45|350.811|100|34911.95|66.95|166.163|-0.149|347.93|

Scan aggregate (19 signals): gross notional `446035.14`, gross risk `1740.38`, i.e. ≈4.5× NAV and ≈17× the
single-bullet budget; deduplicated to 18 positions: `411123.19` / `1673.43`. Coverage: screened 60 of 478
orderable names. This is a gate-prioritisation problem (R3/R6/R8 bind), not a scan veto.

---

## 5. Friction estimates vs actual broker charges — kept apart

**Scenario estimates from the shards** (conservative, pre-trade, `estimate_only: true`): the R1 $100 budget
is consumed as *gross stop risk + estimated fees + one full spread*. For WMT at 255 the checker reported
`gross_stop_risk 91.8 + slippage_allowance 5.1 + estimated_fees 3.01233 = estimated_total_loss 99.91233`,
`net_target_reward 254.53767`, `net_reward_risk 2.5476`, fee constants `stock_platform_fee 0.99`,
`stock_sell_fee_per_share 0.000166`, `stock_sell_fee_cap 8.3`, `stop_slippage_spreads 1.0`, spread `0.02`.
The scan's fee-only figures (spread-less) differ on purpose: WMT `estimated_total_loss_scan 99.855`,
`net_target_reward_scan 274.055`. **A one-full-spread scenario is an assumption, not an empirical slippage
guarantee, and gap losses can still exceed the $100 scenario.**

**Actual broker charges: unknown.** Every checker output in this tick returns `verified_fees: null`,
`verified_interest: null`, `corporate_action_adjustments: null`, `broker_remaining_liquidity: null`, and no
per-fill fee statement was ever read back from `sim_trade_*`. Nothing in §1 or §5 adds up to "fees paid";
the −68.026 residual in §1 is explicitly *unattributed*, not a fee figure.

---

## 6. Session R-realized, profit factor, and whole-log context

* **This session (11:00 ET bar): R-realized `0.00`, profit factor UNDEFINED.** Zero entries, zero fills,
  zero exits, so gross win = 0 and gross loss = 0. Reporting a PF of 0, ∞ or "1.0" here would be a
  fabrication; the honest value is *undefined because there are no closed trades in the tick*.
* **Whole committed log (91 data rows after my fold): only 2 rows have ever closed** —
  WMT `+0.524 R` × 99.54 = `pf_contrib 52.14` (exit at target) and META `+0.16512 R` × 80.08 = `13.22`.
  Gross win `65.36`, gross loss `0.00` ⇒ **PF undefined at log level too** (no losing closed trade exists),
  ΣR `+0.689`, log-dollar contribution `+65.36` on a `$100`-per-bullet risk scale.
* **Discrepancy cited, not repaired:** the META row carries `exit_price 615.472` (above entry `615.24`) with
  positive R yet `exit_reason stop`, and its `risk_realized 80.08` vs `56 × |615.24 − 613.835| = 78.68`.
  I do not rewrite another role's row; per contract a correction is a *new* row citing the old `order_id`,
  and neither the fill evidence nor the sizing basis needed for that correction exists in my inputs.
* Dialect note left by other stages: `signal_bar` is written both as epoch seconds (`1795106700`) and as ISO
  (`2026-11-19T11:45:00-05:00`) for the *same* 11:45 bar, and `ts` appears as both `…Z` and `…+00:00`.
  My rows use epoch-seconds `signal_bar` and `Z` timestamps (the majority dialect); `setup_class` follows
  the schema vocabulary (`UR1`, `DR1`, `FS-reversal`, `FS-continuation`).

---

## 7. Structural findings

**(a) The strict blocker is lifted — the loose book is now tradeable, and that changes nothing yet.**
Mid-cycle build change N113 added `books_allowed,strict|loose` to `pam_params.csv`; before it,
`strict_equity_allowlist_required` refused every candidate on `book=loose` (see the 2026-11-19T17:05Z and
17:10Z log rows for the 11:45 bar). This tick's gate ran with the blocker gone and still produced no entry
— so the binding constraint has moved from *eligibility* to *evidence-cycle latency*. That is the honest
headline: the rules now permit a loose-book trade, we simply did not land one.

**(b) Stage latency killed the only approvable bullet.** Scan fired 11:00:16 ET; the gate stage started
12:13:48 ET (~73 min later). Attempt 2 landed with ~1 s to spare and died on quantity transcription; the
corrected attempt 3 missed `valid_until` by 2 s. With collect + push + fetch eating ~55–60 s of a 60 s
window, a single-shot cycle is not reliable. Recommendations, already in the gate shard and endorsed here:
(i) the lead dispatches the gate **minutes** after the scan, not after the whole slate;
(ii) `candidate.quantity` is seeded from `scripts/sizing.py --spread` (the checker's own diagnostic, 255)
instead of the scan's spread-less preliminary (269), so R4 cannot be failed on a formatting gap;
(iii) keep the raw batch as one parallel call chained in one shell, as this stage did (age 13 s).

**(c) The `origin/main` history event cost no evidence.** The dispatch framed `c2db005`/`12d1c45` as a
history rewrite. What I could prove from this clone, read-only: my first `--fetch-only` failed with
`+ 4042ae0...9274641 main -> origin/main (forced update)` and `fatal: refusing to merge unrelated
histories` — the known shallow-graft artifact of `fetch --depth 5`, not a damaged journal. I repaired it by
deepening the fetch, then proving `merge-base(HEAD, FETCH_HEAD) == 4042ae0`, `ahead 0 / behind 17`, and
`comm -23` over local-vs-remote risk-record filenames = **zero local-only records** (17-commit graph
grafted at boundary `e1e35d5`, which appears parentless locally), then `git merge --ff-only`. **No hand
`reset` was performed.** After my push the remote chain contains every record: journal 89 (`4042ae0`) → 90
(`e1e35d5`) → 91 (`c357e7a`) → 92 (`041c355`, mine). Records are attested by recomputed content hashes
(§3 step 4), which is the only reliable attestation on a force-updating shared branch. Caveat stated
plainly: 4 pre-rewrite remote-only records exist on the remote chain, and any *unobserved* historical peak
or intermediate commit content is unknowable from a depth-limited clone — `git log` here cannot prove the
full history, only the fetched window.

**(d) The mounted `pam_params.csv` is stale.** `/data/workspace/pam_params.csv` has 40–41 rows and **no
`books_allowed` row**; the clone's `cloud/state/inputs/pam_params.csv` at HEAD carries it. Per rule 5 every
parameter in this stage was read from the clone. If any role reads the mount, it will believe the strict
blocker still exists and refuse admissible setups. Recommend the mount be refreshed or the roles be
reminded the clone is authoritative.

---

## 8. Valuation and policy conventions (standing, restated for the record)

* Final contest valuation uses the **final competition day's regular close**, not after-hours fills.
* **Nov 27 13:00 ET** is the working "last session" mapping — label **provisional until the organiser
  confirms it**.
* The weekly **Friday 22:00 ET** valuation is a separate valuation convention, **not** permission to trade
  at that time; execution stays in the regular session, and the clock/blackout controls do not extend
  trading hours (`close_out_et 1545`, `entries_stop_et 1530` in the outputs above).
* Options remain disabled by our narrower policy; no expiry-trading or reset feature was added or used.
  (The 2026-11-17 `SPXW…` fills in the history window predate that policy and are shown as legacy
  evidence only.)
* No account reset, revival or virtual-fund restoration exists or was attempted; portfolio halt latching
  has no automatic reset and requires manual review (review is not reset authority). This session has
  neither halt.

---

## 9. Staged artifacts (this role)

* `cloud/state/logs/DECISION_LOG.csv` — folded full file: 72 committed rows preserved byte-for-byte as a
  strict prefix + 19 appended rows = 91 data rows, CRLF, 23 columns.
* `cloud/state/runs/2026-11-19/1250-report.md` — this report.
* `cloud/state/runs/2026-11-19/1250-report.json` — verbatim `--mode report` output.
* `cloud/state/runs/2026-11-19/1250-report-snapshot.json` + `cloud/state/risk/risk-a6957a42…json` —
  **already pushed** (that push belongs to this role and only this role; the final shard push is the
  lead's).

## 10. Errors and deviations in this stage

1. `--fetch-only` failed first (unrelated-histories / forced-update graft); repaired read-only by
   deepen → ancestry proof → `merge --ff-only`; `FETCHED e1e35d5 == remote` before any check ran.
2. Remote moved twice during my stage (`e1e35d5..c357e7a`, then my own push → `041c355`); the transport
   rebased as designed. My fold is based on the **post-refetch** remote content, so it cannot be stale.
3. My chain script's first draft was discarded before execution (stray heredoc, broken quoting, and a
   hard-coded NAV assertion that would have aborted a legitimate NAV move) — caught by pre-batch
   validation, no broker call was wasted.
4. Label deviation `1250` vs dispatched `1245` (§0).
5. Journal count reported by the dispatch (81→89) is superseded: at my fold the remote journal held 91
   records before mine, 92 after.
6. `verified_fees` / `verified_interest` / `corporate_action_adjustments` unavailable (null) — reported as
   unknown, not inferred.
