#include <Adafruit_NeoPixel.h>
#include <M5Unified.h>
#include <WiFi.h>
#include <WiFiMulti.h>
#include <WiFiUdp.h>
#include <esp_timer.h>
#include <string.h>

#include "config.h"
#include "hub_link.h"
#include "protocol.h"
#include "secrets.h"
#include "status_led.h"
#include "ticker.h"

namespace {

WiFiMulti wifiMulti;
WiFiUDP udp;
Adafruit_NeoPixel strip(LED_COUNT, PIN_LED, NEO_GRB + NEO_KHZ800);
wand::HubLink hubLink(HUB_TIMEOUT_MS);
wand::Ticker ticker(SAMPLE_PERIOD_US, MAX_LAG_TICKS);

char wandId[16];
IPAddress hubHost;
bool hubHostSet = false;
bool imuOk = false;
uint32_t seq = 0;
bool vibOn = false;
uint32_t vibUntilMs = 0;
uint32_t lastBeaconMs = 0;
int batMv = 0;
bool wasStreaming = false;
wand::StatusLed shownStatus = wand::StatusLed::HubOwned;

void send(const IPAddress& ip, const char* buf, size_t n) {
  if (n == 0) return;
  udp.beginPacket(ip, HUB_PORT);
  udp.write(reinterpret_cast<const uint8_t*>(buf), n);
  udp.endPacket();
}

void setVib(bool on) {
  digitalWrite(PIN_VIB, on ? HIGH : LOW);
  vibOn = on;
}

void setLed(uint8_t r, uint8_t g, uint8_t b) {
  strip.fill(strip.Color(r, g, b));
  strip.show();
}

void showStatus(wand::StatusLed s) {
  if (s == shownStatus) return;
  shownStatus = s;
  switch (s) {
    case wand::StatusLed::WifiDown:
      setLed(40, 15, 0);
      break;
    case wand::StatusLed::SearchOn:
      setLed(0, 0, 40);
      break;
    default:
      setLed(0, 0, 0);
      break;
  }
}

void applyCommand(const wand::Command& c) {
  switch (c.type) {
    case wand::CmdType::Led:
      setLed(c.r, c.g, c.b);
      break;
    case wand::CmdType::Vib:
      setVib(c.vib_ms > 0);
      vibUntilMs = millis() + c.vib_ms;
      break;
    default:
      break;
  }
}

void receiveCommands() {
  while (udp.parsePacket() > 0) {
    char buf[64];
    int n = udp.read(reinterpret_cast<uint8_t*>(buf), sizeof buf);
    // parsePacket() returns 0 while a datagram is partly unread, so one oversize packet would block every later command.
    udp.clear();
    if (n <= 0) continue;
    wand::Command c = wand::parseCommand(buf, static_cast<size_t>(n));
    if (c.type == wand::CmdType::Invalid) continue;
    // Clear the status blink before the hub's first command, or a later status update would overwrite its LED.
    if (!hubLink.streaming()) showStatus(wand::StatusLed::HubOwned);
    hubLink.onCommand(millis(), static_cast<uint32_t>(udp.remoteIP()));
    applyCommand(c);
  }
}

void handleLinkDrop() {
  bool streaming = hubLink.streaming();
  if (wasStreaming && !streaming) {
    showStatus(wand::StatusLed::SearchOff);
    setVib(false);
    Serial.println("hub lost, searching");
  } else if (!wasStreaming && streaming) {
    Serial.printf("hub=%s\n", IPAddress(hubLink.hubIp()).toString().c_str());
  }
  wasStreaming = streaming;
}

void sampleAndSend() {
  M5.update();
  // M5Unified 0.3.1 maps no button for AtomS3R-Ext (M5Unified.inl:3082-3089); feed G41 in to keep its debounce.
  M5.BtnA.setRawState(millis(), digitalRead(PIN_BTN) == LOW);
  if (!hubLink.streaming()) return;
  auto mask = M5.Imu.update();
  m5::imu_data_t d;
  M5.Imu.getImuData(&d);
  wand::Sample s{seq++,      esp_timer_get_time(), d.accel.x, d.accel.y, d.accel.z,
                 d.gyro.x,   d.gyro.y,             d.gyro.z,  d.mag.x,   d.mag.y,
                 d.mag.z,    (mask & m5::IMU_Class::sensor_mask_mag) != 0,
                 M5.BtnA.isPressed()};
  char buf[160];
  send(IPAddress(hubLink.hubIp()), buf, wand::formatData(buf, sizeof buf, s));
}

void beacon(uint32_t now) {
  if (now - lastBeaconMs < BEACON_PERIOD_MS) return;
  lastBeaconMs = now;
  batMv = analogReadMilliVolts(PIN_BAT) * 2;
  String ip = WiFi.localIP().toString();
  char buf[96];
  if (hubLink.streaming()) {
    send(IPAddress(hubLink.hubIp()), buf,
         wand::formatStatus(buf, sizeof buf, wandId, FW_VERSION, batMv, WiFi.RSSI(), ip.c_str()));
    return;
  }
  size_t n = wand::formatHello(buf, sizeof buf, wandId, FW_VERSION, ip.c_str());
  send(IPAddress(255, 255, 255, 255), buf, n);
  if (hubHostSet) send(hubHost, buf, n);
}

void stopVibIfDue() {
  if (vibOn && static_cast<int32_t>(millis() - vibUntilMs) >= 0) setVib(false);
}

}  // namespace

void setup() {
  M5.begin(M5.config());
  Serial.begin(115200);
  imuOk = M5.Imu.isEnabled();
  Serial.printf("board=%d (AtomS3RExt=%d) imu=%d\n", static_cast<int>(M5.getBoard()),
                static_cast<int>(m5::board_t::board_M5AtomS3RExt), imuOk ? 1 : 0);

  pinMode(PIN_BTN, INPUT_PULLUP);

  pinMode(PIN_VIB, OUTPUT);
  setVib(false);
  strip.begin();
  strip.setBrightness(LED_MAX_BRIGHTNESS);
  setLed(0, 0, 0);

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  uint8_t mac[6];
  WiFi.macAddress(mac);
  snprintf(wandId, sizeof wandId, "wand-%02x%02x%02x", mac[3], mac[4], mac[5]);
  wifiMulti.addAP(WIFI_SSID_1, WIFI_PASS_1);
  if (strlen(WIFI_SSID_2) > 0) wifiMulti.addAP(WIFI_SSID_2, WIFI_PASS_2);
  hubHostSet = strlen(HUB_HOST) > 0 && hubHost.fromString(HUB_HOST);

  udp.begin(WAND_PORT);
}

void loop() {
  uint32_t now = millis();
  hubLink.tick(now);
  handleLinkDrop();

  if (WiFi.status() != WL_CONNECTED) {
    setVib(false);
    showStatus(wand::statusLed(false, hubLink.streaming(), now));
    wifiMulti.run(WIFI_CONNECT_TIMEOUT_MS);
    if (WiFi.status() == WL_CONNECTED) {
      Serial.printf("%s ip=%s\n", wandId, WiFi.localIP().toString().c_str());
      ticker.start(esp_timer_get_time());
    }
    return;
  }

  receiveCommands();
  hubLink.tick(millis());
  handleLinkDrop();
  if (ticker.due(esp_timer_get_time())) sampleAndSend();
  beacon(millis());
  stopVibIfDue();
  showStatus(wand::statusLed(true, hubLink.streaming(), millis()));
  // Without a yield core 1 spins flat out between 10 ms ticks and drains the 200 mAh battery; FreeRTOS tick is 1 ms.
  delay(1);
}
