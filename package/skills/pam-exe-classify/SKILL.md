---
name: pam-exe-classify
description: Decide whether one bar is a tradable PAM setup, and name it. Use when a scan fires, when a candidate is being argued for or against, and when a log row needs a setup_class.
---

# Classifying a setup

Run `python3 scripts/scan.py` on the bars — it does the arithmetic and emits `setup_class`,
`entry_zone`, `stop_candidates`, `target`. This file is the reasoning behind its verdicts, so a decision
can be explained in the course's own words and so a near-miss can be judged by hand.

## The one shared test

Every bullish executable ("EXE") sign has `(C − L) / (H − L) ≥ 2/3`; every bearish one `≤ 1/3`. That
single term is a *necessary* condition, so it is a correct superset — it never lets a bad bar through, it
lets some ambiguous ones through for the structural tests below to kill.

| Sign | Extra criterion | Read |
|---|---|---|
| Bullish PIN | open **and** close in top 1/3 | fake sell impression, sellers trapped |
| Bearish PIN | open **and** close in bottom 1/3 | fake buy impression, buyers trapped |
| Bullish Mark Up | bullish body ≥ 2/3 of range | accumulation upward |
| Bearish Mark Down | bearish body ≥ 2/3 of range | distribution downward |
| Bullish Ice Cream | bullish body ≈ 1/2, close ≥ top 1/3 | false sell impression, then accumulate |
| Bearish Ice Cream | bearish body ≈ 1/2, close ≥ bottom 1/3 | false buy impression, then distribute |

Body colour is irrelevant for PIN, load-bearing for Mark Up/Down and Ice Cream. **The scan cannot tell a
PIN from an Ice Cream** — that last step is by eye, and it does not change the trade, only the name.

## Force Strike (FS) — the strongest sign

A false break of the *low of the up-push* (bullish) or the *high of the down-push* (bearish), immediately
reclaimed. Scanned over groups of 3, 4, 5 and 6 bars; `k` is the offset of the extreme bar, `k = 2..5`.
Bullish requires **all five**:

1. bar `k` has the highest high of bars `0..k`
2. bar `k`'s low ≤ bar `k−1`'s low — the peak bar also set the reference low
3. a break **below** bar `k`'s low by the current bar or by a recent bar inside the group
4. current close back **at/above** bar `k`'s low
5. current close in the top 1/3

Bearish is the exact mirror. Condition 3 widens with group size on purpose: the 3-bar form only allows the
current bar to break, the 6-bar form allows the current plus three prior bars — a larger cluster is allowed
a longer reclaim.

## UR / DR — resistance and support as setups

Named from the level's point of view, not the trade's. **DR** = a recent swing low in an already-expanded
move, current bar closing in the top 1/3 → long. **UR** = the mirror → short. Three components, all
required:

1. **A confirmed pivot** — the extreme bar is lower than the 3 bars before it and the bars after it. The
   scan tests offsets 0 through 5, so a pivot up to 5 bars old still counts; a pivot at offset ≥ 1 is
   already confirmed by later bars, which is why it can be traded as a level instead of guessed.
2. **Expansion** — `highest(high) − lowest(low)` over the 6 bars anchored at that offset ≥ **4 ×
   ATR(20, exponential)**. This is what makes it manipulation: a move that large means stops are clustered
   at the pivot.
3. **Rejection close** on the current bar.

## Entry — a zone, never a single price

For a bullish bar the long entry sits between the **50% retracement** of the bar range (lower bound) and a
break of the bar high **+1 tick** (upper bound). Bearish mirrors it: bar low **−1 tick** to the 50%
retracement.

## Stop — three placements, no stated precedence

- 1 level beyond the EXE bar low (long) / high (short)
- the **nearest** preceding swing low (long) / swing high (short) — "immediate" in the deck means the
  closest level on the trade side of the entry zone, not the deepest one
- 1 ATR distance

`scan.py` emits all three as `stop_candidates{bar, swing, atr}` and picks one; the gate sizes **whatever
stop is actually placed**, so the logged `stop` and the logged `risk_realized` must be the same pair. Never
re-price the stop after sizing.

## Flow — when the 50 SMA is a gate and when it is decoration

Price above the 50 SMA on **the traded timeframe** = up flow, below = down flow. The first bar closing
beyond the SMA starts a count; flow has flipped only if price stays beyond it for 5 bars. A close back
through inside that window is not a flip — it is a persistence test, so one poke through the average is not
read as a regime change.

**Flow gates continuation only.** A reversal FS "can form anywhere in the chart (above or below the 50
SMA)". Rejecting a valid FS-reversal for being against flow is a bug, not caution.

## Tie-break: the level is both an LP and the 20/50 SMA

Classify by what the bar did to the level, not by which is closer:

- price **pierced beyond** the level and **closed back across it** → `FS-reversal`, flow not required
- price held on the trend side of the SMA and the FS formed on a retracement **into** the SMA, without
  piercing it → `FS-continuation`, flow and HH/HL structure both required

The pierce-and-reclaim is the discriminator because it is the definition both decks actually use.

## Three things that are not reasons to reject

- **No extra filters.** Nothing in this skill may veto a setup for being too quiet, too wide, or ugly. ATR
  appears as a *clamp* on size (`pam-risk` R2) and as one stop option — never as an entry filter.
- **Flush Up / Flush Down are exit signals**, not entry signals: a Bullish Mark Up whose range is ≥ 1.5×
  its predecessors takes long profit off the table. The 1.5× is discretionary; the deck says when in doubt
  it is not outstanding and is still a mark up bar.
- **Absence of a confirmed LP is not a rejection.** It downgrades `book` to `loose` and is recorded in
  `reason_if_rejected`-adjacent text, then the trade proceeds if R1–R8 pass.
