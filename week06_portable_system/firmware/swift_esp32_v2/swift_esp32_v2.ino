// SWIFT slide imager: ESP32 firmware v2
// Moves the slide tray with a 28BYJ-48 stepper on a ULN2003 board (5 V),
// finds position zero with a limit switch and switches the LED.
// One text command per line over USB serial (115200 baud). Same commands as v1.
//
// Commands                    Reply when accepted     Reply when finished
//   HOME                      OK HOME                 DONE HOME pos=<steps>
//   MOVE <n>  (relative)      OK MOVE <n>             DONE MOVE pos=<steps>
//   GOTO <n>  (absolute)      OK GOTO <n>             DONE GOTO pos=<steps>
//   NEXT      (one pitch)     OK NEXT                 DONE NEXT pos=<steps>
//   PITCH <n> (set pitch)     OK PITCH <n>
//   SPEED <n> (steps/s)       OK SPEED <n>
//   LED <0-255> | ON | OFF    OK LED <duty>
//   STATUS                    STATUS pos=.. homed=.. moving=.. switch=.. led=..
//   STOP                      OK STOP                 (motion stops at once)
//   OFF                       OK OFF                  (coils off, homing lost)
// Errors start with ERR, for example ERR NOT_HOMED or ERR OUT_OF_RANGE.

#include <Arduino.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

// ---------------- wiring (ESP32 DevKit) ----------------
const int PIN_IN[4] = {25, 26, 27, 14};   // ULN2003 IN1..IN4
const int PIN_HOME  = 33;                 // switch COM -> GND, NO -> G33, pressed = LOW
const int PIN_LED   = 32;                 // PWM to the LED MOSFET module

// ---------------- motor ----------------
// 28BYJ-48 in half steps: 4096 steps per output-shaft turn.
// Set MOTOR_DIR to -1 if HOME turns away from the switch.
const int   MOTOR_DIR     = 1;
const long  STEPS_PER_REV = 4096;
const uint8_t HALF_STEP[8][4] = {
  {1, 0, 0, 0}, {1, 1, 0, 0}, {0, 1, 0, 0}, {0, 1, 1, 0},
  {0, 0, 1, 0}, {0, 0, 1, 1}, {0, 0, 0, 1}, {1, 0, 0, 1}};

// ---------------- travel (in steps) ----------------
// Set these once the rack and pinion are measured:
// MOVE 4096, measure the tray shift in mm, steps per mm = 4096 / shift.
const long  MAX_TRAVEL     = 3 * STEPS_PER_REV;          // soft limit
const long  HOME_CLEAR     = 200;                        // leave the switch after homing
const long  HOME_MAX_STEPS = MAX_TRAVEL + STEPS_PER_REV; // give up if no switch is found
const float HOME_FAST      = 500.0;                      // steps/s
const float HOME_SLOW      = 150.0;
const float V_START        = 150.0;
const float ACCEL          = 800.0;                      // steps/s^2
const float V_MIN          = 100.0, V_LIMIT = 1000.0;    // allowed SPEED range

// ---------------- state ----------------
enum Mode { IDLE, MOVING, HOME_SEEK, HOME_BACKOFF, HOME_FINE, HOME_LEAVE };
Mode  mode       = IDLE;
long  pos        = 0;         // current position in steps
long  target     = 0;
long  moveStart  = 0;
long  homeCount  = 0;
long  homeTotal  = 0;
bool  homed      = false;
float vMax       = 600.0;     // steps/s, about 9 rpm
long  pitch      = STEPS_PER_REV;
int   ledDuty    = 0;
int   phase      = 0;         // index in HALF_STEP
unsigned long lastStepUs = 0;
unsigned long stepGapUs  = 5000;
char  doneName[8] = "";

char lineBuf[48];
int  lineLen = 0;

bool switchPressed() {
  // three reads in a row must agree, filters contact bounce
  int low = 0;
  for (int i = 0; i < 3; i++) { if (digitalRead(PIN_HOME) == LOW) low++; delayMicroseconds(20); }
  return low == 3;
}

void setLed(int duty) {
  ledDuty = constrain(duty, 0, 255);
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(PIN_LED, ledDuty);         // core 3.x addresses the pin
#else
  ledcWrite(0, ledDuty);               // core 2.x addresses channel 0
#endif
}

void writeCoils(int p) {
  for (int i = 0; i < 4; i++) digitalWrite(PIN_IN[i], HALF_STEP[p][i]);
}

// The gearbox holds the tray without current, so coils are switched off
// whenever the motor stands still. This keeps the motor cool on USB power.
void coilsOff() {
  for (int i = 0; i < 4; i++) digitalWrite(PIN_IN[i], LOW);
}

void stepOnce(int dir) {
  phase = (phase + dir * MOTOR_DIR + 8) % 8;
  writeCoils(phase);
  pos += dir;
}

void finish(const char* name) {
  mode = IDLE;
  coilsOff();
  Serial.print("DONE "); Serial.print(name); Serial.print(" pos="); Serial.println(pos);
}

void fail(const char* reason) {
  mode = IDLE;
  coilsOff();
  Serial.print("ERR "); Serial.println(reason);
}

void startMove(long to, const char* name) {
  target = to;
  moveStart = pos;
  strncpy(doneName, name, sizeof(doneName) - 1);
  if (to == pos) { finish(name); return; }
  writeCoils(phase);                   // energise at the current phase, no jump
  mode = MOVING;
  stepGapUs = (unsigned long)(1e6 / V_START);
  lastStepUs = micros();
}

// speed for the next step of a move: ramps up from V_START and down before the target
float rampSpeed() {
  float done = fabs((float)(pos - moveStart));
  float left = fabs((float)(target - pos));
  float up   = sqrtf(V_START * V_START + 2.0f * ACCEL * done);
  float down = sqrtf(V_START * V_START + 2.0f * ACCEL * left);
  float v = up < down ? up : down;
  return v < vMax ? v : vMax;
}

void startHoming() {
  writeCoils(phase);
  homed = false;
  homeCount = 0;
  homeTotal = 0;
  // if the switch is already pressed, move off it first
  mode = switchPressed() ? HOME_BACKOFF : HOME_SEEK;
  lastStepUs = micros();
}

void runMotion() {
  unsigned long now = micros();
  switch (mode) {
    case MOVING: {
      if (now - lastStepUs < stepGapUs) return;
      lastStepUs = now;
      int dir = target > pos ? 1 : -1;
      // a hit on the switch outside homing means the position is lost
      if (dir < 0 && switchPressed()) { homed = false; fail("LIMIT_HIT"); return; }
      stepOnce(dir);
      if (pos == target) { finish(doneName); return; }
      stepGapUs = (unsigned long)(1e6 / rampSpeed());
      return;
    }
    case HOME_SEEK:            // towards the switch
      if (now - lastStepUs < (unsigned long)(1e6 / HOME_FAST)) return;
      lastStepUs = now;
      if (switchPressed()) { homeCount = 0; mode = HOME_BACKOFF; return; }
      if (++homeCount > HOME_MAX_STEPS) { fail("HOME_TIMEOUT"); return; }
      stepOnce(-1);
      return;
    case HOME_BACKOFF:         // away until the switch opens, plus a margin
      if (now - lastStepUs < (unsigned long)(1e6 / HOME_FAST)) return;
      lastStepUs = now;
      stepOnce(+1);
      if (++homeTotal > HOME_MAX_STEPS) { fail("SWITCH_STUCK"); return; }
      if (!switchPressed() && ++homeCount >= HOME_CLEAR) { homeCount = 0; mode = HOME_FINE; }
      return;
    case HOME_FINE:            // slow approach for a repeatable zero
      if (now - lastStepUs < (unsigned long)(1e6 / HOME_SLOW)) return;
      lastStepUs = now;
      if (switchPressed()) { pos = 0; homed = true; homeCount = 0; mode = HOME_LEAVE; return; }
      if (++homeCount > 4 * HOME_CLEAR) { fail("HOME_TIMEOUT"); return; }
      stepOnce(-1);
      return;
    case HOME_LEAVE:           // stop just off the switch
      if (now - lastStepUs < (unsigned long)(1e6 / HOME_SLOW)) return;
      lastStepUs = now;
      stepOnce(+1);
      if (pos >= HOME_CLEAR) finish("HOME");
      return;
    default:
      return;
  }
}

bool requireHomed() {
  if (!homed) { Serial.println("ERR NOT_HOMED"); return false; }
  if (mode != IDLE) { Serial.println("ERR BUSY"); return false; }
  return true;
}

void moveChecked(long to, const char* name, long arg) {
  if (to < 0 || to > MAX_TRAVEL) { Serial.println("ERR OUT_OF_RANGE"); return; }
  Serial.print("OK "); Serial.print(name); Serial.print(" "); Serial.println(arg);
  startMove(to, name);
}

void handleCommand(char* line) {
  for (char* p = line; *p; p++) *p = toupper(*p);
  char* cmd = strtok(line, " \t");
  char* arg = strtok(NULL, " \t");
  if (!cmd) return;
  long n = arg ? atol(arg) : 0;

  if (!strcmp(cmd, "STATUS")) {
    Serial.print("STATUS pos="); Serial.print(pos);
    Serial.print(" homed="); Serial.print(homed ? 1 : 0);
    Serial.print(" moving="); Serial.print(mode == IDLE ? 0 : 1);
    Serial.print(" switch="); Serial.print(switchPressed() ? 1 : 0);
    Serial.print(" led="); Serial.println(ledDuty);
  } else if (!strcmp(cmd, "STOP")) {
    mode = IDLE; coilsOff(); Serial.println("OK STOP");
  } else if (!strcmp(cmd, "HOME")) {
    if (mode != IDLE) { Serial.println("ERR BUSY"); return; }
    Serial.println("OK HOME"); startHoming();
  } else if (!strcmp(cmd, "MOVE")) {
    if (!arg) { Serial.println("ERR MISSING_ARG"); return; }
    if (requireHomed()) moveChecked(pos + n, "MOVE", n);
  } else if (!strcmp(cmd, "GOTO")) {
    if (!arg) { Serial.println("ERR MISSING_ARG"); return; }
    if (requireHomed()) moveChecked(n, "GOTO", n);
  } else if (!strcmp(cmd, "NEXT")) {
    if (requireHomed()) moveChecked(pos + pitch, "NEXT", pitch);
  } else if (!strcmp(cmd, "PITCH")) {
    if (n <= 0) { Serial.println("ERR BAD_VALUE"); return; }
    pitch = n; Serial.print("OK PITCH "); Serial.println(pitch);
  } else if (!strcmp(cmd, "SPEED")) {
    if (n < V_MIN || n > V_LIMIT) { Serial.println("ERR BAD_VALUE"); return; }
    vMax = n; Serial.print("OK SPEED "); Serial.println(n);
  } else if (!strcmp(cmd, "LED")) {
    if (!arg) { Serial.println("ERR MISSING_ARG"); return; }
    int duty = !strcmp(arg, "ON") ? 255 : !strcmp(arg, "OFF") ? 0 : (int)n;
    setLed(duty); Serial.print("OK LED "); Serial.println(ledDuty);
  } else if (!strcmp(cmd, "OFF")) {
    mode = IDLE; homed = false; coilsOff(); Serial.println("OK OFF");
  } else {
    Serial.println("ERR UNKNOWN");
  }
}

void readSerial() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r') continue;
    if (c == '\n') { lineBuf[lineLen] = 0; handleCommand(lineBuf); lineLen = 0; }
    else if (lineLen < (int)sizeof(lineBuf) - 1) lineBuf[lineLen++] = c;
  }
}

void setup() {
  Serial.begin(115200);
  for (int i = 0; i < 4; i++) pinMode(PIN_IN[i], OUTPUT);
  coilsOff();
  pinMode(PIN_HOME, INPUT_PULLUP);
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttach(PIN_LED, 5000, 8);        // 5 kHz, 8 bit
#else
  ledcSetup(0, 5000, 8); ledcAttachPin(PIN_LED, 0);
#endif
  setLed(0);
  Serial.println("READY SWIFT-ESP32 v2 (28BYJ-48)");
}

void loop() {
  readSerial();
  runMotion();
}
