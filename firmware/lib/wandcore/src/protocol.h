#pragma once

#include <stddef.h>
#include <stdint.h>

namespace wand {

constexpr size_t kTxtMax = 20;
constexpr uint16_t kVibMaxMs = 2000;

struct Sample {
  uint32_t seq;
  int64_t t_us;
  float ax, ay, az, gx, gy, gz, mx, my, mz;
  bool mag_new, btn;
};

enum class CmdType { Invalid, Ping, Led, Vib, Txt };

struct Command {
  CmdType type = CmdType::Invalid;
  uint8_t r = 0, g = 0, b = 0;
  uint16_t vib_ms = 0;
  char text[kTxtMax + 1] = {};
};

// Return bytes written including the trailing '\n' (not the NUL); 0 if cap is too small.
size_t formatData(char* buf, size_t cap, const Sample& s);
size_t formatStatus(char* buf, size_t cap, const char* id, const char* fw, int bat_mV, int rssi_dBm, const char* ip);
size_t formatHello(char* buf, size_t cap, const char* id, const char* fw, const char* ip);

// data need not be NUL-terminated; a trailing "\n" or "\r\n" is ignored.
Command parseCommand(const char* data, size_t len);

}  // namespace wand
