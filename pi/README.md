# Raspberry Pi setup

Files that turn a Raspberry Pi into a pocket logger: a systemd service that starts the logger on
power-up, an upload timer, and the `ecl` command.

* `setup.sh` one-command installer (`bash setup.sh --dry-run` shows what it would do)
* `files/ecl` the `ecl` command (`ecl status`, `ecl test`, `ecl calibrate`, `ecl check`, `ecl auth`, `ecl upload`)
* `files/ecl.service.in`, `files/ecl-upload.service.in`, `files/ecl-upload.timer` systemd units
* `files/ecl-auth`, `files/ecl-upload` Google Drive connect and upload helpers (rclone, `drive.file` scope)
* `files/ecl-led-perms` lets the service drive the green LED
* [SETUP.md](SETUP.md) step-by-step guide

**Verification status:** the installer ran once on a real Pi 3 Model B (Raspberry Pi OS Lite 32-bit, Trixie) and the
service started and opened the radio ([BUILD-LOG, Dec 7 8:15 AM](../docs/BUILD-LOG.md)). Everything about real remote
presses, the LED on real hardware, Drive upload, and field use is **unverified**.
