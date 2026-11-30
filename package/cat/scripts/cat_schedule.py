#!/usr/bin/env python3
"""cat-tick schedule: fires cat-0-lead on weekday US-session ticks (America/New_York). `create` makes it PAUSED-by-default off; `pause|resume|status`.
    python3 scripts/cat_schedule.py create [--mode LIVE|DRY] [--cron "..."]   |   pause | resume | status"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import cat_qca as q
ROOT = os.path.dirname(HERE); F = os.path.join(ROOT, "state", "schedule_ids.json")
ENV = "<QCA_ENVIRONMENT_ID>"
def ids(): return json.load(open(F)) if os.path.exists(F) else {}
def main():
    cmd = sys.argv[1]; a = sys.argv[2:]
    if cmd == "create":
        mode = a[a.index("--mode") + 1] if "--mode" in a else "LIVE"
        cron = a[a.index("--cron") + 1] if "--cron" in a else "0 10-15 * * 1-5"
        tid = json.load(open(os.path.join(ROOT, "state", "template_ids.json")))["cat-0-lead"]
        body = {"name": "cat-tick", "identity_id": q.IDENTITY, "template_id": tid, "environment_id": ENV,
                "initial_events": [{"type": "user.message", "content": "TICK MODE=%s. Run one cat tick now per your procedure." % mode}],
                "trigger_policy": {"type": "cron", "expression": cron, "timezone": "America/New_York"},
                "execution": {"timeout_ms": 1500000, "max_concurrent_runs": 1, "max_attempts": 1, "session_mode": "new_session"}}
        st, j = q.call(q.BASE + "/schedules", body); print(st, json.dumps(j)[:400])
        if st // 100 == 2: os.makedirs(os.path.dirname(F), exist_ok=True); json.dump({"cat-tick": j["id"]}, open(F, "w"))
        if st // 100 == 2 and "--leave-armed" not in a:   # created PAUSED: arming is a separate, human-approved step
            st2, j2 = q.call(q.BASE + "/schedules/%s/pause" % j["id"], {}); print("PAUSE", st2, str(j2.get("status", j2))[:80])
    else:
        sid = ids()["cat-tick"]
        if cmd in ("pause", "resume"): st, j = q.call("%s/schedules/%s/%s" % (q.BASE, sid, "pause" if cmd == "pause" else "unpause"), method="POST")
        else: st, j = q.call("%s/schedules/%s" % (q.BASE, sid))
        print(st, json.dumps(j)[:500])
main()
