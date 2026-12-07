# Synthetic sample data

**Everything in this folder is synthetic.** It was produced by `src/synth.py` (fake radio
signals generated in software) and decoded by the logger. No real remote press has been
captured yet, so there is no real data in this repository.

The timestamps are the fake session clock of the generator, not real training sessions.
The names `remote_a` and `remote_b` are labels for two simulated remotes.

| File | Produced by | What it is |
|---|---|---|
| `two_remotes_different_ids.csv` | `python3 src/test_chain.py` (scenario 1, output `out.csv`) | 40 simulated presses from two simulated remotes, decoded to the logger's CSV format |
| `snr_8dB.csv` | `python3 src/test_extra.py` (scenario `5_snr_8dB`, output `out.csv`) | 30 simulated presses with weak signal (8 dB SNR) |
| `results_test_chain.json` | `python3 src/test_chain.py` | Per-scenario scores: rows logged, button/level/who correct, timing errors |
| `results_test_extra.json` | `python3 src/test_extra.py` | Same for the low-SNR and ASK scenarios, plus a decode speed measurement |

CSV columns are documented in the top-level README.
