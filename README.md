# sportdog-sms-ecollar

Log SportDOG Sit Means Sit e-collar remote presses with a Raspberry Pi and an RTL-SDR.

> **Work in progress. Unverified until calibration on the real remote passes.**
> No real remote press has been captured yet. Calibration on the real remote has not passed.
> Everything marked "verified" below is verified on **synthetic (fake) radio signals only**.
> Nothing here has been proven on a real SportDOG remote.

The idea: a pocket Raspberry Pi with a USB radio listens on 27.145 MHz and writes one CSV row for every remote press: time,
which button (smooth, bumpy, side), which dial level (1 to 7 or vibrate), how long it was held, and, where possible, which
remote it was. It is receive-only: it never transmits, never talks to the collar, and needs no change to the remote.

License: [MIT](LICENSE). Build-in-public log: [docs/BUILD-LOG.md](docs/BUILD-LOG.md).

## What is proven and what is not

| Claim | Status | Evidence |
|---|---|---|
| The remote is model SDT00-13866 and transmits on 27.145 MHz | **Partly verified.** Model is from a photographed label. The frequency comes from a Canadian radio filing ([fccid.io/2721A-3002547](https://fccid.io/2721A-3002547)); the US filing was not found. Not yet confirmed with the real radio. | [BUILD-LOG, Dec 5 5:49 PM and 5:56 PM](docs/BUILD-LOG.md) |
| The real remote's signal format (bits for button and level) | **Unverified.** No published decoder exists. Calibration on the real remote is the test, and it has not passed. | [BUILD-LOG, Dec 5 5:56 PM](docs/BUILD-LOG.md), [VERIFY step 6](docs/VERIFY.md#6-calibration-on-the-real-remote-not-yet-passed) |
| Decoder finds presses and maps button and level on **synthetic** signals (7 scenarios, 30 or 40 presses each, all correct) | **Verified on synthetic data only** | [test_chain.py L82-L85](src/test_chain.py#L82-L85), [test_extra.py L13-L18](src/test_extra.py#L13-L18), [saved scores](data/synthetic/) |
| Tells two remotes apart by ID, and by carrier offset when IDs match (synthetic) | **Verified on synthetic data only.** The carrier-offset trick is experimental. | [test_chain.py L82-L83](src/test_chain.py#L82-L83), [data/synthetic/results_test_chain.json](data/synthetic/results_test_chain.json) |
| Correctly reports "who" as unknown when two remotes share an ID and carriers are too close (synthetic) | **Verified on synthetic data only** | [test_chain.py L84](src/test_chain.py#L84), [L59](src/test_chain.py#L59) |
| Calibration flow: 24 prompts, no keypress between them, self-check recovers every label (synthetic) | **Verified on synthetic data only** | [test_pi.py L135-L137](src/test_pi.py#L135-L137), [calibrate.py L156-L166](src/calibrate.py#L156-L166) |
| Self-test decodes 8 fake presses with low CPU use | **Verified**, on synthetic input. 21.4% of one Pi 3 core was measured on a real Pi 3. | [selftest.py](src/selftest.py#L31-L43), [BUILD-LOG, Dec 7 8:15 AM](docs/BUILD-LOG.md) |
| Logger service starts at boot, writes the CSV, fixes timestamps after the clock syncs, flashes the LED (fake radio) | **Verified with a fake radio.** Real LED on real hardware: **unverified**. | [test_pi.py L43-L71](src/test_pi.py#L43-L71) |
| Installer works on a Raspberry Pi 3 Model B with Raspberry Pi OS Lite Trixie | **Verified once** | [BUILD-LOG, Dec 7 8:13 AM](docs/BUILD-LOG.md) |
| Upload of the CSV to cloud storage (rclone) | Script tested against a local fake remote ([test_pi.py L158-L169](src/test_pi.py#L158-L169)). A Pi-side retry printed `uploaded OK` at 8:22 AM. **Not checked in the Drive web UI.** | [BUILD-LOG, Dec 7 8:20 AM](docs/BUILD-LOG.md) |
| Live dashboard page, event stream, and logger/calibrate publishing (synthetic) | **Verified on synthetic data only** | [test_dash.py L69-L122](src/test_dash.py#L69-L122) |
| Dashboard reachable on the real Pi | **Partly verified.** HTTP 200 and the event stream were seen from the owner's computer, including a self-test (calibration-flagged) press. **No real remote press has been shown on the page.** | [BUILD-LOG, Dec 7 8:36 AM and 8:44 AM](docs/BUILD-LOG.md) |
| The tuner locks and hears 27.145 MHz | **Unverified.** A later check showed a 28.8 MHz crystal spur at the expected place and a carrier near 26.995 MHz; that is not a press at 27.145 MHz. | [BUILD-LOG, Dec 7 8:17 AM and 8:15–8:23 AM](docs/BUILD-LOG.md) |
| Default radio gain | Working source on the Pi was raised to 38.6 dB after a sweep showed 20 dB sitting on the ADC noise floor. **This repo still defaults to 20.** Best gain for the real remote is **unverified**. | [BUILD-LOG, Dec 7 8:23 AM](docs/BUILD-LOG.md) |
| Antenna range, field use, power-bank runtime | **Unverified.** Every supply tried so far (power bank ports and Mac USB) still dips under-voltage. A wall charger has not been tried. | [BUILD-LOG, Dec 7 8:10 AM, 8:20 AM, 8:38 AM](docs/BUILD-LOG.md) |
| Whether the remote sends the collar's Low/Medium/High mode | **Unverified** (believed to live on the collar only) | [BUILD-LOG, Dec 7 7:39 AM](docs/BUILD-LOG.md) |
| Receive-only: nothing is transmitted | By design (RTL-SDR dongles cannot transmit). The capture tool states it. | [capture.py L5](src/capture.py#L5) |

Pure-noise (zero false presses) and "unmapped rows" results were reported on Dec 5 but have no test in this repo. Treat them as
**unreproduced** ([BUILD-LOG](docs/BUILD-LOG.md)).

## Verify it yourself

Exact commands, expected output, and the real-remote calibration step are in [docs/VERIFY.md](docs/VERIFY.md).
Short version, no radio needed:

```
pip install -r requirements.txt
cd src
python3 test_chain.py      # synthetic end-to-end, ends with ALL PASS
python3 selftest.py        # ends with PASS
python3 test_dash.py       # dashboard + fake radio, ends with ALL PASS
```

## Hardware

One USB radio ($59.95 as bought) plus a Raspberry Pi, a microSD card and a power bank. Exact parts, prices as recorded, and
what was not recorded: [docs/HARDWARE.md](docs/HARDWARE.md).

## Layout

```
src/         logger, decoder, calibration, dashboard, and the synthetic tests
pi/          Raspberry Pi installer, systemd units, the `ecl` command, SETUP.md
dashboard/   how to run the live UI (the code itself is in src/)
docs/        BUILD-LOG.md, HARDWARE.md, VERIFY.md
data/synthetic/   sample CSVs and scores (synthetic only)
```

Key files: `src/ecl_dsp.py` (radio to bits), `src/ecl_map.py` (bits to button and level), `src/calibrate.py`,
`src/logger.py` (continuous logger), `src/dashboard.py` and `src/dashboard.html` (live UI), `src/ecl_pub.py` (event
publisher), `src/capture.py` and `src/decode.py` (record and decode a file), `src/analyze.py` (summary by person),
`src/urh_export.py` (export a capture for Universal Radio Hacker, the manual fallback), and `src/synth.py` (fake remotes
for the tests).

The dashboard listens on `0.0.0.0` ([dashboard.py L237](src/dashboard.py#L237)) with no login, so anyone on the home
network can open it. There is no host flag or environment variable. To bind it to localhost instead, change that
`"0.0.0.0"` to `"127.0.0.1"`.

## CSV columns

Defined in [logger.py L17](src/logger.py#L17). Sample (synthetic) files are in [data/synthetic/](data/synthetic/).

| column | meaning |
|---|---|
| timestamp_local | press start, Pacific time, ISO format |
| person_guess | remote owner from calibration, or unknown |
| remote_id | bits that differ between calibrated remotes (hex), or `cal:name` if only one remote |
| button | smooth, bumpy, side, unknown, or unmapped (no mapping loaded) |
| level | 1 to 7, or VT (vibrate) |
| mode | remote mode entered at calibration |
| duration_ms | how long the button was held |
| match_score | 1.0 is a perfect match to a calibrated press; below 0.92 is logged as unknown ([ecl_map.py L125](src/ecl_map.py#L125)) |
| who_method | frame, carrier_offset (experimental), or shared_id_not_separable |
| carrier_offset_hz, symbol_rate, signal_db | radio details for troubleshooting |
| clock_synced | yes = clock was right; no = Pi had no internet time yet; corrected = fixed later from seconds-since-boot |
| boot_id, boottime_s | which power-on the row belongs to, and seconds since power-on (used for the fix above) |
| raw_bits | the decoded frame |

## Who pressed?

The radio only says which **remote** sent a press, not which person holds it. With two remotes that have different ID codes,
the logger can tell them apart (synthetic test only for now). With one shared remote, or two remotes on the same ID code, it
cannot tell people apart reliably; note who trained when separately.

## Legal and safety notes (not legal advice)

* Receive only. Do not transmit or replay signals, and do not open or modify the remote.
* 27.145 MHz is a Radio Control Radio Service channel (47 CFR 95.763), not a CB channel. Check the current eCFR for equipment
  rules in Part 95 Subpart C.
* Turn the collar off or take it off the dog during calibration. The remote still transmits with the collar off, which is all
  the logger needs.

## Contributing

Read [AGENTS.md](AGENTS.md) and [.cursor/rules/git-workflow.mdc](.cursor/rules/git-workflow.mdc). Short version: branch and PR,
never push to `main`, never merge your own PR, a PASS from a non-author reviewer plus the owner's OK for that exact PR, squash
merge, no secrets.
