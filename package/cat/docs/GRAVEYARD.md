# Falsified second-strategy candidates (2026-11-23)

Before building CAT, six candidate second strategies were tested against fixed, written-down rules (primary variant and thresholds fixed before the run, a placebo for each, train/test split, fees and 1 tick of slippage). None passed. This is the process the invalidation rules of CAT come from. All code is in the P178 repo (`evaluation/orb_2026-11-23/`, `evaluation/daily_2026-11-24/`).

| # | Candidate | Data | Result | Verdict |
|---|---|---|---|---|
| 1 | PAM itself (reference) | 10 months M15, S&P 500 | strict PF 0.81, loose 0.83 | no edge; runs as proof of concept |
| 2 | Opening-range breakout, gap-direction, gap >= 1%, RVOL >= 1.5, 1.5R | Dec 2025 - Nov 2026 M15, 503 names | n 2,738, PF 0.82 (train 0.77 / test 0.88); anti-gap placebo PF 0.97 | falsified: placebo beat it |
| 3 | Exit variants of 2 (1R, 2R, EOD only) | same | PF 0.82-0.83 | not an exit problem |
| 4 | ORB reversed (fade the breakout), 3 exit styles (post-hoc) | same | PF 0.97-1.05 uncapped, test window 0.89-0.97, 50%-NAV book 0.92-0.95 | no robust edge |
| 5 | Short-term reversal (RSI2 < 10, above SMA200, 3-day hold) | 2019 - Nov 2026 daily | PF 1.03 uncapped (+$22k), 0.97 in the 50%-NAV book; placebo 0.87; yearly net -$28k to +$30k | real but sub-cost signal; not tradable |
| 6 | Overnight drift (close to next open) | same | avg -0.7bp per trade, daily Sharpe < 0.3 | costs eat it |

Caveats: today's index constituents (survivorship bias), clustered signals overstate t-stats, capacity displacement and the 200-order cap not modelled.

Why CAT is different: it cannot be backtested honestly (an LLM trained on text that contains the outcome leaks the future), so its evidence is forward only - every verdict, approved or rejected, is logged before the outcome exists, and the approved group is compared with the rejected shadow group (`docs/INVALIDATION.md`, `scripts/cat_evidence.py`).
