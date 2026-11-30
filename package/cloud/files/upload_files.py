#!/usr/bin/env python3
"""Mount the PAM input files into QCA Forward and record their ids.

    python3 cloud/files/upload_files.py            # upload every file in MOUNTS
    python3 cloud/files/upload_files.py --list     # GET what the account already holds

`POST /files` is multipart and the field is **`file`, singular** — measured 2026-11-19: `-F files=@…`
returns "file is required" here even though `POST /skills` wants the plural. Uploaded files mount at
`/data/workspace/<filename>` inside a run (§5.9 item 9), which is the belt to `cloud/state/`'s braces:
a run that cannot clone still has its parameters.

Re-running uploads duplicates — Forward has no upsert. Ids land in cloud/files/file_ids.json, which is
the only place the current generation is recorded; the older ids simply stop being referenced.
"""
import json
import os
import subprocess
import sys

API = "https://api.qoder.com/api/v1/forward/files"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PAT_FILE = os.path.expanduser("~/.qoder/qca_pat")
IDFILE = os.path.join(ROOT, "cloud", "files", "file_ids.json")

MOUNTS = [
    "cloud/state/inputs/pam_params.csv",
    "cloud/state/inputs/closed_dates.csv",
    "cloud/state/inputs/event_blackout.csv",
    "cloud/universe/sp500_moomoo.csv",
    "cloud/state/logs/DECISION_LOG.csv",
    # The transport rides as a mount, not as a repo file: the script that clones the repo has to be
    # reachable before the clone exists. Measured the hard way 2026-11-19.
    "scripts/pam_state.sh",
    # Warm-session relay (2026-11-20): the script + the tick procedure it sends to the warm lead session.
    "cloud/sessions/pam_relay.py",
    "cloud/templates/tick_prompt.txt",
    # auto-tuner (2026-11-23): the relay runs it at the start of every tick, in the cloud, never on the Mac
    "scripts/tune_pace.py",
    "scripts/tuning_overlay.py",
]


def read_pat():
    with open(PAT_FILE) as fh:
        for line in fh:
            line = line.strip()
            if line.startswith("QCA_PAT="):
                return line.split("=", 1)[1].strip()
    raise SystemExit("%s holds no QCA_PAT= line" % PAT_FILE)


def curl(args):
    return subprocess.run(["curl", "-sS", "--max-time", "60", "-w", "\nHTTP=%{http_code}", "-H", "@-"] + args,
                          input="Authorization: Bearer " + read_pat() + "\n",
                          capture_output=True, text=True, timeout=70, check=True).stdout


def main():
    if sys.argv[1:] == ["--list"]:
        print(curl([API + "?limit=100", ]))
        return 0
    ids = {}
    if os.path.exists(IDFILE):
        with open(IDFILE) as fh:
            ids = json.load(fh)
    only = [a for a in sys.argv[1:] if not a.startswith("-")]
    mounts = [m for m in MOUNTS if not only or os.path.basename(m) in only]
    failed = not mounts
    for rel in mounts:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            print("MISS %s" % rel)
            failed = True
            continue
        out = curl(["-X", "POST", API, "-F", "file=@%s" % path])
        body, _, status = out.rpartition("HTTP=")
        if not status.strip().startswith("2"):
            print("FAIL %-38s %s" % (rel, body.strip()[:160]))
            failed = True
            continue
        rec = json.loads(body)
        ids[rec["filename"]] = {"id": rec["id"], "size_bytes": rec["size_bytes"]}
        print("OK   %-38s %s %s bytes" % (rel, rec["id"], rec["size_bytes"]))
    with open(IDFILE, "w") as fh:
        json.dump(ids, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print("wrote %s: %s" % (IDFILE, sorted(ids)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
