#include <ctype.h>
#include <stdlib.h>

struct Pump {
  byte forwardPin, reversePin, enablePin;
  bool pwmOnEnable;
  byte duty;
  bool reverse, running, waiting;
  unsigned long startedAt, durationMs, stoppedAt;
};

// Serial Monitor: 9600 baud, Newline. P3 40 1 = forward at 40% for 1 s.
// P4 -40 1 = reverse. P3 0 = stop channel 3. 0 = stop all.
Pump pumps[] = {
  {9, 10, 2, false},   // 1: first L298N, IN3 / IN4 / ENB
  {7, 8, 3, true},     // 2: first L298N, IN1 / IN2 / ENA
  {4, A0, 5, true},    // 3: second L298N, IN1 / IN2 / ENA
  {12, A1, 6, true}    // 4: second L298N, IN3 / IN4 / ENB
};
const byte pumpCount = sizeof(pumps) / sizeof(pumps[0]);

void disablePump(byte index) {
  Pump &p = pumps[index];
  digitalWrite(p.enablePin, LOW);
  digitalWrite(p.forwardPin, LOW);
  digitalWrite(p.reversePin, LOW);
  if (p.running) p.stoppedAt = millis();
  p.running = false;
  p.waiting = false;
}

void startPump(byte index) {
  Pump &p = pumps[index];
  byte directionPin = p.reverse ? p.reversePin : p.forwardPin;
  if (p.pwmOnEnable) {
    digitalWrite(directionPin, HIGH);
    analogWrite(p.enablePin, p.duty);
  } else {
    analogWrite(directionPin, p.duty);
    digitalWrite(p.enablePin, HIGH);
  }
  p.startedAt = millis();
  p.running = true;
  p.waiting = false;
}

void report(byte index, const __FlashStringHelper *message) {
  Serial.print(index + 1);
  Serial.print(' ');
  Serial.println(message);
}

void handleCommand(char *line) {
  while (isspace((unsigned char)*line)) ++line;
  byte index = 0;
  bool selected = *line == 'P' || *line == 'p';
  if (selected) {
    if ((line[1] < '1' || line[1] >= '1' + pumpCount) || !isspace((unsigned char)line[2])) {
      // Keep the read-only identity probe used by the two-channel web client.
      if (strcmp(line, "P!") == 0) Serial.println(F("Use P1 or P2"));
      else Serial.println(F("Use P1, P2, P3 or P4"));
      return;
    }
    index = line[1] - '1';
    line += 2;
  }
  Pump &p = pumps[index];
  char *end;
  long power = strtol(line, &end, 10);
  if (end == line || power < -100 || power > 100) {
    Serial.println(F("Invalid power"));
    return;
  }
  if (*end == '%') ++end;
  char *secondsText = end;
  while (isspace((unsigned char)*secondsText)) ++secondsText;
  if (power == 0 && !*secondsText) {
    if (selected) disablePump(index);
    else for (byte i = 0; i < pumpCount; ++i) disablePump(i);
    Serial.println(F("Stopped"));
    return;
  }
  if (!*secondsText || secondsText == end) {
    Serial.println(F("Use: power seconds"));
    return;
  }
  double seconds = strtod(secondsText, &end);
  while (isspace((unsigned char)*end)) ++end;
  double milliseconds = seconds * 1000.0;
  if (*end || !(milliseconds >= 1 && milliseconds < 4294967296.0)) {
    Serial.println(F("Invalid duration"));
    return;
  }
  // Operate one motor at a time, including while waiting to reverse.
  if (power) {
    for (byte i = 0; i < pumpCount; ++i) {
      if (i != index && (pumps[i].running || pumps[i].waiting)) {
        Serial.println(F("Busy: stop the active pump first"));
        return;
      }
    }
  }
  // A replacement command during the reversal pause keeps the original deadline.
  bool pause = p.waiting || (p.running && p.reverse != (power < 0));
  disablePump(index);
  if (!power) {
    report(index, F("Stopped"));
    return;
  }
  p.durationMs = (unsigned long)(milliseconds + 0.5);
  p.duty = (labs(power) * 255 + 50) / 100;
  p.reverse = power < 0;
  p.waiting = pause;
  if (!pause) startPump(index);
  report(index, F("Accepted"));
}

void setup() {
  for (byte i = 0; i < pumpCount; ++i) {
    disablePump(i);
    pinMode(pumps[i].enablePin, OUTPUT);
    pinMode(pumps[i].forwardPin, OUTPUT);
    pinMode(pumps[i].reversePin, OUTPUT);
  }
  Serial.begin(9600);
  Serial.println(F("P1-P4 power seconds; 0 stops all"));
}

void loop() {
  for (byte i = 0; i < pumpCount; ++i) {
    Pump &p = pumps[i];
    if (p.waiting && millis() - p.stoppedAt >= 250) startPump(i);
    if (p.running && millis() - p.startedAt >= p.durationMs) {
      disablePump(i);
      if (Serial.availableForWrite() >= 8) report(i, F("Done"));
    }
  }
  static char line[48];
  static byte length = 0;
  static bool invalid = false;
  if (!Serial.available() || Serial.availableForWrite() < 24) return;
  int input = Serial.read();
  if (input == '\r' || input == '\n') {
    line[length] = '\0';
    if (invalid) Serial.println(F("Invalid line"));
    else if (length) handleCommand(line);
    length = 0;
    invalid = false;
  } else if (input <= 0 || length >= sizeof(line) - 1) {
    invalid = true;
  } else {
    line[length++] = input;
  }
}
