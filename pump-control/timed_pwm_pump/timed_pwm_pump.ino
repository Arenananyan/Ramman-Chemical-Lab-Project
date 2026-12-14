#include <ctype.h>
#include <stdlib.h>

struct Pump {
  byte forwardPin, reversePin, enablePin;
  bool pwmOnEnable;
  byte duty;
  bool reverse, running, waiting;
  unsigned long startedAt, durationMs, stoppedAt;
};

Pump pumps[] = {{9, 10, 2, false}, {7, 8, 3, true}};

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
    if ((line[1] != '1' && line[1] != '2') || !isspace((unsigned char)line[2])) {
      Serial.println(F("Use P1 or P2"));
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
    disablePump(index);
    if (!selected) disablePump(1);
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
  for (byte i = 0; i < 2; ++i) {
    disablePump(i);
    pinMode(pumps[i].enablePin, OUTPUT);
    pinMode(pumps[i].forwardPin, OUTPUT);
    pinMode(pumps[i].reversePin, OUTPUT);
  }
  Serial.begin(9600);
  Serial.println(F("P1 or P2 power seconds; 0 stops both"));
}

void loop() {
  for (byte i = 0; i < 2; ++i) {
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
