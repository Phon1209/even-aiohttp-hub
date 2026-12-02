#!/usr/bin/env bash
# One-time setup on Fedora or Arch: checks system packages, Bluetooth, serial-port access and the
# firewall, then runs `run.py --setup-only` (Python venv + npm packages).
# Usage: ./setup.sh             check and tell me what to do
#        ./setup.sh --install   also install missing system packages with sudo
set -euo pipefail
cd "$(dirname "$0")"

ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
die()  { printf '  \033[31m✗\033[0m %s\n' "$*"; exit 1; }
INSTALL=0; [[ "${1:-}" == "--install" ]] && INSTALL=1

if command -v dnf >/dev/null;    then DISTRO=fedora; SERIAL_GROUP=dialout
elif command -v pacman >/dev/null; then DISTRO=arch;   SERIAL_GROUP=uucp
else die "This script supports Fedora (dnf) and Arch (pacman). Install python3, bluez, nodejs and npm yourself, then run: python3 run.py --setup-only"
fi
echo "== System packages ($DISTRO)"

missing=()
command -v python3 >/dev/null || missing+=(python3)
command -v node >/dev/null    || missing+=(nodejs)
command -v npm >/dev/null     || missing+=(npm)
if [[ $DISTRO == fedora ]]; then
  command -v bluetoothctl >/dev/null || missing+=(bluez)
  python3 -c 'import venv, ensurepip' 2>/dev/null || missing+=(python3)  # venv ships inside Fedora's python3
else
  command -v bluetoothctl >/dev/null || missing+=(bluez bluez-utils)
fi
# Arch calls the interpreter package "python".
[[ $DISTRO == arch ]] && missing=("${missing[@]/python3/python}")

if ((${#missing[@]})); then
  mapfile -t missing < <(printf '%s\n' "${missing[@]}" | sort -u)
  if [[ $DISTRO == fedora ]]; then cmd=(sudo dnf install -y "${missing[@]}"); else cmd=(sudo pacman -S --needed --noconfirm "${missing[@]}"); fi
  if ((INSTALL)); then "${cmd[@]}"; else
    warn "Missing: ${missing[*]}"; echo "    Install with:  ${cmd[*]}   (or rerun: ./setup.sh --install)"; exit 1
  fi
fi
node_major=$(node -p 'process.versions.node.split(".")[0]')
((node_major >= 18)) || die "Node $(node -v) is too old, need 18+"
ok "python3 $(python3 -V | cut -d' ' -f2), node $(node -v), bluez"

echo "== Bluetooth"
if ! systemctl is-active --quiet bluetooth; then
  warn "The bluetooth service isn't running:  sudo systemctl enable --now bluetooth"
elif bluetoothctl show 2>/dev/null | grep -q 'Powered: yes'; then
  ok "bluetooth running, adapter powered on"
else
  warn "No powered Bluetooth adapter. Try:  rfkill unblock bluetooth && bluetoothctl power on"
fi

echo "== Serial port (ESP-NOW receiver)"
if id -nG | grep -qw "$SERIAL_GROUP"; then
  ok "you are in the $SERIAL_GROUP group"
else
  warn "Add yourself to the $SERIAL_GROUP group, then log out and in:  sudo usermod -aG $SERIAL_GROUP \$USER"
fi

echo "== Firewall (the phone must reach ports 8790 and 5175)"
if systemctl is-active --quiet firewalld 2>/dev/null; then
  warn "firewalld is running:  sudo firewall-cmd --add-port=8790/tcp --add-port=5175/tcp   (add --permanent to keep)"
elif systemctl is-active --quiet ufw 2>/dev/null; then
  warn "ufw is running:  sudo ufw allow 8790,5175/tcp"
elif systemctl is-active --quiet nftables 2>/dev/null || systemctl is-active --quiet iptables 2>/dev/null; then
  warn "A firewall (nftables/iptables) is running: allow TCP 8790 and 5175 in."
else
  ok "no firewall service running"
fi

echo "== GitHub access for glasses-mirror (npm installs it from github:Phon1209/glasses-mirror)"
command -v git >/dev/null || die "git is not installed (Fedora: sudo dnf install git, Arch: sudo pacman -S git)"
if git ls-remote --exit-code git@github.com:Phon1209/glasses-mirror.git HEAD >/dev/null 2>&1    || git ls-remote --exit-code https://github.com/Phon1209/glasses-mirror.git HEAD >/dev/null 2>&1; then
  ok "can reach the glasses-mirror repo"
else
  warn "Cannot read github.com/Phon1209/glasses-mirror: set up an SSH key or 'gh auth login' first"
fi

echo "== Hub environment"
python3 run.py --setup-only
echo
echo "Next:  ./run.sh --preflight      check the equipment"
echo "       ./run.sh                  start (./run.sh --sim to try without hardware)"
