#!/usr/bin/env python3
"""On/off switch for the `pam-monitor` Schedule (Florence 2026-11-20: "once the executor places an order,
the monitor babysits it; when flat, it stops firing").

    python3 scripts/monitor_switch.py status    # active | paused
    python3 scripts/monitor_switch.py resume    # after an entry fills and its protection record is pushed
    python3 scripts/monitor_switch.py pause     # monitor, on a book just PROVEN flat at/after 09:30 ET
    python3 scripts/monitor_switch.py rearm     # EOD: resume for tomorrow's 09:00 ET baseline window

The token is the vault credential `QCA_PAT` (vault pam-qca-pat-monitor-switch). It is read from the
environment only, handed to curl on stdin (never argv), and never printed. This script can reach ONE
Schedule id and ONE verb pair; it has no other path to the API, so a confused agent cannot delete, patch or
create anything through it. Exit 0 = the readback shows the wanted status, 1 = it does not, 2 = bad input.
Tests: python3 scripts/test_monitor_switch.py"""
import json
import os
import subprocess
import sys

API = "https://api.qoder.com/api/v1/forward/schedules"
MONITOR_SCHEDULE_ID = "<QCA_SCHEDULE_ID>"   # pam-monitor (cloud/schedules/schedule_ids.json)
WANT = {"resume": "active", "rearm": "active", "pause": "paused"}


def _curl(args, token):
    out = subprocess.run(["curl", "-sS", "--max-time", "30", "-w", "\nHTTP=%{http_code}", "-H", "@-"] + args,
                         input="Authorization: Bearer %s\n" % token, capture_output=True, text=True,
                         timeout=40, check=True).stdout
    body, _, status = out.rpartition("HTTP=")
    return status.strip(), body.strip()


def run(verb, token, curl=_curl):
    """Returns (exit_code, one-line message). `curl` is injectable for the offline test."""
    if verb not in ("status", "resume", "pause", "rearm"):
        return 2, "unknown verb %r" % verb
    if not token:
        return 2, "QCA_PAT is not set in this environment"
    url = "%s/%s" % (API, MONITOR_SCHEDULE_ID)
    if verb != "status":
        status, text = curl(["-X", "POST", url + "/" + ("pause" if verb == "pause" else "unpause")], token)
        if not status.startswith("2"):
            return 1, "%s failed: HTTP %s" % (verb, status)
    status, text = curl([url], token)
    if not status.startswith("2"):
        return 1, "readback failed: HTTP %s" % status
    try:
        got = json.loads(text).get("status")
    except ValueError:
        return 1, "readback was not JSON"
    if verb == "status":
        return 0, "pam-monitor %s" % got
    ok = got == WANT[verb]
    return (0 if ok else 1), "pam-monitor %s (wanted %s after %s)" % (got, WANT[verb], verb)


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    code, msg = run(argv[1], os.environ.get("QCA_PAT", ""))
    print(msg)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
