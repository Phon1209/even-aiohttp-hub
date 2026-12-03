# Hardware: three device types

![overview](overview.svg)

| Device | Board | Firmware | Flash | Diagram |
|---|---|---|---|---|
| **G2-Combo clicker** (teacher's hand, BLE) | ESP32-S3-DevKitC-1 | `../firmware/g2_clicker` | `flash.py clicker` | [clicker.svg](clicker.svg) |
| **ESP-NOW remote** (one per student) | ESP32-C3 SuperMini | `../firmware/remote` | `flash.py remote` | [remote.svg](remote.svg) |
| **ESP-NOW receiver** (one, USB into the laptop) | ESP32-C3 SuperMini | `../firmware/receiver` | `flash.py receiver` | [receiver.svg](receiver.svg) |

Flashing: see [../firmware/README.md](../firmware/README.md). Diagrams are logical wiring (pin to
pin), not the physical board layout: clone boards order their pins differently, so go by the
silkscreen labels on your board. Buttons always go **from a GPIO to GND**; no resistors, because the
firmware turns on the internal pull-ups.

## 1. G2-Combo clicker

![clicker](clicker.svg)

| Button | GPIO | Bit | Single press | Held (600 ms+) |
|---|---|---|---|---|
| Yellow | 2 | 0 | tally +1 / agenda | reset tally |
| Red | 47 | 1 | timer / select | reset all |
| White | 1 | 2 | next | previous |

Red + white held opens the hub's mode menu. Combinations are sent as one gesture
`[mask_lo, mask_hi, kind]` (spec: `gatt-combo-demo/PROTOCOL.md`).

- **Parts:** 1 ESP32-S3-DevKitC-1, 3 tactile buttons (6x6 mm, 4-leg), breadboard, 4 jumper wires, USB data cable.
- **Status LED:** the board's own WS2812 (GPIO48 on DevKitC v1.0, GPIO38 on v1.1 and some clones;
  both are driven). Slow blue = advertising, dim green = connected, button colour flash on a press,
  cyan flash on a combination, magenta double blink = the hub pinged it.
- **USB:** flash through the port labelled `UART`/`COM` (stable port). Only one computer can hold the clicker at a time.
- **Diagonal legs:** a 4-leg switch has two pairs of legs always connected; wire diagonally opposite legs so the wire crosses the switch.

## 2. ESP-NOW remote (student)

![remote](remote.svg)

| Button | GPIO | Bit | Notes |
|---|---|---|---|
| A | 9 (the board's BOOT button) | 0 | nothing to wire; do not hold it while plugging in or resetting |
| B | 1 | 1 | wire to GND |
| C | 3 | 2 | wire to GND |

- **Parts per remote:** 1 ESP32-C3 SuperMini (headers soldered), 2 tactile buttons for B and C (A is
  the BOOT button), breadboard or perfboard, jumper wires, USB-C power source (laptop port, charger or power bank).
- **LED:** blue, GPIO8, lights when the pin is LOW. Slow blink = searching for the receiver, off = paired,
  one blink = press delivered, three quick blinks = not delivered.
- **Do not use** GPIO2 (boot strapping), 8 and 9 for extra buttons, 18/19 (USB), 20/21 (serial).
- **Battery later:** move A to GPIO0 (only GPIO0-5 can wake the C3 from deep sleep).
- **Weak radio:** many clones transmit badly at full power; both sketches limit TX to 8.5 dBm (`LIMIT_TX_POWER`).

## 3. ESP-NOW receiver

![receiver](receiver.svg)

No wiring: one ESP32-C3 SuperMini on a USB data cable. It answers the remotes' DISCOVER broadcasts,
receives their presses and prints one text line each to USB serial (115200 baud) for the hub. Label the
board `RX`; the hub finds it by listening for its `R <mac> 1` heartbeat (the clicker also shows up as a
serial port, so the hub does not rely on the USB id).

## Shopping list for a class of 24

| Item | Qty |
|---|---|
| ESP32-C3 SuperMini | 25 (24 remotes + 1 receiver) |
| ESP32-S3-DevKitC-1 | 1 (clicker) |
| 6x6 mm tactile buttons | 51 (2 per remote + 3 for the clicker) |
| USB-C data cables | 1 per board while flashing, 1 to stay on the receiver |
| Power for the remotes | USB hub / chargers / power banks until a battery version exists |
