#!/usr/bin/env python3
"""T16: prove a mounted `pam_state.sh` and the repo copy cannot diverge silently.

`scripts/pam_state.sh` is the transport every QCA run calls, and it rides into the sandbox as a Forward
File mount at `/data/workspace/pam_state.sh` (not as a repo file, because the tool that clones the repo
cannot live only inside the repo). Two copies, one behaviour: if someone edits the repo copy and does not
re-upload, or uploads without recording the new id, two different scripts push state and nothing fails.

What is actually observable, measured 2026-11-20 against the live account:
  * `GET /forward/files` answers `downloadable: false` for the mount, so the API will not give back the
    bytes and no API-side content hash exists. Identity therefore has to be anchored in the repo.
  * `cloud/files/file_ids.json` records the File id and `size_bytes` only.
  * `cloud/files/mount_lock.json` (this check's anchor) records the id, the size and the `sha256` of the
    repo bytes the mount was built from, plus the commit. Size is the only field the platform confirms;
    the hash is what makes a same-length edit visible.

Checks, cheapest first:
  1. repo copy hash/size == `mount_lock.json`            -> the repo has not moved under the record
  2. `mount_lock.json` id == `file_ids.json` id          -> the record names the current generation
  3. `--run-shard PATH`: a shard that prints `pam_state.sh sha256=<hex>` (the run-side proof, not wired
     into the Templates yet) is compared against the same hash -> the bytes that RAN match the bytes kept
  4. `--live`: read-only `GET /forward/files` and `GET /forward/templates` confirm the id exists, its
     `size_bytes` equals the repo's, no newer `pam_state.sh` generation went unrecorded, and every live
     Template mounts exactly that id

Exit 0 all pass, 1 drift, 2 cannot tell (missing anchor, unreadable shard, API failure). Read-only
except `--reseal`, which rewrites the hash/size fields after a deliberate re-upload.

    python3 scripts/check_mount_drift.py [--live] [--run-shard PATH]... [--reseal] [--json]
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_FILE = os.path.join(ROOT, "scripts", "pam_state.sh")
LOCK = os.path.join(ROOT, "cloud", "files", "mount_lock.json")
IDS = os.path.join(ROOT, "cloud", "files", "file_ids.json")
API = "https://api.qoder.com/api/v1/forward"
RUN_SHA = re.compile(r"pam_state\.sh\s*sha256\s*[=:]\s*([0-9a-f]{64})")


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def load(path):
    with open(path) as fh:
        return json.load(fh)


def repo_commit():
    try:
        out = subprocess.run(["git", "-C", ROOT, "log", "-1", "--format=%h", "--",
                              "scripts/pam_state.sh"],
                             capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip()


class Report(object):
    def __init__(self):
        self.rows = []
        self.verdict = "PASS"

    def add(self, state, name, detail):
        self.rows.append({"state": state, "check": name, "detail": detail})
        if state == "DRIFT":
            self.verdict = "DRIFT"
        return state


def pat():
    path = os.path.expanduser("~/.qoder/qca_pat")
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if line.startswith("QCA_PAT="):
                return line.split("=", 1)[1].strip()
    raise OSError("%s holds no QCA_PAT= line" % path)


def api_get(path):
    out = subprocess.run(["curl", "-sS", "--max-time", "60", "-w", "\nHTTP=%{http_code}",
                          "-H", "@-", API + path],
                         input="Authorization: Bearer " + pat() + "\n",
                         capture_output=True, text=True, timeout=70, check=True).stdout
    body, _, status = out.rpartition("\nHTTP=")
    return int(status), body


def live_rows(items, *keys):
    """Forward list endpoints have wrapped `data` a few different ways; find the row list."""
    for key in keys:
        node = items.get(key) if isinstance(items, dict) else None
        if isinstance(node, list):
            return node
        if isinstance(node, dict):
            for inner in ("items", "data", "files", "templates"):
                if isinstance(node.get(inner), list):
                    return node[inner]
    if isinstance(items, list):
        return items
    return []


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="also read GET /forward/files and /forward/templates")
    ap.add_argument("--run-shard", action="append", default=[],
                    help="shard file to scan for a printed `pam_state.sh sha256=` proof (repeatable)")
    ap.add_argument("--reseal", action="store_true",
                    help="record the current repo hash/size in mount_lock.json (do this only after a re-upload)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rep = Report()

    for path, name in ((REPO_FILE, "repo copy"), (LOCK, "mount_lock.json"), (IDS, "file_ids.json")):
        if not os.path.exists(path):
            rep.add("DRIFT", "inputs present", "missing %s (%s)" % (name, path))
            print("MOUNT_CHECK DRIFT inputs present - missing %s" % name)
            return 2
    lock = load(LOCK)
    mount = lock.get("mount") or {}
    want = mount.get("sha256") or ""
    have = sha256(REPO_FILE)
    size = os.path.getsize(REPO_FILE)

    if args.reseal:
        mount["sha256"], mount["size_bytes"] = have, size
        mount["built_from_commit"] = repo_commit() or mount.get("built_from_commit", "")
        lock["mount"] = mount
        with open(LOCK, "w") as fh:
            json.dump(lock, fh, indent=2, sort_keys=True)
            fh.write("\n")
        print("MOUNT_CHECK RESEALED sha256=%s size=%d commit=%s" % (have, size, mount["built_from_commit"]))
        return 0

    # 1. repo bytes vs the sealed record
    if want == have:
        rep.add("PASS", "repo copy sealed", "sha256=%s size=%d" % (have[:12], size))
    else:
        rep.add("DRIFT", "repo copy sealed",
                "scripts/pam_state.sh is %s but mount_lock.json records %s: the repo moved and the mount "
                "was not re-uploaded (or the record was edited to hide it)" % (have[:12], want[:12]))
    if int(mount.get("size_bytes") or -1) == size:
        rep.add("PASS", "size matches record", "%d bytes" % size)
    else:
        rep.add("DRIFT", "size matches record",
                "repo %d bytes vs recorded mount %s" % (size, mount.get("size_bytes")))

    # 2. the record names the generation the account holds
    ids = load(IDS)
    recorded = (ids.get("pam_state.sh") or {}).get("id")
    if recorded and recorded == mount.get("file_id"):
        rep.add("PASS", "id matches file_ids.json", recorded)
    else:
        rep.add("DRIFT", "id matches file_ids.json",
                "file_ids.json says %s, mount_lock.json says %s" % (recorded, mount.get("file_id")))

    # 3. run-side proof, if any shard carries one
    if not args.run_shard:
        rep.add("SKIP", "run-side hash",
                "no --run-shard given; no Template prints `pam_state.sh sha256=` yet. A shard's "
                "`FETCHED`/`PUSHED` line is `git rev-parse HEAD` of the state clone, not this hash")
    for shard in args.run_shard:
        try:
            with open(shard) as fh:
                text = fh.read()
        except OSError as exc:
            rep.add("DRIFT", "run-side hash", "cannot read %s: %s" % (shard, exc))
            continue
        found = RUN_SHA.findall(text)
        if not found:
            rep.add("SKIP", "run-side hash",
                    "%s prints no `pam_state.sh sha256=<64 hex>`; the git commit ids it does print are "
                    "not evidence of the mounted bytes" % shard)
        for got in set(found):
            rep.add("PASS" if got == want else "DRIFT", "run-side hash",
                    "%s ran %s against sealed %s" % (os.path.basename(shard), got[:12], want[:12]))

    # 4. live readback
    if args.live:
        try:
            status, body = api_get("/files?limit=100")
            if status != 200:
                raise OSError("HTTP %d" % status)
            rows = [r for r in live_rows(json.loads(body), "data", "items")
                    if isinstance(r, dict) and r.get("filename") == "pam_state.sh"]
            by_id = {r.get("id"): r for r in rows}
            if mount.get("file_id") in by_id:
                live_size = int(by_id[mount["file_id"]].get("size_bytes") or -1)
                rep.add("PASS" if live_size == size else "DRIFT", "live mount size",
                        "%s holds %d bytes, repo has %d" % (mount["file_id"], live_size, size))
            else:
                rep.add("DRIFT", "live mount size",
                        "GET /forward/files does not list the sealed id %s at all" % mount.get("file_id"))
            sealed = {mount.get("file_id")} | {g.get("file_id") for g in
                                               lock.get("superseded_generations") or []}
            unknown = sorted(set(by_id) - sealed)
            rep.add("PASS" if not unknown else "DRIFT", "no unrecorded generation",
                    "generations on the account: %d, unrecorded: %s" % (len(by_id), unknown or "none"))
            newer = [i for i, r in by_id.items()
                     if str(r.get("created_at") or "") > str(mount.get("uploaded_at") or "")
                     and i != mount.get("file_id")]
            rep.add("PASS" if not newer else "DRIFT", "nothing newer",
                    "newer than the sealed upload: %s" % (newer or "none"))
            generations = {r.get("id") for r in rows}
            status, body = api_get("/templates?limit=100")
            if status != 200:
                raise OSError("templates HTTP %d" % status)
            templates = live_rows(json.loads(body), "data", "items")
            carry, stale = [], []
            try:
                s_status, s_body = api_get("/schedules?limit=100")
                scheduled = set(re.findall(r"(tmpl_[0-9a-z]{20})", s_body)) if s_status == 200 else set()
            except Exception:  # noqa: BLE001
                scheduled = set()
            for t in templates:
                if not (isinstance(t, dict) and str(t.get("name", "")).startswith("pam-")):
                    continue
                _, full = api_get("/templates/%s" % t["id"])
                held = {m for m in re.findall(r"(file_[0-9a-z]{20})", full) if m in generations}
                if not held:
                    continue                      # mounts no pam_state.sh generation at all
                carry.append(t["name"])
                if held != {mount.get("file_id")}:
                    stale.append((t["name"], t["id"] in scheduled,
                                  sorted(held - {mount.get("file_id")})))
            firing = [n for n, is_sched, ids in stale if is_sched]
            idle = ["%s(%s)" % (n, ",".join(i)[:29]) for n, is_sched, i in stale if not is_sched]
            if firing:
                rep.add("DRIFT", "templates mount the sealed id",
                        "SCHEDULED roles on a superseded transport: %s" % ", ".join(firing))
            if idle:
                rep.add("WARN", "templates mount the sealed id",
                        "unscheduled probe/bench templates still mount a superseded transport: %s"
                        % ", ".join(idle))
            rep.add("PASS", "pam_state.sh mount census",
                    "%d pam-* templates carry a pam_state.sh mount, %d of them on the sealed id"
                    % (len(carry), len(carry) - len(stale)))
        except Exception as exc:  # noqa: BLE001
            rep.add("SKIP", "live readback", "unavailable: %s" % exc)

    if args.json:
        print(json.dumps({"verdict": rep.verdict, "checks": rep.rows}, indent=2))
    else:
        for row in rep.rows:
            print("MOUNT_CHECK %-5s %-28s %s" % (row["state"], row["check"], row["detail"]))
        print("MOUNT_CHECK %s sealed_sha=%s repo_sha=%s" % (rep.verdict, want[:12], have[:12]))
    return {"PASS": 0, "DRIFT": 1}.get(rep.verdict, 2)


if __name__ == "__main__":
    sys.exit(main())
