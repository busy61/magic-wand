#include <unity.h>

#include "hub_link.h"
#include "status_led.h"
#include "ticker.h"

static constexpr uint32_t kHubA = 0x1701A8C0u;
static constexpr uint32_t kHubB = 0x2A01A8C0u;

void setUp() {}
void tearDown() {}

void test_link_starts_searching() {
  wand::HubLink link(3000);
  TEST_ASSERT_FALSE(link.streaming());
  TEST_ASSERT_EQUAL_UINT32(0, link.hubIp());
}

void test_link_streams_after_command() {
  wand::HubLink link(3000);
  link.onCommand(1000, kHubA);
  TEST_ASSERT_TRUE(link.streaming());
  TEST_ASSERT_EQUAL_UINT32(kHubA, link.hubIp());
}

void test_link_times_out() {
  wand::HubLink link(3000);
  link.onCommand(1000, kHubA);
  link.tick(3999);
  TEST_ASSERT_TRUE(link.streaming());
  link.tick(4000);
  TEST_ASSERT_FALSE(link.streaming());
  TEST_ASSERT_EQUAL_UINT32(0, link.hubIp());
}

void test_link_switches_hub() {
  wand::HubLink link(3000);
  link.onCommand(1000, kHubA);
  link.onCommand(2000, kHubB);
  TEST_ASSERT_TRUE(link.streaming());
  TEST_ASSERT_EQUAL_UINT32(kHubB, link.hubIp());
}

void test_link_survives_millis_wrap() {
  wand::HubLink link(3000);
  link.onCommand(0xFFFFFF00u, kHubA);
  link.tick(0x100u);
  TEST_ASSERT_TRUE(link.streaming());
}

void test_ticker_fires_once_per_period() {
  wand::Ticker t(10000, 5);
  t.start(0);
  TEST_ASSERT_FALSE(t.due(9999));
  TEST_ASSERT_TRUE(t.due(10000));
  TEST_ASSERT_FALSE(t.due(10000));
  TEST_ASSERT_TRUE(t.due(20000));
}

void test_ticker_catches_up_small_lag() {
  wand::Ticker t(10000, 5);
  t.start(0);
  int fired = 0;
  while (fired < 10 && t.due(35000)) ++fired;
  TEST_ASSERT_EQUAL(3, fired);
}

void test_ticker_resyncs_after_long_stall() {
  wand::Ticker t(10000, 5);
  t.start(0);
  TEST_ASSERT_TRUE(t.due(100000));
  TEST_ASSERT_FALSE(t.due(100000));
  TEST_ASSERT_TRUE(t.due(110000));
}

void test_status_wifi_down_wins() {
  TEST_ASSERT_TRUE(wand::StatusLed::WifiDown == wand::statusLed(false, false, 0));
  TEST_ASSERT_TRUE(wand::StatusLed::WifiDown == wand::statusLed(false, true, 0));
}

void test_status_streaming_leaves_led_to_hub() {
  TEST_ASSERT_TRUE(wand::StatusLed::HubOwned == wand::statusLed(true, true, 50));
}

void test_status_searching_blinks_100ms_each_second() {
  TEST_ASSERT_TRUE(wand::StatusLed::SearchOn == wand::statusLed(true, false, 0));
  TEST_ASSERT_TRUE(wand::StatusLed::SearchOn == wand::statusLed(true, false, 99));
  TEST_ASSERT_TRUE(wand::StatusLed::SearchOff == wand::statusLed(true, false, 100));
  TEST_ASSERT_TRUE(wand::StatusLed::SearchOff == wand::statusLed(true, false, 999));
  TEST_ASSERT_TRUE(wand::StatusLed::SearchOn == wand::statusLed(true, false, 1000));
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_link_starts_searching);
  RUN_TEST(test_link_streams_after_command);
  RUN_TEST(test_link_times_out);
  RUN_TEST(test_link_switches_hub);
  RUN_TEST(test_link_survives_millis_wrap);
  RUN_TEST(test_ticker_fires_once_per_period);
  RUN_TEST(test_ticker_catches_up_small_lag);
  RUN_TEST(test_ticker_resyncs_after_long_stall);
  RUN_TEST(test_status_wifi_down_wins);
  RUN_TEST(test_status_streaming_leaves_led_to_hub);
  RUN_TEST(test_status_searching_blinks_100ms_each_second);
  return UNITY_END();
}
