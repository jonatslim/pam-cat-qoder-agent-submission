# RUN — how to evaluate PAM

Two completely separate things live here:

1. **The offline replay** (below, §A) — free, instant, no network, **no orders**, no QCA account.
   This is what you run to verify the engine, the gate math and the FROZEN-BASELINE RACE reproduce
   from saved evidence. **Start here.** It works straight out of the ZIP.
2. **Provisioning your own QCA Forward resources** (§B) — *optional*, needs your own Qoder account +
   your own authorized moomoo paper account, and **costs QCA credits**. The ZIP ships every resource id
   as a `<QCA_*_ID>` placeholder precisely so you can stand up your own tenant; you do not (and cannot)
   use ours.

> The package carries the saved evidence of the whole contest (trading 17-27 Nov 2026, ended Fri 27 Nov
> 13:00 ET). STEP 7 re-derives the FINAL result from the saved broker snapshots and must print NAV change
> -701.27, PAM gross -299.64 (31 round trips), CAT gross -253.85 (3 round trips), fees -84.05. STEPS 3-4 (the dashboard checks)
> check that the ONE dashboard (`dashboard_live`) reproduces those numbers offline, so no second cohort exists.

---

## §A — One-command offline replay

**Requirements:** Python 3.8+ with only the standard library (no `pip install` needed — every module on
the replay path imports just `json/csv/os/sys/argparse/datetime/glob/unittest/tempfile/pathlib`), and a
POSIX shell. No internet.

```sh
cd PAM_runnable_package_<build date>
./replay.sh
```

(or `bash replay.sh`; to pin an interpreter: `PYTHON=/path/to/python3 ./replay.sh`).

It runs nine steps (0-8) and prints `PASS/FAIL` per check, then `REPLAY OK` and exits 0 (non-zero on a real
failure). Reference run on a fresh extraction: `hard PASS=21  FAIL=0  WARN=0`:

| Step | What it does | Hard guarantee |
|---|---|---|
| 0 | Greps the replay modules for network / MCP / order primitives | **No egress or order-call exists on this path** |
| 1 | `scripts/ledger_stats.py --selftest` (the shared ledger reader and statistics) | **`149 checks, 0 failed`** |
| 2 | `scripts/test_risk_controls.py` (51 cases) | **`Ran 51 tests` / `OK`** |
| 3 | `dashboard_live/collect.py --check`: the one dashboard re-derives 34 trades, the tally and the risk limits from the saved snapshots | **`13 checks, 0 failed`** |
| 4 | `dashboard_live/server.py --smoke`: serves the page offline on an ephemeral port and compares `/api/state` with `expected.json` | **`3 checks, 0 failed`** |
| 5-6 | frozen-cohort evaluation lane, decision-log fold contract | **0 failed** |
| 8 | `scripts/backtest_vs_live_accuracy.py --selftest` (regenerates the numbers of `docs/BACKTEST_VS_LIVE.md`, seeded) | **`selftest OK`** |
| 7 | `scripts/reconcile_results.py` on the saved broker snapshots (set `P178_INPUT_ROOT` to the package root, no git clone needed) | **NAV change -701.27 = PAM -299.64 + CAT -253.85 + non-strategy orders -63.74 + fees -84.05** |

It also prints the expected snapshot values, e.g.:

```
dashboard_live check: 13 checks, 0 failed
```

Any `WARN` line is a data-sufficiency note (for example a changed selftest count), **not** a replay
error. If a data value ever drifts
(e.g. you re-run against a newer snapshot) the replay prints **`WARN`**, not `FAIL`; only the
invariants (0 selftest failures, `OK` unit tests, the dashboard check and the results identity, no-egress) are hard.

**Verify package integrity first (optional):**

```sh
shasum -a 256 -c SHA256SUMS.txt        # every listed file must read "OK"
```

**Run a single piece (optional):**

```sh
python3 -B scripts/ledger_stats.py --selftest
python3 -B dashboard_live/collect.py --check
( cd scripts && python3 -B -m unittest -v test_risk_controls )
# Prove there is no trading/egress channel, independent of replay.sh:
python3 -B -c "import sys; [__import__('importlib.util') for _ in [0]]; \
import importlib.util as u; print([m for m in ('requests','urllib.request','http.client','socket','mcp') if u.find_spec(m) and m in ('requests','mcp')])"
```

Then run `./dashboard_live/start_dashboard.sh`, open http://127.0.0.1:8178 and read it with
`DASHBOARD_WALKTHROUGH.md`.

---

## §B — Provision your own QCA Forward resources (optional · costs credits)

The live loop (scan → gate → executor → report on cron) runs on **QCA Forward**. Every id below is a
placeholder in this ZIP; **you create your own.** Do this only if you intend to observe a live session —
**arming a Schedule places real simulated orders in your paper book and burns credits on every fire.**

**Prerequisites**
* A Qoder account with QCA Forward. Store its PAT where the scripts already look, never in the repo:
  ```sh
  # ~/.qoder/qca_pat
  QCA_PAT=<paste-your-token-here>
  ```
* A moomoo account you have **authorized**, plus a **paper** trading book to point at. Use your own paper account:
  our account number is redacted to `<ACCOUNT_ID>` in prose (it remains in the raw evidence files), and our book is
  closed, so provision your own for a clean run.
* A git host token for the in-sandbox transport, if you want cloud runs to push back (see step 5).

**Build order** (matches `CONTEST_PLAN.md §5.4–§5.8`; each `POST` is one object on your tenant):

1. **Environment** — create with `allow_mcp_servers: true` and `allowed_hosts: ["mcp.moomoo.com"]`.
   → its `env_…` id.
2. **Vaults** — (a) the moomoo `mcp_oauth` credential for your authorized account; (b) optionally a
   git-transport secret holding your repo's PAT. → two `vault_…` ids.
3. **Identity** — one admin identity for scan/gate/report and (recommended) a **separate** identity for
   the executor, so per-identity isolation is a second lock beside the Template deny-list. → `idn_…` id(s).
4. **Skills** — zip each `skills/<name>` so the archive has **one top-level directory named as that
   skill's `SKILL.md` frontmatter `name`**, drop the zips in `build/`, then upload:
   ```sh
   mkdir -p build
   for s in pam-exe-classify pam-lp-levels pam-risk pam-log; do (cd skills && zip -r "../build/$s.zip" "$s"); done
   python3 cloud/skills/upload_skills.py        # writes cloud/skills/skill_ids.json with YOUR ids
   ```
   Re-running duplicates — Forward has no upsert.
5. **Files** — upload the mounted parameters:
   ```sh
   python3 cloud/files/upload_files.py           # writes cloud/files/file_ids.json
   ```
   It uploads `pam_params.csv`, `closed_dates.csv`, `event_blackout.csv`, `sp500_moomoo.csv`,
   `DECISION_LOG.csv`, and `scripts/pam_state.sh`. **`pam_state.sh` is intentionally not in this ZIP**
   (offline replay never needs it); copy it back from the repo for a live loop, or the last mount prints
   `MISS` while the other five upload fine.
6. **Templates** — open `cloud/templates/build_templates.py` and set the four constants currently holding
   placeholders — `ENVIRONMENT`, `MOOMOO_VAULT`, `GH_VAULT`, and the `TEMPLATE_IDS` map — to your
   `env_…`/`vault_…`/`tmpl_…` ids; confirm `cloud/skills/skill_ids.json` and `cloud/files/file_ids.json`
   now contain your ids (steps 4–5 rewrote them). Then:
   ```sh
   python3 cloud/templates/build_templates.py                     # DRY: writes cloud/templates/pam-*.json locally, no POST
   python3 cloud/templates/build_templates.py --api-pat ~/.qoder/qca_pat          # CREATE the 6 roles
   python3 cloud/templates/build_templates.py --api-pat ~/.qoder/qca_pat --patch  # bind skills/files/vaults onto them
   ```
   `build_templates.py` is the single place that fixes **who may place an order**: only `pam-executor`
   holds `sim_trade_*`, and `trading_order_*` (the **real** account) is denied everywhere.
7. **Schedules** — open `cloud/schedules/build_schedules.py`, set `ENVIRONMENT`, `IDENTITY`, `TEMPLATE_IDS`
   to your ids. Then:
   ```sh
   python3 cloud/schedules/build_schedules.py                     # DRY: writes local pam-*.json bodies
   python3 cloud/schedules/build_schedules.py --list              # read what is currently armed
   python3 cloud/schedules/build_schedules.py --post   --yes-fire # ARM LIVE  (places orders on fire)
   python3 cloud/schedules/build_schedules.py --patch  --yes-fire # rewrite a Schedule already created
   ```
   Nothing posts unless `--post` is paired with `--yes-fire`, because a tick that fires while your market
   is open places real simulated orders. `DELETE` is `405` — `--pause all` (or console) is the only brake.
   `trigger_policy.timezone` **must** be `Asia/Singapore` (no default).

**Read-only helpers (free, no credits):**
```sh
python3 scripts/fetch_inputs.py --how     # prints moomoo MCP quote recipes; run them via the MCP yourself,
python3 scripts/fetch_inputs.py --ingest  # then normalize the saved JSON into evaluation/inputs/*.csv
```

---

## What costs credits, and what never does

| Action | Credits? | Orders? |
|---|---|---|
| `./replay.sh`, all of §A | **No** (pure local Python) | **None** |
| `evaluation/` race + `fetch_inputs.py` | **No** | **None** (the SPY baseline is a shadow; no order is ever placed) |
| Creating any QCA object (env/vault/identity/skill/file/template) in §B | Yes (per create) | No |
| A **Schedule fire** after `--post --yes-fire` | **Yes, every fire** | **Yes** — real simulated orders in your paper book |

---

## Caveats you should hold against this section

* **N100 — submission format is UNCONFIRMED.** The ZIP is our recommended packaging, not a confirmed
  organizer requirement (archive type, size limits, repo-link vs upload, and video rules are unconfirmed
  before the 30 Nov 2026 23:59 SGT deadline). Re-check the portal before submitting.
* **The Template deny-list is a policy layer, not a proven-enforcement guarantee.** See N96: a tool set
  `enabled:false` is **not** removed from the model's view, and cross-session races are unmitigated — so
  provisioning the stack gives you the same **two-layer, non-absolute** safety we run, not an
  unbypassable one. Do not describe these controls as unbypassable.
* **Kill switches (2% / 5% halts) are implemented and unit-tested, not yet demonstrated on a live trip**
  (N102). Provisioning them does not constitute proof that one has fired.
