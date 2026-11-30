# P178 demo: what worked, what failed, and why

Screenshots are in `submission/assets/demo/` (shipped in the package); numbers are the final broker-verified ones in `docs/RESULTS_RECONCILIATION.md`, fills in `docs/TRADE_FILLS.csv`, every decision in `cloud/state/logs/DECISION_LOG.csv`.

| screenshot | shows |
|---|---|
| `live_dashboard_full.png` | Operations: NAV $99,299 (-0.70%), 34 closed trades, PF 0.55, win rate 35%, per-setup P&L, every trade with entry, stop, target, exit route and R |
| `live_dashboard_readiness.png` | Readiness: pipeline, risk limits (daily 2% and drawdown 5% switches, never tripped), book flat, data feed |
| `live_dashboard_design.png` | The design system of the dashboard |

## What worked
- **The pipeline ran end to end, unattended, on Qoder Cloud Agents**: relay, scan, gate, executor, per-trade watcher, report, with every decision (rejects included) logged. 34 trades, 75 broker fills, all re-derived from the broker's own order history; the tally closes to the cent (-$701.27 = PAM -$299.64 + CAT -$253.85 + test orders -$63.74 + fees -$84.05).
- **Risk controls held**: per-trade risk $100 (R1-R8), the largest single name $34,918 stayed under every reading of the 40% cap, the most orders in one quota day was 27 of 200, the book was flat at the end, no kill switch was ever needed (worst drawdown from peak -0.74% against the 5% halt, the 2% daily limit never approached).
- **Fail-closed gates refused the right things**: the event blackout refused Agilent, HPE and Dollar Tree on 24 Nov (earnings gaps); the CAT lane rejected 77 of its 89 verdicts (no unambiguous primary-source catalyst, or already priced in).
- **Evidence discipline**: the backtest expectation (PF 0.81) was written down before trading and no edge is claimed.

## What failed, and why
- **No edge in the window**: PF 0.55 over 34 trades (PAM alone 0.68). FS-reversal, the largest family, lost $428.78 on 21 trades. 8.5 trading days and 34 trades cannot prove or disprove an edge (about 150 fills are needed to see a 0.25 R edge), so the result is stated as undecidable, not as proof either way.
- **Few trades early**: until 20 Nov the compliance gate produced no `strict`-book entry; the only earlier fills were two loose-book entries on 18 Nov (WMT, META), so the strict pipeline's first live entries came late; limit entries mostly filled only when price failed to continue, so entry was changed to market.
- **Stops often hit first**: of 34 trades, 21 ended at a stop, 9 at a target and 4 at a deadline flatten. Market entries filled with drift, which is why `entry_max_drift_atr` and an adverse-drift gate were added late.
- **Coordination defect (DELL, 20 Nov, -$4.99)**: the reconcile path and the pam-watch session both sold the same stop; the fix is `scripts/close_guard.py`, a deterministic check every closing order must pass.
- **Operational limits**: one executor looped 17 minutes (now a 240 s guard); a lead's tail (10-18 min) made the relay skip ticks; some ticks hit the 30-minute context deadline.
- **CAT** (second strategy, `cat/`): 3 entries on 23 Nov (TSLA, CRWD, NVDA), all closed by the 25 Nov deadline flatten, gross -$253.85; its entries stopped after 24 Nov 12:00 ET by design (amendment 2). Too thin to judge the thesis.
