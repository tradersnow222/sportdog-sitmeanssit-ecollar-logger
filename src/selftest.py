#!/usr/bin/env python3
"""Quick self-test with NO radio: makes fake remote signals, decodes them, reports CPU use.

Run:  ecl test      (or python3 selftest.py)
Prints PASS/FAIL and how much of one CPU core live decoding needs on this Pi. Under 50% is fine.
"""
import os, sys, tempfile, time
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
import numpy as np
import synth
from ecl_dsp import decode_file, FrontEnd, PressDetector, read_cu8, DEFAULT_FS


def main():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "t.cu8")
    r = synth.REMOTES["remote_a"]
    sy = synth.Synth(seed=4)
    sy.silence(0.4)
    plan = [("smooth", 1), ("bumpy", 4), ("side", 7), ("smooth", "VT"), ("bumpy", 2), ("side", 5), ("smooth", 3), ("bumpy", 6)]
    for b, l in plan:
        synth.add_press(sy, r, b, l, 0.5)
        sy.silence(0.8)
    synth.save(sy, p)
    secs = os.path.getsize(p) / 2 / DEFAULT_FS
    x = read_cu8(p)
    fe = FrontEnd()
    det = PressDetector(fe.fs_out)
    t = time.process_time()
    got = []
    for i in range(0, len(x), 1 << 16):
        got += det.feed(fe.process(x[i:i + (1 << 16)]))
    got += det.flush()
    cpu = time.process_time() - t
    exp = [synth.frame_bits(r["id"], b, l, False) for b, l in plan]
    ok = len(got) == len(plan) and all(g["core"] == e for g, e in zip(got, exp))
    pct = 100 * cpu / secs
    print(f"decoded {len(got)} of {len(plan)} fake presses, frames {'match' if ok else 'DO NOT match'}")
    print(f"live decoding needs about {pct:.1f}% of one CPU core on this machine")
    verdict = "PASS" if ok and pct < 60 else "FAIL"
    print(verdict)
    sys.exit(0 if verdict == "PASS" else 1)


if __name__ == "__main__":
    main()
