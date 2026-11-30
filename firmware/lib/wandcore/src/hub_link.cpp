#include "hub_link.h"

namespace wand {

HubLink::HubLink(uint32_t timeout_ms) : timeout_ms_(timeout_ms) {}

void HubLink::onCommand(uint32_t now_ms, uint32_t hub_ip) {
  last_ms_ = now_ms;
  hub_ip_ = hub_ip;
}

void HubLink::tick(uint32_t now_ms) {
  // Unsigned subtraction keeps this right across the 49-day millis() wrap.
  if (hub_ip_ != 0 && now_ms - last_ms_ >= timeout_ms_) hub_ip_ = 0;
}

}  // namespace wand
