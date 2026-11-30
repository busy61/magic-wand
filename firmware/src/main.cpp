#include <M5Unified.h>

void setup() {
  M5.begin(M5.config());
  Serial.begin(115200);
}

void loop() {
  Serial.printf("board=%d imu=%d\n", (int)M5.getBoard(), (int)M5.Imu.isEnabled());
  delay(1000);
}
