# CONTEST_PLAN — PAM on moomoo paper account `<ACCOUNT_ID>`

> **Superseded in part (2026-11-28):** this v0 plan is the 18 Nov design. Since 2026-11-20 (`hold_overnight = 1`) ordinary days are carried overnight and entries run to the 16:00 ET close; only the special sessions (25 Nov 13:45, 27 Nov 12:45 ET) flatten, via `closed_dates.csv`. The 15:30 / 15:45 / 04:45 SGT rows below describe the 18 Nov design. The current governing documents are `STRATEGY.md` section 16 and `README.md`.

Status: **v0, 2026-11-18.** Contest = *Moomoo x Qoder AI Paper Trading Agent Challenge*.
This file holds contest **adaptations and pre-commitments**. Course rules live only in
`STRATEGY.md` and are authoritative; anything inferred is marked `(infer)`.

## 0. Constraints the contest imposes

| Item | Value | Source |
|---|---|---|
| Development + trading window | 17–28 Nov 2026 | contest brief |
| Submission deadline | 30 Nov 2026 23:59 SGT | contest brief |
| Finalist presentation | 8 Dec 2026 (top 10) | contest brief |
| Trading sessions remaining from 18 Nov | **7** — 18, 19, 20, 23, 24, 25, 27; 26 Nov closed, 27 Nov half day (§0.2) | derived |
| Account | `<ACCOUNT_ID>` "Moomoo x Qoder AI Paper Trading Agent Challenge", `account_type 2`, `market_id 100` | `sim_trade_account_list` |
| Market | **US only** — the contest account is US | same |
| NAV / buying power | $99,935.37 / $199,870.74 long | `sim_trade_cash_info` |
| Execution tool family | `sim_trade_*` (NOT `trading_order_place`) | verified 2026-11-18 |
| Tradable asset classes | Broad ETFs, stocks, leveraged ETFs, options — **not** crypto/futures. **Our v1 scope is narrower: S&P 500 stocks only** (§1 D2) | rules deck §0.4 |
| Eligible-universe screens | share price ≥ USD 1.00 **and** market cap ≥ USD 500M — tooling proven: `quote_stock_screen` factors 2201 / 2301, both scaled ×1e3; 4,146 US names pass (§2.5) | rules deck §0.4 |
| Universe list (ours) | **503 S&P 500 constituents**, snapshotted 2026-11-18 to `cloud/universe/sp500_moomoo.csv` (§1 D2) | Florence's D2 decision |
| Minimum order size | **1 whole share — fractional is rejected** by `sim_trade_input_order`; measured 2026-11-18 (§2.1 R4) | smoke test |
| Tradable symbols on `<ACCOUNT_ID>` | **NOT all of them.** Every REIT probed is rejected with a generic `ret_code -5` while stocks and even a true ETF are accepted — 3/3 REITs failed (`US.WY`, `US.O`, `US.PLD`), 6/6 non-REITs passed. 28 of the 503 constituents (5.6%) are REITs (§1 D2) | probe orders, 2026-11-18 |
| Risk-adjusted return (Sharpe) | Daily **end-of-day** portfolio returns: each day's closing Net Liquidation Value vs the previous day's close. Window **17–27 Nov**; the 27 Nov session closes **02:00 SGT (28 Nov)**, and **all positions must be closed by then** so profit counts as the final return (§0.4) | organiser answer, supplied 2026-11-20 |
| Hard execution ceiling | 200 **executed** orders/day ≈ 100 round trips (§0.4) | rules deck §0.4 |
| Concentration cap | ≤ 40% of **initial** assets per stock/ETF = static **$40,000**; ≥ 3 tickers only if deploying 100%; breaches from price movement / options exercise are exempt | rules doc, quoted §0.4 |
| Sizing buffer under the cap | target **35–38%** of assets per name, as the organizer's own headroom under 40% | rules deck §0.5 |
| Options expiry | ETF / stock option positions must be closed **before expiry-day market close** — no assignment, no unintended share delivery | rules deck §0.5 |
| Extended-hours windows | Pre-Market **17:00–22:30 SGT**, After-Hours **05:00–09:00 SGT**; limit orders only in both | rules deck §0.5 |
| Trading window (ours) | Regular hours only: **09:30–16:00 ET = 22:30–05:00 (+1d) SGT**, offset fixed at +13 (§0.2) | derived, ET+13 |
| Daily flatten deadline (superseded 2026-11-20, see banner) | **15:45 ET = 04:45 SGT**; half day 27 Nov **12:45 ET = 01:45 SGT** (§0.2, §0.5) | picked 2026-11-18 |
| Reset card | **Not permitted.** Drawdown limits, position-level stops and liquidity buffers are the only recovery | rules deck §0.5 |
| Required deliverables | Qoder-generated deck, runnable agent package, strategy explanation, risk limits, decision log, trade fills + results, demo incl. failures | contest brief |

Scoring: risk-adjusted return 25% · Qoder/QCA usage 30% · strategy & risk design 30% ·
reusability & documentation 15%. Only the 25% bucket accrues in wall-clock time, so the
scan→gate→order→log loop runs crude-but-live first; artifacts are built in parallel.

### 0.1 Organizer's stated goal (kickoff deck, photographed 2026-11-18)

The deck numbers all three lines "1." — they are three separate goals:

| # | Deck line | What it implies for this plan |
|---|---|---|
| 1 | **Speed Trading: Find & Trade Your Edge in 2 Weeks** | The window is the point. A correct strategy that produced 12 trades scores worse than a rough one that produced 200. Favors breadth over per-trade purity. |
| 2 | **Edge = Quantity of Trades × Quality of Setups** | Quantity is a *factor* of edge, not a by-product. Raises the §2.4 floor well above 5/day/strategy and makes D2 (universe) the highest-leverage open item. |
| 3 | **You: Risk Manager (+ Trader if Require) · AI Agents: Team Process to Filter Negatives and Keep Positives** | Two consequences: (a) the human owns limits and can take over execution, so "fully autonomous" needs an override switch, and (b) the agent shape is a **sequential filter team** — each agent removes candidates — not one monolithic scanner. That is also what the 30% "multi-agent orchestration" language asks for. |

### 0.2 Operational calendar and session windows (deck "3 KEY TAKEAWAYS" — A.I.M)

US DST ended 1 Nov 2026, so **every contest day is EST and the SGT offset is a fixed +13h** — no
transition inside the window. Hard-code the `America/New_York` / `Asia/Singapore` zone names anyway:
a QCA Forward cron **requires** an explicit IANA `trigger_policy.timezone` and has no documented
default (`NOTES.md` — Forward-mode audit), and every doc example uses `Asia/Shanghai`, which is the
value most likely to be pasted by accident.

| Window | ET | SGT | Use for PAM |
|---|---|---|---|
| Pre-market | 04:00–09:30 | **17:00–22:30** | **No entries.** Wide spreads, stranded limit orders |
| Regular hours | 09:30–16:00 | **22:30–05:00 (+1d)** | **The only trading window** |
| After-hours | 16:00–20:00 | 05:00–09:00 | **No entries.** Flatten and log only |

SGT = ET **+13** on every row above (EST all season, §0.2 preamble). These values were one hour early
until 2026-11-18 — the pre-13 conversion is documented and re-derivable in §0.5 "Correction". Any SGT
time in this repo that is not traceable to one of these three windows is suspect; check the offset, not
the note.

Build consequence: `ATR20(M15)`, `AVGV20(M15)`, the spread test and the `>= 4 * ATR20` expansion gate
are all **polluted by extended-hours bars**. Indicators must be computed on a session-filtered bar
series, not on a raw 24h M15 feed. `(infer)` from the deck's "Isolate Sessions" warning.

**AUTHORITATIVE SESSION CALENDAR — the organiser's own calendar, in SGT, supplied 2026-11-20.** Evidence
image committed as contest evidence: `_temp/organiser_calendar_sgt_2026-11-20.png`; the table is its
transcription. Where any other calendar row in this file disagrees with this one, **this table governs** —
including our ET-derived windows below, which it matches at the +13 offset.

| Date (SGT) | Pre-Market | Regular | After-Hours | Status |
|---|---|---|---|---|
| Mon 16 Nov — Day 0 | 17:00–22:30 | 22:30–05:00 (+1d) | 05:00–09:00 (+1d) | **setup day** |
| Tue 17 – Fri 20 Nov (4 full days) | 17:00–22:30 | 22:30–05:00 (+1d) | 05:00–09:00 (+1d) | open |
| Sat 21 – Sun 22 Nov | — | — | — | closed (weekend) |
| Mon 23 – Wed 25 Nov (3 full days) | 17:00–22:30 | 22:30–05:00 (+1d) | 05:00–09:00 (+1d) | open |
| **Thu 26 Nov** | — | — | — | **CLOSED — Thanksgiving** |
| **Fri 27 Nov — 0.5 day, early close** | 17:00–22:30 | **22:30–02:00 (+1d)** | **ends 06:00 (+1d)** | open — **last session** |
| **Sat 28 Nov** | — | — | — | **CLOSED** |
| Mon 30 Nov | — | — | — | **submission deadline 23:59 SGT** |

Two consequences, both new as of 2026-11-20. (a) **QUOTA DAY: the 200-executed-order "per day" is the
pre-market-to-after-hours window of one US trading date — 17:00 SGT → 09:00 SGT(+1d) = 04:00–20:00 ET — so
it RESETS at 17:00 SGT.** That replaces the conservative rolling-24h lookback (§0.4, `quota_basis`).
(b) 27 Nov Regular **22:30–02:00 SGT** confirms the half-day close at **13:00 ET**, after-hours ends
**06:00 SGT(+1d)**, and 28 Nov CLOSED confirms **27 Nov is the final session**. The calendar does **not**
say which close prices the final result, whether the Friday 22:00 ET weekly mark scores, how partial fills
and amendments count, or what settles after the close — those stay open
(`_temp/organiser_questions.md` Q7, Q8, Q10, Q11).

| Date | Status | Flatten deadline |
|---|---|---|
| Wed 18 Nov | live session, opens **22:30** SGT tonight | 04:45 SGT 19 Nov (15:45 ET) |
| Thu 19 – Fri 20 Nov | full sessions | 04:45 SGT next day (15:45 ET) |
| Sat 21 – Sun 22 | closed | — |
| Mon 23 – Tue 24 Nov | full sessions | 04:45 SGT next day (15:45 ET) |
| **Wed 25 Nov** | full session, but **entries stop early** at 13:00 ET = **02:00 SGT 26 Nov** | **02:45 SGT 26 Nov (13:45 ET)** — flattened *before* the 14:00 ET Beige Book, not at 15:45 (§0.3 rule 2) |
| **Thu 26 Nov** | **CLOSED — Thanksgiving. Skip.** | — |
| **Fri 27 Nov** | **HALF DAY, 09:30–13:00 ET** | **01:45 SGT Sat 28 Nov (12:45 ET)** |
| Sat 28 Nov | development window closes | all flat |
| Mon 30 Nov 23:59 SGT | submission deadline | — |

**Flatten deadline PICKED 2026-11-18: 15:45 ET = 04:45 SGT**, not the 16:00 ET close itself. Reason:
after-hours accepts **limit orders only** (§0.4), so a marketable exit at 15:59 ET becomes a stranded
resting order once the book closes — and with no Reset Card (§0.2) a leg that survives into a closed day
is unrecoverable. 15 min of buffer buys executability for nothing: the last 15 min of a large-cap session
is the lowest-signal part of the day for PAM entries. Re-picking this is a one-line change to the flatten
Schedule's cron (§0.5 footnote had called it an undecided judgment call; it is decided now).

**Contest length: 8.5 trading days** (contest rules; detail: sessions 17 (pipeline test only), 18, 19, 20, 23, 24, 25 and 27 Nov, the last a half day). This corrects the "~10
trading days" and "~9 sessions" figures used earlier in this file and in `PENDING.md`. **No Reset
Cards**: a halted or liquidated account cannot be restarted, so the portfolio kill switch must halt,
never flatten-into-a-gap.

**Wed 25 Nov is traded, not skipped (decided 2026-11-18)** — it is an early-flatten day. Dropping it
would leave 5.35 effective sessions instead of 6.35, so the D4 sample floor would demand ~28 trades/day
instead of ~23 against a slot ceiling (§2.4) that is still unmeasured. Its hazards are handled by
§0.3 rules 2 and 3, and the risk controls are *demonstrated* rather than a null row in the log.

Revised sample math: 3 strategies × 50 samples = 150 trades ÷ 7 full-or-half sessions (the planning count; the contest is 8.5 trading days, which would give ~18/day) = **~21 trades/day**, not
~17. D2 is since been pinned (§1), which moved the bottleneck from signal supply to **holding period and
concurrency** — read §2.4, not the older "universe is unpinned" framing here.

Deck line "A" also recommends shipping a **simple baseline fast** (it names ORB at 22:30 SGT,
momentum, or mean reversion — 22:30 is the corrected regular-hours open, so the deck itself confirms the
+13 offset) and letting the agent optimize — i.e. over-engineering PAM before any book is trading is the
explicitly penalized failure mode. Options in §2.6.

**Cron shape trap — the session straddles midnight SGT, so a `mon-fri` mask deletes ~5h of every
session.** SGT = ET+13 means one US session occupies **two SGT calendar days**, and the half that is
after midnight lands on the *following* weekday. Worked out against the ET calendar:

| SGT block | Equals (ET) | Valid SGT days | Cron |
|---|---|---|---|
| 22:30–23:59 | 09:30–10:59 same day | Mon–Fri | `30,45 22 * * 1-5` · `*/15 23 * * 1-5` |
| 00:00–04:45 | 11:00–15:45 **previous** day | **Tue–Sat** | `*/15 0-4 * * 2-6` |
| flatten 04:45 | 15:45 previous day | Tue–Sat | `45 4 * * 2-6` |
| EOD report 05:30 | 16:30 previous day | Tue–Sat | `30 5 * * 2-6` |
| pre-open health 22:15 | 09:15 same day | Mon–Fri | `15 22 * * 1-5` |

`0-4 * * 1-5` — the value anyone would write by reflex — fires on SGT **Mon** 00:00–04:45, which is ET
**Sunday** (closed, and every bar stale), and *skips* SGT **Sat** 00:00–04:45, which is ET **Friday**
(the most volatile half of the week). Both directions of the error are silent.

Consequence for the calendar exceptions too: **cron cannot express "skip 26 Nov"**, because the closed
ET date is not the SGT date for the post-midnight block. The gate must therefore derive the **ET session
date from the bar timestamp** and match it against a committed `closed_dates` list, never trust which SGT
day the cron fired on. Same rule makes the 27 Nov half day work: the flatten deadline becomes 12:45 ET =
**01:45 SGT Sat** instead of 04:45, and entries stop with it — again via the event file, not a second cron.

### 0.3 Scheduled hazards inside our 8.5 trading days (deck "NOV'S MUST-KNOW FINANCIAL EVENTS")

Slide times are **ET** — confirmed by 11/27 "13:00 close early" matching the 09:30–13:00 ET half day.
SGT = ET + 13 throughout (§0.2).

| When (ET) | When (SGT) | Event | Hazard for us |
|---|---|---|---|
| Wed 18 Nov 14:00 | **Thu 19 Nov 03:00** | Fed October FOMC minutes | **Mid-session tonight** — ~4.5h after the 22:30 SGT open, inside the trading window |
| Thu 19 Nov 10:00 | 23:00 | US Leading Index | Minor (calendar star 2) |
| Wed 18 Nov 16:00 | 05:00 Thu | US Foreign Buying of T-bonds | After-hours, no entries anyway (star 1) |
| Wed 25 Nov 08:30 | 21:30 | **PCE (Oct)** | Lands **1h before the open** → gap into the first M15 bars, exactly where UR1/DR1 forms |
| Wed 25 Nov 14:00 | **Thu 26 Nov 03:00** | **Fed Beige Book** | 1h45m before the 15:45 ET flatten deadline (§0.2), followed by a **full closed day** — the single worst hold of the contest. **Neutralised 2026-11-18: 25 Nov flattens at 13:45 ET, so nothing is open across this print (§0.3 rule 2)** |
| Thu 26 Nov | — | Thanksgiving, closed | No session |
| Fri 27 Nov 13:00 | Sat 28 Nov 02:00 | Early close | Confirms the §0.2 half-day flatten deadline |
| Week of 16 Nov | — | AI-lab IPO (date unconfirmed) | **Moot since D2** (§1): S&P 500 membership requires seasoned earnings and float, so a fresh listing cannot be in the universe. Kept only in case the universe widens |

Times marked **03:00** were written as 02:00 until 2026-11-18 — a +12 conversion instead of +13 (§0.5).
The two 02:00 entries that are *correct* are T-bonds 16:00 ET Wed→Thu and the 27 Nov early close, because
13:00 ET + 13h = 02:00 SGT next day.

Derived rules, to be implemented in the stage-5 risk gate `(infer)`:

1. **Macro blackout** — no new entries within ±15 min of a star ≥ 3 print; widen or flatten existing
   positions through it rather than adding. Tonight: **no entries 02:45–03:15 SGT** (14:00 ET minutes).
2. **Pre-holiday gate — 25 Nov is an EARLY-FLATTEN day (decided by Florence 2026-11-18).** The first
   shape of this rule — "no entries after 14:00 ET, flat by the normal 15:45 ET" — was self-defeating:
   the Beige Book prints **at** 14:00 ET, so it stopped new entries 15 min before the event while holding
   the book *through* it and for 1h45m after, into a full closed day with no Reset Card. Corrected, using
   the same mechanism as the 27 Nov half day: **no entries after 13:00 ET = 02:00 SGT 26 Nov, flat by
   13:45 ET = 02:45 SGT 26 Nov.** Cost is the last 2h of a session in which UR1/DR1 and FS-continuation
   setups are rarest; benefit is that no position is open across the only pre-holiday print of the
   contest. **The day is traded, not skipped** — see the arithmetic in §0.2 and §2.4.
3. **Open-gap gate** — on 25 Nov, skip the first 2 M15 bars after the 09:30 ET open if PCE prints in
   pre-market, since the opening flush is the exact signal our UR1/DR1 rules read.
4. **Per-ticker earnings blackout** — not on the slide (its earnings are all 1–17 Nov, already past).
   **D2 is now pinned to 503 names, so this is an open build item, not a pending decision:** pull earnings
   dates for `cloud/universe/sp500_moomoo.csv` and put them in the blackout table. An S&P 500 print inside
   a 6.5h session on an otherwise liquid name is the one gap that can invalidate R1–R3 sizing mid-hold.

Implementation shape: the blackout feed is a **committed CSV** (`ts_et · ticker_or_macro · star ·
kind`), converted to SGT at read time with +13, and mounted into every Schedule via `POST /forward/files`.
It is hard-coded because the MCP cannot supply it (measured below), and because a QCA cron needs an
explicit `Asia/Singapore` `trigger_policy.timezone` anyway — the table and the cron must agree.

Tool finding, measured just now: `quote_economic_calendar_search` works but is **keyword-scoped and
forward-only** (keyword "US" returned 2 rows, star 1–2, no date-range parameter), and
`quote_economic_calendar_hot` returned `ret_code 0` with an **empty list**. So a blackout feed needs
either a per-ticker keyword sweep or a hard-coded event table maintained by the review agent — the
"MCP gives us the calendar" assumption does not hold as written.

### 0.4 Contest rules: tradable asset classes and hard guardrails (rules deck, screenshotted 2026-11-18)

Two slides, "RISK × RETURN — THE U.S. ASSET-CLASS SPECTRUM" and "RISK CONTROLS — Competition rules &
operational guardrails". These are the organizer's rules, not our `STRATEGY.md` risk limits: where the
two disagree the **tighter** one governs.

| Asset class | In contest | Why it matters here |
|---|---|---|
| Broad ETFs | ✓ | Lowest volatility band; the §12.1 strict criteria apply unchanged |
| Stocks | ✓ | **The entire book.** D2 pinned 2026-11-18 to **S&P 500 constituents**, so every setup is a UR1/DR1/FS on a large-cap |
| Broad ETFs | ✓ but **unused** | Excluded by our own choice when D2 became "S&P 500 stocks". Not a contest restriction — the option stays open if §2.4's sample floor proves unreachable |
| Leveraged ETFs | ✓ but **unused** | Same. Retires the "own risk tier" question for v1 |
| Options | ✓ but **CLOSED 2026-11-18** | Florence: **no option trades this contest.** Settles the three open option questions at once: no share-based-sizing gap, the §0.5 expiry-day close rule stays permanently dormant, and the unresolved "do options count toward the 40% cap" question is moot |
| Crypto / Futures | ✗ | Excluded. Also retires `PAM 2`'s crypto/futures decks and `PAM Crypto Risk Management.xlsx` for this contest |

| Rule | Stated value | What it binds in this plan |
|---|---|---|
| **Position concentration** | Supplied terms recorded in NOTES.md conflict between 40% of initial assets and current NAV; price-drift carve-out remains | Check `min($35,000, 40% × $100,000, 40% × current NAV)` at entry, aggregated by ticker including pending exposure, until the organiser clarifies. Passive appreciation alone does not force liquidation. Three tickers is arithmetic, not an unconditional holding requirement. |
| **Eligible universe** | Price ≥ USD 1.00 **and** company market cap ≥ USD 500M; at most 100 positions | Fresh market snapshots must confirm price, USD `total_market_val`, tradable equity status and our narrower S&P-stock allowlist. Include pending openings in position/exposure limits; no ETFs or options in this project. |
| **Financing** | 4.8% long / 6.0% short annualised | Actual fee, interest and corporate-action attribution requires broker evidence; never call a NAV residual verified costs. Original contest capital is $100,000, distinct from `static_nav_basis`. |
| **Margin & liquidation** | Long 50% initial / **40% maintenance**; short 60% initial / 50% maintenance, per newly supplied terms | Supersedes the earlier 25% inference. Check fresh broker cash/NAV/exposure and exact-order capacity; margin headroom is an estimate because the paper API does not expose direct remaining liquidity. Retain the internal gross-NAV ceiling and $5,000 cash buffer. |
| **Execution ceiling** | Max **200 unique executed orders/day** | Partial fills of one order ID count once; unfilled cancellations/amendments do not. **QUOTA DAY = 17:00 SGT → 09:00 SGT(+1d) (= 04:00–20:00 ET): the count RESETS at 17:00 SGT**, per the organiser's calendar supplied 2026-11-20 (§0.2, `_temp/organiser_calendar_sgt_2026-11-20.png`) as read by Florence — this replaces the conservative rolling 24h we counted under while the boundary was unclear. Reserve pending orders, an exit per open position and three potential IDs per new trade; reservations are not executions. Cancel-confirm-reread before residual closes. |
| **Risk-adjusted return (Sharpe)** | Computed on **daily EOD portfolio returns** = closing Net Liquidation Value ÷ previous day's closing NLV − 1, **17–27 Nov**. 27 Nov closes **02:00 SGT (28 Nov)** (half day, 13:00 ET): every position must be flat by then or open P&L does not count toward the final return. Returns are NLV-based, so financing, fees and unrealised P&L all enter the series. | Our daily flatten deadline (15:45 ET; 27 Nov 12:45 ET) already satisfies the close-all rule. Sharpe is scored on a ~7-point daily series, so one bad day dominates: the daily drawdown limits matter more than average edge. |

`skills/pam-risk/SKILL.md` defines fresh raw evidence for `scripts/compliance.py`; sizing alone is not
approval. Gate and executor independently run the checker; missing/stale inputs refuse entries.
The one-minute monitor also owns date-specific early flatten and liquidity alerts. Controls remain
agent-invoked, not a broker-side interceptor; cross-session execution races and raw-tool bypass are
not eliminated. No reset, revival, fund restoration or exploitation is permitted.

Not yet in the rules as quoted: a per-strategy sample floor, a drawdown halt, and any leverage cap
below margin — those stay our own pre-commitments (§2.2, §2.3, D4).

### 0.5 AI-agent design guardrails (rules deck "TECHNICAL & RISK GUARDRAILS — AI agent design: preserve capital first", screenshotted 2026-11-18)

The fourth rules slide. Organizer-authored, so it carries the same weight as §0.4: where it and
`STRATEGY.md` disagree, the **tighter** rule governs. Note the header is a *design instruction*, not a
limit table — "preserve capital first" is the organizer stating what they expect the agent's priority
order to be, which is the risk-design 30% bucket described in one line.

| Guardrail | Stated on the slide | What it binds in this plan |
|---|---|---|
| **Pre-trade filters** | exclude securities below USD 1.00 or market cap below USD 500M; "target 35–38% sizing under the 40% ceiling" | The two screens restate §0.4 — no change, and our own `close > 5` floor stays (stricter). **New:** 35–38% is the organizer's own buffer *under* the cap, which settles the §0.4 open question: "≥ 3 tickers" is a consequence of the 40% cap, not a separate obligation. Our §2.1 per-position cap `min($10k, 5% NAV)` sits ~7× inside 35%, so ours governs and the 35–38% band is only the ceiling we must never approach. **UPDATED 2026-11-18:** that cap is retired — the $100-risk invariant now governs and the notional falls out of it, so R1 **adopts the organizer's 35% band directly** as the per-position cap ($35,000). R2's `ATR20(M15)/close = 0.29%` is the arithmetic boundary — $100 / $35,000 — where that cap starts clipping a bullet's risk below $100; it is a **sizing clamp, not an entry floor** (§2.1 R2, revised 2026-11-18). |
| **Order discipline** | keep execution within 200 orders/day; use limit orders in **Pre-Market 5:00 PM–10:30 PM** and **After-Hours 5:00 AM–9:00 AM (SGT)** | The ceiling and the limit-order rule are already in §0.4. The **windows contradicted §0.2** and were the evidence that fixed it — see the correction below, now applied repo-wide. **UPDATED 2026-11-20:** the organiser calendar (§0.2) now also fixes *which* day the ceiling counts — the quota day **resets at 17:00 SGT = 04:00 ET**, and on the 27 Nov half day after-hours ends **06:00 SGT(+1d)** |
| **Expiration automation** | close ETF / stock option positions **before expiry-day market close** to avoid unintended share delivery and margin shortfalls | **Genuinely new, and phrased as a rule rather than advice.** Dormant while options stay out of v1 scope (§0.4), so it costs nothing today. If options ever enter scope, the agent needs an expiry-date check plus a forced close, because assignment produces *both* failure modes the contest punishes: an unplanned share position that can cross the static $40k cap, and a margin shortfall that can force liquidation — which §0.2 says is unrecoverable because no Reset Card exists. |
| **No reset card** | Reset Cards are not permitted; use maximum **daily drawdown limits**, **position-level stop-losses** and **minimum liquidity buffers** | Confirms §0.2. **New:** the slide names the three mitigations the organizer expects to see, and they map 1:1 onto our open items — daily drawdown limit → D7 / §2.2, position-level stop → the `ATR20(M15)` stop and §10's 2% single-trade ceiling, liquidity buffer → §2.1's `Σ open notional` cap plus retained cash. This is the judges' "robust risk controls" criterion written down as a checklist, so it raises D7 from optional to required and gives the deck its risk slide for free. |

**Correction this slide forced — §0.2's SGT column was one hour early. APPLIED 2026-11-18 across
`CONTEST_PLAN.md` §0/§0.2/§0.3/§2.5, `PENDING.md` and `NOTES.md`.** The slide's windows convert
cleanly at the ET+13 offset §0.2 itself declares: Pre-Market 04:00–09:30 ET = **17:00–22:30** SGT and
After-Hours 16:00–20:00 ET = **05:00–09:00** SGT. The after-hours row already matched; the pre-market row
proved the **open is 22:30 SGT, not 21:30**, and therefore the regular session is **22:30–05:00 (+1d)
SGT**, not 21:30–04:00. Every ET time at or after 12:00 had been converted with +12 instead of +13.
Fixed: the §0.2 window table, "opens 22:30 SGT tonight", the flatten deadline (→ **04:45 SGT**, see the
pick below), FOMC minutes 14:00 ET → **03:00** SGT Thu 19, Beige Book 14:00 ET → **03:00** SGT Thu 26, and
the §0.3 rule-2 "no entries after 14:00 ET" → **03:00**. Correct all along: PCE 08:30 → 21:30, Leading
Index 10:00 → 23:00, T-bonds 16:00 → 05:00, and the 27 Nov half-day close 13:00 ET → 02:00 SGT Sat 28.
Consequence had it stayed unfixed: the flatten timer fires an hour early *and* the entry gate opens an
hour early, so we would take entries into a still-closed market and forfeit an hour of real session.

The judgment call that hung off that correction — flatten **at** the 16:00 ET close or **before** it — is
now **decided: 15:45 ET = 04:45 SGT**, and on the 27 Nov half day 12:45 ET = 01:45 SGT Sat 28. Reasoning
in §0.2. Two consequences for the build, both cheap and both previously unwritten: (a) the flatten cron is
`45 4 * * 1-5` SGT, not `0 4 * * 1-5`; (b) a 15:45 ET flatten is *inside* regular hours, so exits may be
marketable and are not subject to the slide's limit-orders-only extended-hours rule.

## 1. Locked decisions (2026-11-18)

| # | Topic | Decision |
|---|---|---|
| D1 | Execution | **Fully autonomous, capped.** Scanner → risk gate → `sim_trade_input_order` → fills logged → EOD report. No human order entry. **Refinement pending (§0.1 line 3): keep a human `+ Trader if Require` override that halts automation and accepts manual orders.** |
| D2 | Universe | **PINNED 2026-11-18 (Florence): the S&P 500 constituents, traded with the PAM setups in `STRATEGY.md`.** ETFs, leveraged ETFs and options are therefore out **by our own choice**, not by the rules (§0.4). Consequences: (a) both contest screens are auto-satisfied — S&P membership demands far more than USD 500M cap and USD 1.00 price — so `price ≥ 1.00` / `cap ≥ 500M` become a *validation* check on the list rather than a filter, and our own `close > 5` floor almost never binds either; (b) the universe is large-cap and highly liquid, which is the regime the §2 filters were calibrated for, and it retires the "exclude new IPO listings?" question (§0.3) since S&P membership requires seasoned earnings. **List sourcing, measured 2026-11-18:** moomoo exposes **no S&P 500 member plate** — `quote_plate_list US/ALL` has only `US.LIST23560` "Top 10 S&P 500 companies by weight", and `quote_valuation_index_stock_plate_list` rejects `US.SP500`, `US.NDX` and `US.DJI` with `ret_code -7 invalid_symbol`. `quote_stock_screen`'s `simple_field_query {simple_field:3 = INDEX_ID}` is the only index route and its ID is undocumented. So: **list is now sourced and committed** — `cloud/universe/sp500_moomoo.csv`, 503 rows, fetched 2026-11-18 from the `datasets/s-and-p-500-companies` snapshot (refresh: `curl -sSL https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv`; unmodified original kept beside it as `sp500_raw.csv`), columns `moomoo_symbol · ticker · name · gics_sector · gics_sub_industry · date_added · cik`. **Symbol-format gotcha, measured:** moomoo keeps the **dot** for class shares — `US.BRK.B` and `US.BF.B` resolve, `US.BRKB` returns `ret_code -7 invalid_symbol` — so the moomoo symbol is literally `"US." + Yahoo ticker`, no normalization. Spot-checked resolving: `US.MMM`, `US.BRK.B`, `US.BF.B`, `US.AAPL`, `US.NVDA`. Still owed: proof that 500 names yield §2.4's ~23 strict setups/day, plus a first-run pass that drops and logs any symbol the API cannot resolve (delisting/rename drift). **AND a tradability pass, which is a separate failure mode from resolution:** `quote_stock_basicinfo` resolves `US.WY`/`US.O`/`US.PLD` happily (all three mis-tagged `stock_type: "ETF"`, `contract_size: 0`) yet `sim_trade_input_order` rejects all three with `ret_code -5`, while `US.AAPL`, `US.NVDA`, `US.KHC` **and `US.SPY`** are all accepted — so the reject is REIT-specific, not "ETFs are blocked", and it is *not* predictable from any readable field. 28 of 503 constituents are REITs (GICS sub-industry contains "REIT": ARE AMT BXP CPT CCI DLR EQIX ESS EXR FRT DOC HST INVH IRM KIM MAA PLD PSA O REG SBAC SPG UDR VTR VICI VMRK WELL WY). The generic `-5` is also indistinguishable from a malformed order, so the risk gate must treat it as "blacklist this symbol, log, continue" rather than as an exception, and the cheap pre-flight route to try first is `quote_modify_user_security` ADD of 200 symbols into a scratch group followed by `quote_user_security` read-back — if the backend silently drops the untradeable ones, the universe can be validated in 3 calls instead of 1,006 test orders. |
| D3 | Scan strictness | **Trade the strict §12.1 deck criteria; run the loose script criteria as a shadow book.** Compare signal count, win rate, expectancy between books in the EOD report. ~~**Revisit: §0.1 line 2 may justify trading both books under one shared risk budget.**~~ **Re-confirmed by the §2.6 closure (2026-11-18): "take all signals" means all signals the strategy *defines*, so the loose book stays shadow and does not compete for slots.** **AMENDED 2026-11-20 (Florence, N113): "let the loose book trade, compare against strict, adopt or ignore strict accordingly" — the shadow-only half is suspended, not deleted. `books_allowed` in `pam_params.csv` is the knob (`strict` alone restores this row verbatim, no revert) and `scripts/book_compare.py` is the comparison §12.1 asked for.** |
| D4 | Per-strategy kill switch | **Profit Factor < 1.0 at n ≥ 50 samples** → that strategy is retired for the contest. **Restated 2026-11-18 as evidence-driven, not plan-driven** (§2.6): no family is pre-retired to make the sample arithmetic fit, and a family that never reaches n ≥ 50 in 8.5 trading days is reported **inconclusive** — which the deck must not present as a pass. |
| D5 | Timeframes | H1 for LP levels, M15 for entry/stop/target/flow (unchanged). **Rationale added 2026-11-21 (§2.7): chosen for the course specification and for sample count inside the ~8.5-day window, NOT for profit factor; a 6-pair backtest found no positive expectancy in any pair, and M15/H1 is within noise of the best.** |
| D6 | Bullet budget | **UNITS RESOLVED 2026-11-18: reading A — $100 is *risk* per bullet, not notional (§2.1).** ≤100 bullets/day, $10k/day = 100 × $100 of risk. Reframed by §0.4: the ≤100 is the contest's 200-executed-order ceiling (1 round trip ≥ 2 fills), so plan ≤ **90** bullets/day as planning headroom. Counting basis (§0.4, audited 2026-11-20 under N111): the
ceiling is **200 executed orders/day** — unique filled order IDs; a partial fill of one ID counts once and
cancellations, amendments and partial-fill *events* add nothing, so neither partial fills nor "modify churn"
consumes the allowance. **Fractional shares turned out to be unavailable (§2.1 R4, measured 2026-11-18)**, so the invariant becomes `risk = floor(SIZE) × |ENTRY − STOP| ≤ $100` — at most $100, usually within a few percent of it, and the *realized* figure is what gets logged and fed into the R-statistics. Notional is also not free: $100 risk at M15 stop distances buys $10k–$27k per bullet (measured, §2.1), so concurrency needs its own cap — §2.1 R3. |
| D7 | Daily + portfolio kill switches | **CHOSEN 2026-11-19:** 2% loss from session-opening broker NAV → flatten/halt until the next valid session; 5% from observed broker-NAV peak → flatten/halt with no automatic reset. Persistent enforcement: `scripts/risk_state.py` and `scripts/compliance.py`. |
| D8 | QCA mode | **Forward Mode only — never Managed Mode.** Every QCA resource is created under `/api/v1/forward/*`; nothing under `/api/v1/cloud/*`. Forward is the scheduled-delivery layer (cron Schedules, IM `sinks`, SAT auth, per-identity isolation) and matches how PAM actually runs — unattended, timed, one owner. **Verified viable 2026-11-18:** probe session `<QCA_SESSION_ID>` ran on a Forward Template and got `ret_code 0` live data from the moomoo MCP, with CAS lazily refreshing the Forward vault's expired OAuth credential at session start — so no Managed resource is a dependency and no browser re-auth is needed (`NOTES.md` — D8 test block). Two honest caveats. (a) *Cost:* Templates and Skills must still be created in Forward scope, since `GET /forward/vaults` does not show the Managed vault — though Environments **are** shared, so `<QCA_ENVIRONMENT_ID>` is reused as-is. (b) *Wording:* Forward compiles each Template into a real Managed agent behind the scenes (`<QCA_AGENT_ID>`), so "never the manage agent" means *never call the Managed API*, not that no Managed agent exists. |
| D9 | Signal selection | **CLOSED 2026-11-18 (Florence): "no choice — just take all trade signals that we can without breaking the contest rules."** No curation by strategy family, no quota: every §12.1 setup from UR1/DR1, FS-reversal and FS-continuation is taken, limited only by the contest's own hard rules (§0.4) and by capacity, which **displaces rather than vetoes** (§2.4). The only permitted rejects are *strategy* rejects and *infrastructure* rejects (`no_capacity`, `degraded_bullet`), kept in separate log columns. This promotes §2.4's standing rule to a numbered decision and closes the §2.6 volume fork; consequences 1–4 there are binding, including that option 4's baseline book is now the only remaining throughput lever. **ENTRY ORDER TYPE AMENDED 2026-11-20 (Florence, N125): the entry leg is a MARKET order, reversible by one row — `entry_order_type` in `pam_params.csv` (`limit` restores the pre-change resting limit byte-for-byte). Selection is unchanged; only how a selected signal is sent changed.** |
| D10 | Backtest-derived filter (101 high-ATR% names + entries through 11:00 ET) | **CONSIDERED AND DROPPED 2026-11-21 (Florence: "option 3, drop the filter"). Briefly on origin by accident, reverted (see NOTES N138).** `evaluation/backtest_2026-11-21/` found no proven edge in either book (strict PF 0.81, loose PF 0.83 over 10.5 months; flipping direction no help). The filter was chosen on the loose book; on the strict-only book it did not help (subset PF 0.84 vs 0.85, subset+morning 80 test trades at PF 0.79) and the morning cutoff alone (PF 0.92 vs 0.85) would have cut entries to 09:30-11:00. Code, params and tests were removed again; the strategy and D9 stand as written. |
| D11 | Second strategy lane | **ADDED 2026-11-23 (Florence): CAT, a catalyst lane run by a QCA agent team beside PAM, up to 50% of NAV, <= 5 names, keep trading all remaining sessions (24, 25, 27 Nov).** Chosen after six second-strategy candidates failed leak-free backtests (ORB PF 0.82; reversed ORB ~1.0 not robust; gap variants; short-term reversal PF 1.03 uncapped / 0.97 capped; overnight drift ~0). Not backtestable (LLM look-ahead): forward evidence only, every verdict logged approve AND reject. Thesis: unambiguous primary-source catalysts are absorbed over days; a stock whose price reaction is smaller than the surprise justifies keeps drifting. Invalidation: fail closed (no cited source/thesis/invalidation, catalyst > 24 h, ambiguous direction, tool error = no trade); retire after 20 closed approved trades if approved PF < 1.0 or approved avg R <= rejected-shadow avg R. Orders go through PAM's gate so the order audit sees an approval for each. See `CAT_LANE.md`. |

## 2. Open items

### 2.1 Sizing — RESOLVED 2026-11-18: $100 risk per bullet, floored to whole shares

Florence's ruling: **each bullet risks $100**, initially with fractional shares so the number was
exact. That settles the A/B fork below in favour of **A** ($10k/day = 100 bullets × $100 of *risk*).
**The fractional half was then disproven by test order — see R4.** `STRATEGY.md` §10's sizing formula
survives unchanged, with one floor() and one logged shortfall:

```
SIZE = floor(DOLLAR_RISK / |ENTRY − STOP|)          ← integer shares only; never round up
RISK_REALIZED = SIZE × |ENTRY − STOP|  ≤ $100       ← this is what the log and the R-stats use
```

**Share granularity was never the lever on size anyway.** Algebraically
`NOTIONAL = DOLLAR_RISK / (STOP / PRICE)`, so notional per bullet is set entirely by **how wide the
stop is as a percentage of price** — i.e. by `ATR20(M15)/close`, and by nothing about the rounding.
Measured on real M15 data (`quote_cur_kline ktype=7`, 26 bars of the 17 Nov regular
session, mean high−low as an ATR20 proxy):

| Name | Last | ATR20(M15) proxy | ATR/close | SIZE raw → **floored (R4)** | NOTIONAL per bullet | RISK_REALIZED |
|---|---|---|---|---|---|---|
| US.AAPL | $351.91 | $1.30 | **0.37%** | 76.8 → **76 sh** | **$26,745** | **$98.96** |
| US.NVDA | $155.46 | $1.44 | **0.94%** | 68.8 → **68 sh** | **$10,571** | **$98.84** |
| *hypothetical quiet name* | — | — | 0.10% (the retired §2.5 guess) | — | **$100,000 = the whole NAV** | — |

`RISK_REALIZED = $100 × SIZE_floored / SIZE_raw` and `NOTIONAL = SIZE_floored × price`. These two columns
changed on 2026-11-18 when R4 proved the **1-share minimum lot**: the raw quotient is never sent, `floor()`
is, and what the log and the R-stats consume is `RISK_REALIZED` (R5), not a flat `$100`.

The last row is the reason the §2.5 filter guess had to be replaced rather than calibrated. Derived
rules for the sizing engine. R1–R3 follow arithmetically from the $100 risk budget and R3's ceiling,
R4 is measured, R5 is what R1 + R4 force on the log, and R6–R8 are the contest rules that R3's 100%
deployment would otherwise break:

| # | Rule | Why |
|---|---|---|
| **R1** | Per-**ticker** notional cap **$35,000** (see R6), and it is a **risk-shrinking** cap: when it binds, realized risk < $100 and the row must log the actual risk, not $100 | $35k is the organizer's own 35–38% buffer under the static $40k §0.4 ceiling. Leaving the cap at the earlier `MIN($10k, 5% NAV)` guess would silently cut an AAPL-sized bullet from $100 to $37 of risk — the invariant would be broken on every tight-stop name and the R-statistics would be computed on a shifting denominator |
| **R2** | **REVISED 2026-11-18 after Florence rejected the original wording: `ATR20(M15)/close = 0.29%` is a *sizing clamp threshold*, NOT an entry filter.** Above it, the bullet risks $100. At or below it, **the entry is still taken if PAM §12.1 qualifies it**, and R1 binds instead: `SIZE = $35,000 / \|ENTRY − STOP\|`, so `RISK_REALIZED = $35,000 × ATR% < $100` and the row is flagged `degraded_bullet`. Nothing in R1–R8 may veto a qualifying setup on volatility grounds; the only §12-external vetoes allowed are the ones the broker imposes (untradeable name, R6's second entry in the same ticker, R8's cash floor, no free slot) | Original text was "**reject** the setup", which let contest math reach into the entry decision — the strategy's own criteria are the only entry filter (STRATEGY.md §12.1). The 0.29% number itself survives: it is $100 / $35,000, i.e. exactly where the risk budget stops being fully spent. **Replaces the unmeasured 0.10% guess in §2.5**, which had the same defect and was never a rule PAM uses |
| **R3** | **SIGNED OFF 2026-11-18: `Σ open notional ≤ 100% NAV`,** measured **at entry time**, giving **3–9 concurrent bullets**. Hardened by R6–R8 below: the per-ticker cap is what actually binds, not the total | Unlevered by construction at the moment of entry: NAV is the ceiling, so nothing is borrowed and the §0.4 4.8% financing charge does not apply. Chosen over `50% NAV` because 2 slots cannot reach §2.4's ~23/day once holds overlap |
| **R6** | **The $40,000 concentration cap is per TICKER, not per position: `Σ notional per ticker ≤ $35,000`.** In practice this is **one bullet per name** | This is the rule R3 does break, and Florence caught it. A single bullet is ≤ $27,000 so no *one* position ever crosses $40k — but two setups in the same name (AAPL twice = $54,000) do, and the §0.4 exemption covers only "price movements or options exercise", **not a deliberate second entry**. Aggregating by ticker with a $35k ceiling is what makes the entry gate correct; §0.2's no-Reset-Card logic still forbids auto-flattening a drift breach |
| **R7** | **≥ 3 distinct tickers whenever `Σ open > $70,000`** | The slide's "≥ 3 distinct tickers" is not advisory once R3 permits full deployment: $99,935 spread over 2 names is ~$50k each, which is over the $40k cap, so > $70,000 (= 2 × $35,000) is arithmetically impossible in fewer than 3 names. The gate should reject the *entry* that would create a 2-name book above $70k rather than let it happen |
| **R8** | **Cash floor $5,000** → effective `Σ open ≤ $94,935` | §0.5 names "minimum liquidity buffers" as one of the three mitigations the organizer requires in place of a Reset Card, and 100% NAV with $0 cash is indefensible on the risk-design 30%. It also stops the silent-leverage path: at exactly 100% invested, any drawdown puts the book on margin, which switches on the 4.8% financing charge and the maintenance-margin/liquidation risk that §0.4 says is unrecoverable |
| **R4** | **Fractional shares DO NOT WORK — `floor()` is mandatory.** Measured 2026-11-18 on `<ACCOUNT_ID>` | `qty: "0.5"` on `US.AAPL` → `ret_code -5 backend business error` (generic, no field named); `qty: "1"` with every other parameter identical → **accepted**, `order_id 3298446`. `qty: "1.0"` also accepted, so the API parses decimals fine and rejects **qty < 1 share**, i.e. a 1-share minimum lot, not a formatting problem. Two consequences: **(a)** the shortfall is `(SIZE_raw − SIZE_floored) / SIZE_raw` of the risk, so AAPL's 76.8-share bullet becomes 76 shares = **$98.96 risk (1.0% under)** — immaterial, and it is why fractional was never existential; **(b)** `SIZE < 1` is fatal, not merely imprecise: a name whose $100-risk size rounds to 0 needs `stop > $100`, which at the measured 0.3–0.9% ATR regime means a price above ~$11,000 — no S&P 500 name comes close, but the gate must still `reject if SIZE < 1` rather than send the order and eat a `-5` |
| **R5** | Log the **realized** risk and notional, never the intended ones | Follows from R1 + R4: with a floored share count and a possibly-binding $35k cap, the two differ from `$100` and `$35,000`. §4's schema now carries `risk_intended` + `risk_realized` for exactly this, and the PF/expectancy math must read the realized column |

**What the smoke test proved and what it did not.** Proven: the 1-share minimum lot (R4), that a
non-marketable limit order is accepted during `PRE_MARKET_BEGIN` when
`order_trade_time_type: 2`, that `sim_trade_cancel_order` works and leaves `status: 5` with
`cum_qty: 0`, and that the readback **normalizes symbols to bare form** — we sent `US.AAPL` and
`sim_trade_history_order_list` returns `symbol: "AAPL"`, plus `price: "300"` for the `"300.00"` we
sent, so the log join key must be normalized before matching fills to decisions. **Not proven, still
open:** GTC-vs-GTD / whether a resting order survives to the next session (`time_in_force: 0` appears
in readback but is not a settable parameter — see `PENDING.md`), and how a 3-order OCO chain behaves
when the cancel of the resting leg fails, since `sim_trade_input_order` has **no bracket parameter**
at all (only `symbol · order_type · order_side · qty · price · order_trade_time_type`).

<details><summary>Superseded: the original A/B framing</summary>

| Reading of "10k/day" | Consequence | Verdict |
|---|---|---|
| **A. $10k = daily *risk* budget** (100 bullets × $100) | Coherent. Cap is on loss, not size. | **CHOSEN 2026-11-18** |
| **B. $10k = daily *notional* deployed** | Only 0–2 trades fit per day; 100 bullets unreachable, D4's 50-sample floor never triggers. | Rejected — and the measured $10.7k–$27k bullets make it arithmetically impossible, not merely inconvenient |

</details>

### 2.2 Daily loss cutoff — chosen 2026-11-19

**2% below session-opening broker NAV → cancel pending orders, flatten residual positions and halt.**
This is an opening-NAV loss limit, not an intraday peak drawdown or consecutive-loss counter.
The first verified flat, no-pending, no-fills-today observation at/after 09:00 ET fixes the session baseline.
It cannot move after losses. The halt resets only on the next valid trading session with a fresh baseline;
missing evidence blocks entries. Broker NAV includes unrealized changes; verified fee attribution stays separate.

### 2.3 Portfolio drawdown cutoff — chosen 2026-11-19

**5% below maximum observed broker NAV → cancel pending orders, flatten and persist a portfolio halt.**
Neither a new day, NAV recovery nor a resumed schedule clears it. Explicit human review is required;
no automatic reset or QCA journal editing is permitted. The bootstrap uses the highest located broker
snapshot ($100,041.536), not an invented continuous historical high. Unobserved peaks remain unknown.
Immutable hash-named observations under `cloud/state/risk/` survive fresh QCA sandboxes. Entry approval
requires the current observation already published and re-read; missing state fails closed. Exits still
obey verified order allowance, cancel-confirm-reread and residual-only sizing.

The $100 entry budget now includes estimated fees and a one-current-spread-per-share slippage allowance:
three $0.99 executed-order slots plus the sell activity fee ($0.000166/share, capped per sell order).
`risk_realized` remains gross price-to-stop risk for historical log consistency; the separate `friction`
output carries estimated total loss and net target reward. Nonpositive reward after costs refuses entry.
These are conservative estimates, not verified charges or a guarantee against gaps beyond $100.

### 2.4 Feasibility of the 50-sample floor (D4)

Corrected for the usable sessions in §0.2 (planning count 7; the contest is 8.5 trading days): 3 strategies × 50 samples = **~21 trades/day**, and the
half day on 27 Nov carries ~35% of a session, so the real requirement across the other six is closer
to **23/day**. That was a constraint on D2 — whatever universe is pinned had to produce that many
strict-criteria setups, or the kill switch never fires and cannot be demonstrated. Five ways to
reconcile, pick one in §2.6.

**D2 pinned 2026-11-18, so the constraint moved.** A 503-name large-cap universe plausibly supplies
23 strict setups/day — 500 names × one qualifying bar pattern is not the bottleneck any more. The new
bottleneck is §2.1 **R3**: `Σ open notional ≤ 100% NAV` with $10,700–$27,000 per bullet means only
**3–9 positions can be open at once**, so 23 trades inside a 6.5h session is one completion every
~17 minutes and requires an **average hold of ≤ 4–5 M15 bars at the 4-slot end** of that range. Signal
supply is now a scan question; **holding period is the binding feasibility question**, and it is set by
the §12.1 targets/stops, not by the universe. Measure realized hold durations on the first paper
session — §2.6 is now closed as "take everything", so this measures *what we will get*, not *what we may
attempt*.

**Name the limiter precisely: it is notional, not risk.** Each bullet risks $100, so even 9 concurrent
bullets put only **$900 = 0.9% of NAV** at risk; the scarce resource is the $94,935 of *exposure*
(R3 minus R8's cash floor) that we must spend to carry that $900. Substituting §2.1's sizing identity
`NOTIONAL = $100 / (STOP/PRICE)` into the book ceiling gives the one line that governs concurrency:

    max bullets N  ⟺  average ATR20(M15)/close ≥ $100 × N / $94,935
    N = 3 → 0.32%      N = 5 → 0.53%      N = 8 → 0.84%      N = 9 → 0.95%

Consequence, and it is counter-intuitive enough to be a deck point: **a quieter tape buys fewer
slots**, because low volatility inflates notional per bullet — the opposite of the usual trader's
intuition that quiet markets are safe for more positions. R2's 0.29% clamp is what stops that from
diverging to one giant position: below it R1 caps the bullet at $35,000 and the risk simply comes in
under $100, which guarantees a ceiling of ~3 slots in the worst case. Measured
anchors: AAPL 0.37% (→ ~$27,000, 3–4 slots), NVDA 0.94% (→ ~$10,700, 9 slots). **The distribution of
`ATR20(M15)/close` across the universe is therefore the single number that decides whether §2.4 is
feasible** — it is not yet measured, and it is the same scan pass that answers D2's setup-count
question (PENDING: universe first-run).

**What this limiter governs is throughput, not permission.** Florence's rule stands unchanged: a
setup that satisfies the §12.1 entry criteria **is taken**. Capacity can only do two things to it —
**shrink** it (R1/R2 bind, `RISK_REALIZED < $100`, row flagged `degraded_bullet`) or **displace** it
(no free slot, R3's ceiling is already spent, row logged `reject: no_capacity` so an infrastructure
miss is never counted as a strategy rejection). It does not touch the drawdown side at all: per-bullet
risk is fixed by the $100 budget and the stop, and the daily/portfolio kill switches are D7 + §10,
which are independent of every number in this section. **The planning consequence of fewer slots is now
accepted rather than engineered around** — §2.6 closed 2026-11-18 with "no strategy-level curation", so
the earlier fallback ("pick the 2-strategy option") no longer exists. Throughput is
`slots × 6.5h ÷ mean hold`, so the only remaining lever on the evidence base is **hold duration**, not
which setups we allow. Measuring realized holds on the first paper session stops being a sanity check and
becomes the gate on what the deck may claim per family.

Second-order casualty of R4's whole-share lot: SIZE < 1 whenever `1 share > NOTIONAL`, i.e. any name
whose price alone exceeds the bullet budget — at NVDA-like 0.94% ATR that is roughly a $10,700 share
price, which excludes the handful of three/four-figure-priced index members (NVR-class names). R4's
`reject if SIZE < 1` already covers it; no extra gate is needed.

### 2.5 Still owed before the build starts

- Entry window for UR1/DR1: "within N bars", suggested default **N = 3** (`STRATEGY.md` §15). **Decided
  2026-11-20 (Florence, N59): N = 3**, implemented in `scripts/scan.py` as `URDR_PIVOT_WINDOW = 3`.
- **UR2/DR2 — omitted from v1 by decision 2026-11-20 (no source defines it)** (`STRATEGY.md` §15/§13.5;
  no build logic in `scripts/scan.py`, the QCA templates or the skills emits a UR2/DR2 class — the classifier
  produces only UR/DR/FS; the sole scan.py mention is the `URDR_PIVOT_WINDOW` comment recording the omission).
- Calibrate the remaining three `(infer)` M15 filters: `spread < 10% ATR`, `size < 1% of
  AVGV20(M15)`, `close > 5`. **Resolved 2026-11-18:** `ATR20(M15)/close` is no longer a guess but a
  **derived** 0.29% **clamp** (§2.1 R2) — a guard-rail on bullet size, explicitly *not* a filter in the
  §12.1 entry gate — and `close > 5` is near-inert inside the S&P 500 (D2).
  AAPL measures 0.37% and NVDA 0.94% against a 26-bar M15 mean-range proxy — R2's 0.29% is *below*
  both, so on a mega-cap universe it will rarely bind; the open measurement is its **distribution**
  across the index (§2.4), which sizes the concurrency range rather than gating any entry.
- **Market-cap / price screen: `lower` PROVEN, `upper` BROKEN — the earlier "tooling proven" note was
  only half true.** `quote_stock_screen` `simple_property_query` name **2201** = last ×1e3, name **2301** =
  market cap ×1e3 (scales re-verified 2026-11-18: AAPL `2201` = 351910 → $351.91, `2301` = 5.114e15 →
  $5.114T). US total is **9,504**; `2301 ≥ 5e11` (USD 500M) → **4,166**; `2301 ≥ 1e15` ($1T) → **15**.
  But `2301 ≤ 5e11` → **`total: 0`**, which is impossible, so **an `upper` bound alone silently empties the
  universe.** Any band screen must be written as two `lower` bounds on the reciprocal, or filtered
  client-side. Consequence for D2: the two contest screens stay *validatable* by lower bound only — good
  enough, because S&P membership implies both — but a "cap between $500M and $X" scan must not be built.
- `STRATEGY.md` §14 maps every rule to TC2000/TOS; **nothing exists for moomoo yet**. Biggest gap. Two of
  its primitives are now known to be unavailable server-side: `indicator_positional_query` (price vs MA on
  15m/1h) returns `ret_code -5 orchestration error` in every shape tried, so **the 20/50 SMA relationship
  and the continuation scan (§12.3) must be computed in our own code**, and `quote_cur_kline` takes **one
  symbol per call** (`num` ≤ 370), so a whole-universe pass is ≥ 503 calls. See §5.1 for the full table.
- **Session flags** (§0.2): pre/regular/after-hours gating, indicators computed on session-filtered
  bars only, entries restricted to regular hours. **Half-solved at the data layer 2026-11-18:** both kline
  tools default to `extended_time: 0` = **regular-hours bars only**, so the "polluted by extended hours"
  problem does not need indicator-side filtering as long as nothing passes `1`/`2` — verify once against
  `quote_market_state` before relying on it, since this is a default and not an enforced guarantee.
- **Flatten timers** (§0.2): **04:45 SGT daily** (15:45 ET), **02:45 SGT Thu 26 Nov** for the 25 Nov
  session (13:45 ET — the pre-holiday early flatten, ahead of the 14:00 ET Beige Book) and **01:45 SGT Sat
  28 Nov** for the 27 Nov half day (12:45 ET). Hard-coded as SGT crons with `trigger_policy.timezone:
  "Asia/Singapore"`, plus a committed closed-dates row for 26 Nov — never inferred from bar close, because
  no Reset Card exists. Note the 25 Nov timer fires on the **26 Nov** SGT clock while its ET session date
  is 25 Nov, which is exactly the §0.2 cron-mask trap; the gate keys on ET session date, not SGT day.

### 2.6 The volume fork created by the 8.5-trading-day calendar (deck line A + D4) — **CLOSED 2026-11-18**

**Florence, deciding it outright: "no choice. just take all trade signals that we can without breaking the
contest rules."** The fork is *dissolved*, not picked. The scan applies **no curation by strategy family
and no quota**: every setup satisfying `STRATEGY.md` §12.1 across all three families — UR1/DR1,
FS-reversal, FS-continuation — is taken, subject only to (a) the contest's own hard rules (§0.4: 200
executed orders/day, the $40k static per-ticker concentration cap, regular-hours-only entries, price ≥ $1
and mcap ≥ $500M) and (b) capacity, which **displaces and never vetoes** (§2.4).

Options 1, 2 and 5 were each rejected for the same reason: they **decline a live signal for an accounting
reason** — dropping UR1/DR1, or lowering a statistical floor so the arithmetic fits 8.5 trading days. Under this
ruling the only permitted rejects are *strategy* rejects (§12.1 fails) and *infrastructure* rejects
(`no_capacity`, `degraded_bullet`) — precisely the separation §4's log columns exist to make.

Consequences of the ruling:

1. **D4 becomes evidence-driven instead of plan-driven, which makes it stronger.** No family is pre-retired
   to protect the sample math; each runs until `PF < 1.0` at its own n ≥ 50, then retires. A family that
   never reaches 50 samples in 8.5 trading days is reported as **inconclusive** — an honest deck line, but *not*
   a pass, and the deck must not present it as one.
2. **D3 is unchanged: the loose criteria stay a shadow book.** "All trade signals" means all signals the
   strategy *defines*; the loose script is a weaker definition rather than an additional one, so it keeps
   running in parallel for the EOD strict-vs-loose comparison instead of competing for slots. Re-open only
   if slot starvation makes `no_capacity` rejects the dominant row in the log.
3. **Feasibility collapses to two unmeasured numbers** (§2.4): the `ATR20(M15)/close` distribution, which
   sets slots, and realized **hold duration**, which sets completions per slot. `completions/day ≈ slots ×
   6.5h ÷ mean hold`. Neither can be substituted by strategy selection any more, so both move to the top of
   the universe first-run pass.
4. **Option 4's trivial baseline is now the only remaining way to add signal**, because it adds setups
   rather than removing filters — and deck line A recommends shipping it fast independently of this fork.
   It stays open as a build-order question, not a permission question: baseline fills are a *separate* book
   in the log and never displace a §12.1 setup for a slot.

The five options are retained below, struck through where this ruling settles them.

1. ~~**Two strategies, n ≥ 50 each**~~ — **rejected by the ruling**: drops UR1/DR1 signals for accounting.
2. ~~**Three strategies, floor lowered to n ≥ 30**~~ — **superseded**: the floor is not lowered, it is
   reported per family with `inconclusive` as a legitimate outcome.
3. **Three strategies at n ≥ 50, trade both books** — **not what was decided 2026-11-18** (see 2 above); the
   traded book stayed the clean §12.1 definition and loose ran as shadow. **Amended 2026-11-20 (Florence,
   N113): the loose book trades too, so this is now the live configuration — `books_allowed` in
   `pam_params.csv` says which books may enter and `scripts/book_compare.py` is the per-book comparison
   that decides whether strict gets adopted or ignored.**
4. **PAM + a trivial baseline book** — **still open**, and now the only throughput lever left. See 4 above.
5. ~~**Baseline only**~~ — **rejected**: forfeits the 30% strategy-design bucket.


### 2.7 Why M15 / H1 — sample count, not profit factor — and the numbers to expect (added 2026-11-21)

**The honest statement for the submission.** We did **not** choose M15 (signal) / H1 (LP levels) because it has a profit factor above 1. A leak-free backtest (`evaluation/backtest_2026-11-21/`) found **no positive expectancy in any timeframe pair, in either book**. We chose it for two reasons: (1) it is the combination the PAM course specifies (H1 for LP levels, M15 for entry/stop/target/flow; D5), and (2) the contest window is only 8.5 trading days (17-27 Nov), so we need a signal timeframe that produces enough closed trades to say anything at all. A slower signal timeframe would leave every strategy family far below D4's 50-sample floor. We run it in the QCA paper account as a **proof of concept** and expect to see roughly the backtested numbers below, not a profit.

**What was tested.** Signal TF / level TF pairs M15/M30, M15/H1, M15/H4, M30/H1, M30/H4, H1/H4, strict and loose book, 2026-01-20..2026-11-20 (about 10 months; the H4 level check needs 60 H4 bars of history), S&P 500 constituents, third-party SIP bars, higher-timeframe bars built only from data up to the signal bar (no look-ahead), SL/TP-only exits, $100 risk per trade, fees + 1 tick slippage per side. A first 30-day run with a look-ahead leak (strict PF 1.23) was discarded; leak-free the same window is PF 0.85.

| Signal / levels | Strict trades (10 mo) | Strict trades per day* | Strict win rate | Strict PF | Strict net |
|---|---|---|---|---|---|
| M15 / M30 | 9,687 | 45 | 47.9% | 0.80 | -$85.5k |
| **M15 / H1** | **4,132** | **19** | **48.5%** | **0.81** | **-$34.2k** |
| M15 / H4 | 948 | 4.5 | 47.8% | 0.80 | -$8.4k |
| M30 / H1 | 5,506 | 26 | 47.4% | 0.79 | -$56.6k |
| M30 / H4 | 1,194 | 5.6 | 47.8% | 0.82 | -$11.0k |
| H1 / H4 | 1,146 | 5.4 | 43.1% | 0.69 | -$20.5k |

\* uncapped backtest, 213 trading days. Reading: every pair has PF < 1; M15/H1 is within noise of the best PF (0.82), not better than it; M15-signal pairs give 4-10x the samples of the H4-level and H1-signal pairs, which is the point. Loose book: PF 0.82-0.90 on every pair, negative in every month.

**Expected metrics for the setup we run** (M15 signal, H1 + daily LP levels, strict book, 2026-01-02..11-20, 4,425 trades; loose in the file `expected.json`):

| Metric | Expected (backtest) |
|---|---|
| Profit factor | **0.81** |
| Win rate | **48.4%** |
| Reward / risk (risk = 1R): avg win / avg loss | +0.91R / -1.08R, i.e. **0.84** |
| Expectancy per trade | **-0.115 R** (about -$8 on $100 risk, fees and slippage included) |
| Sharpe, per trade (mean R / std R) | **-0.11** |
| Sharpe, daily, annualised | -6.6 (uncapped backtest at about 20 trades a day; live is capacity-limited, so this is not comparable and is not tracked) |

**What a small live sample can look like (5th to 95th percentile of an n-trade sample drawn from the backtest, strict book):**

| Closed trades | Win rate | Profit factor | Expectancy (R) |
|---|---|---|---|
| 25 | 32-64% | 0.39-1.64 | -0.45..+0.21 |
| 50 | 38-60% | 0.50-1.39 | -0.33..+0.13 |
| 100 | 40-56% | 0.57-1.14 | -0.28..+0.05 |
| 200 | 42-54% | 0.63-1.02 | -0.23..0.00 |
| 400 | 44-53% | 0.68-0.97 | -0.20..-0.03 |

So a contest PF anywhere from about 0.5 to 1.2 is consistent with the backtest at the sample sizes we can reach; a PF above 1 would not by itself mean the backtest was wrong, and a PF near 0.8 is the expectation, not a failure.

**Tracking it as trades close.** `python3 scripts/backtest_vs_live.py [--book strict|loose|all]` reads the decision log's closed trades and prints, for the live sample size, each metric's backtest value, the 5th-95th band for that many trades, the live value and INSIDE / BELOW / ABOVE (`too few (n<25)` until 25 trades). Live R is the executor's logged R; the backtest R includes fees and 1 tick of slippage per side. Caveats of the backtest: uncapped (no capacity, cash-buffer or blackout rules), today's S&P 500 list, SL assumed first when both levels are touched in one M15 bar, third-party prices rather than Moomoo's, entries need a next M15 bar the same day.

## 3. Submission → artifact map

| Score bucket | Artifact | Owner | State |
|---|---|---|---|
| Risk-adj return 25% | Fills log + per-strategy PF / expectancy / max DD, M15 | `pam-report` + `sizing.py` | not built |
| Qoder/QCA usage 30% | Forward stack — **§5 is the blueprint**: 1 Environment + 1 Vault + 2 Identities + 7 Templates behind a coordinator + 4 Skills + 6 Files + 5 Schedules + EOD report | QCA Phase 2, **Forward-only per D8 — probe proven** | spec done, creates pending |
| Strategy & risk design 30% | This file + `STRATEGY.md` §1–§13 + `pam-risk` skill + gate code | local | spec done, code none |
| Reusability & docs 15% | Deck (pptx), README, agent template, `DECISION_LOG.md` | local + Qoder | not built |

### 3.1 Frozen baseline evaluation (added 2026-11-19, zero credits, zero orders)

The risk-adjusted-return bucket needs a comparison the strategy did not judge itself, and it must
rest on data PAM never touched. Three pieces, all offline-capable and free:

- **The stamp** — `evaluation/protocol.json` fixes the judged cohort (sessions 2026-11-20 → 27),
  the git commit and the `sha256` of every script under evaluation. Anything changed afterwards
  is recorded in an `amendments` array with before/after hashes; the freeze is never silently
  rewritten, and the decision scripts (`scan.py`, `sizing.py`, `compliance.py`) are untouched.
- **The fetch** — after each close, `python3 scripts/fetch_inputs.py --how` prints read-only
  `quote_history_kline` recipes (SPY daily + M15 bars for each traded symbol); the agent runs the
  MCP call, saves the JSON, and `--ingest` normalizes it into `evaluation/inputs/*.csv` carrying a
  `fetched_at_utc` header. moomoo's kline `end` is **exclusive** and returns nothing when
  `start == end` (measured 2026-11-19), so the recipes omit `start` and pass the next day. A file
  fetched after the fact is labeled retrospective history, never pre-committed evidence. No
  baseline order is placed in account `<ACCOUNT_ID>` — the monitor would flatten it anyway.
- **The race** — `dashboard.py` renders **FROZEN-BASELINE RACE** from those CSVs with no network
  access: PAM cumulative P&L net of *modeled* friction, a $100k SPY buy-and-hold shadow anchored
  at the last close before the first trade day, and cash flat at zero.

Modeled friction is one conservative path, not a simulator empire: fills only from bars strictly
after the recorded decision timestamp, $0.99 platform fee per executed order (2 per round trip,
partial fills share one), sell-leg activity fee $0.000166/share capped at $8.30, and 5 bps
adverse slippage on both legs. Every figure is labeled **MODELED** — an assumption from the
supplied contest terms, not broker-billed evidence — and rejects and open bullets carry zero cost
so the gate's work cannot inflate the friction. First smoke numbers (2026-11-18, gross $65.36,
friction $58.52, net $6.84 against a SPY shadow of −$305.83) are retrospective and stay marked as
such; the cohort comparison begins 2026-11-20.

## 4. Decision log schema (must exist from the first trade — not backfillable)

One row per *evaluation*, including rejects, so the deck can show what failed and why:

`ts · ticker · tf · setup_class (UR1|DR1|FS-reversal|FS-continuation|FS-sideways) · book
(strict|loose) · signal_bar · entry · stop · target · RR · size · notional · risk_intended ·
risk_realized (post-`floor()`, post-$35k-cap — §2.1 R4/R5; the R-stats read this column) ·
gate_results (pass/fail per limit) · order_id · fill_price · exit_price · exit_reason
(target|stop|flush|eod) · R_realized · pf_contrib · reason_if_rejected · rule_ref`

Trade-off accepted: the log is written by the agent to the repo, so a cloud session's ephemeral
disk (`NOTES.md` — reclaimed after 24h idle) must not be its only home. Push every session.

**Join-key caveat (§2.1 smoke test):** we send `US.AAPL` and `sim_trade_history_order_list` returns
`symbol: "AAPL"`; we send `"300.00"` and it returns `"300"`. So `ticker` above is stored **normalized**
(bare, upper) and the moomoo symbol is a derived column (`"US." + ticker`, dot preserved — D2), otherwise
fills never match decisions and the whole PF/expectancy table is silently empty.

**Reject vocabulary — three classes, carried inside the columns above, no new column (N7, tail of N57;
landed as N110).** Every reject is a row, and which class it is decides whether it may touch the edge
maths, so the class travels as the token in `rule_ref` / `reason_if_rejected`:

| Class | Cite | Enters PF / win-rate / expectancy? |
|---|---|---|
| strategy | `R1`–`R8` (or `§2.1 R4`) | **yes** — this is the merit record |
| infrastructure | `no_capacity`, `order_ceiling`, `blackout`, `entry_window`, `degraded_bullet`, `displaced` | no |
| broker | `broker_untradeable`, `ret_code -5`, `backend business error` | no |

- `broker_untradeable` — the simulator answers one code, `ret_code -5`, for several causes, and for the 25
  ETF-flagged REITs (N8: `cloud/universe/untradeable_2026-11-19.csv`) it means the name is not orderable on
  this account at all. The list is consulted **before** sending, so the outcome is known rather than paid
  for; a `-5` whose sent price already equalled `sizing.legs.entry.price` is never retried blindly — the
  number was fine, so the name or the size is not — and is recorded verbatim and left alone.
- `no_capacity` — a qualifying setup that R3/R6/R8 blocked is **displaced, not vetoed** (§2.4, D9). It waits
  `capacity_hold_bars` M15 fires and is re-priced from the current bar on each one: the queue holds the
  setup, never a remembered number. Only at expiry does it get its single `no_capacity` row, so the log can
  answer "how much edge did the ceiling cost" and a full book is visibly different from an empty tape.
- `family_retired_d4` — D4's kill switch, executable since 2026-11-20: `scripts/d4_check.py` folds
  `DECISION_LOG.csv` into `cloud/state/risk/d4_status.json` **per §2.6 family** (UR1/DR1 together,
  FS-reversal, FS-continuation, plus FS-sideways as its own record because §2.6 never groups it), counting a
  sample as a row with a realized outcome (`dashboard.is_closed`) and PF as `dashboard.stats` computes it, so
  the family can never carry a PF here that the deck disagrees with. A family is `RETIRED` only at
  **n ≥ 50 AND PF < 1.0**, retired stays retired for the contest, and below 50 the record is `WATCH` +
  `inconclusive` — never a pass. `scripts/compliance.py --mode entry` refuses it with this code and writes
  `D4` in `rule_ref`; it is **entry-only** (refusing an exit would strand a retired strategy's risk overnight)
  and **fails open** on a missing or unreadable file, logging the failure rather than freezing the book. The
  refusal is *governance*, not merit: it must not enter win-rate or expectancy, and until
  `scripts/dashboard.py`'s owner gives it a token it classifies `unclassified` under N114's scope limit —
  which is exactly what that note asks for. It needs the setup name in the entry evidence
  (`candidate.setup_class`); measured 2026-11-20, none of the 20 published entry snapshots carries it, so
  today the hook reports `unattributed` and passing that key belongs to `gate_batch.py`'s owner.
- The three classes are **derived** from the tokens above by `scripts/dashboard.py` (`reject_class_of`,
  which already lists `displaced` and `no_capacity` as infrastructure and `untradeable` as broker), and
  `scripts/pam_ledger.py` keeps the same table in force for the ledger: its `NON_STRATEGY_REJECT_KINDS`
  names the kinds that may never enter the edge maths and its `reject_class_of` deliberately *delegates*
  to the dashboard instead of carrying a second classifier (N89 — one kind must not be infrastructure in
  one file and broker in another). The log carries no class column and none is added — amending the
  header would strand every row written before the change.
- **Scope limit, honestly stated (N114):** this table covers the tokens above and nothing more. Codes that
  other rules introduced — `equity_allowlist_required`, `book_not_permitted`, the withdrawn
  `strict_equity_allowlist_required`, and several shard codes — are in no token list yet, so they classify
  `unclassified` on today's log, and the fix belongs to `scripts/dashboard.py`'s owner, not here. A token
  only joins this table once a real reject can produce it; `unclassified` is the honest answer for a code
  nobody has classified, and the console already refuses to render a mix it cannot trust.
- **So the class rides in `rule_ref`, not in prose (N110/N115).** `dashboard.reject_class_of` matches
  `BROKER_TOKENS` as a substring of `rule_ref` **plus** `reason_if_rejected`, and does it *before* the
  infrastructure lists — measured 2026-11-20: **8 of 65 pushed rows** read `broker` because their evidence text
  says "the broker answer", "broker NAV" or "stale or future broker snapshot", and not one of the eight is a
  venue rejection. A role that wants a reject counted into the right bucket writes the **token** in `rule_ref`
  (`broker_untradeable`, `no_capacity`, `R4`) and keeps mechanism prose in `reason_if_rejected` as evidence;
  narrowing the bare `"broker"` token itself is `scripts/dashboard.py`'s owner's job and is filed as N115.

## 5. QCA Forward deployment blueprint (D8)

The judging criterion is **edge = quantity × quality**, read off actual trades, with no sub-criteria
(Florence 2026-11-18). So the topology is chosen by one question only: *which shape can take the most
rule-compliant setups per day without breaking R1–R5 or the 200-order ceiling?* Not by which shape uses
the most QCA features.

### 5.1 The MCP primitives, measured 2026-11-18 — these decide the topology

| Capability | Measured result | Consequence for the build |
|---|---|---|
| `quote_cur_kline` | **one `symbol` per call**, `num` 1–370 | a 503-name fetch is ≥ 503 tool calls; 370 M15 bars ≈ 14 sessions |
| `quote_history_kline` | 370 bars per call, paginates earlier via `end` date | H1 LP lookback beyond ~3 weeks = several calls **per name** |
| `extended_time: 0` (default) | regular-hours bars only | §0.2's "indicators polluted by extended hours" is fixed **at the data layer**, not in indicator code |
| `quote_stock_screen` + `simple_property_query` **lower** bound | works: US total **9,504**; cap ≥ $500M → **4,166**; cap ≥ $1T → **15** (AAPL $5.11T, MSFT, NVDA, GOOGL, META, WMT…) | server-side coarse pre-filter is real and cheap — 503 → tens of names in a few paginated calls |
| …same with **`upper`** bound only | `ret_code 0`, **`total: 0`** for cap ≤ $500M (impossible) | **do not build band screens**; only lower bounds bind. Anyone writing "cap between A and B" gets an empty universe and a zero-trade day |
| Factor scales | `2201` last ×1e3 ✓, `2301` cap ×1e3 ✓, `3103` amplitude, `3104` avgVol, `3105` avgTurnover, `3106` turnoverRate all retrievable | the liquidity screen and a bar-size proxy come back as **columns**, no per-name call needed |
| `indicator_positional_query` (price vs MA on `period_type: 4` = 15m / `5` = 1h) | **`ret_code -5 orchestration error`** in every shape tried | **no server-side 20/50 SMA test** → the continuation scan (§12.3) must compute SMA itself |
| `simple_field_query` `simple_field: 3 = INDEX_ID` | untested — the numeric index id is still undocumented | if it works, the S&P 500 universe becomes a live screen instead of a static CSV |
| Probe cost | **1.05 credits** = 2 model turns + 1 MCP call | **turns, not tool calls, are the bill**; batch aggressively, keep reasoning short |
| Universe contents | includes synthetic names (`US.SPCX` "SpaceX", `US.QUIT`, `US.WWB`) | D2's first-run resolution pass is mandatory, not hygiene |

### 5.2 The rule that follows: no indicator math inside an agent turn

PAM's Act 1 and Act 3 are arithmetic (LP clustering, ATR20, SMA20/50, 4×ATR expansion, `floor()` sizing).
Running them as LLM tool calls costs ~1 credit per two turns and cannot cover 503 names, so:

- **Scripts** (deterministic, versioned, testable) own: fetch, session filtering, indicators, LP level
  detection, candidate pre-filter, sizing, and the R1–R5 arithmetic.
- **Templates** own what is actually judgment or orchestration: **Act 2 classification** ("what did the
  formed bar touch — LP, 20/50 SMA, sideways, nothing" — `STRATEGY.md` derived discriminator), reject
  reasoning, gate adjudication when inputs are ambiguous, order placement, and the written EOD report.
- Handoff is a **file**, not a chat history: the script writes `candidates_<UTC>.csv`, the agents read it.
  This is also what makes the run reproducible for the deck.
- Measured constraint (2026-11-18 disk probe, §5.9 item 7): **the filesystem is new every fire.** So the
  handoff file is only valid *inside* one run; across runs the transport is git, and `--extend-only`-style
  state carry-over does not exist. Resolved the follow-on question the same day (§5.9 item 8): coordinator
  and child Templates **do** share the run's filesystem, so the 7-Template team can hand `candidates.csv`
  over on disk exactly as planned — the fire boundary, not the agent boundary, is what loses state.

### 5.3 Topology choice (the only open architecture question)

| # | Topology | Per-scan cost | Trades/day physics | Verdict |
|---|---|---|---|---|
| 1 | **A — local data bus, Forward judgment.** Local script fetches + computes for all 503, writes candidate CSV, pushes; Forward Schedules run the team on ~40 names | ~10–25 credits/run × 26 runs | signal supply unconstrained (local loop has no credit ceiling) | **Recommended v1.** The 25%-bucket clock cannot wait for a credit-budget decision |
| 2 | **B — Forward does everything,** including the 503-name fetch | ≥ 503 calls/run, turns dominate → plausibly 100+ credits/run | ~2,600+ credits/day, 8.5 trading days | Only if the account budget is known to be large; else a run dies mid-scan and looks like "zero setups" |
| 3 | **Hybrid — screen server-side, fetch in cloud.** `quote_stock_screen` lower bounds cut 503 → ~40 in a few calls, then per-name klines | ~80 calls/run | reachable, and 100% of the work is visibly QCA | Best *end state*; needs the `INDEX_ID` probe and one tolerance test before trusting a server-side pre-filter to encode PAM |

Consequence of 1: the QCA layer still holds every **order** and every gate decision, so the autonomous
loop is genuinely in the cloud — only the data feed is local.

### 5.4 Resource map (Forward scope, base `https://api.qoder.com/api/v1/forward/`)

| Resource | Instance | Action |
|---|---|---|
| Environment | `<QCA_ENVIRONMENT_ID>` | **reuse** — shared with Managed, already `allow_mcp_servers: true` + `allowed_hosts: ["mcp.moomoo.com"]` |
| Vault | `<QCA_VAULT_ID>` | **reuse** — holds the self-refreshing moomoo `mcp_oauth`; do **not** delete (PENDING's trap) |
| Identity | `<QCA_IDENTITY_ID>` (`__qca_admin_identity__`) | reuse for scan/gate/report; **create a second identity for the executor** so per-identity isolation is a second lock beside the Template deny |
| Template | `pam-d8-probe` `<QCA_TEMPLATE_ID>` | keep as the working skeleton; body at `cloud/forward_template_probe.json` |
| Template | `pam-d8-diskprobe` `<QCA_TEMPLATE_ID>` | throwaway, no vault, no MCP; **first Template proven to run shell commands** — reuse it as the `scan.py` testbed before building `pam-scan` |
| Template | `pam-d8-shellprobe` `<QCA_TEMPLATE_ID>` | throwaway, but the reference body for **vault env-var + Files + env vars + shell** all at once (`cloud/forward_shell_probe.json`); use it to test the PAT push |
| Template | `pam-d8-coordprobe` `<QCA_TEMPLATE_ID>` | throwaway; the only **working `multiagent` coordinator body** measured so far — copy its shape into `pam-lead` |
| Vault | `<QCA_VAULT_ID>` (`pam-d8-envvault`) | throwaway probe vault; **replace with a real one holding the GitHub PAT**, then delete this |
| File | `<QCA_FILE_ID>` (`fileprobe.csv`) | throwaway; delete once §5.7's six real CSVs are uploaded |
| MCP server | `{"type":"http","name":"moomoo-mcp","url":"https://mcp.moomoo.com/mcp"}` | declared per Template; `type` is `http` under Forward, never `url` |
| Skills | 4 zips | **created 2026-11-19** — `pam-exe-classify` `<QCA_SKILL_ID>` · `pam-lp-levels` `<QCA_SKILL_ID>` · `pam-risk` `<QCA_SKILL_ID>` · `pam-log` `<QCA_SKILL_ID>`; ids in `cloud/skills/skill_ids.json` |
| Files | 6 CSVs | **5 of 6 created 2026-11-19** (`candidates_<UTC>.csv` is produced inside a run, not mounted); ids in `cloud/files/file_ids.json` |
| Schedules | 5 crons | **created and ARMED 2026-11-19 ~02:35 SGT** — 6 objects, not 5: the tick row is three crons. `--list` is the status readout, `--pause all` the brake (`DELETE` is 405, and `status` is read-only, so pause is the only kill switch that works over HTTP). Before arming, the executor's tool surface was verified **on the live Template, not the local body**: `sim_trade_input_order`/`_modify_order`/`_cancel_order` + `account_funds` enabled, every `trading_order_*` disabled — paper only, per D1 — and `pam-gate` denied all order tools (§5.4 row 2) |
| Template | the six production roles | **created + patched 2026-11-19** — `pam-scan` `<QCA_TEMPLATE_ID>` · `pam-gate` `<QCA_TEMPLATE_ID>` · `pam-executor` `<QCA_TEMPLATE_ID>` · `pam-report` `<QCA_TEMPLATE_ID>` · `pam-health` `<QCA_TEMPLATE_ID>` · `pam-lead` `<QCA_TEMPLATE_ID>` (coordinator over the other five). Bodies generated by `cloud/templates/build_templates.py` |

### 5.5 The filter team — one Template per PAM act, `multiagent.type: "coordinator"` on the lead

Deck line 3 asks for "a team process to filter negatives and keep positives", and Forward's coordinator
(up to 20 delegable Templates + 1 Advisor) is literally that shape. Each stage may only **remove**
candidates or hand them on; none may widen a filter.

| Template | PAM stage | Allowed tools | Denied (`enabled:false` **and** `always_deny`) |
|---|---|---|---|
| `pam-lead` | coordinator: owns the run, the CSV handoff, the final "trade / no trade" | quote read, `sim_trade_position_list` | all 8 order names + `crypto_*` |
| `pam-scan` | Act 1 pre-filter + reads bars for the ~40 candidates | `quote_stock_screen`, `quote_cur_kline`, `quote_history_kline`, `quote_market_state`, `quote_stock_quote` | all order names |
| `pam-classify` | **Act 2** — what the formed bar touched ⇒ `UR1/DR1` · FS-reversal · FS-continuation · FS-sideways · no-trade; strict vs loose book | quote read (re-read chart on dispute) | all order names |
| `pam-gate` | R1–R5 arithmetic check, $40k static concentration **entry** test, session/half-day/blackout veto, D7 kill switches | `sim_trade_cash_info`, `sim_trade_position_list`, `sim_trade_history_order_list`, `sim_trade_max_buy_sell`, `sim_trade_account_list` | `input/cancel/modify`, all `trading_order_*`, all `crypto_*` |
| `pam-executor` | Act 3 orders: entry + stop + target as 3 legs, cancel-chain repair, flatten | **`sim_trade_input_order`, `sim_trade_cancel_order`, `sim_trade_modify_order`** + `sim_trade_position_list`/`cash_info` readback | `trading_order_*` (real account!), `crypto_account_create_order` |
| `pam-report` | EOD: normalize join keys, PF / expectancy / max DD per strategy and per book, the failures exhibit | `sim_trade_*` read-only | all mutation tools |
| `pam-health` | pre-open: is the MCP alive, did the token refresh, is the candidate CSV fresh, is the account flat | `quote_market_state`, `sim_trade_cash_info`, `sim_trade_position_list` | everything that mutates |

Three rules that make this safe rather than decorative:

1. **`pam-executor` is the only Template that can place an order, and it is `accid`-pinned to `<ACCOUNT_ID>`**
   in its system prompt *and* checked against `sim_trade_account_list` before the first order — 8 paper
   accounts exist and an unqualified order can fill on `5809095` and still report success.
2. **`trading_order_*` stays denied everywhere.** The moomoo token carries `trade:write` + `accid:*`
   whether we ask for it or not (`scope` is not a request field), so the real FUTUSG margin account is one
   wrong tool call away. The deny-list is the only brake, which is why the compiled surface must be read
   back from `session.updated` and asserted, never trusted from the create response (`NOTES.md` D8 test:
   `enabled:false` silently dropped for the four `trading_order_*` names).
3. **The flatten Schedule is not mediated by the team.** It fires `pam-executor` directly at 04:45 SGT
   (`45 4 * * 2-6`) with a cancel-then-flatten instruction. A kill switch that requires the classifier's
   agreement is not a kill switch.

### 5.6 Skills — 4 zips (`POST /skills`, multipart, one top-level dir named as `SKILL.md` `name`)

**Done 2026-11-19**, all four created and bound (`cloud/skills/upload_skills.py` +
`build_templates.py --patch`). Two contract details that the docs do not give:

* `POST /skills` takes the multipart field **`files`**, while `POST /files` takes **`file`** — the singular
  field returns "file is required" on one endpoint and the plural does it on the other. Neither error says
  which name it wanted.
* Binding is a field on the Template: `skills: [{"type":"custom","skill_id":"skill_…"}]`. `type` must be
  `qoder` or `custom`; `{skill_id}` alone is refused, as is `type:"skill"`. `POST /templates/{id}` is a
  **partial** update, which is what `--patch` relies on: it sent only `system`/`description`/`skills`/`files`
  and `multiagent` plus `vaults` came back intact on readback. `pam-health` deliberately carries no skill —
  it decides nothing about a trade.
* The skill ids above are the **second** set: the first upload produced working skills but a wrong
  frontmatter `name`, and `POST /skills` has no upsert, so those four objects still exist on the tenant and
  cannot be deleted over HTTP — the same asymmetry as the `pam-schema-probe` Schedules (N71).
* **`tools[].configs[].enabled: false` does not remove a tool from the model's view.** On the 2026-11-19
  health run, every disabled moomoo tool was still listed in the run's inventory; the run's refusal to call
  them was prompt behaviour, not enforcement (N38). So the order-path safety in §5.4 rests on two layers —
  the deny-list *and* rule 1 of `COMMON_RULES` — and neither alone is sufficient. What is verified is which
  tools are *enabled*: `pam-executor` holds `sim_trade_*` + `account_funds` and no `trading_order_*`,
  `pam-gate` holds no order tool at all.

Per-role bindings: scan `exe-classify`+`lp-levels`+`log` · gate `risk`+`log` · executor `risk`+`log` ·
report `log`+`risk` · lead all four.

| Skill | Contents | Why it is a skill and not just code |
|---|---|---|
| `pam-lp-levels` | how a liquidity pool is identified on H1, what "near/at an LP" means, the §12.1 strict-vs-loose wording | the agent must *explain* a rejection in the log using the course's own vocabulary |
| `pam-exe-classify` | EXE bar criteria, the derived Act 2 discriminator, the tie-break for an LP sitting on the 20/50 SMA | this is the one genuinely non-arithmetic decision in PAM |
| `pam-risk` | **R1–R8** (as committed), the R2 **$35,000 realized-cost clamp** rather than a 2%-of-NAV risk budget, §7 stops, the §0.3 blackouts and `event_blackout.csv`, the clock from `closed_dates.csv`, the ±$2 rounding table, the 200-orders/day ceiling and the ≤90/day target | the judges' 30% design bucket, shipped as an executable rulebook the gate cites by row. **D7's kill switches are named here as unconfigured and therefore not a reason to act** — the skill states a control it does not have rather than implying one |
| `pam-log` | §4 schema, the symbol/price **normalization** rule, `risk_realized` vs `risk_intended`, "rejects get rows too" | un-backfillable, written by four different Templates, so the schema must be one artifact |

Scripts (`scan.py`, `lp_levels.py`, `sizing.py`) live in the repo and are **mounted/referenced** by the
skills rather than pasted into them, so one fix propagates to every Template.

### 5.7 Files (`POST /files`; mount at `/data/workspace/<filename>` — **verified 2026-11-18**, §5.9 item 9;
cwd is `/data`; ≤100 per Schedule)

`sp500_moomoo.csv` (503) · `closed_dates.csv` (26 Nov; half-day 27 Nov as a row, **keyed by ET session
date**) · `event_blackout.csv` (§0.3 rules 1–4 + per-ticker earnings) · `pam_params.csv` (H1/M15 parameter
table — the §2.5 item still owed) · `candidates_<UTC>.csv` (script → team handoff) · `DECISION_LOG.csv`.

**Uploaded and bound 2026-11-19** (`cloud/files/upload_files.py`, ids in `cloud/files/file_ids.json`), with
the two half-day/hazard tables now real: `closed_dates.csv` carries one row per contest ET session —
including **25 Nov flat by 13:45** and **27 Nov flat at 12:45** — and `event_blackout.csv` carries the
§0.3 prints. `cloud/state/inputs/` remains the source of truth (mounted **and** committed); the mount is the
fallback a run uses only when the clone fails, which is now rule 1 of `COMMON_RULES`. Binding shape is
`files: {"file_…": {"enabled": true}}` — keyed by id like `vaults`, not by filename.

**A sixth File is mounted for a different reason: `scripts/pam_state.sh` itself**
(`<QCA_FILE_ID>`). That is a requirement, not a convenience — a tool that fetches the repo
cannot live only inside the repo, because the script has to run *before* any clone exists. The proof is the
first `pam-health` run (`<QCA_SESSION_ID>`, 2026-11-19): it looked for `scripts/pam_state.sh`,
found it nowhere — the mount carried the five CSVs but not the script — and correctly refused to guess a
repository URL, failing checks 4 and 5.
**This is also the finding that corrects §5.7's opening claim and one line of the course material.** The
material says repo files should be delivered as `repository + file_path` and that `POST /files` is "the
fallback, not the primary channel". For the five CSVs that is right, and this section said so. For the
transport it is **backwards**: a repo-provided script is unreachable until the clone that the script itself
performs exists, and `github_repositories` (§5.4) stays unsettable, so the mount is the **primary and only**
channel for `pam_state.sh`. The retry rule in §5.7 stays as written — a `conflict` there means the file
already exists, not that it isn't visible. Two API details the docs do not give: re-uploading a filename the
tenant already has returns `conflict` — **the Files API has no upsert** — so an edit means a new file id plus
a Template patch, which is why ids live in `cloud/files/file_ids.json` instead of being re-discovered; and
the script writes its output **outside** the clone (`$PAM_STAGE`, default `/data/out`) and copies it in,
because a path that must exist before the clone cannot also be the path the clone produces
(`pam_state.sh --fetch-only` proves the transport without committing anything).

**Repository home = `cloud/state/`** (see `cloud/state/README.md`), the only path a cloud run may write:
`inputs/` is Mac→cloud (mounted `POST /files` *and* committed, so it survives a wiped disk),
`runs/<et_session_date>/<hhmm>_*` is per-fire cloud output, `logs/DECISION_LOG.csv` has exactly one
writer (`pam-report`). Disjoint from every Mac-authored path, so a Mac commit and a cloud commit cannot
conflict; `<hhmm>` prefixes plus `max_concurrent_runs: 1` mean no run ever edits another run's file.

### 5.8 Schedules (`POST /schedules`; `trigger_policy.timezone` **required** = `Asia/Singapore`)

| Schedule | Cron (SGT) | Template | Notes |
|---|---|---|---|
| pre-open health | `15 22 * * 1-5` | `pam-health` | catches a dead refresh token while a human is awake, instead of at 03:00 |
| scan+classify+gate+order | `30,45 22 * * 1-5` · `*/15 23 * * 1-5` · `*/15 0-4 * * 2-6` | `pam-lead` | **three crons, one Template** — the mask trap in §0.2. 30-min cadence until §2.4's hold duration is measured |
| flatten | `45 4 * * 2-6` | `pam-executor` | direct, un-coached (§5.5 rule 3) |
| EOD report | `30 5 * * 2-6` | `pam-report` | pushes `DECISION_LOG.csv` + report to git before anything else |
| half-day override | via `closed_dates.csv`, **not** a second cron | — | one source of truth for "when do we stop" |

Per-run shape: `identity_id` + `template_id` + `environment_id` + `name` + `initial_events` (all five
required); `execution.timeout_ms` raised from the 300000 default to ~720000 with
`max_concurrent_runs: 1`, because an overrun silently eats the next tick; `max_attempts` ∈ {1,2};
`"budget":{"type":"limit","max_credit_cost":"…"}` **as a string**; `managed_tool_config` **omitted** (the
injected `forward-built-in-tools` then arrives toolset-level `always_deny`, which is what we want while
schedules are created over HTTP). `sinks` takes at most one IM channel and a failed push records
`push_status=failed` **without** changing run status — so the log must also go to git, or an empty
dashboard is indistinguishable from a dead sink.

**Every fire ends with a git push, not just the report.** Clone at start → read `cloud/state/inputs/` →
work → write only under `cloud/state/runs/<et_session_date>/<hhmm>_*` → `commit` → `push origin`. That is
what makes an M15 run auditable after the fact and what survives a reclaimed disk: ~15 small commits per
trading day, one per fire (health, scan tick, flatten, report). The scan tick pushes *before* it reports
success, so "the run said OK but nothing is in the repo" is treated as a failure, not as a clean pass.
**The credential part is measured, not assumed** (§5.9 item 10). Every git call in a run carries the Basic
header, and the commit line has to be explicit about both staging and identity:

```
H="Authorization: Basic $(printf 'x-access-token:%s' "$PAM_GH_PAT" | base64 | tr -d '\n')"
git -c "http.extraHeader=$H" clone --depth 5 <repo> /data/clone
cd /data/clone && git add cloud/state/runs/<date>/<hhmm>_* &&
git -c user.email=pam@qca -c user.name=pam-<template> commit -m "run <utc>: …" &&
git -c "http.extraHeader=$H" push origin main
```

`$PAM_GH_PAT` arrives from the vault as an `environment_variable` credential; the Bearer variant does not
authenticate at all, and `git commit --all` silently skips untracked files, so a run that forgets `git add`
pushes an empty commit and looks healthy.

**That block must run as one shell, not as separate Bash calls** (§5.9 item 11): inside the sandbox every
Bash tool call is its own subshell, so `$H`, `cd` and any variable from a previous call are gone. In
practice the Template `Write`s the snippet to `/data/pam_push.sh` and makes a single `Bash: sh /data/pam_push.sh`
call — which also keeps the header construction out of the visible command text.

### 5.8a The Schedule API, measured 2026-11-19 (`cloud/schedules/build_schedules.py`)

The table above was written from the docs and two of its details are wrong. Every field name below cost one
rejected `POST` with a Jan-1 cron, so no probe schedule could fire before it was neutralised:

* Required: `identity_id`, `template_id`, `name`, `environment_id`, `initial_events`, `trigger_policy`.
  The API validates one gap at a time, which is what made the ladder walkable.
* `trigger_policy` is `{"type":"cron","expression":"<5-field>","timezone":"Asia/Singapore"}`. **The key is
  `expression`** — sending `cron` returns "cron expression and timezone are required" even when the timezone
  is present, which reads like a timezone bug and is not one.
* A **Schedule**'s `initial_events` is `[{"type":"user.message","content":"plain string"}]`. `type` must be
  exactly `user.message`; a block array for `content` returns the generic "invalid request body". A
  **Session**'s `events` wants the *opposite* — `content` as `[{"type":"text","text":…}]`, and rejects a
  plain string with "content must be a non-empty array of content blocks". The two shapes are not
  interchangeable, and only one of them produces a useful error.
* Create answers **HTTP 200**, not 201.
* Default `execution.timeout_ms` is **1800000 (30 min)**, not the documented 300000 — so the §5.8 advice to
  "raise it to 720000" is actually a *lowering*. 720000 is what the bodies now send, deliberately: a tick
  that overruns eats the next one, and 30 min of an M15 cadence is exactly that.
* `budget` is accepted and **silently dropped** (`budget: null` on readback), the same failure mode as
  `github_repositories` on Templates. **A per-schedule credit ceiling cannot be set over HTTP.**
* `status` in an update body is ignored. The brake is a subresource: `POST /schedules/{id}/pause` →
  `status:"paused"`, `paused_reason:{"type":"manual"}`. `DELETE` is **405** on the item and on the
  collection, and `/delete` is 404 — **schedules made over HTTP cannot be deleted over HTTP**, only paused,
  so cleanup is a console job. The two schema probes (`<QCA_SCHEDULE_ID>`,
  `<QCA_SCHEDULE_ID>`, both `0 0 1 1 *` and both now paused) are owed that deletion.
* Practical consequence for D7: **pause is a working kill switch** — one command, per schedule, no console —
  even though it is not a delete.

### 5.9 Still unverified before this is trusted

1. Whether **Identity Config** (`upsert-config`) can re-enable a Template-denied tool — until then the
   read-only claim is *configured*, not structural.
2. Whether `simple_field_query` `INDEX_ID` can return S&P 500 members (would retire the static CSV).
3. The **3-leg OCO chain** behavior and whether a resting leg survives the session (§11's failure mode).
4. **Refresh-token durability** over 8.5 days — one 27h survival is a data point, not a warranty.
5. Whether a Forward Template can reference a Managed `agent_id` at all (D8's wording, untestable today).
6. ~~**Vault `environment_variable` → shell env inside a Template run.**~~ **ANSWERED 2026-11-18: yes — and
   so does the Template's own `environment_variables` field.** Probe `pam-d8-shellprobe`
   (`<QCA_TEMPLATE_ID>`, 0.55 credits): a credential created as
   `{"auth":{"type":"environment_variable","secret_name":…,"secret_value":…}}` on a bound vault arrived in
   the Bash tool's environment verbatim, and a var set on the Template body arrived too. The credentials POST
   rejects `name`/`value`; the fields are `secret_name`/`secret_value`. So a GitHub PAT can reach the shell,
   which is what §5.8's push-per-fire needed. What this does **not** prove: that the moomoo `mcp_oauth` token
   is exported to the shell — it is not, and a raw `curl` to `https://mcp.moomoo.com/mcp` from inside the
   sandbox returns **401**, so `scan.py` cannot call the MCP directly unless we mint a separate credential.
7. ~~**Sandbox disk lifetime.**~~ **ANSWERED 2026-11-18, and the answer is the harsher one: a fire gets a
   fresh filesystem every time.** Probe `pam-d8-diskprobe` (`<QCA_TEMPLATE_ID>`, cost 0.63
   credits total): run A wrote `/data/probe_marker.txt` and reported `hostname aliyun.local`; run B, the
   very next session on the same Template and Environment ~20 s later, reported `hostname
   ack-agent-sandbox-set-lttqd`, `MARKER_ABSENT`, and `/data` re-created at its own start time. So the
   "24h idle window that a 15-min cadence keeps warm" model is **false** — nothing carries between fires,
   `candidates.csv` from tick *n* is gone by tick *n+1*, and the git clone in §5.8 is not a belt-and-braces
   step but the only way any state survives. Two corollaries: the disk is 30 GB with ~21 G free, and shell
   tools work (`agent_toolset_20260401` with `Bash` `always_allow` was accepted by a Forward Template and
   executed `pwd`/`echo`/`df` for real), which is what §5.2's "scripts run in-sandbox" assumption needed.
8. ~~**Does delegation share a sandbox?**~~ **ANSWERED 2026-11-18: yes — one filesystem per run, coordinator
   and children included.** Probe `pam-d8-coordprobe` (`<QCA_TEMPLATE_ID>`, 0.49 credits): the
   coordinator wrote `/data/coord_marker.txt` on host `ack-agent-sandbox-set-nlb6f`, delegated through the
   injected `create_agent({name, task})` tool, and the child Template ran on the **same host** and read the
   file back. So §5.2's `candidates_<UTC>.csv` handoff is valid *inside* a run with no git round-trip; the
   boundary that loses state is the fire, not the agent. Also learned: `multiagent` is
   `{"type":"coordinator","agents":[{"type":"agent","template_id":…}]}`, with `self` and `advisor` as the
   other allowed entries, and a child's result returns to the coordinator rather than to us.
9. ~~**Where do mounted Files actually land?**~~ **ANSWERED 2026-11-18: `/data/workspace/<filename>`, exactly
   as §5.7 said** — the disk probe's "no such directory" was an artifact of binding no files. Uploaded
   `fileprobe.csv` (`<QCA_FILE_ID>`), bound it as `"files": {"file_…": {"enabled": true}}`, and
   the sandbox found it at `/data/workspace/fileprobe.csv`. Keep two facts: cwd is `/data`, so script paths
   must be absolute or explicitly relative to one of the two; and the mount is rebuilt every fire, so a run
   that writes there loses it — write run output into the git clone instead.
10. ~~**NEW and now the load-bearing one: does `git push` work from a run?**~~ **ANSWERED 2026-11-18: yes,
    with the Basic form.** Probe `pam-d8-pushtest` (`<QCA_TEMPLATE_ID>`, credential
    `vcred_00vvo01d5hrswwgxid69` = `PAM_GH_PAT` on `<QCA_VAULT_ID>`, 0.91 credits):

    | Form | Result |
    |---|---|
    | no auth | `could not read Username … No such device or address`, exit 128 |
    | `http.extraHeader="Authorization: Bearer $PAM_GH_PAT"` | **fails exactly as if unauthenticated** — GitHub does not accept the Bearer scheme on the git endpoints, and git falls through to an interactive prompt there is no TTY for |
    | `http.extraHeader="Authorization: Basic $(printf 'x-access-token:%s' "$PAM_GH_PAT" \| base64 \| tr -d '\n')"` | `ls-remote` → SHA · `clone --depth 5` → clean · `push origin qca-push-probe` → **`* [new branch]`**, exit 0 |

    So the push-per-fire design is real: fine-grained PAT (`Contents: Read & Write`, this repo only,
    expires 2026-11-30) → vault `environment_variable` → Basic header. Four operational rules fall out:
    never use the Bearer form, because it fails *quietly* and would read like a dead credential; pass the
    variable unexpanded so the secret stays out of logged command text; the sandbox has **no git identity**,
    so each commit needs `-c user.email=… -c user.name=…`; and `git commit --all` does **not** add the
    untracked files a run just wrote — an explicit `git add cloud/state/runs/…` is mandatory, otherwise the
    run pushes an empty branch and still reports success. **Write *content* is now proven too** (§5.9 item 11
    ran the blob test). Still unexercised: whether `github_repositories[].authorization_token` clones the repo
    in for us — which would be cleaner than any header and is the next probe.
11. ~~**NEW: does a commit with a *new blob* actually reach origin, or only refs?**~~ **ANSWERED 2026-11-18:
    the blob lands.** Session `<QCA_SESSION_ID>` on `<QCA_TEMPLATE_ID>`
    (`cloud/event_blob_probe.json`), 8 measured steps, sandbox host `ack-agent-sandbox-set-2t5rw`:
    `clone --depth 5` → wrote `cloud/state/runs/2026-11-18/2330_blob.txt` (4 lines, `date -u` + `hostname`) →
    `git add` → commit `a230146` ("1 file changed, 4 insertions(+)", `git ls-tree -r HEAD` listed the new path)
    → `push origin HEAD:qca-push-probe` → `e40b7ed..a230146`, exit 0 → `LOCAL == REMOTE == a230146f13ca…`
    = **SAME_SHA**. Verified independently from the Mac: `git fetch origin qca-push-probe` then
    `git show --stat origin/qca-push-probe` prints the same commit and the same 4-insertion file. So the
    transport carries run output, not just a moving pointer.
12. **NEW constraint discovered inside item 11: no state survives between Bash calls in the sandbox.** Step 1
    built `$H`, step 2 as literally given died with `could not read Username … exit 128` because `$H` was empty
    in that fresh subshell; `cd /data/clone` likewise did not persist. Both are workload-shaped, not
    credential-shaped — rebuild the header in the same command, or (better) `Write` a script and run it once.
    Any future probe or Template prompt that chains Bash calls must assume nothing carries over.

### 5.10 Build order, given 8.5 trading days (the last a half day)

1. `pam_params.csv` + `sizing.py` (R1–R5, `floor()`, normalized log) — nothing trades without it.
2. `scan.py` for the 503 with `extended_time: 0` — closes the §14 "no moomoo scripts" gap, the biggest one.
3. One decision-log CSV with the §4 schema, in git, **before trade #1**.
4. Two Templates (`pam-gate`, `pam-executor`) + the flatten Schedule, run by hand tonight.
5. Skills as the rules get cited; coordinator + remaining Templates + Schedules once a book is live.
6. §2.6 volume fork decided from measured hold durations, not from the plan.

