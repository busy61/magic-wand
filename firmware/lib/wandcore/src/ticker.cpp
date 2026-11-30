#include "ticker.h"

namespace wand {

Ticker::Ticker(int64_t period_us, int max_lag_ticks) : period_(period_us), max_lag_(max_lag_ticks) {}

void Ticker::start(int64_t now_us) { next_ = now_us + period_; }

bool Ticker::due(int64_t now_us) {
  if (now_us < next_) return false;
  // After a long stall (e.g. Wi-Fi reconnect) skip the backlog instead of bursting stale frames.
  if (now_us - next_ > max_lag_ * period_)
    next_ = now_us + period_;
  else
    next_ += period_;
  return true;
}

}  // namespace wand
