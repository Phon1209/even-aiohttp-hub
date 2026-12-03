// Buttons: debounces up to 16 buttons and turns them into gestures.
//
// It knows nothing about pins, BLE or LEDs. Each poll() it asks a read
// function for a raw bit mask (bit set = button down), so the buttons can come
// from GPIOs today and from an I/O expander later.
//
// Gesture rule (PROTOCOL.md v2, section 1):
//   - starts when the first button goes down,
//   - every button that goes down before all are up again joins the mask,
//   - is reported when the last button comes up,
//   - is Long when all the mask's buttons were held down together >= longMs.
#pragma once

#include <Arduino.h>

namespace clicker {

enum class GestureKind : uint8_t { Short = 1, Long = 2 };

class Buttons {
 public:
  static const uint8_t MAX_BUTTONS = 16;

  using ReadMaskFn = uint16_t (*)();
  // heldMs = longest time all the mask's buttons were down together.
  using GestureFn = void (*)(uint16_t mask, GestureKind kind, uint32_t heldMs);

  void begin(ReadMaskFn read, GestureFn onGesture, uint32_t debounceMs = 25,
             uint32_t longMs = 600);

  // Call often (every few ms) from loop().
  void poll();

  // Debounced buttons that are down right now.
  uint16_t down() const { return stable_; }

 private:
  ReadMaskFn read_ = nullptr;
  GestureFn onGesture_ = nullptr;
  uint32_t debounceMs_ = 25;
  uint32_t longMs_ = 600;

  uint16_t raw_ = 0;     // last raw reading
  uint16_t stable_ = 0;  // debounced state
  uint32_t rawChangedAt_[MAX_BUTTONS] = {};

  uint16_t gesture_ = 0;        // union of buttons in the current gesture
  bool together_ = false;       // all gesture buttons are down right now
  uint32_t togetherSince_ = 0;
  uint32_t bestTogether_ = 0;   // longest "all down together" stretch so far
};

}  // namespace clicker
