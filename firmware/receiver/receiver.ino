// ESP-NOW receiver for classroom remotes (ESP32-C3 SuperMini; any ESP32 works).
// Spec: ../../PROTOCOL.md.
//
// Remotes find this board by broadcasting DISCOVER; it answers HERE. After that,
// remotes send PRESS packets straight to this board's MAC, so the radio confirms
// each one. Every packet becomes one text line on USB serial for hub/espnow_hub.py:
//
//   R <my mac> <channel>                         ready (at boot and every 5 s)
//   D <remote mac>                                a remote asked where we are
//   H <remote mac> delivered|failed               our HERE reply reached it, or didn't
//   P <remote mac> <boot> <counter> <mask> <kind> <held ms> <rssi>
//
// Lines go to both Serial (native USB) and Serial0 (UART pins / CH340 port), so it
// works whichever USB port of the board you plug in. Build with CDCOnBoot=cdc.

#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>

#define ESPNOW_CHANNEL 1
// Many C3 SuperMini clones transmit badly at full power (antenna and crystal too close).
// 8.5 dBm is the usual fix and still covers a classroom. Set to 0 for full power.
#define LIMIT_TX_POWER 1

enum : uint8_t { PKT_DISCOVER = 0x01, PKT_HERE = 0x02, PKT_PRESS = 0x03 };
static const uint8_t PROTO_VERSION = 1;

struct Incoming {
  uint8_t mac[6];
  int8_t rssi;
  uint8_t len;
  uint8_t data[16];
};
static QueueHandle_t rxQueue;  // the radio callback only queues; loop() does the rest

// ---- Output to both serial ports ---------------------------------------------
static void out(const char *line) {
  Serial.println(line);
  Serial0.println(line);
}

static void macStr(const uint8_t *m, char *buf) {
  sprintf(buf, "%02x:%02x:%02x:%02x:%02x:%02x", m[0], m[1], m[2], m[3], m[4], m[5]);
}

// ---- Radio ------------------------------------------------------------------------
static void onRecv(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  if (len < 2 || len > (int)sizeof(Incoming::data)) return;
  Incoming in;
  memcpy(in.mac, info->src_addr, 6);
  in.rssi = info->rx_ctrl ? info->rx_ctrl->rssi : 0;
  in.len = len;
  memcpy(in.data, data, len);
  xQueueSend(rxQueue, &in, 0);  // drop if full rather than block the Wi-Fi task
}

static volatile int sendResult = -1;  // -1 waiting, 0 delivered, 1 failed
static void onSent(const esp_now_send_info_t *, esp_now_send_status_t status) {
  sendResult = status == ESP_NOW_SEND_SUCCESS ? 0 : 1;
}

// Answer a DISCOVER, resending until the remote's radio confirms it (a remote whose radio
// is napping can miss a single reply). The peer is added only for this reply and removed
// again, so the 20-peer limit never applies to how many remotes we can receive from.
static bool replyHere(const uint8_t *mac) {
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, mac, 6);
  peer.channel = ESPNOW_CHANNEL;
  peer.ifidx = WIFI_IF_STA;
  if (!esp_now_is_peer_exist(mac)) esp_now_add_peer(&peer);
  uint8_t pkt[2] = {PKT_HERE, PROTO_VERSION};
  bool ok = false;
  for (int attempt = 0; attempt < 10 && !ok; attempt++) {
    sendResult = -1;
    if (esp_now_send(mac, pkt, sizeof(pkt)) == ESP_OK) {
      uint32_t start = millis();
      while (sendResult < 0 && millis() - start < 50) delay(1);
      ok = sendResult == 0;
    }
    if (!ok) delay(20);
  }
  esp_now_del_peer(mac);
  return ok;
}

static void handle(const Incoming &in) {
  char mac[18], line[96];
  macStr(in.mac, mac);
  uint8_t type = in.data[0];
  if (in.data[1] != PROTO_VERSION) return;

  if (type == PKT_DISCOVER) {
    snprintf(line, sizeof(line), "D %s", mac);
    out(line);
    bool ok = replyHere(in.mac);
    snprintf(line, sizeof(line), "H %s %s", mac, ok ? "delivered" : "failed");
    out(line);
  } else if (type == PKT_PRESS && in.len >= 11) {
    // [type, ver, boot, counter_lo, counter_hi, mask_lo, mask_hi, kind, held_lo, held_hi, ...]
    const uint8_t *d = in.data;
    uint16_t counter = d[3] | d[4] << 8;
    uint16_t mask = d[5] | d[6] << 8;
    uint16_t held = d[8] | d[9] << 8;
    snprintf(line, sizeof(line), "P %s %u %u %u %u %u %d", mac, d[2], counter, mask, d[7], held,
             in.rssi);
    out(line);
  }
}

static void announce() {
  uint8_t m[6];
  esp_wifi_get_mac(WIFI_IF_STA, m);
  char mac[18], line[48];
  macStr(m, mac);
  snprintf(line, sizeof(line), "R %s %d", mac, ESPNOW_CHANNEL);
  out(line);
}

void setup() {
  setCpuFrequencyMhz(80);  // half the default: less heat, and plenty for ESP-NOW
  Serial.begin(115200);
  Serial.setTxTimeoutMs(0);  // don't stall when the native USB port isn't the one plugged in
  Serial0.begin(115200);
  delay(300);

  rxQueue = xQueueCreate(64, sizeof(Incoming));

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();  // never join a network: the channel must stay fixed
#if LIMIT_TX_POWER
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
#endif
  esp_wifi_set_channel(ESPNOW_CHANNEL, WIFI_SECOND_CHAN_NONE);
  if (esp_now_init() != ESP_OK) {
    out("E esp_now_init failed");
    return;
  }
  esp_wifi_set_ps(WIFI_PS_NONE);  // the receiver must hear every press: never let the radio sleep
  esp_now_register_recv_cb(onRecv);
  esp_now_register_send_cb(onSent);
  announce();
}

void loop() {
  Incoming in;
  while (xQueueReceive(rxQueue, &in, 0) == pdTRUE) handle(in);

  static uint32_t lastAnnounce = 0;
  if (millis() - lastAnnounce > 5000) {
    lastAnnounce = millis();
    announce();
  }
  delay(1);
}
