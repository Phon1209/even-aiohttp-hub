// ESP-NOW classroom remote (ESP32-C3 SuperMini). Spec: ../../PROTOCOL.md.
//
// - Finds the receiver by broadcasting DISCOVER, remembers its MAC in flash.
// - Sends each gesture (which buttons, short/long) straight to the receiver, so the
//   radio confirms delivery.
// - Gestures (single buttons and combinations) come from src/clicker/Buttons, the same
//   library as gatt-combo-demo.
//
// The SuperMini's LED is one blue LED, so states are blink patterns:
//   slow blink (1 s)        looking for the receiver
//   off                     paired, waiting
//   one blink               press delivered
//   three quick blinks      press NOT delivered

#include <Preferences.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>

#include "src/clicker/Buttons.h"

using namespace clicker;

// ---- Board config ---------------------------------------------------------------
#define ESPNOW_CHANNEL 1
#define LED_PIN 8           // blue LED on the C3 SuperMini; -1 if your board has none
#define LED_ACTIVE_LOW 1    // the SuperMini's LED lights when the pin is LOW
// Many C3 SuperMini clones transmit badly at full power (antenna and crystal too close).
// 8.5 dBm is the usual fix and still covers a classroom. Set to 0 for full power.
#define LIMIT_TX_POWER 1
// Once paired, the remote only sends, so its radio can sleep and wake briefly every
// WAKE_INTERVAL_MS. Sending (and waiting for the receiver's confirmation) wakes it anyway.
// While searching for the receiver the radio stays on, to hear the HERE reply.
#define RADIO_POWER_SAVE 1
#define WAKE_INTERVAL_MS 1000
#define WAKE_WINDOW_MS 5

struct ButtonDef {
  uint8_t pin;
  uint8_t bit;
  const char *name;
};
// Button A is the board's own BOOT button (GPIO9) for testing without wiring.
// Reading it after start-up is fine; just don't hold it while plugging in or resetting,
// or the board starts in flashing mode.
// B and C are wired buttons, each from its pin to GND (unwired pins read as "not pressed").
// For battery use later, move A to GPIO0: only GPIO0-5 can wake the C3 from deep sleep.
// GPIO2 is skipped: it decides how the chip boots.
static const ButtonDef BUTTONS[] = {
    {9, 0, "A"},  // BOOT button
    {1, 1, "B"},
    {3, 2, "C"},
};

// ---- Protocol ---------------------------------------------------------------------
enum : uint8_t { PKT_DISCOVER = 0x01, PKT_HERE = 0x02, PKT_PRESS = 0x03 };
static const uint8_t PROTO_VERSION = 1;
static const uint8_t BROADCAST[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};
static const uint8_t SEND_TRIES = 3;           // the radio also retries inside each try
static const uint8_t FAILS_BEFORE_SEARCH = 3;  // presses in a row that never arrived

// ---- LED ----------------------------------------------------------------------------
// A pattern is a number of blinks; between patterns the LED shows the pairing state.
class Blinker {
 public:
  void begin(int pin) {
    pin_ = pin;
    if (pin_ >= 0) pinMode(pin_, OUTPUT);
    set(false);
  }
  void blink(uint8_t times, uint16_t onMs, uint16_t offMs) {
    left_ = times * 2;  // on and off steps
    onMs_ = onMs;
    offMs_ = offMs;
    stepAt_ = 0;
  }
  void update(bool searching) {
    uint32_t now = millis();
    if (left_) {
      if (now >= stepAt_) {
        bool on = left_ % 2 == 0;
        set(on);
        stepAt_ = now + (on ? onMs_ : offMs_);
        left_--;
      }
      return;
    }
    if (now < stepAt_) return;  // let the last "off" step finish
    set(searching && (now / 1000) % 2 == 0);
  }

 private:
  void set(bool on) {
    if (pin_ >= 0) digitalWrite(pin_, on != LED_ACTIVE_LOW ? HIGH : LOW);
  }
  int pin_ = -1;
  uint8_t left_ = 0;
  uint16_t onMs_ = 0, offMs_ = 0;
  uint32_t stepAt_ = 0;
};

// ---- State --------------------------------------------------------------------------
Buttons buttons;
Blinker led;
Preferences prefs;

uint8_t receiver[6];
bool paired = false;
uint8_t bootId;        // random per power-on, so the hub can tell restarts apart
uint16_t counter = 0;  // +1 per gesture; copies of one gesture share it

volatile bool hereReceived = false;
uint8_t hereFrom[6];
volatile int sendResult = -1;  // -1 waiting, 0 delivered, 1 failed

struct Pending {
  uint16_t counter, mask, held;
  uint8_t kind;
};
Pending queue[8];
uint8_t qHead = 0, qLen = 0;

// ---- Radio callbacks (Wi-Fi task: keep them tiny) ------------------------------
static void onRecv(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  if (len >= 2 && data[0] == PKT_HERE && data[1] == PROTO_VERSION) {
    memcpy(hereFrom, info->src_addr, 6);
    hereReceived = true;
  }
}

static void onSent(const esp_now_send_info_t *, esp_now_send_status_t status) {
  sendResult = status == ESP_NOW_SEND_SUCCESS ? 0 : 1;
}

static void addPeer(const uint8_t *mac) {
  if (esp_now_is_peer_exist(mac)) return;
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, mac, 6);
  peer.channel = ESPNOW_CHANNEL;
  peer.ifidx = WIFI_IF_STA;
  esp_now_add_peer(&peer);
}

// Send and wait for the radio's answer (a few ms).
static bool sendAndWait(const uint8_t *mac, const uint8_t *data, size_t len) {
  sendResult = -1;
  if (esp_now_send(mac, data, len) != ESP_OK) return false;
  uint32_t start = millis();
  while (sendResult < 0 && millis() - start < 100) delay(1);
  return sendResult == 0;
}

// ---- Pairing --------------------------------------------------------------------------
static void forgetReceiver() {
  if (paired) esp_now_del_peer(receiver);
  paired = false;
  prefs.remove("rx");
  Serial.println("[pair] forgot receiver, searching");
}

static void searchForReceiver() {
  static uint32_t lastTry = 0;
  if (hereReceived) {
    hereReceived = false;
    memcpy(receiver, hereFrom, 6);
    addPeer(receiver);
    prefs.putBytes("rx", receiver, 6);
    paired = true;
    Serial.printf("[pair] receiver %02x:%02x:%02x:%02x:%02x:%02x\n", receiver[0], receiver[1],
                  receiver[2], receiver[3], receiver[4], receiver[5]);
    return;
  }
  if (millis() - lastTry > 1000) {
    lastTry = millis();
    uint8_t pkt[2] = {PKT_DISCOVER, PROTO_VERSION};
    esp_now_send(BROADCAST, pkt, sizeof(pkt));  // broadcast: no confirmation, that's fine
  }
}

// ---- Gestures ---------------------------------------------------------------------------
static void onGesture(uint16_t mask, GestureKind kind, uint32_t heldMs) {
  counter++;
  if (qLen == sizeof(queue) / sizeof(queue[0])) return;  // full: drop (shouldn't happen)
  queue[(qHead + qLen) % 8] = {counter, mask, (uint16_t)min<uint32_t>(heldMs, 65535),
                               (uint8_t)kind};
  qLen++;
  Serial.printf("[btn] mask=%u %s #%u\n", mask, kind == GestureKind::Long ? "long" : "short",
                counter);
}

static void sendNextPress() {
  static uint8_t failsInARow = 0;
  if (!qLen || !paired) return;
  Pending &p = queue[qHead];
  uint8_t pkt[11] = {PKT_PRESS,
                     PROTO_VERSION,
                     bootId,
                     (uint8_t)(p.counter & 0xff),
                     (uint8_t)(p.counter >> 8),
                     (uint8_t)(p.mask & 0xff),
                     (uint8_t)(p.mask >> 8),
                     p.kind,
                     (uint8_t)(p.held & 0xff),
                     (uint8_t)(p.held >> 8),
                     0};
  bool ok = false;
  for (uint8_t t = 0; t < SEND_TRIES && !ok; t++) {
    ok = sendAndWait(receiver, pkt, sizeof(pkt));  // a retry has the same counter: hub dedupes
    if (!ok) delay(10 + (esp_random() % 20));      // random gap so remotes don't collide again
  }
  qHead = (qHead + 1) % 8;
  qLen--;
  if (ok) led.blink(1, 150, 150);
  else led.blink(3, 60, 80);
  Serial.printf("[send] #%u %s\n", p.counter, ok ? "delivered" : "FAILED");
  failsInARow = ok ? 0 : failsInARow + 1;
  if (failsInARow >= FAILS_BEFORE_SEARCH) {
    failsInARow = 0;
    forgetReceiver();  // receiver gone or replaced: find it again
  }
}

// Radio sleeps between wake windows while paired; stays on while searching.
static void setRadioSaving(bool on) {
#if RADIO_POWER_SAVE
  if (on) {
    esp_wifi_set_ps(WIFI_PS_MIN_MODEM);
    esp_now_set_wake_window(WAKE_WINDOW_MS);
    esp_wifi_connectionless_module_set_wake_interval(WAKE_INTERVAL_MS);
  } else {
    esp_wifi_set_ps(WIFI_PS_NONE);
    esp_now_set_wake_window(65535);  // back to the default (maximum): radio always listening
  }
  Serial.printf("[radio] power save %s\n", on ? "on" : "off");
#endif
}

static uint16_t readButtons() {
  uint16_t mask = 0;
  for (const ButtonDef &b : BUTTONS)
    if (digitalRead(b.pin) == LOW) mask |= 1u << b.bit;
  return mask;
}

// ---- Setup / loop ---------------------------------------------------------------------
void setup() {
  setCpuFrequencyMhz(80);  // half the default: less heat, and plenty for ESP-NOW
  Serial.begin(115200);
  Serial.setTxTimeoutMs(0);
  delay(300);

  for (const ButtonDef &b : BUTTONS) pinMode(b.pin, INPUT_PULLUP);
  led.begin(LED_PIN);
  bootId = (esp_random() % 255) + 1;

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
#if LIMIT_TX_POWER
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
#endif
  esp_wifi_set_channel(ESPNOW_CHANNEL, WIFI_SECOND_CHAN_NONE);
  if (esp_now_init() != ESP_OK) Serial.println("[radio] esp_now_init failed");
  esp_now_register_recv_cb(onRecv);
  esp_now_register_send_cb(onSent);
  addPeer(BROADCAST);

  prefs.begin("remote", false);
  if (prefs.getBytes("rx", receiver, 6) == 6) {
    addPeer(receiver);
    paired = true;
    Serial.println("[pair] using saved receiver");
  }

  buttons.begin(readButtons, onGesture);
  uint8_t m[6];
  esp_wifi_get_mac(WIFI_IF_STA, m);
  Serial.printf("Remote %02x:%02x:%02x:%02x:%02x:%02x boot %u\n", m[0], m[1], m[2], m[3], m[4],
                m[5], bootId);
}

void loop() {
  static int radioSaving = -1;  // -1 = not set yet
  if (radioSaving != (int)paired) {
    radioSaving = paired;
    setRadioSaving(paired);
  }
  buttons.poll();
  if (!paired) searchForReceiver();
  sendNextPress();
  led.update(!paired);
  delay(2);
}
