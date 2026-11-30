#!/usr/bin/env python3
"""D3 wait: be 30 s past the M15 bar close before reading data, and never wait longer than that.

    python3 scripts/wait_bar_close.py            # prints WAIT <s> ... / NOWAIT ..., then LABEL <HHMM>

2026-11-20 live: the lead computed this wait itself, took the NEXT quarter-hour boundary at 10:30:26 ET
(10:45:30) and slept for it - a 15 minute sleep inside a tick that looked like a hung tool call for 4 min until it
was interrupted. The wait is one subtraction, so it lives here, with a hard cap, and the roles only run it.

The LABEL line is the tick label: the ET time of the latest 15-minute boundary at or before the moment the wait ends,
which is the bar-END time of the bar that just closed (a kline's time_key is its end). 2026-11-20 11:00:12 ET: the lead
derived the label itself, called the 10:45 bar "just closed", found the 1045 shards already there and skipped a
whole tick. The label is printed here so no role ever works it out.

Rule: the bar that just closed is the one at the latest 15-minute boundary B at or before now. If now is inside
[B, B+30 s) wait until B+30 s. If the tick is EARLY (inside the last 20 s before a boundary) wait through that
boundary to B+30 s. Otherwise do not wait at all: the bar closed long enough ago. The sleep is capped at 60 s.
"""
import argparse
import datetime
import time
import zoneinfo

ET = zoneinfo.ZoneInfo("America/New_York")
BAR = 15 * 60
SETTLE = 30          # D3: 30 s after the bar close
EARLY = 20           # a tick this close before a boundary waits for it
CAP = 60


def plan(now):
    """-> (seconds to wait, HHMM of the bar waited for or None). Pure: `now` is an aware datetime."""
    sod = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elapsed = (now - sod).total_seconds()
    since = elapsed % BAR                      # seconds past the latest boundary
    boundary = sod + datetime.timedelta(seconds=elapsed - since)
    if since < SETTLE:
        wait, bar = SETTLE - since, boundary
    elif BAR - since <= EARLY:
        wait, bar = (BAR - since) + SETTLE, boundary + datetime.timedelta(seconds=BAR)
    else:
        return 0.0, None
    return min(wait, CAP), bar.strftime("%H%M")


def label_of(now, wait):
    """HHMM of the latest 15-minute boundary at or before `now + wait` (ET)."""
    after = now + datetime.timedelta(seconds=wait)
    sod = after.replace(hour=0, minute=0, second=0, microsecond=0)
    elapsed = (after - sod).total_seconds()
    return (sod + datetime.timedelta(seconds=elapsed - elapsed % BAR)).strftime("%H%M")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--now", help="tests only: an ISO time with offset")
    ap.add_argument("--half", choices=tuple("ABCDEFGH"), help="two-lead mode: the label gets the half letter (1445A) so the two leads never share a filename")
    a = ap.parse_args(argv)
    now = datetime.datetime.fromisoformat(a.now) if a.now else datetime.datetime.now(ET)
    wait, bar = plan(now.astimezone(ET))
    local = now.astimezone(ET)
    if not wait:
        print("NOWAIT the latest bar closed more than %d s ago" % SETTLE)
    else:
        print("WAIT %.1f s for the %s bar + %d s (now %s ET)" % (wait, bar, SETTLE, local.strftime("%H:%M:%S")))
        if not a.now:
            time.sleep(wait)
    print("LABEL %s%s" % (label_of(local, wait), a.half or ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
