#include "status_led.h"

namespace wand {

StatusLed statusLed(bool wifi_up, bool streaming, uint32_t now_ms) {
  if (!wifi_up) return StatusLed::WifiDown;
  if (streaming) return StatusLed::HubOwned;
  return now_ms % kStatusBlinkPeriodMs < kStatusBlinkOnMs ? StatusLed::SearchOn : StatusLed::SearchOff;
}

}  // namespace wand
