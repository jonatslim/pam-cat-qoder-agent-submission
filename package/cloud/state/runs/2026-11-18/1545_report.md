# 1545 TICK REPORT — 2026-11-18 (close-out tick, no candidates)

**Role:** pam-4-report · **Tick:** fired 2026-11-18 15:45:39 ET = 2026-11-18T20:45:39Z · **Book:** <ACCOUNT_ID> /
market 100 (paper, `sim_trade_*` only) · **Push:** not run here — the lead stages and pushes
(`FETCHED 4bdbe10b3913f0312f56ca83284880927eba3aeb`, origin since at `eca9170`).

## No candidates: the entry window was shut, not the gate

| Clock | Value | Source |
|---|---|---|
| kind | normal (full session) | `closed_dates.csv` 2026-11-18 |
| entries_stop_et | **1530** | `closed_dates.csv` / `pam_params.csv entry_window_end_et` |
| close_out_et | **1545** | same |
| this tick | 15:45:39 ET — **15 min past** entries_stop_et, at close_out | lead's tick |
| scan / gate dispatched | **no / no** | zero candidates; R1–R8 never evaluated |

**This is not a rule reject.** No candidate existed to refuse, so `rule_ref=entry_window` is used and
`gate_results` records every limit as `n-e` (not evaluated). `scripts/sizing.py` was not called — there was
no setup to size, and no number below was produced by doing the script's arithmetic by hand.

## Book at close-out (read-backed, not inferred)

| Read (`sim_trade_*`, acc <ACCOUNT_ID> / market 100) | Result |
|---|---|
| `sim_trade_position_list` | 2 rows (WMT, META), **both qty=0** → **FLAT** |
| `sim_trade_history_order_list` 1794978000000000..1795045000000000 | 13 rows, **all terminal** (4 filled / 5 cancelled), **zero in status 2 = resting**, has_more=false |
| `sim_trade_cash_info` | balance **100041.536**, mv 0, hold 0 → NAV 100041.536 |
| `unresolved_fills` | none |
| Orders placed / cancelled / modified this tick | **zero** — read-only fire |
| Flatten duty at 15:45 | **no-op, confirmed by the read** |

Status semantics 2=resting / 4=filled / 5=cancelled, per `cloud/state/runs/2026-11-18/1430_gate.json`.

## Cash floor (R8)

`cash_floor` = 5000 USD (`pam_params.csv`). Cash 100041.536 → **satisfied**, headroom **95041.536** (derived:
cash − floor). Effective deployment ceiling with the book flat is NAV 100041.536 (R3, 100% of NAV at entry
time) against `per_ticker_notional_cap` 35000 (R1+R6) — both unused this tick, listed for the deck.

## Session P&L and R-stats (log basis, rows never rewritten)

| | WMT | META | Session |
|---|---|---|---|
| Round trip | 3299772 SELL 158 @ 127.435 → 3299774 BUY 158 @ 126.82 | 3299822 BUY 56 @ 615.24 → 3299828 filled 615.472 @ 15:19:49 ET | — |
| Broker realized | **+97.17** | **+12.992** | **+110.162** gross (derived sum) |
| R_realized (logged) | 0.524 | 0.16512 | **0.68912** |
| pf_contrib (logged) | 52.14 | 13.22 | **65.36** |
| profit factor | — | — | **undefined**: gross profit 65.36 / gross loss 0.00 — no losing bullet yet, not reported as infinity |
| expectancy per round trip | — | — | 32.68 (65.36 / 2, derived) |

NAV 100041.536 − `static_nav_basis` 99935 = **+106.536**; vs the +110.162 broker figures that leaves **3.626**
of unitemized fees (a residual — the API does not itemize, so it is not verified against a fee schedule).
Cash moved **+11.002** since the 15:00 snapshot (100030.534 → 100041.536).

**Reject mix for the session (5 log rows):** 0 refusals by R1–R8 · 2 gate-passed-but-unplaced (GOOG, LLY,
blackout working-window lapse, §0.3 rule 1) · 1 entry-window non-arrival with no candidates (this tick) ·
2 executed round trips. **Every bullet that did not become an order this session died on the clock, not on a
risk limit** — the distinction the deck has to show.

*Alternate basis, stated not substituted (1500_reconcile.md D2):* WMT on a fill basis is risk 54.51,
R 1.783, pf_contrib 97.17. The logged row stays as sized per R5; both bases are visible.

## The two 1545 fires disagreed — recorded, not resolved

`eca9170` / `1545_executor.json` (earlier fire, same label): book `UNKNOWN — not read this fire`,
`run_state: FAILED-TO-EXECUTE (transport OK, tool channel absent)`, needs_human *"…Until a
sim_trade_position_list read comes back flat, treat acc_id <ACCOUNT_ID> as unverified."*

This fire: all three endpoints answered, book **flat with zero resting orders**. **That unverified flag is
closed out by direct evidence.** The earlier file was *not* edited (one writer per path, and its refusal to
size a flatten from a prior shard was the correct call in a session with no tool channel); this run's
`1545_reconcile.md` is the superseding artifact. The disagreement is about **verifiability**, not about the
book: one fire could read it, the other could not.

## Decision-log handling

1. **Appended 1 row** for this tick — `ts 2026-11-18T20:45:39Z` (decision-evaluation time), `ticker NONE`,
   `tf M15`, `setup_class` blank (no signal existed), `book loose`, all price/size/R columns blank,
   `gate_results R1 n-e;…;R8 n-e;entry_window CLOSED`, `rule_ref entry_window`, reason in
   `reason_if_rejected`. A row exists because a tick with no row is indistinguishable from a fire that never
   happened; the row records that the tick arrived, the window was shut, and the book was read flat.
   *Deviation from the lead's phrasing "use ticker field with the reason":* the reason text is **not** put in
   `ticker`, because that column is the join key and must stay a bare-upper symbol (a moomoo readback returns
   `AAPL`); `NONE` is a non-symbol sentinel and the sentence lives in `reason_if_rejected` where the schema
   intends it. Flagging rather than silently choosing: say the word and I will move it.
2. **Folded in 1 shard row** — the executed **WMT** round trip from `runs/2026-11-18/1430_exec_log.csv`,
   verbatim, which had never reached `logs/DECISION_LOG.csv` (flagged at 1500_reconcile D3 and repeated by
   1530_report). Without it the session R/PF numbers above are not derivable from the log. It is **appended**
   at the end, so the file is append-ordered, not ts-sorted (WMT's ts 19:37:38Z predates META's 20:15:27Z);
   no other role's row was moved, edited or deleted.
3. **Not actioned:** N91 — the committed META row carries `exit_reason=stop` for an exit that filled 1.40
   above its own trigger (a flatten counted as stop performance). Correcting it means appending a row citing
   order 3299822 and changes win/loss attribution, so it is the lead's call, not a unilateral edit.

## Files staged (under `/data/out` only)
`cloud/state/logs/DECISION_LOG.csv` (header + 3 preserved + WMT fold-in + this tick) ·
`cloud/state/runs/2026-11-18/1545_reconcile.md` · `1545_report.json` · `1545_report.md` ·
`1545_report_log.csv` (this tick's shard).
