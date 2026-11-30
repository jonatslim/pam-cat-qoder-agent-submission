# CAT lane runbook

## What runs
`cat-tick` (schedule, America/New_York, hourly 10:00-15:00 weekdays until 2026-11-24 12:00 ET; from the 13:00 ET tick of 24 Nov no new entries, see docs/INVALIDATION.md amendment 2) starts one `cat-0-lead` session (coordinator). The lead:
1. fetches PAM's clone (`pam_state.sh`), checks the clock/blackout/`pause.json`;
2. screens the S&P 500 by snapshot (`cat_lane.py screen`: |gap| >= 3%, volume_ratio >= 1.5, relaxed from 5% and 2 on 2026-11-24);
3. dispatches one `cat-1-reader` per candidate (parallel), then one `cat-2-reviewer` per readable brief (parallel);
4. writes the verdict log (approve AND reject), re-verifies approvals (`verify`), builds PAM-gate candidate rows (`candidates`), applies the own-book cap (`capcheck`);
5. runs PAM's gate (`gate_batch.py plan` -> broker reads -> `decide`) and dispatches `cat-3-executor` (clone of PAM's executor) only for gate-approved candidates;
6. pushes shards (`cloud/state/cat/**`, `cloud/state/runs/<date>/cat*`) through `pam_state.sh` into PAM's repo, so the order audit sees every approval.

## Safety rules (shared account <ACCOUNT_ID>)
- Same compliance, quota, per-name cap, kill switches (2% daily / 5% portfolio), human override and event blackout as PAM: the lane uses PAM's gate.
- Own book: <= 50% NAV and <= 5 names (`capcheck`). Stop 1.5 ATR14, target 2R. Position exits are PAM's watcher/flatten machinery (flatten dates 25 and 27 Nov); the "3-session time stop" is bounded by those dates, not by a separate timer.
- Fail closed: no source/thesis/invalidation, catalyst older than 24 h, ambiguous direction, tool error = no trade.
- Pause the lane: commit `cloud/state/cat/pause.json` to PAM's repo (any content); delete it to resume. Stop everything: `scripts/p178_override.sh halt` (PAM's override).

## Operate
- Records: the cloud pushes verdicts and ledger into this repo's `cloud/state/cat/` and `cloud/state/runs/<date>/cat*` (no mirror needed; the old `cat_sync.sh` was dropped when CAT moved into P178).
- Dashboard: CAT trades appear on the one dashboard, `./dashboard_live/start_dashboard.sh` (http://127.0.0.1:8178, PAM/CAT filter); verdict files stay in `cloud/state/cat/verdicts/`
- Evidence (approved vs rejected shadow, retire rule): `python3 scripts/cat_evidence.py --verdicts '...' --out docs/EVIDENCE.md`
- Manual tick: `python3 scripts/cat_qca.py run <cat-0-lead id in state/template_ids.json> "TICK MODE=DRY"` (DRY = no executor). `GATE_TEST=<US.XXX>` (DRY only) pushes one synthetic, test-flagged verdict through the gate.
- Schedule: `python3 scripts/cat_schedule.py create|pause|resume|status`. The API has no PATCH/PUT for schedules: to change a cron, `create` the new one, then `pause` the old id.
- Live exits by tag (stop / target / time_flatten / thesis / other / open): `python3 scripts/cat_exits.py --out docs/EXITS.md`. Report `time_flatten` exits separately from stop/target exits.

## Known limits (be honest in the deck)
- Not backtestable (LLM look-ahead): evidence is forward only; at 3 trading days left it will be thin.
- The first dry tick approved 0 of 10 gappers: the reviewer is strict by design (maintained ratings, sector beta and priced-in gaps are rejected).
- Executor/watcher are PAM's code under cat names; watcher sessions are still titled `pam-watch`.
