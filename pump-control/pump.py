"""Control the Arduino Nano pump outputs using board-timed pulses."""

import argparse
from contextlib import suppress
import errno
from itertools import product
import math
import sys
import time

CHANNELS = (1, 2, 3, 4)
PULSE_PREFIXES = "PpQq"
ON_COMMANDS = (b"O", b"o", b"A", b"a")
KEEPALIVE_COMMANDS = (b"K", b"k", b"B", b"b")
OFF_COMMANDS = (b"S", b"s", b"T", b"t")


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


def acknowledgement(channel, state):
    label = "Pump" if channel == 1 else f"Pump {channel}"
    return f"{label} {state}".encode("ascii")


def stop(port):
    """Global OFF on every supported firmware version."""
    send(port, b"S")
    finished = (acknowledgement(channel, "DONE") for channel in CHANNELS)
    if expect(port, b"Pump OFF", *finished) != b"Pump OFF":
        expect(port, b"Pump OFF")


def firmware(port):
    send(port, b"?")
    return expect(port, b"PUMP V1", b"PUMP V2", b"PUMP V3", b"PUMP V4", timeout_hint=(
        "Check that the selected Nano runs timed_pump.ino at 9600 baud. "
        "A sketch that accepts only 1 and 0 does not answer the ? firmware query."
    )).decode("ascii")


def channel_firmware(port, channel):
    if channel not in CHANNELS:
        raise ValueError("Select a pump from 1 to 4.")
    version = firmware(port)
    if channel == 2 and version not in ("PUMP V3", "PUMP V4"):
        raise PumpError(f"{version} controls D9 only. Pump 2 on D10 requires PUMP V3 or later.")
    if channel > 2 and version != "PUMP V4":
        raise PumpError(f"Pump {channel} on D{8 + channel} requires PUMP V4.")
    return version


def read_output_states(port, version="PUMP V3"):
    pins = range(9, 13 if version == "PUMP V4" else 11)
    replies = (" ".join(f"D{pin} {state}" for pin, state in zip(pins, states)).encode("ascii")
               for states in product(("OFF", "ON"), repeat=len(pins)))
    send(port, b"I")
    return expect(port, *replies).decode("ascii")


def output_status(port, channel=1):
    version = channel_firmware(port, channel)
    if version not in ("PUMP V3", "PUMP V4"):
        raise PumpError("Reading multiple output states requires PUMP V3 or later.")
    return read_output_states(port, version)


def stop_channel(port, channel):
    """Stop a selected output without interrupting a manual run on its sibling."""
    version = channel_firmware(port, channel)
    if channel > 1:
        send(port, OFF_COMMANDS[channel - 1])
        off = acknowledgement(channel, "OFF")
        if expect(port, off, acknowledgement(channel, "DONE")) != off:
            expect(port, off)
    elif version in ("PUMP V3", "PUMP V4"):
        status = read_output_states(port, version)
        if status.split().count("ON") > 1:
            raise PumpError("Multiple outputs unexpectedly report ON. Use pump off to stop all outputs.")
        if status.startswith("D9 ON "):
            stop(port)
    else:
        stop(port)


def require_idle_output(port, channel, version):
    if channel > 1 and "ON" in read_output_states(port, version).split():
        raise PumpError(f"End the current pump run before starting pump {channel}.")


def start_manual(port, channel=1):
    version = channel_firmware(port, channel)
    if version == "PUMP V1":
        raise PumpError("Upload the updated timed_pump.ino to enable manual ON. Timed pulses work with this firmware.")
    require_idle_output(port, channel, version)
    try:
        send(port, ON_COMMANDS[channel - 1])
        expect(port, acknowledgement(channel, "ON"))
    except (OSError, PumpError):
        with suppress(OSError, PumpError):
            if channel > 1:
                send(port, OFF_COMMANDS[channel - 1])
            else:
                stop(port)
        raise


def keep_manual_on(port, channel=1):
    if channel not in CHANNELS:
        raise ValueError("Select a pump from 1 to 4.")
    send(port, KEEPALIVE_COMMANDS[channel - 1])
    expect(port, acknowledgement(channel, "ALIVE"))


def pulse_duration_ms(seconds):
    if not math.isfinite(seconds) or not 0.1 <= seconds <= 2.0:
        raise ValueError("Pulse duration must be between 0.1 and 2.0 seconds")
    return round(seconds * 1000)


def pulse(port, seconds, *, before_pulse=None, channel=1):
    duration_ms = pulse_duration_ms(seconds)
    version = channel_firmware(port, channel)
    require_idle_output(port, channel, version)
    if before_pulse is not None:
        before_pulse()
    try:
        prefix = PULSE_PREFIXES[channel - 1]
        send(port, f"{prefix}{duration_ms:04d}\n".encode("ascii"))
        expect(port, acknowledgement(channel, "ON"))
        port.timeout = seconds + 1.0
        expect(port, acknowledgement(channel, "DONE"))
    except (OSError, PumpError, KeyboardInterrupt):
        # The Nano times the pulse even when the connection is unavailable.
        with suppress(OSError, PumpError):
            send(port, OFF_COMMANDS[channel - 1])
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="Arduino serial device")
    parser.add_argument("--channel", choices=CHANNELS, type=int,
                        help="Select a pump from 1 to 4. With no channel, off stops all pumps.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("off", help="Switch off the selected outputs and check the reply")
    commands.add_parser("firmware", help="Read the pump firmware version")
    commands.add_parser("status", help="Read the commanded output states")
    pulse_parser = commands.add_parser("pulse", help="Run a supervised timed pulse")
    pulse_parser.add_argument("seconds", type=float)
    args = parser.parse_args()

    try:
        with open_pump(args.port) as port:
            if args.command == "firmware":
                print(channel_firmware(port, args.channel or 1))
            elif args.command == "status":
                print(output_status(port, args.channel or 1))
            elif args.command == "pulse":
                if args.channel in (None, 1):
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
