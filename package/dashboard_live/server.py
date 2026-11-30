#!/usr/bin/env python3
"""P178 live dashboard server. Stdlib only, localhost only.

Every poll_sec: sync own clone, rebuild the model. LIVE view = newest model (updates the moment
something changes). HISTORY = at most ONE snapshot per period (period_min, floor 15): the first
poll inside a new period saves the state if it differs from the last saved snapshot.
"""
import hashlib, http.server, json, os, threading, time, datetime as dt
from urllib.parse import urlparse, parse_qs
import collect

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
HIST = os.path.join(DATA, "history")
CFG = json.load(open(os.path.join(HERE, "config.json")))
PERIOD = max(15, int(CFG.get("period_min", 15)))
LOCK = threading.Lock()
LIVE = {"model": None, "updated": None, "version": 0, "hash": None, "last_check": None, "error": None}


def digest(m):
    core = {k: v for k, v in m.items() if k != "sync"}
    core["head"] = m["sync"]["head"]
    return hashlib.sha1(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()


def slot_of(t):
    s = int(t.timestamp()) // (PERIOD * 60) * (PERIOD * 60)
    return dt.datetime.fromtimestamp(s, dt.timezone.utc)


def last_snapshot():
    fs = sorted(f for f in os.listdir(HIST) if f.endswith(".json")) if os.path.isdir(HIST) else []
    if not fs:
        return None
    return json.load(open(os.path.join(HIST, fs[-1])))


def save_snapshot(m, h, now):
    os.makedirs(HIST, exist_ok=True)
    slot = slot_of(now)
    sid = slot.strftime("%Y%m%dT%H%MZ")
    snap = {"id": sid, "slot_utc": slot.isoformat(), "saved_utc": now.isoformat(), "period_min": PERIOD,
            "hash": h, "model": m}
    tmp = os.path.join(HIST, sid + ".tmp")
    with open(tmp, "w") as f:
        json.dump(snap, f, default=str)
    os.replace(tmp, os.path.join(HIST, sid + ".json"))


def cycle():
    now = dt.datetime.now(dt.timezone.utc)
    ok = collect.sync()
    m = collect.build_model(ok)
    h = digest(m)
    with LOCK:
        LIVE["last_check"] = now.isoformat()
        LIVE["error"] = None if ok[0] else ok[2]
        if h != LIVE["hash"]:
            LIVE.update(model=m, hash=h, updated=now.isoformat(), version=LIVE["version"] + 1)
    if collect.offline():        # shipped package: read the saved evidence, write nothing
        return
    prev = last_snapshot()
    if prev is None or (prev["hash"] != h and slot_of(now).isoformat() != prev["slot_utc"]):
        save_snapshot(m, h, now)


def loop():
    while True:
        try:
            cycle()
        except Exception as e:
            with LOCK:
                LIVE["error"] = "cycle error: %r" % e
        time.sleep(CFG.get("poll_sec", 60))


def history_list():
    out = []
    for f in sorted(os.listdir(HIST), reverse=True) if os.path.isdir(HIST) else []:
        if not f.endswith(".json"):
            continue
        try:
            s = json.load(open(os.path.join(HIST, f)))
            st = s["model"]["stats"]
            out.append({"id": s["id"], "slot_utc": s["slot_utc"], "head": s["model"]["sync"]["head"],
                        "trades": st["trades"], "net_pnl": st["net_pnl"], "last_bar_et": s["model"].get("last_bar_et")})
        except Exception:
            pass
    return out


class H(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            return self._send(200, open(os.path.join(HERE, "index.html"), "rb").read(), "text/html; charset=utf-8")
        if u.path == "/api/state":
            with LOCK:
                d = dict(LIVE)
            d["period_min"] = PERIOD
            return self._send(200, json.dumps(d, default=str), "application/json")
        if u.path == "/api/history":
            return self._send(200, json.dumps(history_list()), "application/json")
        if u.path == "/design_cards.json":
            p = os.path.join(HERE, "design_cards.json")
            if os.path.isfile(p):
                return self._send(200, open(p, "rb").read(), "application/json; charset=utf-8")
            return self._send(404, "[]", "application/json")
        if u.path == "/api/snapshot":
            sid = os.path.basename(parse_qs(u.query).get("id", [""])[0])
            p = os.path.join(HIST, sid + ".json")
            if sid and os.path.isfile(p):
                return self._send(200, open(p, "rb").read(), "application/json")
            return self._send(404, "{}", "application/json")
        self._send(404, "not found", "text/plain")

    def log_message(self, *a):
        pass


def smoke():
    """--smoke: serve on an ephemeral port, GET / and /api/state, compare with expected.json. Offline, then exit."""
    import urllib.request
    exp = json.load(open(os.path.join(HERE, "expected.json")))
    cycle()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    page = urllib.request.urlopen(base + "/").read().decode()
    st = json.loads(urllib.request.urlopen(base + "/api/state").read())["model"]
    srv.shutdown()
    ok = [("page served", "Results tally" in page and "Risk limits" in page),
          ("state trades == %d" % exp["trades"], st["stats"]["trades"] == exp["trades"]),
          ("tally NAV change", abs(st["tally"]["nav_change"] - exp["nav_change"]) < 0.01)]
    for label, good in ok:
        print("  %s %s" % ("ok  " if good else "FAIL", label))
    print("dashboard_live smoke: %d checks, %d failed" % (len(ok), sum(not g for _, g in ok)))
    return 0 if all(g for _, g in ok) else 1


if __name__ == "__main__":
    import sys
    if "--smoke" in sys.argv:
        sys.exit(smoke())
    if collect.offline():
        print("offline mode: reading saved evidence, no git sync, no history writes", flush=True)
    else:
        os.makedirs(HIST, exist_ok=True)
    threading.Thread(target=loop, daemon=True).start()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", CFG["port"]), H)
    print("P178 dashboard on http://127.0.0.1:%d  (period %d min)" % (CFG["port"], PERIOD), flush=True)
    srv.serve_forever()
