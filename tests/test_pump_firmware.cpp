// From the project root: c++ -std=c++11 tests/test_pump_firmware.cpp -o /tmp/test-nano && /tmp/test-nano
// Run the actual sketch against an in-memory Nano. No serial device is opened.
#include <cassert>
#include <cstdint>
#include <string>

#define F(text) text
using __FlashStringHelper = char;
constexpr int LOW = 0, HIGH = 1, OUTPUT = 1;
unsigned long now = 0;
int levels[13] = {}, modes[13] = {};

unsigned long millis() { return now; }
void digitalWrite(int pin, int value) { levels[pin] = value; }
int digitalRead(int pin) { return levels[pin]; }
void pinMode(int pin, int mode) {
  assert(levels[pin] == HIGH);
  modes[pin] = mode;
}

struct FakeSerial {
  std::string input, output;
  int freeBytes = 64;
  void begin(int baud) { assert(baud == 9600); }
  int available() const { return input.size(); }
  int availableForWrite() const { return freeBytes; }
  char read() {
    char byte = input.front();
    input.erase(0, 1);
    return byte;
  }
  void print(const char* text) { output += text; }
  void print(int number) { output += std::to_string(number); }
  void println() { output += "\n"; }
  void println(const char* text) { output += std::string(text) + "\n"; }
} Serial;

#include "../pump-control/timed_pump/timed_pump.ino"

void check(const std::string& input, const std::string& output) {
  Serial.input += input;
  while (Serial.available()) loop();
  assert(Serial.output == output);
  Serial.output.clear();
}

int main() {
  setup();
  for (int pin = 9; pin <= 12; ++pin) assert(modes[pin] == OUTPUT);
  check("?I", "PUMP V4\nD9 OFF D10 OFF D11 OFF D12 OFF\n");

  check("P0100\n", "Pump ON\n");
  check("o", "ERR MANUAL\n");
  check("p0100\n", "ERR PULSE\n");
  check("sI", "Pump 2 OFF\nD9 ON D10 OFF D11 OFF D12 OFF\n");
  now += 99;
  check("I", "D9 ON D10 OFF D11 OFF D12 OFF\n");
  ++now;
  check("I", "Pump DONE\nD9 OFF D10 OFF D11 OFF D12 OFF\n");

  check("p2000\n", "Pump 2 ON\n");
  check("k", "ERR MANUAL\n");
  check("OI", "ERR MANUAL\nD9 OFF D10 ON D11 OFF D12 OFF\n");
  Serial.freeBytes = 0;
  now += 2000;
  loop();
  assert(levels[10] == HIGH);  // Timing is independent of queued commands.
  Serial.freeBytes = 64;
  check("I", "Pump 2 DONE\nD9 OFF D10 OFF D11 OFF D12 OFF\n");

  check("OK", "Pump ON\nPump ALIVE\n");
  now += 1900;
  check("k", "ERR MANUAL\n");
  now += 100;
  check("I", "D9 OFF D10 OFF D11 OFF D12 OFF\n");

  check("o", "Pump 2 ON\n");
  now += 1999;
  check("k", "Pump 2 ALIVE\n");
  now += 1999;
  check("I", "D9 OFF D10 ON D11 OFF D12 OFF\n");
  ++now;
  check("I", "D9 OFF D10 OFF D11 OFF D12 OFF\n");

  check("oSI", "Pump 2 ON\nPump OFF\nD9 OFF D10 OFF D11 OFF D12 OFF\n");
  check("osI", "Pump 2 ON\nPump 2 OFF\nD9 OFF D10 OFF D11 OFF D12 OFF\n");
  check("p1000\nSI", "Pump 2 ON\nPump OFF\nD9 OFF D10 OFF D11 OFF D12 OFF\n");
  check("P0S", "Pump OFF\n");  // Stop interrupts a partial frame.
  check("1000\nI", "ERR COMMAND\nD9 OFF D10 OFF D11 OFF D12 OFF\n");
  check("p00O0\nI", "ERR COMMAND\nD9 OFF D10 OFF D11 OFF D12 OFF\n");
  check("P00001o\n", "ERR COMMAND\n");
  check("p0099\nP2001\n", "ERR PULSE\nERR PULSE\n");
  check("Q0100\nq0100\nI", "Pump 3 ON\nERR PULSE\nD9 OFF D10 OFF D11 ON D12 OFF\n");
  now += 100;
  check("q0100\nI", "Pump 3 DONE\nPump 4 ON\nD9 OFF D10 OFF D11 OFF D12 ON\n");
  check("TI", "Pump 3 OFF\nD9 OFF D10 OFF D11 OFF D12 ON\n");
  check("SI", "Pump OFF\nD9 OFF D10 OFF D11 OFF D12 OFF\n");
  check("abI", "Pump 4 ON\nPump 4 ALIVE\nD9 OFF D10 OFF D11 OFF D12 ON\n");
  check("tI", "Pump 4 OFF\nD9 OFF D10 OFF D11 OFF D12 OFF\n");
}
