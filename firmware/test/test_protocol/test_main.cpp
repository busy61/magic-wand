#include <string.h>
#include <string>
#include <unity.h>

#include "protocol.h"

using wand::CmdType;
using wand::Command;
using wand::parseCommand;

static Command parse(const char* s) { return parseCommand(s, strlen(s)); }

void setUp() {}
void tearDown() {}

void test_format_data() {
  wand::Sample s{42, 1234567890123LL, 0.0123f, -0.5f, 1.0f, 1.25f, -250.0f, 0.0f, 12.3f, -5.0f, 40.0f, true, false};
  char buf[160];
  size_t n = wand::formatData(buf, sizeof buf, s);
  TEST_ASSERT_EQUAL_STRING("D,42,1234567890123,0.0123,-0.5000,1.0000,1.250,-250.000,0.000,12.3,-5.0,40.0,1,0\n", buf);
  TEST_ASSERT_EQUAL(strlen(buf), n);
}

void test_format_status() {
  char buf[96];
  size_t n = wand::formatStatus(buf, sizeof buf, "wand-a1b2c3", "0.1.0", 3987, -61, "192.168.1.23");
  TEST_ASSERT_EQUAL_STRING("S,wand-a1b2c3,0.1.0,3987,-61,192.168.1.23\n", buf);
  TEST_ASSERT_EQUAL(strlen(buf), n);
}

void test_format_hello() {
  char buf[96];
  size_t n = wand::formatHello(buf, sizeof buf, "wand-a1b2c3", "0.1.0", "192.168.1.23");
  TEST_ASSERT_EQUAL_STRING("HELLO,wand-a1b2c3,0.1.0,192.168.1.23\n", buf);
  TEST_ASSERT_EQUAL(strlen(buf), n);
}

void test_format_too_small_returns_zero() {
  char buf[16];
  memset(buf, 'Z', sizeof buf);
  TEST_ASSERT_EQUAL(0, wand::formatHello(buf, 10, "wand-a1b2c3", "0.1.0", "192.168.1.23"));
  for (size_t i = 10; i < sizeof buf; ++i) TEST_ASSERT_EQUAL_CHAR('Z', buf[i]);
}

void test_parse_ping() {
  TEST_ASSERT_TRUE(parse("PING").type == CmdType::Ping);
  TEST_ASSERT_TRUE(parse("PING\n").type == CmdType::Ping);
  TEST_ASSERT_TRUE(parse("PING\r\n").type == CmdType::Ping);
  TEST_ASSERT_TRUE(parseCommand("PINGXYZ", 4).type == CmdType::Ping);
}

void test_parse_led() {
  Command c = parse("LED,255,0,128");
  TEST_ASSERT_TRUE(c.type == CmdType::Led);
  TEST_ASSERT_EQUAL_UINT8(255, c.r);
  TEST_ASSERT_EQUAL_UINT8(0, c.g);
  TEST_ASSERT_EQUAL_UINT8(128, c.b);
}

void test_parse_led_invalid() {
  const char* bad[] = {"LED,256,0,0", "LED,1,2", "LED,1,2,3,4", "LED,a,0,0", "LED,-1,0,0", "LED,,0,0"};
  for (const char* s : bad) TEST_ASSERT_TRUE_MESSAGE(parse(s).type == CmdType::Invalid, s);
}

void test_parse_vib() {
  Command c = parse("VIB,150");
  TEST_ASSERT_TRUE(c.type == CmdType::Vib);
  TEST_ASSERT_EQUAL_UINT16(150, c.vib_ms);
  c = parse("VIB,0");
  TEST_ASSERT_TRUE(c.type == CmdType::Vib);
  TEST_ASSERT_EQUAL_UINT16(0, c.vib_ms);
  c = parse("VIB,5000");
  TEST_ASSERT_TRUE(c.type == CmdType::Vib);
  TEST_ASSERT_EQUAL_UINT16(2000, c.vib_ms);
}

void test_parse_vib_invalid() {
  const char* bad[] = {"VIB,-5", "VIB,", "VIB,12x"};
  for (const char* s : bad) TEST_ASSERT_TRUE_MESSAGE(parse(s).type == CmdType::Invalid, s);
}

void test_parse_txt() {
  Command c = parse("TXT,Lights on");
  TEST_ASSERT_TRUE(c.type == CmdType::Txt);
  TEST_ASSERT_EQUAL_STRING("Lights on", c.text);
  TEST_ASSERT_EQUAL_STRING("a,b", parse("TXT,a,b").text);
  c = parse("TXT,");
  TEST_ASSERT_TRUE(c.type == CmdType::Txt);
  TEST_ASSERT_EQUAL_STRING("", c.text);
  std::string longTxt = "TXT," + std::string(30, 'x');
  TEST_ASSERT_EQUAL_STRING(std::string(20, 'x').c_str(), parse(longTxt.c_str()).text);
}

void test_parse_txt_oversize_packet_truncates() {
  std::string pkt = "TXT," + std::string(100, 'y') + "\n";
  Command c = parseCommand(pkt.c_str(), 64);
  TEST_ASSERT_TRUE(c.type == CmdType::Txt);
  TEST_ASSERT_EQUAL_STRING(std::string(20, 'y').c_str(), c.text);
  c = parseCommand(pkt.c_str(), pkt.size());
  TEST_ASSERT_TRUE(c.type == CmdType::Txt);
  TEST_ASSERT_EQUAL_STRING(std::string(20, 'y').c_str(), c.text);
}

void test_parse_garbage() {
  TEST_ASSERT_TRUE(parse("").type == CmdType::Invalid);
  TEST_ASSERT_TRUE(parse("HELLO").type == CmdType::Invalid);
  TEST_ASSERT_TRUE(parse("ping").type == CmdType::Invalid);
  std::string huge = "LED,1,1,1" + std::string(191, '1');
  TEST_ASSERT_TRUE(parse(huge.c_str()).type == CmdType::Invalid);
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_format_data);
  RUN_TEST(test_format_status);
  RUN_TEST(test_format_hello);
  RUN_TEST(test_format_too_small_returns_zero);
  RUN_TEST(test_parse_ping);
  RUN_TEST(test_parse_led);
  RUN_TEST(test_parse_led_invalid);
  RUN_TEST(test_parse_vib);
  RUN_TEST(test_parse_vib_invalid);
  RUN_TEST(test_parse_txt);
  RUN_TEST(test_parse_txt_oversize_packet_truncates);
  RUN_TEST(test_parse_garbage);
  return UNITY_END();
}
