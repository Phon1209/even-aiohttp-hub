#!/usr/bin/env sh
# Fedora / Arch launcher: finds Python and runs run.py (all the logic is in run.py).
# Usage: ./run.sh [--sim] [--preflight] [--simulator] [--tailscale] [--no-glasses] ...   (./run.sh --help)
here=$(cd "$(dirname "$0")" && pwd)
for py in python3 python; do
  if command -v "$py" >/dev/null 2>&1; then
    exec "$py" "$here/run.py" "$@"
  fi
done
echo "Python 3.10+ not found. Run ./setup.sh (or: Fedora sudo dnf install python3, Arch sudo pacman -S python)." >&2
exit 1
