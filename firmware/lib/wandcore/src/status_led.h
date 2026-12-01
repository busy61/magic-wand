#pragma once

#include <stdint.h>

namespace wand {

constexpr uint32_t kStatusBlinkPeriodMs = 1000;
constexpr uint32_t kStatusBlinkOnMs = 100;

enum class StatusLed : uint8_t { HubOwned, WifiDown, SearchOn, SearchOff };

StatusLed statusLed(bool wifi_up, bool streaming, uint32_t now_ms);

}  // namespace wand
