"""Local pump commands and the browser lease for manual operation."""
from contextlib import nullcontext, suppress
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
        self.channel = None
        self.token = None
        self.expires = 0.0
        self.timer = None

    def forget_manual(self):
        port, self.port = self.port, None
        self.channel = None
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

    def stop_manual(self):
        """Attempt OFF even on a lost lease and always release the serial port."""
        try:
            pump.stop(self.port)
        finally:
            self.forget_manual()

    def expire_manual(self, token):
        with self.lock:
            if self.port is None or token != self.token:
                return
            remaining = self.expires - time.monotonic()
            if remaining > 0:
                self.schedule_expiry(token, remaining)
            else:
                with suppress(OSError, pump.PumpError):
                    self.stop_manual()

    def respond(self, words, *, before_pulse=None):
        device = os.environ.get("PUMP_PORT")
        if not device:
            raise ValueError("Set PUMP_PORT to the Arduino serial device when starting the local server.")
        with self.lock:
            try:
                return self.run(words, device, before_pulse=before_pulse)
            except (OSError, pump.PumpError) as error:
                raise ValueError(f"Pump command could not be confirmed. {error}") from error

    def run(self, words, device, *, before_pulse=None):
        if not words or words[0] != "pump":
            raise ValueError("Enter a pump command.")
        args = words[1:]
        numbered = bool(args and args[0] in {"1", "2", "3", "4"})
        channel = int(args[0]) if numbered else 1
        if numbered:
            args = args[1:]
        label = f"pump {channel}" if numbered else "pump"
        if args == ["off"] and not numbered:
            if self.port is not None:
                self.stop_manual()
            else:
                with pump.open_pump(device) as port:
                    pump.stop(port)
            return "Arduino confirmed pump output OFF.", None
        if self.port is not None and time.monotonic() >= self.expires:
            self.stop_manual()
        if args in (["off"], ["firmware"], ["status"]):
            connection = nullcontext(self.port) if self.port is not None else pump.open_pump(device)
            with connection as port:
                if args == ["off"]:
                    try:
                        pump.stop_channel(port, channel)
                    except (OSError, pump.PumpError):
                        if self.channel == channel:
                            with suppress(OSError, pump.PumpError):
                                self.stop_manual()
                        raise
                    else:
                        if self.channel == channel:
                            self.forget_manual()
                    return f"Arduino confirmed {label} output OFF.", None
                if args == ["status"]:
                    states = pump.output_status(port, channel)
                    return f"Arduino output states: {states}.", None
                if numbered:
                    version = pump.channel_firmware(port, channel)
                else:
                    version = pump.firmware(port)
            if version == "PUMP V4":
                return ("Arduino reports PUMP V4. Pumps 1–4 use D9–D12. "
                        "Each supports timed pulses (0.1–2.0 s) and manual ON with a 2-second timeout."), None
            if version == "PUMP V3":
                return ("Arduino reports PUMP V3. Pump 1 uses D9 and pump 2 uses D10. "
                        "Each supports timed pulses (0.1–2.0 s) and manual ON with a 2-second timeout."), None
            manual = ("Manual ON requires V2." if version == "PUMP V1"
                      else "Manual ON is available with a 2-second board keepalive timeout.")
            return f"Arduino reports {version}. OFF and timed pulses (0.1–2.0 s) are available. {manual}", None
        if self.port is not None:
            raise ValueError("Use pump off to end the manual run before starting another pump command.")

        if args == ["on"]:
            self.port = pump.open_pump(device)
            try:
                if channel == 1:
                    pump.stop(self.port)
                pump.start_manual(self.port, channel)
            except (OSError, pump.PumpError):
                self.forget_manual()
                raise
            self.channel = channel
            self.token = uuid4().hex
            self.expires = time.monotonic() + LEASE_SECONDS
            self.schedule_expiry(self.token, LEASE_SECONDS)
            return f"Arduino confirmed {label} output ON. Use pump off to stop it.", self.token

        if len(args) == 2 and args[0] == "pulse":
            try:
                seconds = float(args[1])
            except ValueError as error:
                raise ValueError("Enter the pulse duration in seconds, for example pump pulse 1.5.") from error
            duration = pump.pulse_duration_ms(seconds) / 1000
            with pump.open_pump(device) as port:
                if channel == 1:
                    pump.stop(port)
                pump.pulse(port, duration, before_pulse=before_pulse, channel=channel)
            return f"{duration:g}-second pulse completed. Arduino reports {label} output OFF.", None

        raise ValueError("Use pump status, pump firmware, pump off, or select pump 1–4 and enter on, off, or pulse SECONDS (0.1–2.0).")

    def keepalive(self, token):
        with self.lock:
            if self.port is None or token != self.token:
                return False
            if time.monotonic() < self.expires:
                try:
                    pump.keep_manual_on(self.port, self.channel)
                except (OSError, pump.PumpError):
                    pass
                else:
                    self.expires = time.monotonic() + LEASE_SECONDS
                    return True
            with suppress(OSError, pump.PumpError):
                self.stop_manual()
            return False

    def close(self):
        with self.lock:
            if self.port is not None:
                with suppress(OSError, pump.PumpError):
                    self.stop_manual()
