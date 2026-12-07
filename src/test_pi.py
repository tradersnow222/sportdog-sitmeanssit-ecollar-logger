#!/usr/bin/env python3
"""Pi-side tests with fake radio: service entrypoint end to end, clock fix, LED, calibrate auto mode, upload script."""
import csv, datetime as dt, json, os, subprocess, sys, tempfile, threading, time
import numpy as np
import synth
from synth import REMOTES, make_calibration, make_session

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
RES = {}


def check(name, ok, info=""):
    RES[name] = bool(ok)
    print(("PASS " if ok else "FAIL ") + name, info)


def test_service_path(w):
    cal = os.path.join(w, "calib"); mp = os.path.join(w, "mapping.json")
    make_calibration(cal, REMOTES["remote_a"], seed=11)
    subprocess.run([PY, "calibrate.py", "--remote", "remote_a", "--from-dir", cal, "--mapping", mp], cwd=HERE, check=True, capture_output=True)
    sess = os.path.join(w, "session.cu8")
    make_session(sess, [REMOTES["remote_a"]], n=25, seed=5)
    truth = json.load(open(sess.replace(".cu8", "_truth.json")))
    led = os.path.join(w, "led"); os.makedirs(led)
    open(os.path.join(led, "trigger"), "w").write("none [mmc0] heartbeat\n")
    open(os.path.join(led, "brightness"), "w").write("0")
    trace = os.path.join(w, "led_trace.txt")
    syncf = os.path.join(w, "sync"); open(syncf, "w").write("no")
    csvp = os.path.join(w, "logs", "presses.csv")
    env = dict(os.environ, ECL_FAKE_IQ=sess, ECL_FAKE_SPEED="3", ECL_LED_DIR=led, ECL_LED_TRACE=trace,
               ECL_SYNC_FILE=syncf, ECL_TEST_SKEW_S=str(3 * 86400), ECL_SYNC_POLL_S="1")
    # exactly the command line the systemd unit uses
    p = subprocess.Popen([PY, "logger.py", "--mapping", mp, "--csv", csvp, "--gain", "20", "--ppm", "0"],
                         cwd=HERE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    t0 = time.time()
    # flip "clock synced" about 40% into the replay
    audio_s = os.path.getsize(sess) / 2 / 250000
    time.sleep(audio_s / 3 * 0.4)
    open(syncf, "w").write("yes")
    out, _ = p.communicate(timeout=120)
    rows = list(csv.DictReader(open(csvp)))
    check("service entrypoint exits 0 at end of stream", p.returncode == 0, f"rc={p.returncode}")
    check("all presses logged", len(rows) == len(truth), f"{len(rows)} rows vs {len(truth)} true")
    ok = sum(r["button"] == t["button"] and str(r["level"]) == str(t["level"]) and r["person_guess"] == "remote_a"
             for r, t in zip(rows, truth))
    check("buttons and levels right", ok == len(truth), f"{ok}/{len(truth)}")
    states = [r["clock_synced"] for r in rows]
    check("rows before sync marked corrected, after marked yes", "corrected" in states and "yes" in states
          and "no" not in states, f"{states.count('corrected')} corrected, {states.count('yes')} yes, {states.count('no')} no")
    # corrected timestamps must be near real time, not 3 days in the past
    now = time.time()
    far = [r for r in rows if abs(dt.datetime.fromisoformat(r["timestamp_local"]).timestamp() - now) > 600]
    check("corrected timestamps are real time (not 3 days off)", not far, f"{len(far)} rows off by >10 min")
    tr = open(trace).read().split() if os.path.exists(trace) else []
    flashes = sum(1 for a, b in zip(tr, tr[1:]) if a == "1" and b == "0")
    check("LED flashed for presses", flashes >= 3 * len(truth), f"{flashes} on/off pulses for {len(truth)} presses")
    check("LED trigger restored on exit", open(os.path.join(led, "trigger")).read().strip() == "mmc0")
    check("log says clock corrected", "clock synced; corrected" in out)
    return rows


def test_unsynced_stays_marked(w):
    """If the clock never syncs, rows stay marked 'no' so nobody trusts the times."""
    sess = os.path.join(w, "session.cu8")
    csvp = os.path.join(w, "logs2", "p.csv")
    syncf = os.path.join(w, "sync2"); open(syncf, "w").write("no")
    env = dict(os.environ, ECL_FAKE_IQ=sess, ECL_FAKE_SPEED="30", ECL_SYNC_FILE=syncf, ECL_TEST_SKEW_S="1000", ECL_LED_DIR=os.path.join(w, "nonexistent"))
    r = subprocess.run([PY, "logger.py", "--csv", csvp], cwd=HERE, env=env, capture_output=True, text=True, timeout=120)
    rows = list(csv.DictReader(open(csvp)))
    check("never-synced rows stay marked no (works without mapping and without LED)", r.returncode == 0 and rows and
          all(x["clock_synced"] == "no" and x["button"] == "unmapped" for x in rows), f"{len(rows)} rows")


def test_radio_missing(w):
    """No radio plugged in: logger keeps retrying and does not crash."""
    code = ("import sys, ecl_radio\n"
            "def bad(*a, **k): raise OSError('No supported devices found')\n"
            "ecl_radio.open_sdr = bad\n"
            "import logger; sys.argv=['logger','--csv','%s','--no-led']; logger.main()\n" % os.path.join(w, "x.csv"))
    p = subprocess.Popen([PY, "-c", code], cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    time.sleep(7)
    alive = p.poll() is None
    p.terminate()
    out, _ = p.communicate(timeout=10)
    check("no radio: keeps retrying instead of crashing", alive and "retrying" in out)


def test_calibrate_auto(w):
    import calibrate, ecl_radio
    r = REMOTES["remote_a"]

    class FakeLive:
        def __init__(self):
            self.q = []
            self.rng = np.random.default_rng(3)

        def push(self, b, l):
            sy = synth.Synth(seed=hash((b, str(l))) % 9999)
            sy.silence(0.3)
            synth.add_press(sy, r, b, l, 0.8)
            sy.silence(0.3)
            self.q.append(sy.render())

        def read_samples(self, n):
            if self.q:
                x = self.q[0]
                if len(x) <= n:
                    self.q.pop(0)
                    return np.concatenate([x, np.zeros(n - len(x), np.complex64)]) + self._noise(n)
                self.q[0] = x[n:]
                return x[:n]
            return self._noise(n)

        def _noise(self, n):
            return (0.03 * (self.rng.standard_normal(n) + 1j * self.rng.standard_normal(n))).astype(np.complex64)

        def close(self):
            pass

    fake = FakeLive()
    ecl_radio.open_sdr = lambda *a, **k: fake
    calibrate.on_prompt = fake.push
    import builtins
    builtins.input = lambda *a, **k: ""
    mp = os.path.join(w, "cal_mapping.json")
    sys.argv = ["calibrate.py", "--remote", "remote_a", "--mapping", mp, "--save-dir", os.path.join(w, "caps")]
    import io, contextlib
    buf = io.StringIO()
    t = time.time()
    with contextlib.redirect_stdout(buf):
        calibrate.main()
    out = buf.getvalue()
    m = json.load(open(mp))
    check("calibrate auto mode: 24 prompts, no Enter needed", out.count("Dial to") == 24, f"{time.time()-t:.0f}s")
    check("calibrate self-check recovers all labels", "Self-check 24/24" in out, [l for l in out.splitlines() if "Self-check" in l])
    check("calibrate saved captures for later inspection", len(os.listdir(os.path.join(w, "caps", "remote_a"))) >= 24)


def test_upload(w):
    """ecl-upload against a local rclone remote (stands in for Drive): syntax, only-CSV, mapping copy, offline skip."""
    rclone = os.environ.get("RCLONE_BIN") or subprocess.run("command -v rclone", shell=True, capture_output=True, text=True).stdout.strip()
    bindir = os.path.join(w, "bin"); os.makedirs(bindir, exist_ok=True)
    if not os.path.exists(os.path.join(bindir, "rclone")):
        os.symlink(rclone, os.path.join(bindir, "rclone"))
    ecl_home = os.path.join(w, "eclhome"); os.makedirs(os.path.join(ecl_home, "logs"))
    open(os.path.join(ecl_home, "logs", "presses.csv"), "w").write("a,b\n1,2\n")
    open(os.path.join(ecl_home, "logs", "junk.txt"), "w").write("x")
    open(os.path.join(ecl_home, "mapping.json"), "w").write("{}")
    dest = os.path.join(w, "fakedrive"); os.makedirs(dest)
    conf = os.path.join(w, "rc.conf")
    open(conf, "w").write("[gdrive]\ntype = alias\nremote = %s\n" % dest)
    env = dict(os.environ, ECL_HOME=ecl_home, ECL_RCLONE_CONFIG=conf, ECL_SKIP_ONLINE_CHECK="1", PATH=bindir + ":" + os.environ["PATH"],
               TMPDIR=w)
    script = os.path.join(HERE, "..", "pi", "files", "ecl-upload")
    r = subprocess.run(["bash", script], env=env, capture_output=True, text=True)
    got = sorted(os.path.relpath(os.path.join(a, f), dest) for a, _, fs in os.walk(dest) for f in fs)
    check("ecl-upload copies CSV and mapping, skips other files", got == ["E-collar logs/config/mapping.json", "E-collar logs/presses.csv"], got + [r.stdout.strip()])
    r2 = subprocess.run(["bash", script], env=env, capture_output=True, text=True)
    check("ecl-upload rerun is a harmless no-op", "uploaded OK" in r2.stdout)
    conf2 = os.path.join(w, "empty.conf"); open(conf2, "w").write("")
    env2 = dict(env, ECL_RCLONE_CONFIG=conf2)
    r3 = subprocess.run(["bash", script], env=env2, capture_output=True, text=True)
    check("ecl-upload before auth says so and exits 0", r3.returncode == 0 and "not authorized" in r3.stdout, r3.stdout.strip())
    env3 = dict(env); env3.pop("ECL_SKIP_ONLINE_CHECK")
    env3["PATH"] = env["PATH"]
    # online check is real: sandbox may or may not have internet, so only assert exit code 0
    r4 = subprocess.run(["bash", script], env=env3, capture_output=True, text=True)
    check("ecl-upload online check never errors", r4.returncode == 0, r4.stdout.strip())


def main():
    w = tempfile.mkdtemp(prefix="ecl_pi_test_")
    test_service_path(w)
    test_unsynced_stays_marked(w)
    test_radio_missing(w)
    test_calibrate_auto(w)
    if os.environ.get("RCLONE_BIN") or subprocess.run("command -v rclone", shell=True, capture_output=True).returncode == 0:
        test_upload(w)
    else:
        print("SKIP upload tests (no rclone on this machine)")
    bad = [k for k, v in RES.items() if not v]
    print("\nALL PASS" if not bad else "\nFAILED: " + ", ".join(bad))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
