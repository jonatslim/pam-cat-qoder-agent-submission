#!/usr/bin/env python3
"""Create/update the cat-* Forward Templates (children first). Bases the tool surface on the PAM templates (same moomoo MCP, vaults, mounts)
so the shared-account safety stays identical; only identity and prompts are cat's.
    python3 scripts/build_cat_templates.py [--upload-files] [--create]"""
import json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import cat_qca as q
PAM = os.path.join(ROOT, "..", "cloud") + os.sep   # cat/ lives inside the PAM repo (and inside the submission package)
def pam(name): return json.load(open(PAM + "templates/%s.json" % name))
def prompt(n): return open(os.path.join(ROOT, "prompts", n + ".md")).read().strip() + "\n"

def upload(path):
    cmd = ["curl", "-sS", "--max-time", "90", "-H", "@-", "-F", "file=@" + path, q.BASE + "/files"]
    r = subprocess.run(cmd, input="Authorization: Bearer " + q.pat() + "\n", capture_output=True, text=True)
    return json.loads(r.stdout)

def readonly(base, name, desc, system):
    b = {k: base[k] for k in ("model", "environment_id", "mcp_servers", "tools", "vaults") if k in base}
    b.update(name=name, description=desc, system=system); return b

def main():
    lead_base, exe_base = pam("pam-2-lead"), pam("pam-3-executor")
    fid = json.load(open(os.path.join(ROOT, "state", "file_ids.json"))) if os.path.exists(os.path.join(ROOT, "state", "file_ids.json")) else {}
    if "--upload-files" in sys.argv:
        r = upload(os.path.join(HERE, "cat_lane.py")); print("upload", r.get("id"), r.get("name"))
        fid["cat_lane.py"] = r["id"]; os.makedirs(os.path.join(ROOT, "state"), exist_ok=True); json.dump(fid, open(os.path.join(ROOT, "state", "file_ids.json"), "w"), indent=1)
    reader = readonly(lead_base, "cat-1-reader", "CAT lane: reads the primary news text for one gapping S&P 500 stock and classifies the surprise. Read-only.", prompt("cat-1-reader"))
    reviewer = readonly(lead_base, "cat-2-reviewer", "CAT lane: independent red team that tries to reject a catalyst trade. Read-only.", prompt("cat-2-reviewer"))
    exe = dict(exe_base); exe["name"] = "cat-3-executor"
    exe["description"] = "CAT lane executor: PAM's executor surface, identity cat. " + exe_base["description"]
    exe["system"] = exe_base["system"].replace("You are pam-3-executor, the only role that sends orders", "You are cat-3-executor of the CAT catalyst lane (a clone of PAM's executor on the same paper account; its trades are setup_class CAT-catalyst), the only CAT role that sends orders", 1)
    exe["system"] = exe["system"].replace("DO NOT READ THE SCRIPTS", "CAT PARAMS: your task may name a params file (/tmp/cat/cat_params.csv, risk $250 per trade). When it does, add `--params <that file>` to the plan, decide and fast commands you run; it is the only change to them.\n\nDO NOT READ THE SCRIPTS", 1)
    lead = readonly(lead_base, "cat-0-lead", "CAT catalyst lane coordinator: gap screen, news reader/reviewer agents, PAM gate, cat executor.", prompt("cat-0-lead"))
    lead["files"] = dict(lead_base.get("files") or {}); 
    if "cat_lane.py" in fid: lead["files"][fid["cat_lane.py"]] = {"enabled": True}
    _sk = os.path.join(ROOT, "..", "cloud", "skills", "skill_ids.json")   # upload_skills.py records cat-catalyst-lane here (zip it into build/ first)
    lead["skills"] = [{"type": "custom", "skill_id": json.load(open(_sk)).get("cat-catalyst-lane", "<QCA_SKILL_ID>")}]   # cat-catalyst-lane
    if "--patch" in sys.argv:
        ids = json.load(open(os.path.join(ROOT, "state", "template_ids.json")))
        want = {"cat-1-reader": reader, "cat-2-reviewer": reviewer, "cat-3-executor": exe, "cat-0-lead": lead}
        only = [a for a in sys.argv if a.startswith("cat-")] or list(want)
        for n in only:
            b = want[n]; payload = {"name": n, "system": b["system"], "description": b["description"]}
            if b.get("files") is not None: payload["files"] = b["files"]
            if b.get("skills") is not None: payload["skills"] = b["skills"]
            st, j = q.call("%s/templates/%s" % (q.BASE, ids[n]), payload); print("PATCH", n, st, (j.get("id") or j) if st == 200 else str(j)[:200])
        return
    if "--create" not in sys.argv:
        for n, b in (("cat-1-reader", reader), ("cat-2-reviewer", reviewer), ("cat-3-executor", exe), ("cat-0-lead", lead)):
            json.dump(b, open(os.path.join(ROOT, "templates", n + ".json"), "w"), indent=1); print("wrote", n, len(b["system"]))
        return
    ids = {}
    st, have = q.call(q.BASE + "/templates?limit=100"); have = {t["name"]: t["id"] for t in have.get("data") or []}
    for n, b in (("cat-1-reader", reader), ("cat-2-reviewer", reviewer), ("cat-3-executor", exe)):
        if n in have: print("exists", n, have[n]); ids[n] = have[n]; continue
        st, j = q.call(q.BASE + "/templates", b); print(n, st, j.get("id") or j); ids[n] = j.get("id")
    lead["multiagent"] = {"type": "coordinator", "agents": [{"type": "agent", "template_id": ids[n]} for n in ("cat-1-reader", "cat-2-reviewer", "cat-3-executor")]}
    if "cat-0-lead" in have: print("exists cat-0-lead", have["cat-0-lead"]); ids["cat-0-lead"] = have["cat-0-lead"]
    else:
        st, j = q.call(q.BASE + "/templates", lead); print("cat-0-lead", st, j.get("id") or j); ids["cat-0-lead"] = j.get("id")
    json.dump(ids, open(os.path.join(ROOT, "state", "template_ids.json"), "w"), indent=1)
main()
