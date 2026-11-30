#!/usr/bin/env python3
"""Upload the four PAM Skills to QCA Forward and record their ids.

    python3 cloud/skills/upload_skills.py            # create every build/<name>.zip
    python3 cloud/skills/upload_skills.py --list     # GET the current skill set
    python3 cloud/skills/upload_skills.py pam-log    # one skill only

`POST /skills` is multipart and wants the zip to contain exactly one top-level directory holding
`SKILL.md` (measured 2026-11-19: "Invalid skill package: file 'SKILL.md' must be inside a single
top-level directory"). Ids land in cloud/skills/skill_ids.json so build_templates.py can bind them.
"""
import json
import os
import subprocess
import sys

API = "https://api.qoder.com/api/v1/forward/skills"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PAT_FILE = os.path.expanduser("~/.qoder/qca_pat")
IDFILE = os.path.join(ROOT, "cloud", "skills", "skill_ids.json")


def read_pat():
    with open(PAT_FILE) as fh:
        for line in fh:
            line = line.strip()
            if line.startswith("QCA_PAT="):
                return line.split("=", 1)[1].strip()
    raise SystemExit("%s holds no QCA_PAT= line" % PAT_FILE)


def curl(args, pat):
    cmd = ["curl", "-sS", "--max-time", "60", "-w", "\nHTTP=%{http_code}", "-H", "@-"] + args
    return subprocess.run(cmd, input="Authorization: Bearer " + pat + "\n",
                          capture_output=True, text=True, timeout=70, check=True).stdout


def main():
    args = [a for a in sys.argv[1:]]
    pat = read_pat()
    if args == ["--list"]:
        print(curl([API], pat))
        return 0

    zips = sorted(f for f in os.listdir(os.path.join(ROOT, "build")) if f.endswith(".zip"))
    if args:
        zips = [z for z in zips if z[:-4] in args]
    if not zips:
        raise SystemExit("no matching zip in build/ (tried %s)" % args)

    ids = {}
    if os.path.exists(IDFILE):
        with open(IDFILE) as fh:
            ids = json.load(fh)

    failed = False
    for z in zips:
        name = z[:-4]
        out = curl(["-X", "POST", API, "-F", "files=@%s" % os.path.join(ROOT, "build", z)], pat)
        print("=== %s ===%s" % (name, out))
        body, _, status = out.rpartition("HTTP=")
        if status.strip().startswith("2") and '"id"' in body:
            ids[name] = json.loads(body)["id"]
        else:
            failed = True

    with open(IDFILE, "w") as fh:
        json.dump(ids, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print("wrote %s: %s" % (IDFILE, sorted(ids)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
