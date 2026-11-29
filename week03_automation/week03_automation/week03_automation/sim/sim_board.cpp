// Runs the real firmware (swift_esp32.ino) on a computer with a simulated tray and switch.
// Build: g++ -O2 -I sim -x c++ firmware/swift_esp32/swift_esp32.ino -x c++ sim/sim_board.cpp -o sim/swift_board_sim
#include "Arduino.h"
#include <chrono>
#include <fcntl.h>
#include <thread>
#include <unistd.h>

void setup();
void loop();

// pin numbers must match the firmware
static const int SIM_STEP = 25, SIM_DIR = 26, SIM_EN = 27, SIM_HOME = 33;

static long trayPos = 2500;     // true tray position, unknown to the firmware at boot
static int dirLevel = LOW, enLevel = HIGH, stepLevel = LOW, led = 0;
static FILE* trace = nullptr;
static auto t0 = std::chrono::steady_clock::now();
static double lastTrace = -1.0;
static long lastTracePos = -999999;

SimSerial Serial;

static double nowS() {
  return std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
}

static void writeTrace(bool force = false) {
  if (!trace) return;
  double t = nowS();
  // every 10 ms while the tray moves, every 0.5 s while it stands still
  if (!force && (t - lastTrace < 0.01 || (trayPos == lastTracePos && t - lastTrace < 0.5))) return;
  lastTrace = t;
  lastTracePos = trayPos;
  fprintf(trace, "%.4f,%ld,%d\n", t, trayPos, led);
}

void pinMode(int, int) {}

void digitalWrite(int pin, int value) {
  if (pin == SIM_DIR) dirLevel = value;
  else if (pin == SIM_EN) enLevel = value;
  else if (pin == SIM_STEP) {
    if (value == HIGH && stepLevel == LOW && enLevel == LOW) {
      trayPos += (dirLevel == HIGH) ? 1 : -1;
    }
    stepLevel = value;
  }
}

int digitalRead(int pin) {
  if (pin == SIM_HOME) return trayPos <= 0 ? LOW : HIGH;
  return LOW;
}

unsigned long micros() {
  return (unsigned long)std::chrono::duration_cast<std::chrono::microseconds>(
             std::chrono::steady_clock::now() - t0).count();
}
unsigned long millis() { return micros() / 1000; }
void delayMicroseconds(unsigned int) {}   // the simulated pins need no settling time
void delay(unsigned long ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }
bool ledcAttach(int, int, int) { return true; }
void ledcWrite(int, int duty) { led = duty; writeTrace(true); }

int SimSerial::available() {
  if (peeked != -2) return peeked >= 0 ? 1 : 0;
  char c;
  ssize_t n = ::read(STDIN_FILENO, &c, 1);
  if (n == 1) { peeked = (unsigned char)c; return 1; }
  if (n == 0) exit(0);                      // the other side closed the port
  return 0;
}

int SimSerial::read() {
  if (!available()) return -1;
  int c = peeked; peeked = -2; return c;
}

int main() {
  if (const char* s = getenv("SIM_START")) trayPos = atol(s);
  if (const char* f = getenv("SIM_TRACE")) {
    trace = fopen(f, "w");
    if (trace) fprintf(trace, "time_s,tray_steps,led\n");
  }
  fcntl(STDIN_FILENO, F_SETFL, fcntl(STDIN_FILENO, F_GETFL) | O_NONBLOCK);
  setup();
  for (;;) {
    loop();
    writeTrace();
    std::this_thread::sleep_for(std::chrono::microseconds(30));
    if (trace) fflush(trace);
  }
}
