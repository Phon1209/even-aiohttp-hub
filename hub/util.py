"""Small helpers shared by the whole hub."""

from __future__ import annotations

import socket
import sys

IS_WINDOWS = sys.platform.startswith("win")
IS_LINUX = sys.platform.startswith("linux")

MAX_CHARS = 400        # about one full 576x288 glasses screen
CORNER_MAX_CHARS = 80  # the bottom-right box, 4 short lines

# G2-Combo clicker: bit number -> button name (gatt-combo-demo/PROTOCOL.md).
BUTTONS = {0: "yellow", 1: "red", 2: "white"}


def mask_name(mask: int) -> str:
    """0b110 -> 'red+white'. Unknown bits show as 'bit5'."""
    return "+".join(BUTTONS.get(b, f"bit{b}") for b in range(16) if mask >> b & 1) or "none"


def lan_addresses() -> list[str]:
    """IPv4 addresses the phone might reach us on.

    gethostname() often resolves to 127.0.1.1 only on Linux, so also ask the OS which
    address it would use to reach the internet (a UDP connect sends no packets).
    """
    ips: set[str] = set()
    try:
        ips |= {ip for *_, (ip, *_) in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # TEST-NET address, never actually contacted
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith(("127.", "169.254.")))


def bluetooth_hint() -> str:
    if IS_WINDOWS:
        return "Turn Bluetooth on in Windows Settings, and check the adapter in Device Manager."
    return "Start BlueZ: sudo systemctl enable --now bluetooth; then rfkill unblock bluetooth."


def serial_permission_hint() -> str:
    if IS_WINDOWS:
        return "Close other programs using the port (Arduino IDE, serial monitor)."
    return ("No permission for the serial port. Add yourself to the group (Fedora: dialout, Arch: uucp): "
            "sudo usermod -aG dialout $USER  (or uucp), then log out and in.")
