#include <stdlib.h>

const byte IN3_PIN = 9;
const byte IN4_PIN = 10;
const byte ENB_PIN = 2;

bool running = false;
bool reversing = false;

void setPump(byte duty, bool reverse) {
  digitalWrite(ENB_PIN, LOW);
  digitalWrite(IN3_PIN, LOW);
  digitalWrite(IN4_PIN, LOW);
  if (running && duty > 0 && reverse != reversing) {
    delay(250);
  }
  running = duty > 0;
  reversing = reverse;
  if (running) {
    analogWrite(reverse ? IN4_PIN : IN3_PIN, duty);
    digitalWrite(ENB_PIN, HIGH);
  }
}

void setup() {
  digitalWrite(ENB_PIN, LOW);
  pinMode(ENB_PIN, OUTPUT);
  pinMode(IN3_PIN, OUTPUT);
  pinMode(IN4_PIN, OUTPUT);
  setPump(0, false);
  Serial.begin(9600);
  Serial.println("Enter -100 to 100, then press Send (Newline). 0 = stop.");
}

void loop() {
  static char line[12];
  static byte length = 0;
  static bool invalid = false;
  int input = Serial.read();
  if (input < 0) return;

  if (input != '\r' && input != '\n') {
    if (input == 0 || length >= sizeof(line) - 1) {
      invalid = true;
    } else {
      line[length++] = input;
    }
    return;
  }
  if (length == 0 && !invalid) return;

  line[length] = '\0';
  char *end;
  long percent = strtol(line, &end, 10);
  bool hasNumber = end != line;
  if (*end == '%') ++end;
  if (invalid || !hasNumber || *end || percent < -100 || percent > 100) {
    Serial.println("Enter a whole percentage from -100 to 100.");
  } else {
    byte duty = (labs(percent) * 255 + 50) / 100;
    setPump(duty, percent < 0);
    Serial.print(percent);
    Serial.println("% PWM");
  }
  length = 0;
  invalid = false;
}
