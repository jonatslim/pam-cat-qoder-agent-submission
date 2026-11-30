# CAT lane - second strategy of this entry (added 2026-11-23)

The CAT catalyst lane runs beside PAM on the same paper account <ACCOUNT_ID> as a second, independent strategy: an agent team reads primary-source news for S&P 500 names that gap >= 5% on volume ratio >= 2 (relaxed to 3% and 1.5 on 24 Nov), and trades only unambiguous catalysts, long on a positive surprise and short on a negative one. Its code, templates, skills and docs live in this repo under **`cat/`** (merged 2026-11-28 with its 24-commit history; the old standalone repo `jonatslim/cat_catalyst_lane` is the copy the live cloud templates cloned from during the contest), with every template, schedule, skill and script named `cat-*`.

How it plugs into PAM (no PAM code was changed):
- candidates go through PAM's own `gate_batch.py` / `compliance.py` (same quota, per-name cap, kill switches, human override, blackout), so `order_audit.py` sees an approval for every cat order;
- cloud shards are pushed through `pam_state.sh` into this repo under `cloud/state/cat/**` and `cloud/state/runs/<date>/cat*` (verdict logs: every approve AND reject);
- `cat-3-executor` is a clone of `pam-3-executor`; the per-trade watcher is still PAM's.

Own-book cap: <= 50% of NAV and <= 5 names (`cat_lane.py capcheck`, ledger `cloud/state/cat/ledger.jsonl`). Pause the lane by committing `cloud/state/cat/pause.json`.

Evidence standard: not backtestable (LLM look-ahead); forward only. Thesis, invalidation, runbook and the falsified-ideas record (PAM, ORB, reversed ORB, gap variants, short-term reversal, overnight drift) are in `cat/README.md`, `cat/docs/INVALIDATION.md`, `cat/docs/RUNBOOK.md`.
