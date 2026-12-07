#!/usr/bin/env python3
"""Record raw IQ near 27.145 MHz to a .cu8 file (same format as rtl_sdr), plus a .json sidecar.

Example:  python3 capture.py --seconds 20 --out captures/test.cu8
Receive only. Nothing is transmitted.
"""
import argparse, os, time
import numpy as np
from ecl_dsp import write_meta, TARGET_HZ, DEFAULT_FS, DEFAULT_OFFSET
from ecl_radio import open_sdr


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seconds", type=float, default=15)
    ap.add_argument("--out", default=None)
    ap.add_argument("--gain", type=float, default=20.0)
    ap.add_argument("--ppm", type=int, default=0)
    ap.add_argument("--freq", type=float, default=TARGET_HZ, help="channel to watch, Hz")
    ap.add_argument("--direct-sampling", type=int, default=0, help="2 = Q-branch (RTL-SDR Blog V3 HF mode); not needed at 27 MHz normally")
    a = ap.parse_args()
    out = a.out or time.strftime("captures/capture_%Y%m%d_%H%M%S.cu8")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    sdr = open_sdr(a.gain, a.ppm, a.direct_sampling, target=a.freq)
    n_total = int(a.seconds * DEFAULT_FS)
    t0 = time.time()
    print(f"Recording {a.seconds:.0f} s at {(a.freq - DEFAULT_OFFSET)/1e6:.3f} MHz center. Press remote buttons now.")
    got = 0
    with open(out, "wb") as f:
        while got < n_total:
            raw = sdr.read_bytes(min(1 << 17, 2 * (n_total - got)))
            f.write(bytes(raw))
            got += len(raw) // 2
    sdr.close()
    raw = np.fromfile(out, np.uint8)
    clip = float(np.mean((raw == 0) | (raw == 255)))
    write_meta(out, {"fs": DEFAULT_FS, "offset_hz": DEFAULT_OFFSET, "center_hz": a.freq - DEFAULT_OFFSET,
                     "target_hz": a.freq, "gain": a.gain, "ppm": a.ppm, "start_epoch": t0})
    print(f"Saved {out} ({got} samples). Clipped fraction {clip:.4f}" + ("  <- too strong, lower --gain" if clip > 0.005 else ""))


if __name__ == "__main__":
    main()
