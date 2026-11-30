#!/usr/bin/env python3
"""N50 human-override state: the one file Florence writes to take control, and the directives it implies.

Lives in git, not in the sandbox: cloud/state/risk/override.json is written on the Mac by
scripts/p178_override.sh, committed and pushed to origin/main, and read by every cloud role from
its fetched clone. A pause that only existed in a session's memory would leave no actor (N80), so
the state has to cross the boundary the same way the risk journal does.

Three rules this module exists to keep straight:
  * the override may only ever make the system MORE conservative;
  * it blocks ENTRIES and nothing else — an exit, a stop close, a risk-reducing close, a quota
    cancellation and the calendar flatten are never refused because of it (skills/pam-risk, N80);
  * `flatten` is a request to the MONITOR, and `manual` only removes the *unmanaged-position*
    close — the daily flatten deadline and the D7 kill switches keep binding either way.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "cloud/state/risk/override.json"

MODES = ("none", "halt", "flatten", "manual")
# Every non-none mode stops a new entry. `manual` belongs here: automation is not the one trading.
ENTRY_BLOCKING = ("halt", "flatten", "manual")
SCHEMA = 1
HISTORY_CAP = 20
# The only schedules this tool is allowed to pause. Monitor/flatten/report/health are never in it.
# 2026-11-20 consolidation: the ONLY entry tick is the relay that wakes the warm lead. pam-lead-tick is the paused
# fallback pipeline: it is never paused OR resumed here (resume-ticks would arm two pipelines on one book).
TICK_SCHEDULES = ("pam-2-relay-tick", "pam-3-relay-backup")
NEVER_PAUSE = ("pam-0-health-preopen", "pam-1-relay-prime", "pam-4-report-eod", "pam-monitor",
               "pam-flatten", "pam-lead-tick", "pam-5-flatten-final")


def now_utc():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def unreadable(path, detail):
    """Fail CLOSED: a file that exists but cannot be understood is treated as the strictest mode."""
    return {"schema": SCHEMA, "status": "unreadable", "mode": "halt", "fail_closed": True,
            "reason": "override.json exists but is unreadable, so entries stay refused: " + detail,
            "by": "fail-closed default", "set_at_utc": None, "ticks_paused": None,
            "entry_blocked": True, "path": str(path), "error": detail}


def read_override(path=DEFAULT_PATH):
    """Return the override state as a dict that always carries `mode` and `entry_blocked`.

    Missing file -> `none` (an unset override is not a halt, or no tick could ever trade).
    Present but broken -> `halt` with fail_closed=True.
    """
    path = Path(path)
    try:
        raw = path.read_text()
    except FileNotFoundError:
        return {"schema": SCHEMA, "status": "absent", "mode": "none", "fail_closed": False,
                "reason": None, "by": None, "set_at_utc": None, "ticks_paused": None,
                "entry_blocked": False, "path": str(path), "error": None}
    except OSError as exc:
        return unreadable(path, "read failed: %s" % exc)
    try:
        record = json.loads(raw)
    except ValueError as exc:
        return unreadable(path, "invalid JSON: %s" % exc)
    if not isinstance(record, dict):
        return unreadable(path, "top level is not an object")
    if record.get("schema") != SCHEMA:
        return unreadable(path, "unsupported schema %r" % (record.get("schema"),))
    mode = record.get("mode")
    if mode not in MODES:
        return unreadable(path, "unknown mode %r (expected one of %s)" % (mode, ", ".join(MODES)))
    ticks = record.get("ticks_paused")
    return {"schema": SCHEMA, "status": "unreadable" if record.get("fail_closed") else "ok",
            "mode": mode, "fail_closed": bool(record.get("fail_closed")),
            "reason": record.get("reason"), "by": record.get("by"),
            "set_at_utc": record.get("set_at_utc"), "history": record.get("history") or [],
            "ticks_paused": ticks if isinstance(ticks, bool) else None,
            "entry_blocked": mode in ENTRY_BLOCKING, "path": str(path), "error": None}


def render(mode, reason, by, previous=None, at=None, ticks_paused=None, source=None):
    """Build the next state file: `at` defaults to the real UTC clock, history is append-only and capped.

    `ticks_paused` mirrors what the QCA schedules last did on this tool's instruction; it is
    bookkeeping only — `status` reads the live schedule state. None means keep the previous value.
    """
    if mode not in MODES:
        raise ValueError("unknown override mode %r" % (mode,))
    at = at or now_utc()
    previous = previous or {}
    history = list(previous.get("history") or [])
    history.append({"at_utc": at, "mode": mode, "reason": reason, "by": by})
    if ticks_paused is None:
        ticks_paused = previous.get("ticks_paused")
    return {"schema": SCHEMA, "mode": mode, "reason": reason, "by": by, "set_at_utc": at,
            "ticks_paused": ticks_paused, "source": source,
            "history": history[-HISTORY_CAP:], "fail_closed": False}


def save(record, path=DEFAULT_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    return str(path)


def directive(override, clock=None):
    """What each role must do under this override, computed rather than remembered.

    A role calls `python3 scripts/override_state.py directive` and obeys the JSON; that keeps the
    behaviour deterministic instead of depending on how a prompt paraphrases the mode.
    """
    mode = (override or {}).get("mode", "none")
    return {
        "mode": mode,
        "fail_closed": bool((override or {}).get("fail_closed")),
        "new_entries": "blocked" if mode in ENTRY_BLOCKING else "allowed",
        # flatten: the monitor closes EVERY open position at market on its next fire.
        "close_all_positions": mode == "flatten",
        # manual: a position Florence opened by hand has no shard record, so rule 6's
        # "unmanaged position" close would liquidate her trade. That one close is suppressed.
        "suppress_unmanaged_position_close": mode == "manual",
        "stop_monitor_still_runs": True,
        "managed_stop_closes_still_run": True,
        "exits_never_blocked": True,
        # The calendar deadline and the D7 kill switches are never taken away by an override.
        "deadline_flatten_applies": True,
        "kill_switches_apply": True,
        "flatten_due": None if clock is None else bool(clock.get("flatten_due")),
        "close_order_slots_required": True,
        "effect": {
            "monitor": "within ~1 minute while a pam-watch session or the pam-monitor fallback is running",
            "entry_ticks": "at the next fire of pam-2-relay-tick (every 15 min); "
                           "`pause-ticks` makes it immediate",
            "compliance_entry": "refuses with human_override_halt on the next --mode entry check "
                                "that reads a clone at or after the override commit",
        },
    }


def plain_effect(mode, previous=None):
    """The 'when does this take effect' paragraph, printed by scripts/p178_override.sh."""
    lines = []
    if mode in ENTRY_BLOCKING:
        lines.append("No new entries: every compliance.py --mode entry check refuses with "
                     "human_override_halt from the moment a run fetches this commit.")
    if mode == "flatten":
        lines.append("The one-minute monitor closes EVERY open position at market on its next fire "
                     "(within ~1 minute), after cancelling resting legs and re-reading the book.")
    if mode == "manual":
        lines.append("The monitor stops closing positions it cannot match to a shard record, so a "
                     "position you opened by hand is left alone. Recorded stops, the flatten "
                     "deadline and the 2%/5% kill switches still apply.")
    if mode == "halt":
        lines.append("Existing positions keep being managed: the stop monitor and any required "
                     "flatten stay alive (N80).")
    if mode == "none":
        lines.append("Override cleared: automation resumes entries at the next tick fire, subject to "
                     "the normal clock, blackout, quota and drawdown checks.")
    lines.append("The monitor sees this within ~1 minute; entry ticks see it at their next fire; "
                 "`pause-ticks` stops the ticks immediately.")
    return lines


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        print("commands: show | directive | effect <mode> | render --mode <m> --reason <r> --by <who>"
              " [--at <iso>] | validate")
        print("flags:    --state-file <path>   (default cloud/state/risk/override.json)")
        return 0
    command = argv[0]
    path = DEFAULT_PATH
    if "--state-file" in argv:
        path = argv[argv.index("--state-file") + 1]
    override = read_override(path)
    if command == "show":
        print(json.dumps(override, indent=2, sort_keys=True))
        return 0
    if command == "effect":
        for line in plain_effect(argv[1] if len(argv) > 1 else override["mode"]):
            print("  " + line)
        return 0
    if command == "directive":
        clock = None
        if "--clock-json" in argv:
            try:
                clock = json.loads(Path(argv[argv.index("--clock-json") + 1]).read_text())
            except (OSError, ValueError):
                clock = None
        print(json.dumps(directive(override, clock), indent=2, sort_keys=True))
        return 0
    if command == "validate":
        print("%s -> mode=%s status=%s entry_blocked=%s"
              % (path, override["mode"], override["status"], override["entry_blocked"]))
        return 0
    if command == "render":
        def flag(name, default=None):
            return argv[argv.index(name) + 1] if name in argv else default
        previous = None
        try:
            previous = json.loads(Path(path).read_text())
        except (OSError, ValueError):
            previous = None
        record = render(flag("--mode"), flag("--reason"), flag("--by"), previous,
                        at=flag("--at"), ticks_paused={"true": True, "false": False}.get(
                            flag("--ticks-paused")), source=flag("--source"))
        print(json.dumps(record, indent=2, sort_keys=True))
        return 0
    print("unknown command %r" % command)
    return 2


if __name__ == "__main__":
    sys.exit(main())
