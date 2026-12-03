#include "Buttons.h"

namespace clicker {

void Buttons::begin(ReadMaskFn read, GestureFn onGesture, uint32_t debounceMs,
                    uint32_t longMs) {
  read_ = read;
  onGesture_ = onGesture;
  debounceMs_ = debounceMs;
  longMs_ = longMs;
  raw_ = read_ ? read_() : 0;
  stable_ = raw_;  // buttons already down at boot don't start a gesture
  uint32_t now = millis();
  for (uint32_t &t : rawChangedAt_) t = now;
}

void Buttons::poll() {
  if (!read_) return;
  uint32_t now = millis();

  // Note when each raw bit last changed.
  uint16_t raw = read_();
  uint16_t changed = raw ^ raw_;
  for (uint8_t b = 0; b < MAX_BUTTONS; b++) {
    if (changed & (1u << b)) rawChangedAt_[b] = now;
  }
  raw_ = raw;

  // A bit's debounced state follows the raw state once it has been steady.
  uint16_t next = stable_;
  for (uint8_t b = 0; b < MAX_BUTTONS; b++) {
    uint16_t m = 1u << b;
    if ((raw & m) != (stable_ & m) && now - rawChangedAt_[b] >= debounceMs_) {
      next = (next & ~m) | (raw & m);
    }
  }
  if (next == stable_) return;

  // The set of buttons is about to change: close the "all down together" window.
  if (together_) {
    uint32_t span = now - togetherSince_;
    if (span > bestTogether_) bestTogether_ = span;
    together_ = false;
  }

  if (stable_ == 0) {  // first button down: a new gesture
    gesture_ = 0;
    bestTogether_ = 0;
  }
  stable_ = next;
  gesture_ |= stable_;

  if (stable_ == 0) {  // last button up: report the gesture
    if (gesture_ && onGesture_) {
      onGesture_(gesture_, bestTogether_ >= longMs_ ? GestureKind::Long : GestureKind::Short,
                 bestTogether_);
    }
    gesture_ = 0;
    return;
  }

  if (stable_ == gesture_) {  // every button of the gesture is down
    together_ = true;
    togetherSince_ = now;
  }
}

}  // namespace clicker
