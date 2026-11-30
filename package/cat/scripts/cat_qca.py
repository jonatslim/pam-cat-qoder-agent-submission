#!/usr/bin/env python3
"""cat-lane Qoder Cloud Agent (QCA Forward) helper: create a Template, run one Session and print what the agent did.
Same API as the PAM tooling (https://api.qoder.com/api/v1/forward), same identity/environment; every object this lane creates is named `cat-*`.
    python3 scripts/cat_qca.py create templates/cat-probe.json
    python3 scripts/cat_qca.py run <template_id> "<prompt>" [polls]
The PAT is read from ~/.qoder/qca_pat and goes to curl on stdin, never argv."""
import json, os, subprocess, sys, time
BASE = "https://api.qoder.com/api/v1/forward"
IDENTITY = "<QCA_IDENTITY_ID>"

def pat():
    for line in open(os.path.expanduser("~/.qoder/qca_pat")):
        line = line.strip()
        if line.startswith("QCA_PAT="): return line.split("=", 1)[1].strip()
    raise SystemExit("no QCA_PAT in ~/.qoder/qca_pat")

def call(url, payload=None, method=None):
    cmd = ["curl", "-sS", "--max-time", "90", "-w", "\nHTTP=%{http_code}", url, "-H", "@-"]
    if payload is not None: cmd += ["-X", method or "POST", "-H", "Content-Type: application/json", "--data-binary", json.dumps(payload)]
    elif method: cmd += ["-X", method]
    r = subprocess.run(cmd, input="Authorization: Bearer " + pat() + "\n", capture_output=True, text=True, timeout=120)
    body, _, st = r.stdout.rpartition("\nHTTP=")
    try: j = json.loads(body)
    except ValueError: j = {"raw": body[:400]}
    return int(st) if st.isdigit() else 0, j

def text_of(ev):
    c = ev.get("content")
    if isinstance(c, str): return c
    return "\n".join((b.get("text") or b.get("content") or "") for b in (c or []) if isinstance(b, dict))

def run(template_id, prompt, polls=40, title=None):
    st, j = call(BASE + "/sessions", {"identity_id": IDENTITY, "template_id": template_id, "title": title or "cat run %s" % time.strftime("%H%M%S")})
    if st // 100 != 2: print("session create", st, j); return None
    sid = j["id"]; print("session", sid)
    st, j = call("%s/sessions/%s/events" % (BASE, sid), {"events": [{"type": "user.message", "content": [{"type": "text", "text": prompt}]}]})
    if st // 100 != 2: print("first message", st, j); return sid
    seen = set()
    for _ in range(polls):
        time.sleep(15)
        st, j = call("%s/sessions/%s/events?limit=100" % (BASE, sid))
        if st // 100 != 2: print("poll", st); continue
        for ev in j.get("data") or []:
            k = ev.get("id") or json.dumps(ev, sort_keys=True)[:100]
            if k in seen: continue
            seen.add(k); t = text_of(ev)
            if t: print("[%s] %s" % (ev.get("type"), t[:6000]))
        s2, sj = call("%s/sessions/%s" % (BASE, sid))
        if (sj.get("status") or "") in ("idle", "completed", "finished", "ended", "closed", "failed", "error", "stopped"): break
    return sid

if __name__ == "__main__":
    if sys.argv[1] == "create":
        st, j = call(BASE + "/templates", json.load(open(sys.argv[2]))); print(st, json.dumps(j)[:600])
    elif sys.argv[1] == "run":
        run(sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 40)
