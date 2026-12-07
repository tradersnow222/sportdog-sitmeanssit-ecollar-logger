"""Synthetic IQ generator for testing the chain without hardware.

Frames are a made-up stand-in shaped like the published SportDOG SD-400 format:
  preamble(1 1111 0001) + 16-bit remote ID + 8-bit button byte + 8-bit level byte + '10'
This is NOT the verified Sit Means Sit format. It only exercises the decoder.
"""
import argparse
import json
import os
import numpy as np
from ecl_dsp import write_cu8, write_meta, DEFAULT_FS, DEFAULT_OFFSET, TARGET_HZ

BUTTON_BYTE = {"smooth": 0x66, "bumpy": 0x6A, "side": 0x59}
LEVEL_BYTE = {1: 0xA9, 2: 0xA6, 3: 0xA5, 4: 0x9A, 5: 0x99, 6: 0x95, 7: 0x6A, "VT": 0x55}


def frame_bits(remote_id, button, level, first=True):
    pre = "111110001" if first else "0001"
    return pre + f"{remote_id:016b}" + f"{BUTTON_BYTE[button]:08b}" + f"{LEVEL_BYTE[level]:08b}" + "10"


def press_bits(remote_id, button, level, hold_s, baud):
    """Momentary-ish if hold is short (1 frame), else repeat frames for the hold."""
    first = frame_bits(remote_id, button, level, True)
    rep = frame_bits(remote_id, button, level, False)
    n = max(0, int(round((hold_s * baud - len(first)) / len(rep))))
    return first + rep * n


class Synth:
    def __init__(self, fs=DEFAULT_FS, offset=DEFAULT_OFFSET, snr_db=18, seed=1):
        self.fs, self.offset, self.snr_db = fs, offset, snr_db
        self.rng = np.random.default_rng(seed)
        self.parts = []
        self.truth = []
        self.n = 0

    def silence(self, s):
        self.parts.append(np.zeros(int(s * self.fs), np.complex64))
        self.n += int(s * self.fs)

    def burst(self, bits, baud, dev, carrier_err, mode="fsk", amp=0.5, label=None, asym=False):
        sps = self.fs / baud
        nsamp = int(len(bits) * sps)
        idx = np.minimum((np.arange(nsamp) / sps).astype(int), len(bits) - 1)
        sym = (np.frombuffer(bits.encode(), np.uint8)[idx] - 48).astype(np.float64)
        if mode == "fsk":
            f = (sym * dev) if asym else (2 * sym - 1) * dev
            f = f + self.offset + carrier_err
            ph = 2 * np.pi * np.cumsum(f) / self.fs + self.rng.uniform(0, 6.28)
            x = amp * np.exp(1j * ph)
        else:  # ASK / OOK
            ph = 2 * np.pi * (self.offset + carrier_err) * np.arange(nsamp) / self.fs
            x = amp * (0.05 + 0.95 * sym) * np.exp(1j * ph)
        if label is not None:
            self.truth.append(dict(label, start_s=self.n / self.fs, dur_s=nsamp / self.fs))
        self.parts.append(x.astype(np.complex64))
        self.n += nsamp

    def render(self):
        x = np.concatenate(self.parts) if self.parts else np.zeros(0, np.complex64)
        sig_p = 0.25  # amp 0.5 squared
        npow = sig_p / 10 ** (self.snr_db / 10)
        noise = np.sqrt(npow / 2) * (self.rng.standard_normal(len(x)) + 1j * self.rng.standard_normal(len(x)))
        return (x + noise).astype(np.complex64)


def add_press(sy, remote, button, level, hold_s, gap_repeats=False):
    bits = press_bits(remote["id"], button, level, hold_s, remote["baud"])
    label = {"remote": remote["name"], "button": button, "level": level, "hold_s": hold_s}
    if gap_repeats:  # each frame as its own burst separated by 8 ms gaps
        first = frame_bits(remote["id"], button, level, True)
        rep = frame_bits(remote["id"], button, level, False)
        n = max(0, int(round((hold_s * remote["baud"] - len(first)) / len(rep))))
        sy.burst(first, remote["baud"], remote["dev"], remote["cerr"], remote.get("mode", "fsk"), label=label, asym=remote.get("asym", False))
        t_start = sy.truth[-1]["start_s"]
        for _ in range(n):
            sy.silence(0.008)
            sy.burst(rep, remote["baud"], remote["dev"], remote["cerr"], remote.get("mode", "fsk"), asym=remote.get("asym", False))
        sy.truth[-1]["dur_s"] = sy.n / sy.fs - t_start
    else:
        sy.burst(bits, remote["baud"], remote["dev"], remote["cerr"], remote.get("mode", "fsk"), label=label, asym=remote.get("asym", False))


def save(sy, path, truth_path=None):
    x = sy.render()
    write_cu8(path, x)
    write_meta(path, {"fs": sy.fs, "offset_hz": sy.offset, "center_hz": TARGET_HZ - sy.offset,
                      "start_epoch": 1765000000.0, "synthetic": True})
    if truth_path:
        with open(truth_path, "w") as f:
            json.dump(sy.truth, f, indent=1)


REMOTES = {
    "remote_a": {"name": "remote_a", "id": 0x6695, "baud": 1000, "dev": 2000, "cerr": 730},
    "remote_b": {"name": "remote_b", "id": 0x999A, "baud": 1000, "dev": 2000, "cerr": -410},
    "remote_b_sameid": {"name": "remote_b", "id": 0x6695, "baud": 1000, "dev": 2000, "cerr": -410},
}
CALIB = [(b, l) for l in list(range(1, 8)) + ["VT"] for b in ("smooth", "bumpy", "side")]


def make_calibration(outdir, remote, seed=2):
    os.makedirs(outdir, exist_ok=True)
    for i, (b, l) in enumerate(CALIB):
        for rep in range(2):
            sy = Synth(seed=seed * 1000 + i * 10 + rep)
            sy.silence(0.5)
            add_press(sy, remote, b, l, hold_s=0.6 + 0.3 * rep)
            sy.silence(0.6)
            save(sy, os.path.join(outdir, f"{b}_L{l}_r{rep}.cu8"))


def make_session(path, remotes, n=40, seed=7, gap_repeats=False):
    rng = np.random.default_rng(seed)
    sy = Synth(seed=seed)
    sy.silence(0.4)
    for i in range(n):
        r = remotes[rng.integers(len(remotes))]
        b, l = CALIB[rng.integers(len(CALIB))]
        hold = float(rng.choice([0.17, 0.5, 1.2, 2.5]))
        add_press(sy, r, b, l, hold, gap_repeats=gap_repeats and i % 2 == 0)
        sy.silence(float(rng.uniform(0.6, 3.0)))
    save(sy, path, path.replace(".cu8", "_truth.json"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="synthetic")
    a = ap.parse_args()
    make_calibration(os.path.join(a.out, "calib", "remote_a"), REMOTES["remote_a"])
    make_calibration(os.path.join(a.out, "calib", "remote_b"), REMOTES["remote_b"])
    make_session(os.path.join(a.out, "session.cu8"), [REMOTES["remote_a"], REMOTES["remote_b"]])
    print("wrote", a.out)
