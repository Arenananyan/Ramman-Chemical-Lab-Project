"""Control the Arduino Nano pump outputs using board-timed pulses."""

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
    """Global OFF on all firmware versions, including both outputs on V3."""
    send(port, b"S")
    if expect(port, b"Pump OFF", b"Pump DONE", b"Pump 2 DONE") != b"Pump OFF":
        expect(port, b"Pump OFF")


def firmware(port):
    send(port, b"?")
    return expect(port, b"PUMP V1", b"PUMP V2", b"PUMP V3", timeout_hint=(
        "Check that the selected Nano runs timed_pump.ino at 9600 baud. "
        "A sketch that accepts only 1 and 0 does not answer the ? firmware query."
    )).decode("ascii")


def channel_firmware(port, channel):
    if channel not in (1, 2):
        raise ValueError("Select pump 1 (D9) or pump 2 (D10).")
    version = firmware(port)
    if channel == 2 and version != "PUMP V3":
        raise PumpError(f"{version} controls D9 only. Pump 2 on D10 requires PUMP V3.")
    return version


def read_output_states(port):
    send(port, b"I")
    return expect(port, b"D9 OFF D10 OFF", b"D9 ON D10 OFF", b"D9 OFF D10 ON",
                  b"D9 ON D10 ON").decode("ascii")


def output_status(port):
    if firmware(port) != "PUMP V3":
        raise PumpError("Reading both output states requires PUMP V3.")
    return read_output_states(port)


def stop_channel(port, channel):
    """Stop a selected output without interrupting a manual run on its sibling."""
    version = channel_firmware(port, channel)
    if channel == 2:
        send(port, b"s")
        if expect(port, b"Pump 2 OFF", b"Pump 2 DONE") == b"Pump 2 DONE":
            expect(port, b"Pump 2 OFF")
    elif version == "PUMP V3":
        status = read_output_states(port)
        if status == "D9 ON D10 ON":
            raise PumpError("Both outputs unexpectedly report ON. Use pump off to stop both.")
        if status == "D9 ON D10 OFF":
            stop(port)
    else:
        stop(port)


def start_manual(port, channel=1):
    if channel_firmware(port, channel) == "PUMP V1":
        raise PumpError("Upload the updated timed_pump.ino to enable manual ON. Timed pulses work with this firmware.")
    if channel == 2 and read_output_states(port) != "D9 OFF D10 OFF":
        raise PumpError("End the current pump run before starting pump 2.")
    try:
        send(port, b"O" if channel == 1 else b"o")
        expect(port, b"Pump ON" if channel == 1 else b"Pump 2 ON")
    except (OSError, PumpError):
        with suppress(OSError, PumpError):
            if channel == 2:
                send(port, b"s")
            else:
                stop(port)
        raise


def keep_manual_on(port, channel=1):
    if channel not in (1, 2):
        raise ValueError("Select pump 1 (D9) or pump 2 (D10).")
    send(port, b"K" if channel == 1 else b"k")
    expect(port, b"Pump ALIVE" if channel == 1 else b"Pump 2 ALIVE")


def pulse_duration_ms(seconds):
    if not math.isfinite(seconds) or not 0.1 <= seconds <= 2.0:
        raise ValueError("Pulse duration must be between 0.1 and 2.0 seconds")
    return round(seconds * 1000)


def pulse(port, seconds, *, before_pulse=None, channel=1):
    duration_ms = pulse_duration_ms(seconds)
    channel_firmware(port, channel)
    if channel == 2 and read_output_states(port) != "D9 OFF D10 OFF":
        raise PumpError("End the current pump run before starting pump 2.")
    if before_pulse is not None:
        before_pulse()
    try:
        prefix = "P" if channel == 1 else "p"
        send(port, f"{prefix}{duration_ms:04d}\n".encode("ascii"))
        expect(port, b"Pump ON" if channel == 1 else b"Pump 2 ON")
        port.timeout = seconds + 1.0
        expect(port, b"Pump DONE" if channel == 1 else b"Pump 2 DONE")
    except (OSError, PumpError, KeyboardInterrupt):
        # The Nano times the pulse even when the connection is unavailable.
        with suppress(OSError, PumpError):
            send(port, b"S" if channel == 1 else b"s")
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="Arduino serial device")
    parser.add_argument("--channel", choices=(1, 2), type=int,
                        help="Select pump 1 (D9) or pump 2 (D10). With no channel, off stops both.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("off", help="Switch off the selected outputs and check the reply")
    commands.add_parser("firmware", help="Read the pump firmware version")
    commands.add_parser("status", help="Read the commanded output state on D9 and D10")
    pulse_parser = commands.add_parser("pulse", help="Run a supervised timed pulse")
    pulse_parser.add_argument("seconds", type=float)
    args = parser.parse_args()

    try:
        with open_pump(args.port) as port:
            if args.command == "firmware":
                print(channel_firmware(port, args.channel or 1))
            elif args.command == "status":
                print(output_status(port))
            elif args.command == "pulse":
                if args.channel != 2:
                    stop(port)
                pulse(port, args.seconds, channel=args.channel or 1)
                print("Timed pulse completed (Nano reports pump off)")
            elif args.channel is not None:
                stop_channel(port, args.channel)
                print(f"Pump {args.channel} OFF confirmed")
            else:
                stop(port)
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
