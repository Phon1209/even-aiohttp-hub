// ClickerBle: the GATT side of the clicker (PROTOCOL.md v2, section 1).
//
//   Service   6e0a0101-6b4a-4c1d-9f2a-0c1e2d3f4a5b (advertised)
//   Gesture   6e0a0102-...  READ + NOTIFY   [mask_lo, mask_hi, kind]
//   LED       6e0a0103-...  WRITE           1 byte command
//
// Re-advertises after a disconnect. No pairing or bonding.
#pragma once

#include <Arduino.h>

namespace clicker {

class ClickerBle {
 public:
  using LedCommandFn = void (*)(uint8_t cmd);         // called from the BLE task
  using ConnectionFn = void (*)(bool connected);      // called from the BLE task

  void begin(const char *name);
  void onLedCommand(LedCommandFn fn) { ledFn_ = fn; }
  void onConnectionChange(ConnectionFn fn) { connFn_ = fn; }

  // Sends one gesture notification. Returns false if nobody is connected.
  bool sendGesture(uint16_t mask, uint8_t kind);
  bool connected() const;

  // Call from loop(): restarts advertising after a disconnect.
  void poll();

  // Used by the internal BLE callbacks.
  void handleConnect();
  void handleDisconnect();
  void handleLedWrite(uint8_t cmd);

 private:
  LedCommandFn ledFn_ = nullptr;
  ConnectionFn connFn_ = nullptr;
};

}  // namespace clicker
