"""Local pump commands and the browser lease for manual operation."""
from contextlib import suppress
import os
import sys
from threading import Lock, Timer
import time
from uuid import uuid4

from .experimenter import ROOT

sys.path.insert(0, str(ROOT / "pump-control"))
import pump

LEASE_SECONDS = 1.5


class PumpChat:
    def __init__(self):
        self.lock = Lock()
        self.port = None
        self.token = None
        self.expires = 0.0
        self.timer = None

    def forget_manual(self):
        port, self.port = self.port, None
        self.token = None
        self.expires = 0.0
        if self.timer is not None:
            self.timer.cancel()
            self.timer = None
        if port is not None:
            with suppress(OSError):
                port.close()

    def schedule_expiry(self, token, delay):
        self.timer = Timer(delay, self.expire_manual, args=(token,))
        self.timer.daemon = True
        self.timer.start()

    def expire_manual(self, token):
        with self.lock:
            if self.port is None or token != self.token:
                return
            remaining = self.expires - time.monotonic()
            if remaining > 0:
                self.schedule_expiry(token, remaining)
            else:
                with suppress(OSError, pump.PumpError):
                    pump.stop(self.port)
                self.forget_manual()

    def respond(self, words):
        device = os.environ.get("PUMP_PORT")
        if not device:
            raise ValueError("Set PUMP_PORT to the Arduino serial device when starting the local server.")
        with self.lock:
            try:
                return self.run(words, device)
            except (OSError, pump.PumpError) as error:
                raise ValueError(f"Pump command could not be confirmed. {error}") from error

    def run(self, words, device):
        if words == ["pump", "off"]:
            if self.port is not None:
                try:
                    pump.stop(self.port)
                finally:
                    self.forget_manual()
            else:
                with pump.open_pump(device) as port:
                    pump.stop(port)
            return "Arduino confirmed pump output OFF.", None

        if self.port is not None and time.monotonic() >= self.expires:
            self.forget_manual()
        if self.port is not None:
            raise ValueError("Use pump off to end the manual run before starting another pump command.")

        if words == ["pump", "on"]:
            self.port = pump.open_pump(device)
            try:
                pump.stop(self.port)
                pump.start_manual(self.port)
            except (OSError, pump.PumpError):
                self.forget_manual()
                raise
            self.token = uuid4().hex
            self.expires = time.monotonic() + LEASE_SECONDS
            self.schedule_expiry(self.token, LEASE_SECONDS)
            return "Arduino confirmed pump output ON. Use pump off to stop it.", self.token

        if len(words) == 3 and words[1] == "pulse":
            try:
                seconds = float(words[2])
            except ValueError as error:
                raise ValueError("Enter the pulse duration in seconds, for example pump pulse 1.5.") from error
            duration = pump.pulse_duration_ms(seconds) / 1000
            with pump.open_pump(device) as port:
                pump.stop(port)
                pump.pulse(port, duration)
            return f"{duration:g}-second pulse completed. Arduino reports pump output OFF.", None

        raise ValueError("Use pump on, pump off, or pump pulse SECONDS.")

    def keepalive(self, token):
        with self.lock:
            if self.port is None or token != self.token:
                return False
            if time.monotonic() < self.expires:
                try:
                    pump.keep_manual_on(self.port)
                except (OSError, pump.PumpError):
                    pass
                else:
                    self.expires = time.monotonic() + LEASE_SECONDS
                    return True
            self.forget_manual()
            return False

    def close(self):
        with self.lock:
            if self.port is not None:
                with suppress(OSError, pump.PumpError):
                    pump.stop(self.port)
                self.forget_manual()
