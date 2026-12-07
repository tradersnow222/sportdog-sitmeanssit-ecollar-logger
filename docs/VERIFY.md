# How to verify

Everything below runs **without a radio**. It uses fake (synthetic) radio signals made in
software by `src/synth.py`. Passing these tests proves the decoder works on synthetic signals.
It does **not** prove it works on the real SportDOG remote. That is the calibration step at the bottom, which has not
passed on a real remote yet.

Requirements: Python 3 (run here with 3.13) and `numpy` (`pip install -r requirements.txt`; `pyrtlsdr` is only needed with a real radio).
`rclone` is optional (it enables the upload checks in test 3).

```
git clone https://github.com/tradersnow222/sportdog-sms-ecollar.git
cd sportdog-sms-ecollar/src
```

Tests write large scratch files (about 1 GB) to `../test_output/`, which is git-ignored. Delete that folder when done.

## 1. Synthetic test chain (about 1.5 minutes)

```
python3 test_chain.py
```
Generates fake remote signals, calibrates, runs the logger, and compares to ground truth in four scenarios
([test_chain.py L82-L85](../src/test_chain.py#L82-L85)). Pass condition: last line `ALL PASS`
([test_chain.py L67](../src/test_chain.py#L67) is the per-scenario rule: every press logged, every button, level and "who" correct).

Then, with the output of the step above in place:
```
python3 test_extra.py
```
Weak signal (12 dB and 8 dB SNR) and an ASK signal type
([test_extra.py L13-L18](../src/test_extra.py#L13-L18)), plus a decode-speed check
([test_extra.py L20-L28](../src/test_extra.py#L20-L28)). This script prints scores rather than asserting; read the
`PASS` fields (all `true`) on the decode scenarios.

## 2. Self-test (seconds)

```
python3 selftest.py
```
Decodes 8 fake presses and reports CPU use ([selftest.py](../src/selftest.py#L31-L43)). Pass condition: last line `PASS`.
On a Pi it is also `ecl test`.

## 3. Pi-side tests with a fake radio (about 3 minutes)

```
python3 test_pi.py
# with upload tests:
RCLONE_BIN=/path/to/rclone python3 test_pi.py
```
Service entry point, clock correction, LED, 24-prompt calibration flow, and (with rclone) the upload script against a
local fake "Drive" ([test_pi.py](../src/test_pi.py#L43-L169)). Pass condition: last line `ALL PASS`. Without rclone it prints
`SKIP upload tests`.

## 4. Calibration self-check (offline, on synthetic captures)

After `test_chain.py` has run:
```
python3 calibrate.py --remote remote_a --from-dir ../test_output/1_two_remotes_different_ids/calib/remote_a --mapping /tmp/ecl_mapping.json
```
Learns a mapping from 48 labeled synthetic captures and checks that every capture maps back to its own label
([calibrate.py L137-L147](../src/calibrate.py#L137-L147)). Pass condition: `Self-check 48/48 labels recovered.`

## 5. Calibration on the real remote (NOT yet passed)

This is the real test and the one that proves the project. Needs the radio. **Turn the collar off or take it off the dog first.**
```
python3 calibrate.py --remote remote_a --mode-setting 1
```
It asks for 24 presses (3 buttons x dial 1 to 7 and vibrate) and ends with `Self-check 24/24 labels recovered.`
On a Pi: `ecl calibrate`. Status: **not run on a real remote**. Until it passes, every claim about real presses is unverified.

## Results recorded when this repo was assembled

See the PR that added this file for the exact output of each command above, and
[data/synthetic/](../data/synthetic/) for the saved scores.
