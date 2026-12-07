#!/usr/bin/env python3
"""Summarize logs: who pressed what, how often, at which levels.

Inputs (any mix):
  --radio logs/presses.csv        from logger.py
  --taps  taps.csv                optional manual tap log: timestamp,person,button,level,source
Who-pressed for radio rows: uses person_guess from the radio if known; otherwise the most recent
'session' tap (button = session) by either person within --session-hours.
Example:  python3 analyze.py --radio logs/presses.csv --taps taps.csv
"""
import argparse, csv, datetime as dt
from collections import Counter, defaultdict


def parse_ts(s):
    return dt.datetime.fromisoformat(s.strip().replace("Z", "+00:00"))


def load_taps(path):
    rows = []
    for line in open(path, encoding="utf-8"):
        parts = [p.strip() for p in line.strip().split(",")]
        if len(parts) < 4 or parts[0].lower().startswith("timestamp"):
            continue
        try:
            rows.append({"ts": parse_ts(parts[0]), "person": parts[1].lower(), "button": parts[2].lower(),
                         "level": parts[3], "source": "tap"})
        except ValueError:
            pass
    return rows


def load_radio(path):
    out = []
    for r in csv.DictReader(open(path)):
        out.append({"ts": parse_ts(r["timestamp_local"]), "person": r.get("person_guess", "unknown"),
                    "button": r.get("button", ""), "level": r.get("level", ""),
                    "duration_ms": float(r.get("duration_ms") or 0), "source": "radio"})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--radio")
    ap.add_argument("--taps")
    ap.add_argument("--session-hours", type=float, default=2.0)
    a = ap.parse_args()
    taps = load_taps(a.taps) if a.taps else []
    radio = load_radio(a.radio) if a.radio else []
    sessions = sorted([t for t in taps if t["button"] == "session"], key=lambda t: t["ts"])
    for r in radio:
        if r["person"] in ("", "unknown"):
            prior = [s for s in sessions if s["ts"] <= r["ts"] and (r["ts"] - s["ts"]).total_seconds() < a.session_hours * 3600]
            if prior:
                r["person"] = prior[-1]["person"] + "(session)"
    events = [t for t in taps if t["button"] != "session"] + radio
    by = defaultdict(list)
    for e in events:
        by[(e["source"], e["person"])].append(e)
    for (src, person), ev in sorted(by.items()):
        days = {e["ts"].date() for e in ev}
        print(f"\n== {person} ({src}): {len(ev)} presses over {len(days)} day(s), {len(ev)/max(1,len(days)):.1f}/day")
        print("   buttons:", dict(Counter(e["button"] for e in ev).most_common()))
        print("   levels: ", dict(sorted(Counter(str(e["level"]) for e in ev).items())))
        lv = [int(e["level"]) for e in ev if str(e["level"]).isdigit()]
        if lv:
            print(f"   avg level {sum(lv)/len(lv):.2f}, max {max(lv)}")
        d = [e["duration_ms"] for e in ev if e.get("duration_ms")]
        if d:
            print(f"   median hold {sorted(d)[len(d)//2]:.0f} ms")


if __name__ == "__main__":
    main()
