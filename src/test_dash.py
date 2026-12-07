#!/usr/bin/env python3
"""Dashboard tests: page, SSE, logger events, calibrate events, all with a fake radio."""
import http.client, json, os, socket, subprocess, sys, tempfile, threading, time

W = tempfile.mkdtemp(prefix="ecl_dash_test_")
SOCK = os.path.join(W, "ev.sock")
os.environ["ECL_SOCK"] = SOCK          # before ecl_pub is imported anywhere
HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
RES = {}


def check(name, ok, info=""):
    RES[name] = bool(ok)
    print(("PASS " if ok else "FAIL ") + name, info, flush=True)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class Sse(threading.Thread):
    def __init__(self, port):
        super().__init__(daemon=True)
        self.port, self.events, self.stop = port, [], False

    def run(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.request("GET", "/events")
        r = c.getresponse()
        self.ctype = r.getheader("Content-Type")
        name = None
        while not self.stop:
            line = r.fp.readline().decode()
            if not line:
                break
            line = line.rstrip("\n")
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: ") and name:
                self.events.append((name, json.loads(line[6:])))
                name = None

    def of(self, n):
        return [d for k, d in self.events if k == n]


def main():
    import synth
    from synth import REMOTES, make_calibration, make_session
    csvp = os.path.join(W, "p.csv")
    open(csvp, "w").write("timestamp_local,person_guess,remote_id,button,level,mode,duration_ms,match_score,who_method,"
                          "carrier_offset_hz,symbol_rate,signal_db,clock_synced,boot_id,boottime_s,raw_bits\n"
                          "2020-01-01T10:00:00.000-08:00,remote_a,x,smooth,3,1,500,1.0,frame,0,1000,-30,yes,abc,1.0,1010\n")
    port = free_port()
    env = dict(os.environ, ECL_CSV=csvp, ECL_DASH_PORT=str(port), ECL_UPLOAD_STATUS=os.path.join(W, "up.txt"), ECL_SYS_POLL_S="1")
    open(os.path.join(W, "up.txt"), "w").write("2026-12-07 08:00:00 PST uploaded OK")
    d = subprocess.Popen([PY, "dashboard.py"], cwd=HERE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(50):
            try:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=2); c.request("GET", "/healthz")
                if c.getresponse().status == 200:
                    break
            except OSError:
                time.sleep(0.1)
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5); c.request("GET", "/")
        r = c.getresponse(); body = r.read().decode()
        check("page loads", r.status == 200 and "E-collar press logger" in body and "EventSource" in body, f"{len(body)} bytes")
        c.close(); c = http.client.HTTPConnection("127.0.0.1", port, timeout=5); c.request("GET", "/api/state")
        st = json.loads(c.getresponse().read())
        check("state preloads history from CSV", len(st["presses"]) == 1 and st["total"]["smooth"] == 1, st["total"])
        sse = Sse(port); sse.start(); time.sleep(0.5)
        check("SSE content type and hello event", sse.ctype == "text/event-stream" and sse.of("hello"))

        from ecl_pub import pub
        pub({"k": "lvl", "t": time.time(), "db": [-50.0, -49.5, -20.2, -48.0]})
        pub({"k": "press", "ts": "2026-12-07T08:30:00.000-08:00", "who": "remote_a", "button": "bumpy", "level": "4", "dur": 700,
             "score": 0.99, "sig": -22, "clock": "yes", "raw": "1010"})
        pub({"k": "press", "ts": "2026-12-07T08:30:05.000-08:00", "who": "unknown", "button": "unmapped", "level": "", "dur": 300,
             "score": "", "sig": -25, "clock": "yes", "raw": "111000"})
        time.sleep(1.6)
        check("synthetic level and presses reach the browser stream", sse.of("lvl") and len(sse.of("press")) == 2,
              f"{len(sse.of('lvl'))} lvl, {len(sse.of('press'))} press")
        pr = sse.of("press")
        check("counters update (bumpy and unknown)", pr[-1]["total"]["unknown"] == 1 and pr[0]["total"]["bumpy"] == 1)
        check("sys events flow", bool(sse.of("sys")) and sse.of("sys")[-1].get("upload", "").endswith("uploaded OK"), sse.of("sys")[-1:] )
        n0 = len(sse.events)

        # logger end to end with fake radio, using the same command line as the service
        cal = os.path.join(W, "calib"); mp = os.path.join(W, "mapping.json")
        make_calibration(cal, REMOTES["remote_a"], seed=11)
        subprocess.run([PY, "calibrate.py", "--remote", "remote_a", "--from-dir", cal, "--mapping", mp], cwd=HERE, check=True, capture_output=True)
        sess = os.path.join(W, "session.cu8"); make_session(sess, [REMOTES["remote_a"]], n=12, seed=5)
        truth = json.load(open(sess.replace(".cu8", "_truth.json")))
        lenv = dict(os.environ, ECL_FAKE_IQ=sess, ECL_FAKE_SPEED="4", ECL_LED_DIR=os.path.join(W, "noled"))
        csv2 = os.path.join(W, "logs", "p.csv")
        subprocess.run([PY, "logger.py", "--mapping", mp, "--csv", csv2], cwd=HERE, env=lenv, capture_output=True, text=True, timeout=120)
        time.sleep(1.0)
        new = sse.events[n0:]
        lv = [d for k, d in new if k == "lvl"]; pp = [d for k, d in new if k == "press"]; ss = [d for k, d in new if k == "status"]
        check("logger publishes level stream", len(lv) > 40, f"{len(lv)} level messages for {os.path.getsize(sess)/2/250000:.0f} s of audio")
        check("logger publishes every press with button, level, who", len(pp) == len(truth) and
              all(p["button"] == t["button"] and str(p["level"]) == str(t["level"]) and p["who"] == "remote_a" for p, t in zip(pp, truth)),
              f"{len(pp)} of {len(truth)}")
        check("logger heartbeat status event", ss and ss[-1]["mode"] == "logging" and ss[-1]["mapped"] is True)
        peak = max(max(d["db"]) for d in lv); floor = sorted(x for d in lv for x in d["db"])[len(lv) * 2]
        check("level shows presses well above noise", peak - floor > 15, f"peak {peak:.1f} dB, floor {floor:.1f} dB")

        # calibrate events (in process, fake radio)
        import test_pi
        n1 = len(sse.events)
        test_pi.test_calibrate_auto(W)
        time.sleep(1.0)
        new = sse.events[n1:]
        cp = [d for k, d in new if k == "press" and d.get("cal")]
        cs = [d for k, d in new if k == "calib" and not d.get("done")]
        done = [d for k, d in new if k == "calib" and d.get("done")]
        st2 = [d for k, d in new if k == "status" and d.get("mode") == "calibrating"]
        check("calibrate publishes 24 prompts and 24 live presses", len(cs) == 24 and len(cp) == 24, f"{len(cs)} prompts, {len(cp)} presses")
        check("calibrate presses are not counted in today's counters", all("today" not in p for p in cp))
        check("calibrate sends done and calibrating heartbeat", bool(done) and bool(st2))
        sse.stop = True
    finally:
        d.terminate()
    bad = [k for k, v in RES.items() if not v]
    print("\nALL PASS" if not bad else "\nFAILED: " + ", ".join(bad))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
