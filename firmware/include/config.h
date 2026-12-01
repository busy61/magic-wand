#pragma once

#include <stdint.h>

constexpr uint16_t HUB_PORT = 5005;
constexpr uint16_t WAND_PORT = 5006;

constexpr int64_t SAMPLE_PERIOD_US = 10000;
constexpr int MAX_LAG_TICKS = 5;
constexpr uint32_t HUB_TIMEOUT_MS = 3000;
constexpr uint32_t BEACON_PERIOD_MS = 1000;
constexpr uint32_t WIFI_CONNECT_TIMEOUT_MS = 5000;

constexpr uint8_t PIN_LED = 2;
constexpr uint8_t PIN_VIB = 1;
constexpr uint8_t PIN_BAT = 8;
constexpr uint8_t PIN_BTN = 41;

constexpr uint16_t LED_COUNT = 3;
// Battery base boost tops out at 5 V / 300 mA; full-white LEDs plus motor and Wi-Fi TX may brown out.
constexpr uint8_t LED_MAX_BRIGHTNESS = 64;

constexpr const char* FW_VERSION = "0.1.0";
