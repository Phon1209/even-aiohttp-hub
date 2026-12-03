// G2-Combo: ESP32-S3 BLE GATT clicker with button combinations.
// Implements section 1 of ../../PROTOCOL.md (v2).
//
// This file holds only the button table and the wiring between the parts.
// The parts live in src/clicker/ (Arduino compiles them automatically):
//   Buttons     debounce + gestures (no pins, BLE or LED inside)
//   ClickerBle  GATT service, notifications, advertising
//   StatusLed   onboard WS2812 status colours
//
// To add a button: add a row to BUTTONS with the next free bit. That's all.

#include "src/clicker/Buttons.h"
#include "src/clicker/ClickerBle.h"
#include "src/clicker/StatusLed.h"

using namespace clicker;

// ---- Button table -----------------------------------------------------------
// Every button goes from its GPIO to GND (internal pull-up). Bits 0-15.
struct ButtonDef {
  uint8_t pin;
  uint8_t bit;
  const char *name;
  Rgb colour;  // LED flash for a single press
};
static const ButtonDef BUTTONS[] = {
    {2, 0, "yellow", colours::YELLOW},
    {47, 1, "red", colours::RED},
    {1, 2, "white", colours::WHITE},
};
static const size_t NUM_BUTTONS = sizeof(BUTTONS) / sizeof(BUTTONS[0]);

// ---- Board config -----------------------------------------------------------
#define DEVICE_NAME "G2-Combo"
// Onboard WS2812: GPIO48 on DevKitC v1.0, GPIO38 on v1.1 and some clones.
// Both are driven; set one to -1 once you know which your board uses.
#define ONBOARD_RGB_PIN 48
#define ONBOARD_RGB_PIN_ALT 38
#define ONBOARD_LEVEL 48  // 0-255 brightness

constexpr Rgb COMBO_COLOUR = colours::CYAN;

Buttons buttons;
ClickerBle ble;
StatusLed led;

// ---- Glue -------------------------------------------------------------------
uint16_t readButtonMask() {
  uint16_t mask = 0;
  for (const ButtonDef &b : BUTTONS) {
    if (digitalRead(b.pin) == LOW) mask |= 1u << b.bit;  // active low
  }
  return mask;
}

const ButtonDef *singleButton(uint16_t mask) {
  for (const ButtonDef &b : BUTTONS) {
    if (mask == (1u << b.bit)) return &b;
  }
  return nullptr;
}

void onGesture(uint16_t mask, GestureKind kind, uint32_t heldMs) {
  bool sent = ble.sendGesture(mask, (uint8_t)kind);

  const ButtonDef *single = singleButton(mask);
  led.flash(single ? single->colour : COMBO_COLOUR);

  // Log as e.g. "red+white short (140 ms) mask=0x0006"
  String names;
  for (const ButtonDef &b : BUTTONS) {
    if (!(mask & (1u << b.bit))) continue;
    if (names.length()) names += "+";
    names += b.name;
  }
  Serial.printf("[gesture] %s %s (%lu ms) mask=0x%04x%s\n", names.c_str(),
                kind == GestureKind::Long ? "long" : "short", (unsigned long)heldMs, mask,
                sent ? "" : "  [not connected, not sent]");
}

void onLedCommand(uint8_t cmd) { led.command(cmd); }
void onConnectionChange(bool connected) { led.setConnected(connected); }

// ---- Setup / loop -----------------------------------------------------------
void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\nG2-Combo starting");

  for (const ButtonDef &b : BUTTONS) pinMode(b.pin, INPUT_PULLUP);
  led.begin(ONBOARD_RGB_PIN, ONBOARD_RGB_PIN_ALT, ONBOARD_LEVEL);
  buttons.begin(readButtonMask, onGesture);  // 25 ms debounce, 600 ms long press

  ble.onLedCommand(onLedCommand);
  ble.onConnectionChange(onConnectionChange);
  ble.begin(DEVICE_NAME);
}

void loop() {
  ble.poll();
  buttons.poll();
  led.update();
  delay(2);
}
