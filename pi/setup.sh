#!/bin/bash
# One command setup for the e-collar logger on a fresh Raspberry Pi OS (Trixie, Lite or Desktop).
#
#   bash setup.sh            install everything (safe to run again any time)
#   bash setup.sh --dry-run  show what it would do, change nothing
#
# Run it as your normal user (not root). It uses sudo where needed.
set -euo pipefail

DRY=0; [ "${1:-}" = "--dry-run" ] && DRY=1
TEST="${ECL_TEST_MODE:-0}"          # tests only: write files to temp dirs, skip apt/systemd/udev
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR="$HERE/../src"
FILES="$HERE/files"

TARGET_USER="${SUDO_USER:-$(id -un)}"
if [ "$TARGET_USER" = "root" ]; then echo "Run this as your normal user (the one you log in with), not root."; exit 1; fi
TARGET_HOME="${ECL_HOME_OVERRIDE:-$(getent passwd "$TARGET_USER" | cut -d: -f6)}"
ECL_DIR="$TARGET_HOME/ecl"
BIN_DIR="${ECL_BIN_DIR:-/usr/local/bin}"
ETC_DIR="${ECL_ETC_DIR:-/etc}"
SYSD_DIR="${ECL_SYSTEMD_DIR:-/etc/systemd/system}"
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"
[ "$TEST" = "1" ] && SUDO=""

say()  { printf '\n== %s\n' "$*"; }
run()  { if [ "$DRY" = 1 ]; then echo "[dry-run] $*"; else "$@"; fi; }
sys()  { if [ "$DRY" = 1 ]; then echo "[dry-run] (system) $*"; elif [ "$TEST" = 1 ]; then echo "[test-mode, skipped] $*"; else $SUDO "$@"; fi; }
# write a file only if its content changed (keeps reruns quiet)
put()  { # put <mode> <dest> ; content on stdin
  local mode="$1" dest="$2" tmp; tmp="$(mktemp)"; cat > "$tmp"
  if [ "$DRY" = 1 ]; then echo "[dry-run] write $dest"; rm -f "$tmp"; return; fi
  if [ -f "$dest" ] && cmp -s "$tmp" "$dest"; then rm -f "$tmp"; return; fi
  $SUDO mkdir -p "$(dirname "$dest")"; $SUDO install -m "$mode" "$tmp" "$dest"; rm -f "$tmp"; echo "wrote $dest"
}

# ---------- 1. what Pi is this ----------
MODEL="${ECL_MODEL_OVERRIDE:-unknown}"
if [ -z "${ECL_MODEL_OVERRIDE:-}" ] && [ -r /proc/device-tree/model ]; then MODEL="$(tr -d '\0' < /proc/device-tree/model)"; fi
ARCH="$(uname -m)"
SLOW=0
case "$MODEL" in *"Zero 2"*) ;; *Zero*|*"Model A Plus"*|*"Pi Model B"*|*"Pi 1 "*) SLOW=1 ;; esac  # Pi 3 reports "Pi 3 Model B Rev 1.2": must not match
[ "$ARCH" = "armv6l" ] && SLOW=1
say "Detected: $MODEL ($ARCH)"
if [ "$SLOW" = 1 ]; then
  echo "Single slow core. The logger already uses the radio's lowest practical rate (250 kS/s) and a light filter; the self test below measures the real load."
fi
if [ "$ARCH" != "x86_64" ] && [ ! -f /etc/os-release ]; then echo "Not a Linux system?"; exit 1; fi

# ---------- 2. packages ----------
say "Installing packages (radio libraries, numpy, python venv)"
PKGS=(rtl-sdr librtlsdr-dev python3-venv python3-pip python3-numpy usbutils curl ca-certificates unzip rclone)
MISSING=(); MAIN=()
for p in "${PKGS[@]}"; do dpkg -s "$p" >/dev/null 2>&1 || MISSING+=("$p"); done
if [ "${#MISSING[@]}" -gt 0 ]; then
  sys apt-get update -y
  # rclone from apt is optional: we fall back to the official binary below
  for p in "${MISSING[@]}"; do
    [ "$p" = rclone ] && continue
    MAIN+=("$p")
  done
  [ -n "${MAIN[*]:-}" ] && sys env DEBIAN_FRONTEND=noninteractive apt-get install -y "${MAIN[@]}"
  if printf '%s\n' "${MISSING[@]}" | grep -qx rclone; then sys env DEBIAN_FRONTEND=noninteractive apt-get install -y rclone || true; fi
else
  echo "all packages already installed"
fi

# rclone must actually run on this CPU (some Pi Zero builds do not). Fallback: official binary.
if [ "$DRY" != 1 ] && [ "$TEST" != 1 ]; then
  if ! rclone version >/dev/null 2>&1; then
    say "apt rclone does not run here, fetching the official build"
    case "$ARCH" in aarch64) RZ=linux-arm64 ;; armv7l) RZ=linux-arm-v7 ;; armv6l) RZ=linux-arm ;; *) RZ=linux-amd64 ;; esac
    T="$(mktemp -d)"
    curl -fsSL "https://downloads.rclone.org/rclone-current-$RZ.zip" -o "$T/r.zip"
    unzip -q "$T/r.zip" -d "$T"
    $SUDO install -m 755 "$T"/rclone-*/rclone /usr/local/bin/rclone
    rm -rf "$T"
  fi
  rclone version | head -1
fi

# ---------- 3. keep the radio for us, not for the TV driver ----------
say "Radio driver settings"
put 644 "$ETC_DIR/modprobe.d/blacklist-ecl-rtl.conf" <<'EOT'
# The Linux TV driver grabs RTL-SDR sticks and blocks our software. Keep it away.
blacklist dvb_usb_rtl28xxu
blacklist rtl2832
blacklist rtl2830
blacklist rtl2832_sdr
EOT
put 644 "$ETC_DIR/udev/rules.d/20-ecl-rtlsdr.rules" <<'EOT'
# Let any user open RTL-SDR sticks (Nooelec NESDR, RTL-SDR Blog)
SUBSYSTEM=="usb", ATTRS{idVendor}=="0bda", ATTRS{idProduct}=="2838", MODE="0666", GROUP="plugdev"
SUBSYSTEM=="usb", ATTRS{idVendor}=="0bda", ATTRS{idProduct}=="2832", MODE="0666", GROUP="plugdev"
EOT
sys udevadm control --reload-rules || true
sys udevadm trigger --subsystem-match=usb || true
for m in dvb_usb_rtl28xxu rtl2832_sdr rtl2832; do sys modprobe -r "$m" 2>/dev/null || true; done

# ---------- 4. our files ----------
say "Installing the logger into $ECL_DIR"
run mkdir -p "$ECL_DIR/src" "$ECL_DIR/logs" "$ECL_DIR/captures"
if [ "$DRY" != 1 ]; then
  for f in "$SRC_DIR"/*.py "$SRC_DIR"/*.html; do
    case "$(basename "$f")" in test_*.py|urh_export.py) continue ;; esac
    install -m 644 "$f" "$ECL_DIR/src/$(basename "$f")"
  done
  if [ ! -f "$ECL_DIR/ecl.conf" ]; then
    cat > "$ECL_DIR/ecl.conf" <<EOT
# Settings. Change only if told to.
ECL_GAIN=20
ECL_PPM=0
EOT
  fi
else
  echo "[dry-run] copy $SRC_DIR/*.py to $ECL_DIR/src"
fi

if [ "$TEST" != 1 ]; then
  if [ "$DRY" != 1 ] && [ ! -x "$ECL_DIR/venv/bin/python" ]; then
    python3 -m venv --system-site-packages "$ECL_DIR/venv"   # keeps apt numpy, avoids pip build on the Zero
  elif [ "$DRY" = 1 ]; then echo "[dry-run] python3 -m venv --system-site-packages $ECL_DIR/venv"; fi
  if [ "$DRY" != 1 ]; then
    "$ECL_DIR/venv/bin/pip" install --quiet --disable-pip-version-check "pyrtlsdr>=0.3.0" \
      || "$ECL_DIR/venv/bin/pip" install --quiet --disable-pip-version-check "pyrtlsdr==0.2.93"
    "$ECL_DIR/venv/bin/python" -c "import numpy, rtlsdr" \
      || "$ECL_DIR/venv/bin/pip" install --quiet --disable-pip-version-check "pyrtlsdr==0.2.93"
    "$ECL_DIR/venv/bin/python" -c "import numpy, rtlsdr; print('python libraries OK, numpy', numpy.__version__)"
  else echo "[dry-run] pip install pyrtlsdr"; fi
fi

put 755 "$BIN_DIR/ecl"            < "$FILES/ecl"
put 755 "$BIN_DIR/ecl-upload"     < "$FILES/ecl-upload"
put 755 "$BIN_DIR/ecl-auth"       < "$FILES/ecl-auth"
put 755 "$BIN_DIR/ecl-led-perms"  < "$FILES/ecl-led-perms"

# ---------- 5. start at boot, restart on failure ----------
say "Systemd service (starts at boot) and upload timer (every 5 minutes)"
sed -e "s|@USER@|$TARGET_USER|g" -e "s|@HOME@|$TARGET_HOME|g" "$FILES/ecl.service.in"        | put 644 "$SYSD_DIR/ecl.service"
sed -e "s|@USER@|$TARGET_USER|g" -e "s|@HOME@|$TARGET_HOME|g" "$FILES/ecl-upload.service.in" | put 644 "$SYSD_DIR/ecl-upload.service"
sed -e "s|@USER@|$TARGET_USER|g" -e "s|@HOME@|$TARGET_HOME|g" "$FILES/ecl-dashboard.service.in" | put 644 "$SYSD_DIR/ecl-dashboard.service"
put 644 "$SYSD_DIR/ecl-upload.timer" < "$FILES/ecl-upload.timer"
if [ "$SLOW" = 1 ]; then  # Zero: keep the logger from starving SSH
  put 644 "$SYSD_DIR/ecl.service.d/zero.conf" <<'EOT'
[Service]
Nice=0
EOT
else
  if [ "$DRY" != 1 ] && [ -f "$SYSD_DIR/ecl.service.d/zero.conf" ]; then $SUDO rm -f "$SYSD_DIR/ecl.service.d/zero.conf"; fi
fi
sys systemctl daemon-reload
sys systemctl enable ecl.service ecl-dashboard.service ecl-upload.timer
sys systemctl restart ecl-dashboard.service
sys systemctl restart ecl.service
sys systemctl start ecl-upload.timer

# ---------- 6. self test and next steps ----------
if [ "$DRY" != 1 ] && [ "$TEST" != 1 ]; then
  say "Self test (no radio needed)"
  "$BIN_DIR/ecl" test || echo "Self test failed: send me the text above."
  say "Radio check"
  if lsusb 2>/dev/null | grep -qi "0bda:28"; then echo "Radio found."; else echo "Radio NOT plugged in yet. Plug it in, then run: ecl status"; fi
  cat <<'EOT'

Installed. The logger now starts by itself every time the Pi powers on.
Two one-time steps left:
  ecl auth        connect Google Drive
  ecl calibrate   teach it your remote (collar OFF)
EOT
  echo "Live dashboard (any browser on the same Wi-Fi): http://$(hostname).local:8080"
else
  say "Done ($([ "$DRY" = 1 ] && echo dry-run || echo test mode))"
fi
