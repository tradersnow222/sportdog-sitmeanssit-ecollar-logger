"""Status LED on the Pi (green ACT LED). Fails silently anywhere it is not available.

Patterns:
  one short blink every 4 s      listening (logging)
  3 quick flashes                a press was logged
  fast steady blinking           radio not found, retrying
Set ECL_LED_DIR to point at a fake LED folder (used by tests). ECL_LED_INVERT=1 flips polarity.
"""
import glob, os, threading, time


class Led:
    def __init__(self):
        d = os.environ.get("ECL_LED_DIR")
        if not d:
            cands = sorted(glob.glob("/sys/class/leds/ACT")) + sorted(glob.glob("/sys/class/leds/led0"))
            d = cands[0] if cands else None
        self.dir = d
        self.invert = os.environ.get("ECL_LED_INVERT") == "1"
        self.ok = False
        self.mode = "listen"
        self._stop = threading.Event()
        self._pending = 0
        self._lock = threading.Lock()
        self._old_trigger = None
        if self.dir:
            try:
                with open(os.path.join(self.dir, "trigger")) as f:
                    t = f.read()
                self._old_trigger = t[t.index("[") + 1:t.index("]")] if "[" in t else None
                self._w("trigger", "none")
                self.ok = True
            except (OSError, ValueError):
                self.ok = False
        self.thread = threading.Thread(target=self._run, daemon=True)
        if self.ok:
            self.thread.start()

    def _w(self, name, val):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(str(val))

    def _set(self, on):
        tr = os.environ.get("ECL_LED_TRACE")  # tests: log every change
        if tr:
            with open(tr, "a") as f:
                f.write("1\n" if on else "0\n")
        try:
            self._w("brightness", 1 if (on != self.invert) else 0)
        except OSError:
            self.ok = False

    def _run(self):
        last = 0.0
        while not self._stop.is_set() and self.ok:
            if self._pending > 0:
                with self._lock:
                    self._pending -= 1
                for _ in range(3):
                    self._set(True); time.sleep(0.07); self._set(False); time.sleep(0.07)
                last = time.time()
                continue
            if self.mode == "error":
                self._set(True); time.sleep(0.12); self._set(False); time.sleep(0.12)
                continue
            if time.time() - last >= 4.0:
                self._set(True); time.sleep(0.06); self._set(False)
                last = time.time()
            time.sleep(0.05)

    def press(self):
        with self._lock:
            self._pending = min(self._pending + 1, 6)

    def error(self, on=True):
        self.mode = "error" if on else "listen"

    def close(self):
        self._stop.set()
        if self.ok and self.thread.is_alive():
            self.thread.join(timeout=1)
        if self.ok and self._old_trigger:
            try:
                self._w("trigger", self._old_trigger)
            except OSError:
                pass
