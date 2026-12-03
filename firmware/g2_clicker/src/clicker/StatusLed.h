// StatusLed: the onboard WS2812 as a status light.
//
//   advertising        slow blue blink
//   connected          dim steady green
//   flash(colour)      short flash, e.g. on a gesture
//   command 2 / 1 / 0  magenta double blink / magenta steady / back to state colour
//
// command() may be called from the BLE task; everything else from loop().
#pragma once

#include <Arduino.h>

namespace clicker {

struct Rgb {
  uint8_t r, g, b;
};

namespace colours {
constexpr Rgb OFF = {0, 0, 0};
constexpr Rgb WHITE = {255, 255, 255};
constexpr Rgb YELLOW = {255, 150, 0};
constexpr Rgb RED = {255, 0, 0};
constexpr Rgb GREEN = {0, 255, 0};
constexpr Rgb BLUE = {0, 0, 255};
constexpr Rgb CYAN = {0, 255, 255};
constexpr Rgb MAGENTA = {255, 0, 255};
constexpr Rgb DIM_GREEN = {0, 64, 0};
}  // namespace colours

class StatusLed {
 public:
  // pinAlt = second pin to drive with the same colour (-1 for none).
  // level = overall brightness 0-255.
  void begin(int pin, int pinAlt = -1, uint8_t level = 48);

  void setConnected(bool connected) { connected_ = connected; }
  void flash(Rgb colour, uint32_t ms = 120);
  void command(uint8_t cmd);  // 0 state colour, 1 magenta steady, 2 magenta double blink

  // Call often from loop().
  void update();

 private:
  void show(Rgb c);

  int pin_ = -1, pinAlt_ = -1;
  uint8_t level_ = 48;
  int32_t last_ = -1;

  volatile bool connected_ = false;
  volatile bool magentaSteady_ = false;
  volatile bool doubleBlinkRequested_ = false;
  uint32_t doubleBlinkStart_ = 0;  // 0 = none
  uint32_t flashUntil_ = 0;
  Rgb flashColour_ = colours::WHITE;
};

}  // namespace clicker
