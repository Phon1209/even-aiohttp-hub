#!/usr/bin/env python3
"""Cross-platform launcher for the G2 hub (Windows, Fedora, Arch): the same file on all three.

    python run.py                        hub + glasses app dev server, prints the QR code
    python run.py --sim                  simulate the hardware (no BLE, fake ESP-NOW presses)
    python run.py --preflight            check the equipment and exit (code 1 if something is missing)
    python run.py --simulator            also open the Even Hub simulator on this computer
    python run.py --tailscale            QR code with this computer's Tailscale address
    python run.py --no-glasses           hub only (web page on http://localhost:8790)
    python run.py --setup-only           create the venv and install everything, then exit
    python run.py --serial /dev/ttyACM0  any other option is passed on to the hub (python -m hub --help)

It creates .venv and installs the Python and npm dependencies the first time.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
GLASSES = ROOT / "glasses"
LOGS = ROOT / "logs"
IS_WINDOWS = sys.platform.startswith("win")
HUB_PORT, VITE_PORT = 8790, 5175


def say(msg: str = "") -> None:
    print(msg, flush=True)


def die(msg: str) -> "None":
    print(f"\nERROR: {msg}", file=sys.stderr)
    sys.exit(1)


# ---- Python venv ------------------------------------------------------------------------------
def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def ensure_venv() -> Path:
    if sys.version_info < (3, 10):
        die(f"Python 3.10 or newer is needed, this is {sys.version.split()[0]}.")
    py = venv_python()
    # A .venv copied from another OS (Scripts/ vs bin/) or another machine does not run: rebuild it.
    if py.exists() and subprocess.run([str(py), "-c", "pass"], capture_output=True).returncode != 0:
        shutil.rmtree(VENV, ignore_errors=True)
    if not py.exists():
        shutil.rmtree(VENV, ignore_errors=True)
        say("Creating the Python environment (.venv) ...")
        if subprocess.run([sys.executable, "-m", "venv", str(VENV)]).returncode != 0:
            die("Could not create a virtual environment. On Debian-like systems install python3-venv; "
                "Fedora and Arch include it.")
    req = ROOT / "requirements.txt"
    stamp = VENV / ".requirements-stamp"
    digest = hashlib.sha256(req.read_bytes()).hexdigest()
    if not stamp.exists() or stamp.read_text().strip() != digest:
        say("Installing Python packages ...")
        if subprocess.run([str(py), "-m", "pip", "install", "-q", "-r", str(req)]).returncode != 0:
            die("pip install failed (is there a network connection?).")
        stamp.write_text(digest)
    return py


# ---- glasses app (Node) -------------------------------------------------------------------------
def node_tools() -> tuple[str | None, str | None]:
    return shutil.which("node"), shutil.which("npm")


def ensure_glasses() -> bool:
    """Install the glasses app's npm packages if needed. Returns False if it cannot run."""
    node, npm = node_tools()
    if not node or not npm:
        say("! Node.js/npm not found: skipping the glasses app (install Node 18+; see README).")
        return False
    if not (GLASSES / "node_modules" / "vite").exists() or not (GLASSES / "node_modules" / "glasses-mirror").exists():
        # glasses-mirror comes from github:Phon1209/glasses-mirror, so git and GitHub access are needed.
        say("Installing the glasses app packages (npm ci; glasses-mirror is fetched from GitHub) ...")
        cmd = [npm, "ci" if (GLASSES / "package-lock.json").exists() else "install", "--no-audit", "--no-fund"]
        if subprocess.run(cmd, cwd=GLASSES).returncode != 0:
            say("! npm install failed: skipping the glasses app. glasses-mirror is installed from "
                "github:Phon1209/glasses-mirror, which needs git and access to that repo (SSH key or login).")
            return False
    return True


def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def wait_port(port: int, seconds: float = 20) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if port_in_use(port):
            return True
        time.sleep(0.25)
    return False


def phone_ip(tailscale: bool) -> str | None:
    if os.environ.get("IP"):
        return os.environ["IP"]
    if tailscale:
        ts = shutil.which("tailscale")
        if not ts:
            die("tailscale is not installed (Fedora: sudo dnf install tailscale, Arch: sudo pacman -S tailscale).")
        out = subprocess.run([ts, "ip", "-4"], capture_output=True, text=True).stdout.split()
        if not out:
            die("No Tailscale address. Start it: sudo systemctl enable --now tailscaled && sudo tailscale up")
        return out[0]
    sys.path.insert(0, str(ROOT))
    from hub.util import lan_addresses

    ips = lan_addresses()
    return ips[0] if ips else None


def firewall_hint() -> str:
    if IS_WINDOWS:
        return "Windows asks to allow Python through the firewall the first time: choose Allow (private networks)."
    if not shutil.which("systemctl"):
        return ""

    def active(name: str) -> bool:
        return subprocess.run(["systemctl", "is-active", "--quiet", name]).returncode == 0

    if active("firewalld"):
        return (f"firewalld is on (Fedora default): sudo firewall-cmd --add-port={HUB_PORT}/tcp "
                f"--add-port={VITE_PORT}/tcp   (add --permanent to keep it)")
    if active("ufw"):
        return f"ufw is on: sudo ufw allow {HUB_PORT},{VITE_PORT}/tcp"
    if active("nftables") or active("iptables"):
        return f"A firewall is running: make sure TCP {HUB_PORT} and {VITE_PORT} are allowed in."
    return ""


def start_node(args: list[str], log: str) -> subprocess.Popen:
    LOGS.mkdir(exist_ok=True)
    node = shutil.which("node") or "node"
    return subprocess.Popen([node, *args], cwd=GLASSES, stdout=open(LOGS / log, "w", encoding="utf-8"),
                            stderr=subprocess.STDOUT)


def stop(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is None:
            p.terminate()
    for p in procs:
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()


# ---- main -----------------------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 add_help=False, allow_abbrev=False)  # --sim is the hub's, not --simulator's
    ap.add_argument("-h", "--help", action="store_true")
    ap.add_argument("--no-glasses", action="store_true")
    ap.add_argument("--simulator", action="store_true")
    ap.add_argument("--tailscale", action="store_true")
    ap.add_argument("--setup-only", action="store_true")
    args, hub_args = ap.parse_known_args()
    if args.help:
        say(__doc__)
        return 0

    py = ensure_venv()
    preflight = "--preflight" in hub_args
    want_glasses = not (args.no_glasses or preflight)
    glasses_ok = ensure_glasses() if (want_glasses or args.setup_only) else False
    if args.setup_only:
        say("\nSetup done. Start with:  python run.py   (--sim to try it without hardware)")
        return 0

    port = HUB_PORT
    for i, a in enumerate(hub_args):
        if a == "--port" and i + 1 < len(hub_args):
            port = int(hub_args[i + 1])
    for p in [port] + ([VITE_PORT] if glasses_ok and want_glasses else []):
        if port_in_use(p):
            die(f"Port {p} is already in use (is an old hub or demo still running?). Stop it first.")

    procs: list[subprocess.Popen] = []
    try:
        if glasses_ok and want_glasses:
            procs.append(start_node(["node_modules/vite/bin/vite.js", "--host", "0.0.0.0"], "vite.log"))
            if not wait_port(VITE_PORT):
                die(f"The glasses dev server did not start, see {LOGS / 'vite.log'}")
            if args.simulator:
                sim = GLASSES / "node_modules/@evenrealities/evenhub-simulator/bin/index.js"
                procs.append(start_node([str(sim), "--automation-port", "9898", f"http://localhost:{VITE_PORT}"],
                                        "simulator.log"))
            ip = phone_ip(args.tailscale)
            say("")
            if ip:
                url = f"http://{ip}:{VITE_PORT}"
                npx = shutil.which("npx")
                if npx:
                    subprocess.run([npx, "--no-install", "evenhub", "qr", "--url", url], cwd=GLASSES)
                say(f"  Scan with the Even Hub scanner in the Even Realities app (phone on the same Wi-Fi,\n"
                    f"  or on Tailscale with --tailscale):  {url}")
            else:
                say("  No network address found. Connect to Wi-Fi, or set IP=<this-computer-ip> and run again.")
            say(f"  Control web page: http://localhost:{port}/")
            hint = firewall_hint()
            if hint:
                say(f"  Phone shows offline? {hint}")
            say("  Ctrl+C stops everything.\n")
        return subprocess.call([str(py), "-u", "-m", "hub", *hub_args], cwd=ROOT)
    except KeyboardInterrupt:
        return 0
    finally:
        stop(procs)


if __name__ == "__main__":
    sys.exit(main())
