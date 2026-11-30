# AI_REBUILD.md — machine-readable rebuild spec for PAM + CAT on Qoder Cloud Agents

**Audience: an AI coding agent (Qoder CLI, Qoder Cloud Agent, or any LLM agent with a shell).** A human can read it, but every
section is written so an agent can execute it without asking questions. Read the whole file once, then follow section 5
in order. Do not skip section 8 (acceptance tests): the rebuild is only done when they pass.

- Spec date: 2026-11-30. Contest: Moomoo x Qoder AI Paper Trading Agent Challenge (trading 17-27 Nov 2026, 8.5 trading days).
- This file describes exactly what ran. Where something ran but is not provable from this package, it says so (section 9).
- All values below were read from files in this package. If this file and a file disagree, **the file wins**; the file is named next to each claim.

## 0. Hard rules for the rebuilding agent (read first)

1. **Paper only.** The account is a moomoo *simulated* (paper) account. Never enable or call `trading_order_*` tools (real account). They are denied in every template (`cloud/templates/build_templates.py`).
2. **Never arm a Schedule without a human saying so in this session.** A Schedule fire during US market hours places orders and spends credits. `build_schedules.py --post` requires `--yes-fire`; do not add that flag on your own. The default and safe end state of a rebuild is: everything created, every Schedule created PAUSED or not created, replay green.
3. **No secrets in files.** Credentials live only in `~/.qoder/qca_pat` (line `QCA_PAT=<token>`, mode 600) and in QCA Vaults. Never print, commit or echo a token. Pass tokens to `curl` on stdin (`-H @-`), as the shipped scripts do.
4. **Do not invent ids.** Every `<QCA_*_ID>` placeholder is replaced by an id that a `POST` returned to you. Never reuse ids from `NOTES`-style text inside this package; they are not yours.
5. **Forward mode only.** Every resource is created under `https://api.qoder.com/api/v1/forward/*`. Never `/api/v1/cloud/*`.
6. **Verify, do not assume.** After each create, `GET` it back. A `POST` that returned 2xx but did not persist is a known failure class here (section 7).
7. If a step needs something only the human has (Qoder account, authorized moomoo account, a git host, a token), stop and ask for exactly that item.

## 1. What this system is

PAM (Price Action Manipulation) is a rules-based S&P 500 stock strategy executed by a team of Qoder Cloud Agent templates on cron
schedules, trading a moomoo paper account. CAT is a second, LLM-judged news-catalyst lane that reuses PAM's gate, executor and audit.
The deterministic logic (setup detection, sizing, risk gate, ledger) is plain Python in `scripts/`. The agents are thin
orchestrators: they run those scripts, call the moomoo MCP, and write results to a git repository that is the shared state bus.

| Layer | What | Where in this package |
| --- | --- | --- |
| Strategy | M15 entries at H1 liquidity levels; three setup families (UR1/DR1 majority-flush reversal, FS-reversal, FS-continuation) | `STRATEGY.md`, `scripts/scan.py`, `scripts/scan_slice.py`, `scripts/lp_verify.py` |
| Risk | Rule set R1-R8, per-name cap, daily/portfolio kill switches, event blackout, 200-order quota, human override | `CONTEST_PLAN.md` section 2.1, `scripts/sizing.py`, `scripts/compliance.py`, `scripts/risk_state.py`, `scripts/override_state.py`, `cloud/state/inputs/pam_params.csv` |
| Agents | 7 PAM templates (6 built by `build_templates.py` + the relay) + 4 CAT run-path templates (+ `cat-probe`) (system prompts as JSON and as Markdown) | `cloud/templates/*.json`, `cat/templates/*.json`, `prompts/*.md` (+ `prompts/INDEX.md`) |
| Orchestration | Cron Schedules -> relay -> one warm lead session -> executor / reporter children; per-trade watcher sessions | `cloud/schedules/*.json`, `cloud/sessions/pam_relay.py`, `cloud/templates/tick_prompt.txt` |
| Skills | 4 PAM skills + 1 CAT skill (reusable, uploaded to QCA) | `skills/*/SKILL.md`, `cat/skills/cat-catalyst-lane/SKILL.md` |
| State bus | A private git repo; every agent clones it, writes only under `cloud/state/`, pushes | `scripts/pam_state.sh` |
| Evidence | Decision log, fills, results, reconciliation, dashboard | `cloud/state/`, `docs/`, `dashboard_live/` |

Final live result (context only, for acceptance test A3): NAV $100,000.00 -> $99,298.73 = -$701.27 over 34 round trips
(PAM 31, gross -$299.64; CAT 3, gross -$253.85; non-strategy orders -$63.74; fees -$84.05). Source: `docs/RESULTS_RECONCILIATION.md`.
A pre-registered backtest of this strategy had profit factor 0.81: it is a proof of concept for an agent system, not a claimed edge (`README.md`, `docs/BACKTEST_VS_LIVE.md`).

## 2. The package root IS the repository root

Every path inside the templates (`scripts/compliance.py`, `cloud/state/runs/...`, `cat/scripts/cat_lane.py`) is relative to a git
clone of the repo. This package is laid out as that repo root. So the first rebuild act is to push the extracted package to a
repository **you** own and point the agents at it. Layout (only the parts the rebuild needs):

```text
AI_REBUILD.md  RUN.md  README.md  STRATEGY.md  CONTEST_PLAN.md   docs for humans and agents
replay.sh                                  offline verification, no network, no orders
scripts/                                   deterministic engine + cloud runtime helpers (pam_state.sh, gate_batch.py, ...)
skills/<name>/SKILL.md                     4 PAM skills
cloud/templates/pam-*.json + build_templates.py + tick_prompt.txt     PAM agent templates (placeholders) + builder (6 roles; the relay is posted by post_relay_set.py)
cloud/schedules/*.json + post_relay_set.py + rebuild_ids.json         PAM schedule bodies + the poster for the relay design (build_schedules.py = older design)
cloud/skills/upload_skills.py   cloud/files/upload_files.py           resource uploaders (write *_ids.json)
cloud/sessions/pam_relay.py                warm-session relay (runs inside a cloud sandbox)
cloud/state/inputs/*.csv  cloud/universe/*.csv  cloud/state/risk/override.json   mounted parameters and seed state
cat/                                       CAT lane: scripts/, templates/, prompts/, skills/, docs/, schemas/
prompts/*.md                               every agent's system prompt as Markdown (generated from the JSON templates)
dashboard_live/                            the one dashboard (offline-capable)
docs/  evaluation/  submission/            results, evidence, judging map
```

## 3. Prerequisites (ask the human for any you cannot find)

| # | Need | How to check | Notes |
| --- | --- | --- | --- |
| P1 | Qoder account with Cloud Agent / "Forward" API access | `~/.qoder/qca_pat` exists with a `QCA_PAT=` line | `curl` a `GET https://api.qoder.com/api/v1/forward/environments?limit=5` with the bearer on stdin: expect HTTP 200 |
| P2 | A moomoo account **authorized for the moomoo MCP** with a **paper (simulated) US-stock account** | human confirms | The sim account id goes in `pam_params.csv` row `sim_account_id` (ours was a contest account; yours differs) |
| P3 | A moomoo MCP credential (`mcp_oauth`: `mcp_server_url` `https://mcp.moomoo.com/mcp` + access token) | human supplies | No interactive OAuth endpoint exists in Forward; the human obtains the token and you store it in a Vault credential |
| P4 | A private git repo + a token that can push to it | human supplies | Token is stored as a Vault `environment_variable` credential named `PAM_GH_PAT` |
| P5 | Local: `python3` 3.8+, `curl`, `git`, `zip`, POSIX shell | `python3 -V` etc. | The scripts are stdlib-only |
| P6 | Optional: `qodercli` for a local agent run | `which qodercli` | Used only to audit/extend; not needed to deploy |

## 4. Resource model (what you will create on your tenant)

Create in this order; each later object references ids of earlier ones. Record every returned id; the uploaders and builders write them to
`cloud/skills/skill_ids.json`, `cloud/files/file_ids.json`, `cloud/schedules/schedule_ids.json`, `cat/state/*.json`.

| Order | Object | Endpoint (POST under `/api/v1/forward`) | Created by | Content |
| --- | --- | --- | --- | --- |
| 1 | Environment | `/environments` | you, by hand | `networking.allow_mcp_servers: true`, `allowed_hosts: ["mcp.moomoo.com"]` (github egress works regardless; measured) |
| 2 | Vault A | `/vaults` then `/vaults/{id}/credentials` | you | credential type `mcp_oauth`, `mcp_server_url: https://mcp.moomoo.com/mcp`, `access_token`. Never delete this vault. |
| 3 | Vault B | `/vaults` then credentials | you | credential type `environment_variable`, name `PAM_GH_PAT` = your git token (git transport) |
| 4 | Vault C | `/vaults` then credentials | you | credential type `environment_variable`, name `QCA_PAT` = your Forward token. `build_templates.py` binds it to `pam-2-lead`, `pam-3-executor`, `pam-4-report`; `post_relay_set.py` binds it to `pam-1-relay` (the relay needs a full token to create and message sessions). It is a powerful credential. `build_cat_templates.py` copies the PAM vault bindings, so the CAT templates get it too; bind it to nothing beyond those |
| 5 | Identity | `/identities` | you | one identity for PAM (the relay and `pam_relay.py` use it); CAT uses a second one named `cat` |
| 6 | Skills (5) | `/skills` multipart field `files` | `cloud/skills/upload_skills.py` (uploads every zip in `build/`, the CAT skill included) | zip with exactly one top-level directory whose name equals the `name:` in `SKILL.md` |
| 7 | Files (mounts) | `/files` multipart field `file` (singular) | `cloud/files/upload_files.py` | mounted at `/data/workspace/<filename>` in every run |
| 8 | Templates (PAM x6) | `/templates` | `cloud/templates/build_templates.py` | system prompt + tools + mcp_servers + skills + files + vaults |
| 9 | Template (relay) | `/templates` | `cloud/schedules/post_relay_set.py --template` | `build_templates.py` does not build it; its body is `cloud/templates/pam-1-relay.json` |
| 10 | Templates (CAT x4) | `/templates` | `cat/scripts/build_cat_templates.py` | same pattern; bases its tool surface on the PAM templates |
| 11 | Schedules | `/schedules` | `cloud/schedules/post_relay_set.py --schedules` (PAM relay design, what ran), `cat/scripts/cat_schedule.py` (CAT) | cron + initial `user.message` + execution policy. `build_schedules.py` builds the OLDER non-relay set; do not use it for the relay design |

## 5. Rebuild procedure (execute in order; every step has a check)

Work in a scratch directory. `PKG` = the extracted package directory. Auth form for hand-made calls:
`printf 'Authorization: Bearer %s\n' "$QCA_PAT" | curl -sS -H @- -H 'Content-Type: application/json' -X POST <url> --data-binary @body.json`
(read `QCA_PAT` from `~/.qoder/qca_pat` without printing it).

**Step 1 — Prove the package first (free, offline).** Acceptance tests A1-A3 and A7 only pass on the package as shipped: after step 3 changes the account id, the selftests that carry the author's id as a fixture (`compliance.py --selftest`, `test_risk_controls.py`, replay STEP 2) are expected to fail. Run them now, record the result, and do not re-run them after step 3.
```sh
cd PKG && shasum -a 256 -c SHA256SUMS.txt | grep -v ': OK$' ; ./replay.sh
```
Check: the first command prints nothing (`SHA256SUMS.txt` and `BUILD_MANIFEST.json` are simply not listed in it); replay ends `REPLAY OK`, `hard PASS=21 FAIL=0`. If not, stop: the package is damaged.

**Step 2 — Create your repository and push the package root.**
```sh
cd PKG && git init -b main && git add -A && git commit -m "PAM rebuild baseline"
git remote add origin <YOUR_PRIVATE_REPO_URL> && git push -u origin main
```
Check: `git ls-remote origin main` returns a sha. Then set the transport target in `scripts/pam_state.sh`: the line `REPO="${PAM_REPO:-https://github.com/...}"` (line 62) has the original author's private URL as its default; replace the URL with yours.

**Step 3 — Parameters and account id.**
1. `cloud/state/inputs/pam_params.csv`: set the `sim_account_id` value to YOUR paper account id (the row's note also names the market, 100 = US). Leave every risk row as shipped unless the human changes it. Leave `cloud/state/risk/override.json` as shipped.
2. The author's paper account id `<ACCOUNT_ID>` is also written into deployable config and agent prompt text. Find it (the value is the `sim_account_id` shipped in `pam_params.csv`, `<ACCOUNT_ID>`): `grep -rn <ACCOUNT_ID> --include='*.py' --include='*.json' --include='*.csv' --include='*.sh' . | grep -v -e '^./cloud/state/runs' -e '^./cloud/state/logs' -e '^./cloud/state/risk' -e '^./evaluation/' -e '^./docs/'`. Replace it with your id in: `cloud/state/inputs/pam_params.csv` (`sim_account_id`), `cloud/templates/build_templates.py` (`COMMON_RULES` rules 10-11 and comments), `cloud/schedules/build_schedules.py`; `cloud/templates/*.json` and `cat/templates/*.json` are regenerated from those in steps 7 and 10. `cloud/schedules/pam-5-flatten-final.json` is handled by `post_relay_set.py` (set `account_id` in `cloud/schedules/rebuild_ids.json`). `5809095` is a decoy wallet in the same login (never use it); the author's real, non-paper margin account number is replaced by `<REAL_ACCOUNT_ID>` in this package: the agents must never address it. **Never edit** raw evidence under `cloud/state/runs`, `cloud/state/logs`, `cloud/state/risk`, `evaluation/`: it is the historical record and the replay's inputs.
3. `scripts/ledger_stats.py` line 244 filters broker rows on `acc_id != "<ACCOUNT_ID>"` (and market 100); replace that literal with your id, otherwise `pam-4-report` drops every row of your account. This is the only edit to `scripts/` logic the rebuild needs. Test fixtures in `scripts/compliance.py` and `scripts/test_risk_controls.py` also carry the author's id: leave them (see step 1). `static_nav_basis` in `pam_params.csv` (99935) is the author's measured NAV; set it to your account's starting NAV (the sizing basis for R3/R8).
4. The files under `cloud/state/risk/` (risk journal) are the author's account history and seed the portfolio-peak and daily baselines. For a **live** rebuild on a new account the human must decide whether to start a clean journal (move the old records to an archive folder and keep `override.json`); the offline replay needs the shipped journal and breaks without it.
5. Commit and push. Make no other `scripts/` edits.

**Step 4 — Base resources by hand with `curl`: Environment, Vaults A-C with credentials, Identity.**
Request shapes below were measured on the author's tenant (see `NOTES.md` section "Verified Forward create endpoints"); after each `POST` do a `GET` and confirm the fields came back. If a field is rejected, read the error text: it names the field.
```json
POST /environments   {"name": "pam-env", "networking": {"allow_mcp_servers": true, "allowed_hosts": ["mcp.moomoo.com"]}}
POST /vaults         {"name": "pam-moomoo"}                       then  POST /vaults/{id}/credentials
                     {"type": "mcp_oauth", "mcp_server_url": "https://mcp.moomoo.com/mcp", "access_token": "<from the human>"}
POST /vaults         {"name": "pam-git"}                          then  credentials {"type": "environment_variable", "name": "PAM_GH_PAT", "value": "<git token>"}
POST /vaults         {"name": "pam-qca-pat"}                      then  credentials {"type": "environment_variable", "name": "QCA_PAT", "value": "<your forward token>"}
POST /identities     {"name": "pam"}                              (a second one named "cat" for the CAT lane)
```
Record the returned ids in `cloud/schedules/rebuild_ids.json` (`environment`, `identity`, `vault_qca`). The moomoo vault id goes to `MOOMOO_VAULT`, the git vault id to `GH_VAULT`, the QCA-PAT vault id to `QCA_SWITCH_VAULT` (step 7).

**Step 5 — Skills (PAM x4 + CAT x1).**
```sh
mkdir -p build
for s in pam-exe-classify pam-lp-levels pam-risk pam-log; do (cd skills && zip -r "../build/$s.zip" "$s"); done
(cd cat/skills && zip -r ../../build/cat-catalyst-lane.zip cat-catalyst-lane)
python3 cloud/skills/upload_skills.py          # uploads every zip in build/, rewrites cloud/skills/skill_ids.json with YOUR ids
```
Check: `skill_ids.json` has 5 non-placeholder ids. No upsert: run once; to add one later pass its name (`upload_skills.py pam-log`).

**Step 6 — Mounted files (first upload).**
```sh
python3 cloud/files/upload_files.py            # uploads every entry of MOUNTS, rewrites cloud/files/file_ids.json
```
`MOUNTS` = `pam_params.csv`, `closed_dates.csv`, `event_blackout.csv`, `sp500_moomoo.csv`, `DECISION_LOG.csv`, `scripts/pam_state.sh`, `cloud/sessions/pam_relay.py`,
`cloud/templates/tick_prompt.txt`, `scripts/tune_pace.py`, `scripts/tuning_overlay.py`. Check: **no `MISS` line**; every entry has a non-placeholder id.
`pam_relay.py` still holds placeholder ids at this point; step 8 fixes and re-uploads it.

**Step 7 — Templates (PAM x6).** Edit the constants at the top of `cloud/templates/build_templates.py`: `ENVIRONMENT`, `MOOMOO_VAULT`, `GH_VAULT`, `QCA_SWITCH_VAULT`. Leave `MONITOR_SCHEDULE_URL` as is: it points at the older `pam-monitor` schedule, which the relay design does not create (per-trade watcher sessions replace it; the switch is a fallback and fails harmlessly).
```sh
python3 cloud/templates/build_templates.py                              # DRY: writes cloud/templates/pam-*.json, no network
python3 cloud/templates/build_templates.py --api-pat ~/.qoder/qca_pat   # CREATE the 6 templates (every run POSTs: do not repeat)
```
Copy each returned template id into the `TEMPLATE_IDS` map of `build_templates.py` (only a fallback for a renamed template; `--patch` finds roles by name first) and into `cloud/schedules/rebuild_ids.json` `templates`. Check: `GET /templates` lists `pam-0-health`, `pam-scan`, `pam-gate`, `pam-2-lead`, `pam-3-executor`, `pam-4-report`. Run test A4.

**Step 8 — Fix `pam_relay.py`, re-upload, re-bind.** In `cloud/sessions/pam_relay.py` set `IDENTITY` (step 4), `LEAD` (= your `pam-2-lead` id) and `EXECUTOR` (= your `pam-3-executor` id). (`--template`/`PAM_RELAY_TEMPLATE` only overrides `LEAD`, not the other two, so editing the constants is required.) Commit and push (the clone copy must match the mount). Then:
```sh
python3 cloud/files/upload_files.py pam_relay.py      # new file id, written to file_ids.json
python3 cloud/templates/build_templates.py --api-pat ~/.qoder/qca_pat --patch   # rebind skills/files/vaults/tools onto the 6 templates
```
Check: `GET` the `pam-2-lead` template: its `files` contain the NEW `pam_relay.py` id.

**Step 9 — Relay template.** `python3 cloud/schedules/post_relay_set.py --template` (DRY, prints the body), then `--template --yes` to POST it. Put the returned id into `rebuild_ids.json` `templates["pam-1-relay"]`. It mounts `pam_relay.py` and `tick_prompt.txt` and the QCA-PAT vault; its only tool is Bash.

**Step 10 — CAT templates.** First rewrite the PAM bodies so they carry the NEW `pam_relay.py` file id: `python3 cloud/templates/build_templates.py` (DRY; `--patch` does not rewrite the local JSON, and `build_cat_templates.py` copies file bindings from those local JSONs). Then edit `IDENTITY` in `cat/scripts/cat_qca.py` (your **cat** identity from step 4) and `ENV` in `cat/scripts/cat_schedule.py` (your environment id), then `python3 cat/scripts/build_cat_templates.py --upload-files --create` (it reads `cloud/templates/*.json` for the shared tool surface, so run it after step 7, and the CAT skill id from `cloud/skills/skill_ids.json`). Check: `cat/state/template_ids.json` has `cat-0-lead`, `cat-1-reader`, `cat-2-reviewer`, `cat-3-executor`.

**Step 11 — Schedules (create PAUSED).** `python3 cloud/schedules/post_relay_set.py --schedules` shows the 6 PAM bodies (DRY). Show them to the human. With the human's go-ahead: `--schedules --yes` posts each and pauses it at once. CAT: `python3 cat/scripts/cat_schedule.py create --mode LIVE --cron "0 10-15 * * 1-5"` (the shipped default; the contest-end one-off was `0 10-12 24 11 *`); it pauses the new schedule right after creating it unless you pass `--leave-armed`.
`post_relay_set.py` records the created ids in `cloud/schedules/relay_schedule_ids.json`; `--pause-all` pauses every one of them. Only if the human explicitly authorizes arming: `POST /schedules/{id}/unpause` for each schedule they name, or `post_relay_set.py --schedules --yes --leave-armed`. `DELETE` is 405; the pause is the only brake. `pam-5-flatten-final` is a one-off dated 27 Nov: re-date its cron before use.

**Step 12 — Dry run without a Schedule.** Create ONE Session from `pam-0-health` (read-only: it has no order tools) with a hard spend cap, send a `user.message` "run the pre-open health check", read `GET /sessions/{id}/events`. Expect `STATUS FETCHED` or `ALIGNED` from `pam_state.sh --fetch-only` (proves clone + token + repo), and the account/cash readback from your paper account.

## 6. Runtime topology (what the schedules do)

Times are `America/New_York` unless stated. Bodies are in `cloud/schedules/*.json` (file names differ from the live names: `pam-relay-prime.json` = `pam-1-relay-prime`, `pam-relay.json` = `pam-2-relay-tick`, `pam-relay-backup.json` = `pam-3-relay-backup`, `pam-report-eod.json` = `pam-4-report-eod`, `pam-health-preopen.json` = `pam-0-health-preopen`; `post_relay_set.py` applies the live names). At contest end the **live** set was these seven (paused after the contest; their ids are the author's and are not shipped):

| Schedule name | Cron | Template | Purpose |
| --- | --- | --- | --- |
| `pam-0-health-preopen` | `15 9 * * 1-5` | pam-0-health | read-only liveness: MCP up, account readable, git transport proven |
| `pam-1-relay-prime` | `17 9 * * 1-5` | pam-1-relay | creates the warm lead session before the open (relay `prime`) |
| `pam-2-relay-tick` | `*/15 9-15 * * 1-5` | pam-1-relay | every M15 bar: relay wakes the warm lead (`tick`) |
| `pam-3-relay-backup` | `2,17,32,47 9-15 * * 1-5` | pam-1-relay | idempotent re-fire `--only-if-missed` |
| `pam-4-report-eod` | `30 16 * * 1-5` | pam-4-report | session-close report + decision-log writer |
| `pam-5-flatten-final` | `45 12 27 11 *` | executor | one-off final flatten on the half-day (27 Nov) |
| `cat-tick` | `0 10-12 24 11 *` (hourly 10:00-15:00 weekdays until the lane was stopped on 24 Nov; shipped default `0 10-15 * * 1-5`) | cat-0-lead | CAT hourly catalyst screen |

Older, superseded schedule bodies are also shipped (`pam-tick*.json`, `pam-monitor*.json`, `pam-flatten.json`): they are the pre-relay design (one fresh session per fire). Prefer the relay set above; use the old set only if you cannot use warm sessions.

**Two leads.** The relay runs `pam_relay.py tick --half A --chain AB` (and `prime --half AB`): the frozen slice is split into halves A and B, each handled by its own warm lead (up to `active_leads` of them, chained serially, each started only before `chain_start_deadline_s`). `pam_params.csv` rows `pipeline_slots`, `gate_max_candidates`, `scan_slice_size` govern it. Session rotation: pre-warm at about 25 min, rotate at about 45 min (code defaults in `pam_relay.py`). The auto-tuner (`tune_pace.py`) is mounted but only runs if the relay is called with `--tune`; the shipped relay prompt does not, so it was inactive.

**One M15 tick (read `cloud/templates/tick_prompt.txt` and `prompts/pam-2-lead.md` for the full text):**
1. Cron fires `pam-1-relay` (tools: Bash only). Its only job: run `python3 /data/workspace/pam_relay.py tick ...` once and echo the `RELAY <ACTION> ...` line. The relay finds the warm session by title prefix `pam-warm `, sends it the word `TICK` (a `user.message` event), rotates it after about 45 min (pre-warms a replacement at about 25 min), and returns immediately.
2. `pam-2-lead` (the warm session; keeps its clone and disk between messages) runs `scripts/compliance.py --mode clock` first. Closed day / outside window = no new entry.
3. It scans a frozen 120-name slice (`scan_slice.py`, M15 bars; levels from H1 via `lp_verify.py`), classifies setups (`scan.py`), applies strict-only filtering, sizes (`sizing.py`), and runs the gate (`gate_batch.py`, which calls `compliance.py`, `capacity.py`, `protection.py`).
4. Approved candidates go to `pam-3-executor` (the **only** template holding `sim_trade_input_order` / `sim_trade_modify_order` / `sim_trade_cancel_order`). It places the entry, then the bracket (stop + target), reads the order back, and logs.
5. After a fill the executor starts a per-trade watcher session (`pam_relay.py watch-start --symbol US.XXX`) that owns the stop until exit. An unclean executor result starts an independent reconcile session (`pam_relay.py recon-start`), never a child of the lead.
6. `pam-4-report` is the **sole writer** of `cloud/state/logs/DECISION_LOG.csv`; every fire pushes its shard under `cloud/state/runs/<ET-date>/<hhmm>_*` through `pam_state.sh` (a run that did not land on origin did not happen).

**CAT** (`cat/README.md`, `cat/docs/RUNBOOK.md`): `cat-0-lead` runs `cat/scripts/cat_lane.py` (mechanical gap/volume screen, S&P 500) -> one `cat-1-reader` per candidate (reads primary news text and cites it) -> `cat-2-reviewer` (independent red team, tries to reject; schema `cat/schemas/verdict.schema.json`) -> PAM's gate (same compliance path) -> `cat-3-executor`. Every verdict, approved and rejected, is written before the outcome exists (`cloud/state/cat/verdicts/`).

## 7. Safety invariants the rebuild must preserve

| ID | Invariant | Where enforced | How to test |
| --- | --- | --- | --- |
| S1 | Only the executor templates hold `sim_trade_*` order tools; every other template has them disabled **and** `always_deny` | `build_templates.py` | test A4 |
| S2 | `trading_order_*` (real account) denied in every template | `build_templates.py` | test A4 |
| S3 | An entry needs `compliance.py --mode entry` PASS with evidence younger than `compliance_max_age_seconds` (480 s); stale or missing = refuse | `scripts/compliance.py`, `gate_batch.py` | `scripts/test_risk_controls.py` |
| S4 | Sizing: `SIZE = floor(risk_per_bullet / abs(ENTRY - STOP))`, whole shares, per-name notional <= $35,000, cash floor $5,000 | `scripts/sizing.py` | `scripts/test_risk_controls.py` (replay step 2) |
| S5 | Kill switches: session loss 2% of opening NAV, portfolio drawdown 5% from peak; halts computed over a hash-named journal, not prompt text | `risk_state.py`, `compliance.py` | `test_risk_controls.py` |
| S6 | Contest limits: <= 200 executed orders per quota day (reset 17:00 SGT), <= 100 positions, <= 40% of capital per name, event blackout around earnings | `pam_params.csv`, `compliance.py` | `compliance.py --selftest` |
| S7 | Human override: `scripts/p178_override.sh halt|flatten|manual on|off|resume` commits `cloud/state/risk/override.json`; it can only make the system more conservative | `override_state.py`, `docs/taking_control.md` | `override_state.py` tests |
| S8 | Single closer: one closing order per position | `scripts/close_guard.py` | `test_close_guard.py` |
| S9 | The agents never trust their own summary: `scripts/order_audit.py` reconciles broker orders against approvals in git | `order_audit.py` | `docs/taking_control.md` |

Measured platform facts you must respect (they changed the design):
- A tool listed with `enabled:false` is **still visible to the model**; refusing it is prompt behaviour. That is why order tools are both left out of `enabled_tools` and `always_deny`, and why S1 is two layers, not one.
- Forward has **no upsert**: re-running an uploader or `POST` duplicates. Check `file_ids.json`/`skill_ids.json` before re-running.
- `POST /files` takes the multipart field `file` (singular); `POST /skills` takes `files` (plural).
- Mounted files appear at `/data/workspace/<filename>` **before** any clone exists; the transport script `pam_state.sh` must therefore be a mount, not a repo file.
- A fresh Schedule run has a new filesystem every time; only a re-messaged **Session** keeps its disk. That is why the relay + warm session exists.
- `status` sent to `POST /schedules/{id}` is ignored; pause/resume are `POST /schedules/{id}/pause` and `/unpause`. `DELETE` is 405.
- Quote/kline MCP calls count differently against quotas: the scan uses `quote_cur_kline` (no quota); do not replace it with a quota-limited call.
- Model tier: every shipped body says `efficient`. On the author's tenant the lead and the executor were later switched to `fast` in the console (`build_templates.py --patch` never posts `model`, so it will not undo that). Changing the tier changes cost and speed, not the logic.

## 8. Acceptance tests (the rebuild is DONE only when all pass)

| ID | Test | Command / action | Expected |
| --- | --- | --- | --- |
| A1 | Package integrity | `shasum -a 256 -c SHA256SUMS.txt` | every listed file `OK` (the checksum file and `BUILD_MANIFEST.json` are not listed) |
| A2 | Offline replay | `./replay.sh` | `REPLAY OK`, `PASS=21 FAIL=0` |
| A3 | Final result re-derives | replay STEP 7 output | NAV change -701.27, PAM -299.64, CAT -253.85, fees -84.05 |
| A4 | Order-tool lockdown | for each template body `GET /templates/{id}`: list tools with `enabled:true` or without `always_deny` whose name matches `^(sim_trade_(input|modify|cancel)_order|trading_order_)` | only `pam-3-executor` and `cat-3-executor` have `sim_trade_*` enabled; **zero** templates have `trading_order_*` enabled |
| A5 | No placeholders left | `grep -rn '<QCA_' cloud/skills/*.json cloud/files/*.json cat/state/*.json cloud/sessions/pam_relay.py cat/scripts/cat_qca.py cat/scripts/cat_schedule.py` | no hit after step 10 |
| A6 | Transport works | run the `pam-0-health` session (step 12) | `STATUS FETCHED` or `ALIGNED`; no `STALE`; no token in output |
| A7 | Gate selftest | `python3 scripts/compliance.py --selftest` | `112 checks, 0 failed` |
| A8 | Schedules are safe | `GET /schedules` (or `python3 cloud/schedules/build_schedules.py --list`) | every schedule you created is `paused`, unless the human armed it |
| A9 | Template parity | each of the 12 agent names in `prompts/INDEX.md` exists on your tenant (`pam-scan`, `pam-gate` and `cat-probe` are optional sub-agent / development forms) | the 6 PAM + relay + 4 CAT run-path templates present |
| A10 | Dry tick | with the human present and the market closed or a closed date in `closed_dates.csv`: send `TICK` to a primed lead session | the lead reports `NO NEW ENTRY` (calendar clock refusal) and writes a shard; **no order is placed** |

## 9. What this package cannot prove (state it; do not paper over it)

- **Kill switches were implemented and unit-tested, never tripped live** (the contest was 8.5 trading days; the worst drawdown was -0.71%). Say "implemented and unit-tested; too short for a live trip", never "unbypassable".
- **Raw order tools were held by the agents.** Safety is two layers (tool deny-list + prompt rules) plus the deterministic gate. A single mandatory execution interceptor and durable cross-session serialization were not built (N96).
- **Edge is unproven.** Backtest profit factor 0.81; live PAM expectancy -0.117 R (n=31) versus backtest -0.115 R: the system matches its backtest, and neither is profitable.
- **Three post-contest fixes are deployed but unexercised live**: the adverse-to-stop gate (`entry_max_adverse_stop_fraction`), the opening-NAV race tolerance, the relay `watch_guard`.
- Two PAM losses exceeded the $100 planned risk (INTC -$195.93, META -$147.75; market entry filled away from reference). $100 is planned risk, not a hard cap.
- The author's baseline also had 3 failing tests in `test_book_compare` (not shipped here); the replay does not depend on it.
- Template prose was patched in the repo after the contest without re-uploading to QCA: the **live** templates at contest end may differ in wording (not logic) from the JSON bodies shipped here. The JSON here is the deployable source.
- QCA ids are redacted everywhere. The paper account number `<ACCOUNT_ID>` is redacted in Markdown prose only: it remains in deployable config (`pam_params.csv`, template and schedule bodies, builders; see step 3) and in raw evidence files (decision log, risk journal, broker snapshots). It is an account identifier, not a credential. The author's real margin account number is redacted everywhere.

## 10. Operator cheat-sheet (after a rebuild, with the human's approval)

```sh
python3 cloud/schedules/build_schedules.py --list            # what is on the account
python3 cloud/schedules/post_relay_set.py --pause-all        # the brake for the relay design (reads relay_schedule_ids.json)
scripts/p178_override.sh status                              # override state from origin/main
scripts/p178_override.sh halt                                # no new entries (never blocks exits or stops)
python3 cloud/sessions/pam_relay.py status --half AB         # warm-session state, no side effects
./dashboard_live/start_dashboard.sh                          # http://127.0.0.1:8178 (reads saved snapshots)
```

## 11. Where to read next (in this order)

1. `prompts/INDEX.md` — the agent team and the multi-agent flow in one page.
2. `STRATEGY.md` — the trading rules (sections 1-16; section 16 = shared vs per-lane parameters and known deviations).
3. `CONTEST_PLAN.md` sections 0-2 (constraints, locked decisions D1-D9, R1-R8) and section 5 (the deployment blueprint).
4. `docs/RISK_LIMITS_USED_VS_ALLOWED.md`, `docs/LESSONS.md`, `docs/INVALIDATION.md` — limits, what failed and why, what would falsify the strategy.
5. `RUN.md` — the human version of section 5; `submission/JUDGING_MAP.md` — where each judging criterion is evidenced.
