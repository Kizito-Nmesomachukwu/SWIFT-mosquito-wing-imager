// SWIFT: limit switch test on ESP32 (no motor movement)
// Wiring: switch C/COM -> GND, switch NO -> G33, NC unused
// Expected: "RELEASED" at start, "PRESSED" when the lever is pushed, "RELEASED" when let go.

const int SWITCH_PIN = 33;
const unsigned long DEBOUNCE_MS = 30;

int lastStable = HIGH;
int lastRead = HIGH;
unsigned long lastChange = 0;
unsigned long presses = 0;

void setup() {
  Serial.begin(115200);
  pinMode(SWITCH_PIN, INPUT_PULLUP);           // LOW = pressed
  delay(200);
  lastStable = lastRead = digitalRead(SWITCH_PIN);
  Serial.println("switch test ready");
  Serial.println(lastStable == LOW ? "PRESSED" : "RELEASED");
}

void loop() {
  int r = digitalRead(SWITCH_PIN);
  if (r != lastRead) {
    lastRead = r;
    lastChange = millis();
  }
  if (r != lastStable && millis() - lastChange >= DEBOUNCE_MS) {
    lastStable = r;
    if (r == LOW) {
      presses++;
      Serial.print("PRESSED   count=");
      Serial.println(presses);
    } else {
      Serial.println("RELEASED");
    }
  }
}
