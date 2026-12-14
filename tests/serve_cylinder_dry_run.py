"""Run the Lab Agents cylinder loop on localhost:8770 with synthetic equipment.

Detect the object, preview the approach, approve the pulse and return home.
For another capture, preview and approve `move 100 222.94 200`.
"""
from collections import deque
from contextlib import ExitStack
import argparse
import os
from pathlib import Path
import re
import sys
import time
from unittest.mock import patch
from urllib.parse import urlsplit

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "webcams"))
import serve
from experiment.experimenter import MockPrinter
from experiment.glass_pump import calibration_info
from experiment.manager import Experiment
from experiment.pump_chat import pump
from case_fit import project
from measure_point import cameras_for_size, load_registration


def cylinder_images(pair=None, *, slide=False):
    if pair or slide:
        if slide:
            from test_glass_slide import slide_pair
            views = slide_pair("slide-three-drops.png")
        else:
            combined = cv2.imread(str(pair))
            if combined is None or combined.shape != (1080, 3840, 3):
                raise ValueError("Choose an original 3840 × 1080 combined stereo image.")
            views = np.hsplit(combined, 2)
        return {f"/dry-run/{side}.png": cv2.imencode(".png", view)[1].tobytes()
                for side, view in zip(("first", "second"), views)}
    profile, calibration = load_registration()
    size = (1920, 1080)
    normal = np.array(profile["paper_plane_stereo"][:3])
    a, b, c = normal
    angles = np.arange(360) * np.pi / 180
    x, y = 80 + 20.2 * np.cos(angles), 105 + 20.2 * np.sin(angles)
    base = np.column_stack((x, y, -(a*x + b*y + profile["paper_plane_stereo"][3]) / c))
    top = base + 53.3 * normal / np.linalg.norm(normal)
    frames = {}
    for side, camera in zip(("first", "second"), cameras_for_size(calibration, size, same_framing=True)):
        image = np.full((1080, 1920, 3), 206, np.uint8)
        rings = [np.rint(16 * project(ring, camera)).astype(np.int32) for ring in (base, top)]
        cv2.fillConvexPoly(image, cv2.convexHull(np.vstack(rings)), (108,116,127), cv2.LINE_AA, shift=4)
        cv2.fillConvexPoly(image, rings[1], (51,66,85), cv2.LINE_AA, shift=4)
        for mark in profile["registration_points"]:
            xy = project(np.array([mark["stereo_xyz_mm"]]), camera)[0]
            cv2.circle(image, np.rint(xy).astype(int), 5, (22,22,22), -1)
        frames[f"/dry-run/{side}.png"] = cv2.imencode(".png", image)[1].tobytes()
    return frames


class Board:
    """In-memory responses for the production pump driver's serial commands."""
    def __init__(self, device, version="PUMP V4"):
        self.replies = deque()
        self.manual = None
        self.version = version

    def write(self, data):
        channels = pump.CHANNELS if self.version == "PUMP V4" else (1, 2)
        if data == b"?":
            self.replies.append(self.version.encode("ascii"))
        elif data == b"I":
            states = (f"D{8 + channel} {'ON' if self.manual == channel else 'OFF'}" for channel in channels)
            self.replies.append(" ".join(states).encode("ascii"))
        else:
            self.write_output(data, channels)
        return len(data)

    def write_output(self, data, channels):
        if data == b"S":
            self.manual = None
            self.replies.append(b"Pump OFF")
            return
        for channel in channels:
            index = channel - 1
            if data == pump.OFF_COMMANDS[index]:
                if self.manual == channel:
                    self.manual = None
                self.replies.append(pump.acknowledgement(channel, "OFF"))
                return
            if data == pump.ON_COMMANDS[index] and self.manual is None:
                self.manual = channel
                self.replies.append(pump.acknowledgement(channel, "ON"))
                return
            if data == pump.KEEPALIVE_COMMANDS[index] and self.manual == channel:
                self.replies.append(pump.acknowledgement(channel, "ALIVE"))
                return
            pulse = re.fullmatch(rb"([PpQq])([0-9]{4})\n", data)
            if (pulse and pulse[1].decode("ascii") == pump.PULSE_PREFIXES[index] and self.manual is None
                    and 100 <= int(pulse[2]) <= 2000):
                self.replies.extend(pump.acknowledgement(channel, state) for state in ("ON", "DONE"))
                return
        self.replies.append(b"ERR COMMAND")

    def read_until(self, size):
        return self.replies.popleft() + b"\n" if self.replies else b""

    def close(self):
        self.replies.clear()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class TimedPWMBoard(Board):
    """Simulate the accepted/done/stop replies in timed_pwm_pump.ino."""
    def __init__(self, device):
        super().__init__(device)
        self.pump_protocol = pump.PWM_FIRMWARE
        self.pwm_done = set()
        self.timeout = .5
        self.deadlines = {}

    def queue_completions(self):
        now = time.monotonic()
        for channel, deadline in list(self.deadlines.items()):
            if now >= deadline:
                self.replies.append(f"{channel} Done".encode("ascii"))
                del self.deadlines[channel]

    @property
    def in_waiting(self):
        self.queue_completions()
        return sum(len(line) + 1 for line in self.replies)

    def write(self, data):
        self.queue_completions()
        if data in (b"0\n", b"P1 0\n", b"P2 0\n"):
            if data == b"0\n":
                self.deadlines.clear()
            else:
                self.deadlines.pop(int(data[1:2]), None)
            self.replies.append(b"Stopped")
        else:
            match = re.fullmatch(rb"P([12]) (-?\d+) (\d+\.\d{3})\n", data)
            if match and 1 <= abs(int(match[2])) <= 100 and float(match[3]) > 0:
                self.deadlines[int(match[1])] = time.monotonic() + float(match[3])
                self.replies.append(match[1] + b" Accepted")
            else:
                self.replies.append(b"Invalid power")
        return len(data)

    def read_until(self, size):
        if not self.in_waiting and self.deadlines:
            until_next = max(0, min(self.deadlines.values()) - time.monotonic())
            time.sleep(min(self.timeout, until_next))
            self.queue_completions()
        return super().read_until(size)


class DryRun(Experiment):
    def __init__(self):
        super().__init__(use_codex=False)
        self.coordinator = None
        self.assistant = None
        self.scientist = None

    def available(self):
        calibration, _ = calibration_info()
        return {**calibration, "simulation_only": False, "live_available": False, "printer_available": True,
                "assistant_engine": None, "scientist_engine": "Dry run", "groq_model": None}

    def chat(self, request):
        if request.get("mode") != "printer":
            raise ValueError("Choose Printer control on the dry-run desk.")
        return super().chat(request)


class Handler(serve.WebcamHandler):
    def end_headers(self):
        self.send_header("Permissions-Policy", "camera=(), microphone=()")
        super().end_headers()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            index = (serve.WEB_ROOT / "index.html").read_text()
            index = index.replace("</head>", '<script src="/dry-run/cameras.js"></script></head>')
            index = index.replace('<header class="topbar">', '<div style="text-align:center;background:#5a3200;color:white;padding:4px" role="note">Simulated printer and pump · Տպիչի և պոմպի նմանակում <button type="button" id="dry-capture-pose">Preview capture pose · Նկարահանման դիրք</button></div><header class="topbar">')
            data, mime = index.encode(), "text/html; charset=utf-8"
        elif path == "/dry-run/cameras.js":
            data, mime = Path(__file__).with_name("dry_run_cameras.js").read_bytes(), "text/javascript"
        elif path in self.server.frames:
            data, mime = self.server.frames[path], "image/png"
        else:
            return super().do_GET()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--slide", action="store_true", help="Replay the three-drop glass slide fixture")
    source.add_argument("--pair", type=Path, help="Use a saved Full HD combined camera pair for both virtual cameras")
    parser.add_argument("--pwm", action="store_true", help="Simulate the two-channel timed PWM sketch")
    parser.add_argument("--port", type=int, default=8770, help="Local simulator port (0 chooses a free port)")
    args = parser.parse_args()
    frames = cylinder_images(args.pair, slide=args.slide)
    printer = MockPrinter()
    for obj, field in (("motion_report","live_position"), ("toolhead","position"),
                       ("gcode_move","position"), ("gcode_move","gcode_position")):
        printer.state[obj][field][:3] = [100, 222.94, 200]
    printer.state["toolhead"]["print_time"] = 43
    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {"PRINTER_ALLOW_MOTION":"1", "PUMP_PORT":"simulated"}))
        if args.slide or args.pair:
            # Replay captures with the checked-in calibration regardless of the workstation's tooling.
            stack.enter_context(patch("experiment.dry_run.TOOL_OFFSETS", ROOT / "profiles/tool-offsets.raman-20261205.json"))
        stack.enter_context(patch("experiment.printer_chat.SSHPrinter", return_value=printer))
        stack.enter_context(patch.object(pump, "open_pump", TimedPWMBoard if args.pwm else Board))
        stack.enter_context(patch.object(serve, "apply_exposure", return_value=(True, "Synthetic cameras")))
        serve.experiment = DryRun()
        stack.callback(serve.experiment.pump.close)
        server = stack.enter_context(serve.DeskServer(("127.0.0.1", args.port), Handler))
        server.frames = frames
        print(f"Lab dry run at http://localhost:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
