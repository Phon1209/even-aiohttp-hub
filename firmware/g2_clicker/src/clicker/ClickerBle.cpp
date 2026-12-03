#include "ClickerBle.h"

#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#if defined(CONFIG_BLUEDROID_ENABLED)
#include <BLE2902.h>
#endif

namespace clicker {

#define SERVICE_UUID "6e0a0101-6b4a-4c1d-9f2a-0c1e2d3f4a5b"
#define GESTURE_CHAR_UUID "6e0a0102-6b4a-4c1d-9f2a-0c1e2d3f4a5b"
#define LED_CHAR_UUID "6e0a0103-6b4a-4c1d-9f2a-0c1e2d3f4a5b"

static BLECharacteristic *gestureChar = nullptr;
static volatile bool isConnected = false;
static volatile bool restartAdvertising = false;

namespace {

class ServerCallbacks : public BLEServerCallbacks {
 public:
  explicit ServerCallbacks(ClickerBle *owner) : owner_(owner) {}
  void onConnect(BLEServer *) override { owner_->handleConnect(); }
  void onDisconnect(BLEServer *) override { owner_->handleDisconnect(); }

 private:
  ClickerBle *owner_;
};

class LedCallbacks : public BLECharacteristicCallbacks {
 public:
  explicit LedCallbacks(ClickerBle *owner) : owner_(owner) {}
  void onWrite(BLECharacteristic *c) override {
    String v = c->getValue();
    if (v.length() >= 1) owner_->handleLedWrite((uint8_t)v[0]);
  }

 private:
  ClickerBle *owner_;
};

void startAdvertising(const char *why) {
  BLEDevice::startAdvertising();
  Serial.printf("[ble] advertising (%s)\n", why);
}

}  // namespace

void ClickerBle::begin(const char *name) {
  BLEDevice::init(name);
  BLEServer *server = BLEDevice::createServer();
  server->setCallbacks(new ServerCallbacks(this));

  BLEService *service = server->createService(SERVICE_UUID);

  gestureChar = service->createCharacteristic(
      GESTURE_CHAR_UUID, BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_NOTIFY);
#if defined(CONFIG_BLUEDROID_ENABLED)
  gestureChar->addDescriptor(new BLE2902());  // NimBLE adds the CCCD itself
#endif
  uint8_t initial[3] = {0, 0, 0};
  gestureChar->setValue(initial, sizeof(initial));

  BLECharacteristic *ledChar = service->createCharacteristic(
      LED_CHAR_UUID, BLECharacteristic::PROPERTY_WRITE | BLECharacteristic::PROPERTY_WRITE_NR);
  ledChar->setCallbacks(new LedCallbacks(this));

  service->start();

  BLEAdvertising *adv = BLEDevice::getAdvertising();
  adv->addServiceUUID(SERVICE_UUID);
  adv->setScanResponse(true);  // the 128-bit UUID + name don't both fit in one packet
  startAdvertising(name);
}

bool ClickerBle::sendGesture(uint16_t mask, uint8_t kind) {
  uint8_t payload[3] = {(uint8_t)(mask & 0xFF), (uint8_t)(mask >> 8), kind};
  gestureChar->setValue(payload, sizeof(payload));
  if (!isConnected) return false;
  gestureChar->notify();
  return true;
}

bool ClickerBle::connected() const { return isConnected; }

void ClickerBle::poll() {
  if (!restartAdvertising) return;
  restartAdvertising = false;
  delay(100);  // let the stack finish tearing down the old connection
  startAdvertising("after disconnect");
}

void ClickerBle::handleConnect() {
  isConnected = true;
  Serial.println("[ble] central connected");
  if (connFn_) connFn_(true);
}

void ClickerBle::handleDisconnect() {
  isConnected = false;
  restartAdvertising = true;  // restart from loop(), not from the BLE task
  Serial.println("[ble] central disconnected");
  if (connFn_) connFn_(false);
}

void ClickerBle::handleLedWrite(uint8_t cmd) {
  if (cmd > 2) {
    Serial.printf("[led] ignored unknown command %u\n", cmd);
    return;
  }
  Serial.printf("[led] command %u\n", cmd);
  if (ledFn_) ledFn_(cmd);
}

}  // namespace clicker
