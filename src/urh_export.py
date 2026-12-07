#!/usr/bin/env python3
"""Fallback when auto-decode fails: export captures for Universal Radio Hacker (URH).

Writes, next to the capture:
  <name>.complex16u        the raw capture in URH's unsigned 8-bit IQ format (sample rate 250000)
  <name>_burstNN.complex   each detected burst, mixed to 0 Hz, float32 IQ at 31250 S/s
Then opens URH if it is installed (pip install urh).
Example:  python3 urh_export.py calib_captures/remote_a/side_L3_5.cu8 --open
"""
import argparse, os, shutil, subprocess
import numpy as np
from ecl_dsp import read_cu8, read_meta, FrontEnd, find_bursts, DEFAULT_FS, DEFAULT_OFFSET


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--open", action="store_true")
    a = ap.parse_args()
    meta = read_meta(a.file)
    fs, off = meta.get("fs", DEFAULT_FS), meta.get("offset_hz", DEFAULT_OFFSET)
    base = os.path.splitext(a.file)[0]
    shutil.copyfile(a.file, base + ".complex16u")
    fe = FrontEnd(fs, off)
    y = fe.process(read_cu8(a.file))
    bursts, _ = find_bursts(y, fe.fs_out)
    files = [base + ".complex16u"]
    for i, (s, e) in enumerate(bursts):
        pad = int(0.005 * fe.fs_out)
        seg = y[max(0, s - pad): e + pad].astype(np.complex64)
        fn = f"{base}_burst{i:02d}.complex"
        seg.tofile(fn)
        files.append(fn)
    print(f"raw: {files[0]}  (sample rate {fs}, signal sits +{off} Hz from center)")
    print(f"{len(bursts)} bursts exported at {fe.fs_out:.0f} S/s, centered at 0 Hz:")
    for f in files[1:]:
        print("  ", f)
    print("In URH: File > Open, set sample rate, Interpretation tab: try FSK, then ASK; "
          "use Autodetect parameters; compare bits across labeled files in the Analysis tab.")
    if a.open:
        exe = shutil.which("urh")
        if exe:
            subprocess.Popen([exe] + files[:2])
        else:
            print("URH not found. Install with: python3 -m pip install urh")


if __name__ == "__main__":
    main()
