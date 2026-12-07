# Hardware

Prices are only what was recorded in the project notes. Where no price was recorded, this says
**price not recorded**. Nothing here is estimated. All times are Pacific time.

## What the project uses

| Part | Detail | Price | Source |
|---|---|---|---|
| RTL-SDR radio | Nooelec NESDR SMArt v5 bundle (R820T2 tuner), Amazon item B01GDN1T4S. Box included antennas (magnetic base with cable, two short spring whips, one telescopic) and a USB 2.0 extension cable. | **$59.95** | Stock check Dec 5, 2026 about 7:10 PM; bought Dec 5 7:52 PM; arrived Dec 6 2:35 PM ([BUILD-LOG](BUILD-LOG.md)). This was the only purchase. |
| Computer | Raspberry Pi 3 Model B V1.2 (from around 2017 to 2018), already owned | price not recorded | [BUILD-LOG, Dec 7 6:54 AM](BUILD-LOG.md) |
| Storage | 16 GB microSD card, already owned | price not recorded | [BUILD-LOG](BUILD-LOG.md) |
| Power | 16000 mAh power bank, rated 5 V / 2.1 A, already owned | price not recorded | [BUILD-LOG, Dec 7 7:58 AM](BUILD-LOG.md) |
| Remote being logged | SportDOG Sit Means Sit remote, model SDT00-13866 (27.145 MHz), already owned | price not recorded | [BUILD-LOG, Dec 5 5:49 PM](BUILD-LOG.md) (model numbers from the label photos described there; the photos are not in this repo) |
| Collar | SportDOG Sit Means Sit collar, model SDT00-13867, already owned. The logger never talks to it. | price not recorded | [BUILD-LOG, Dec 5 5:49 PM](BUILD-LOG.md) (model numbers from the label photos described there; the photos are not in this repo) |

The radio only receives. Nothing in this project transmits.

## Antenna notes

At 27 MHz a full-size antenna is about 9 ft (2.7 m). The telescopic whip, fully extended on the magnetic base, was advised
because longer is better at this frequency. That reasoning and the real range are **unverified**.

## Other radios checked on Dec 5, 2026 (not bought)

Prices and stock as seen in a live page check on Dec 5, 2026 about 7:10 PM PT. Stock and prices change.

| Part | Price | Stock seen |
|---|---|---|
| RTL-SDR Blog V3 (R820T2) with dipole antenna kit, rtl-sdr.com | $44.95 | "100 in stock", ships from China (1 to 3 weeks) |
| RTL-SDR Blog V3 dongle only, rtl-sdr.com | $34.95 | "178 in stock" |
| RTL-SDR Blog V4L kit, rtl-sdr.com | $47.95 | "200 in stock"; new R828S tuner, driver support not confirmed |
| RTL-SDR Blog V4 kit, rtl-sdr.com | $54.95 | out of stock |
| RTL-SDR Blog V4 dongle (USB-A $44.95, USB-C $39.95), rtl-sdr.com | as listed | out of stock |
| Amazon RTL-SDR Blog V4 kit, V4 dongle, V4 USB-C, V3 kit | price not recorded | "Currently unavailable" |
| HackRF | about $400 | stock not recorded; can tune 27 MHz but can also transmit, which this project does not need |
| LittleSpec Bluetooth radio | about £269 | preorder, shipping around January; cannot decode button presses |

Cannot tune 27 MHz, so not options: Flipper Zero, YARD Stick One, an iPhone, and VHF/UHF handhelds such as the Baofeng UV-5R
(tunes from about 136 MHz).
