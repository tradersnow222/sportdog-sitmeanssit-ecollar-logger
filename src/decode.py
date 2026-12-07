#!/usr/bin/env python3
"""Detect bursts and demodulate a .cu8 capture. Prints every press it finds.

Auto-estimates FSK vs ASK, deviation, symbol rate, carrier offset, and the repeating frame.
Example:  python3 decode.py captures/test.cu8 [--json out.json]
"""
import argparse, json
from ecl_dsp import decode_file


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file")
    ap.add_argument("--json")
    a = ap.parse_args()
    presses, info = decode_file(a.file)
    print(f"fs={info['fs']} offset={info['offset']} clip={info['clip_frac']:.4f}  presses={len(presses)}")
    for i, p in enumerate(presses):
        print(f"[{i}] t={p['t_rel_s']:.3f}s dur={p['duration_ms']:.0f}ms bursts={p['n_bursts']} {p['mode']} "
              f"rate={p['symbol_rate']:.0f}Bd dev={p['deviation_hz']:.0f}Hz cfo={p['carrier_offset_hz']:.0f}Hz "
              f"snr~{p['peak_db']:.0f}dB repeat={'yes' if p['periodic'] else 'no'}")
        print(f"     core({len(p['core'])}): {p['core']}")
    if a.json:
        with open(a.json, "w") as f:
            json.dump(presses, f, indent=1)


if __name__ == "__main__":
    main()
