---
name: pam-risk
description: Apply fee/spread-aware sizing, persistent broker-NAV halts and raw-evidence approval. Use for gate, entry, monitor, reconcile, flatten and report, including flat books and every session boundary.
---

# Risk limits, evidence and the clock

**CONTEST_CONTROL_V2.** Use `scripts/compliance.py`, `scripts/sizing.py` and `scripts/risk_state.py`
from the fetched clone; read limits from `cloud/state/inputs/pam_params.csv`, not memory. Missing
scripts/inputs or invalid evidence means NO NEW ENTRY. Preserve Efficient and regular-session execution.
Never fabricate raw broker data or calculate an approval mentally. Scanner sizing is preliminary only.

## Sizing and execution friction

| Control | Apply |
|---|---|
| R1 | $100 inclusive stop-loss scenario: gross stop risk + estimated fees + one current full spread per share |
| R6 | Aggregate held/pending exposure by ticker; cap at min($35,000, 40% of $100,000 initial capital, 40% of current NAV) |
| R3/R8 | Gross book at most 100% of entry-time NAV; retain $5,000 cash buffer including estimated fees and check broker liquidity/margin |
| R7 | At least three names above $70,000 gross exposure; implied by the per-name cap, not a way around it |
| R4 | Whole shares only, at least one; candidate.quantity must EXACTLY equal compliance output sizing.size |
| R5 | Preserve historical gross risk_realized and the 23-column decision-log schema; keep friction separate in shards |

Use the script's integer search, not the old gross-only rounding table. For positive quantity `q`,
the current fee estimate is `$0.99 * 3 + min(q * $0.000166, $8.30 * sell_order_cap_count)`.
Reserve three executed orders (entry, possible partial target, residual close); allow two sell caps
for a split long exit, one for a short entry. Fit `q * abs(entry-stop) + estimated_fees + q * spread`
within $100 and the remaining name cap; book/cash/capacity checks can still reject that size.

Require a directional `target` and fresh raw bid/ask. Reject unavailable/stale spread and nonpositive
net target reward after fees and scenario slippage. Do not invent a 2R floor. Keep `risk_realized` as
gross stop risk, not total cost; carry the checker's `friction` separately, including estimated fees,
slippage allowance, total loss, net target reward and net reward/risk. Label all as estimates, never
actual fees. One full spread is an assumed scenario, NOT an empirical full-slippage guarantee;
gaps and adverse fills can exceed $100. Missing spread/target in scanner sizing is preliminary,
not a zero-cost entry approval. R2 remains a volatility clamp/flag, not a volatility veto; other
risk checks still bind. Passive concentration appreciation alone is not a reason to liquidate.

## Persistent broker-NAV halts

| Control | Trip and reset policy |
|---|---|
| Daily | At least 2% below frozen session-opening broker NAV; latch for that ET session even after recovery. Reset only on the next valid calendar session with its own verified opening baseline. |
| Portfolio | At least 5% below maximum observed broker NAV (peak seeded by initial capital); latch indefinitely. Manual review required; NO auto reset on rollover, recovery or schedule resume. |
| Missing evidence | Missing/invalid journal or daily baseline blocks entries and healthy/CLEAN claims; never substitute static NAV, a remembered opening or a fabricated record. |

Keep `cloud/state/risk/risk-<hash>.json` immutable. Only the scripts may produce observations from raw
broker snapshots. Preserve the committed bootstrap and every record; never edit/delete records,
rebootstrap, or implement/use a portfolio-clearing tool. Manual review itself does not authorize a
reset. Unobserved historical intraday peaks are unknown, not reconstructed strategy P&L.

Let the script record opening NAV automatically only on a valid contest session at/after **09:00 ET**,
with positive broker NAV, flat positions, no pending orders and no fills since ET midnight. Freeze
the first persisted qualifying baseline; late-arriving observations cannot replace it or clear a
persisted daily halt. Conflicting persisted baselines fail closed. The 09:00 monitor supports this baseline. Keep pre-open health read-only; do not broaden its permissions.

## Raw snapshot contract

Gate and executor independently gather entry evidence. Monitor, reconcile, flatten and report must
also gather cash, positions and ALL history, **even flat**. Set `captured_at` immediately BEFORE the
oldest call, with timezone offset, not at file-write time. All evidence and quotes must be at most
480 seconds old at check/submission. Use the real clock; never supply `--now` in production.

| Key | Exact source |
|---|---|
| `account_id`, `market` | `"<ACCOUNT_ID>"`, `100`; use these arguments on every account call |
| `captured_at` | Oldest acquisition timestamp, ISO with UTC offset |
| `history_start` | Actual query start, contest inception or earlier AND at/before now minus 24 hours |
| `cash` | Entire unmodified `sim_trade_cash_info` response |
| `positions` | Entire unmodified `sim_trade_position_list` response |
| `order_pages` | ALL raw `sim_trade_history_order_list` responses in cursor order through `pagination.has_more=false` |
| `quotes` (entry) | Entire `quote_market_snapshot` response for candidate and every held/pending name |
| `order_book` (entry) | Entire `quote_order_book(code=<candidate>, num=1)` response: unmodified `data` array, `code`, `books`, `bid_flag`, `ask_flag`, `bid_list`, `ask_list`, level prices/volumes and `exchange_data_time_ms` |
| `capacity_request` (entry) | Exact `sim_trade_max_buy_sell` arguments: `acc_id`, `market`, `symbol`, `order_type`, and `price` ONLY for a limit entry. N125 (Florence 2026-11-20) made the entry a market order, whose probe names no price: a probe taken at the other shape is evidence about an order that is not being sent, and `incomplete_or_invalid_evidence` is correct |
| `capacity` (entry) | Entire response to that request |
| `candidate` (entry) | `symbol`, `quantity`, `entry`, `stop`, **`target`**, `atr20`, `direction` (`long`/`short`), `book` (`strict` or `loose` — compliance admits whichever `books_allowed` in `pam_params.csv` names, and `book_not_permitted` is the only book refusal), `order_type` — which must equal what `entry_order_type` in `pam_params.csv` selects: `3` for `market` (the decision and the default) or `1` for `limit` (the rollback). A candidate of the other type is refused on its face |

Use history timestamps in microseconds and follow each `next_key`; include old still-pending orders,
cancellations and partial fills. Never filter history, fabricate pagination, or turn errors into empty
lists. Preserve strict strategy evidence; the label alone proves nothing. Require a tradable S&P equity
priced at least $1 and company market cap at least $500m (`total_market_val` is USD). ETFs/options,
real-account `account_*` tools, resets, restoration and simulator exploitation remain forbidden.

The entry leg's own shape is a parameter, not a habit (N125, Florence 2026-11-20):
`entry_order_type` in `pam_params.csv` selects `market` (the shipped decision: `order_type` 3, no price, sized
and guarded on the live ask/bid, `order_trade_time_type` 1 so it cannot fill outside the session) or `limit`
(the rollback: the priced resting limit, byte-for-byte the pre-change trade, including its priced capacity
probe). `entry_max_drift_atr` is the one new guard a market order needs — the live touch may not sit further
from the §6 zone price than that many of the candidate's own ATR20 (`entry_drift_beyond_collar`), because a
resting limit could never fill worse than its own price and a market order can pay anything. Neither row
moves R1-R8, the stops-as-trigger rule (N84) or the target leg.

## Collect, publish, refetch, check — every risk-observing role

1. Fetch with `sh /data/workspace/pam_state.sh --fetch-only` and work from `/data/clone`. Require the
   latest remote tree, not just a successful fetch message. Keep each raw batch immutable at
   `/data/out/cloud/state/runs/<ET-date>/<unique>-snapshot.json`; use a new unique name for every batch.
2. From `/data/clone`, stage its script-derived observation:

   ```sh
   python3 scripts/compliance.py --mode book --snapshot <absolute-snapshot-path> --record-risk /data/out/cloud/state/risk
   ```

   Inspect the JSON even on nonzero exit; a halt OR merely `risk_observation_not_persisted` can cause
   it. Do not use a success-only shell chain that skips publication. If `risk_record_path` is returned,
   immediately push BOTH journal directory and that exact raw snapshot via the mounted transport:

   ```sh
   sh /data/workspace/pam_state.sh <ET-date> <unique-label> "risk observation" cloud/state/risk cloud/state/runs/<ET-date>/<unique>-snapshot.json
   ```

   Substitute the actual exact snapshot filename, not the whole runs directory. Do not wait for the
   end-of-turn shard. No returned record path or failed publication means no entry; retain diagnostics
   and apply safe-reduction rules below. Do not manufacture a replacement record.
3. Require `PUSHED` or remotely verified `NO_LOCAL_CHANGES`, then FETCH AGAIN:

   ```sh
   sh /data/workspace/pam_state.sh --fetch-only
   ```

   Require `FETCHED` SHA equal to remote SHA and the clone to include the latest remote journal,
   this observation and its raw snapshot. A fetched remote ref with stale local HEAD is insufficient;
   fail closed rather than resetting the clone or assuming it advanced. The checker defaults to
   `/data/clone/cloud/state/risk`; NEVER point `--risk-dir` at staging to obtain approval.
4. Rerun the SAME snapshot from that updated clone, without `--record-risk`: `--mode entry` for an
   entry decision, `--mode book` for management, `--mode report` for reporting. Example entry check:

   ```sh
   python3 scripts/compliance.py --mode entry --snapshot <absolute-snapshot-path>
   ```

   Entry requires exit 0 AND `pass=true` AND `drawdown.observation_persisted=true`, before `valid_until`
   and within 480 seconds of the oldest evidence/quotes. Staging alone NEVER authorizes entry. Pass the
   exact `approved_order`, approved candidate/target, snapshot path/hash, expiry, drawdown and friction
   downstream. Executor must independently repeat the entire process; gate PASS is not reusable.
5. On expiry, obtain a NEW full raw batch and repeat stage/publish/refetch/check. Bound this to three
   complete attempts per decision, including resizing; exhaustion means NO ENTRY, never stale approval.
   If quantity differs from `sizing.size`, gate may use that diagnostic to update candidate.quantity,
   then gather/publish/check a NEW snapshot. Do not alter published snapshots or silently resize after
   PASS. Executor returns a mismatch to gate. Any intervening order or changed price/quantity invalidates
   approval. Never delete inconvenient evidence or bypass refusal with another tool/raw HTTP.
6. Immediately after entry/exit readbacks, gather updated cash/NAV, positions and ALL history and
   repeat publication/check, capturing intra-minute loss rather than waiting for the next monitor.
   Keep final decision/action shards separate and push those too.

## Risk reduction and flat monitoring

On `drawdown.flatten_required` OR a known daily/portfolio halt, executor must cancel competing
entries/targets, confirm terminal, reread and close only residual quantities. **No targets or entries**.
Persist the trip before actions when possible; a persistence failure forbids entries but must NOT
prevent safe risk reduction with fresh validated history/quota. Retain a known halt even if a later
read/check fails. Never wait for journal repair before an otherwise safe close.

Do NOT require `book.pass=true` or persisted risk for a risk-reducing close: daily/portfolio/missing
baseline or persistence refusals can still return validated `close_order_slots`. Before each new
close/target require fresh complete history and `close_order_slots >= 1`; under a halt only closes are
allowed. Cancel competing legs, confirm terminal, reread and size from actual residual positions,
never a dispatch or remembered fill. Do not reverse positions or send parallel orders. Unverified or
exhausted quota allows cancellation but no new orders; alert with unclosed quantities. Partial entries
require cancel-confirm-reread before protecting actual fills; check post-entry NAV before any target.

Remove the flat-book shortcut: every MONITOR/RECONCILE must fetch, read cash/positions/ALL history,
record/publish/refetch/check. Only flat/no resting orders AND a healthy fresh post-publish book result
with `drawdown.observation_persisted=true` permits CLEAN. Missing journal/baseline, persistence failure
or known halt must report FAIL/HALT even flat. Missing protection, stop breaches, liquidity alerts
and calendar flatten deadlines still require management. Monitor never enters, places targets or loops.

## Clock, quotas and reporting

Run `python3 scripts/compliance.py --mode clock`; use `closed_dates.csv` for the ET date. Unknown,
closed or outside-contest dates block entries. Keep normal entries 09:30–15:30 and flatten 15:45;
**Nov 25** entries stop 13:00, flat 13:45; **Nov 27** entries stop and flatten 12:45. Monitor owns early
deadlines. Pre/after-hours remain no-entry; a cutoff never disables risk-reducing management.
Respect `event_blackout.csv`, ±15-minute macro blackouts for ≥3-star prints, and the two-M15-bar
open-gap gate after a pre-market print. Do not widen hours or turn a refusal into a queued entry.

Count at most 200 unique executed order IDs **per quota day**: the count RESETS at 17:00 SGT = 04:00 ET, the
pre-market-to-after-hours window of one US trading date (N97, organiser calendar supplied 2026-11-20; the
conservative rolling-24h window is retired, and 27 Nov's half day still keys 27 Nov). Partial fills count
once, unfilled cancels/amends do not. Reserve pending unexecuted orders,
one exit per open position and pending opening name, plus three slots per proposed entry; reservations are not executions. Enforce
at most 100 positions including pending openings. Treat direct remaining liquidity as unknown; margin
headroom is an estimate (long initial/maintenance 50%/40%, short 60%/50%). Financing assumptions are
4.8% long / 6.0% short annualised, not verified charges.

Report frozen daily opening NAV, daily net/loss fraction, maximum observed portfolio NAV/drawdown,
both halts/trips and `drawdown.observation_persisted`. Keep original $100,000, broker NAV/account return,
strategy/log P&L and gross fills distinct; `static_nav_basis` is not initial capital. Keep daily results
unknown without baseline, and friction estimates separate from actual fees, interest and corporate
actions, which require individual broker evidence. Residuals are not fees. Never rewrite gross
`risk_realized`, add friction columns to the fixed log, or hide discrepancies by changing history.

These controls are agent-invoked, not a broker-side interceptor. Cross-session races, gaps and unobserved
NAV moves remain limitations; never claim guaranteed loss bounds or unbypassable enforcement.
