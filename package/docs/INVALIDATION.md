# Invalidation: what would prove each strategy wrong

One page for both lanes. The rules were written before the first trade (PAM: `CONTEST_PLAN.md` D4 and 2.4, 2026-11-18; CAT: `cat/docs/INVALIDATION.md`, 2026-11-23, amended 2026-11-24). They are evidence-driven, not plan-driven: a family that never reaches the sample floor is reported inconclusive, never as a pass.

| Lane | Rule (fixed in advance)                                                                                        | Fires when                                        | Status after the live run                                                    |
| ---- | -------------------------------------------------------------------------------------------------------------- | ------------------------------------------------- | ---------------------------------------------------------------------------- |
| PAM  | D4 retire rule: Profit Factor < 1.0 at n >= 50 samples (CONTEST_PLAN 2.4)                                      | per strategy family, once 50 closed trades exist  | not reached: 34 trades in total, so every family is INCONCLUSIVE, not passed |
| PAM  | Daily loss switch 2% and portfolio drawdown halt 5%                                                            | NAV down 2% on the session open, or 5% below peak | implemented and unit-tested, never tripped live (worst -0.71% from start)    |
| PAM  | Fail-closed gates: stale evidence (480 s), entry drift collar 0.5 ATR, blackout, 200 orders/day                | any check fails or evidence is missing            | fired as designed (refusals are in the decision log)                         |
| CAT  | Per trade: stop 1.5 x ATR14, thesis break (catalyst retracted or contradicted), or close of the 3rd session    | price or news breaks the written invalidation     | 3 trades; all ended at a deadline flatten, not at a thesis break or a stop   |
| CAT  | Lane retire: after 20 closed approved trades, approved PF < 1.0 or approved avg R <= rejected-shadow avg R     | n = 20 closed approved trades                     | not reached: 3 closed trades; the lane is undecided, not retired             |
| CAT  | Lane pause: 4 consecutive losses or a -1% NAV day for the lane                                                 | either condition                                  | not tripped (3 losses, entries stopped by amendment 2)                       |
| CAT  | Process, fail closed: no cited source, no thesis, no invalidation, catalyst older than 24 h, empty news result | any one                                           | 77 of 89 verdicts were rejects, most on this kind of ground                  |

## PAM: what would falsify the thesis

The thesis is that Force Strike, UR1/DR1 and FS-continuation setups at H1 liquidity levels, taken mechanically with fixed risk, have positive expectancy. It is falsified if, over enough trades, profit factor stays below 1.0 or win rate times reward/risk stays below break-even.

- Before the run, a leak-free 10-month backtest (`evaluation/backtest_2026-11-21/`) already gave strict PF 0.81, win rate 48.4%, reward/risk 0.84: no positive expectancy in any timeframe pair. PAM ran as a proof of concept chosen for sample count, and the plan said we expected about those numbers.
- Live result: PF 0.68 for PAM (31 round trips), 0.55 with CAT (34 trades, 12 wins, win rate 35%, 95% Wilson interval about 21% to 52%). The backtest win rate sits inside that interval; the live PF is below the backtest PF but 34 trades cannot separate the two (about 150 fills are needed to see a 0.25 R edge). Accuracy against the backtest, with sample-size intervals: `docs/BACKTEST_VS_LIVE.md`.
- Honest status: **not falsified, not supported**. The retire rule (PF < 1.0 at n >= 50) could not fire at n = 34. If it had run to 50 trades at the live PF it would have retired the strategy. We make no profitability claim.

## CAT: what would falsify the thesis

The thesis is that unambiguous primary-source catalysts are absorbed over days, so an agent that compares the size of the surprise with the price reaction finds under-reactions that drift. It is falsified if the approved trades do not beat the mechanical screen: approved PF < 1.0, or approved average R at or below the rejected-shadow average R, after 20 closed trades.

- It could not be backtested (an LLM trained on text containing the outcome leaks the future), so the evidence is a forward verdict log of every approve and reject.
- Six other second-strategy candidates were tested first against rules fixed in advance and none passed (`cat/docs/GRAVEYARD.md`): ORB gap-direction PF 0.82 with the anti-gap placebo at 0.97, the reversed ORB 0.97 to 1.05 with no robust edge, short-term reversal PF 1.03 with a 0.97 capped book, overnight drift -0.7 bp. That is why CAT was built the way it is.
- Live result: 3 entries, all closed at a deadline flatten, gross -$253.85. Time-flatten exits are not counted as thesis wins or losses (amendment 2), so this is **too thin to judge**: not retired, not validated.

## What is honest about the kill switches

The 2% and 5% switches, the CAT lane pause and the single-closer guard are implemented and unit-tested; the contest was too short (8.5 trading days) for a live trip and losses never reached the limits. We say "implemented, live-read, never needed", never "unbypassable".
