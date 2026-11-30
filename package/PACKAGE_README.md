# PAM — Runnable Submission Package

Contest: **Moomoo × Qoder AI Paper Trading Agent Challenge** (trading 17–28 Nov 2026,
submission due 30 Nov 2026 23:59 SGT, finalists 8 Dec 2026).
Entry: **PAM (Price Action Manipulation)** traded autonomously on the S&P 500 in moomoo paper
account `<ACCOUNT_ID>`, orchestrated through Qoder QCA Forward agents.

**Second lane (CAT).** A second, agent-based strategy lane (`cat-*`) runs beside PAM on the same account and shares PAM's gate and audit; its code, skill, prompts and docs ship inside this package under `cat/` (the repo history was merged into P178). The offline replay is deterministic; CAT's decisions are LLM verdicts logged forward, and CAT's three trades are in the STEP 7 tally and `docs/TRADE_FILLS.csv`. See `CAT_LANE.md`.

This ZIP is the **reproducible, offline-verifiable** half of the submission (PENDING **N99**): the
deterministic engine, the reusable skills, the QCA Forward build scripts (with **your** resource
ids, not ours), the frozen-cohort protocol, and the saved evidence that produced the first bullets —
plus a **one-command offline replay** that re-renders the live dashboard and the FROZEN-BASELINE RACE
and re-runs every deterministic check with **no network and no order-placement capability**.

> **Snapshot date:** built from repo state after the contest ended (Fri 27 Nov 2026 13:00 ET). The saved
> evidence covers all sessions 2026-11-17 to 2026-11-27. `replay.sh` STEP 7 re-derives the final result
> (NAV $100,000.00 -> $99,298.73 = -$701.27, 34 strategy round trips) from the saved broker snapshots.
> STEPS 3-4 run the ONE dashboard (`dashboard_live`, offline) against the same snapshots and must reproduce the same 34 trades and NAV change.
> `evaluation/protocol.json` keeps the 2026-11-19 smoke out of the cohort score.

---

## Contents map

| Path | What it is | On the offline replay path? |
|---|---|---|
| `replay.sh` | **Start here.** One command: runs nine offline steps (0-8): static no-order guard, ledger library selftest, risk suite, the one dashboard's `--check` and offline smoke, evaluation lane, ledger fold contract, the final results identity, and the backtest-vs-live accuracy selftest. | — |
| `RUN.md` | How to run the replay, then how a judge provisions their **own** QCA Forward resources, and what costs credits. | — |
| `DASHBOARD_WALKTHROUGH.md` | Every dashboard panel: what it shows, its data source, modeled vs broker-observed, how to read the race. | — |
| `prompts/INDEX.md`, `prompts/*.md` | **System prompts as Markdown**: one file per PAM and CAT agent (role, model, tools and denied tools, schedule trigger, full prompt text, id placeholders) plus the multi-agent flow. Reference copies of `cloud/templates/*.json` and `cat/templates/*.json`. | no |
| `PAM_submission_deck.pptx`, `PAM_presentation_deck.pptx` | The two Qoder-generated decks: the 36-slide submission deck (high level S1-S17, mid level M0-M11 with the same box IDs as the dashboard Design tab) and the 7-slide presentation deck (a strict subset). Present only if they existed at build time; see `BUILD_MANIFEST.json`. | no |
| `submission/JUDGING_MAP.md` | Where each of the four judging buckets is evidenced in this package. | no |
| `docs/LESSONS.md`, `docs/RISK_LIMITS_USED_VS_ALLOWED.md`, `docs/INVALIDATION.md`, `docs/DECISION_LOG_SAMPLE.md`, `docs/BACKTEST_VS_LIVE.md`, `docs/RESULTS_RECONCILIATION.md`, `docs/TRADE_FILLS.csv`, `docs/DEMO_WALKTHROUGH.md`, `docs/TICK_REVIEW.md`, `docs/tick_review_log.md` | Lessons, risk limits used vs allowed, invalidation criteria, decision-log sample, backtest-vs-live accuracy (`scripts/backtest_vs_live_accuracy.py`), results reconciliation, all 75 broker fills, demo walkthrough with `submission/assets/demo/live_dashboard_*.png`, the unattended tick-review loop and its log. | no |
| `BUILD_MANIFEST.json` | Which git commit this ZIP was built from, what was dirty, the pinned replay clocks and the redaction statement. | no (provenance) |
| `scripts/scan.py` | M15 setup classifier (EXE / Force Strike / UR-DR / FS-reversal / FS-continuation). Pure arithmetic on bars handed in as JSON. | yes (imported) |
| `scripts/sizing.py` | R1–R8 sizing engine; `SIZE = floor($100 / |ENTRY−STOP|)` floored to whole shares, $35k realized-cost clamp. | yes |
| `scripts/compliance.py` | The gate: calendar/blackout clock, drawdown halts, order-quota headroom, evidence freshness. Deterministic, network-free. | yes |
| `scripts/risk_state.py` | Immutable, hash-named risk journal (the halts are computed over a published journal, not prompt text). | yes |
| `scripts/ledger_stats.py` | The shared section-4 ledger reader and statistics (what `book_compare`, `d4_check`, `daily_report` and `pam_ledger` build on). Has `--selftest` (149 checks). | yes (Step 1) |
| `dashboard_live/` | **The one dashboard**: `collect.py` (model + `--check`), `server.py` (+ `--smoke`), `index.html`, `expected.json` (canonical result numbers), start/stop scripts. Offline in this package. | yes (Steps 3-4) |
| `scripts/reconcile_results.py` | Independent FIFO re-derivation of every round trip from the broker's order history; closes the NAV identity. | yes (Step 7) |
| `scripts/fetch_inputs.py` | Read-only quote collector: `--how` prints moomoo MCP fetch recipes, `--ingest` normalizes saved JSON into timestamped CSVs. **Makes no network call itself.** | yes (Step 6) |
| `scripts/frozen_baseline_fetch.py` | Per-close cohort collector: decides what a session owes, journals `fetched_at`/lag/`session_state`, and **refuses a session that has not happened yet**. Read-only by construction. | yes (Step 6) |
| `scripts/pam_ledger.py` | The decision-log fold contract (vocabulary, normalization, conflict visibility). | yes (via `test_ledger_vocab.py`) |
| `scripts/test_risk_controls.py` | 46-case drawdown / persistence / entry-friction regression suite. | yes (run in replay) |
| `scripts/test_ledger_vocab.py` | 144-case §4 vocabulary and fold-contract suite. | yes (Step 7) |
| `skills/pam-*/SKILL.md` | The four reusable QCA skills: `pam-exe-classify`, `pam-lp-levels`, `pam-risk`, `pam-log`. | no (design artifact) |
| `cloud/templates/build_templates.py` | Emits the six Forward Templates (roles, tool allow/deny surfaces). **QCA ids are placeholders.** | no (provisioning) |
| `cloud/schedules/build_schedules.py` | Emits the cron Schedules (flatten / monitor / tick / health / report). **QCA ids are placeholders.** | no |
| `cloud/skills/upload_skills.py` · `cloud/files/upload_files.py` | Multipart upload helpers. Read the PAT from `~/.qoder/qca_pat`; **no token is stored here.** | no |
| `cloud/schedules/pam-*.json` · `cloud/templates/pam-*.json` | Generated Schedule and Template bodies, **ids redacted** — the QCA-usage evidence, and what the dashboards' Console / usage panels read. | yes (dashboard reads) |
| `cloud/state/risk/risk-*.json` | The content-addressed kill-switch journal: one published observation per tick, with the frozen session-opening NAV baseline. | yes (v2 reads) |
| `cloud/state/inputs/*.csv` | `pam_params.csv` (H1/M15 params), `closed_dates.csv`, `event_blackout.csv`. The gate/dashboard's committed truth. | yes |
| `cloud/universe/sp500_moomoo.csv` | The pinned 503-row S&P 500 universe (moomoo symbol = `US.` + ticker, dot preserved). | no (scan input) |
| `cloud/state/logs/DECISION_LOG.csv` | The §4 decision journal — one row per evaluation, **rejects included**. | yes (dashboard reads) |
| `cloud/state/runs/<et_session_date>/` | Per-fire run shards for **every session dir that exists** in the repo at build time (scan / gate / executor / report / monitor / snapshots). The saved evidence. | yes (dashboard reads) |
| `evaluation/protocol.json` | The **frozen-cohort stamp**: cohort window, capital basis, replay rules, modeled-friction assumptions, the `sha256` of every evaluated script, and the amendment record for scripts that moved after the freeze. | yes (dashboard reads) |
| `evaluation/inputs/*.csv` · `*.jsonl` | Timestamped baseline quotes (SPY daily + M15 bars for the traded names) feeding the race, plus `fetch_log.jsonl` — the append-only journal of *when* each file was fetched and whether its close was still live. | yes |
| `evaluation/ledger_fixture/` | A synthetic session (2026-11-20) the ledger selftest builds on. | yes (Step 1) |
| `docs/RESULTS_RECONCILIATION.md` | The final tally (NAV $100,000.00 -> $99,298.73 = -$701.27 = PAM gross + CAT gross + test orders + fees), with what is broker-verified and what is an estimate. Generated by `scripts/reconcile_results.py` in the full repo. | no (result) |
| `scripts/close_guard.py` · `scripts/test_close_guard.py` | The single-closer guard added after the DELL double close (20 Nov): refuses a second or wrong closing order. 12 offline tests. | yes (`python3 scripts/test_close_guard.py`) |
| `docs/taking_control.md` · `CAT_LANE.md` | Operator override HOW-TO (halt / flatten / manual) and the second strategy lane (CAT) that shares the account. | no |
| `submission/assets/demo/*.png` · `docs/DEMO_WALKTHROUGH.md` | The demo: 3 screenshots of the one dashboard (operations, readiness, design) and the write-up of what worked, what failed and why. | no |
| `docs/TRADE_FILLS.csv` | Every broker fill (75), one row each: ET and SGT time, order id, symbol, side, qty, price, lane (PAM / CAT / TEST), round-trip gross P&L. Ties to the tally. Generated by `scripts/fills_log.py` in the full repo. | no (result) |
| `cat/` | The CAT lane: thesis, invalidation, runbook, graveyard, evidence, exits, skill, system prompts (`cat/prompts/*.md`), scripts, verdict log (`cloud/state/cat/`). | no |
| `README.md`, `STRATEGY.md`, `CONTEST_PLAN.md` | Project context: system summary, the strategy, the contest blueprint (§5) and the submission/scoring map (§3). QCA ids redacted. | no |
| `SHA256SUMS.txt` | Content hash of every shipped file except itself and `BUILD_MANIFEST.json`. | no |

---

## Scoring bucket → artifact map

Per `CONTEST_PLAN.md §3`. Buckets and weights are the contest's; this maps them to what is in the ZIP.

| Bucket | Weight | Where it lives in this package |
|---|---|---|
| **Risk-adjusted return** | 25% | `cloud/state/logs/DECISION_LOG.csv` + `cloud/state/runs/**` (fills, per-strategy PF/expectancy/max-DD) → rendered by `dashboard.py`; the independent comparison is the **FROZEN-BASELINE RACE** vs `evaluation/protocol.json`. |
| **Qoder / QCA usage** | 30% | The Forward stack: `cloud/templates/build_templates.py`, `cloud/schedules/build_schedules.py`, `cloud/skills/upload_skills.py`, `cloud/files/upload_files.py`, `skills/pam-*/SKILL.md`, and the per-fire git evidence under `cloud/state/runs/`. |
| **Strategy + risk design** | 30% | `STRATEGY.md` + `CONTEST_PLAN.md §2.1` (R1–R8) + `skills/pam-risk/SKILL.md` + the gate code `scripts/compliance.py` / `scripts/sizing.py` / `scripts/risk_state.py`. |
| **Reusability & docs** | 15% | `RUN.md`, `DASHBOARD_WALKTHROUGH.md`, this file, the reusable skills, and the placeholder-id build scripts a judge can point at their own tenant. |

---

## What is **not** in this ZIP (deliberately)

* **No credentials, tokens, PATs or OAuth material.** The QCA PAT is read from `~/.qoder/qca_pat` and
  the moomoo OAuth lives in a QCA vault — neither is ever stored in the repo, and the residual-secret
  scan in `scripts/build_package.py` aborts the build if one ever appears. The paper (simulated) account number is
  shown as `<ACCOUNT_ID>` in all prose; it still appears verbatim in raw evidence files (decision log, risk journal, broker
  snapshots), listed in `BUILD_MANIFEST.json` under `account_number_remaining_in`. It is not a credential.)
* **No live QCA tenant resource ids.** Every environment / vault / template / skill / file / schedule /
  identity / agent / session id is rewritten to a `<QCA_*_ID>` placeholder. Judges provision their own.
* **No order-placing capability on the replay path.** `replay.sh` Step 0 greps the modules it runs for
  network/MCP/order primitives and proves they are absent; the whole replay is stdlib-only over local files.
* `scripts/pam_state.sh` (the in-sandbox git-transport helper) and the `telegram-bridge/`, `build/`,
  `tools/`, `_temp/` and `submission/` trees are **out of scope** for an offline replay and are not shipped.
  If you provision a live loop you re-add `pam_state.sh` from the repo (it is referenced by the Templates).
* The Template bodies `cloud/templates/pam-*.json` ship **with every resource id replaced by a
  `<QCA_*_ID>` placeholder**, because they are the QCA-usage evidence the dashboard Design tab and Step 5 read.
  `build_templates.py` regenerates them against your tenant if you want to deploy. Schedule bodies are
  shipped in the same redacted form because the dashboards' Console panel reads them.

---

## Known limitations (read these before judging the controls as complete)

* **N96 — the enforcement gap is OPEN.** `compliance.py` is deterministic and the halts are computed
  over a published, hash-named journal, but on the deployed Templates the agents still **hold raw order
  tools** and **separate Schedule sessions can race**. Measured fact (`CONTEST_PLAN §5.6`, N38): a
  tool listed with `enabled:false` is **not removed from the model's view** — refusing to call it was
  prompt behaviour, not platform enforcement. Order-path safety therefore rests on **two layers**
  (the deny-list *and* the system-prompt rules) and **neither alone is sufficient**. A single mandatory
  execution interceptor and durable cross-session serialization are **not implemented**. We do **not**
  claim the controls are unbypassable; they are not.
* **N102 — kill switches are implemented, not demonstrated.** The 2% session / 5% portfolio halts exist
  in code and are deployed, but **no live fire has yet tripped one**, so they are shown here as
  *code + unit tests* (`test_risk_controls.py`), **not** as a halt proven by its own journal record in a
  real session. Treat them as implemented pending a first qualifying trip.
* **N97 — organizer semantics still owed.** Daily-reset timezone, final-session valuation date
  (2026-11-27 13:00 ET is a provisional calendar mapping), remaining-liquidity and corporate-action
  attribution are **not** supplied by the paper API and are surfaced as *unverified*, never fabricated.
* **N100 — submission portal format is UNCONFIRMED.** The ZIP is our recommended packaging, **not** a
  confirmed organizer requirement; archive format, file-size limits, repo-link acceptance and demo-video
  rules have not been confirmed before the 30 Nov 2026 23:59 SGT deadline.
* **Modeled ≠ broker-billed.** The race's P&L net-of-friction uses an **assumption set from the supplied
  contest terms** ($0.99/executed order, $0.000166/share sell activity fee capped at $8.30, 5 bps adverse
  slippage). It is labeled **MODELED** everywhere; the broker did not bill these in the saved evidence.
* **Replay values are snapshot-bound.** The package carries the final evidence (34 trades, NAV change -$701.27); `dashboard_live/expected.json` is the one manifest of those numbers and `replay.sh` fails if the dashboard or the independent reconciliation drift from it.

---

*Built by `python3 scripts/build_package.py --refresh` from repo state 2026-11-28 (see
`BUILD_MANIFEST.json` for the exact commit, its committer date and what was dirty at build time).
Verify the tree with `shasum -a 256 -c SHA256SUMS.txt` from inside the extracted directory; verify the
archive itself with `shasum -a 256 -c PAM_runnable_package_<build date>.zip.sha256` from `dist/`, next to
the ZIP. The builder carries no wall clock — ZIP entries are stamped 2020-01-01 and the manifest dates
itself from the commit — so rebuilding over an unchanged tree reproduces the same archive SHA byte for
byte. If yours differs, the tree moved: check `git_commit` and `dirty_paths_at_build`.*
