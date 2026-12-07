#!/usr/bin/env python3
"""Guided calibration. Learns which radio frames mean which button and dial level.

SAFETY: turn the collar OFF (or take it off the dog) before calibrating. The remote
still transmits with the collar off, which is all we need.

Live:     python3 calibrate.py --remote remote_a --mode-setting 1     (24 prompts, about 5 minutes)
          python3 calibrate.py --remote remote_b --mode-setting 1 --append
Offline:  python3 calibrate.py --remote remote_a --from-dir synthetic/calib/remote_a
Output:   mapping.json (default) used by logger.py
"""
import collections
import datetime as dt
from zoneinfo import ZoneInfo
import argparse, glob, json, os, re, time
import numpy as np
from ecl_dsp import decode_file, FrontEnd, PressDetector, write_cu8, write_meta, DEFAULT_FS, DEFAULT_OFFSET, TARGET_HZ
from ecl_map import build_mapping, BUTTONS, LEVELS
from ecl_pub import pub

PROMPT = {
    "smooth": "the SMOOTH button",
    "bumpy": "the BUMPY button",
    "side": "the SIDE button",
}


def best_press(presses):
    if not presses:
        return None
    return max(presses, key=lambda p: (p["peak_db"], p["duration_ms"]))


on_prompt = None  # tests set this to a function(button, level) that "presses the remote"


def wait_for_press(sdr, timeout_s):
    """Listen until one press is decoded (or timeout). Returns (press_or_None, raw_chunks)."""
    fe = FrontEnd()
    det = PressDetector(fe.fs_out)
    raw, t_end = collections.deque(maxlen=16), time.time() + timeout_s  # keep ~4 s of IQ
    last_hb = 0.0
    while time.time() < t_end:
        x = sdr.read_samples(1 << 16)
        raw.append(x)
        y = fe.process(x)
        if len(y) >= 8:  # live level for the dashboard
            m = len(y) // 4 * 4
            pw = (np.abs(y[:m]) ** 2).reshape(4, -1).mean(axis=1)
            pub({"k": "lvl", "t": round(time.time(), 3), "db": [round(float(v), 1) for v in 10 * np.log10(pw + 1e-12)]})
        if time.time() - last_hb >= 1.0:
            last_hb = time.time()
            pub({"k": "status", "mode": "calibrating", "mapped": False, "synced": True})
        found = det.feed(y)
        if found:
            return best_press(found), raw
    found = det.flush()
    return best_press(found), raw


def live_session(remote, reps, gain, ppm, freq, save_dir, window_s):
    from ecl_radio import open_sdr
    sdr = open_sdr(gain, ppm, target=freq)
    out = []
    steps = [(b, l) for l in LEVELS for b in BUTTONS]
    total = len(steps) * reps
    print(f"\n{total} presses. For each prompt: set the dial, then press and HOLD the button about 1 second.")
    print("No need to hit Enter between presses: the next prompt appears as soon as a press is heard.")
    input("Collar OFF? Remote on and within 3 feet of the radio? Press Enter to start.")
    k = 0
    for b, l in steps * reps:
        k += 1
        dial = "V/T (vibrate)" if l == "VT" else str(l)
        while True:
            print(f"[{k}/{total}] Dial to {dial}, then press {PROMPT[b]} (hold 1 second)...", flush=True)
            pub({"k": "calib", "step": k, "total": total, "button": b, "level": str(l), "dial": dial,
                 "text": f"Dial to {dial}, then press {PROMPT[b]} (hold 1 second)"})
            if on_prompt:
                on_prompt(b, l)
            p, raw = wait_for_press(sdr, window_s)
            if p is None:
                print("   Heard nothing. Move closer, check the dial, press again.")
                continue
            print(f"   OK {p['duration_ms']:.0f} ms, {p['mode']}, {p['symbol_rate']:.0f} Bd, "
                  f"dev {p['deviation_hz']:.0f} Hz, {len(p['core'])}-bit frame, signal {p['peak_db']:.0f} dB", flush=True)
            if save_dir:
                os.makedirs(save_dir, exist_ok=True)
                fn = os.path.join(save_dir, f"{b}_L{l}_{k}.cu8")
                write_cu8(fn, np.concatenate(raw))
                write_meta(fn, {"fs": DEFAULT_FS, "offset_hz": DEFAULT_OFFSET, "center_hz": freq - DEFAULT_OFFSET,
                                "label": {"remote": remote, "button": b, "level": l}})
            out.append((b, l, p))
            pub({"k": "press", "ts": dt.datetime.now(ZoneInfo("America/Los_Angeles")).isoformat(timespec="milliseconds"),
                 "who": "calibration", "button": b, "level": str(l), "dur": round(p["duration_ms"]), "score": "",
                 "sig": round(p["peak_db"]), "raw": p["core"], "cal": True, "expect": f"{b} L{l}",
                 "hz": round(p["carrier_offset_hz"]), "baud": round(p["symbol_rate"])})
            time.sleep(1.2)  # let the previous press finish before the next prompt
            break
    pub({"k": "calib", "done": True})
    sdr.close()
    return out


def offline_session(d):
    out = []
    for fn in sorted(glob.glob(os.path.join(d, "*.cu8"))):
        m = re.match(r"(smooth|bumpy|side)_L(\w+?)_", os.path.basename(fn))
        if not m:
            continue
        b, l = m.group(1), m.group(2)
        l = l if l == "VT" else int(l)
        presses, _ = decode_file(fn)
        p = best_press(presses)
        if p is None:
            print("   no decode:", fn)
            continue
        out.append((b, l, p))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--remote", required=True, help="who owns this remote, e.g. remote_a or remote_b")
    ap.add_argument("--mode-setting", default="1", help="remote mode (1 to 7) it is set to; factory default is 1")
    ap.add_argument("--reps", type=int, default=1, help="presses per button and level (1 is fine; 2 is more robust)")
    ap.add_argument("--from-dir", help="offline: folder of labeled .cu8 files named <button>_L<level>_*.cu8")
    ap.add_argument("--mapping", default="mapping.json")
    ap.add_argument("--append", action="store_true", help="add this remote to an existing mapping")
    ap.add_argument("--gain", type=float, default=20.0)
    ap.add_argument("--ppm", type=int, default=0)
    ap.add_argument("--freq", type=float, default=TARGET_HZ)
    ap.add_argument("--window", type=float, default=30.0, help="seconds to wait for each press")
    ap.add_argument("--save-dir", default="calib_captures")
    a = ap.parse_args()

    raw_path = a.mapping.replace(".json", "_raw.json")
    cal = {}
    if a.append and os.path.exists(raw_path):
        cal = json.load(open(raw_path))
    if a.from_dir:
        presses = offline_session(a.from_dir)
        synthetic = True
    else:
        presses = live_session(a.remote, a.reps, a.gain, a.ppm, a.freq, os.path.join(a.save_dir, a.remote), a.window)
        synthetic = False
    cal[a.remote] = {"mode_setting": a.mode_setting, "presses": presses}
    json.dump(cal, open(raw_path, "w"), indent=1, default=str)
    allp = [p for r in cal.values() for _, _, p in r["presses"]]
    radio = {"target_hz": a.freq, "fs": DEFAULT_FS, "offset_hz": DEFAULT_OFFSET, "synthetic": synthetic,
             "mode": max({p["mode"] for p in allp}, key=[p["mode"] for p in allp].count),
             "symbol_rate": float(np.median([p["symbol_rate"] for p in allp])),
             "deviation_hz": float(np.median([p["deviation_hz"] for p in allp]))}
    mapping = build_mapping(cal, radio)
    json.dump(mapping, open(a.mapping, "w"), indent=1)

    # self-check: does every calibration press map back to its own label?
    from ecl_map import Matcher
    mt = Matcher(mapping)
    ok = tot = 0
    for rn, r in cal.items():
        for b, l, p in r["presses"]:
            res = mt.match(p)
            tot += 1
            ok += res["button"] == b and str(res["level"]) == str(l)
    f = mapping["fields"]
    print(f"\nSaved {a.mapping}. Remotes: {list(cal)}. Self-check {ok}/{tot} labels recovered.")
    print(f"Signal: {radio['mode']}, ~{radio['symbol_rate']:.0f} Bd, deviation ~{radio['deviation_hz']:.0f} Hz")
    if "frame_len" in f:
        print(f"Frame {f['frame_len']} bits. button bits {f['button_bits']}, level bits {f['level_bits']}, "
              f"remote-ID bits {f['remote_id_bits'] or '(need 2 remotes)'}, mixed {f['mixed_bits']}")
    for k, v in mapping["carrier_separation"].items():
        print(f"Carrier offset {k}: {v['diff_hz']:.0f} Hz apart, usable as who-pressed fingerprint: {v['usable']}")
    if ok < tot:
        print("Some labels collide. Open the captures in URH (see README) to inspect.")


if __name__ == "__main__":
    main()
