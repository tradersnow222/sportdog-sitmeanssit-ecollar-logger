# Build log

A dated, factual record of how this project got built. All times are Pacific time (PT). If something was not recorded, this
log says "not recorded". Anything not proven on a real remote is marked **UNVERIFIED**.

**Current status (as of Dec 7, 2026 about 8:20 AM PT): no real remote press has been captured. Calibration on the real remote
has not passed.** The decoder passes tests on synthetic (fake) signals only. See [VERIFY.md](VERIFY.md).

The code was written by an AI assistant (Grok Bot) working with Matt. Matt did the physical steps by hand.

## Friday, Dec 5, 2026

- **5:49 PM.** Matt starts the project. Goal: log every press of his SportDOG Sit Means Sit remote (which button, which dial
  level 1 to 7 or vibrate, and when) so two people who train the same dog can compare how they use it. He sends photos of the
  labels: remote model **SDT00-13866**, collar model **SDT00-13867**.
- **5:56 PM. Research result.** A Canadian radio filing for the remote lists **27.145 MHz** with simple digital data
  ([fccid.io/2721A-3002547](https://fccid.io/2721A-3002547)). The matching US FCC filing was not found. The remote is essentially
  SportDOG's SportHunter 825 / SD-825SMS set. An iPhone cannot tune this frequency. Flipper Zero and YARD Stick One cannot reach
  27 MHz. A HackRF can but costs about $400 and can transmit. A USB RTL-SDR radio plus a computer can receive it.
  Confidence recorded then: high on the model, frequency and iPhone answer; **low on the exact signal format, because no
  decoder for this remote has been published**.
- **~7:02 to 7:29 PM. Software written.** The receive-only logger (Python) is written and tested on synthetic radio signals:
  capture, decode, a guided calibration that learns which frames mean which button and level, a continuous logger that writes a
  CSV, and tests. See [src/](../src/).
- **~7:10 PM. Stock check.** Live pages checked; the Nooelec NESDR SMArt v5 bundle ($59.95) is the in-stock pick. All details in
  [HARDWARE.md](HARDWARE.md). Nothing was bought by the assistant.
- **7:37 to 7:48 PM. Field use and KISS.** Matt asks how to run it away from a computer. Decision: a pocket Raspberry Pi
  with the radio and a power bank, logging to its SD card on power-up and uploading to cloud storage when on Wi-Fi. Matt asks for
  KISS, so an earlier manual iPhone Shortcut for tagging who is training was dropped.
- **7:52 PM.** Matt buys the radio ($59.95, Amazon).
- **7:53 to 7:59 PM. Dead ends checked.** iPhone has no way to use USB radios like this; no Bluetooth product found that both
  hears 27 MHz and decodes presses (one preorder-only device, about £269); a Baofeng UV-5R (already owned) only tunes from about
  136 MHz.
- **8:16 PM.** Pi setup scripts ready. Statement recorded then: "It passed every test I could run without the real hardware.
  Calibration is the real test."

### Synthetic test results from Dec 5

Run on fake signals (see [data/synthetic/](../data/synthetic/)). These were re-run when this repo was assembled; see the PR.

| Scenario | Presses | Result |
|---|---|---|
| Two remotes, different IDs | 40/40 | PASS |
| Shared ID, carriers far apart | 40/40 | PASS |
| Shared ID, carriers too close (correctly reports "who" as unknown) | 40/40 | PASS |
| Slow 250 baud one-sided FSK, gapped repeats | 40/40 | PASS |
| SNR 12 dB | 30/30 | PASS |
| SNR 8 dB | 30/30 | PASS |
| ASK 500 baud | 30/30 | PASS |

Also reported on Dec 5, with no test for them in this repository: a pure-noise file logged zero presses, and a run with no
mapping loaded logged 40 rows as `unmapped`. Treat those two as **unreproduced here** until a test is added.

## Saturday, Dec 6, 2026

- **2:35 PM.** The radio arrives (Nooelec NESDR SMArt, R820T2, with antennas and a USB 2.0 extension cable).

## Monday, Dec 7, 2026

- **6:54 AM.** Matt photographs the Pi. It is a **Raspberry Pi 3 Model B V1.2**: full-size USB ports, 2.4 GHz Wi-Fi only, micro-USB
  power (2.5 A or more advised).
- **6:59 AM.** The microSD card is stuck in the case slot and Matt tries needle-nose pliers. Advice: stop, take the board out of
  the case, pull the card straight out by hand (the Pi 3 slot has no spring). It comes out by hand. 16 GB card.
- **7:10 to 7:32 AM. Card written.** Matt asks the assistant to set up the card. It downloads Raspberry Pi OS Lite 32-bit (Trixie,
  2026-12-05 image) and verifies the sha256 against the official download. The built-in SD reader is labeled "internal" by macOS,
  so the assistant paused for confirmation before writing. Matt approves erasing the old card (a 2018 Raspbian install). First
  raw-disk write via an admin dialog failed with "Operation not permitted"; it was redone from Terminal with sudo and took about
  8.6 minutes. Headless setup uses cloud-init (this OS release has no `firstrun.sh`): hostname, user, SSH key only (no password
  login), time zone, Wi-Fi.
- **7:39 AM. Scope check.** The remote probably does not transmit the collar's Low/Medium/High mode (that setting is believed to
  live only on the collar). **UNVERIFIED.** Plan: record the mode manually and test at calibration by pressing the same button in
  Low and High.
- **7:49 AM.** The radio box did include an antenna kit. The telescopic whip, fully extended, on the magnetic base, is advised
  (longer is better at 27 MHz; **UNVERIFIED**).
- **~7:58 AM.** Card in the Pi, radio and antenna connected, Pi powered from a 16000 mAh power bank, rated 5 V / 2.1 A.
- **8:01 AM. Verified:** the Pi joined Wi-Fi on first boot (about 3 minutes after power), SSH key login works, cloud-init
  finished, and the radio is detected (USB ID 0bda:2838, Realtek RTL2838). **Problem:** `vcgencmd get_throttled` = `0x50005`
  (under-voltage now, CPU throttled). Install paused.
- **8:10 AM. Verified fix:** moving the cable to the power bank's other USB port. After reboot the flag went from `0x50005` to
  `0x50000` (no current under-voltage; the flags only record that it happened during boot).
- **8:13 to 8:17 AM. Installer run on the Pi.** `pi/setup.sh` finished with no package errors on Trixie (apt rclone 1.60.1,
  venv with system numpy 2.2.4, pyrtlsdr from pip). `ecl.service` enabled and active; `ecl-upload.timer` enabled; the logger opened
  the radio (R820T found, 250 kS/s, listening on 27.145 MHz).
- **8:15 to 8:17 AM. Verified on the Pi:** `ecl test` (the [self-test](VERIFY.md)) **PASS**, 8 of 8 fake presses decoded, 21.4% of one
  Pi 3 core.
- **8:15 to 8:17 AM. Power again:** during install load the Pi flickered between under-voltage (`0x50005`) and `0x50000`, most
  samples under-voltage, core voltage 1.20 V at the low state, still marginal on the other port. A 5 V 2.5 A+ wall charger or a
  short thick cable is suggested. **Not yet re-tested with another supply.**
- **8:17 AM. Bug fixed in `setup.sh`:** the Pi model match `*Model B Rev*` wrongly treated a Pi 3 Model B Rev 1.2 as a slow Pi and
  wrote a harmless extra systemd setting. Patched in source; **not yet applied on the Pi** (the leftover file is harmless).
- **8:17 AM. UNVERIFIED:** the logger printed `[R82XX] PLL not locked!` when tuning 27.0825 MHz (the tuner's low edge). Needs a check
  that the tuner really sits at 27 MHz (for example a `rtl_power` noise sweep) before trusting any calibration. **Not checked.**
- **8:17 AM.** Cloud storage sign-in (`ecl auth`) started and is waiting on the owner to approve. **UNVERIFIED** whether uploads work.
- **8:18 AM.** A live dashboard is designed but **not started**.
- **8:19 AM.** Decision to make this a public, verifiable open-source repository (MIT license). Rule: every claim links to a test
  or a log line, and anything unproven stays labeled unverified. The public repo is
  [tradersnow222/sportdog-sms-ecollar](https://github.com/tradersnow222/sportdog-sms-ecollar) (renamed later that morning).

- **8:20 AM.** Cloud storage sign-in finished. A first test upload failed with a Google rate limit (shared default rclone client).
  A retry at 8:22 AM printed `uploaded OK`, and the CSV was present in the Pi log folder. **Not yet checked in the Drive web UI.**
  The shared client can hit that quota again; a lasting fix is an owner-owned OAuth client. **UNVERIFIED** in the web UI.

- **8:20 to 8:23 AM.** The Pi was moved to MacBook USB power. Re-sample at 8:22 AM: under-voltage (`0x50005`) in 4 of 6 samples,
  then `0x50000` for the last 2. Still marginal. Wall charger not yet tried.

- **8:15 to 8:23 AM. Tuner check (still not a real-press proof).** The `[R82XX] PLL not locked!` message prints when the device
  opens (default tune), not specifically when tuning 27.0825 MHz. A check at a 28.7375 MHz center showed the dongle's 28.8 MHz
  crystal spur at 28.8000 MHz. At a 27.0825 MHz center a steady carrier showed at 26.9984 MHz (near the 26.995 MHz RC-channel
  region; that identification is **unverified**). **Not directly proven at 27.145 MHz until a remote press is seen.**

- **8:23 AM. FINDING: default gain of 20 dB sits on the 8-bit ADC noise floor** (rms 0.0055, same as gain 0 dB), so a weak remote
  signal could be missed. A sweep at 27.0825 MHz: gain 28 rms 0.008, 33.8 rms 0.014, 38.6 rms 0.021, 43.4 rms 0.030, 49.6 rms 0.060,
  auto rms 0.25; no clipping at any fixed gain. The working source and the Pi were changed to a default of 38.6 dB. **This public
  repo still ships 20 dB as the documented default until that change is reviewed on its own.** Best gain for the real remote is
  still **UNVERIFIED** (needs press tests).

- **8:25 to 8:32 AM. Live dashboard built** (`src/ecl_pub.py`, `src/dashboard.py`, `src/dashboard.html`). The logger and the
  calibrate tool publish level, press, status and calibration-prompt events over a local Unix datagram socket; the dashboard
  never touches the radio. It serves a single-page UI on port 8080 (SSE on `/events`, plus `/api/state` and `/healthz`), preloads
  CSV history, and polls power and upload status. Tests with a fake radio: `src/test_dash.py` **ALL PASS** (page loads, SSE hello,
  synthetic press and level reach the stream, logger presses published, calibrate publishes 24 prompts and 24 presses that are
  not counted in the counters). A headless screenshot of the page with synthetic data was recorded as looking right. Real radio
  and a real press on the page were **not yet verified** at this point.

- **8:27 to 8:35 AM. Power, still on MacBook USB.** A thicker cable, then a third cable, were tried. Samples after reboot: 3 of 12
  under-voltage on the second cable, 6 of 12 on the third. Still not clean. A wall charger was not tried.

- **8:34 AM. FINDING: spurious "unknown" rows at gain 38.6** while the Pi was on MacBook USB (five rows in about 8 s, durations
  11–222 ms, symbol rates 7.5–10 kBd, which is not plausible on an 8 kHz channel). Likely impulse noise (USB or a switching
  supply; the Pi was also under-voltage, cause **unverified**). The logger now ignores bursts shorter than 15 ms or faster than
  5000 Bd (`ECL_MIN_PRESS_MS`, `ECL_MAX_BAUD`) and counts them as noise ignored on the dashboard. The five junk rows were moved
  out of the CSV (into a captures text file on the Pi, not a `.csv`, so they are not uploaded).

- **8:36 AM.** Dashboard deployed to the Pi (`ecl-dashboard.service` active and enabled). From the owner's computer: HTTP 200 on
  port 8080, page title "E-collar press logger"; the event stream received hello, level, status, sys and a self-test press
  (calibration-flagged, so not counted). **UNVERIFIED** on a real remote press.

- **8:38 to 8:41 AM.** The Pi was moved back to the other port of the 16000 mAh power bank (rated 5 V / 2.1 A). 4 of 12 samples
  were under-voltage. Every supply tried so far (both bank ports, Mac USB) still dips. A better supply was requested; no purchase
  is recorded. Wall charger still untested.

- **8:44 to 8:47 AM.** A first redeploy used a stale copy and was caught by checking the Pi's `dashboard.html`; a second copy was
  verified to include the noise filter. Dashboard again HTTP 200, event stream verified. Power on Mac USB at 8:41–8:42 AM: `0x50000`
  in 6 of 8 samples, `0x50005` in 2 (better than the power bank, still dips). After the filter, 40+ s of listening logged 0 presses
  and 0 noise bursts (**UNVERIFIED** over longer periods or under SSH/CPU load). **No real remote press has been captured.**

- **8:46 AM.** The public repo was renamed to `tradersnow222/sportdog-sms-ecollar`. The first-import pull request was squash-merged
  later that morning with the owner's OK.

## Not done yet

- Calibration on the real remote (the real test).
- A real captured press, and the CSV row (and dashboard event) that comes from it.
- Confirming the tuner actually hears 27.145 MHz (the later check is suggestive, not a press).
- Re-testing power with a wall charger or a better supply. Every supply tried so far still dips.
- Confirming the cloud upload in the Drive web UI (a Pi-side `uploaded OK` is recorded; the web UI was not checked).
- LED behavior on this Pi, field use, and range.
- Whether 38.6 dB is the right default gain for the real remote (**UNVERIFIED**).
- Whether one or two physical remotes will be used is **not recorded**.
