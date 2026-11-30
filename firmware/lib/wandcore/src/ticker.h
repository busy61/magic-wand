#pragma once

#include <stdint.h>

namespace wand {

class Ticker {
 public:
  Ticker(int64_t period_us, int max_lag_ticks);
  void start(int64_t now_us);
  bool due(int64_t now_us);

 private:
  int64_t period_;
  int max_lag_;
  int64_t next_ = 0;
};

}  // namespace wand
