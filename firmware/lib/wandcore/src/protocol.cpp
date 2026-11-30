#include "protocol.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

namespace wand {
namespace {

size_t finish(int n, size_t cap) {
  if (n < 0 || static_cast<size_t>(n) >= cap) return 0;
  return static_cast<size_t>(n);
}

// Digits only: strtol alone would also accept leading spaces and a sign.
bool parseUint(const char* begin, const char* end, long* out) {
  if (begin == end) return false;
  for (const char* p = begin; p < end; ++p) {
    if (*p < '0' || *p > '9') return false;
  }
  char* stop = nullptr;
  *out = strtol(begin, &stop, 10);
  return stop == end;
}

bool startsWith(const char* s, const char* prefix) { return strncmp(s, prefix, strlen(prefix)) == 0; }

Command parseLed(const char* args) {
  Command c;
  long v[3];
  const char* p = args;
  for (int i = 0; i < 3; ++i) {
    const char* comma = strchr(p, ',');
    const char* end = comma ? comma : p + strlen(p);
    if ((i < 2) != (comma != nullptr)) return c;
    if (!parseUint(p, end, &v[i]) || v[i] > 255) return c;
    p = end + 1;
  }
  c.type = CmdType::Led;
  c.r = static_cast<uint8_t>(v[0]);
  c.g = static_cast<uint8_t>(v[1]);
  c.b = static_cast<uint8_t>(v[2]);
  return c;
}

Command parseVib(const char* args) {
  Command c;
  long ms;
  if (!parseUint(args, args + strlen(args), &ms)) return c;
  c.type = CmdType::Vib;
  c.vib_ms = static_cast<uint16_t>(ms > kVibMaxMs ? kVibMaxMs : ms);
  return c;
}

Command parseTxt(const char* args) {
  Command c;
  c.type = CmdType::Txt;
  strncpy(c.text, args, kTxtMax);
  c.text[kTxtMax] = '\0';
  return c;
}

}  // namespace

size_t formatData(char* buf, size_t cap, const Sample& s) {
  int n = snprintf(buf, cap, "D,%lu,%lld,%.4f,%.4f,%.4f,%.3f,%.3f,%.3f,%.1f,%.1f,%.1f,%d,%d\n",
                   static_cast<unsigned long>(s.seq), static_cast<long long>(s.t_us), s.ax, s.ay, s.az, s.gx, s.gy,
                   s.gz, s.mx, s.my, s.mz, s.mag_new ? 1 : 0, s.btn ? 1 : 0);
  return finish(n, cap);
}

size_t formatStatus(char* buf, size_t cap, const char* id, const char* fw, int bat_mV, int rssi_dBm, const char* ip) {
  return finish(snprintf(buf, cap, "S,%s,%s,%d,%d,%s\n", id, fw, bat_mV, rssi_dBm, ip), cap);
}

size_t formatHello(char* buf, size_t cap, const char* id, const char* fw, const char* ip) {
  return finish(snprintf(buf, cap, "HELLO,%s,%s,%s\n", id, fw, ip), cap);
}

Command parseCommand(const char* data, size_t len) {
  char line[64];
  if (data == nullptr) return Command{};
  if (len >= sizeof line) {
    if (len < 4 || strncmp(data, "TXT,", 4) != 0) return Command{};
    len = 4 + kTxtMax;
  }
  memcpy(line, data, len);
  line[len] = '\0';
  len = strlen(line);
  if (len > 0 && line[len - 1] == '\n') line[--len] = '\0';
  if (len > 0 && line[len - 1] == '\r') line[--len] = '\0';

  if (strcmp(line, "PING") == 0) {
    Command c;
    c.type = CmdType::Ping;
    return c;
  }
  if (startsWith(line, "LED,")) return parseLed(line + 4);
  if (startsWith(line, "VIB,")) return parseVib(line + 4);
  if (startsWith(line, "TXT,")) return parseTxt(line + 4);
  return Command{};
}

}  // namespace wand
