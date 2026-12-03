# G2 hub

One server for every demo. The hub is the brain (modes, state, input, health checks); the
glasses app in `glasses/` is a thin screen; the control web page replaces the Even app's phone
page for Notepad and Checklist.

| Mode | What it does | Equipment |
|---|---|---|
| `agenda` | Design-jam agenda cards, tally, timer (was `gatt-combo-demo`) | G2 glasses app; clicker optional |
| `tally` | Everyone answers A/B/C on their remote: live shared tally (was `espnow-demo`) | ESP32-C3 receiver on USB + remotes |
| `raise` | Who raised a hand, in order of arrival; red switches to **first click only** (buzzer, later presses counted as too late). Yellow = next hand, white = new round. Remotes can be given names on the web page. Collects presses only while the mode is active | same as `tally` |
| `checklist` | Tasks edited on the web page, stepped through on the glasses | G2 glasses app |
| `notepad` | Text typed on the web page, shown (and scrolled) on the glasses | G2 glasses app |

Every launch of a mode lists the equipment it needs and what is missing, on the glasses (first
6 s), the web page and the terminal.

## Hardware and flashing
Wiring diagrams for the three device types (clicker, student remote, receiver) are in `hardware/`;
one-command flash scripts are in `firmware/` (`./flash.sh clicker|receiver|remote`, `.lash.ps1 ...`).

## Run

| | Windows | Fedora / Arch |
|---|---|---|
| first time | `.\run.ps1` (installs by itself) | `chmod +x *.sh && ./setup.sh --install` |
| check equipment | `.\run.ps1 --preflight` | `./run.sh --preflight` |
| start | `.\run.ps1` | `./run.sh` |
| no hardware | `.\run.ps1 --sim` | `./run.sh --sim` |

Everything is `python run.py [options]`; the wrappers only find Python.
Needs Python 3.10+, and Node 18+ for the glasses app (skipped with a warning if missing).
`git` and read access to `github.com/Phon1209/glasses-mirror` are needed once: npm installs it from GitHub (no local folder).

Options: `--sim` (no BLE, fake ESP-NOW), `--no-ble`, `--serial auto|none|fake|PORT`, `--mode NAME`,
`--simulator` (open the Even Hub simulator), `--tailscale`, `--no-glasses`, `--preflight`,
`--setup-only`, `--port`, `--data-dir`. `python -m hub --help` lists the hub's own.

Web page: <http://localhost:8790/>. The phone scans the QR code printed by `run.py`.

## Switching modes
- Web page: click a mode.
- Clicker: **red + white held** opens the menu on the glasses. Yellow/white move the `>` cursor, red selects, red held (or red + white held again) closes.
- Glasses only: no gesture opens the menu (double-tap exits the app); use the web page.

## Connectivity checks
- `--preflight` (or the web button): PASS/WARN/FAIL for every item, a test text on the glasses that
  must be confirmed by the app, a clicker LED blink. Exit code 1 on FAIL.
- While running, the hub re-checks every 2 s. Something that worked and stops (clicker, receiver,
  glasses) raises a red banner on the web page and a `! ... lost` line in the glasses corner box,
  and clears itself when it comes back. Transports reconnect by themselves.
- Optional `data/state.json` key `expected_remotes` (list of MACs) makes a silent remote a WARN.

## Per-OS notes
- **Serial port**: `--serial auto` probes USB serial ports for the receiver's heartbeat (the clicker
  also appears as a port). Linux needs group `dialout` (Fedora) or `uucp` (Arch), then log out/in.
- **Bluetooth**: Linux needs BlueZ running: `sudo systemctl enable --now bluetooth`; Windows needs
  Bluetooth on. Only one computer can hold the clicker at a time.
- **Firewall**: the phone needs TCP 8790 and 5175. Fedora: `sudo firewall-cmd --add-port=8790/tcp --add-port=5175/tcp`.
  Windows: allow Python on first run.

## Adding a mode
Subclass `hub/modes/base.py:Mode` (`render`, `legend`, `on_gesture`, `on_key`, `requires`), add it
to `MODE_CLASSES` in `hub/modes/__init__.py`, and add a panel in `web/`.

## Tests
`.venv/bin/python -m pytest tests` (`.venv\Scripts\python` on Windows). Without the glasses:
`curl -X POST "localhost:8790/gesture?mask=4&kind=1"` simulates the clicker's white button
(`mask` 1 yellow, 2 red, 4 white; `kind` 1 short, 2 long) and `POST /input?key=tap|up|down` the glasses.
