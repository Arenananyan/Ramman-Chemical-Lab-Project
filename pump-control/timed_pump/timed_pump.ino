struct PumpOutput {
  uint8_t pin;
  uint8_t onLevel;
  char pulse;
  char on;
  char keepalive;
  char off;
};

const PumpOutput PUMPS[] = {
  {9, LOW, 'P', 'O', 'K', 0},
  {10, LOW, 'p', 'o', 'k', 's'},
  {11, LOW, 'Q', 'A', 'B', 'T'},
  {12, LOW, 'q', 'a', 'b', 't'},
};
const uint8_t PUMP_COUNT = sizeof(PUMPS) / sizeof(PUMPS[0]);
const int8_t NO_ACTIVE_PUMP = -1;
const unsigned long MIN_PULSE_MS = 100;
const unsigned long MAX_PULSE_MS = 2000;
const unsigned long MANUAL_TIMEOUT_MS = 2000;

// A single owner prevents overlapping pulses and keepalives for the wrong pump.
int8_t activePump = NO_ACTIVE_PUMP;
unsigned long startedAt = 0;
unsigned long timeoutMs = 0;
bool manualOn = false;
char frame[5];
uint8_t length = 0;
bool overflow = false;

void reply(uint8_t index, const __FlashStringHelper* state) {
  Serial.print(F("Pump "));
  if (index != 0) {
    Serial.print(index + 1);
    Serial.print(F(" "));
  }
  Serial.println(state);
}

void stopPump(uint8_t index) {
  const PumpOutput& pump = PUMPS[index];
  digitalWrite(pump.pin, pump.onLevel == LOW ? HIGH : LOW);
  if (activePump == index) {
    activePump = NO_ACTIVE_PUMP;
    manualOn = false;
  }
}

void startPump(uint8_t index, unsigned long duration, bool manual) {
  activePump = index;
  manualOn = manual;
  timeoutMs = duration;
  startedAt = millis();
  digitalWrite(PUMPS[index].pin, PUMPS[index].onLevel);
  reply(index, F("ON"));
}

void handleFrame() {
  if (!overflow && length == sizeof(frame)) {
    for (uint8_t index = 0; index < PUMP_COUNT; ++index) {
      if (frame[0] != PUMPS[index].pulse) {
        continue;
      }
      unsigned long duration = 0;
      for (uint8_t i = 1; i < sizeof(frame); ++i) {
        if (frame[i] < '0' || frame[i] > '9') {
          Serial.println(F("ERR COMMAND"));
          return;
        }
        duration = duration * 10 + (frame[i] - '0');
      }
      if (duration < MIN_PULSE_MS || duration > MAX_PULSE_MS || activePump != NO_ACTIVE_PUMP) {
        Serial.println(F("ERR PULSE"));
      } else {
        startPump(index, duration, false);
      }
      return;
    }
  }
  Serial.println(F("ERR COMMAND"));
}

void resetFrame() {
  length = 0;
  overflow = false;
}

void setup() {
  for (uint8_t index = 0; index < PUMP_COUNT; ++index) {
    // Preload each output latch with its OFF level before driving the pin.
    stopPump(index);
    pinMode(PUMPS[index].pin, OUTPUT);
  }
  Serial.begin(9600);
}

void loop() {
  if (activePump != NO_ACTIVE_PUMP && millis() - startedAt >= timeoutMs) {
    const uint8_t index = activePump;
    const bool completedPulse = !manualOn;
    stopPump(index);
    if (completedPulse) {
      reply(index, F("DONE"));
    }
  }

  // Leave space for the longest status reply and a pulse completion.
  if (!Serial.available() || Serial.availableForWrite() < 48) {
    return;
  }
  const char input = Serial.read();
  if (input == 'S' || input == '?' || input == 'I') {
    resetFrame();
    if (input == 'S') {
      for (uint8_t index = 0; index < PUMP_COUNT; ++index) {
        stopPump(index);
      }
      Serial.println(F("Pump OFF"));
    } else if (input == '?') {
      Serial.println(F("PUMP V4"));
    } else {
      for (uint8_t index = 0; index < PUMP_COUNT; ++index) {
        const PumpOutput& pump = PUMPS[index];
        if (index != 0) {
          Serial.print(F(" "));
        }
        Serial.print(F("D"));
        Serial.print(pump.pin);
        Serial.print(digitalRead(pump.pin) == pump.onLevel ? F(" ON") : F(" OFF"));
      }
      Serial.println();
    }
    return;
  }

  for (uint8_t index = 0; index < PUMP_COUNT; ++index) {
    const PumpOutput& pump = PUMPS[index];
    if (input == pump.off && pump.off != 0) {
      resetFrame();
      stopPump(index);
      reply(index, F("OFF"));
      return;
    }
    if (length == 0 && (input == pump.on || input == pump.keepalive)) {
      if (input == pump.on && activePump == NO_ACTIVE_PUMP) {
        startPump(index, MANUAL_TIMEOUT_MS, true);
      } else if (input == pump.keepalive && activePump == index && manualOn) {
        startedAt = millis();
        reply(index, F("ALIVE"));
      } else {
        Serial.println(F("ERR MANUAL"));
      }
      return;
    }
  }

  if (input == '\n') {
    handleFrame();
    resetFrame();
  } else if (length < sizeof(frame)) {
    frame[length++] = input;
  } else {
    overflow = true;
  }
}
