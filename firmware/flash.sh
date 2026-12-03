#!/usr/bin/env sh
# Fedora / Arch: flash a device.   ./flash.sh clicker | receiver | remote   [--port /dev/ttyACM0] [--monitor] [--list]
here=$(cd "$(dirname "$0")" && pwd)
for py in python3 python; do
  if command -v "$py" >/dev/null 2>&1; then
    exec "$py" "$here/flash.py" "$@"
  fi
done
echo "Python 3 not found (Fedora: sudo dnf install python3, Arch: sudo pacman -S python)." >&2
exit 1
