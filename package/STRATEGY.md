# PAM Strategy — extracted rules

Sources read so far: `PAM TC2000 Scripts/`, `PAM TOS Scripts/`,
`Price Action Manipulation Execution Signals.pdf`, `Sweet Spot Entries and Exits.pdf`,
`intro.PDF`, `Trade Mechanics and Market Flow.pdf`, `Big Players Demand Supply Manipulation.pdf`,
`Strategic Risk and Money Management.pdf`, `force reversal.PDF`, `Force Continuation.PDF`,
`Majority Flush UR1 DR1 Reversal Trading.pdf`.
All from `~/Downloads/PAM/PAM 1/`.

The TC2000 and TOS scripts are the authoritative statement of the scan conditions — they are
the same logic in two dialects and leave nothing implied. The PDFs supply the bar definitions
those scripts approximate, plus entry/stop placement.

---

## 1. The top-level formula

A trade requires three things together, none sufficient alone:

1. **Context** — an Accumulation or Distribution structure, read off **LP levels** with a forced
   top/bottom at one of them. See §8 for the flow gate and §9 for the full context layer.
2. **Execution sign (EXE)** — a Force Strike, or one of the 3 standard bars
3. **Risk & money management** tactics

Stated explicitly: *"Price action standard bars must be used in the right context as a signal to
take action upon its formation."* A bar sign out of context is not a signal.

## 2. Universe filters

Both scripts apply these before any pattern logic:

- `close > 2` — price floor
- `AVGV50 > 100000` — 50-bar average volume above 100k

## 3. EXE bar definitions

All six are classified by **where the close sits in the bar range**, `(C − L) / (H − L)`:

| Sign | Criteria | Read |
|---|---|---|
| Bullish PIN | open **and** close in top 1/3 | fake sell impression, sellers trapped, MM accumulating long |
| Bearish PIN | open **and** close in bottom 1/3 | fake buy impression, buyers trapped, MM distributing short |
| Bullish Mark Up | bullish body ≥ 2/3 of range | accumulation upward (with tail = minimal false sell impression first) |
| Bearish Mark Down | bearish body ≥ 2/3 of range | distribution downward (with tail = minimal false buy impression first) |
| Bullish Ice Cream | bullish body ≈ 1/2, close ≥ top 1/3 | brief false sell impression then accumulate up |
| Bearish Ice Cream | bearish body ≈ 1/2, close ≥ bottom 1/3 | brief false buy impression then distribute down |

Body colour is irrelevant for PIN bars; it is load-bearing for Mark Up/Down and Ice Cream.

**Reconciliation with the scripts:** every bullish EXE sign above implies
`(C−L)/(H−L) >= 2/3`, and every bearish one implies `<= 1/3`. So the scripts' single `exe` term is
the *necessary condition shared by all three bars in a direction* — it is a correct superset, not a
simplification. The structural pattern conditions then do the discriminating. The scan cannot tell a
PIN from an Ice Cream; that last step is done by eye.

### Flush bars — these are exit signals, not entry signals

- **Flush Up** = a Bullish Mark Up whose range is ≥ 1.5× the preceding bars and visually
  "outstanding". It is a deliberate fast run-up to trigger buy-stops and make retailers chase.
  **Bearish to the trader → take some/all long profits off the table.**
- **Flush Down** = mirror image. **Bullish to the trader → take some/all short profits.**

The 1.5× is a guide, not a computed threshold, and the deck is explicit that it is discretionary:
*"when in doubt, usually it is not outstanding and most likely still considered a mark up bar."*

## 4. Force Strike (FS)

The strongest EXE sign. A false break of the *low of the up-push* (bullish) or the *high of the
down-push* (bearish), immediately reclaimed.

Scanned over group sizes of 3, 4, 5 and 6 bars — the pattern is allowed to complete at any of those
lengths. Writing `k` for the offset of the extreme bar (`k = 2..5`), **Bullish FS** requires:

1. bar `k` has the **highest high** of the whole group (bars `0..k`)
2. bar `k`'s low ≤ the low of bar `k−1` — the peak bar also set the reference low
3. **a break below bar `k`'s low** by the current bar, or by one of the recent bars inside the group
4. current **close back at/above** bar `k`'s low
5. current close in the top 1/3

Bearish FS is the exact mirror: bar `k` has the lowest low and a high ≥ bar `k−1`'s high, price
spikes above that high, closes back at/below it, close in bottom 1/3.

Note on condition 3: the tolerance for *when* the stop-run happened widens with group size. In the
3-bar form only the current bar may break the low; in the 6-bar form any of the current plus three
prior bars may. So a larger group permits the reclaim to take longer.

## 5. UR / DR — Upside Resistance / Downside Support

Directional naming is from the level's point of view, not the trade's:

- **DR** = a recent **swing low** (downside support) in an already-expanded move, with the current
  bar closing in the **top** 1/3 → bullish
- **UR** = a recent **swing high** (upside resistance) in an already-expanded move, with the current
  bar closing in the **bottom** 1/3 → bearish

Three components, all required:

1. **A confirmed pivot.** The extreme bar is lower than the 3 bars before it *and* the bars after it.
   The scan tests the pivot at every offset 0 through 5, so a pivot up to 5 bars old still counts —
   and a pivot at offset ≥ 1 is already confirmed by subsequent bars, which is why it can be traded
   as a level rather than guessed in real time.
2. **Expansion filter:** `highest(high) − lowest(low)` over the 6 bars anchored at that offset must be
   **≥ 4 × ATR(20, exponential)**. This is the part that makes it a manipulation setup: a move that
   large means stop orders are clustered at the pivot.
3. **Rejection close** on the current bar (top 1/3 for DR, bottom 1/3 for UR).

## 6. Entry — the "sweet spot"

Defined as a **zone**, not a single price. For a bullish EXE sign the long entry goes between:

- **upper bound:** break of the EXE bar high **+1 tick**
- **lower bound:** **50% retracement** of the EXE bar range

Bearish EXE mirrors it: short entry between break of bar low **−1 tick** and the 50% retracement.

Second pass on the example charts (2026-11-18, after the context layer was known) confirms the zone
is applied **at LP levels**:

- The p.5 GS 4Y W example's live bar is Mar 23 2020 — a bar that pierced **below the $138.31 LP** and
  closed back above it at 153.6. By the §9 definitions that is a textbook **forced bottom at an LP**,
  so the entry illustration and the context layer are the same trade, not two separate ones.
- The p.7 GCO chart is the same chart shown again in `Big Players` p.15 — identical signal arrows at
  the same four dates. There, the Sep signal sits on the `Lo: 31.65` bar, which is the bar that
  pierced below the **$35.48 LP** and closed back above it. So a DR firing = a forced bottom at an
  LP, and the two decks are teaching one confluence in two layers: signals first, levels second.

## 7. Stop loss

Three accepted placements are listed, without a stated precedence:

- **−1 level beyond the EXE bar low** (long) / **+1 beyond the bar high** (short)
- the **preceding / nearby swing low** (long) / **swing high** (short)
- **1 ATR distance**

The stop is a market order. The p.8 practice slide states **risk $200 per trade** — and that number
is `PAM Money Management`'s risk per trade for a $20,000 book, i.e. 1% of portfolio (§10).

Two clarifications recovered on the second pass:

- **"Immediate swing low" is the deck's own term on the practice slide**, and the slide draws three
  candidate levels on the GCO chart — **$38** (Nov swing high), **$36.75** (first swing low) and
  **$35.18** (deeper swing low). "Immediate" therefore means the *nearest* level below the entry zone,
  which for a Dec entry is $36.75 rather than $35.18. The worked answer is not printed, so this is
  read off the drawing, not quoted.
- **The 1-ATR option is anchored to a specific ATR.** The p.5 chart displays **ATR(14, Wilders) =
  16.6424**, and the close-to-LP distance is 153.6 − 138.31 = 15.3 — almost exactly 1 ATR. So the
  "1 ATR" stop and the "swing low" stop coincide when the EXE bar forms at an LP, which is the normal
  case. Note the manual charts use **ATR(14) Wilders** while the scans use **ATR(20) exponential** —
  different tools for different jobs, not an inconsistency to "fix".

## 8. Market flow gate

From `Trade Mechanics and Market Flow.pdf`. This is the first piece of "context" recovered so far and
it is a hard filter, not a preference:

- **The 50 SMA is the "price action flow checker."** Price above it on the traded timeframe = **up
  flow**; below = **down flow**.
- **"We need to reference up flow or down flow when doing price continuation trades."** So flow
  alignment is a precondition specifically for continuation setups. *Confirmed explicitly* by the
  force decks (§12.2): reversal FS "can form anywhere in the chart (above or below the 50 SMA)".
  Flow gates continuation only.
- **Flow is timeframe-specific.** "Important to look at the flow specific to the time frame you are
  trading." A daily up flow and a weekly down flow are not a contradiction; the trade's own chart
  decides.
- **5-bar flow confirmation.** The first bar that closes beyond the 50 SMA starts the count as bar 1.
  If price remains beyond it for up to 5 bars, flow is considered to have flipped. A close back
  through the 50 SMA inside that window means no flip. The stated purpose is *"bar counting of up to
  5 bars to check if flow remains the same"* — i.e. it is a persistence test that stops a single
  poke through the average from being read as a regime change.

Trend structure is defined the standard way — higher highs/higher lows for uptrend, lower
highs/lower lows for downtrend — which is the same pivot logic the UR/DR scans already encode.

Rest of that deck is broker mechanics rather than strategy: margin, maintenance margin, margin call,
forced liquidation, close out / square off, net position, liquidity, volume, and the risk-reward
ratio (worked as entry $50 / stop $45 with target $60 or $65, i.e. 2:1 and 3:1).

## 9. Context layer — LP levels, forced tops/bottoms, accumulation

From `Big Players Demand Supply Manipulation.pdf` (18 pages). Subtitle: *"Identifying Key Stop Hunting
Levels By Market Makers"*. This supplies the missing first pillar of §1.

### Timeframes

Recommended for swing trading stocks:

1. **1 year 2 Days** (fall back to 1 year 1 Day if unavailable)
2. **4 years 1 Week**

Rationale: the higher the timeframe, the more **distinct** the structure, and higher-probability
trades live in distinct structures. A structure counts as distinct when it has **a clear force
top/bottom** and **can be checked for majority flush (MF)**. MF is named here but never defined in
this deck.

These are exactly the charts used across the course, which corroborates the list: GS 4Y W, FB 4Y W,
CNP 4Y W, ES 4Y W, GCO 1Y 2D, YYM 3Y 1D, ADES 4Y W, EUR/USD 1Y 1D.

### Left Precedence (LP) — the stop hunting levels

- An LP level is a **horizontal price level created by a swing high or swing low that has not been
  breached** within the given timeframe.
- Resistance = area above price where sellers are thought to sit; support = the inverse. Key
  resistance/support comes from **distinct** swing highs and lows.
- Practically: keep the swing levels price has *not* yet taken out, drop the ones it has.
- The deck is candid that this is not fully mechanical — *"Identifying LP levels requires some screen
  time as it is both an art and science in charting."*
- Worked examples mark many levels at once (CNP 4Y W carries $31.41 / $31.16 / $30.71 / $30.22 /
  $27.86 / $27.15 / $26.73 / $25.1 / $24.8 simultaneously), and old levels stay live — a 2018 low was
  still being traded off in late 2020.

### Accumulation and distribution

- **Accumulation** — hidden process where the MM manipulates the public into selling or cutting their
  longs *to him*, building a net long book **before obvious buying takes place**.
- **Distribution** — mirror: manipulates the public into buying or cutting shorts to him, building a
  net short book **before obvious selling takes place**.
- **The inversion principle, which is the actual trade logic:** maximum *public demand* turns the MM's
  book net **SHORT** → strong incentive for price down. Maximum *public supply* turns his book net
  **LONG** → strong incentive for price up. So crowd positioning at a level is read as fuel for the
  opposite move, not confirmation of the move.

### Forced tops and forced bottoms

Precise, and the clearest definitions in the course:

- **Forced double top** — price **pierces above** a prior LP level and **closes back at or below** it.
- **Forced double bottom** — price **pierces below** a prior LP level and **closes back at or above** it.

*"Majority of chart pattern comes from double top/bottom levels."* The deck then promises *"the 3
different types of double top/bottom levels"* but only two are recoverable — see §15.

### How this joins up to the scans

This closes the loop with §4 and §5 rather than adding a new rule set:

- **UR/DR are automated LP detection.** The pivot tests in those scripts (`high[2] > highest(high,2)`
  *and* `> highest(high[3],3)`) are literally "a swing high not breached by the bars on either side" —
  the LP definition. The `>= 4 × ATR20` term then encodes the *distinctness* requirement.
- **But the scans only look back 6 bars.** Real LP levels are frequently far older than that, so the
  scan finds only freshly-formed levels. A faithful implementation needs a separate LP-level finder
  with a long lookback, and the EXE bar tested *against that level*.
- **Forced top/bottom ≈ Bearish/Bullish FS, with a different source for the level.** Same geometry —
  pierce one side, close back on the other. FS derives the reference from the extreme bar of a 3–6
  bar group; forced top/bottom derives it from an older LP level. So **FS at an LP level** is the
  confluence the context pillar is actually asking for, and it is the reason the raw scan is not the
  whole strategy.

### Signal annotations on the example charts

The teaching charts (CNP, GCO, FB, ADES) pin paired red/blue signal markers to the bottom of the
window, each carrying two `$` values. On CNP the second value tracks bar volume (2675 → 2875 across
different bars) and the first is a small per-bar scalar consistent with ATR. **This is an inference
from the images, not stated anywhere in text** — but it fits the two filters the scripts use:
`AVGV50 > 100000` for liquidity and ATR for stop distance.

## 10. Risk and money management

From `Strategic Risk and Money Management.pdf` (25 pages). Third pillar of §1, and the source of the
hard numbers.

### Portfolio limits — non-negotiable

- **Never risk more than 2% of portfolio value on any single trade.**
- **Maximum aggregate exposure across all open positions is 6%** of portfolio value (the deck's
  example is 3 open trades).
- **Stop trading for the period and review after 5 consecutive drawdowns.**

**Mapping to what is implemented (the deck's "2% / 6% / 5 losses" are the course limits; ours differ in size and are enforced in code):** the course's 2% per-trade risk became a fixed **$100 risk per trade for PAM and $250 for CAT** (0.1% and 0.25% of NAV, far inside 2%), sized by R1 and capped by the per-name and book rules R3/R8 (open notional at most NAV minus $5,000) and D4 (retire a family at PF < 1.0 over 50 trades); the 6% aggregate exposure became the **2% daily-loss and 5% portfolio-drawdown kill switches** (halt, not flatten into a gap), shared by both lanes; "stop after 5 consecutive losses" became the **CAT lane pause after 4 consecutive losses or a -1% NAV day**, while PAM has no consecutive-loss pause beyond the shared switches. The kill switches are implemented and unit-tested; the contest was too short for a live trip. Full table: section 16 and `docs/RISK_LIMITS_USED_VS_ALLOWED.md`.

### Expectancy

`Expectancy = (Probability of Win × Average Win) − (Probability of Loss × Average Loss)`

The framing is that the trader is the **casino**, not the player: a small positive edge is enough
because it prevails over many trades, even though any single trade or short streak can go either way.
Paired with the requirement to treat **every setup as independent of the previous trade** — the
"win rate box" illustration shows a box of 40% red and 60% green dots where no individual draw is
predictable but the aggregate ratio holds.

Read together with the 5-consecutive-drawdown rule, this is deliberately inconsistent as statistics
and consistent as psychology: the rule exists to interrupt tilt, not because 5 losses change the
edge. Implement it as a hard stop, and do not introduce averaging-down logic anywhere.

### Sizing — the actual formula

The PAM spreadsheet reverse-engineers cleanly from the worked examples on p.8. Core relation:

```
SIZE = DOLLAR_RISK / |ENTRY − STOP|
```

Two modes, both keyed off `DOLLAR RISK` (e.g. 1000) and `PER TICK` (keyed in as 1):

**Find Target Level** — entry and stop are known, solve for the exit. Higher frequency of use: *"Most
of the time, you would have your entries within the sweet spot and SL placement to project your
target exit with desired RR."*

- Long: `MIN TARGET = ENTRY + RR × (ENTRY − STOP)`
- Short: `MIN TARGET = ENTRY − RR × (STOP − ENTRY)`

Verified: entry 47.500 / stop 43.640 → risk 3.860, size 259.07, RR 1.5 target 53.290, RR 2.0 target
55.220. Short entry 130.600 / stop 132.400 → risk 1.800, size 555.56, RR 1.5 target 127.900, RR 2.0
target 127.000.

**Find Entry Level** — target and stop are known, solve for the worst acceptable entry. Lower
frequency of use; used *"when you have a specific target price to exit the market (such as key LP
levels or maximum exit Y point for UR1 and DR1)"*.

- Long: `MIN ENTRY = STOP + (TARGET − STOP) / (1 + RR)`
- Short: `MIN ENTRY = STOP − (STOP − TARGET) / (1 + RR)`

Verified: long stop 68.000 / target 69.330 → RR 2.0 entry 68.443 size 2255.64, RR 1.5 entry 68.532
size 1879.70. Short stop 20545.000 / target 20465.000 → RR 2.0 entry 20518.333 size 37.50, RR 1.5
entry 20513.000 size 31.25.

The RR rows are **editable parameters**, not fixed tiers. The saved `PAM_Risk_Money_Management.xlsx`
uses RR **2 and 3** in both modes, while the PDF screenshots show 1.5 and 2.0. Treat RR as an input
with 1.5–3.0 as the observed working range.

### The xlsx — confirmed formulas and the PER TICK resolution

`PAM_Risk_Money_Management.xlsx` has two sheets: `PAM Money Management` and `PAM Risk Management`.
Reading the cells directly confirms every formula reverse-engineered above, verbatim:

- Find Entry Level long: `=D6+((D7-D6)/(B8+1))` and size `=D3/((D8-D6)*D2)`
- Find Entry Level short: `=H6-((H6-H7)/(F8+1))` and size `=D3/((H6-H8)*D2)`
- Find Target long: `=D19+((D19-D18)*B20)`, short: `=H19-((H18-H19)*F20)`
- Sizes in Find Target: `=D15/((D19-D18)*D16)` — constant across RR rows, as expected

**PER TICK is resolved: it is the dollar value of one unit of price move for the instrument.**
Set to `1` for equities ("US/SG Equity" in the sheet's own reference table) — a $1 price move risks $1
per share. The formulas never reference the reference table; it is a lookup for you to key the right
value into the `PER TICK` cell manually.

The table itself (`PRODUCT` / `PER TICK`) lists: Dow Jones (YM) 5, EURUSD (6E) 12.5, JPYUSD (6J)
12.5, AUDUSD (6A) 10, GBPUSD (6B) 6.25, GOLD (GC) 10, Natural Gas (NG) 10, Crude Oil (CL) 10,
US/SG Equity 1.

**Defect in that table — it mixes dollars-per-tick with dollars-per-unit-of-price.** The formula
multiplies a *price distance* by `PER TICK`, which is only correct when `PER TICK` is dollars per
**1.0 unit of price**. YM satisfies that (its minimum tick is 1 index point, $5). Equities satisfy it.
But GC, NG, CL, 6E, 6B and 6A are listed with dollars per *minimum tick*, which understates risk
badly if keyed in as-is — GC is $10 per 0.10 tick but $100 per $1 move, so the sheet would report
risk 10× too low; NG is out by 1000× (10 per 0.001 vs 10,000 per 1.0). Verified: a 0.0010 EUR/USD
move is 10 ticks × $12.50 = $125, but the formula yields 0.0010 × 12.5 = $0.0125. **This is the real
reason the deck says twice that the sheet is "only for sizing stocks"** — the future multipliers
cannot be dropped into `PER TICK` without first converting the stop distance to ticks.

### The money management sheet — the expectancy model

`PAM Money Management` is the portfolio-level projection and it answers the dollar-risk question:

- Portfolio Size **20,000**, Risk per Trade **200** → `% Risk per Trade` = `200/20000` = **1%**
- `Target per Trade` = `Risk per Trade × Reward Ratio` = 200 × 2 = **400**
- `Consecutive drawdown ability` = `1 / %Risk` = **100** consecutive full losses to zero the account
- Reward Ratio 2, Risk Ratio 1 (the latter is informational only — no formula references it)
- Round trips per day 0.2, scaled ×5 / ×4 / ×3 / ×4 to week/month/quarter/year
- Win Rate 0.5 → winners = trips × 0.5, losers = the rest
- `Expected P&L` = `winners × target − losers × risk`; at 48 round trips a year: 24 × 400 − 24 × 200
  = **$4,800**, i.e. **24% a year on a $20,000 book**

This confirms two earlier open questions:

- **The Sweet Spot example's "risk $200 per trade" is this sheet's number** — 1% of a $20,000
  portfolio. So `DOLLAR RISK` is *derived* from portfolio size × chosen % risk, and 1% is the
  demonstrated choice inside the 2% cap from §10.
- **The 5-consecutive-drawdown rule is quantified**: at 1% risk, five straight losses is a 5%
  portfolio drawdown ($1,000 on this book), against a "drawdown ability" of 100. The rule is a
  circuit breaker at 5% of the account, not an arbitrary count.

### What this resolves about exits

Two new pieces of the exit picture, both needing confirmation in the UR/DR decks:

- Targets are commonly **key LP levels** — which ties exits directly back to §9.
- There is a defined **"maximum exit Y point for UR1 and DR1"**, implying UR and DR have numbered
  variants (UR1, DR1, presumably more) each with a specific measured target. This is the first
  mention of numbered setup variants anywhere in the sources read so far.

## 11. Order placement — OCO brackets

The execution container for every trade. *"All trades come with 3 elements"* and the method is to
**set and forget**:

- **Long bracket:** entry order + **Limit Order to Sell to Close (STC)** as target + **Sell Market
  Order** as protection.
- **Short bracket:** entry order + **Limit Order to Buy to Close (BTC)** as target + **Buy Market
  Order** as protection.
- Only the entry order sits live in the market; once filled, target and protection activate together.
  **AMENDED 2026-11-20 (Florence, N125): the entry order is now a MARKET order, not a resting limit — it is
  sized and guarded on the live ask/bid (`entry_max_drift_atr` collar, stop-on-the-wrong-side refuse,
  regular-hours assert) and carries `order_trade_time_type` 1, so it cannot fill outside the session.
  Reversible by `entry_order_type=limit` in `pam_params.csv`; target and protection are unchanged and stay
  anchored on the planned level, never re-anchored on the fill.**
- Triggering either leg cancels the other automatically.

Validity rules, stated as requirements:

| | Long | Short |
|---|---|---|
| Target vs protection price | Limit (target) **>** market (protection) | Limit (target) **<** market (protection) |
| Stop order type | must **always** be **Sell Market** | must **always** be **Buy Market** |

- **OCO must always be paired with GTC**, *"to prevent order expiring beyond GTD"* — a GTD OCO
  silently loses the protection leg overnight. This is the one operational rule in the deck most
  likely to cause real damage if missed.
- In TOS: right-click the chart → **Buy custom** / **Sell custom** → **OCO Bracket**; confirm size
  matches across all three legs, confirm the symbol, set all legs to GTC, then Confirm and Send.

Also defines the primitives: bid/ask and spread, market vs limit (a buy limit at $50 fills at $50 or
better, and at $49 on a gap down), joining the bid/ask queue, and the stop order described as *"a
pending order to determine fixed calculated risk per trade"* — i.e. the stop exists to make the risk
figure true, which is what links §6, §10 and this section.

### 11.1 What the moomoo paper API can actually represent (measured 2026-11-19)

§11 above is the method as the deck states it, for a GUI broker. The MCP surface this project trades
through cannot express all of it, and the gap is not a matter of finding the right parameter:

| §11 requirement | `sim_trade_input_order` reality |
|---|---|
| Protection leg = Buy Market **triggered** at the stop | `order_type` enum is **1=Limit, 3=Market** only. No stop type, no trigger/`aux_price`, so a resting stop does not exist. A Buy Limit at or above market fills immediately — it is a flatten, not a stop — and so does a Sell Limit at or below market on a long: measured 2026-11-18, order 3299828 filed as the stop at 613.835 on 56 META filled at 615.472 seven seconds after the entry (N84). |
| Target + protection activate together after the fill | No bracket, no attached-order, no OCO parameter. Legs are independent orders the executor maintains itself. |
| Triggering one leg cancels the other | Nothing cancels anything automatically. **The executor must `sim_trade_cancel_order` the sibling** after any fill or manual close — a resting BTC limit that survives a flat book is an unmanaged entry that opens a long. |
| OCO paired with GTC | No `time_in_force` parameter is exposed, so GTC cannot be set deliberately. |

So the protection leg is **software, not an order**: the executor holds the trigger price, polls quote
and position, and submits the close as a market order the moment the level breaks. That makes the stop
conditional on something being awake to fire it, which is exactly the failure mode §11's "set and
forget" exists to avoid. Two consequences are rules, not preferences:

1. **No unprotected hold.** If nothing will be watching the position, it is not opened, and an open
   position whose monitor has died is closed at market — the position, not the plan, absorbs the gap.
2. **Reconcile against the book, never against memory.** Protection is decided by what
   `sim_trade_position_list` and `sim_trade_history_order_list` return at that moment: a close buy is
   sized to the open quantity and no more (a larger buy flips the book long), and no leg is placed
   twice for a position that already has it.

## 12. Force Strike — mother bar formation and the two standalone strategies

From `force reversal.PDF` ("High Probability Force Strike for Reversal Trading") and
`Force Continuation.PDF` ("High Probability Force Strike for Trend Continuation"). A third file in
the source folder, formerly named "lesson 8 force strike.PDF", proved to be a byte-identical
duplicate of the continuation deck and was deleted — there are two unique decks here, not three.

### 12.1 FS as an extension to the 3 EXE bars — the mother bar fractal

Both decks carry identical pages defining FS mechanically, and this is the piece the scan scripts
approximate:

**Mother bar / baby bar (inside bar):**
- A baby bar **equal to or within** the mother bar's range is an inside bar.
- Mother or baby may be bullish or bearish — colour is irrelevant here.
- A baby bar outside the mother's range is not an inside bar.
- Inside bar = indecision. Explicitly **not an execution sign** — it is a *prelude* to the FS
  formation.

**The FS formation:** price breaks **below the Mother Bar Low and returns within the mother bar
range** (bullish), or breaks above the Mother Bar High and returns within (bearish). The cluster is
**max 5 bars**. On the return, a cluster of **max 3 bars** forms the EXE — one of Bullish PIN /
Bullish Ice Cream / Mark Up for a bullish FS, the bearish trio for a bearish FS.

Significance, in the MM terms: the indecision lures breakout traders, the false break triggers their
stops, and the MM collects the sell stops and market sells (accumulation → net long) or the buy stops
and market buys (distribution → net short). FS is described as *"a price action fractal that
demonstrates bear or bull trap by itself"*.

**Reconciliation with the scripts** (§4): the script's 3-bar form *is* this fractal. `H2 >= H1 and
H2 >= H; L2 <= L1` is exactly "bar 2 is the mother, bar 1 is a baby within its range"; `L < L2; C >= L2`
is "break below mother low, close back within mother range"; the close-in-top-third filter is the
return EXE. Two divergences to be aware of:

- In the 6-bar script form, the mother's **low** is only compared against the immediately preceding
  bar (`L5 <= L4`), while its **high** must dominate all five later bars. So larger script clusters are
  "all highs under the mother" rather than strict inside-bar clusters — looser than the deck's stated
  criteria.
- The deck caps the formation at 5-bar clusters and 3-bar EXE clusters; the scripts scan 3-, 4-, 5-
  and 6-bar forms and accept any single bar with a strong close rather than requiring a max-3 EXE
  cluster. The scan is a deliberate loosening, and manual trading is stricter than the scan.

### 12.2 Force Reversal — FS at an LP

Characteristics, quoted from the deck:

- Price action goes **below the LP and closes at or above it**, with a bullish FS formation — the
  **force bottom** scenario (mirror for force top).
- **"Price Action can form anywhere in the chart (above or below the 50 SMA)."**

That last line settles the flow-gate scope question (§8): **reversal trades have no flow
requirement.** It also matches §9's forced top/bottom definition exactly — an FS reversal *is* a
forced top/bottom at an LP, now with the FS fractal spelling out what the rejection should look like.

Practice charts confirm the pattern: OCFT 5Y W carries one LP at ~10.3, and the signal fires exactly
on the `Lo: 9.02` bar that pierces below it and closes back above. ADES 4Y W shows the same shape at
~7.8. (OCFT is shown on a **5Y weekly** window, a third variant alongside 1Y 2D and 4Y 1W.)

### 12.3 Force Continuation — FS at the 20/50 SMA

The continuation deck repeats §12.1 verbatim but relocates the FS:

- *"Occurrence of this price action structure at the common simple moving averages indicates a shake
  out of short-term/swing traders by MM."*
- **Bullish FS in uptrend continuation** requires all three of: (1) clear upside trending mode —
  higher highs, higher lows, general upward movement; (2) price **above the 50 SMA** (*positive
  flow*); (3) the bullish FS **at/near retracement to the 20 or 50 SMA**.
- Bearish FS in downtrend continuation is the mirror: below the 50 SMA (negative flow), FS at/near
  retracement to the 20 or 50 SMA.

So the structural distinction between the two setups is **where the level comes from**:

| | Force Reversal | Force Continuation |
|---|---|---|
| The level | an **LP** (unbreached swing high/low) | the **20 or 50 SMA** |
| Flow requirement | none — "anywhere in the chart" | required: above 50 SMA for longs, below for shorts |
| Trend requirement | none stated | required: HH/HL (or LH/LL) structure |
| Who gets trapped | breakout traders at the LP | short-term/swing traders at the SMA |

**Build gap this exposes: there is no scan for the continuation side.** The provided scripts cover
UR/DR (LP-based, reversal) and generic FS, but nothing tests "FS at/near the 20 or 50 SMA in a
trending, flow-aligned market". A faithful build needs that condition written from scratch.

### 12.4 What is still not in these decks

- **Majority flush (MF)** — used as a distinctness criterion in §9 but still undefined. Identified
  location: `Majority Flush UR1 DR1 Reversal Trading.pdf`, whose title page reads *"Majority Flush for Accumulation and Distribution
  in Reversal Trading — UR1 – Upside Reversal 1, DR1 – Downside Reversal 1"*. That deck is also where
  the **UR1/DR1 numbered variants and their exit rules** live (its p.2 shows fill-in-the-blank entry
  rules referencing "force LP" and bearish EXE within N bars, plus exit rules projecting RR targets).
- `TC2000 Screening Method.pdf` and `second Screening Method.pdf` are the two screening-method
  guides — platform walk-throughs for the scans already extracted, not new strategy.

## 13. UR1 / DR1 and Majority Flush

From `Majority Flush UR1 DR1 Reversal Trading.pdf` (18 pages): *"Majority Flush for Accumulation and Distribution in Reversal
Trading — UR1 Upside Reversal 1, DR1 Downside Reversal 1"*. This is a **fill-in-the-blank worksheet
deck** — the answers are deliberately blanked and must be recovered from the two diagrams. Every
blank filled below is marked as inference. It also closes the majority-flush and UR1/DR1 exit
questions from §9 and §10.

### 13.1 The concept

*"Markets turn or reverse in 2 forms (Early Distribution Mode / Early Accumulation Mode)."* This deck
teaches form 1 only:

- **UR1 (Upside Reversal 1)** — a **distribution** formation whose characteristic is **sideways price
  action movement**. It reverses out of a range, not out of a trend. Requires **Majority Flush Up**.
- **DR1 (Downside Reversal 1)** — mirror accumulation formation, sideways structure, requires
  **Majority Flush Down**.

The second form is never named here — presumably UR2/DR2, and presumably not sideways-based. New open
item in §15.

### 13.2 Majority Flush — the mechanism

Reconstructed from the two diagram pages (3 and 5). For **Majority Flush Down** (DR1):

1. The LP (a swing low) gets **flushed down** — pierced and closed back above.
2. **Point X** = the swing low of that LP (the extreme sitting on the LP line).
3. **Point Y** = the **opposite extreme** of the sideways structure — the trader *"looks [higher] for
   the [highest] point Y in the chart."*
4. **Connect the vertical distance** between X and Y.
5. Note the **[50]%** line of that X-to-Y vertical distance.
6. **Check: the final flush-down must start [above] this [50]% line** — i.e. it starts at/near Y and
   traverses at least the majority of the structure's depth on its way to forcing the LP.

Majority Flush Up (UR1) is the exact mirror: X is the swing high on the LP, Y is the lowest point of
the structure, and the final flush-up must **start below the 50% line** — at/near Y — before it
forces the LP.

Both diagrams draw the flush starting at the Y extreme and running the full depth of the range
through the LP, and both highlight the segment beyond the 50% line with the same blue callout. So the
inference is well anchored, but the printed answers are not in the file: **the percentage is read as
50 from the midpoint placement of the note arrow, and the start-side rule follows from where the
flush arrow begins in each diagram.**

Strategic meaning: a *majority* flush is a **full-depth stop-run**. Price travels from one extreme of
the sideways structure to the other inside the final flush, so the entire range's worth of stops and
breakout entries gets trapped at once. If price had already crawled most of the way back before the
final poke, the flush covers only a minority of the depth — less trapped fuel, and by this deck's
standard, not tradeable.

### 13.3 Entry and exit rules

As printed, with blanks filled:

- **UR1 entry:** final price movement as **[a flush up]** to force the LP; **bearish EXE to [at/below]
  the LP within [N] bars.** DR1 mirrors.
- **N is not recoverable** — the examples are unannotated charts and no source states the bar count.
- **Exit:** *"Project [downside/upside] target price for desired risk reward upon EXE signal — once
  you have your [short/long] entry within sweet spot and SL placement, you can project your target
  price based on RR using the XSPY Excel sheet."*

Two things this settles:

- **"XSPY Excel sheet" is `PAM_Risk_Money_Management.xlsx`** — the workbook screenshot in the risk
  deck literally has a tab named `XSPY Risk Manage`. The exit procedure is the §10 Find Target Level
  formula applied to the sweet-spot entry and stop.
- **The "maximum exit Y point for UR1 and DR1" from the risk deck is Point Y of this diagram.** The
  risk deck's Find Entry mode cites *"key LP levels or maximum exit Y point for UR1 and DR1"* as the
  targets you would solve for. In this deck's structure the natural measured target for a UR1 short
  is **Point Y — the bottom of the sideways structure** — and for a DR1 long, the top. The flush
  travels Y → LP; the trade travels LP → Y. Marked as a structural inference, not a quoted rule, but
  it makes the two decks read as one system.

### 13.4 Examples

- **WYNN 2Y 2D** — LP at ~$50.5 under the Oct-15/Jan-16 lows; the Feb-16 signal fires on the
  `Lo: 49.95` bar that pierces it and closes back above → DR1. Note **2Y 2D** as yet another window
  variant.
- **SINA 4Y W** — two LPs drawn: ~$69.7 (price flushed up through it May-19, closed back below, then
  collapsed → UR1) and ~$34.5 (Nov-19 `Lo: 31.03` pierces below, closes back above → DR1).
- **AMAT 4Y W** — a TOS screenshot with no LP drawn, signals only.

### 13.5 The signal annotations, final state

The `$x.xx` labels remain formally undefined. WYNN pairs a varying value with a **chart-constant**
one ($0.50 on every arrow), AMAT pairs varying values with $0.10 on every arrow, SINA shows single
labels with no constant. The varying label tracks volatility (ATR-like); the constant one is some
fixed study parameter or arrow offset, not strategy data. **Treat this as a closed cosmetic mystery:
it never gates a rule, and no readable source defines it.**

## 14. Source mapping

| Rule | File |
|---|---|
| Bullish FS | `Bull-FS-PAM-TC2000.txt`, `FS-Bullish-PAM-TOS.txt` |
| Bearish FS | `Bear-FS-PAM-TC2000.txt`, `FS-Bearish-PAM-TOS.txt` |
| DR | `DR-PAM-TC2000.txt`, `DR-PAM-TOS.txt` |
| UR | `UR-PAM-TC2000.txt`, `UR-PAM-TOS.txt` |
| Universe | `Average-Volume-PAM-TC2000_.txt` |
| EXE bar criteria | `Price Action Manipulation Execution Signals.pdf` |
| Entry zone, stop, $200 risk | `Sweet Spot Entries and Exits.pdf` |
| 50 SMA flow gate, 5-bar flow count | `Trade Mechanics and Market Flow.pdf` |
| LP levels, forced top/bottom, accumulation/distribution, timeframes | `Big Players Demand Supply Manipulation.pdf` |
| Mother bar FS fractal, force reversal at LP (no flow requirement) | `force reversal.PDF` |
| Force continuation at 20/50 SMA (flow required, trend required) | `Force Continuation.PDF` |
| 2%/6%/5-drawdown limits, expectancy, sizing formulas, RR 1.5/2.0 | `Strategic Risk and Money Management.pdf` |
| OCO + GTC bracket structure and validity rules | `Strategic Risk and Money Management.pdf` |
| Sizing formulas (verbatim), PER TICK meaning, portfolio expectancy model | `PAM_Risk_Money_Management.xlsx` |
| UR1/DR1 (reversal from sideways structure), Majority Flush, Point-Y exit target, XSPY workbook reference | `Majority Flush UR1 DR1 Reversal Trading.pdf` |

## 15. Defects and open questions

**Defect found and fixed at the source.** The original `PAM TC2000 Scripts/Bear-FS-PAM-TC2000.txt`
line 9 had a stray non-ASCII character: `C <= H2˘`. The vendor zip contained the corrected copy, so
the folder has since been swapped for the clean version (MD5 5741c99d... verified) and the defective
file is gone. Current scripts are clean.

**Second defect — graphics missing from the source PDF.** In `Big Players Demand Supply
Manipulation.pdf`, pages 13 and 14 head the sections *"Double Top and Forced Top Illustration"* and
*"Double Bottom and Forced Bottom Illustration"* but render blank. `pdfimages -list` confirms pages 13
and 14 contain **no embedded image at all**, while every neighbouring chart page does. The export lost
them, so the distinction between a plain double top and a forced top cannot be checked visually from
this file. Same gap for the promised *"3 different types of double top/bottom levels"*.

**Third defect — the xlsx futures reference table is internally inconsistent.** The formulas multiply
a price distance by `PER TICK`, so the constant must be dollars per 1.0 unit of price. The sheet's own
`PRODUCT` table lists GC/NG/CL/6E/6B/6A in dollars per *minimum tick* instead, which understates risk
by the tick-size factor (GC 10×, CL 10×, NG 1000×, 6E 1000×) if keyed in as-is. Only YM and equities
are safe. Detail and verification in §10. This is what the deck's "only for sizing stocks" caveat is
actually protecting against.

**Not yet resolved from these sources:**

- **Stop-loss precedence — narrowed but not closed.** The p.8 practice slide names *"SL placement at
  immediate swing low"* and draws $38 / $36.75 / $35.18 on the GCO chart, so "immediate" = the nearest
  level below the entry zone (§7). Whether the −1-beyond-bar and 1-ATR options are alternatives or
  minimums is still unstated; the worked answer is not printed in the deck.
- **Conservative vs aggressive style.** Promised by the deck title, never defined in the body. The
  entry zone spans both — 50% retracement vs breakout +1 tick — but which is labelled which is an
  inference, not a stated fact.
- **The `>= 4 * ATR20` expansion filter and the `k`-offset pivot scan are scan-time only.** Nothing in
  these sources says whether a manually traded FS requires the same expansion, or whether FS is
  judged purely by structure.
- **~~Chart annotations~~ — closed as cosmetic.** Three passes (Big Players, Sweet Spot, Majority Flush)
  never found a textual definition, and the labels never gate a rule: the varying `$x.xx` is
  ATR-like, the chart-constant one is a fixed study parameter, and WYNN/AMAT/SINA each annotate
  differently. Full disposition in §13.5.
- **~~Flow gate scope~~ — resolved by the force decks.** Continuation requires flow alignment plus
  trend structure plus a retracement to the 20/50 SMA; reversal explicitly has no flow requirement
  ("anywhere in the chart", §12.2). The remaining sub-question — what a failed 5-bar flow count
  blocks, and for how long — is still unstated anywhere.
- **Context is defined and now split by setup type, but not yet made mechanical.** §9 gives the LP /
  forced top-bottom / accumulation-distribution layer; §12 splits it into reversal (LP-based) and
  continuation (SMA-based). Still missing: how to rank competing LP levels when a chart carries nine
  of them, and what converts a forced top/bottom into a tradeable signal versus mere structure.
- **~~Majority flush (MF)~~ — resolved with an inference caveat.** Defined in `Majority Flush UR1
  DR1 Reversal Trading.pdf` §13.2:
  the final flush must traverse the majority of the X→Y vertical distance, starting beyond the 50%
  line on the Y side. The 50%-line mechanics are reconstructed from fill-in-the-blank diagrams
  (p.2–5), not stated verbatim — treat as high-confidence inference.
- **~~Exits beyond flush bars~~ — mostly resolved by §10 + §13.** Targets projected at RR 1.5/2.0,
  commonly the nearest key LP level; for UR1/DR1 specifically the **"maximum exit Y point"** is
  Point Y of the Majority Flush diagram — the opposite extreme of the sideways structure (§13.3).
  The numbered UR/DR variants are forms 1 and 2 of the sideways-structure reversal; **UR1/DR1 is
  now defined (§13), the second form UR2/DR2 appears in no source read so far.** Any scale-out rule
  beyond the flush-bar exit is still unstated.
- **New blank — UR1/DR1 entry timing.** The entry rule reads "enter ... within [blank] bars" after
  the reversal signal (`Majority Flush UR1 DR1 Reversal Trading.pdf` p.2). The number was never filled in the deck; the build must
  pick a value (scan default suggestion: 3 bars, matching the max-3 EXE cluster convention) and
  record it as a deliberate choice. **Decided 2026-11-20 (Florence, N59): N = 3** — in the W-calibrate
  replay the window barely moves expectancy under the production breakout fill (R/signal 0.047 at N=3
  vs 0.053 at N=6) and ~90% of eventual fills land within 3 bars; implemented in `scripts/scan.py` as
  the named `URDR_PIVOT_WINDOW = 3` (the §5 pivot-lookback `URDR_PIVOT_OFFSETS = range(0, 3)`).
- **UR2/DR2 (the second reversal form) — omitted from the build by decision 2026-11-20 (no source
  defines it).** UR1/DR1 are built (§5, `scripts/scan.py`); the second form appears in no deck page read
  so far (§13.5), so it is deliberately left out rather than inferred. Revisit only if a source defines it.
- **No scan exists for the continuation side.** The script set covers UR/DR (reversal) and generic FS;
  nothing tests FS at/near the 20 or 50 SMA in a flow-aligned trend (§12.3). Must be written from
  scratch for a faithful build.
- **Scan is looser than the manual criteria in two ways** (§12.1): 6-bar forms don't require a strict
  inside-bar cluster, and the scripts accept a single strong-close bar where the deck requires a
  max-3 EXE cluster on the return. Decide deliberately whether the build follows the scan or the deck.
- **Timeframe list is slightly open.** §9 records 1Y 2D and 4Y 1W as recommended; practice charts also
  show 5Y W (OCFT) and 3Y 1D (YYM). Treat the two recommendations as the standard and the others as
  acceptable variants.

Resolved by the xlsx read (2026-11-18), moved out of the open list:

- ~~`PER TICK` is underspecified~~ — it is the dollar value of one unit of price move; `1` for
  equities. See §10. Residual issue is the defective futures reference table, logged above.
- ~~Dollar risk vs percent risk~~ — `DOLLAR RISK` is derived as portfolio size × chosen % risk. The
  xlsx demonstrates 1% of a $20,000 portfolio = $200, which is the same $200 as the Sweet Spot
  example. The 2% figure is a cap, not a mandate.

## 16. Two lanes, one risk framework (written 2026-11-28)

Two strategies ran on the one paper account: **PAM** (this document, price-action setups on M15/H1) and **CAT**
(news-catalyst lane, agent-reviewed, see `CAT_LANE.md` and `cat/`). They are NOT two separate rule books. There is
one account-level framework (kill switches, caps, quota, override, order audit, all PAM code), and CAT is a thin
overlay: its params file is a copy of `pam_params.csv` with exactly one row changed (`risk_per_bullet`, $100 -> $250);
its own lane limits (50% of NAV, at most 5 names, lane pause rule) live in `cat/scripts/cat_lane.py` and
`cat/docs/INVALIDATION.md`. So the answer to "which risk limit applies" is: the shared rows apply to both lanes; only
the rows marked "per lane" differ.

| Limit                                   | Scope    | PAM                                                                                            | CAT                                                       | Source                                                                                             |
| --------------------------------------- | -------- | ---------------------------------------------------------------------------------------------- | --------------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| Risk per trade (stop distance x size)   | per lane | $100                                                                                           | $250                                                      | pam_params.csv risk_per_bullet; CAT = derived copy with ONLY this row changed (cat_lane.py params) |
| Per-name notional cap                   | shared   | $35,000 (min with 40% of initial capital and of NAV)                                           | same                                                      | pam_params.csv per_ticker_notional_cap, contest_name_fraction                                      |
| Open notional of the lane               | per lane | 100% of NAV minus $5,000 cash floor                                                            | 50% of NAV, at most 5 names                               | R3/R8; cat_lane.py MAX_CAT_NOTIONAL_FRAC                                                           |
| Daily loss kill switch                  | shared   | 2% of session-opening NAV                                                                      | same (one account)                                        | pam_params.csv daily_loss_fraction                                                                 |
| Portfolio drawdown halt                 | shared   | 5% below peak                                                                                  | same (one account)                                        | pam_params.csv portfolio_drawdown_fraction                                                         |
| Human override (halt / flatten / pause) | shared   | scripts/p178_override.sh                                                                       | same                                                      | docs/taking_control.md                                                                             |
| Executed orders per quota day           | shared   | 200                                                                                            | same                                                      | pam_params.csv contest_max_orders (max used: 27)                                                   |
| Lane pause rule                         | per lane | none beyond the shared switches                                                                | pause after 4 consecutive losses or a -1% NAV day for CAT | cat/docs/INVALIDATION.md                                                                           |
| Entry window / flatten                  | shared   | entries to the 16:00 ET close (last M15 bar labelled 15:45 covers 15:45-15:59); ordinary days carried overnight; flatten 25 Nov 13:45 and 27 Nov 12:45 ET | same, entries stopped after 24 Nov 12:00 ET               | pam_params.csv hold_overnight; cat/docs/INVALIDATION.md                                            |

Thesis, edge and invalidation per lane: PAM = sections 1-15 above and `CONTEST_PLAN.md`; CAT = `cat/docs/INVALIDATION.md`.
Kill switches were implemented and unit-tested but never tripped live: the contest was only 8.5 trading days and the
losses never reached the limits (Florence, 2026-11-28).

### 16.1 Known deviations from the stated limits (found by the 2026-11-28 audit, disclosed not hidden)

- **Realised loss above the $100 planned risk on market entries.** R1 sizes a trade so that (reference price to stop) x quantity = $100. From 2026-11-20 the entry is a market order (N125), so the fill can sit away from the reference while the stop stays put. Two PAM trades lost more than $100: INTC 20 Nov (reference 52.57, filled 52.861, stop trigger 52.2826, loss -$195.93) and META 20 Nov (filled 574.385, stop trigger 571.60, loss -$147.75); the PAM $100 is therefore a PLANNED risk, not a hard cap. Mitigation added 2026-11-28, deployed but unexercised because the contest had ended: the gate refuses an entry when the reference has already eaten 50% of the entry-to-stop distance (`entry_max_adverse_stop_fraction`); the 0.5 ATR drift collar existed since 20 Nov.
- **Cash floor and open-notional cap (R3/R8): re-derived from fills, passes with a modest margin.** The broker snapshots are sparse, so the peak open notional is rebuilt from `docs/TRADE_FILLS.csv`: about $87k (27 Nov 10:13 ET, five names open) against a limit of NAV minus $5,000 (about $94.3k), roughly 8% of headroom. This count includes the NEM short (200 shares) whose entry fill is missing from the retained broker history; the exits of NEM (27 Nov) and PSX (23 Nov) are tagged `close` with a note in the fills log. Counting the NEM exit as a new long would read about $94.7k, which is wrong. The gate checked live prices at each entry; no breach was reported by any run.
- **Stops are software-monitored market closes.** The API has no resting stop order. One 18 Nov META "stop" was a SELL limit below the market, marketable, and exited at once (+$12.99). Stop-fill slippage on the 20 stops that could be priced was about $150 in total (an estimate from trigger versus fill prices; SNPS -$48, GOOG and GOOGL about -$20 each on 23 Nov). Entry slippage is a separate quantity: $58 over 24 matched entries (`docs/BACKTEST_VS_LIVE.md`).
- **Two closers on DELL, 20 Nov (-$4.99).** The reconcile path and the pam-watch session both sold the stop, 36 s apart, and the extra short was bought back. The single-closer `close_guard` (28 Nov) is designed to prevent this; it is unit-tested and was not exercised live because the contest had ended.
- **Deadline flattens executed seconds late.** The flatten orders were submitted in the deadline minute (25 Nov NVDA 13:45:27, 27 Nov NFLX 12:45:31) and filled at 13:45:30 and 12:46:03 ET. The rule is submission by the deadline minute, not a fill by the second; the book was flat in both cases.
- **CAT NVDA planned risk.** The decision log shows $250.00 and the entry fill implies $257.73 (market entry away from the reference); the realised loss was $185.66, under the plan.
- **R3/R8 sizing uses a fixed NAV basis.** `static_nav_basis` = $99,935 is the NAV measured on 18 Nov after the $60 test loss; sizing and the cash floor use this constant, not live NAV, so position size does not scale with equity. The account started at $100,000 and ended at $99,298.73; the difference is under 0.7% of sizing.
- **Account drawdown stayed far from the kill switches.** Lowest NAV in the saved broker snapshots: $99,288.75 (-0.71%, 25 Nov), against the 2% daily and 5% portfolio limits.
