"""Core DSP for the e-collar logger.

Pipeline: raw RTL-SDR IQ (cu8) -> mix the remote's channel to 0 Hz -> low-pass
and decimate -> burst detection on power -> per-burst feature (FM discriminator
for FSK, magnitude for ASK) -> two-level slicer -> run-length symbol timing
estimate -> bits -> repeat-period detection -> "core" frame per press.

Only numpy is required. Nothing in here transmits anything.
"""
import json
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # tiny matrices: threads only add overhead
os.environ.setdefault("OMP_NUM_THREADS", "1")
import numpy as np

TARGET_HZ = 27.145e6        # channel from the IC record for SDT00-13866
DEFAULT_FS = 250_000        # RTL-SDR sample rate (valid range 225001-300000)
DEFAULT_OFFSET = 62_500     # fs/4: tune this far below target (dodges the DC spike; makes the mixer trivial)
DECIM = 8                   # 250k / 8 = 31.25 kS/s baseband


# ---------------------------------------------------------------- file io
def read_cu8(path, max_samples=None):
    raw = np.fromfile(path, dtype=np.uint8, count=-1 if max_samples is None else 2 * max_samples)
    raw = raw[: len(raw) // 2 * 2].astype(np.float32)
    raw = (raw - 127.5) / 127.5
    return (raw[0::2] + 1j * raw[1::2]).astype(np.complex64)


def write_cu8(path, x):
    x = np.asarray(x)
    out = np.empty(2 * len(x), dtype=np.float32)
    out[0::2] = x.real
    out[1::2] = x.imag
    out = np.clip(np.round(out * 127.5 + 127.5), 0, 255).astype(np.uint8)
    out.tofile(path)


def read_meta(path):
    mp = path + ".json"
    if os.path.exists(mp):
        with open(mp) as f:
            return json.load(f)
    return {}


def write_meta(path, meta):
    with open(path + ".json", "w") as f:
        json.dump(meta, f, indent=2)


# ---------------------------------------------------------------- front end
def lowpass_taps(fs, cutoff, ntaps=129):
    n = np.arange(ntaps) - (ntaps - 1) / 2
    h = np.sinc(2 * cutoff / fs * n) * np.blackman(ntaps)
    return (h / h.sum()).astype(np.float32)


class FrontEndSlow:
    """Streaming mixer + FIR + decimator with state across chunks (general offset, slower)."""

    def __init__(self, fs=DEFAULT_FS, offset=DEFAULT_OFFSET, decim=DECIM, cutoff=12_000):
        self.fs, self.offset, self.decim = fs, offset, decim
        self.taps = lowpass_taps(fs, cutoff)
        self.tail = np.zeros(len(self.taps) - 1, dtype=np.complex64)
        self.n = 0          # absolute input sample counter (mixer phase)
        self.phase_mod = 0  # decimation phase carried across chunks

    @property
    def fs_out(self):
        return self.fs / self.decim

    def process(self, x):
        x = np.asarray(x, dtype=np.complex64)
        t = (self.n + np.arange(len(x))) / self.fs
        self.n += len(x)
        x = x * np.exp(-2j * np.pi * self.offset * t).astype(np.complex64)
        xx = np.concatenate([self.tail, x])
        self.tail = xx[-(len(self.taps) - 1):]
        y = np.convolve(xx, self.taps, mode="valid")  # len == len(x)
        start = (-self.phase_mod) % self.decim
        out = y[start:: self.decim]
        self.phase_mod = (self.phase_mod + len(x)) % self.decim
        return out.astype(np.complex64)


class FrontEndFast:
    """Cheap front end for small CPUs (Pi Zero): needs offset == fs/4 and decim == 8.

    Mixing by exp(-j*2*pi*n/4) = (-j)^n is folded into the filter weights, and the low-pass FIR
    (64 taps, 12 kHz cutoff) is evaluated only at the kept output samples, as 8 small
    matrix-vector products. About 16x less arithmetic than FrontEndSlow, same output.
    """
    NB = 8  # blocks of 8 input samples per output => 64 taps

    def __init__(self, fs=DEFAULT_FS, offset=None, decim=DECIM, cutoff=12_000):
        if decim != 8 or (offset is not None and abs(offset - fs / 4) > 1e-6):
            raise ValueError("FrontEndFast needs offset == fs/4 and decim == 8")
        self.fs, self.offset, self.decim = fs, fs / 4, decim
        taps = lowpass_taps(fs, cutoff, ntaps=self.NB * 8).astype(np.float32)
        mix = np.array([1, -1j, -1, 1j] * 2, dtype=np.complex64)       # (-j)^n over one 8-sample block
        # y[k] = sum_{b} sum_{j} taps[b*8+j'] ... with taps reversed so that newest sample gets last tap
        w = (taps[::-1].reshape(self.NB, 8) * mix[None, :]).astype(np.complex64)
        # sample index within an 8-block is the same as n mod 8 as long as blocks start at multiples of 8
        # mixer phase uses absolute n, so the mixer phase of block start must be accounted for:
        # block start index is always a multiple of 8, and (-j)^8 = 1, so the pattern repeats exactly.
        self.w = w
        self.buf = np.zeros(0, np.complex64)

    @property
    def fs_out(self):
        return self.fs / self.decim

    def process(self, x):
        x = np.asarray(x, dtype=np.complex64)
        self.buf = np.concatenate([self.buf, x])
        nb = len(self.buf) // 8
        n_out = nb - self.NB + 1
        if n_out <= 0:
            return np.zeros(0, np.complex64)
        X = self.buf[: nb * 8].reshape(nb, 8)
        y = np.zeros(n_out, np.complex64)
        for b in range(self.NB):
            y += X[b: b + n_out] @ self.w[b]
        self.buf = self.buf[n_out * 8:]
        return y


def FrontEnd(fs=DEFAULT_FS, offset=DEFAULT_OFFSET, decim=DECIM, cutoff=12_000, slow=False):
    """Pick the cheap front end whenever the geometry allows it."""
    if not slow and decim == 8 and abs(offset - fs / 4) < 1e-6:
        return FrontEndFast(fs, offset, decim, cutoff)
    return FrontEndSlow(fs, offset, decim, cutoff)


# ---------------------------------------------------------------- helpers
def movavg(x, n):
    n = max(1, int(n))
    if n == 1:
        return x
    c = np.cumsum(np.concatenate([[0.0], x]))
    y = (c[n:] - c[:-n]) / n
    pad = n - 1
    return np.concatenate([np.full(pad // 2, y[0]), y, np.full(pad - pad // 2, y[-1])])


def two_levels(v, iters=20):
    """1-D k-means with k=2. Returns (lo, hi)."""
    lo, hi = np.percentile(v, 10), np.percentile(v, 90)
    if hi - lo < 1e-9:
        return lo, hi
    for _ in range(iters):
        thr = (lo + hi) / 2
        a, b = v[v <= thr], v[v > thr]
        if len(a) == 0 or len(b) == 0:
            break
        lo2, hi2 = a.mean(), b.mean()
        if abs(lo2 - lo) < 1e-6 and abs(hi2 - hi) < 1e-6:
            break
        lo, hi = lo2, hi2
    return lo, hi


def bimodality(v, lo, hi):
    """Separation of the two clusters relative to their spread (higher is better)."""
    thr = (lo + hi) / 2
    a, b = v[v <= thr], v[v > thr]
    if len(a) < 4 or len(b) < 4:
        return 0.0
    s = np.sqrt((a.var() + b.var()) / 2) + 1e-12
    return float((hi - lo) / s)


def runs(b):
    """Run-length encode a boolean array -> (values, lengths)."""
    if len(b) == 0:
        return np.array([], bool), np.array([], int)
    idx = np.flatnonzero(np.diff(b.astype(np.int8))) + 1
    starts = np.concatenate([[0], idx])
    lens = np.diff(np.concatenate([starts, [len(b)]]))
    return b[starts], lens


def median3(b):
    if len(b) < 3:
        return b
    s = b[:-2].astype(int) + b[1:-1] + b[2:]
    out = b.copy()
    out[1:-1] = s >= 2
    return out


def estimate_symbol_period(lengths, fs):
    """Estimate samples per symbol from run lengths (runs are integer multiples)."""
    L = np.asarray(lengths, float)
    L = L[1:-1] if len(L) > 4 else L  # edges are clipped by burst start/end
    L = L[L >= 3]
    if len(L) == 0:
        return None
    lo = np.percentile(L, 5)
    small = L[L <= 1.6 * lo]
    T = small.mean()
    for _ in range(5):  # least-squares refinement over all runs
        k = np.maximum(1, np.round(L / T))
        T = L.sum() / k.sum()
    k = np.maximum(1, np.round(L / T))
    resid = float(np.mean(np.abs(L / T - k)))
    return T, resid


# ---------------------------------------------------------------- bursts
def find_bursts(y, fs, thr_db=10.0, min_ms=10.0, merge_ms=6.0, noise_floor=None):
    p = np.abs(y) ** 2
    env = movavg(p, fs * 0.0005)
    floor = noise_floor if noise_floor is not None else max(np.percentile(env, 20), 1e-12)
    act = env > floor * 10 ** (thr_db / 10)
    vals, lens = runs(act)
    out, pos = [], 0
    for v, l in zip(vals, lens):
        if v:
            out.append([pos, pos + l])
        pos += l
    merged = []
    for s, e in out:
        if merged and s - merged[-1][1] < merge_ms * 1e-3 * fs:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return [(s, e) for s, e in merged if e - s >= min_ms * 1e-3 * fs], floor


def find_period(bits, min_p=12):
    n = len(bits)
    if n < 2 * min_p:
        return None
    a = np.frombuffer(bits.encode(), dtype=np.uint8)
    best = None
    for p in range(min_p, n // 2 + 1):
        # skip the head: the first frame often carries a longer preamble
        s = min(16, n // 4)
        if n - s - p < max(p, 24):
            continue
        agree = np.mean(a[s:n - p] == a[s + p:])
        if agree >= 0.97:
            best = p
            break
    return best


def demod_burst(seg, fs, mode="auto"):
    """seg: complex baseband for one burst. Returns dict or None."""
    if len(seg) < 16:
        return None
    trim = max(2, int(0.0003 * fs))
    inst = np.angle(seg[1:] * np.conj(seg[:-1])) * fs / (2 * np.pi)
    inst = movavg(inst, max(1, int(fs * 0.00015)))[trim:-trim] if len(inst) > 2 * trim + 8 else inst
    mag = np.abs(seg)[trim:-trim] if len(seg) > 2 * trim + 8 else np.abs(seg)
    cands = {}
    if mode in ("auto", "fsk"):
        lo, hi = two_levels(inst)
        cands["fsk"] = (inst, lo, hi, bimodality(inst, lo, hi))
    if mode in ("auto", "ask"):
        lo, hi = two_levels(mag)
        sc = bimodality(mag, lo, hi)
        # require a real on/off ratio to call it ASK
        if hi > 0 and lo / hi > 0.5:
            sc = 0.0
        cands["ask"] = (mag, lo, hi, sc)
    # a strong on/off envelope means ASK even if the discriminator looks bimodal on noise
    if "ask" in cands and cands["ask"][3] >= 3.0 and cands["ask"][2] > 0 and cands["ask"][1] / cands["ask"][2] < 0.3:
        m = "ask"
    else:
        m = max(cands, key=lambda k: cands[k][3])
    v, lo, hi, score = cands[m]
    if score < 3.0:
        return None
    thr = (lo + hi) / 2
    b = median3(median3(v > thr))
    vals, lens = runs(b)
    est = estimate_symbol_period(lens, fs)
    if est is None:
        return None
    T, resid = est
    if T < 3:
        return None
    bits = clock_slice(movavg(v, max(1, int(T * 0.6))), thr, T)
    if len(bits) < 8:
        return None
    res = {
        "mode": m,
        "symbol_rate": fs / T,
        "timing_resid": resid,
        "separation": score,
        "bits": bits,
    }
    if m == "fsk":
        res["deviation_hz"] = (hi - lo) / 2
        res["carrier_offset_hz"] = (hi + lo) / 2
    else:
        res["deviation_hz"] = 0.0
        res["carrier_offset_hz"] = float(np.median(inst)) if len(inst) else 0.0
    return res


def clock_slice(v, thr, T):
    """Sample at symbol centers with a simple transition-tracking clock (robust to noise glitches)."""
    b = v > thr
    tr = np.flatnonzero(np.diff(b.astype(np.int8))) + 0.5
    if len(tr) == 0:
        return ""
    t = tr[0] + T / 2          # first symbol center after the first transition
    # include symbols before the first transition
    k0 = int(np.floor((t - 0) / T))
    t -= k0 * T
    out = []
    j = 0
    while t < len(v):
        edge = t - T / 2
        while j < len(tr) and tr[j] < edge - T / 2:
            j += 1
        if j < len(tr) and abs(tr[j] - edge) < T * 0.4:
            t += 0.25 * (tr[j] - edge)   # nudge toward the observed boundary
        i = int(round(t))
        if 0 <= i < len(v):
            out.append("1" if v[i] > thr else "0")
        t += T
    return "".join(out)


def core_of(bits):
    """Steady repeating unit of a burst, end-aligned (first frame may carry extra preamble)."""
    p = find_period(bits)
    if p is None:
        return bits, None
    n = len(bits) // p
    chunks = [bits[len(bits) - (i + 1) * p: len(bits) - i * p] for i in range(n)]
    vals, counts = np.unique(chunks, return_counts=True)
    return str(vals[np.argmax(counts)]), p


# ---------------------------------------------------------------- matching
def _arr(s):
    return np.frombuffer(s.encode(), dtype=np.uint8)


def align_score(a, b, circular=False, ignore=None):
    """Best fraction of matching bits over shifts. ignore: positions in b to skip."""
    A, B = _arr(a), _arr(b)
    if len(A) == 0 or len(B) == 0:
        return 0.0, 0
    mask = np.ones(len(B), bool)
    if ignore:
        mask[[i for i in ignore if i < len(B)]] = False
    best, bshift = 0.0, 0
    if circular and abs(len(A) - len(B)) <= 2:
        n = min(len(A), len(B))
        A2, B2, m2 = A[:n], B[:n], mask[:n]
        for s in range(n):
            r = np.roll(A2, -s)
            sc = np.mean((r == B2)[m2]) if m2.any() else 0
            if sc > best:
                best, bshift = sc, s
        return float(best), bshift
    # slide the shorter string fully inside the longer one
    short, long_, smask = (A, B, None) if len(A) <= len(B) else (B, A, mask)
    for sh in range(len(long_) - len(short) + 1):
        if smask is None:
            eq = short == long_[sh:sh + len(short)]
            sel = mask[sh:sh + len(short)]
        else:
            eq = short == long_[sh:sh + len(short)]
            sel = smask
        if not sel.any():
            continue
        sc = np.mean(eq[sel]) - 0.001 * abs(len(A) - len(B))
        if sc > best:
            best, bshift = sc, sh
    return float(best), bshift


# ---------------------------------------------------------------- stream
class PressDetector:
    """Feed decimated baseband; emits completed presses (list of bursts)."""

    def __init__(self, fs_out, press_gap_s=0.30, max_buf_s=15.0, thr_db=10.0):
        self.fs = fs_out
        self.gap = int(press_gap_s * fs_out)
        self.maxbuf = int(max_buf_s * fs_out)
        self.thr_db = thr_db
        self.buf = np.zeros(0, np.complex64)
        self.buf_start = 0  # absolute sample index of buf[0]
        self.floor = None

    def feed(self, y):
        self.buf = np.concatenate([self.buf, y])
        out = []
        env = movavg(np.abs(self.buf) ** 2, self.fs * 0.0005)
        # noise floor from the NEW chunk only, and only when it looks quiet
        q = float(np.percentile(env[-len(y):], 20)) if len(y) else (self.floor or 1e-12)
        if self.floor is None:
            self.floor = q
        elif q < 2 * self.floor:
            self.floor = 0.9 * self.floor + 0.1 * q
            self.loud = 0
        else:
            self.loud = getattr(self, "loud", 0) + 1
            if self.loud > 60:  # noise really went up (gain change, new interference): re-learn
                self.floor, self.loud = q, 0
        act = np.flatnonzero(env > self.floor * 10 ** (self.thr_db / 10))
        if len(act) == 0:
            keep = int(0.05 * self.fs)
            drop = max(0, len(self.buf) - keep)
            self.buf, self.buf_start = self.buf[drop:], self.buf_start + drop
            return out
        last = act[-1]
        if len(self.buf) - last > self.gap or len(self.buf) > self.maxbuf:
            end = min(len(self.buf), last + int(0.01 * self.fs))
            out.extend(self._process(self.buf[:end], self.buf_start))
            self.buf, self.buf_start = self.buf[end:], self.buf_start + end
        return out

    def flush(self):
        out = self._process(self.buf, self.buf_start) if len(self.buf) else []
        self.buf_start += len(self.buf)
        self.buf = np.zeros(0, np.complex64)
        return out

    def _process(self, seg, base):
        bursts, _ = find_bursts(seg, self.fs, self.thr_db, noise_floor=self.floor)
        decoded = []
        for s, e in bursts:
            d = demod_burst(seg[s:e], self.fs)
            if d is None:
                continue
            d["start"], d["end"] = base + s, base + e
            d["peak_db"] = float(10 * np.log10(np.max(np.abs(seg[s:e]) ** 2) / self.floor + 1e-12))
            decoded.append(d)
        # group bursts into presses: gap < press_gap and similar content
        presses, cur = [], []
        for d in decoded:
            if cur and d["start"] - cur[-1]["end"] < self.gap:
                cur.append(d)
            else:
                if cur:
                    presses.append(cur)
                cur = [d]
        if cur:
            presses.append(cur)
        return [summarize_press(p, self.fs) for p in presses]


def summarize_press(bursts, fs):
    allbits = [b["bits"] for b in bursts]
    cores = [core_of(b)[0] for b in allbits]
    vals, counts = np.unique(cores, return_counts=True)
    core = str(vals[np.argmax(counts)])
    longest = max(bursts, key=lambda b: len(b["bits"]))
    period = core_of(longest["bits"])[1]
    return {
        "start": bursts[0]["start"],
        "end": bursts[-1]["end"],
        "duration_ms": (bursts[-1]["end"] - bursts[0]["start"]) / fs * 1000,
        "n_bursts": len(bursts),
        "core": core,
        "periodic": period is not None or len(bursts) > 1,
        "mode": longest["mode"],
        "symbol_rate": float(np.median([b["symbol_rate"] for b in bursts])),
        "deviation_hz": float(np.median([b["deviation_hz"] for b in bursts])),
        "carrier_offset_hz": float(np.median([b["carrier_offset_hz"] for b in bursts])),
        "peak_db": float(max(b["peak_db"] for b in bursts)),
        "raw_bits": longest["bits"],
    }


def decode_file(path, fs=None, offset=None, chunk=1 << 16):
    meta = read_meta(path)
    fs = fs or meta.get("fs", DEFAULT_FS)
    offset = offset if offset is not None else meta.get("offset_hz", DEFAULT_OFFSET)
    x = read_cu8(path)
    clip = float(np.mean((np.abs(x.real) > 0.99) | (np.abs(x.imag) > 0.99)))
    fe = FrontEnd(fs, offset)
    det = PressDetector(fe.fs_out)
    presses = []
    chunk = chunk // DECIM * DECIM
    for i in range(0, len(x), chunk):
        presses += det.feed(fe.process(x[i:i + chunk]))
    presses += det.flush()
    for p in presses:
        p["t_rel_s"] = p["start"] / fe.fs_out
    return presses, {"fs": fs, "offset": offset, "fs_out": fe.fs_out, "clip_frac": clip, "meta": meta}
