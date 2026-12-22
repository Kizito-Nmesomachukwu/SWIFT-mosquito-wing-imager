// SWIFT: 28BYJ-48 + ULN2003 test on ESP32
// Wiring: IN1 -> G25, IN2 -> G26, IN3 -> G27, IN4 -> G14, VCC -> 5V (VIN), GND -> GND
// Expected: one turn forward, pause, one turn back, repeat.

#include <Stepper.h>

const int STEPS_PER_REV = 2048;                 // 28BYJ-48, full step
const int IN1 = 25, IN2 = 26, IN3 = 27, IN4 = 14;

Stepper motor(STEPS_PER_REV, IN1, IN3, IN2, IN4);  // library needs IN1, IN3, IN2, IN4

void setup() {
  Serial.begin(115200);
  motor.setSpeed(10);                           // rpm, keep <= 15
  Serial.println("stepper test ready");
}

void loop() {
  Serial.println("forward");
  motor.step(STEPS_PER_REV);
  delay(1000);

  Serial.println("back");
  motor.step(-STEPS_PER_REV);
  delay(1000);
}
