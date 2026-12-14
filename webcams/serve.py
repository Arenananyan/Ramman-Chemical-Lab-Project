"""Run the local two-webcam page."""
import argparse
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
from threading import Lock

WEB_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(WEB_ROOT.parent))
from experiment.manager import Experiment
from experiment.lab_assistant import ChatFailure

EXPOSURE_SCRIPTS = {
    "darwin": WEB_ROOT.parent / "camera-exposure-macos.sh",
    "linux": WEB_ROOT.parent / "camera-exposure.sh",
}
exposure_lock = Lock()
experiment = Experiment()


def apply_exposure():
    script = EXPOSURE_SCRIPTS.get(sys.platform)
    if script is None:
        return False, "No camera exposure script for this operating system."
    with exposure_lock:
        try:
            result = subprocess.run(
                ["bash", str(script)], capture_output=True, text=True, timeout=25
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            return False, str(error)
    details = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
    return result.returncode == 0, details


class DeskServer(ThreadingHTTPServer):
    # Browsers fetch scripts, styles and camera assets in parallel on page load.
    request_queue_size = 128


class WebcamHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_ROOT), **kwargs)

    def do_GET(self):
        if self.path == "/experiment/status":
            self.reply_json(experiment.available())
            return
        if self.path == "/experiment/connections":
            self.reply_json(experiment.connections())
            return
        super().do_GET()

    def do_POST(self):
        if self.path not in {"/camera-exposure", "/experiment/chat", "/experiment/pump-keepalive", "/experiment/delete-thread"}:
            self.send_error(404)
            return
        port = self.server.server_port
        origins = {f"http://localhost:{port}", f"http://127.0.0.1:{port}"}
        if self.headers.get("Origin") not in origins:
            self.send_error(403)
            return
        if self.path in {"/experiment/chat", "/experiment/pump-keepalive", "/experiment/delete-thread"}:
            try:
                size = int(self.headers.get("Content-Length", "0"))
                # Two Full HD camera PNGs, including their base64 encoding and JSON envelope.
                limit = 128 if self.path == "/experiment/pump-keepalive" else 24 * 1024 * 1024
                if not 0 < size <= limit:
                    raise ValueError("Experiment request is missing or too large.")
                request = json.loads(self.rfile.read(size))
                if not isinstance(request, dict):
                    raise ValueError("Expected a JSON object.")
                if self.path == "/experiment/pump-keepalive":
                    token = request.get("token")
                    active = (isinstance(token, str) and not experiment.simulation_only
                              and experiment.pump.keepalive(token))
                    self.reply_json({"active": active})
                elif self.path == "/experiment/delete-thread":
                    self.reply_json(experiment.delete_thread(request))
                else:
                    self.reply_json(experiment.chat(request))
            except ChatFailure as error:
                self.reply_json({"error": str(error), "retryable": True}, 503)
            except (ValueError, TypeError) as error:
                self.reply_json({"error": str(error)}, 400)
            return
        if experiment.simulation_only:
            self.reply_json({"error": "Camera controls are disabled in simulation-only mode."}, 403)
            return
        ok, details = apply_exposure()
        if not ok:
            self.log_error("Camera exposure: %s", details)
        self.reply_json({"ok": ok}, 200 if ok else 503)

    def reply_json(self, value, status=200):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8768)
    parser.add_argument("--simulation-only", action="store_true", help="Disable camera and live hardware controls")
    parser.add_argument("--keep-camera-settings", action="store_true",
                        help="Keep the existing exposure settings when restarting the desk")
    parser.add_argument("--scientist", choices=("auto", "codex"), default="auto",
                        help="Use Codex CLI for lab chat and the simulated decision, or Groq when configured")
    args = parser.parse_args()
    experiment = Experiment(simulation_only=args.simulation_only, use_codex=args.scientist == "codex")
    with DeskServer(("127.0.0.1", args.port), WebcamHandler) as server:
        if not args.simulation_only and not args.keep_camera_settings:
            ok, details = apply_exposure()
            print(f"Camera exposure {'applied' if ok else 'failed'}: {details}", flush=True)
        print(f"Experiment desk: http://localhost:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            experiment.pump.close()
