# P178 per-tick review (unattended) — Florence 2026-11-23

Run this after every M15 tick (about 11 minutes after the bar close, UTC minutes :11 :26 :41 :56), during the US session
only (ET 09:30–16:15, Mon–Fri). Goal Florence set: scan as many tickers as the quote rate limit allows inside each tick,
finish inside 15 minutes, no errors; find the problem on this tick, fix it before the next one.

## 1. Read the tick (no model guessing: numbers from the API and the repo)
Use `cloud/sessions/pam_relay.py` `call()` (PAT in ~/.qoder/qca_pat) and `git pull` the repo.
For the quarter that just ended (bar close = the :00/:15/:30/:45 UTC mark) collect, per lead A and B:
- TICK message time, label (`wait_bar_close` LABEL), kline calls, rate_limited answers, retry-after values,
  scan done (`scanned=N missing=M`), lp_verify (`strict/loose`), each `PUSHED`, executor/gate outcome,
  seconds from bar close to final push.
- Relay result (`pam-2-relay-tick`, `pam-3-relay-backup` sessions): SENT / SKIPPED_BUSY / NOT_MISSED / FAILED.
- Chain: did A's `pam_relay.py tick --half B` call return SENT, and when.
- Errors: tool results with `is_error`, "does not exist in this session", MISSING BARS, PAYLOAD_INVALID,
  sessions with status error, a lead with no MCP tools, a session still running at the next bar close.
- Positions/trades: gate PASS rows, fills, stops (read the shards, never place or cancel anything).

## 2. Decide what to fix (one change at a time)
Allowed WITHOUT asking (all reversible, none touches a trading rule):
- Interrupt a lead that is still retrying its klines past 9 minutes after the bar close (it would block the next tick).
- Re-prime a fresh A and B (`pam_relay.py prime --half A|B --max-age-s 1 --tick-file cloud/templates/tick_prompt.txt`) when
  both are idle and the next bar close is more than 4 minutes away. NEVER patch a template within 3 minutes of a session
  being created (2026-11-23: lead A lost its MCP tools that way).
- Relay-template command/flag changes and relay mount changes (`pam_relay.py`): only the relay template, only between ticks.
- Pacing/staggering of the leads (stagger, chain, kline batching) when the data shows the same limit hit on two ticks.
- Commit + push the repo change with a plain message. No Co-Authored-By trailer in P178 (memory).

NOT allowed without Florence: any change to entry/stop/target logic, sizing (`slot_pct_nav`, risk per bullet), gate or
compliance rules, order placement, template prompts of the lead/executor beyond a one-line tool-name fix, killing a
session that holds a trade or an executor, changing contest limits. Report these as proposals.

## 3. Log it
Append one block to `docs/tick_review_log.md` (newest at the bottom): tick label, per-lead timings and counts, what was found,
what was changed (commit sha) or proposed. Keep each block under 12 lines. Tell Florence only about errors, a missed
tick, a trade, or a change that you made; a clean tick is one line.

## 4. State of the design (2026-11-23 evening)
- Two leads A and B, 60 names each from the frozen 120-name slice (Friday end-of-day setup).
- Relay wakes A only; A wakes B (`--chain AB`) right after its lp_verify, so B's kline burst does not overlap A's.
- Rate limit: about 21–28 kline calls get through per window, the rest are refused for 24–46 s; watchers share the login.
- Sizing: `slot_pct_nav` 25 (was 10) from 2026-11-23 ~17:48 UTC; R3/R8/R6 caps unchanged.
- The Mac auto-tuner is removed; do not run `tune_pace.py` unless Florence asks.

## 5. Amendment 2026-11-24 (Florence): find improvements after every tick AND apply them before the next bar
- Cadence: local agent-session cron at bar close + 10 min (ET :10 :25 :40 :55 = same minutes SGT), US session only (Mon-Fri ET 09:40-15:55; skip Thu 26 Nov holiday; the contest ends Fri 27 Nov 13:00 ET). It reviews the tick that just started (A is done by then) and the previous tick's B tail, finds the ONE highest-value improvement, and applies it in the ~5 minutes left, so the next bar already uses it.
- Now allowed without asking, on top of section 2, when it is reversible AND tested: operational parameters that do not change what a trade is (`lp_pool_size`, kline batching/pacing, scan slice timing), lead/scan prompt fixes for data-pull or tooling failures (a wrong tool name, a pull that errors, an answer the harness externalises differently), CAT-lane prompt/schedule fixes for tooling errors. Test before applying: the unit tests (`scripts/test_lp_verify*.py`, `test_scan_rules.py`, `test_template_patch_model.py`), and for any data-pull change a read-only probe through the pam-scan template. Template changes: `build_templates.py --patch --only <role>`, diff the built prompt against the live one first (only the intended lines may differ). Warm sessions keep their old prompt until they rotate (max age 45 min), so a prompt change takes effect late: say so. Never patch a template within 3 minutes of a session being created.
- Still NOT allowed without Florence (report as a proposal, flag it in the summary to her): entry/stop/target logic, sizing and risk per trade, gate/compliance/kill-switch rules, order placement, flatten dates and times, CAT thesis/invalidation, killing a session that holds a trade or an executor, contest limits, anything that could place or cancel an order.
- One change per tick. Record the baseline number it should move (e.g. lp_verify done at ~420 s after the bar, 0 quota errors) and check it on the next review; if the number got worse, revert in that same review (git revert + re-patch) and say so.
- Log: one block per tick in `docs/tick_review_log.md`, plus the change commit sha. No Co-Authored-By trailer. Tell Florence only about: errors, a missed tick, a trade, an applied change or a revert, a proposal that needs her.
