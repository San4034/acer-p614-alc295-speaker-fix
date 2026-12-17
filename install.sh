#!/bin/bash
# Installer for the Acer TravelMate P614-51-G2 (Realtek ALC295, SSID 1025:141D) speaker fix.
#
#   sudo ./install.sh              install and apply immediately
#   sudo ./install.sh --uninstall  remove (then fully power off to reset the codec)
set -e

LIB=/usr/local/lib/alc295-speaker-fix
UNIT=/etc/systemd/system/alc295-speaker-fix.service
HOOK=/usr/lib/systemd/system-sleep/alc295-speaker-fix
SRC="$(cd "$(dirname "$0")" && pwd)"

[ "$EUID" -eq 0 ] || { echo "Please run as root: sudo $0 $*"; exit 1; }
command -v systemctl >/dev/null || { echo "systemd is required (see README for other init systems)."; exit 1; }

if [ "$1" = "--uninstall" ]; then
  systemctl disable alc295-speaker-fix.service 2>/dev/null || true
  rm -rf "$LIB" "$UNIT" "$HOOK"
  systemctl daemon-reload
  echo "Removed. Fully power off the laptop (not just reboot) to return the codec to its default state."
  exit 0
fi

command -v python3 >/dev/null || { echo "python3 is required."; exit 1; }

found=0
for d in /sys/class/sound/hwC*D*; do
  [ "$(cat "$d/vendor_id" 2>/dev/null)" = "0x10ec0295" ] && \
  [ "$(cat "$d/subsystem_id" 2>/dev/null)" = "0x1025141d" ] && found=1
done
if [ "$found" -ne 1 ]; then
  echo "Warning: no Realtek ALC295 codec with subsystem ID 1025:141D found on this machine."
  echo "The fix will be installed, but it does nothing on other hardware."
fi

install -d -m 755 "$LIB"
install -m 644 "$SRC/alc295-speaker-fix.py" "$LIB/"
install -m 644 "$SRC/alc295-1025141d.verbs" "$LIB/"
install -m 644 "$SRC/alc295-speaker-fix.service" "$UNIT"
install -d -m 755 "$(dirname "$HOOK")"
install -m 755 "$SRC/alc295-speaker-fix.sleep" "$HOOK"

systemctl daemon-reload
systemctl enable alc295-speaker-fix.service
systemctl start alc295-speaker-fix.service
journalctl -b -u alc295-speaker-fix.service --no-pager | tail -n 3
