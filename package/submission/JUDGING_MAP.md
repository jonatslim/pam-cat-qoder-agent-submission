# Judging-criteria evidence map (P178, written 2026-11-28 during the pre-deck audit)

For the deck and the presentation: for each bucket, what we can prove, where the proof is, and the honest weak spot.
Weights are as published by the organiser (no sub-criteria were given).

## Judge's required contents (message of 2026-11-28)
Strategy explanation, risk limits, a log of trading decisions, trade fills and results, a demo (screenshots or videos) showing what worked, what failed and why; a presentation deck plus a runnable trading-agent package (system prompts as Md files are acceptable).

| Required item        | Where it is                                                                                     |
| -------------------- | ----------------------------------------------------------------------------------------------- |
| Strategy explanation | STRATEGY.md (PAM, section 16 adds CAT), CONTEST_PLAN.md, cat/README.md, cat/docs/INVALIDATION.md |
| Risk limits          | STRATEGY.md section 16 (one table, shared vs per-lane), cloud/state/inputs/pam_params.csv        |
| Log of decisions     | cloud/state/logs/DECISION_LOG.csv, cloud/state/runs/<date>/, cat/ verdicts                       |
| Fills and results    | docs/TRADE_FILLS.csv (75 fills), docs/RESULTS_RECONCILIATION.md, replay.sh STEP 7                |
| Demo                 | submission/assets/demo/ (5 screenshots), docs/DEMO_WALKTHROUGH.md                                |
| Runnable package     | dist/PAM_runnable_package_2026-11-29.zip (python3 only, offline, `bash replay.sh`, 21 PASS / 0 FAIL / 0 WARN measured in a fresh extraction, 2026-11-29)     |

## Bucket 1: Risk-adjusted return (25%): our WEAKEST
- Lead with ACCURACY against the backtest: live PF, Sharpe, win rate and reward/risk versus the pre-registered backtest prediction (strict PF 0.81, win rate 48.4%, reward/risk 0.84), each with its sample-size interval (live win rate 12/34 = 35%, 95% Wilson interval about 21% to 52%, containing 48.4%); see docs/BACKTEST_VS_LIVE.md. The prediction held within sampling noise; it was never a profit claim.
- Context (net NAV, never presented as skill): NAV $100,000.00 -> $99,298.73 = -$701.27 (-0.70%); PAM -$376.27 net (31 round trips, PF 0.68), CAT -$261.26 (3), 34 trades, PF 0.55 overall; tally is broker-exact (replay STEP 7).
- Risk taken was small: lowest NAV $99,288.75 (-0.71%), 27 orders/day at most (limit 200), largest name $34,918 (cap $35,000).
- Honest framing: a leak-free backtest found no proven edge (strict PF 0.81); 8.5 trading days and 34 trades cannot decide the edge (Florence). Argue bounded risk and honest measurement, never profit.
- Disclose: two PAM losses above the $100 planned risk (INTC -$195.93, META -$147.75) because of market-entry slippage (STRATEGY.md 16.1).

## Bucket 2: Qoder and Qoder Cloud Agent usage (30%): STRONG
- Multi-agent orchestration on QCA Forward: PAM templates pam-0-health, pam-1-relay, pam-2-lead, pam-3-executor, pam-4-report, pam-gate, pam-scan; CAT templates cat-0-lead, cat-1-reader, cat-2-reviewer, cat-3-executor (cloud/templates, cat/templates).
- Automation: cron schedules (cloud/schedules; relay, warm lead session, per-trade pam-watch session, EOD report), all paused after the contest.
- Reusable skills: pam-exe-classify, pam-log, pam-lp-levels, pam-risk, cat-catalyst-lane.
- Dashboards and reports: dashboard_live (the one dashboard, port 8178: results tally, risk limits, trades with PAM/CAT filter, decision log, readiness, design), RESULTS_RECONCILIATION.md.
- Weak spot: say plainly that the Qoder deck/package were produced by Qoder CLI agents (README) and that work was orchestrated locally; keep vendor wording to "Qoder Model Efficient".

## Bucket 3: Strategy and risk design (30%): STRONG, with honest limits
- Thesis and edge: PAM setups (UR1/DR1, FS-reversal, FS-continuation) on S&P 500, H1 levels + M15 entries; CAT news-catalyst lane; edge unproven and said so.
- Invalidation conditions: PF < 1.0 at 50 trades kill rule (CONTEST_PLAN 2.4), cat/docs/INVALIDATION.md (pause after 4 losses or a -1% NAV day, retire rule), cat/docs/GRAVEYARD.md (falsified ideas).
- Risk controls: per-name $35,000 / 40% cap, 100% NAV minus $5,000 floor, 200 orders/day, 2% daily and 5% portfolio kill switches, human override (docs/taking_control.md), event blackout, entry drift collar, close_guard (single-closer, 2026-11-28).
- Kill switches: implemented and unit-tested; never tripped live because the contest was only 8.5 trading days and losses never reached the limits (Florence's answer, 2026-11-28). Never say "unbypassable".
- Disclose: STRATEGY.md 16.1 (planned vs realised risk, R3/R8 not re-provable from sparse snapshots).

## Bucket 4: Reusability and documentation (15%): GOOD after the 2026-11-28 audit
- One-command offline replay on a fresh machine (python3 stdlib only): verified in a fresh directory, 21 PASS / 0 FAIL, final result re-derived (STEP 7), backtest-vs-live numbers regenerated (STEP 8), 149 ledger-library checks plus 13 dashboard_live checks, 51 risk-control tests, 637 unit tests in the repo.
- Provisioning your own QCA resources: RUN.md section B, build_templates.py / build_schedules.py with placeholder ids; a secrets scan of the package is clean.
- Docs: docs/LESSONS.md, docs/RISK_LIMITS_USED_VS_ALLOWED.md, docs/INVALIDATION.md, docs/DECISION_LOG_SAMPLE.md, docs/BACKTEST_VS_LIVE.md, README.md, RUN.md, PACKAGE_README.md, DASHBOARD_WALKTHROUGH.md, DEMO_WALKTHROUGH.md, CAT_LANE.md.

## Still to do (after the audit comes clean)
Deck (to be rebuilt from final results 2026-11-29, with this map as the outline; the v3 deck predates the result), then the presentation, then the final package rebuild and portal upload (portal not yet issued, deadline Mon 30 Nov 23:59 SGT).
