# Tick shard 0945A — lead A — 2026-11-27

- produced_by: pam-2-lead (HALF=A, inline scan + inline gate, no pam-scan / pam-gate children)
- fire: clock ran 2026-11-27T09:45:14-05:00; `wait_bar_close.py --half A` printed `WAIT 12.4 s for the 0945 bar + 30 s (now 09:45:17 ET)` then `LABEL 0945A`
- transport: `sh /data/workspace/pam_state.sh --fetch-only` → `FETCHED cd12494ac072656a76adea59501838c3fc024418 remote=cd12494ac072656a76adea59501838c3fc024418 mode=ff kept=0`
- label source: `wait_bar_close.py --half A` only; the bar that closed is the 09:30–09:45 ET bar
- params source: `/data/clone/cloud/state/inputs/pam_params.csv` at tip cd12494 (rule 5). Nothing in this shard comes from the mounted copy (it still diverges — see flags).

## Clock (CONTEST_CONTROL_V2, `compliance.py --mode clock`)

```
entries_allowed: true
reason: entry_window
now_et: 2026-11-27T09:45:14.907673-05:00
close_out_et / entries_stop_et: 1245
flatten_due: false
blackout: status open, entries_blocked false, window_minutes 15, min_stars 3, events [], checked_at_et 2026-11-27T09:45:14.907673-05:00
```

Entries were allowed for the whole tick. Today is the contest last session and a half day
(`market_closes_early_et 1300`, close-out 12:45).

## Signal bar — fresh this tick

`scan_slice.py` reported `signal_bar=1795790700000 (2026-11-27 09:45:00 ET)`, which matches the label
(the 09:45 bar END), so unlike 0930A this tick evaluated today's own bar and not the 2026-11-25 16:00
close. The two-session-stale-bar problem that flagged 0930A does not apply here.

## Book read (flatness evidence, direct reads)

- `sim_trade_position_list` (acc_id <ACCOUNT_ID>, market 100): `{"positions":[]}`
- `sim_trade_history_order_list` window 1795000000000000..1796000000000000: page 1 (50 rows,
  `pagination.next_key 3305495`, has_more true) + page 2 (`has_more false`). Every row on both pages is
  terminal — status 4 (filled) or 5 (cancelled); the cancelled ones are old target/GTC probes. Newest
  `create_time` 1795632327000000 = 2026-11-25 13:45 ET (`PAM watch-NVDA deadline flatten x11`, status 4).
  No order exists from 2026-11-26 or 2026-11-27.
- ⇒ book FLAT: no position, no resting order, nothing placed or amended by this tick. This read is the
  flatness evidence; no monitor shard was needed.
- `sim_trade_cash_info` was deliberately NOT called: no approval was being sought, so no rule-15 entry
  batch was collected. The NAV figure below (99935) is `static_nav_basis` echoed by the scan shard, not a
  live broker NAV.

## Data calls

Turn A (one turn): 60 × `quote_cur_kline` (ktype 7, num 370, autype 1) for the half-A block + 1 ×
`quote_market_snapshot` (60 codes) + positions + history page 1.
- First 30 klines (ranks 1–30, NVDA…GS) returned `ret_code 0`; the last 30 (NFLX…NOW) returned
  `{"ret_code":-11,"ret_msg":"rate limit exceeded","error":{"code":"rate_limited","message":"too many
  requests, retry after 57-58s"}}`. Snapshot, positions and history page 1 all succeeded.
- Repair: one 42 s backoff, then two rounds of 15 names. All 30 returned `ret_code 0`. Final coverage
  `missing=0`, `names_missing_bars []` — the `--payload` fallback and the pam-scan child were not needed.

Turn B (one turn, kline calls only): HTF for the 3 candidate names, `quote_cur_kline` daily
(ktype 2, num 250, autype 1) and H1 (ktype 9, num 370, autype 1), no `start`/`end`. First attempt: all
6 calls `-11 rate limit exceeded (retry after 28s)`. After a 35 s backoff all 6 succeeded (retried once,
per the no-more-than-one-retry rule). `lp_verify.py` ran in the NEXT turn, never the same turn.

## Scan (`scan_slice.py`, inline)

```
scan_slice: screened 60 / not screened 418 of 478 orderable names
signal_bar=1795790700000 (2026-11-27 09:45:00 ET) scanned=60 missing=0 signals=3 rejected_names=57
clock: exit=0 entries_allowed=True reason=entry_window | blackout_at_signal_bar=False (open)
```

Candidates, in slice order, each `book: loose`, from `/data/out/cloud/state/runs/2026-11-27/0945A-candidates.json`:

| symbol | setup | side | entry | zone | stop | target | ATR20 | risk $ |
|---|---|---|---|---|---|---|---|---|
| US.PANW | UR | short | 345.19 | [338.56, 345.19] | 351.82 | 333.00 | 4.5315 | 92.82 (qty 14) |
| US.UNH | DR | long | 350.90 | [350.90, 352.81] | 348.99 | 356.38 | 1.9934 | 95.50 (qty 50) |
| US.CVX | DR | long | 213.9654 | [213.9654, 214.8009] | 213.13 | 215.66 | 0.8796 | 96.60 (qty 115) |

Rejects 57: `no_setup_pattern_completed` = 42 names, `current_bar_is_not_an_EXE_sign` = 15 names
(MU SNDK XOM ADI CRWD V TXN JPM MA QCOM COHR WDC STX MCD NOW).
Totals: `candidate_count 3`, `gross_notional_usd 46984.21`, `gross_risk_realized_usd 284.92`,
`nav_usd 99935` (static basis). `strict_only_pool true`, `deferred_by_gate_cap []` — the gate cap
(`gate_max_candidates 5`) and the LP pool (`lp_pool_size 12`) never bound this tick.
My block is ranks 1–60 of the frozen 120-row `scan_slice_2026-11-27.csv` (121 lines with header);
`scan_slice.py --half A --print-names` re-printed it this tick and it is identical to 0930A's.

## LP verify (`lp_verify.py`, inline, strict-only)

```
0 strict / 3 loose of 3; strict-only: 0 go to the gate, 3 dropped or deferred
  PANW    short loose  None  None  no live unbreached high swing of daily/H1 intersects the signal bar or sits within 1 x ATR20 of it
  UNH     long  loose  None  None  no live unbreached low swing of daily/H1 intersects the signal bar or sits within 1 x ATR20 of it
  CVX     long  loose  None  None  no live unbreached low swing of daily/H1 intersects the signal bar or sits within 1 x ATR20 of it
```

`codes_with_series` = CVX, PANW, UNH — both frames of all three names had real bars, so no candidate was
dropped for a data/quota gap (`bars=0` did not appear); this is a genuine 0-strict tape, not a blank one.
`verdicts` all `loose`, `wing 3`, `tolerance_atr 1.0`, `min_bars {daily 60, H1 60, M15 20}`.
`deferred_not_gated`: PANW / UNH / CVX, each `{book: loose, why: loose}` — never gated, per the
strict-only rule (`books_allowed,strict`, Florence 2026-11-21).

## Gate — NOT DISPATCHED

lp_verify returned 0 strict candidates, so the candidate list reaching the gate is empty and this tick
runs the empty-tick short path: no `gate_batch.py --phase plan`, no broker evidence batch, no `--phase
decide`. With no candidate being approved there was nothing to collect a rule-15
cash/positions/history + `quote_order_book` + `sim_trade_max_buy_sell` batch for, so no risk observation
and no raw snapshot were produced this tick, and the displaced queue was not touched.
Slot accounting: 0 of my 5 half-A slots (`pipeline_slots 5`, `slot_pct_nav 25`) are in use — the book is
flat and no order is resting.

## Executor — NOT DISPATCHED

No `dispatch_ready`, no hand-off, no order placed, amended or cancelled. I hold no order tools and used none.

## Reconcile — NOT DISPATCHED

reconcile: not dispatched, no order placed, book flat on direct read (positions `[]`, every history row
terminal); stops are owned by pam-watch per position, and no position exists to watch.

## Report

report: not dispatched, empty tick, heartbeat row folded by the next report stage
(`pam_ledger.py --fold` is idempotent, so this evaluation still gets its DECISION_LOG row, N52).
Evidence that the fold path works today: my 0930A shard was taken up by commit cd12494
"tick review log 11-27 0930A", which touched only `docs/tick_review_log.md`.

## Relay (serial chain AB)

Fired in the same shell line immediately after `lp_verify.py` returned, before the heartbeat, this shard
and the push — one call, not retried:

```
RELAY PREWARMED <QCA_SESSION_ID> HTTP 200 age_m=32; replacement <QCA_SESSION_ID> setup message HTTP 200
```

Note for the report stage: the answer is `PREWARMED`, not one of the four words the procedure lists
(SENT / CHAIN_END / SKIPPED_BUSY / FAILED). It woke the existing lead-B session (age 32 min) and also
issued a replacement session `<QCA_SESSION_ID>`. Lead B has therefore been released for this bar.

## Corrections and flags for the report stage

1. **Heartbeat boilerplate is wrong again.** `0945A_heartbeat.csv` reads "scan signals 0 of 60 names"
   and "empty candidate file". Truth for this tick: **3 signals, non-empty candidate file (3 rows)**; the
   tick was empty-*gate* only because `lp_verify` kept 0 strict. The `--rejects` string I passed
   (`no_setup_pattern_completed=42;current_bar_is_not_an_EXE_sign=15`) and the signal bar 1795790700 are
   correct. Per the heartbeat convention the CSV was left untouched after writing (appends reset the
   journal hash chain); this shard is the accurate record.
2. **Symbol normalisation in the reject breakdown.** The 42-name `no_setup_pattern_completed` list contains
   `B` where my slice row is `US.BRK.B` — the driver's bare_upper normalisation drops the `BRK.` prefix.
   Same name counted once, coverage unaffected; worth a look before a report stage joins reject names back
   to slice symbols.
3. **Tool-name rule is still inverted in this session.** Bare `sim_trade_position_list` / bare quote names
   are rejected ("does not exist in this session's tool set"); every broker and quote call this tick used
   the registered `mcp__moomoo-mcp__*` form. Recorded rather than silently adopted, per the role card.
4. **Params mount-vs-clone divergence persists.** The mounted `/data/workspace/pam_params.csv` still leads
   the clone (`scan_slice_size 480`, extra `pipeline_leads 8`, `gate_max_candidates 2`, `lp_pool_size 20`,
   `pipeline_slots 2`, `slot_pct_nav 6`), which would have made my block 15 names instead of 60. I used the
   clone (rule 5) — ranks 1–60 — consistent with today's 120-row freeze and the A/B-only shards of
   2026-11-26. Still open with Florence.
5. **Shared-login quote throttle cost two extra rounds this tick** (30 of 60 M15, then all 6 HTF). Both
   repaired with a single backoff and one retry round; no name ended untested.
6. `docs/tick_review_log.md` moved the remote tip between my 0930A push and this fetch (ed7264a →
   cd12494); content diff is that one file only, so the slice and params I rely on are unchanged.
