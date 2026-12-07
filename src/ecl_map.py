"""Build a mapping from labeled calibration presses, and match new presses to it."""
import time
import numpy as np
from ecl_dsp import align_score

BUTTONS = ("smooth", "bumpy", "side")
LEVELS = [1, 2, 3, 4, 5, 6, 7, "VT"]


def _ranges(pos):
    out, start, prev = [], None, None
    for p in pos:
        if start is None:
            start = prev = p
        elif p == prev + 1:
            prev = p
        else:
            out.append([start, prev]); start = prev = p
    if start is not None:
        out.append([start, prev])
    return out


def _aligned(cores, ref):
    out = []
    for c in cores:
        if len(c) != len(ref):
            continue
        _, s = align_score(c, ref, circular=True)
        out.append(c[s:] + c[:s])
    return out


def analyze_fields(remotes):
    """Which bit positions follow the button, the level, or the remote."""
    all_entries = [(rn, e) for rn, r in remotes.items() for e in r["entries"] if e["periodic"]]
    if not all_entries:
        return {"note": "no repeating frames captured; field analysis skipped"}
    lens = [len(e["core"]) for _, e in all_entries]
    L = max(set(lens), key=lens.count)
    ents = [(rn, e) for rn, e in all_entries if len(e["core"]) == L]
    ref = ents[0][1]["core"]
    # cores are end-aligned (taken from the end of each burst), so positions line up as-is
    rows = [(rn, e["button"], str(e["level"]), e["core"]) for rn, e in ents]
    A = np.array([[int(ch) for ch in r[3]] for r in rows])
    res = {"frame_len": L, "aligned_to": "end of burst (bit 0 = first bit of the last full repeat)"}
    by_remote = {}
    for i, (rn, b, l, _) in enumerate(rows):
        by_remote.setdefault(rn, []).append(i)

    def pure(vals, tol=0.85):
        vals = list(vals)
        return max(vals.count(0), vals.count(1)) >= tol * len(vals)

    def determined_by(key_idx, idxs, p):
        groups = {}
        for i in idxs:
            groups.setdefault(rows[i][key_idx], []).append(A[i, p])
        return all(pure(v) for v in groups.values())

    const, button, level, other, idbits = [], [], [], [], []
    for p in range(L):
        within_const = all(pure(A[idxs, p]) for idxs in by_remote.values())
        if within_const:
            vals = {int(round(np.mean(A[idxs, p]))) for idxs in by_remote.values()}
            (idbits if len(vals) > 1 else const).append(p)
            continue
        allidx = list(range(len(rows)))
        if determined_by(1, allidx, p) and not determined_by(2, allidx, p):
            button.append(p)
        elif determined_by(2, allidx, p) and not determined_by(1, allidx, p):
            level.append(p)
        else:
            other.append(p)
    res.update({
        "constant_bits": _ranges(const),
        "remote_id_bits": _ranges(idbits),
        "button_bits": _ranges(button),
        "level_bits": _ranges(level),
        "mixed_bits": _ranges(other),
        "reference_core": ref,
        "id_positions": idbits,
        "note": ("remote_id_bits needs at least two remotes with different ID codes; with one remote "
                 "the ID hides inside constant_bits"),
    })
    return res


def build_mapping(cal, radio_info):
    """cal: {remote_name: {"mode_setting": x, "presses": [(button, level, press_dict), ...]}}"""
    remotes = {}
    for rn, r in cal.items():
        entries, offs = [], []
        for b, l, p in r["presses"]:
            entries.append({"button": b, "level": l, "core": p["core"], "periodic": bool(p["periodic"]),
                            "len": len(p["core"])})
            offs.append(p["carrier_offset_hz"])
        remotes[rn] = {
            "mode_setting": r.get("mode_setting"),
            "carrier_offset_hz": float(np.mean(offs)) if offs else None,
            "carrier_offset_std_hz": float(np.std(offs)) if offs else None,
            "entries": entries,
        }
    # can carrier offset tell remotes apart? (useful if both remotes share one ID code)
    names = list(remotes)
    sep = {}
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = remotes[names[i]], remotes[names[j]]
            d = abs(a["carrier_offset_hz"] - b["carrier_offset_hz"])
            spread = (a["carrier_offset_std_hz"] + b["carrier_offset_std_hz"]) / 2 + 30
            sep[f"{names[i]}|{names[j]}"] = {"diff_hz": d, "usable": bool(d > 4 * spread and d > 150)}
    return {
        "version": 1,
        "created": time.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "radio": radio_info,
        "remotes": remotes,
        "carrier_separation": sep,
        "fields": analyze_fields(remotes),
        "verified_real_format": not radio_info.get("synthetic", False),
    }


class Matcher:
    def __init__(self, mapping, min_score=0.92):
        self.m = mapping
        self.min_score = min_score
        self.idpos = mapping.get("fields", {}).get("id_positions") or []
        self.ref = mapping.get("fields", {}).get("reference_core")

    def match(self, press):
        core = press["core"]
        scored = []
        for rn, r in self.m["remotes"].items():
            for e in r["entries"]:
                circ = press["periodic"] and e["periodic"]
                sc, _ = align_score(core, e["core"], circular=circ)
                scored.append((sc, rn, e))
        if not scored:
            return None
        scored.sort(key=lambda t: -t[0])
        best = scored[0]
        out = {"match_score": round(best[0], 3), "button": "unknown", "level": "", "person_guess": "unknown",
               "who_method": "", "mode": "", "remote_id": ""}
        if best[0] < self.min_score:
            return out
        out.update(button=best[2]["button"], level=best[2]["level"])
        ties = [t for t in scored if t[0] >= best[0] - 0.02]
        tie_remotes = sorted({t[1] for t in ties})
        same_label = {(t[2]["button"], str(t[2]["level"])) for t in ties}
        if len(same_label) > 1:
            out["button"] = "ambiguous:" + "/".join(sorted(f"{b}-{l}" for b, l in same_label))
        if len(tie_remotes) == 1:
            out["person_guess"], out["who_method"] = tie_remotes[0], "frame"
        else:
            # remotes send identical frames (shared ID code): try carrier-offset fingerprint
            offs = {rn: self.m["remotes"][rn]["carrier_offset_hz"] for rn in tie_remotes}
            usable = all(v.get("usable") for k, v in self.m.get("carrier_separation", {}).items()
                         if set(k.split("|")) <= set(tie_remotes))
            near = min(offs, key=lambda rn: abs(offs[rn] - press["carrier_offset_hz"]))
            if usable:
                out["person_guess"], out["who_method"] = near, "carrier_offset(experimental)"
            else:
                out["person_guess"], out["who_method"] = "unknown", "shared_id_not_separable"
        rn = out["person_guess"] if out["person_guess"] in self.m["remotes"] else best[1]
        out["mode"] = self.m["remotes"][rn].get("mode_setting") or ""
        if self.idpos and self.ref and press["periodic"] and len(core) == len(self.ref):
            bits = "".join(core[p] for p in self.idpos)
            out["remote_id"] = f"0x{int(bits, 2):0{(len(bits) + 3) // 4}x}" if bits else ""
        else:
            out["remote_id"] = f"cal:{best[1]}"
        return out
