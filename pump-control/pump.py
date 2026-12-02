"""Control the Arduino Nano pump using board-timed pulses."""

import argparse
from contextlib import suppress
import errno
import math
import sys
import time

class PumpError(Exception):
    """The Arduino did not confirm the expected command."""


def send(port, command):
    if port.write(command) != len(command):
        raise PumpError("Incomplete serial write")


def expect(port, *expected, timeout_hint=""):
    response = port.read_until(size=64)
    value = response.strip()
    labels = " or ".join(item.decode("ascii") for item in expected)
    if not response:
        raise PumpError(f"No serial reply while waiting for {labels}. {timeout_hint}".rstrip())
    if not response.endswith(b"\n") or value not in expected:
        raise PumpError(f"Expected a complete line containing {labels}. Received {response!r}.")
    return value


def open_pump(device):
    try:
        import serial
    except ImportError as error:
        raise PumpError("Install the pump-control requirements to use the Arduino.") from error
    try:
        port = serial.Serial(device, 9600, timeout=0.5, write_timeout=0.5, exclusive=True)
    except OSError as error:
        if error.errno in (errno.EBUSY, errno.EAGAIN):
            raise PumpError(f"Serial port {device} is busy. Close the Arduino Serial Monitor, "
                            "Serial Plotter or other app using the port, then submit pump firmware.") from error
        raise
    try:
        # Opening the port can reset a Nano. Wait for the sketch to start.
        time.sleep(2.0)
        port.reset_input_buffer()
    except BaseException:
        port.close()
        raise
    return port


def stop(port):
    send(port, b"S")
    if expect(port, b"Pump OFF", b"Pump DONE") == b"Pump DONE":
        expect(port, b"Pump OFF")


def firmware(port):
    send(port, b"?")
    return expect(port, b"PUMP V1", b"PUMP V2", timeout_hint=(
        "Check that the selected Nano runs timed_pump.ino at 9600 baud. "
        "A sketch that accepts only 1 and 0 does not answer the ? firmware query."
    )).decode("ascii")


def start_manual(port):
    if firmware(port) == "PUMP V1":
        raise PumpError("Upload the updated timed_pump.ino to enable manual ON. Timed pulses work with this firmware.")
    try:
        send(port, b"O")
        expect(port, b"Pump ON")
    except (OSError, PumpError):
        with suppress(OSError, PumpError):
            stop(port)
        raise


def keep_manual_on(port):
    send(port, b"K")
    expect(port, b"Pump ALIVE")


def pulse_duration_ms(seconds):
    if not math.isfinite(seconds) or not 0.1 <= seconds <= 2.0:
        raise ValueError("Pulse duration must be between 0.1 and 2.0 seconds")
    return round(seconds * 1000)


def pulse(port, seconds):
    duration_ms = pulse_duration_ms(seconds)
    firmware(port)
    try:
        send(port, f"P{duration_ms:04d}\n".encode("ascii"))
        expect(port, b"Pump ON")
        port.timeout = seconds + 1.0
        expect(port, b"Pump DONE")
    except (OSError, PumpError, KeyboardInterrupt):
        # The Nano times the pulse even when the connection is unavailable.
        with suppress(OSError, PumpError):
            send(port, b"S")
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="Arduino serial device")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("off", help="Switch the pump off and check the reply")
    pulse_parser = commands.add_parser("pulse", help="Run a supervised timed pulse")
    pulse_parser.add_argument("seconds", type=float)
    args = parser.parse_args()

    try:
        with open_pump(args.port) as port:
            stop(port)
            if args.command == "pulse":
                pulse(port, args.seconds)
                print("Timed pulse completed (Nano reports pump off)")
            else:
                print("Pump OFF acknowledged")
    except (OSError, PumpError, ValueError) as error:
        print(f"Pump command failed: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Pump command interrupted", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
