#include "StatusLed.h"

namespace clicker {

static const uint32_t DOUBLE_BLINK_STEP_MS = 120;  // on, off, on, off

void StatusLed::begin(int pin, int pinAlt, uint8_t level) {
  pin_ = pin;
  pinAlt_ = pinAlt;
  level_ = level;
  last_ = -1;
  show(colours::OFF);
}

void StatusLed::flash(Rgb colour, uint32_t ms) {
  flashColour_ = colour;
  flashUntil_ = millis() + ms;
}

void StatusLed::command(uint8_t cmd) {
  switch (cmd) {
    case 0: magentaSteady_ = false; break;
    case 1: magentaSteady_ = true; break;
    case 2: doubleBlinkRequested_ = true; break;
    default: break;
  }
}

void StatusLed::update() {
  uint32_t now = millis();
  if (doubleBlinkRequested_) {
    doubleBlinkRequested_ = false;
    doubleBlinkStart_ = now | 1;  // never 0, 0 means "none"
  }
  if (!connected_) magentaSteady_ = false;

  // Priority: flash > double blink > magenta steady > state colour.
  if (now < flashUntil_) { show(flashColour_); return; }
  if (doubleBlinkStart_) {
    uint32_t step = (now - doubleBlinkStart_) / DOUBLE_BLINK_STEP_MS;
    if (step < 4) { show(step % 2 == 0 ? colours::MAGENTA : colours::OFF); return; }
    doubleBlinkStart_ = 0;
  }
  if (magentaSteady_) { show(colours::MAGENTA); return; }
  if (connected_) show(colours::DIM_GREEN);
  else show((now / 1000) % 2 ? colours::BLUE : colours::OFF);  // slow blue blink
}

void StatusLed::show(Rgb c) {
  int32_t packed = (c.r << 16) | (c.g << 8) | c.b;
  if (packed == last_) return;  // don't re-send the same colour every loop
  last_ = packed;
  uint8_t r = c.r * level_ / 255, g = c.g * level_ / 255, b = c.b * level_ / 255;
  if (pin_ >= 0) rgbLedWrite(pin_, r, g, b);
  if (pinAlt_ >= 0) rgbLedWrite(pinAlt_, r, g, b);
}

}  // namespace clicker
