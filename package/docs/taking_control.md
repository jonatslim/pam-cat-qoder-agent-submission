# Taking control (N50)

One command, run from the repo root on the Mac, takes control away from the automation:

```bash
scripts/p178_override.sh status
```

Nothing else has to be edited, no schedule has to be opened in the console, and no session has to be
found and killed. Every verb writes one small file — `cloud/state/risk/override.json` — commits it
with git plumbing (no checkout, no stash, no touch on anyone else's uncommitted work), pushes it to
`origin/main`, and then re-reads `origin/main` to prove the state actually landed. The cloud reads
that file from its clone, so a pause that exists only inside one session's memory is not a pause
(N80).

| Verb | What it does | What stays alive |
|---|---|---|
| `status` | prints the mode, the reason, who set it, when, and the live schedule state | everything; it is read-only |
| `halt "<reason>"` | no new entries. `compliance.py --mode entry` refuses with `human_override_halt` | the stop monitor, every recorded stop, the 15:45 ET flatten, the 2 %/5 % kill switches |
| `flatten "<reason>"` | halt **plus** the one-minute monitor closes EVERY open position at market | the same; the close itself is the point |
| `manual on "<reason>"` / `manual off` | no automation entries, and your hand-opened positions are **not** treated as "unmanaged" and liquidated | recorded stops, the flatten deadline, the kill switches |
| `resume` | back to normal: `mode: none` | — |
| `pause-ticks` / `resume-ticks` | pauses / resumes only `pam-tick-open`, `pam-tick-morning`, `pam-tick-afternoon` through the QCA API | the monitor, flatten, EOD report and health schedules are refused by name and never touched |

```bash
scripts/p178_override.sh halt "lunch, no new bullets while I read the book"
scripts/p178_override.sh status
scripts/p178_override.sh resume
scripts/p178_override.sh pause-ticks            # makes the halt immediate instead of next-fire
scripts/p178_override.sh resume-ticks
```

Three things this cannot do, on purpose:

- **It cannot make the system less conservative.** `halt`/`flatten`/`manual` all block entries and
  nothing else. No mode cancels a stop, skips the flatten, or disables a kill switch, and the
  flatten deadline is computed by the clock, not by the override.
- **It cannot block an exit.** Exits, risk-reducing closes and quota cancellations are never
  refused because of an override, so the brake can never trap a position open (N80).
- **`pause-ticks` cannot pause the monitor.** Any schedule name other than the three entry ticks is
  refused with exit 2. A monitor that is stopped is a position nobody is watching.

## What "it took effect" means, and how long it takes

The state lives in git, so it crosses into the cloud on the next `git fetch` a run performs:

| Actor | Latency |
|---|---|
| the one-minute monitor | next fire, ~1 minute |
| an entry tick | next fire of that schedule; `pause-ticks` makes it immediate |
| an in-flight session | at its next `pam_state.sh --fetch-only` / clone, i.e. before its next compliance read |

`status` prints both halves: the committed state and the live schedule state, because a mode that
says `ticks_paused: true` while the schedules are running is a lie about the system.

## Is the override actually binding?

`status` answers that from the repo, not from a doc:

```
-- arming: does the code a cloud run executes actually read this file? --
  compliance.check() takes override_path   : NO
  entry gate can refuse human_override_halt: NO
  so this override is                      : NOT ARMED — the mode is recorded and pushed, but the
                                             cloud keeps entering until the N50 hook lands.
```

`NOT ARMED` means the file, the CLI and the semantics are all in place and pushed, but the entry gate
has not yet been wired to read them, so a `halt` alone is not a stop. `BINDING on a cloud entry`
means `origin/main`'s `compliance.py` contains the hook. Either way, **`pause-ticks` is the
immediate-stop half**: it goes through the QCA schedule API instead of depending on any code the
sandbox runs. While the mode is un-armed, the correct move is `halt "<reason>"` **and**
`pause-ticks`. (The API call itself has only been run in `--print-only` so far — a real
pause/unpause against the live schedules is part of the N50 stage-2 proof, not something stage 1 was
allowed to do.)

## If the file is broken

A missing `cloud/state/risk/override.json` means `mode: none` — an unset override is not a halt, or
no tick could ever trade. A file that exists but cannot be understood (bad JSON, wrong schema, an
unknown mode word, an unreadable path) means **`mode: halt`, fail closed**: entries are refused
until a human reads the file. `status` distinguishes the two cases and prints which one it found.

## Order audit (N96) — the after-the-fact half

`scripts/order_audit.py` reconciles every order in the broker's own history against the approvals
that exist in git (gate leg plans, actor shards that say they sent an id, `DECISION_LOG.csv` rows)
and writes `cloud/state/risk/order_audit.json`. An opening order with no approval, a quantity or
price outside the approved leg, a second opening order on the same symbol in the same session, or an
order sent while `halt`/`flatten` was on is a violation — and a violation sets the override to
`halt` with reason `unapproved_order_detected` through the same mechanism above.

```bash
python3 scripts/order_audit.py --print-only --latest 1     # look, change nothing
python3 scripts/order_audit.py                              # write the report, halt on a violation
python3 scripts/order_audit.py --verify-approval <gate-shard.json> --snapshot <fresh-snapshot.json>
```

The last form is the pre-submit half: run it in the same shell as the send and it refuses when an
order appeared after the gate's evidence was captured (`intervening_order_since_evidence`) or when
an order is already resting on that symbol (`duplicate_exposure`). It uses the broker's own book as
the lock, so there is no shared file to corrupt and no second session to pay for.

What it does **not** do: it cannot prevent the first send. The prevention that exists is the
compiled tool surface — live `GET /forward/templates` on 2026-11-20 shows `sim_trade_input_order`,
`sim_trade_cancel_order` and `sim_trade_modify_order` enabled on `pam-3-executor` and on nothing
else, out of 16 live Templates — plus the pre-submit check. Everything after that is detection.

## Drills

`--print-only` on the override command, and `--print-only` on the audit, run the whole decision path
against the real repo and the real committed history and write nothing at all:

```bash
scripts/p178_override.sh status --print-only
scripts/p178_override.sh halt "drill" --print-only
python3 scripts/order_audit.py --print-only --latest 2
python3 -m unittest discover -s scripts -p 'test_override.py'
python3 -m unittest discover -s scripts -p 'test_order_audit.py'
```

Tests: `scripts/test_override.py` (28 cases) and `scripts/test_order_audit.py` (34 cases). No test
places an order, starts a session, or touches `cloud/state/risk/override.json` in the repo.
