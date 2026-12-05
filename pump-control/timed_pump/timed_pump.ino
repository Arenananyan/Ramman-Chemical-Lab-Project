const uint8_t PUMP_1_PIN = 9;
const uint8_t PUMP_2_PIN = 10;
const uint8_t PUMP_1_ON_LEVEL = LOW;
const uint8_t PUMP_2_ON_LEVEL = LOW;
const unsigned long MIN_PULSE_MS = 100;
const unsigned long MAX_PULSE_MS = 2000;
const unsigned long MANUAL_TIMEOUT_MS = 2000;

// A single owner prevents overlapping pulses and keepalives for the wrong pump.
uint8_t activePin = 0;
unsigned long startedAt = 0;
unsigned long timeoutMs = 0;
bool manualOn = false;
char frame[5];
uint8_t length = 0;
bool overflow = false;

uint8_t onLevel(uint8_t pin) {
  return pin == PUMP_1_PIN ? PUMP_1_ON_LEVEL : PUMP_2_ON_LEVEL;
}

void stopPump(uint8_t pin) {
  digitalWrite(pin, onLevel(pin) == LOW ? HIGH : LOW);
  if (activePin == pin) {
    activePin = 0;
    manualOn = false;
  }
}

void startPump(uint8_t pin, unsigned long duration, bool manual) {
  activePin = pin;
  manualOn = manual;
  timeoutMs = duration;
  startedAt = millis();
  digitalWrite(pin, onLevel(pin));
  Serial.println(pin == PUMP_1_PIN ? F("Pump ON") : F("Pump 2 ON"));
}

void handleFrame() {
  if (overflow || length != sizeof(frame) || (frame[0] != 'P' && frame[0] != 'p')) {
    Serial.println(F("ERR COMMAND"));
    return;
  }
  unsigned long duration = 0;
  for (uint8_t i = 1; i < sizeof(frame); ++i) {
    if (frame[i] < '0' || frame[i] > '9') {
      Serial.println(F("ERR COMMAND"));
      return;
    }
    duration = duration * 10 + (frame[i] - '0');
  }
  if (duration < MIN_PULSE_MS || duration > MAX_PULSE_MS || activePin != 0) {
    Serial.println(F("ERR PULSE"));
    return;
  }
  startPump(frame[0] == 'P' ? PUMP_1_PIN : PUMP_2_PIN, duration, false);
}

void setup() {
  // Preload both output latches with their OFF levels before driving the pins.
  stopPump(PUMP_1_PIN);
  stopPump(PUMP_2_PIN);
  pinMode(PUMP_1_PIN, OUTPUT);
  pinMode(PUMP_2_PIN, OUTPUT);
  Serial.begin(9600);
}

void loop() {
  if (activePin != 0 && millis() - startedAt >= timeoutMs) {
    const uint8_t pin = activePin;
    const bool completedPulse = !manualOn;
    stopPump(pin);
    if (completedPulse) {
      Serial.println(pin == PUMP_1_PIN ? F("Pump DONE") : F("Pump 2 DONE"));
    }
  }

  // Reserve enough room for a reply and a pulse completion without delaying cutoff.
  if (!Serial.available() || Serial.availableForWrite() < 32) {
    return;
  }
  const char input = Serial.read();
  // Stop and read-only commands also discard incomplete frames. An ON byte
  // embedded in a malformed pulse frame must never start either pump.
  if (input == 'S' || input == 's' || input == '?' || input == 'I') {
    length = 0;
    overflow = false;
    if (input == 'S') {
      stopPump(PUMP_1_PIN);
      stopPump(PUMP_2_PIN);
      Serial.println(F("Pump OFF"));
    } else if (input == 's') {
      stopPump(PUMP_2_PIN);
      Serial.println(F("Pump 2 OFF"));
    } else if (input == '?') {
      Serial.println(F("PUMP V3"));
    } else {
      Serial.print(digitalRead(PUMP_1_PIN) == PUMP_1_ON_LEVEL ? F("D9 ON") : F("D9 OFF"));
      Serial.println(digitalRead(PUMP_2_PIN) == PUMP_2_ON_LEVEL ? F(" D10 ON") : F(" D10 OFF"));
    }
  } else if (length == 0 && (input == 'O' || input == 'o' || input == 'K' || input == 'k')) {
    const uint8_t pin = (input == 'O' || input == 'K') ? PUMP_1_PIN : PUMP_2_PIN;
    if ((input == 'O' || input == 'o') && activePin == 0) {
      startPump(pin, MANUAL_TIMEOUT_MS, true);
    } else if ((input == 'K' || input == 'k') && activePin == pin && manualOn) {
      startedAt = millis();
      Serial.println(pin == PUMP_1_PIN ? F("Pump ALIVE") : F("Pump 2 ALIVE"));
    } else {
      Serial.println(F("ERR MANUAL"));
    }
  } else if (input == '\n') {
    handleFrame();
    length = 0;
    overflow = false;
  } else if (length < sizeof(frame)) {
    frame[length++] = input;
  } else {
    overflow = true;
  }
}
