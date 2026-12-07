#!/usr/bin/env python3
"""Extra checks: low SNR, ASK fallback, unmapped logging, and real-time speed."""
import functools, json, os, sys, time
import numpy as np
import synth
from ecl_dsp import FrontEnd, PressDetector, read_cu8, DECIM
import test_chain

out = {}
work = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "test_output")
os.makedirs(work, exist_ok=True)
A, B = synth.REMOTES["remote_a"], synth.REMOTES["remote_b"]
for snr in (12, 8):
    synth.Synth.__init__.__defaults__ = (synth.DEFAULT_FS, synth.DEFAULT_OFFSET, snr, 1)
    out[f"snr_{snr}dB"] = test_chain.scenario(f"5_snr_{snr}dB", [A, B], [A, B], True, work, n=30)
synth.Synth.__init__.__defaults__ = (synth.DEFAULT_FS, synth.DEFAULT_OFFSET, 18, 1)
askA, askB = dict(A, mode="ask", baud=500), dict(B, mode="ask", baud=500)
out["ask_500baud"] = test_chain.scenario("6_ask_500baud", [askA, askB], [askA, askB], True, work, n=30)

# real-time factor of the streaming decoder
x = read_cu8(os.path.join(work, "1_two_remotes_different_ids", "session.cu8"))
fe = FrontEnd(); det = PressDetector(fe.fs_out)
t = time.time(); ch = (1 << 16) // DECIM * DECIM
for i in range(0, len(x), ch):
    det.feed(fe.process(x[i:i + ch]))
el = time.time() - t
out["realtime"] = {"audio_seconds": round(len(x) / 250000, 1), "cpu_seconds": round(el, 2),
                   "x_faster_than_realtime": round(len(x) / 250000 / el, 1)}
json.dump(out, open(os.path.join(work, "results_extra.json"), "w"), indent=1)
for k, v in out.items():
    print(k, json.dumps(v))
