"""Thin wrapper around pyrtlsdr. Receive only."""
import os, time
from ecl_dsp import TARGET_HZ, DEFAULT_FS, DEFAULT_OFFSET


def open_sdr(gain=20.0, ppm=0, direct_sampling=0, fs=DEFAULT_FS, offset=DEFAULT_OFFSET, target=TARGET_HZ):
    if os.environ.get("ECL_FAKE_IQ"):
        return FakeSdr(os.environ["ECL_FAKE_IQ"], fs)
    try:
        from rtlsdr import RtlSdr
    except Exception as e:  # pragma: no cover
        raise SystemExit(
            "Could not load pyrtlsdr / librtlsdr: %s\n"
            "Mac: brew install librtlsdr, then export DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib\n"
            "Pi:  sudo apt install rtl-sdr librtlsdr-dev\n"
            "Or:  pip install 'pyrtlsdr[lib]'" % e)
    sdr = RtlSdr()
    sdr.sample_rate = fs
    if direct_sampling:
        sdr.set_direct_sampling(direct_sampling)
    sdr.center_freq = target - offset
    if ppm:
        sdr.freq_correction = int(ppm)
    sdr.gain = gain if gain != "auto" else "auto"
    time.sleep(0.2)
    sdr.read_samples(16384)  # flush
    return sdr


def chunks(sdr, n=1 << 16):
    """Yield (samples, wall_time_at_end_of_chunk)."""
    while True:
        x = sdr.read_samples(n)
        yield x, time.time()


class FakeSdr:
    """File-backed stand-in for the radio, used by tests (ECL_FAKE_IQ=/path/file.cu8).
    ECL_FAKE_SPEED=20 replays 20x faster than real time. At end of file it raises KeyboardInterrupt."""

    def __init__(self, path, fs=DEFAULT_FS, speed=None):
        import numpy as np
        from ecl_dsp import read_cu8
        self.x = read_cu8(path)
        self.fs, self.pos = fs, 0
        self.speed = float(speed or os.environ.get("ECL_FAKE_SPEED", "20"))

    def read_samples(self, n):
        import numpy as np
        if self.pos >= len(self.x):
            raise KeyboardInterrupt
        out = self.x[self.pos:self.pos + n]
        self.pos += n
        if len(out) < n:
            out = np.concatenate([out, np.zeros(n - len(out), np.complex64)])
        time.sleep(n / self.fs / self.speed)
        return out

    def close(self):
        pass
