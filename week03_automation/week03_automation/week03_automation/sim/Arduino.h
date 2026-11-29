// Minimal Arduino layer so the ESP32 firmware runs unchanged on a computer.
// It simulates the parts around the board:
//   - the stepper driver: every STEP pulse moves a virtual tray by one step
//   - the limit switch: pressed (LOW) while the tray sits at or below zero
//   - the serial port: stdin and stdout
// Environment: SIM_START (start position of the tray in steps, default 2500)
//              SIM_TRACE (optional CSV file: time_s, tray_steps, led)
#pragma once
#include <cctype>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdint>

#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define INPUT 0
#define INPUT_PULLUP 2
#define ESP_ARDUINO_VERSION_MAJOR 3
#define constrain(x, lo, hi) ((x) < (lo) ? (lo) : ((x) > (hi) ? (hi) : (x)))

void pinMode(int pin, int mode);
void digitalWrite(int pin, int value);
int digitalRead(int pin);
unsigned long micros();
unsigned long millis();
void delayMicroseconds(unsigned int us);
void delay(unsigned long ms);
bool ledcAttach(int pin, int freq, int bits);
void ledcWrite(int pin, int duty);

class SimSerial {
 public:
  void begin(long) {}
  int available();
  int read();
  void print(const char* s) { fputs(s, stdout); fflush(stdout); }
  void print(long v) { printf("%ld", v); fflush(stdout); }
  void print(int v) { print((long)v); }
  void println(const char* s) { print(s); print("\n"); }
  void println(long v) { print(v); print("\n"); }
  void println(int v) { println((long)v); }
 private:
  int peeked = -2;
};
extern SimSerial Serial;
