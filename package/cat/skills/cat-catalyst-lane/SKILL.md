---
name: cat-catalyst-lane
description: Reusable template for a catalyst-driven trading lane on a Qoder Cloud Agent (QCA) team - mechanical candidate screen, news-reading agent, red-team reviewer, fail-closed verdict schema, shared-account risk path and forward invalidation test. Use to stand up a second strategy lane beside an existing one.
---
# CAT catalyst lane (template)

Use this skill to build a second strategy lane that shares a broker account with an existing lane without weakening its risk controls.

## Shape
1. **Mechanical screen (script, not an agent):** a rule finds candidates (here: S&P 500, |gap| >= 3%, volume_ratio >= 1.5 since 2026-11-24, 5% and 2 before). The agent can never add a name.
2. **Reader agent (read-only):** reads the primary text (`news_search`), returns a JSON brief with cited items (title, published_ms). Never cites an item that was not returned; "unclear" beats guessing.
3. **Reviewer agent (read-only, adversarial):** tries to REJECT: direction supported? already priced in? alternative explanation? concrete invalidation. When in doubt, reject.
4. **Process gate (script):** `cat_lane.py verify` fails closed - no source / thesis / invalidation, source older than 24 h, ambiguous or contradictory direction -> reject.
5. **Own-book cap (script):** `cat_lane.py capcheck` - lane notional <= 50% NAV, <= 5 names.
6. **Shared risk path:** candidates go through the SAME compliance gate as the other lane (sizing, 200-order quota, per-name cap, kill switches, human override, blackout) and the same executor/watcher, so the order audit sees approvals.
7. **Forward evidence:** log EVERY verdict (approve and reject) before outcomes exist; `cat_evidence.py` replays approved vs rejected-shadow. Retire the lane if after 20 closed approved trades approved PF < 1.0 or approved avg R <= shadow avg R.

## To adapt
Change the screen rule and the thesis text in `docs/INVALIDATION.md`; keep steps 2-7. Name every template, schedule, skill and script with your lane prefix.

## Files
`scripts/cat_lane.py` (screen/verify/candidates/capcheck/ledger), `scripts/cat_evidence.py`, `scripts/build_cat_templates.py`, `prompts/*.md`, `schemas/verdict.schema.json`, `docs/INVALIDATION.md`.
