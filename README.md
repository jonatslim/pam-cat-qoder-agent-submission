# PAM + CAT: two paper-trading agents on Qoder Cloud Agents

Public repository: https://github.com/jonatslim/pam-cat-qoder-agent-submission

Moomoo x Qoder AI Paper Trading Agent Challenge entry. Two autonomous strategy lanes trade the S&P 500 in a moomoo paper (simulated) account, each run by a team of Qoder Cloud Agents: **PAM** (price-action setups on M15 bars with H1 and daily levels) and **CAT** (news-catalyst lane: agents read the primary text of a gapping stock and judge whether the price under-reacted). Who decides what: PAM's setup classification and sizing are deterministic scripts that the lead agent runs; the executor agent places and manages the orders; `compliance.py` clears every entry independently of any model. CAT's entry decisions are agent verdicts (a reader agent and an independent red-team reviewer, approve and reject both logged). See `package/prompts/INDEX.md`.

## Honest result (read this first)

- **Edge unproven, and we say so.** Contest window: 17-28 Nov 2026, **8.5 trading days**, **34 trades** (PAM 31, CAT 3), NAV $100,000.00 -> $99,298.73, **-$701.27 (-0.70%)**; all 34 trades together: profit factor 0.55 net of estimated fees, win rate 12/34 (35%). The strategy-only gross is -$553.49 (PAM -$299.64, CAT -$253.85); the rest of the NAV change is non-strategy test/duplicate-close orders -$63.74 and fees -$84.05 (every line re-derived from the broker's own history by `package/replay.sh`).
- **Accuracy against the leak-free backtest** (`package/docs/BACKTEST_VS_LIVE.md`): live PAM expectancy -0.117 R per trade (n=31) against the pre-registered backtest's -0.115 R (n=4,425); profit factor 0.69 vs 0.81 (PAM only). Both say "this strategy loses a little". With 31 trades this is consistency, not validation: the live confidence intervals are wide (expectancy -0.51 to +0.22 R) and contain the backtest value. We make no profit claim.
- **Risk breach to know about:** two PAM losses exceeded the planned $100 per-trade risk (INTC -$195.93, META -$147.75) because market entries filled away from the reference while the stop stayed put; $100 is a planned risk, not a hard cap (`package/STRATEGY.md` section 16.1).
- **Portfolio risk was small and never reached the limits:** lowest NAV -0.71%, at most 27 orders in a day (limit 200), largest single name $34,918 (cap $35,000). The 2% daily and 5% portfolio kill switches are implemented and unit-tested but never tripped live.

## Where to look, by judging bucket

| Bucket (weight) | Start here |
| --- | --- |
| Risk-adjusted return (25%) | [`package/docs/BACKTEST_VS_LIVE.md`](package/docs/BACKTEST_VS_LIVE.md) (accuracy vs backtest), [`package/docs/RESULTS_RECONCILIATION.md`](package/docs/RESULTS_RECONCILIATION.md) (broker-exact tally), [`package/docs/TRADE_FILLS.csv`](package/docs/TRADE_FILLS.csv) (all 75 broker fills: 34 round trips plus test and duplicate-close orders, reconciled in `RESULTS_RECONCILIATION.md`), [`package/docs/RISK_LIMITS_USED_VS_ALLOWED.md`](package/docs/RISK_LIMITS_USED_VS_ALLOWED.md) |
| Qoder and Cloud Agent usage (30%) | [`package/prompts/INDEX.md`](package/prompts/INDEX.md) (12 agents, multi-agent flow, every system prompt as Markdown), `package/cloud/templates/` and `package/cat/templates/` (deployable JSON), `package/cloud/schedules/` (cron), `package/skills/`, the deck |
| Strategy and risk design (30%) | [`package/STRATEGY.md`](package/STRATEGY.md), [`package/CONTEST_PLAN.md`](package/CONTEST_PLAN.md), [`package/CAT_LANE.md`](package/CAT_LANE.md), [`package/docs/INVALIDATION.md`](package/docs/INVALIDATION.md) and [`package/cat/docs/INVALIDATION.md`](package/cat/docs/INVALIDATION.md) (written before the first trade), [`package/docs/taking_control.md`](package/docs/taking_control.md) (human override), [`package/docs/LESSONS.md`](package/docs/LESSONS.md) |
| Reusability and documentation (15%) | [`package/RUN.md`](package/RUN.md), [`package/PACKAGE_README.md`](package/PACKAGE_README.md), `package/prompts/`, `package/skills/`, `package/cloud/*/build_*.py` (provision your own resources with placeholder ids) |

The judges' required contents, one click each:

| Required | File |
| --- | --- |
| Strategy explanation | [`package/STRATEGY.md`](package/STRATEGY.md), [`package/cat/README.md`](package/cat/README.md) |
| Risk limits | [`package/docs/RISK_LIMITS_USED_VS_ALLOWED.md`](package/docs/RISK_LIMITS_USED_VS_ALLOWED.md), [`package/cloud/state/inputs/pam_params.csv`](package/cloud/state/inputs/pam_params.csv) |
| Log of trading decisions | [`package/cloud/state/logs/DECISION_LOG.csv`](package/cloud/state/logs/DECISION_LOG.csv) (full), [`package/docs/DECISION_LOG_SAMPLE.md`](package/docs/DECISION_LOG_SAMPLE.md) (annotated sample), [`package/cloud/state/cat/`](package/cloud/state/cat/) (CAT verdicts, approved and rejected) |
| Trade fills and results | [`package/docs/TRADE_FILLS.csv`](package/docs/TRADE_FILLS.csv), [`package/docs/RESULTS_RECONCILIATION.md`](package/docs/RESULTS_RECONCILIATION.md) |
| Demo: what worked, failed, why | [`package/docs/DEMO_WALKTHROUGH.md`](package/docs/DEMO_WALKTHROUGH.md) with screenshots in `package/submission/assets/demo/`; [`package/docs/LESSONS.md`](package/docs/LESSONS.md) |
| Presentation deck (15 slides: the build, both strategies, the QCA maps, decision log, results, demo and honest feedback) | `hackathon_presentation_deck.pdf` in this folder |
| Runnable trading-agent package | [`package/`](package) (this is the package; the system prompts are `package/prompts/*.md`) |
| Where each criterion is evidenced | [`package/submission/JUDGING_MAP.md`](package/submission/JUDGING_MAP.md) |

## Quick start (offline, python3 standard library only, no account needed)

```sh
cd package
bash replay.sh
```

Re-derives the final result from the saved broker snapshots and re-runs the deterministic checks with no network and no order-placing capability (STEP 0 proves it by static grep). Expected: `hard PASS=21  FAIL=0  WARN=0` and `REPLAY OK`. Verify file integrity with `shasum -a 256 -c SHA256SUMS.txt` inside `package/`. To look at the dashboard: `./dashboard_live/start_dashboard.sh`, then open http://127.0.0.1:8178.

## What is and is not in here

- No tokens, PATs, OAuth material or Qoder resource ids (ids are `<QCA_*_ID>` placeholders; you provision your own with the `build_*.py` scripts, see `package/RUN.md`). The paper account number is shown as `<ACCOUNT_ID>` in prose; it still appears in raw evidence files, listed in `package/BUILD_MANIFEST.json` (it is a simulated-account label, not a credential).
- `replay.sh` covers the deterministic engine, the risk-control tests, the dashboard model and the results arithmetic (21 checks). The cloud runs themselves cannot be re-executed offline; what you can re-run is everything deterministic plus the saved evidence of the cloud sessions (decision log, per-tick run shards, broker snapshots, CAT verdicts).
- Provenance of the package (git commit it was built from) is in `package/BUILD_MANIFEST.json`.
