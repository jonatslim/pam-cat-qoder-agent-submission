---
name: pam-lp-levels
description: Identify liquidity-pool (LP) levels on a higher timeframe, decide whether price is at or near one, and name the resulting setup. Use when arguing confluence, when a log row needs book=strict or loose, and when a rejection cites a level.
---

# LP levels and the confluence layer

The scan gives signals. LP levels say whether a signal is *at* the place market makers hunt stops. This
skill exists so a log row can say "rejected because the close pierced and stayed below the $36.75 LP" in
the course's vocabulary instead of "looked weak".

## What an LP is

A horizontal price level created by a **swing high or swing low that has not been breached** within the
lookback window. Practically: keep the levels price has not taken out yet, drop the ones it has. Old levels
stay live — a 2018 low was still being traded off in late 2020 — so the lookback is long by design.

A structure counts as **distinct** when it has a clear force top/bottom and can be checked for majority
flush. Distinctness is why UR/DR demands 4 × ATR of expansion; the higher the timeframe, the more distinct
the structure, and the higher the probability.

Reference windows the course actually trades: **1 year 2 days** (fall back to 1 year 1 day) and **4 years
1 week**. Our scans run M15, so the LP anchor comes from a longer series than the signal bar — an H1 or
daily swing, never the same 6 bars that produced the signal.

## Forced tops and forced bottoms — the precise rule

- **Forced double top** — price **pierces above** a prior LP and **closes back at or below** it.
- **Forced double bottom** — price **pierces below** a prior LP and **closes back at or above** it.

This is geometrically the same shape as a bearish/bullish Force Strike. The difference is **where the
reference level comes from**: FS derives it from the extreme bar of a 3–6 bar group, a forced top/bottom
derives it from an older LP. `FS at an LP` is therefore the confluence the context pillar asks for, and it
is the reason a raw scan is not the whole strategy.

## Reversal vs continuation — the level decides

| | Force Reversal | Force Continuation |
|---|---|---|
| The level | an **LP** (unbreached swing high/low) | the **20 or 50 SMA** |
| Flow requirement | **none** — anywhere in the chart | required: above 50 SMA for longs, below for shorts |
| Trend requirement | none stated | required: HH/HL (or LH/LL) structure |
| Who gets trapped | breakout traders at the LP | short-term/swing traders at the SMA |

## Why a rejection at a level points the other way

Accumulation is the process where the MM manipulates the public into selling *to him* before obvious buying;
distribution is the mirror. The inversion principle is the actual trade logic: maximum **public demand**
leaves his book net **short** → incentive for price down; maximum **public supply** leaves it net **long** →
incentive for price up. Crowd positioning at a level is fuel for the **opposite** move, never confirmation
of the move. This is why we buy the reclaim of a swept low and do not chase a break.

## "Near" an LP

The deck is explicit that this part "is both an art and science", so state the tolerance instead of
fudging it: treat price as at/near a level when the bar's **range** intersects it, or when the close is
within **1 ATR(20)** of it. Record which one it was, and the level's own number, in the reason text. Never
average two levels into one.

## What confirms a level, and what does not

`scripts/scan.py` looks back 6 bars, so **the scanner cannot confirm an LP confluence** - a real level is
usually far older than six bars. `scripts/lp_verify.py` (N113/A) is the only thing in the pipeline that may
answer yes, and the scan stage runs it: pull 250 daily and 370 H1 bars per candidate name, let the harness
write the answers, then `python3 scripts/lp_verify.py --candidates <file> --out <file>` reads them through
`scan_slice`'s own harvest path. Its rule:

- 3-bar pivots (strictly beyond the pivot on both sides), swing lows for a long and swing highs for a
  short, tested on daily and on H1;
- a level is live only while no later bar printed beyond it, **including the still-forming bar** - that one
  clause is what the prose version kept missing, first reporting false confluence on AMD and SNDK by
  dropping it, then flipping to "no live level" for all five names;
- near means the signal bar's range intersects the level, or its close sits within 1 x ATR20(M15); the
  answer records which clause fired, the level, its frame and the distance in ATR;
- ties go to the higher frame, so `lp_source` says `daily` when both frames are equally close.

- A setup the script did not answer on is logged `book: loose`, never `strict`.
- **`loose` is a label, not a veto.** Since Florence's D3 amendment of 2026-11-20 the loose book trades
  (`books_allowed = strict|loose` in `pam_params.csv`), so an absent LP downgrades the row and the trade
  proceeds on R1–R8 and the economics. `strict` exists so the two books can be compared in
  `scripts/book_compare.py`; writing it without a verified level breaks the comparison, not the risk rules.
- Do not invent, infer, or round a level to make a trade look like a confluence. A fabricated level is
  worse than a missing one, because it survives into the decision log that the judges read.
- `FS-continuation` needs the 20/50 SMA test, which the scanner can do; the LP side is the script's.
