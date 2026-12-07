# Setup (Pi + radio)

Status: **unverified end to end.** Steps 1 to 4 were run once on a Pi 3 Model B (see the
[build log](../docs/BUILD-LOG.md)). Steps 5 and 6 (Drive, calibration on the real remote) have not been completed yet.

You need: a Raspberry Pi with Wi-Fi (a Pi 3 Model B was used), a power supply or power bank that gives at least 2.5 A,
a microSD card (16 GB was used), an RTL-SDR radio that tunes 27.145 MHz (see [HARDWARE.md](../docs/HARDWARE.md)), and a
computer on the same network.

1. **Flash the card.** Use Raspberry Pi Imager: Raspberry Pi OS Lite (32-bit), hostname `ecollar-pi`, your own
   username, your Wi-Fi (2.4 GHz for a Pi 3), your time zone, SSH on.
2. **Plug in.** Card, radio, then power. Wait about 3 minutes for first boot.
3. **Copy the files and log in.** From your computer (replace `YOU`):
   ```
   scp ecollar-logger.zip YOU@ecollar-pi.local:
   ssh -L 53682:localhost:53682 YOU@ecollar-pi.local
   ```
   The zip is this repository's `src/`, `pi/` and `requirements.txt` zipped under a top folder named `ecollar-logger/`
   (or just `git clone` this repo on the Pi and run `bash pi/setup.sh` from the clone).
4. **Install:** `bash ecollar-logger/pi/setup.sh` (5 to 10 minutes).
5. **Connect Google Drive (optional):** `ecl auth`. It prints a link; open it in your computer's browser and allow access.
6. **Teach it your remote:** turn the collar OFF (or take it off the dog), then `ecl calibrate`. Name the remote, then
   follow the 24 prompts (set the dial, hold that button for 1 second). About 5 minutes.

After that the logger starts by itself whenever the Pi has power. The live dashboard is at
`http://ecollar-pi.local:8080` (placeholder hostname; `ecl dash` prints the real one). Check with `ecl status`, and
`ecl check` (hold a remote button for 10 seconds) if something looks wrong.

Green LED (designed, not yet seen on real hardware): blinks about once every 4 seconds while listening, three quick
flashes per press, fast steady blinking when the radio is missing.

Power: a Pi 3 reported under-voltage on a marginal power bank port during bring-up
([BUILD-LOG, Dec 7](../docs/BUILD-LOG.md)). Use a good supply or short thick cable.
