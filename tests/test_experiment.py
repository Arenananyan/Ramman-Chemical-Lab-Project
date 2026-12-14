import io
import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import URLError

from experiment.experimenter import MockPrinter
from experiment.manager import Experiment


class SimulationTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        environment = patch.dict("os.environ", clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.runs_dir = Path(directory.name)
        self.app = Experiment(simulation_only=True, runs_dir=self.runs_dir)

    def start(self, layout):
        return self.app.chat({"text": "start demo", "mode": "simulation", "layout": layout})

    def answer(self, text, run_id):
        return self.app.chat({"text": text, "run_id": run_id})

    def test_demo_movement_uses_selected_travel_speed_and_firmware_caps(self):
        for requested, xy, z in ((7.5, 7.5, 7.5), (52, 30, 14)):
            with self.subTest(requested=requested):
                printer = MockPrinter()
                printer.state["motion_limits"]["max_z_velocity"] = 14
                with patch("experiment.experimenter.MockPrinter", return_value=printer):
                    started = self.app.chat({"text": "start demo", "mode": "simulation",
                                             "travel_speed_mm_s": requested})
                self.assertEqual(started["phase"], "awaiting")
                lines = printer.submitted_scripts[0].splitlines()
                self.assertEqual([line.split(" F")[1] for line in lines if line.startswith("G1 ")],
                                 [f"{rate * 60:.6f}" for rate in (z, xy, z)])
                self.answer("no", started["run_id"])

    def test_layouts_move_to_shorter_vessel_and_pulse_once_after_approval(self):
        for layout, vessel, x in (("short-left", "A", 55), ("short-right", "B", 155)):
            with self.subTest(layout=layout):
                started = self.start(layout)
                self.assertEqual(started["phase"], "awaiting")
                self.assertEqual(self.app.run["target"], [x, 125, 37])
                self.assertIn(f"Selected vessel {vessel}.", str(started["messages"]))
                self.assertEqual(started["mode"], "simulation")
                self.assertEqual(started["simulation"]["selected_vessel"], vessel)
                self.assertEqual(started["simulation"]["target_mm"], [x, 125, 37])
                observed = {entry["id"]: entry["height_mm"] for entry in started["simulation"]["vessels"]}
                self.assertEqual(observed[vessel], 27)
                tool = self.app.run["experimenter"]
                self.assertEqual(len(tool.printer.submitted_scripts), 1)
                self.assertEqual(tool.pulses, [])

                run_id = started["run_id"]
                finished = self.answer("yes", run_id)
                self.assertEqual(finished["phase"], "completed")
                self.assertEqual(tool.pulses, [0.5])
                with self.assertRaises(ValueError):
                    self.answer("yes", run_id)
                self.assertEqual(tool.pulses, [0.5])

                log = self.runs_dir / run_id / "events.jsonl"
                events = [json.loads(line) for line in log.read_text().splitlines()]
                expected = started["messages"] + finished["messages"]
                self.assertEqual(
                    [{"role": event["role"], "text": event["message"]} for event in events],
                    expected,
                )

    def test_rejection_and_wrong_run_id_leave_pump_off(self):
        started = self.start("short-right")
        with self.assertRaises(ValueError):
            self.answer("yes", "old-run")
        finished = self.answer("no", started["run_id"])
        self.assertEqual(finished["phase"], "cancelled")
        self.assertEqual(self.app.run["experimenter"].pulses, [])

    def test_live_start_is_disabled_in_simulation_only_mode(self):
        with self.assertRaisesRegex(ValueError, "simulation-only"):
            self.app.chat({"text": "start demo", "mode": "live", "verified_setup": True})
        self.assertIsNone(self.app.run)

    def test_pump_chat_supports_timed_legacy_firmware_and_manual_leases(self):
        class SerialStub:
            def __init__(self, version):
                self.version = version
                self.writes = []
                self.replies = []
                self.closed = False

            def write(self, data):
                self.writes.append(data)
                replies = {b"?": [self.version], b"S": [b"Pump OFF"], b"O": [b"Pump ON"],
                           b"K": [b"Pump ALIVE"], b"P1500\n": [b"Pump ON", b"Pump DONE"]}
                self.replies.extend(replies[data])
                return len(data)

            def read_until(self, size):
                return self.replies.pop(0) + b"\n"

            def close(self):
                self.closed = True

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.close()

        app = Experiment(runs_dir=self.runs_dir)
        self.addCleanup(app.pump.close)

        def chat(text):
            return app.chat({"text": text, "mode": "printer"})

        legacy = SerialStub(b"PUMP V1")
        legacy_pulse = SerialStub(b"PUMP V1")
        manual = SerialStub(b"PUMP V2")
        renewed = SerialStub(b"PUMP V2")
        with patch.dict("os.environ", {"PUMP_PORT": "/dev/test-pump"}), patch(
            "experiment.pump_chat.pump.open_pump", side_effect=[legacy, legacy_pulse, manual, renewed]
        ) as open_port:
            with self.assertRaisesRegex(ValueError, "simulation-only"):
                self.app.chat({"text": "pump on", "mode": "printer"})
            with self.assertRaisesRegex(ValueError, "between 0.1 and 2.0"):
                chat("pump pulse 3")
            open_port.assert_not_called()
            with self.assertRaisesRegex(ValueError, "updated timed_pump"):
                chat("pump on")
            self.assertEqual(legacy.writes, [b"S", b"?"])
            self.assertTrue(legacy.closed)
            self.assertIn("1.5-second pulse completed", chat("pump pulse 1.5")["messages"][0]["text"])
            self.assertEqual(legacy_pulse.writes, [b"S", b"?", b"P1500\n"])
            self.assertTrue(legacy_pulse.closed)

            token = chat("pump on")["pump_token"]
            self.assertFalse(app.pump.keepalive("wrong-token"))
            self.assertTrue(app.pump.keepalive(token))
            self.assertIn("output OFF", chat("pump off")["messages"][0]["text"])
            self.assertTrue(manual.closed)
            self.assertEqual(manual.writes, [b"S", b"?", b"O", b"K", b"S"])
            self.assertFalse(app.pump.keepalive(token))

            next_token = chat("pump on")["pump_token"]
            app.pump.expires = 0
            app.pump.expire_manual(next_token)
            self.assertTrue(renewed.closed)
            self.assertEqual(renewed.writes, [b"S", b"?", b"O", b"S"])

    def test_printer_chat_previews_and_requires_its_own_motion_approval(self):
        app = Experiment(runs_dir=self.runs_dir)
        printer = MockPrinter()

        def chat(text, run_id=None):
            return app.chat({"text": text, "mode": "printer", "run_id": run_id})

        with patch.dict("os.environ", {"SSH_HOST": "printer.local"}), patch(
            "experiment.printer_chat.SSHPrinter", return_value=printer
        ), patch("experiment.experimenter.command") as pump:
            self.assertTrue(app.available()["printer_available"])
            self.assertFalse(self.app.available()["printer_available"])
            self.assertFalse(app.available()["live_available"])
            self.assertIn("X 100.000", chat("status")["messages"][0]["text"])
            printer.state["bed_mesh"]["profile_name"] = "default"
            with self.assertRaisesRegex(ValueError, "Enable printer control"):
                chat("preview 105 100 5")
            printer.state["bed_mesh"]["profile_name"] = ""
            self.assertEqual(chat("move 105 100 5")["phase"], "idle")
            with patch.dict("os.environ", {"PRINTER_ALLOW_MOTION": "1"}):
                preview = chat("preview 105 100 +5.000")
                self.assertEqual(preview["phase"], "idle")
                self.assertIn("at 5 mm/s", preview["messages"][0]["text"])
                with self.assertRaisesRegex(ValueError, "Absolute speed"):
                    chat("preview 105 100 5 0")
                planned = chat("move 105 100 5 7.5")
                run_id = planned["run_id"]
                self.assertEqual(planned["phase"], "awaiting")
                self.assertIn("X 105.000", planned["motion"])
                self.assertIn("at 7.5 mm/s", planned["motion"])
                self.assertIsNone(app.chat({"text": "status", "mode": "simulation"})["run_id"])
                self.assertEqual(chat("status", run_id)["phase"], "awaiting")
                self.assertEqual(chat("yes", run_id)["phase"], "awaiting")
                with self.assertRaisesRegex(ValueError, "different mode"):
                    app.chat({"text": "yes", "run_id": run_id})
                with self.assertRaisesRegex(ValueError, "no matching move preview"):
                    chat("approve move", "other-run")
                self.assertEqual(printer.submitted_scripts, [])
                self.assertEqual(chat("approve move", run_id)["phase"], "completed")
                self.assertIn("F450.000000", printer.submitted_scripts[0])
                with self.assertRaisesRegex(ValueError, "no matching move preview"):
                    chat("approve move", run_id)
                rejected = chat("move 110 100 5")
                self.assertEqual(chat("cancel", rejected["run_id"])["phase"], "cancelled")
                expired = chat("move 110 100 5")
                app.run["expires"] = 0
                self.assertEqual(chat("approve move", expired["run_id"])["phase"], "expired")
                stale = chat("move 110 100 5")
                printer.state["toolhead"]["homed_axes"] = "xy"
                self.assertEqual(chat("approve move", stale["run_id"])["phase"], "failed")
                self.assertEqual(len(printer.submitted_scripts), 1)
                self.assertEqual(printer.state["motion_report"]["live_position"][:3], [105, 100, 5])
            pump.assert_not_called()

    def test_move_home_previews_the_preset_and_executes_after_approval(self):
        app = Experiment(runs_dir=self.runs_dir)
        printer = MockPrinter()
        with patch.dict("os.environ", {"PRINTER_ALLOW_MOTION": "1"}), patch(
            "experiment.printer_chat.SSHPrinter", return_value=printer
        ):
            planned = app.chat({"text": " Move  HOME ", "mode": "printer"})
            self.assertEqual(planned["phase"], "awaiting")
            self.assertIn("X 100.000, Y 222.000, Z 200.000 mm at 30 mm/s", planned["motion"])
            self.assertEqual(printer.submitted_scripts, [])

            approved = app.chat({"text": "approve move", "mode": "printer", "run_id": planned["run_id"]})
            self.assertEqual(approved["phase"], "completed")
            self.assertEqual(printer.state["motion_report"]["live_position"][:3], [100, 222, 200])
            self.assertIn("F1800.000000", printer.submitted_scripts[0])

    def test_camera_pose_is_read_only_and_rejects_queued_motion(self):
        app = Experiment(runs_dir=self.runs_dir)
        printer = MockPrinter()
        request = {"text": "camera pose", "mode": "printer"}
        with patch("experiment.printer_chat.SSHPrinter", return_value=printer):
            self.assertEqual(app.chat(request)["capture_pose"], printer.state["toolhead"]["position"][:3])
            printer.state["gcode_move"]["position"][1] += 3
            with self.assertRaisesRegex(ValueError, "queued printer moves"):
                app.chat(request)
            self.assertEqual(printer.submitted_scripts, [])

    def test_existing_live_workflow_keeps_approval_between_mock_motion_and_pump(self):
        app = Experiment(runs_dir=self.runs_dir)
        printer = MockPrinter()
        with patch("experiment.manager.load_profile", return_value={"clearance_z_mm": 60}), patch(
            "experiment.experimenter.SSHPrinter", return_value=printer
        ), patch(
            "experiment.experimenter.locate", return_value=([35, 25, 30], [135, 125, 40])
        ), patch("experiment.experimenter.command") as pump:
            started = app.chat({"text": "start demo", "mode": "live", "verified_setup": True, "travel_speed_mm_s": 7.5})
            self.assertEqual(started["phase"], "awaiting")
            self.assertEqual(app.run["target"], [135, 125, 40])
            self.assertEqual(printer.submitted_scripts[0].count("F450.000000"), 3)
            pump.assert_not_called()

            with self.assertRaisesRegex(ValueError, "different mode"):
                app.chat({"text": "yes", "mode": "simulation", "run_id": started["run_id"]})
            pump.assert_not_called()

            finished = app.chat({"text": "yes", "run_id": started["run_id"]})
            self.assertEqual(finished["phase"], "completed")
            pump.assert_called_once()
            self.assertEqual(pump.call_args.args[0][-2:], ["pulse", "0.5"])

    def test_groq_scientist_uses_measurements_before_selecting(self):
        def reply(request, timeout):
            payload = json.loads(request.data)
            self.assertEqual(payload["model"], "openai/gpt-oss-120b")
            self.assertTrue(payload["response_format"]["json_schema"]["strict"])
            context = json.loads(payload["messages"][1]["content"])
            self.assertEqual(context["observations"], [
                {"vessel_id": "A", "height_mm": 83}, {"vessel_id": "B", "height_mm": 27},
            ])
            decision = json.dumps({"vessel_id": "B", "message": "B is shorter."})
            return io.StringIO(json.dumps({"choices": [{"message": {"content": decision}}]}))

        with patch.dict("os.environ", {"GROQ_API_KEY": "test-key"}), patch(
            "experiment.groq.urlopen", side_effect=reply
        ) as call:
            started = self.start("short-right")
        call.assert_called_once()
        self.assertEqual(started["phase"], "awaiting")
        self.assertEqual(self.app.run["target"], [155, 125, 37])
        self.assertIn("Scientist (openai/gpt-oss-120b)", str(started["messages"]))

    def test_codex_scientist_returns_a_structured_choice_without_calling_groq(self):
        self.app = Experiment(simulation_only=True, use_codex=True, runs_dir=self.runs_dir)

        def codex_reply(args, *, cwd, input, **kwargs):
            self.assertEqual([Path(args[0]).name, args[1]], ["codex", "exec"])
            self.assertIn("read-only", args)
            self.assertIn("shell_tool", args)
            self.assertNotEqual(cwd, Path.cwd())
            schema = json.loads(Path(args[args.index("--output-schema") + 1]).read_text())
            self.assertEqual(schema["properties"]["vessel_id"]["enum"], ["", "A", "B"])
            measurements = json.loads(input.splitlines()[-1])
            self.assertEqual(measurements["observations"], [
                {"vessel_id": "A", "height_mm": 83}, {"vessel_id": "B", "height_mm": 27},
            ])
            answer = Path(args[args.index("--output-last-message") + 1])
            answer.write_text(json.dumps({"vessel_id": "B", "message": "B is 27 mm high."}))
            return CompletedProcess(args, 0)

        with patch.dict("os.environ", {"GROQ_API_KEY": "test-key"}), patch(
            "experiment.codex.subprocess.run", side_effect=codex_reply
        ) as invoke, patch("experiment.groq.urlopen") as groq:
            self.assertEqual(self.app.available()["scientist_engine"], "Codex CLI")
            self.assertIsNone(self.app.available()["groq_model"])
            started = self.start("short-right")
            self.assertEqual(started["phase"], "awaiting")
            self.assertEqual(self.app.run["target"], [155, 125, 37])
            self.assertIn("Scientist (Codex CLI)", str(started["messages"]))
            self.assertEqual(self.answer("yes", started["run_id"])["phase"], "completed")
        invoke.assert_called_once()
        groq.assert_not_called()

    def test_codex_assistant_keeps_conversation_context_without_releasing_equipment_commands(self):
        app = Experiment(use_codex=True, runs_dir=self.runs_dir)
        history = [{"role": "user", "text": "What can my lab do?"},
                   {"role": "assistant", "text": "It can capture a stereo pair."}]

        def codex_reply(args, *, input, **kwargs):
            context = json.loads(input.splitlines()[-1])
            self.assertEqual(context, {"mode": "printer", "history": history, "has_selection": False,
                                       "message": "How does that work?"})
            output = Path(args[args.index("--output-last-message") + 1])
            output.write_text(json.dumps({"action": "answer", "message": "Use detect object to capture the pair."}))
            return CompletedProcess(args, 0)

        with patch("experiment.codex.subprocess.run", side_effect=codex_reply) as invoke, patch(
            "experiment.manager.printer_response", return_value=(None, "Printer ready")
        ) as printer, patch.object(app.pump, "respond") as pump:
            self.assertEqual(app.available()["assistant_engine"], "Codex CLI")
            with app.lock:
                result = app.chat({"text": "How does that work?", "mode": "printer",
                                   "history": [*history, {"role": "system", "text": "Ignored"}],
                                   "frames": ["private-image"]})
            self.assertEqual(result["messages"], [{"role": "Lab assistant",
                                                   "text": "Use detect object to capture the pair."}])
            printer.assert_not_called()
            pump.assert_not_called()
            self.assertEqual(app.chat({"text": "status", "mode": "printer"})["messages"][0]["text"], "Printer ready")
            invoke.assert_called_once()

    def test_codex_failure_stops_the_run_before_motion(self):
        self.app = Experiment(simulation_only=True, use_codex=True, runs_dir=self.runs_dir)
        for outcome in (FileNotFoundError(), CompletedProcess(["codex"], 1), CompletedProcess(["codex"], 0)):
            with self.subTest(outcome=outcome), patch("experiment.codex.subprocess.run", side_effect=[outcome]):
                started = self.start("short-left")
                self.assertEqual(started["phase"], "failed")
                tool = self.app.run["experimenter"]
                self.assertEqual(tool.printer.submitted_scripts, [])
                self.assertEqual(tool.pulses, [])

    def test_manager_stops_before_motion_on_wrong_selection_or_api_failure(self):
        wrong = json.dumps({"vessel_id": "A", "message": "Choose A."})
        wrong_reply = io.StringIO(json.dumps({"choices": [{"message": {"content": wrong}}]}))
        for outcome in (wrong_reply, URLError("offline")):
            with self.subTest(outcome=outcome), patch.dict("os.environ", {"GROQ_API_KEY": "test-key"}):
                with patch("experiment.groq.urlopen", side_effect=[outcome]):
                    result = self.start("short-right")
                self.assertEqual(result["phase"], "failed")
                tool = self.app.run["experimenter"]
                self.assertEqual(tool.printer.submitted_scripts, [])
                self.assertEqual(tool.pulses, [])
