#!/usr/bin/env python3
"""cat-lane LIVE exits tagged by how they ended: stop | target | time_flatten | thesis | other | open.
Why: the contest flattens everything on 25 Nov 13:45 ET and 27 Nov 12:45 ET, so a CAT position can be closed by the clock after 1-2 sessions
instead of by its stop/target. Those exits must not be read as thesis wins/losses; this report keeps them apart.
Sources (read-only, `git show origin/main` in PAM's repo, nothing checked out): cloud/state/cat/ledger.jsonl (which symbols/days are CAT)
and cloud/state/protection/<SYM>.json (status, closed_reason written by `protection.py close --reason ...`).
    python3 scripts/cat_exits.py [--out docs/EXITS.md]"""
import argparse, json, os, subprocess
from datetime import datetime
PAM = os.environ.get("PAM_REPO", os.path.expanduser("~/code/178_study_moomoo_qoder_pam"))
def show(path):
    r = subprocess.run(["git", "-C", PAM, "show", "origin/main:" + path], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None
def tag(reason):
    r = (reason or "").lower()
    if r.startswith("stop"): return "stop"
    if r.startswith("target") or r.startswith("tp"): return "target"
    if any(k in r for k in ("flatten", "close_out", "deadline", "time", "eod", "session_end")): return "time_flatten"
    if any(k in r for k in ("thesis", "invalid", "retract")): return "thesis"
    return "other" if r else "other"
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out"); a = ap.parse_args()
    subprocess.run(["git", "-C", PAM, "fetch", "-q", "origin", "main"])
    led = [json.loads(l) for l in (show("cloud/state/cat/ledger.jsonl") or "").splitlines() if l.strip()]
    rows = []; seen = set()
    for e in led:
        if e["symbol"] in seen: continue   # one row per symbol; a re-entry of the same name would need the log to disambiguate
        seen.add(e["symbol"])
        p = show("cloud/state/protection/%s.json" % e["symbol"].replace(".", "_"))
        rec = json.loads(p) if p else {}
        opened = rec.get("opened_session_date") or e["date"]
        status = rec.get("status", "unknown")
        t = "open" if status == "open" else (tag(rec.get("closed_reason")) if status == "closed" else "unknown")
        rows.append((e["symbol"], rec.get("direction", "?"), opened, rec.get("entry_fill", "?"), t, rec.get("closed_reason") or "", (rec.get("updated_at") or "")[:16]))
    out = ["# CAT live exits by tag (%s)" % datetime.now().strftime("%Y-%m-%d %H:%M"), "",
           "| symbol | dir | opened | entry | tag | closed_reason (raw) | updated (UTC) |", "|---|---|---|---|---|---|---|"]
    out += ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]
    n = {}
    for r in rows: n[r[4]] = n.get(r[4], 0) + 1
    out += ["", "Counts: " + ", ".join("%s %d" % kv for kv in sorted(n.items())) if n else "No CAT positions yet.",
            "", "`time_flatten` exits ended by the contest clock (25 Nov 13:45 ET / 27 Nov 12:45 ET), not by the stop, the target or the thesis; "
            "report them separately and do not count them as a thesis win or loss. Unknown raw reasons fall in `other`: check them by hand."]
    txt = "\n".join(out); print(txt)
    if a.out: open(a.out, "w").write(txt + "\n")
main()
