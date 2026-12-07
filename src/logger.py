#!/usr/bin/env python3
"""Run continuously, decode every remote press, append one CSV row per press.

Live:     python3 logger.py --mapping mapping.json --csv logs/presses.csv
Offline:  python3 logger.py --mapping mapping.json --from-file captures/x.cu8 --csv out.csv
No mapping yet? Run without --mapping: it still logs time, duration and raw bits.

Clock safety (Pi with no battery clock): every row records clock_synced (yes/no/corrected), the boot id,
and seconds since boot. If the Pi starts offline, rows say "no". When the clock later syncs (Wi-Fi),
rows from this boot are corrected automatically using the seconds-since-boot value.
"""
import argparse, csv, datetime as dt, json, os, shutil, signal, subprocess, sys, tempfile, time
from zoneinfo import ZoneInfo
from ecl_dsp import FrontEnd, PressDetector, read_cu8, read_meta, TARGET_HZ
from ecl_map import Matcher
from ecl_pub import pub
import numpy as np

MIN_PRESS_MS = float(os.environ.get("ECL_MIN_PRESS_MS", "15"))   # shorter bursts are noise
MAX_BAUD = float(os.environ.get("ECL_MAX_BAUD", "5000"))          # faster than the 8 kHz channel allows: noise
COLS = ["timestamp_local", "person_guess", "remote_id", "button", "level", "mode", "duration_ms",
        "match_score", "who_method", "carrier_offset_hz", "symbol_rate", "signal_db",
        "clock_synced", "boot_id", "boottime_s", "raw_bits"]


def boot_id():
    try:
        return open("/proc/sys/kernel/random/boot_id").read().strip().replace("-", "")[:8]
    except OSError:
        return "noboot"


def boottime():
    try:
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    except (AttributeError, OSError):
        return time.monotonic()


def ntp_synced():
    f = os.environ.get("ECL_SYNC_FILE")  # tests
    if f:
        try:
            return open(f).read().strip().lower().startswith("y")
        except OSError:
            return False
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        return out == "yes"
    except (OSError, subprocess.SubprocessError):
        return True  # not a systemd box (Mac, tests): trust the clock


class CsvSink:
    def __init__(self, path, copy_to=None):
        self.path, self.copy_to = path, copy_to
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        if not os.path.exists(path):
            with open(path, "w", newline="") as f:
                csv.writer(f).writerow(COLS)
        else:
            self._migrate()

    def _migrate(self):
        """Old files from before the clock columns: add them so appends line up."""
        with open(self.path, newline="") as f:
            rows = list(csv.reader(f))
        if rows and rows[0] != COLS:
            hdr = rows[0]
            fixed = [COLS]
            for r in rows[1:]:
                d = dict(zip(hdr, r))
                fixed.append([d.get(c, "") for c in COLS])
            self._replace(fixed)

    def _replace(self, rows):
        d = os.path.dirname(self.path) or "."
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        with os.fdopen(fd, "w", newline="") as f:
            csv.writer(f).writerows(rows)
            f.flush(); os.fsync(f.fileno())
        os.replace(tmp, self.path)

    def write(self, row):
        with open(self.path, "a", newline="") as f:
            csv.writer(f).writerow([row.get(c, "") for c in COLS])
            f.flush(); os.fsync(f.fileno())
        self._copy()

    def fix_unsynced(self, this_boot_id, wall_minus_boot, tz):
        """Rewrite rows of this boot that were logged before the clock synced."""
        with open(self.path, newline="") as f:
            rows = list(csv.reader(f))
        if not rows:
            return 0
        hdr, n = rows[0], 0
        i_ts, i_cs, i_b, i_bt = (hdr.index(c) for c in ("timestamp_local", "clock_synced", "boot_id", "boottime_s"))
        for r in rows[1:]:
            if len(r) > max(i_ts, i_cs, i_b, i_bt) and r[i_cs] == "no" and r[i_b] == this_boot_id and r[i_bt]:
                ts = wall_minus_boot + float(r[i_bt])
                r[i_ts] = dt.datetime.fromtimestamp(ts, tz).isoformat(timespec="milliseconds")
                r[i_cs] = "corrected"
                n += 1
        if n:
            self._replace(rows)
            self._copy()
        return n

    def _copy(self):
        if self.copy_to:
            try:
                os.makedirs(self.copy_to, exist_ok=True)
                shutil.copy2(self.path, os.path.join(self.copy_to, os.path.basename(self.path)))
            except OSError as e:
                print("copy-to failed:", e, file=sys.stderr)


def to_row(p, wall, boot_s, synced, bid, matcher, tz):
    ts = dt.datetime.fromtimestamp(wall, tz).isoformat(timespec="milliseconds")
    m = matcher.match(p) if matcher else None
    row = {"timestamp_local": ts, "duration_ms": round(p["duration_ms"]),
           "carrier_offset_hz": round(p["carrier_offset_hz"]), "symbol_rate": round(p["symbol_rate"]),
           "signal_db": round(p["peak_db"]), "raw_bits": p["core"],
           "clock_synced": "yes" if synced else "no", "boot_id": bid, "boottime_s": round(boot_s, 3)}
    if m:
        row.update(m)
    else:
        row.update(button="unmapped", person_guess="unknown")
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mapping")
    ap.add_argument("--csv", default="logs/presses.csv")
    ap.add_argument("--copy-to", help="folder synced by Google Drive or iCloud; CSV is copied there after each press")
    ap.add_argument("--from-file", help="decode a recorded .cu8 instead of the live radio")
    ap.add_argument("--tz", default="America/Los_Angeles")
    ap.add_argument("--gain", type=float, default=20.0)
    ap.add_argument("--ppm", type=int, default=0)
    ap.add_argument("--freq", type=float, default=TARGET_HZ)
    ap.add_argument("--min-score", type=float, default=0.92)
    ap.add_argument("--no-led", action="store_true")
    a = ap.parse_args()
    tz = ZoneInfo(a.tz)
    matcher = None
    if a.mapping:
        if not os.path.exists(a.mapping):
            print(f"No mapping at {a.mapping}. Logging raw frames only; run 'ecl calibrate' to fix.", flush=True)
        else:
            matcher = Matcher(json.load(open(a.mapping)), a.min_score)
    sink = CsvSink(a.csv, a.copy_to)
    fe = FrontEnd()
    det = PressDetector(fe.fs_out)
    n = 0
    bfull = open("/proc/sys/kernel/random/boot_id").read().strip().replace("-", "") if os.path.exists("/proc/sys/kernel/random/boot_id") else "noboot"
    bid = bfull[:8]

    if a.from_file:
        meta = read_meta(a.from_file)
        t0 = meta.get("start_epoch", time.time())
        x = read_cu8(a.from_file)
        chunk = 1 << 16
        for i in range(0, len(x), chunk):
            for p in det.feed(fe.process(x[i:i + chunk])):
                pass_row = to_row(p, t0 + p["start"] / fe.fs_out, 0.0, True, bid, matcher, tz)
                sink.write(pass_row); n += 1
        for p in det.flush():
            sink.write(to_row(p, t0 + p["start"] / fe.fs_out, 0.0, True, bid, matcher, tz)); n += 1
        print(f"done: {n} presses -> {a.csv}")
        return

    from ecl_radio import open_sdr
    led = None
    if not a.no_led:
        from led import Led
        led = Led()

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)

    sdr = None
    while sdr is None:
        try:
            sdr = open_sdr(a.gain, a.ppm, target=a.freq)
        except KeyboardInterrupt:
            return
        except Exception as e:  # radio not plugged in yet, busy, etc.
            print(f"radio not available ({e}); retrying in 5 s", flush=True)
            if led:
                led.error(True)
            time.sleep(5)
    if led:
        led.error(False)
    print(f"Listening on {a.freq/1e6:.3f} MHz. Logging to {a.csv}. boot={bid}", flush=True)

    out_count = 0
    skew = float(os.environ.get("ECL_TEST_SKEW_S", "0"))  # tests only: pretend the unsynced clock is wrong
    poll_s = float(os.environ.get("ECL_SYNC_POLL_S", "30"))
    synced = ntp_synced()

    def wall():
        return time.time() - (0.0 if synced else skew)

    last_sync_check = time.time()
    last_alive = time.time()
    last_hb = 0.0
    noise = 0

    def emit(presses, wall_end, boot_end, idx_end):
        nonlocal n
        nonlocal noise
        for p in presses:
            # Impulse noise (USB, switching supplies) looks like a very short or absurdly fast burst. Not a remote.
            if p["duration_ms"] < MIN_PRESS_MS or p["symbol_rate"] > MAX_BAUD:
                noise += 1
                print(f"ignored noise burst: {p['duration_ms']:.0f} ms, {p['symbol_rate']:.0f} Bd (total {noise})", flush=True)
                continue
            dtsec = (idx_end - p["start"]) / fe.fs_out
            row = to_row(p, wall_end - dtsec, boot_end - dtsec, synced, bid, matcher, tz)
            sink.write(row); n += 1
            pub({"k": "press", "ts": row["timestamp_local"], "who": row.get("person_guess", ""), "button": row.get("button", ""),
                 "level": row.get("level", ""), "dur": row["duration_ms"], "score": row.get("match_score", ""),
                 "sig": row["signal_db"], "clock": row["clock_synced"], "raw": row["raw_bits"],
                 "method": row.get("who_method", ""), "hz": row["carrier_offset_hz"], "baud": row["symbol_rate"]})
            if led:
                led.press()
            print(f"{row['timestamp_local']}  {row.get('person_guess','')}  {row.get('button','')} "
                  f"L{row.get('level','')}  {row['duration_ms']} ms  score={row.get('match_score','')} "
                  f"clock={row['clock_synced']}", flush=True)

    try:
        while True:
            x = sdr.read_samples(1 << 16)
            wall_end, boot_end = wall(), boottime()
            y = fe.process(x)
            out_count += len(y)
            if len(y) >= 8:
                m = len(y) // 4 * 4
                pw = (np.abs(y[:m]) ** 2).reshape(4, -1).mean(axis=1)
                pub({"k": "lvl", "t": round(time.time(), 3), "db": [round(float(v), 1) for v in 10 * np.log10(pw + 1e-12)]})
            if time.time() - last_hb >= 1.0:
                last_hb = time.time()
                pub({"k": "status", "mode": "logging", "freq": a.freq, "gain": a.gain, "mapped": matcher is not None,
                     "synced": synced, "boot": bid, "n": n, "noise": noise})
            emit(det.feed(y), wall_end, boot_end, out_count)
            if time.time() - last_sync_check > poll_s:
                last_sync_check = time.time()
                now = ntp_synced()
                if now and not synced:
                    k = sink.fix_unsynced(bid, time.time() - boot_end, tz)
                    print(f"clock synced; corrected {k} earlier rows", flush=True)
                synced = now
            if time.time() - last_alive > 600:
                last_alive = time.time()
                print(f"alive, {n} presses logged since start", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            emit(det.flush(), wall(), boottime(), out_count)
        except Exception:
            pass
        try:
            sdr.close()
        except Exception:
            pass
        if led:
            led.close()
        print(f"stopped: {n} presses logged to {a.csv}", flush=True)


if __name__ == "__main__":
    main()
