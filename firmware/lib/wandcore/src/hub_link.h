#pragma once

#include <stdint.h>

namespace wand {

class HubLink {
 public:
  explicit HubLink(uint32_t timeout_ms);
  void onCommand(uint32_t now_ms, uint32_t hub_ip);
  void tick(uint32_t now_ms);
  bool streaming() const { return hub_ip_ != 0; }
  uint32_t hubIp() const { return hub_ip_; }

 private:
  uint32_t timeout_ms_;
  uint32_t last_ms_ = 0;
  uint32_t hub_ip_ = 0;
};

}  // namespace wand
