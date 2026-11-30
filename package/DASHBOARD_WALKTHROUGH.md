# DASHBOARD WALKTHROUGH

There is **one** dashboard: `dashboard_live/` (stdlib Python, no network, no order tool). In this package it runs
**offline** from the saved broker snapshots and the decision log shipped under `cloud/state/`; in the full repo the same
code follows origin/main every minute. Every number in every document comes from it: 34 trades (PAM 31, CAT 3),
NAV $100,000.00 -> $99,298.73 = -$701.27.

```sh
./dashboard_live/start_dashboard.sh     # then open http://127.0.0.1:8178   (./dashboard_live/stop_dashboard.sh to stop)
python3 dashboard_live/collect.py --check   # offline self-test against dashboard_live/expected.json
python3 dashboard_live/server.py --smoke    # serve on an ephemeral port, compare page + /api/state with the manifest
```

`replay.sh` runs both checks (Steps 3 and 4) and STEP 7 re-derives the same result independently from the broker's own
order history, so the dashboard cannot disagree with `docs/RESULTS_RECONCILIATION.md`.

## What each tab shows

| Tab / panel | What it shows | Source |
|---|---|---|
| Operations: hero + KPIs | NAV, net P&L after estimated fees, trades, profit factor, win rate, Sharpe on EOD NAV | snapshots + decision log |
| Operations: Results tally | NAV change = PAM + CAT + non-strategy orders + fees, with trades, wins/losses and PF per lane | the reconciliation identity |
| Operations: Risk limits | each approved limit (daily loss 2%, drawdown 5%, $35k per ticker, 200 orders a day, 100 positions) with the worst value reached and its state | `cloud/state/inputs/pam_params.csv` + NAV history |
| Operations: Trades taken | every trade with entry, stop, target, exit route, fees, net P&L, R; filter PAM / CAT | decision log + broker orders |
| Operations: Everything QCA looked at | the decision log: every scan, signal and reject, searchable, grouped by reason | decision log + scan shards |
| Operations: Ticks | each scheduled M15 tick and what it did | run shards |
| System readiness | pipeline, risk-limit switches, book flat, data feed: green/red checks | computed from the same model |
| Design | the two strategies that ran (PAM, CAT), pipelines, how the design changed, results by strategy | the same model |

## Labels that matter

* **Broker-verified**: a trade whose round trip matches the broker's own FIFO order history to the cent.
* **Estimated**: fees (`$0.99` per executed order plus the sell-side activity fee, from `pam_params.csv`), not broker-billed.
* **Non-strategy orders**: test and duplicate-close orders inside the NAV bridge, shown separately so they are never hidden in a lane.

## Honesty

34 trades in 8.5 sessions cannot prove an edge. The dashboard shows the result as it is (PF 0.55) and the risk
limits show the controls held: neither the 2% day halt nor the 5% drawdown latch was ever near.
