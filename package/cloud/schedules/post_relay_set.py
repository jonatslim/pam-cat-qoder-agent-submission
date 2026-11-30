#!/usr/bin/env python3
"""Create the pam-1-relay Template and the six PAM Schedules of the contest-end set from the shipped JSON bodies.

build_templates.py / build_schedules.py build the older non-relay design; the relay design that actually ran
(see AI_REBUILD.md section 6) is posted by this script from cloud/templates/pam-1-relay.json and
cloud/schedules/{pam-relay-prime,pam-relay,pam-relay-backup,pam-health-preopen,pam-report-eod,pam-5-flatten-final}.json.

Fill cloud/schedules/rebuild_ids.json first (your ids; written by you after the earlier steps):
  {"environment": "env_..", "identity": "idn_..", "vault_qca": "vault_..",
   "templates": {"pam-0-health": "tmpl_..", "pam-3-executor": "tmpl_..", "pam-4-report": "tmpl_..", "pam-1-relay": "tmpl_.."}}

    python3 cloud/schedules/post_relay_set.py                       # DRY: print what would be posted, no network
    python3 cloud/schedules/post_relay_set.py --template --yes      # POST the pam-1-relay Template (prints id: put it in rebuild_ids.json)
    python3 cloud/schedules/post_relay_set.py --schedules --yes     # POST the 6 PAM schedules, each PAUSED right after creation
    python3 cloud/schedules/post_relay_set.py --pause-all           # the brake: pause every schedule this script created
    python3 cloud/schedules/post_relay_set.py --schedules --yes --leave-armed   # ONLY with a human's explicit go-ahead: places orders on fire

Schedules are created and then paused (POST /schedules/{id}/pause); there is no DELETE (405). The pam-5-flatten-final body is a
one-off for 2026-11-27 (cron 45 12 27 11 *): re-date it before arming. Needs ~/.qoder/qca_pat (QCA_PAT=...); sent to curl on stdin.
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))
BASE = "https://api.qoder.com/api/v1/forward"
# (body file, template role, Schedule name as it ran live)
SCHEDULES = [("pam-relay-prime", "pam-1-relay", "pam-1-relay-prime"), ("pam-relay", "pam-1-relay", "pam-2-relay-tick"),
             ("pam-relay-backup", "pam-1-relay", "pam-3-relay-backup"), ("pam-health-preopen", "pam-0-health", "pam-0-health-preopen"),
             ("pam-report-eod", "pam-4-report", "pam-4-report-eod"), ("pam-5-flatten-final", "pam-3-executor", "pam-5-flatten-final")]
IDS_OUT = os.path.join(ROOT, "cloud", "schedules", "relay_schedule_ids.json")
KEEP = ("name", "description", "identity_id", "template_id", "environment_id", "initial_events", "trigger_policy", "execution")


def load(p):
    with open(os.path.join(ROOT, p)) as fh:
        return json.load(fh)


def pat():
    for line in open(os.path.expanduser("~/.qoder/qca_pat")):
        if line.startswith("QCA_PAT="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("no QCA_PAT= line in ~/.qoder/qca_pat")


def call(method, path, body=None):
    cmd = ["curl", "-sS", "-m", "60", "-X", method, "-H", "@-", "-H", "Content-Type: application/json", "-w", "\nHTTP=%{http_code}", BASE + path]
    if body is not None:
        cmd += ["--data-binary", json.dumps(body)]
    out = subprocess.run(cmd, input="Authorization: Bearer " + pat() + "\n", capture_output=True, text=True).stdout
    txt, _, code = out.rpartition("HTTP=")
    try:
        return int(code.strip()), json.loads(txt.strip() or "{}")
    except ValueError:
        return 0, {"error": out[:300]}


def main():
    a = sys.argv[1:]
    ids = load("cloud/schedules/rebuild_ids.json")
    live = "--yes" in a
    if "--template" in a:
        fid = load("cloud/files/file_ids.json")
        body = load("cloud/templates/pam-1-relay.json")
        body["environment_id"] = ids["environment"]
        body["vaults"] = {ids["vault_qca"]: {"enabled": True}}      # the relay needs the full QCA_PAT to create/message sessions
        body["files"] = {fid["pam_relay.py"]["id"]: {"enabled": True}, fid["tick_prompt.txt"]["id"]: {"enabled": True}}
        print(json.dumps({k: v for k, v in body.items() if k != "system"}, indent=1)[:800])
        if live:
            st, j = call("POST", "/templates", body); print(st, j.get("id"), json.dumps(j)[:300])
        return 0
    if "--schedules" in a:
        made = json.load(open(IDS_OUT)) if os.path.exists(IDS_OUT) else {}
        for fname, tname, live_name in SCHEDULES:
            raw = load("cloud/schedules/%s.json" % fname)
            body = {k: raw[k] for k in KEEP if k in raw}
            body["name"] = live_name
            if ids.get("account_id"):    # the one-off flatten body names the author's paper account in its prompt text
                body = json.loads(json.dumps(body).replace("5830214", str(ids["account_id"])))
            body["identity_id"], body["environment_id"] = ids["identity"], ids["environment"]
            body["template_id"] = ids["templates"][tname]
            print("%-22s %-26s %s" % (body["name"], tname, body["trigger_policy"].get("expression")))
            if live:
                st, j = call("POST", "/schedules", body)
                print("  POST", st, j.get("id"))
                if st // 100 == 2:
                    made[live_name] = j["id"]; json.dump(made, open(IDS_OUT, "w"), indent=1)
                if st // 100 == 2 and "--leave-armed" not in a:
                    st2, j2 = call("POST", "/schedules/%s/pause" % j["id"]); print("  PAUSE", st2, j2.get("status"))
        return 0
    if "--pause-all" in a:      # the brake for this design: pauses every schedule recorded in relay_schedule_ids.json
        for name, sid in (json.load(open(IDS_OUT)) if os.path.exists(IDS_OUT) else {}).items():
            st, j = call("POST", "/schedules/%s/pause" % sid); print(name, st, j.get("status"))
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
