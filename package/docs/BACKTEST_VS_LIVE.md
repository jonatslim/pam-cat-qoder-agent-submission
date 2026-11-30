# Backtest vs live: how accurate was the prediction?

Headline for the Return bucket: not "did it make money" (it did not: NAV -701.27, all gross lines in `RESULTS_RECONCILIATION.md`), but "how close are the live results to what the leak-free backtest predicted, and why". Regenerate every number below with `python3 scripts/backtest_vs_live_accuracy.py` (offline, stdlib, seed 20261130, `--selftest` checks it; `--markdown` prints these tables).

## 1. Answer in one paragraph

On the primary metric, expectancy per trade, the live PAM result (-0.117R, n=31) is almost identical to the backtest's prediction (-0.115R, n=4,425). Profit factor (0.69 vs 0.81), per-trade Sharpe (-0.146 vs -0.113) and the loss itself are all in the direction and range the backtest predicts. The win rate (35.5% vs 48.4%) and reward/risk (1.25 vs 0.84) are individually off, in offsetting directions, and the mechanism is traced in section 5. With 31 trades none of this proves the backtest accurate; it shows only that the live book is **consistent with** a mildly negative-expectancy strategy and gives **no evidence of an edge**. The prediction was "this strategy loses a little"; the live result lost a little.

## 2. Headline accuracy table (PAM only, 31 round trips, strict-book backtest)

| metric               | backtest | live PAM n=31 | live 95% CI (day-cluster) | live 95% CI (iid) | bt inside CI? |
| -------------------- | -------: | ------------: | ------------------------- | ----------------- | ------------- |
| expectancy (R)       |   -0.115 |        -0.117 | -0.507 .. +0.220          | -0.398 .. +0.159  | yes / yes     |
| profit factor        |     0.81 |          0.69 | 0.29 .. 2.84              | 0.23 .. 1.66      | yes / yes     |
| win rate             |    0.484 |         0.355 | 0.156 .. 0.600            | 0.211 .. 0.531    | yes / yes     |
| reward/risk (payoff) |     0.84 |          1.25 | 0.83 .. 2.26              | 0.67 .. 2.15      | yes / yes     |
| per-trade Sharpe     |   -0.113 |        -0.146 | -0.511 .. +0.398          | -0.555 .. +0.201  | yes / yes     |

Backtest column = strict book, same universe (S&P 500), same timeframe (M15 signal, H1 + daily levels), 2026-01-02..11-20, `evaluation/backtest_2026-11-21/expected.json`. "Day-cluster" resamples whole trading days (live trades on one day are correlated: GOOG/GOOGL, LOW, V), so it is the honest interval; "iid" resamples trades (win rate: Wilson interval). Live R = (gross P&L - 2 x $1.031 fee) / intended risk ($100) so it is the same unit as the backtest R. Which backtest matches which live set: PAM-only is compared with the **strict** book (29 of 31 PAM trades were strict; META and WMT on 11-18 were loose-book, and the loose book's numbers, PF 0.83, are close anyway). The 3 CAT trades are a different strategy (catalyst drift, bigger risk) and have no backtest; they are shown only in the all-34 row.

| set              |  n | days | gross$ | net$ |   E[R] |   PF |   win | payoff | Sharpe |
| ---------------- | -: | ---: | -----: | ---: | -----: | ---: | ----: | -----: | -----: |
| PAM only         | 31 |    5 |   -300 | -364 | -0.117 | 0.69 | 35.5% |   1.25 | -0.146 |
| All 34 (PAM+CAT) | 34 |    6 |   -553 | -624 | -0.138 | 0.63 | 35.3% |   1.15 | -0.178 |
| PAM ex imputed   | 29 |    5 |   -263 | -323 | -0.111 | 0.71 | 34.5% |   1.35 | -0.134 |

PAM gross is -299.64 and CAT -253.85, both tying to `RESULTS_RECONCILIATION.md` (the script asserts this). Net here subtracts fees only on the strategy round trips; the reconciliation's -84.05 fee line also covers test/probe orders.

## 3. Method

1. **Predicted** values: strict book from `expected.json` (n=4,425; SL/TP-only exits; $100 risk at the stop; fees and 1 tick per side). Its per-trade sd of R is recovered as |E[R] / Sharpe| = 1.016 (the raw backtest trade list is not committed, so only summary moments exist).
2. **Actual** values: round trips rebuilt FIFO from `docs/TRADE_FILLS.csv` (broker fills; TEST orders excluded). NEM and PSX have no entry fill in the retained history; they are carried at the reconciliation's log values (-40.60, +3.78) and flagged as imputed. Intended risk comes from the decision log (100 for PAM; the log value for CAT).
3. **Uncertainty**: Wilson 95% interval for the win rate; seeded percentile bootstrap (10,000 resamples) for PF, payoff, E[R], Sharpe, once iid and once resampling whole days (the number to trust).
4. **Two-sample tests** (a review by HungerG pointed out that "backtest value inside the live CI" is failure to reject, not confirmation, and that the backtest is itself an estimate): the difference in E[R] is tested with the live SE and the backtest SE combined; the win rate is tested against the backtest rate. An equivalence check (TOST-style: the 90% CI of live E[R] lies within backtest +-0.25R) says whether similarity is actually *shown*.
5. **Decisive n**: trades for 80% power at 5% two-sided, n = ((1.96 + 0.84) x sd / delta)^2, with the observed live sd.

| set              | z E[R] vs bt |    p | z win vs bt |    p | 90% CI E[R] (TOST) | equiv +-0.25R? | n for 0.25R | n for observed gap |
| ---------------- | -----------: | ---: | ----------: | ---: | ------------------ | -------------- | ----------: | -----------------: |
| PAM only         |        -0.02 | 0.99 |       -1.44 | 0.15 | -0.35 .. 0.12      | yes            |          81 |    >10000 (gap ~0) |
| All 34 (PAM+CAT) |        -0.17 | 0.87 |       -1.53 | 0.13 | -0.36 .. 0.08      | yes            |          76 |               9130 |
| PAM ex imputed   |        +0.02 | 0.98 |       -1.50 | 0.13 | -0.36 .. 0.14      | no             |          86 |    >10000 (gap ~0) |

Reading: neither E[R] nor win rate differs significantly from the backtest (p 0.99 and 0.15). At +-0.25R the equivalence is shown on PAM only and all-34 but not once the two imputed trades are dropped (its 90% CI upper edge 0.14 is just past the +0.135 limit), i.e. it is borderline, not established. Detecting a 0.25R difference needs about 80 to 90 trades, 2.6x the sample we have; telling an edge of 0.115R from zero needs roughly 612 trades.

## 4. Is 31 trades enough to call the prediction accurate? Sampling band

If the backtest were exactly true, a sample of 25 or 50 trades would still scatter this widely (5th to 95th percentile of bootstrapped samples from the backtest):

| metric   | n=25 band      | n=50 band      |  live | status      |
| -------- | -------------- | -------------- | ----: | ----------- |
| E[R]     | -0.45 .. +0.21 | -0.33 .. +0.13 | -0.12 | inside both |
| PF       | 0.39 .. 1.64   | 0.50 .. 1.39   |  0.69 | inside both |
| win rate | 0.32 .. 0.64   | 0.38 .. 0.60   |  0.35 | outside one |
| payoff   | 0.72 .. 0.99   | 0.75 .. 0.94   |  1.25 | outside one |
| Sharpe   | -0.49 .. +0.21 | -0.35 .. +0.13 | -0.15 | inside both |

E[R], PF and Sharpe sit inside the band at both sizes. Win rate (0.355) and payoff (1.25) are at or past an edge of the band. The backtest-sampling band is drawn iid from 10.5 months; the 31 live trades are one 5-day regime slice, so the real band is wider than shown.

## 5. Why they match (E[R]) and why they do not (win rate / payoff)

Costs and execution, quantified where the data allows:

| exit             | trades |  net$ | mean R |
| ---------------- | -----: | ----: | -----: |
| target           |      9 |  +781 |  +0.87 |
| stop             |     21 | -1105 |  -0.53 |
| flatten/deadline |      1 |   -39 |  -0.39 |

- **Fees**: realized fees on the 31 PAM trades are 63.92 (2.06 per trade, 0.02R). The backtest's cost schedule charges 116.32 on the same trades (fees 0.99 x 2, share fee, 1 tick per side); so the backtest was, if anything, harsher on costs than live. Recomputing live with entry slippage removed and the backtest cost schedule applied gives PF 0.71 and E[R] -0.115: costs do not explain the gap in either direction.
- **Slippage**: measured entry slippage against the planned entry is +58.31 adverse over the 24 trades that have a logged plan (a larger total of about 150 has been quoted elsewhere; this script measures entry slippage only and could not reproduce that figure, the difference is exits and unmatched trades, not verified). Per-share it is small compared with the backtest's 1-tick-per-side assumption.
- **Fill model (the likely cause of the win-rate / payoff split)**: the backtest enters at the next bar's open with the original bar stop; live enters by market order a few minutes later. The risk actually at stake at the fill (distance to the planned stop times shares) was a median **0.41x** the intended $100 (mean 0.47x; 15 of 23 matched trades below 0.5x; none above 1.1x). So live stops sit much closer to the actual entry than the backtest assumed. Tighter effective stops give a lower win rate and smaller average losses: live avg loss -0.58R vs -1.07R backtest, live win 35.5% vs 48.4%, and (since targets stay put) a larger reward/risk. These offset to give the same E[R]. This is a mechanism that fits the data, not a proven cause: with n=31 the win-rate gap itself is not significant (p 0.15).
- **Entries above planned risk (INTC, META)**: not confirmed. META's matched row shows realized risk 80 vs 100; INTC has no matched log row, so it is unverified. No matched trade was above 1.1x.
- **Exit rules**: backtest exits by SL or TP only. Live PAM exits were 9 targets, 21 stops and 1 deadline flatten (NFLX), so the exit-rule mismatch touches only 1 of 31 trades; most "flatten" labels in the decision log are stop closes.
- **Regime / short window**: 5 trading days (11-18, 20, 23, 24, 27), one market regime, several same-day correlated entries; the day-cluster interval is about 2x as wide in PF as the iid one. A backtest negative every month vs a 5-day sample cannot be told apart.
- **CAT excluded**: -253.85 gross over 3 trades, different thesis and sizing; including it moves E[R] to -0.138 and PF to 0.63 (row 2 of the table).
- **Missing legs (NEM, PSX)**: carried at log values. Setting both to -1R / +2R moves E[R] to -0.169 / +0.025 and PF to 0.60 / 1.07, so the two imputed trades can swing the conclusion about 0.1R; they are the largest data uncertainty.
- **Survivor/selection and capacity**: the backtest is uncapped (about 20 strict trades per day); live is capacity-limited, with blackouts, a cash buffer and an order cap, so live takes a different subset of signals.

## 6. Limits (what this does not show)

- n=31 PAM trades on 5 days: the equivalence test is borderline and the sample is about a third of what a decisive 0.25R test needs.
- The backtest raw trades are not committed, so sd(R) is recovered from two moments and the sampling band is the stored one.
- R for live is on the intended $100; because the risk at the fill was about 0.4x that, losses per dollar actually at stake were closer to -1R, so another definition of R would show live as relatively worse. A per-realized-risk comparison was not computed.
- Trades are not independent; the bootstrap is a diagnostic, not a guarantee. PF and per-trade Sharpe percentile intervals are unreliable at this n (ratio and skew); E[R] is the primary metric because PF, win rate and payoff are algebraically linked to it, so the five rows are not five independent confirmations.
- Annualised Sharpe is not reported: 5 trading days, capacity-limited; the backtest's -6.6 daily annualised value is uncapped and not comparable.
- Paper fills are not live fills.
- The existing `scripts/backtest_vs_live.py` (decision-log band check, different method) is untouched; this analysis lives in `scripts/backtest_vs_live_accuracy.py`.

## 7. Conclusion

The live paper results are consistent with the backtest's prediction on expectancy (-0.117R vs -0.115R), profit factor and Sharpe, and differ in the win-rate / payoff split, probably because market entries after the signal left stops much closer than planned. This is an honest agreement of a loss with a predicted loss. It validates that the backtest was not badly miscalibrated on E[R] within the noise of 31 trades; it is not evidence of skill or of an edge, and the pre-registered reading stays: no proven edge.
