// SWIFT slide imager: ESP32 firmware v4
// Moves the slide tray with a 28BYJ-48 stepper on a ULN2003 board (5 V),
// finds position zero with a limit switch, scans the slides on its own
// and switches the LED.
// Commands arrive as text over USB serial (115200 baud) or over Bluetooth LE
// (Nordic UART Service, device name SWIFT-ESP32). Replies go to both.
// The limit switch stops any move in either direction (ERR LIMIT_HIT).
//
// Commands                    Reply when accepted     Reply when finished
//   HOME                      OK HOME                 DONE HOME pos=<steps>
//   MOVE <n>  (relative)      OK MOVE <n>             DONE MOVE pos=<steps>
//   GOTO <n>  (absolute)      OK GOTO <n>             DONE GOTO pos=<steps>
//   NEXT      (one pitch)     OK NEXT                 DONE NEXT pos=<steps>
//   PITCH <n> (set pitch)     OK PITCH <n>
//   SPEED <n> (steps/s)       OK SPEED <n>
//   LED <0-255> | ON | OFF    OK LED <duty>
//   SCAN [n]  (n slides)      OK SCAN <n>             SLIDE <k>/<n> pos=.. at each slide,
//                                                     DONE SCAN pos=<steps> back at the start
//   DWELL <ms> (stop per slide) OK DWELL <ms>
//   PAUSE                     OK PAUSE pos=<steps>    (move or scan halts, nothing is lost)
//   RESUME                    OK RESUME               (continues where it stopped)
//   STATUS                    STATUS pos=.. homed=.. moving=.. paused=.. scan=<k>/<n> switch=.. led=..
//   STOP                      OK STOP                 (move and scan end at once)
//   OFF                       OK OFF                  (coils off, homing lost)
// SCAN homes first if needed, then stops at SCAN_START + k * pitch for DWELL ms each.
// Errors start with ERR, for example ERR NOT_HOMED or ERR OUT_OF_RANGE.

#include <Arduino.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>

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
bool  paused     = false;
unsigned long pausedAtMs = 0;

// automatic slide scan
enum ScanState { SCAN_OFF, SCAN_HOMING, SCAN_TO_SLIDE, SCAN_DWELL, SCAN_RETURN };
ScanState scan     = SCAN_OFF;
const long SCAN_START = HOME_CLEAR;   // first slide position, just off the switch
long  scanTotal    = 0;
long  scanIndex    = 0;               // 0-based slide being visited
unsigned long dwellMs    = 2000;      // stop at each slide
unsigned long dwellStart = 0;
unsigned long lastStepUs = 0;
unsigned long stepGapUs  = 5000;
char  doneName[8] = "";

void handleCommand(char* line);
struct LineReader {
  char buf[48];
  int  len = 0;
  void feed(char c) {
    if (c == '\r') return;
    if (c == '\n') { buf[len] = 0; if (len > 0) handleCommand(buf); len = 0; }
    else if (len < (int)sizeof(buf) - 1) buf[len++] = c;
  }
};
LineReader serialIn, bleIn;

// ---------------- Bluetooth LE (Nordic UART Service) ----------------
// Phone apps such as Bluefruit Connect (UART) or nRF Connect use this profile.
const char* BLE_NAME   = "SWIFT-ESP32";
#define NUS_SERVICE "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
#define NUS_RX      "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"   // phone -> ESP32
#define NUS_TX      "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"   // ESP32 -> phone
const int BLE_CHUNK = 20;                                    // payload of one notification

BLECharacteristic* txChar = nullptr;
volatile bool bleConnected = false;
QueueHandle_t bleRx;                                         // bytes from the BLE task to loop()

class ServerCallbacks : public BLEServerCallbacks {
  void onConnect(BLEServer* s) { bleConnected = true; }
  void onDisconnect(BLEServer* s) { bleConnected = false; s->startAdvertising(); }
};

class RxCallbacks : public BLECharacteristicCallbacks {
  void onWrite(BLECharacteristic* c) {
    auto v = c->getValue();                                  // std::string (core 2.x) or String (3.x)
    char last = 0;
    for (unsigned int i = 0; i < v.length(); i++) {
      char ch = v[i];
      xQueueSend(bleRx, &ch, 0);
      last = ch;
    }
    if (last != '\n') { char nl = '\n'; xQueueSend(bleRx, &nl, 0); }  // one write = one command
  }
};

void setupBle() {
  bleRx = xQueueCreate(256, sizeof(char));
  BLEDevice::init(BLE_NAME);
  BLEServer* server = BLEDevice::createServer();
  server->setCallbacks(new ServerCallbacks());
  BLEService* service = server->createService(NUS_SERVICE);
  txChar = service->createCharacteristic(NUS_TX, BLECharacteristic::PROPERTY_NOTIFY);
  txChar->addDescriptor(new BLE2902());
  BLECharacteristic* rx = service->createCharacteristic(
      NUS_RX, BLECharacteristic::PROPERTY_WRITE | BLECharacteristic::PROPERTY_WRITE_NR);
  rx->setCallbacks(new RxCallbacks());
  service->start();
  BLEAdvertising* adv = BLEDevice::getAdvertising();
  adv->addServiceUUID(NUS_SERVICE);
  adv->setScanResponse(true);
  BLEDevice::startAdvertising();
}

// one reply line, sent to USB serial and, if a phone is connected, over BLE
void say(const char* fmt, ...) {
  char line[96];
  va_list ap;
  va_start(ap, fmt);
  int n = vsnprintf(line, sizeof(line) - 1, fmt, ap);
  va_end(ap);
  if (n < 0) return;
  if (n > (int)sizeof(line) - 2) n = sizeof(line) - 2;
  Serial.println(line);
  if (!bleConnected || !txChar) return;
  line[n++] = '\n';
  for (int i = 0; i < n; i += BLE_CHUNK) {
    int len = (n - i < BLE_CHUNK) ? n - i : BLE_CHUNK;
    txChar->setValue((uint8_t*)line + i, len);
    txChar->notify();
    delay(4);
  }
}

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
  if (scan == SCAN_OFF) say("DONE %s pos=%ld", name, pos);   // during a scan, runScan() reports
}

void fail(const char* reason) {
  mode = IDLE;
  coilsOff();
  scan = SCAN_OFF;
  paused = false;
  say("ERR %s", reason);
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
  if (paused) return;
  unsigned long now = micros();
  switch (mode) {
    case MOVING: {
      if (now - lastStepUs < stepGapUs) return;
      lastStepUs = now;
      int dir = target > pos ? 1 : -1;
      // a hit on the switch outside homing stops the move; the position is lost
      if (switchPressed()) { homed = false; fail("LIMIT_HIT"); return; }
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

void startSlide() {
  scan = SCAN_TO_SLIDE;
  startMove(SCAN_START + scanIndex * pitch, "SLIDE");
}

// steps the scan forward each time the motor has come to rest
void runScan() {
  if (scan == SCAN_OFF || paused || mode != IDLE) return;
  switch (scan) {
    case SCAN_HOMING:
      say("HOMED pos=%ld", pos);
      scanIndex = 0;
      startSlide();
      return;
    case SCAN_TO_SLIDE:
      say("SLIDE %ld/%ld pos=%ld", scanIndex + 1, scanTotal, pos);
      dwellStart = millis();
      scan = SCAN_DWELL;
      return;
    case SCAN_DWELL:
      if (millis() - dwellStart < dwellMs) return;
      if (++scanIndex < scanTotal) { startSlide(); return; }
      scan = SCAN_RETURN;
      startMove(SCAN_START, "SCAN");
      return;
    case SCAN_RETURN:
      scan = SCAN_OFF;
      say("DONE SCAN pos=%ld", pos);
      return;
    default:
      return;
  }
}

bool requireHomed() {
  if (!homed) { say("ERR NOT_HOMED"); return false; }
  if (mode != IDLE || scan != SCAN_OFF) { say("ERR BUSY"); return false; }
  return true;
}

void moveChecked(long to, const char* name, long arg) {
  if (to < 0 || to > MAX_TRAVEL) { say("ERR OUT_OF_RANGE"); return; }
  say("OK %s %ld", name, arg);
  startMove(to, name);
}

void handleCommand(char* line) {
  for (char* p = line; *p; p++) *p = toupper(*p);
  char* cmd = strtok(line, " \t");
  char* arg = strtok(NULL, " \t");
  if (!cmd) return;
  long n = arg ? atol(arg) : 0;

  if (!strcmp(cmd, "STATUS")) {
    say("STATUS pos=%ld homed=%d moving=%d paused=%d scan=%ld/%ld switch=%d led=%d",
        pos, homed ? 1 : 0, mode == IDLE ? 0 : 1, paused ? 1 : 0,
        scan == SCAN_OFF ? 0 : scanIndex + 1, scan == SCAN_OFF ? 0 : scanTotal,
        switchPressed() ? 1 : 0, ledDuty);
  } else if (!strcmp(cmd, "STOP")) {
    mode = IDLE; scan = SCAN_OFF; paused = false; coilsOff(); say("OK STOP");
  } else if (!strcmp(cmd, "HOME")) {
    if (mode != IDLE || scan != SCAN_OFF) { say("ERR BUSY"); return; }
    paused = false;
    say("OK HOME"); startHoming();
  } else if (!strcmp(cmd, "MOVE")) {
    if (!arg) { say("ERR MISSING_ARG"); return; }
    if (requireHomed()) moveChecked(pos + n, "MOVE", n);
  } else if (!strcmp(cmd, "GOTO")) {
    if (!arg) { say("ERR MISSING_ARG"); return; }
    if (requireHomed()) moveChecked(n, "GOTO", n);
  } else if (!strcmp(cmd, "NEXT")) {
    if (requireHomed()) moveChecked(pos + pitch, "NEXT", pitch);
  } else if (!strcmp(cmd, "PITCH")) {
    if (n <= 0) { say("ERR BAD_VALUE"); return; }
    if (scan != SCAN_OFF) { say("ERR BUSY"); return; }
    pitch = n; say("OK PITCH %ld", pitch);
  } else if (!strcmp(cmd, "SCAN")) {
    if (mode != IDLE || scan != SCAN_OFF) { say("ERR BUSY"); return; }
    long maxSlides = (MAX_TRAVEL - SCAN_START) / pitch + 1;
    long count = arg ? n : maxSlides;
    if (count < 1 || count > maxSlides) { say("ERR OUT_OF_RANGE"); return; }
    scanTotal = count;
    scanIndex = 0;
    paused = false;
    say("OK SCAN %ld", count);
    if (homed) startSlide();
    else { scan = SCAN_HOMING; startHoming(); }
  } else if (!strcmp(cmd, "DWELL")) {
    if (!arg || n < 0 || n > 600000) { say("ERR BAD_VALUE"); return; }
    dwellMs = n; say("OK DWELL %ld", n);
  } else if (!strcmp(cmd, "PAUSE")) {
    if (paused) { say("ERR ALREADY_PAUSED"); return; }
    if (mode == IDLE && scan == SCAN_OFF) { say("ERR NOT_RUNNING"); return; }
    paused = true;
    pausedAtMs = millis();
    coilsOff();
    say("OK PAUSE pos=%ld", pos);
  } else if (!strcmp(cmd, "RESUME")) {
    if (!paused) { say("ERR NOT_PAUSED"); return; }
    paused = false;
    if (scan == SCAN_DWELL) dwellStart += millis() - pausedAtMs;   // the stop keeps its full length
    if (mode != IDLE) {
      writeCoils(phase);
      if (mode == MOVING) { moveStart = pos; stepGapUs = (unsigned long)(1e6 / V_START); }
      lastStepUs = micros();
    }
    say("OK RESUME");
  } else if (!strcmp(cmd, "SPEED")) {
    if (n < V_MIN || n > V_LIMIT) { say("ERR BAD_VALUE"); return; }
    vMax = n; say("OK SPEED %ld", n);
  } else if (!strcmp(cmd, "LED")) {
    if (!arg) { say("ERR MISSING_ARG"); return; }
    int duty = !strcmp(arg, "ON") ? 255 : !strcmp(arg, "OFF") ? 0 : (int)n;
    setLed(duty); say("OK LED %d", ledDuty);
  } else if (!strcmp(cmd, "OFF")) {
    mode = IDLE; scan = SCAN_OFF; paused = false; homed = false; coilsOff(); say("OK OFF");
  } else {
    say("ERR UNKNOWN");
  }
}

void readInputs() {
  while (Serial.available() > 0) serialIn.feed((char)Serial.read());
  char c;
  while (xQueueReceive(bleRx, &c, 0) == pdTRUE) bleIn.feed(c);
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
  setupBle();
  say("READY SWIFT-ESP32 v4 (28BYJ-48, BLE %s)", BLE_NAME);
}

void loop() {
  readInputs();
  runMotion();
  runScan();
}
