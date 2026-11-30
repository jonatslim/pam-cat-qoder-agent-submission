# 178_study_moomoo_qoder_pam

PAM (Price Action Manipulation) traded autonomously on the S&P 500 with moomoo paper account
`<ACCOUNT_ID>`, orchestrated through Qoder cloud agents — entry for the **Moomoo x Qoder AI Paper
Trading Agent Challenge** (trading 17–28 Nov 2026, submission due 30 Nov 2026 23:59 SGT,
finalists 8 Dec 2026).

## The system in one paragraph

> Expectation, stated up front: a leak-free 10-month backtest of this M15/H1 setup has profit factor 0.81 (strict book), win rate 48.4%, reward/risk 0.84 — no positive expectancy in any timeframe pair we tested. It runs as a proof of concept, chosen for sample count inside the 8.5-trading-day contest, not for profit. `scripts/backtest_vs_live.py` tracks live results against those numbers; see CONTEST_PLAN §2.7.

Three setup families from the PAM course — **UR1/DR1** (majority-flush reversal out of a
sideways structure), **FS-reversal** (Force Strike at a liquidity-pool level) and
**FS-continuation** (Force Strike at the 20/50 SMA in a flow-aligned trend) — are scanned
daily across **503 S&P 500 constituents** on **H1** (levels) and **M15** (entries). Every
qualifying setup is taken (D9: no curation); risk is capped at **$100 per bullet** (PAM; the CAT news lane uses $250, everything else shared, see STRATEGY.md §16) under rule
set **R1–R8**; capacity **displaces rather than vetoes**. A QCA Forward template team
(scan → classify → gate → executor → report) runs the trade loop in the cloud on cron
schedules; every fire clones the repo, works under `cloud/state/runs/`, and pushes to git so
no state depends on the ephemeral sandbox.

**Second strategy lane - CAT (added 2026-11-23).** Beside PAM runs CAT, an LLM-agent catalyst lane on the same account: a mechanical screen (S&P 500, |gap| >= 5% and volume ratio >= 2 at launch, relaxed to 3% and 1.5 on 24 Nov), a reader agent that cites the primary news, an adversarial reviewer agent, and PAM's own gate and executor for any approved trade (so quota, per-name cap, kill switches and override are shared). Own book cap 50% of NAV, <= 5 names. It cannot be backtested honestly (LLM look-ahead), so its evidence is a forward verdict log of every approve AND reject. Full description: [`CAT_LANE.md`](CAT_LANE.md); code, templates, skills and docs: **`cat/`** in this repo. It placed 3 entries (23 Nov: TSLA, CRWD, NVDA; gross -$253.85) and stopped entering after 24 Nov 12:00 ET by Florence's amendment 2. Six other second-strategy candidates were tested and rejected first (record in `cat/docs/GRAVEYARD.md`).

## Repo layout

| Path | What it is |
|---|---|
| `cat/` | The CAT lane itself (merged in from the former `cat_catalyst_lane` repo with its history): `README.md` thesis, `docs/` (INVALIDATION, RUNBOOK, GRAVEYARD, EVIDENCE, EXITS, IMPROVEMENTS), `scripts/`, `templates/`, `skills/cat-catalyst-lane`, `prompts/`, `schemas/`, `dashboard/` |
| `CAT_LANE.md` | Pointer doc for the second strategy lane (CAT): how it plugs into PAM's gate/executor/audit, where its records land (`cloud/state/cat/**`) |
| `CONTEST_PLAN.md` | Contest adaptations and pre-commitments: constraints (§0), locked decisions D1–D9 (§1), sizing rule set R1–R8 (§2.1), feasibility math (§2.4), submission map (§3), decision-log schema (§4), the full QCA Forward deployment blueprint (§5) |
| `STRATEGY.md` | The strategy itself, extracted from the course decks/scripts — EXE bars, Force Strike, UR/DR, LP levels, majority flush, sizing formulas, and the open defects |
| `NOTES.md` | Session notes — probe evidence, measured API behavior, decision rationale |
| `PENDING.md` | Living task list with stable reference numbers (`N##` must-do, `O##` optional) |
| `cloud/` | QCA Forward probe bodies (`*_probe.json`), the pinned universe (`cloud/universe/sp500_moomoo.csv`, 503 rows), and `cloud/state/` — **the only path a cloud run may write** (`inputs/` Mac→cloud, `runs/<et_session_date>/<hhmm>_*` per-fire output, `logs/DECISION_LOG.csv`) |
| `docs/` | Operator-facing HOW-TOs and judge-facing results docs at the repo root: `taking_control.md` (the N50 override + the N96 order audit), [`BACKTEST_VS_LIVE.md`](docs/BACKTEST_VS_LIVE.md) (live accuracy against the backtest, with sample-size intervals), [`LESSONS.md`](docs/LESSONS.md) (what worked, what failed, why), [`RISK_LIMITS_USED_VS_ALLOWED.md`](docs/RISK_LIMITS_USED_VS_ALLOWED.md) (every limit, allowed versus peak used), [`INVALIDATION.md`](docs/INVALIDATION.md) (what would falsify PAM and CAT, and the status), [`DECISION_LOG_SAMPLE.md`](docs/DECISION_LOG_SAMPLE.md) (ten readable decision rows), `RESULTS_RECONCILIATION.md`, `DEMO_WALKTHROUGH.md`. Distinct from `packaging/docs/`, which the packager ships |
| `scripts/` | The deterministic engine: `scan.py`, `sizing.py`, `compliance.py`, `risk_state.py`, `capacity.py`, `lp_verify.py`, `book_compare.py`, `scan_slice.py`, `pam_ledger.py` (the fold contract), `p178_override.sh` + `override_state.py` (N50 human override), `order_audit.py` (N96 broker-vs-approval reconciliation), `ledger_stats.py` (the shared section-4 reader and statistics), `fetch_inputs.py` and `frozen_baseline_fetch.py` (evaluation quotes), `build_package.py`, `pam_state.sh`, plus the `test_*.py` suites |
| `evaluation/` | The frozen-cohort protocol (`protocol.json`), timestamped baseline quotes (`inputs/`) and the cohort universe snapshot (`universe/`), rendered offline by the dashboard's FROZEN-BASELINE RACE |
| `submission/` | The submission deck (`PAM_submission_deck_v3.pptx` (22 slides) is the 2026-11-20 build and predates the result: **deck to be rebuilt from final results 2026-11-29**; `PAM_submission_deck.pptx` 14 slides and `PAM_submission_story_v2.pptx` 20 slides are earlier drafts kept as history), the `build_deck*.py` generators, `assets/`, `previews/` and `DECK_EVIDENCE.md` (every slide's claims with their sources) |
| `dashboard_live/` | the one dashboard (localhost:8178; `collect.py --check`, `server.py --smoke`, `expected.json` = canonical result numbers) |
| `skills/` | The four reusable PAM skills (`pam-risk`, `pam-exe-classify`, `pam-lp-levels`, `pam-log`) as `SKILL.md` sources that are uploaded to QCA |
| `packaging/` | `replay.sh` — the offline, no-network, no-credential replay a judge can run — plus `docs/` (RUN.md, DASHBOARD_WALKTHROUGH.md, PACKAGE_README.md) that `scripts/build_package.py` ships |
| `telegram-bridge/` | The operator notification bridge (Cloudflare Worker source + the QCA chat-template bodies) |
| `tools/` | Local helpers that are not on the trading path (`qoder-skills`) |
| `build/`, `_temp/`, `dist/` | Scratch and per-run artifacts (raw fetched MCP responses, staged packages, worker logs, the built ZIP + its `.sha256` sidecar). `dist/` is output, not evidence — one command rebuilds it; not tracked. Not evidence unless they land in `evaluation/` or `cloud/state/` |

## Taking control (N50 / N96)

```bash
scripts/p178_override.sh status
```

One command halts entries, flattens the book, hands trading over to a human, or resumes the
automation, by committing `cloud/state/risk/override.json` to `origin/main` — the same git bus the
cloud runs read, so a pause cannot live only inside one sandbox. `halt`/`flatten`/`manual` can only
make the system **more** conservative: they never block an exit, never cancel a stop, and never skip
the 15:45 ET flatten or the kill switches. `scripts/order_audit.py` (N96) reconciles every broker
order against the approvals in git and sets a `halt` itself if it finds one it cannot account for.
Full HOW-TO, latencies, fail-closed rules and drills: **[`docs/taking_control.md`](docs/taking_control.md)**.

`compliance.py` reads `override.json` (a `halt` blocks entries, a corrupt file fails closed, and the exit and report paths are never blocked); this is covered by the `compliance.py --selftest` and `test_override.py` suites. `status` prints whether the override is armed by inspecting `origin/main`'s `compliance.py`, not by trusting a doc. The enforcement drills (N96/N102/N123/N124) were not run live: the contest ended before a switch fired.

## Regenerating the deck

```bash
python3 submission/build_deck_v3.py   # requires python-pptx; writes submission/PAM_submission_deck_v3.pptx (evidence per slide: submission/DECK_EVIDENCE.md)
```

All deck content is sourced from `CONTEST_PLAN.md` / `STRATEGY.md` / `PENDING.md` as of
2026-11-18 (v3 evidence refreshed in `DECK_EVIDENCE.md`) — edit those (or the script) and re-run; the pptx is fully editable output, not
a hand-maintained artifact.

## Final result (contest ended Fri 2026-11-27 13:00 ET)

**Accuracy first.** The headline measure is how well the live run matched the pre-registered backtest prediction (strict book: PF 0.81, win rate 48.4%, reward/risk 0.84), not the P&L. Live: PF 0.55 net of fees over 34 trades (PAM alone 0.68), win rate 12/34 = 35% (95% Wilson interval about 21% to 52%, which contains the backtest 48.4%). With 34 trades the live and backtest numbers cannot be told apart statistically; live PF, Sharpe, win rate and reward/risk against the backtest, each with its sample-size interval, are in [`docs/BACKTEST_VS_LIVE.md`](docs/BACKTEST_VS_LIVE.md). Net NAV is context only, never presented as skill.

NAV $100,000.00 -> $99,298.73 = **-$701.27** (broker, exact): PAM gross -$299.64 (31 round trips), CAT gross -$253.85 (3), non-strategy orders -$63.74 (SPXW pipeline test, DELL double close, AAPL probes), fees -$84.05 (measured rate $1.03 per filled order). Net of fees, 34 trades, 12 wins, PF 0.55 (PAM alone 11 wins, PF 0.68). The sample (8.5 trading days, 34 trades) cannot prove or disprove an edge; the pre-registered backtest expectation was PF 0.81, so no profitability is claimed. Full tally and verification: `docs/RESULTS_RECONCILIATION.md`.

## Operational quick facts

- **Account:** `<ACCOUNT_ID>` (US paper, started at $100,000.00; final NAV **$99,298.73**, book flat, -$701.27 — the tally is `docs/RESULTS_RECONCILIATION.md`, regenerate with `python3 scripts/reconcile_results.py`). Hard-pinned
  in code — `sim_trade_account_list` returns 8 accounts and an unqualified order can land on
  the wrong one and still report success.
- **Execution family:** `sim_trade_*` only; never `trading_order_*` (that is the real margin
  account — denied on every template).
- **Sessions:** regular hours only, **22:30–05:00 (+1d) SGT** (09:30–16:00 ET; offset fixed
  **+13** all season). Contest length **8.5 trading days**; sessions in the window: 17 (pipeline test only), 18, 19, 20, 23, 24, 25, 27 Nov. **26 Nov closed**
  (Thanksgiving), **27 Nov half day**, **25 Nov early-flatten** (entries stop 02:00 SGT
  26 Nov, flat by 02:45).
- **Flatten deadline:** the 15:45 ET flatten (04:45 SGT) is the rule on **special sessions** (25 Nov early flatten 13:45 ET, 27 Nov half day 12:45 ET) and whenever `hold_overnight = 0` in `pam_params.csv`. Since Florence's 2026-11-20 switch `hold_overnight = 1`, so on ordinary sessions positions are **carried overnight to their stop or target** (entries run to the regular close: the last M15 bar, labelled 15:45, covers 15:45-15:59, so entries are allowed through 15:59 ET; two entries, LOW 23 Nov and DASH 24 Nov, opened after 15:30 and are valid under this rule). The `entry_window_end_et` 1530 and `close_out_et` 1545 rows in `pam_params.csv` are dormant while `hold_overnight = 1`. The deadline was never the 16:00 close, because after-hours accepts limit orders only and a stranded exit has no recovery (no Reset Cards). The contest ended with the book flat.
- **Universe:** `cloud/universe/sp500_moomoo.csv` (503 rows; moomoo symbol is literally
  `"US." + ticker`, dot preserved — `US.BRK.B` works, `US.BRKB` does not). REIT
  orderability was tested (N8, N57): the order API rejects 25 ETF-flagged REITs on this account (`ret_code -5`) although the quote APIs resolve them, so the live scan universe is the 478 orderable names (`cloud/universe/untradeable_2026-11-19.csv`); the pinned list stays at 503.
- **Order size:** whole shares only — `SIZE = floor($100 / |ENTRY − STOP|)`, log the
  realized risk (R4/R5).
- **Order ceiling:** 200 executed orders/day ≈ 100 round trips; target ≤ 90 bullets/day.
- **Calendar/blackout gate:** hard-coded from committed CSVs — the MCP's economic calendar
  tools return an empty list / keyword-only results (measured), so they cannot be trusted
  to supply the table.

## Cloud (QCA Forward) — how a run works

1. A Schedule fires (SGT cron, `trigger_policy.timezone: "Asia/Singapore"` — required, no
   default) → a fresh sandbox (nothing survives between fires).
2. The template clones this repo (GitHub PAT via vault `environment_variable`, **Basic**
   auth header — the Bearer form fails silently), reads `cloud/state/inputs/`, runs the
   scan/gate/order loop, writes only under `cloud/state/runs/<et_session_date>/<hhmm>_*`.
3. Every fire ends with a `git push`. The clone-add-commit-push sequence must run as **one
   shell script** — sandbox Bash calls share no state — and `git add` must be explicit
   (`commit --all` skips untracked files and still "succeeds").
4. The decision log (`cloud/state/logs/DECISION_LOG.csv`) gets one row per evaluation,
   rejects included; join keys are normalized (moomoo readback returns bare `AAPL`, not
   `US.AAPL`).

Key resource ids (Forward scope): environment `<QCA_ENVIRONMENT_ID>`, moomoo vault
`<QCA_VAULT_ID>` (self-refreshing `mcp_oauth` — do not delete), probe template
`<QCA_TEMPLATE_ID>` (`cloud/forward_template_probe.json` is its proven body).
Full resource map and still-unverified items: `CONTEST_PLAN.md` §5.

## Scoring → artifact map

| Bucket | Artifact |
|---|---|
| Risk-adjusted return 25% | accuracy against the backtest first (`docs/BACKTEST_VS_LIVE.md`: live PF, Sharpe, win rate, reward/risk with sample-size intervals), then fills + per-strategy PF/expectancy/max-DD from the decision log; net NAV -$701.27 is context, not skill |
| Qoder/QCA usage 30% | the Forward stack itself (templates, skills, schedules, per-fire git); CAT adds a coordinator + reader/reviewer/executor agent team (`cat-*` templates, `cat-catalyst-lane` skill, `cat-tick` schedule) |
| Strategy + risk design 30% | `STRATEGY.md` + R1–R8 + the `pam-risk` skill/gate; CAT adds a written thesis, invalidation rules and a fail-closed process gate (`CAT_LANE.md`) |
| Reusability & docs 15% | this README, the deck, the decision log, reusable agent templates; the `cat-catalyst-lane` skill is a template for adding a strategy lane to an existing account |

## Frozen baseline evaluation

`evaluation/protocol.json` freezes the judged cohort (sessions 2026-11-20 → 27) and hashes the
exact version of every script under evaluation; later changes are recorded as amendments, never
silently absorbed. After every close the EOD run calls
`python3 scripts/frozen_baseline_fetch.py --date <ET session> --from-dir <saved MCP answers>`,
which decides what that session owes (SPY daily + M15 bars for every symbol that actually traded),
ingests the raw `quote_history_kline` responses through `scripts/fetch_inputs.py` into
`fetched_at`-stamped CSVs under `evaluation/inputs/`, and appends one journal line per file with
`session_state` — `live` means the bar was still streaming when it was captured, so its close is
provisional and **the session stays owed** until a `closed` capture is journaled (that is why the
post-flatten run needs no `--force`; `--force` only re-does settled work, and a journal row predating
the `session_state` field counts as unknown, hence owed too). Settledness is read from moomoo's own
`settle_price` marker, which outranks our clock: measured 2026-11-19, the response written at 20:17:17Z
carried it on all fourteen settled rows and on none of that day's row, and the identical call nine
minutes later (20:26:21Z = 15:17 and 15:26 ET, since ET is UTC-5 all season) was still unmarked with its
close having moved 716.67 → 717.62. Our 15:45 ET flatten is a risk deadline, not the exchange's print,
so a capture missing that marker is journalled `live` even after the close-out minute. A session that
has not happened yet is refused outright. moomoo's kline `start`/`end` are inclusive `yyyy-MM-dd` —
`end` names the last session the response contains, measured with `end=2026-11-19, num=15`, which ends
on 20261119 itself — and a missing `open` stays a gap rather than an invented number. `ledger_stats.py`
then renders the **FROZEN-BASELINE RACE** offline:
PAM cumulative P&L net of *modeled* friction
(2 executed orders per round trip × $0.99 platform fee, sell-leg activity fee $0.000166/share
capped at $8.30, 5 bps adverse slippage per fill — labeled assumptions, not broker evidence), a
$100k SPY buy-and-hold shadow, and cash flat at zero. No baseline order is ever placed, and the
evaluation costs zero QCA credits.

## One-command refresh

Everything the judge sees is derived, so one command rebuilds all of it from the evidence on disk:

```bash
python3 scripts/build_package.py --date <as-of>   # repackage (dashboard_live is shipped as-is)
```

The builder stages a redacted, self-contained copy under `dist/`, captures
`replay_expected.txt` against the *shipped* files, writes `SHA256SUMS.txt` + `BUILD_MANIFEST.json`
(which commit the ZIP came from and what was dirty), aborts on any residual secret, zips, and prints
the **archive's own SHA-256** to `<zip>.sha256` — a hash outside the ZIP, so it can vouch for it. The
judge-side single command is `./replay.sh` inside the extracted package: 8 steps (0-7), 20 hard assertions,
no network and no order tool (Step 0 proves that by grepping the modules it runs).

## Dashboard

One dashboard, `dashboard_live/` (stdlib Python, localhost:8178), reads the saved broker snapshots and the decision log and shows
the one cohort every document uses: 34 trades (PAM 31, CAT 3), NAV change -701.27. Tabs: Operations (results tally, risk limits used vs
allowed, trades with a PAM/CAT filter, everything QCA looked at, ticks), System readiness, Design. In the submission package it runs
offline from the shipped snapshots.

```bash
./dashboard_live/start_dashboard.sh          # http://127.0.0.1:8178
python3 dashboard_live/collect.py --check    # 13 checks against dashboard_live/expected.json
python3 dashboard_live/server.py --smoke     # serve on an ephemeral port and compare with the manifest
```

The older static consoles (`dashboard.py`, `dashboard_v2.py`, the CAT page) were retired on 2026-11-29 because they showed other
cohorts (30/31/32 trades). `scripts/ledger_stats.py` is what remains of `dashboard.py`: the shared section-4 ledger reader and
statistics (`--selftest`, 149 checks) used by `book_compare.py`, `d4_check.py` and `daily_report.py`. Full walkthrough:
`packaging/docs/DASHBOARD_WALKTHROUGH.md`.

## Status (2026-11-28)

The contest ended Fri 2026-11-27 13:00 ET with the book flat at $99,298.73 (-$701.27 on $100,000; tally in
`docs/RESULTS_RECONCILIATION.md`, fills in `docs/TRADE_FILLS.csv`). All Qoder schedules are paused. Two
strategy lanes ran: PAM (31 round trips) and CAT (3). Open follow-ups live in `PENDING.md`.
