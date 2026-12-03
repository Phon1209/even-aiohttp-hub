# Firmware and flashing

One command per device, on Windows, Fedora and Arch. Wiring: [../hardware/README.md](../hardware/README.md).

| Device | Windows | Fedora / Arch |
|---|---|---|
| G2-Combo clicker (ESP32-S3) | `.\flash.ps1 clicker` | `./flash.sh clicker` |
| ESP-NOW receiver (ESP32-C3) | `.\flash.ps1 receiver` | `./flash.sh receiver` |
| ESP-NOW remote (ESP32-C3) | `.\flash.ps1 remote` | `./flash.sh remote` |

Everything is `python flash.py <device> [options]`; the wrappers only find Python (Linux: `chmod +x flash.sh` once).

1. **Plug in one board** with a USB *data* cable (charge-only cables show no port). One board at a
   time means the right port is picked automatically; with several ports, pass `--port COM7` or
   `--port /dev/ttyACM0`. `python flash.py --list` shows what is found.
2. **Run the command for that device.** It builds and uploads. On the first run it installs the esp32
   board package (core 3.3.12, a few minutes, needs internet).
3. **Check it** with `--monitor` (115200 baud, Ctrl+C to leave); the script also prints what to expect.

| Option | |
|---|---|
| `--port PORT` | serial port |
| `--monitor` | open the serial monitor afterwards |
| `--compile-only` | build without a board (checks the sketch) |
| `--native-usb` | clicker: flash through the S3's native USB port (`CDCOnBoot=cdc`) |
| `--fqbn ...` | override the board type, e.g. to use an S3 as the receiver |
| `--no-install` | never install the board package |

## What each device needs

- **Clicker:** ESP32-S3-DevKitC-1, board `esp32:esp32:esp32s3`. Use the `UART`/`COM` USB port.
- **Receiver and remote:** ESP32-C3 SuperMini, board `esp32:esp32:esp32c3:CDCOnBoot=cdc` (it has one
  USB-C port, the chip's own; its COM port can vanish for a moment while flashing). Flash each
  remote separately and label it. A remote remembers the receiver's MAC, so it pairs only once.

## arduino-cli

`flash.py` looks for `arduino-cli` on PATH, in `$ARDUINO_CLI`, in the Arduino IDE 2 bundle (Windows),
and in `~/.local/bin`. If missing it prints the install command:
Arch `sudo pacman -S arduino-cli`; Fedora
`curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh | BINDIR=~/.local/bin sh`.

## If flashing fails

- `Failed to connect` / `No serial data received`: hold **BOOT**, tap **RESET** (`RST`/`EN`), release BOOT, run again, then tap RESET once.
- **Linux permission denied:** `sudo usermod -aG dialout $USER` (Fedora) or `uucp` (Arch), then log out and in.
- **Port appears and vanishes (Ubuntu/Arch):** `brltty` grabbed it; remove it.
- **No port at all:** try another cable first; on the S3 clicker use the `UART`/`COM` port.
- **Remote LED never leaves the slow blink:** the receiver is not powered or is on another channel; plug in the receiver and watch `python flash.py receiver --monitor` for `R` lines.

## Sources

`g2_clicker/` (BLE clicker, from `gatt-combo-demo`), `receiver/` and `remote/` (from `espnow-demo`;
`class-demo`'s copy is identical). `remote/src/clicker/Buttons.*` is shared button/gesture code. All
three build with the esp32 core only, no extra libraries. They were compile-checked with
`--compile-only`; flashing the boards themselves has to be done on the hardware.
