# Agent system prompts (Markdown export)

Every PAM and CAT agent of this entry as one readable file: role, model, tools (and the tools that are denied), schedule trigger, and the full system prompt. They are generated from `cloud/templates/*.json` and `cat/templates/*.json` by `scripts/build_package.py`; the JSON files are the deployable source, the `.md` files are the reference copy. All QCA ids are placeholders: provision your own with `cloud/templates/build_templates.py`.

## Multi-agent flow

```text
PAM  (every 15 min, 09:30-16:00 ET, Mon-Fri)
  cron -> pam-1-relay  --wakes-->  pam-2-lead   (warm session, pre-warmed at ~25 min, rotated at ~45 min)
                                     |  scan + gate run inline as scripts (scan.py, sizing.py, compliance.py)
                                     |  candidates only if the gate passes
                                     +--> pam-3-executor  (clears the entry itself, places paper legs, MONITOR mode = stop clock)
                                     +--> pam-4-report    (sole writer of DECISION_LOG.csv, session report)
  09:15 ET  pam-0-health (pre-open liveness)        15:45 ET  flatten (executor, MONITOR/flatten mode)

CAT  (hourly 10:00-15:00 ET, relaxed gap screen 3% / vol ratio 1.5)
  cat-tick -> cat-0-lead --mechanical screen (cat_lane.py)--> candidates
                 +--> cat-1-reader   (one per candidate, parallel, reads the primary news text)
                 +--> cat-2-reviewer (independent red team, tries to reject)
                 +--> PAM gate (same compliance / risk path as PAM)
                 +--> cat-3-executor (same executor surface, identity cat)
  every verdict, approved AND rejected, is logged before the outcome exists (docs/INVALIDATION.md)
```

Safety design shared by all agents: the broker's order tools are denied in every template that is not an executor, and even the executors are limited to the paper (simulated) trading tools; `scripts/compliance.py --mode entry` is the authority that clears each entry, the model's own reasoning is not.

## Index

| Agent | Role | File |
| --- | --- | --- |
| `cat-0-lead` | Lead / coordinator (CAT) | [prompts/cat-0-lead.md](cat-0-lead.md) |
| `cat-1-reader` | Reader (CAT) | [prompts/cat-1-reader.md](cat-1-reader.md) |
| `cat-2-reviewer` | Red-team reviewer (CAT) | [prompts/cat-2-reviewer.md](cat-2-reviewer.md) |
| `cat-3-executor` | Executor (CAT) | [prompts/cat-3-executor.md](cat-3-executor.md) |
| `cat-probe` | Probe (CAT, development) | [prompts/cat-probe.md](cat-probe.md) |
| `pam-0-health` | Health check (PAM) | [prompts/pam-0-health.md](pam-0-health.md) |
| `pam-1-relay` | Relay (PAM) | [prompts/pam-1-relay.md](pam-1-relay.md) |
| `pam-2-lead` | Lead / coordinator (PAM) | [prompts/pam-2-lead.md](pam-2-lead.md) |
| `pam-3-executor` | Executor (PAM) | [prompts/pam-3-executor.md](pam-3-executor.md) |
| `pam-4-report` | Reporter (PAM) | [prompts/pam-4-report.md](pam-4-report.md) |
| `pam-gate` | Gate (PAM, sub-agent form) | [prompts/pam-gate.md](pam-gate.md) |
| `pam-scan` | Scanner (PAM, sub-agent form) | [prompts/pam-scan.md](pam-scan.md) |
