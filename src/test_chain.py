#!/usr/bin/env python3
"""End-to-end test on synthetic IQ: synth -> calibrate -> logger -> compare to ground truth."""
import csv, datetime as dt, json, os, shutil, subprocess, sys, tempfile
import numpy as np
import synth
from synth import REMOTES, make_calibration, make_session

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def run(*args):
    r = subprocess.run([PY, *args], cwd=HERE, capture_output=True, text=True)
    if r.returncode:
        print(r.stdout, r.stderr)
        raise SystemExit("command failed: " + " ".join(args))
    return r.stdout


def scenario(name, remotes_cal, remotes_session, expect_who, workdir, n=40, gap_repeats=False):
    d = os.path.join(workdir, name)
    os.makedirs(d, exist_ok=True)
    mp = os.path.join(d, "mapping.json")
    for i, r in enumerate(remotes_cal):
        cd = os.path.join(d, "calib", r["name"])
        make_calibration(cd, r, seed=11 + i)
        out = run("calibrate.py", "--remote", r["name"], "--from-dir", cd, "--mapping", mp, *(["--append"] if i else []))
    sess = os.path.join(d, "session.cu8")
    make_session(sess, remotes_session, n=n, seed=5, gap_repeats=gap_repeats)
    csvp = os.path.join(d, "out.csv")
    if os.path.exists(csvp):
        os.remove(csvp)
    run("logger.py", "--mapping", mp, "--from-file", sess, "--csv", csvp)
    truth = json.load(open(sess.replace(".cu8", "_truth.json")))
    rows = list(csv.DictReader(open(csvp)))
    t0 = 1765000000.0
    ok_btn = ok_lvl = ok_who = 0
    dur_err, ts_err = [], []
    matched = set()
    for r in rows:  # pair each logged row with the nearest true press by time
        ts = dt.datetime.fromisoformat(r["timestamp_local"]).timestamp()
        j = min(range(len(truth)), key=lambda k: abs(t0 + truth[k]["start_s"] - ts))
        t = truth[j]
        if abs(t0 + t["start_s"] - ts) > 0.05 or j in matched:
            continue  # spurious row
        matched.add(j)
        ok_btn += r["button"] == t["button"]
        ok_lvl += r["level"] == str(t["level"])
        ok_who += (r["person_guess"] == t["remote"]) if expect_who else (r["person_guess"] == "unknown")
        dur_err.append(abs(float(r["duration_ms"]) - t["dur_s"] * 1000))
        ts_err.append(abs(ts - (t0 + t["start_s"])) * 1000)
    dur_err = dur_err or [0]
    ts_err = ts_err or [0]
    m = json.load(open(mp))
    f = m["fields"]
    res = {
        "scenario": name, "presses_true": len(truth), "rows_logged": len(rows),
        "button_ok": ok_btn, "level_ok": ok_lvl,
        "who_ok" if expect_who else "who_reported_unknown": ok_who,
        "dur_err_ms_max": round(max(dur_err), 1), "timestamp_err_ms_max": round(max(ts_err), 1),
        "est_symbol_rate": round(m["radio"]["symbol_rate"]), "est_deviation_hz": round(m["radio"]["deviation_hz"]),
        "frame_bits": f.get("frame_len"), "id_bits": f.get("remote_id_bits"), "button_bits": f.get("button_bits"),
        "level_bits": f.get("level_bits"),
        "carrier_sep": {k: (round(v["diff_hz"]), v["usable"]) for k, v in m["carrier_separation"].items()},
        "sample_remote_id": sorted({r["remote_id"] for r in rows})[:3],
    }
    passed = (len(rows) == len(truth) and ok_btn == ok_lvl == ok_who == len(truth))
    res["PASS"] = passed
    return res


def main():
    work = os.path.join(HERE, "..", "test_output")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    A, B = REMOTES["remote_a"], REMOTES["remote_b"]
    same = REMOTES["remote_b_sameid"]
    close = dict(same, cerr=A["cerr"] + 40)
    slow_a = dict(A, baud=250, dev=5000, asym=True)
    slow_b = dict(B, baud=250, dev=5000, asym=True)
    results = [
        scenario("1_two_remotes_different_ids", [A, B], [A, B], True, work),
        scenario("2_shared_id_carrier_far_apart", [A, same], [A, same], True, work),
        scenario("3_shared_id_carrier_too_close", [A, close], [A, close], False, work),
        scenario("4_slow_250baud_onesided_fsk_gapped_repeats", [slow_a, slow_b], [slow_a, slow_b], True, work, gap_repeats=True),
    ]
    with open(os.path.join(work, "results.json"), "w") as fh:
        json.dump(results, fh, indent=1)
    for r in results:
        print(json.dumps(r))
    print("ALL PASS" if all(r["PASS"] for r in results) else "SOME FAILED")


if __name__ == "__main__":
    main()
