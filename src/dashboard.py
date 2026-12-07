#!/usr/bin/env python3
"""Live dashboard for the e-collar press logger. Standard library only.

  python3 dashboard.py            serves http://<pi>:8080

Receives events from logger.py / calibrate.py on a local Unix datagram socket (see ecl_pub.py) and
streams them to browsers with Server-Sent Events. It never touches the radio and is read-only.
Endpoints: /  (page)   /events  (SSE stream)   /api/state  (JSON snapshot)   /healthz
"""
import collections
import csv
import datetime as dt
import json
import os
import queue
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
SOCK = os.environ.get("ECL_SOCK", "/run/ecl/events.sock")
CSV = os.environ.get("ECL_CSV", os.path.expanduser("~/ecl/logs/presses.csv"))
UPLOAD_STATUS = os.environ.get("ECL_UPLOAD_STATUS", os.path.expanduser("~/ecl/upload_status.txt"))
PORT = int(os.environ.get("ECL_DASH_PORT", "8080"))
TZ = ZoneInfo(os.environ.get("ECL_TZ", "America/Los_Angeles"))
BUTTONS = ("smooth", "bumpy", "side", "unknown")
SYS_POLL_S = float(os.environ.get("ECL_SYS_POLL_S", "5"))


def bucket(button):
    return button if button in ("smooth", "bumpy", "side") else "unknown"


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.presses = collections.deque(maxlen=300)
        self.levels = collections.deque(maxlen=900)  # about 60 s at 15 per second
        self.status = {}
        self.status_t = 0.0
        self.sysinfo = {}
        self.calib = None
        self.day = ""
        self.today = {b: 0 for b in BUTTONS}
        self.total = {b: 0 for b in BUTTONS}
        self.today_levels = {}
        self.clients = set()
        self.load_csv()

    def _count(self, p):
        b = bucket(p.get("button"))
        day = str(p.get("ts", ""))[:10]
        if day != self.day:
            self.day = day
            self.today = {k: 0 for k in BUTTONS}
            self.today_levels = {}
        self.today[b] += 1
        self.total[b] += 1
        if b != "unknown":
            lv = str(p.get("level", ""))
            self.today_levels[lv] = self.today_levels.get(lv, 0) + 1

    def load_csv(self):
        rows = []
        try:
            with open(CSV, newline="") as f:
                rows = list(csv.DictReader(f))
        except OSError:
            return
        self.day = dt.datetime.now(TZ).date().isoformat()
        for r in rows:
            p = {"ts": r.get("timestamp_local", ""), "who": r.get("person_guess", ""), "button": r.get("button", ""),
                 "level": r.get("level", ""), "dur": r.get("duration_ms", ""), "score": r.get("match_score", ""),
                 "sig": r.get("signal_db", ""), "clock": r.get("clock_synced", ""), "raw": r.get("raw_bits", ""),
                 "hist": True}
            self.presses.append(p)
            if p["ts"][:10] == self.day:
                self._count(p)
            else:
                self.total[bucket(p["button"])] += 1

    def snapshot(self):
        with self.lock:
            return {"presses": list(self.presses)[-100:], "today": dict(self.today), "total": dict(self.total),
                    "today_levels": dict(self.today_levels), "status": self.status,
                    "status_age": round(time.time() - self.status_t, 1) if self.status_t else None,
                    "sys": self.sysinfo, "calib": self.calib,
                    "levels": [[round(t, 2), d] for t, d in list(self.levels)[-450:]],
                    "now": time.time()}

    def handle(self, ev):
        k = ev.get("k")
        out = None
        with self.lock:
            if k == "lvl":
                t = ev.get("t", time.time())
                for i, d in enumerate(ev.get("db", [])):
                    self.levels.append((t - (len(ev["db"]) - 1 - i) * 0.0655, d))
                out = ("lvl", ev)
            elif k == "press":
                p = {key: ev.get(key) for key in ("ts", "who", "button", "level", "dur", "score", "sig", "clock", "raw",
                                                  "method", "cal", "expect", "hz", "baud")}
                self.presses.append(p)
                if not p.get("cal"):
                    self._count(p)
                out = ("press", dict(p) if p.get("cal") else
                       dict(p, today=dict(self.today), total=dict(self.total), today_levels=dict(self.today_levels)))
            elif k == "status":
                self.status, self.status_t = ev, time.time()
                out = ("status", ev)
            elif k == "calib":
                self.calib = None if ev.get("done") else ev
                out = ("calib", ev)
            elif k == "sys":
                self.sysinfo = ev
                out = ("sys", ev)
        if out:
            self.broadcast(*out)

    def broadcast(self, name, data):
        msg = f"event: {name}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n".encode()
        with self.lock:
            clients = list(self.clients)
        for q in clients:
            try:
                q.put_nowait(msg)
            except queue.Full:
                if name != "lvl":  # a stuck client: drop it, it reconnects and gets a fresh snapshot
                    with self.lock:
                        self.clients.discard(q)


STATE = None


def sock_loop():
    if os.path.exists(SOCK):
        os.unlink(SOCK)
    os.makedirs(os.path.dirname(SOCK), exist_ok=True)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    s.bind(SOCK)
    os.chmod(SOCK, 0o666)
    while True:
        try:
            STATE.handle(json.loads(s.recv(65536)))
        except (ValueError, OSError):
            continue


def sys_loop():
    while True:
        info = {"k": "sys"}
        try:
            v = int(subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=3)
                    .stdout.strip().split("=")[1], 16)
            info.update(throttled=v, undervolt=bool(v & 1), capped=bool(v & 2), throttled_now=bool(v & 4),
                        undervolt_seen=bool(v & 0x10000))
        except (OSError, subprocess.SubprocessError, IndexError, ValueError):
            pass
        try:
            t = subprocess.run(["vcgencmd", "measure_temp"], capture_output=True, text=True, timeout=3).stdout
            info["temp_c"] = float(t.split("=")[1].split("'")[0])
        except (OSError, subprocess.SubprocessError, IndexError, ValueError):
            pass
        try:
            info["load"] = float(open("/proc/loadavg").read().split()[0])
        except (OSError, ValueError):
            pass
        try:
            info["upload"] = open(UPLOAD_STATUS).read().strip()
        except OSError:
            info["upload"] = ""
        STATE.handle(info)
        time.sleep(SYS_POLL_S)


class Handler(BaseHTTPRequestHandler):
    server_version = "ecl-dash"

    def log_message(self, *a):
        pass

    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._send(200, "text/html; charset=utf-8", open(os.path.join(HERE, "dashboard.html"), "rb").read())
        elif path == "/api/state":
            self._send(200, "application/json", json.dumps(STATE.snapshot()).encode())
        elif path == "/healthz":
            self._send(200, "text/plain", b"ok\n")
        elif path == "/events":
            self.stream()
        else:
            self._send(404, "text/plain", b"not found\n")

    def stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        q = queue.Queue(maxsize=400)
        try:
            self.wfile.write(b"retry: 2000\nevent: hello\ndata: " + json.dumps(STATE.snapshot()).encode() + b"\n\n")
            self.wfile.flush()
            with STATE.lock:
                STATE.clients.add(q)
            while True:
                try:
                    self.wfile.write(q.get(timeout=10))
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with STATE.lock:
                STATE.clients.discard(q)


def main():
    global STATE
    STATE = State()
    threading.Thread(target=sock_loop, daemon=True).start()
    threading.Thread(target=sys_loop, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    print(f"dashboard on http://0.0.0.0:{PORT}  socket {SOCK}  csv {CSV}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
