"""Exercise the marked-cylinder web chat workflow against recorded images and virtual devices."""
from base64 import b64encode
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import cv2

from experiment import dry_run
from experiment.experimenter import MockPrinter
from experiment.manager import Experiment
from experiment.pump_chat import pump
from serve_cylinder_dry_run import Board, TimedPWMBoard
from test_replacement_bed import cropped_pair


class CylinderPulseWebTests(TestCase):
    def setUp(self):
        self.app = Experiment(use_codex=False)
        self.printer = MockPrinter()
        for group, field in (("motion_report", "live_position"), ("toolhead", "position"),
                             ("gcode_move", "position"), ("gcode_move", "gcode_position")):
            self.printer.state[group][field][:3] = [100, 222, 200]
        self.printer.state["toolhead"]["print_time"] = 31.
        self.enterContext(patch("experiment.printer_chat.SSHPrinter", return_value=self.printer))
        self.enterContext(patch.dict("os.environ", {"PRINTER_ALLOW_MOTION": "1", "PUMP_PORT": "simulated"}))
        self.enterContext(patch("experiment.dry_run.time.sleep"))
        board = self.board = Board("simulated", version="PUMP V3")
        directory = self.enterContext(TemporaryDirectory())
        self.offsets = Path(directory) / "tool-offsets.local.json"
        self.enterContext(patch.object(dry_run, "TOOL_OFFSETS", self.offsets))
        original_write = board.write
        self.serial = []

        def record_write(data):
            self.serial.append((data, self.position()))
            return original_write(data)

        self.enterContext(patch.object(board, "write", side_effect=record_write))
        self.enterContext(patch.object(pump, "open_pump", return_value=board))
        self.keys = {"thread_id": "desk", "capture_id": "original-pair", "setup_id": "dec3"}

    def position(self):
        return self.printer.state["motion_report"]["live_position"][:3]

    def send(self, command, **fields):
        return self.app.chat({"mode": "printer", "text": command, **self.keys, **fields})

    def detected(self, command="start cylinder pump run", **settings):
        prep = self.send(command, **settings)
        self.assertEqual(prep["dry_stage"], "prepare")
        self.assertEqual(self.printer.submitted_scripts, [])
        capture = self.send("approve dry preparation", run_id=prep["run_id"], clearance_confirmed=True)
        self.assertEqual(capture["dry_stage"], "capture")
        run_id = capture["run_id"]
        self.send("begin capture", run_id=run_id, image_size=[1920, 1080], camera_ids=["c1", "c2"],
                  registration="replacement-bed")
        self.assertFalse(self.send("finish capture", run_id=run_id)["pose_error"])
        pair = cropped_pair("replacement-bed-marked-apex.png", [(832, 348), (725, 323)])
        frames = [b64encode(cv2.imencode(".png", im)[1]).decode("ascii") for im in pair]
        detected = self.send("detect dry cylinder", run_id=run_id, frames=frames)
        self.assertEqual(detected["dry_stage"], "target")
        self.assertAlmostEqual(detected["apex_mark"]["height_above_paper_mm"], 81.67, delta=.2)
        return detected["run_id"]

    def arrive(self, channel=None):
        run_id = self.detected()
        limits = {"target_z": 85, "pulse_seconds": 2}
        if channel is not None:
            limits["cylinder_pump_channel"] = channel
        review = self.send("preview dry run", run_id=run_id, **limits)
        self.assertEqual(review["dry_stage"], "review")
        self.assertEqual(review["pulse_seconds"], 2)
        self.assertEqual(review["cylinder_pump_channel"], channel or 1)
        if channel == 2:
            before = list(self.printer.submitted_scripts)
            for proof in ({}, {"cylinder_pump_channel": 1}):
                with self.subTest(proof=proof), self.assertRaises(ValueError):
                    self.send("approve dry run", run_id=review["run_id"], clearance_confirmed=True,
                              target_z=85, pulse_seconds=2, **proof)
            self.assertEqual(self.printer.submitted_scripts, before)
        waiting = self.send("approve dry run", run_id=review["run_id"], clearance_confirmed=True, **limits)
        self.assertEqual(waiting["dry_stage"], "at_target", waiting["messages"])
        self.assertEqual(waiting["cylinder_pump_channel"], channel or 1)
        self.assertNotEqual(waiting["run_id"], review["run_id"])
        x, y, z = self.position()
        self.assertAlmostEqual(x, 132.45, delta=.3)
        self.assertAlmostEqual(y, 97.75, delta=.3)
        self.assertEqual(z, 85)
        self.assertTrue(self.serial)
        self.assertTrue(all(data in (b"S", b"?", b"I") for data, _ in self.serial))
        return {"run_id": waiting["run_id"], "receiver_confirmed": True, **limits}

    def test_selected_d10_survives_status_and_pulses_only_d10_at_target(self):
        proof = self.arrive(channel=2)
        parked = self.position()
        restored = self.send("cylinder run status", run_id=proof["run_id"])
        self.assertEqual(restored["cylinder_pump_channel"], 2)
        self.assertEqual(restored["dry_stage"], "at_target")
        self.assertNotIn("pump_channel", restored)  # A standalone pulse has a separate approval.
        for wrong_channel in (1, True, "2"):
            with self.subTest(wrong_channel=wrong_channel), self.assertRaises(ValueError):
                self.send("approve cylinder pulse", **{**proof, "cylinder_pump_channel": wrong_channel})
        without_channel = {key: value for key, value in proof.items() if key != "cylinder_pump_channel"}
        with self.assertRaises(ValueError):
            self.send("approve cylinder pulse", **without_channel)
        self.assertTrue(all(data in (b"S", b"?", b"I") for data, _ in self.serial))

        result = self.send("approve cylinder pulse", **proof)
        self.assertEqual(result["phase"], "completed", result["messages"])
        self.assertEqual([(data, pos) for data, pos in self.serial if data[:1] in (b"P", b"p")],
                         [(b"p2000\n", parked)])
        commands = [data for data, _ in self.serial]
        self.assertNotIn(b"O", commands)
        self.assertNotIn(b"o", commands)
        self.assertIn((b"S", parked), self.serial[commands.index(b"p2000\n") + 1:])
        self.assertEqual(self.position(), [100, 222, 200])
        after = list(self.serial)
        with self.assertRaises(ValueError):
            self.send("approve cylinder pulse", **proof)
        self.assertEqual(self.serial, after)

    def test_cannot_preview_invalid_channels_or_d10_with_single_pump_firmware(self):
        run_id = self.detected()
        before = list(self.printer.submitted_scripts)
        for invalid in (0, 3, True, "2", None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.send("preview dry run", run_id=run_id, target_z=85, pulse_seconds=2,
                          cylinder_pump_channel=invalid)
        read = Board.read_until

        def single_pump_reply(board, size):
            return read(board, size).replace(b"PUMP V3", b"PUMP V2")

        with patch.object(Board, "read_until", single_pump_reply):
            with self.assertRaises(ValueError):
                self.send("preview dry run", run_id=run_id, target_z=85, pulse_seconds=2,
                          cylinder_pump_channel=2)
        self.assertEqual(self.printer.submitted_scripts, before)
        self.assertTrue(all(data in (b"S", b"?", b"I") for data, _ in self.serial))

    def test_pwm_settings_follow_the_cylinder_from_preview_to_confirmed_pulse(self):
        board = TimedPWMBoard("simulated")
        sent = []
        write = board.write

        def record(data):
            sent.append((data, self.position()))
            return write(data)

        self.enterContext(patch.object(board, "write", side_effect=record))
        self.enterContext(patch.object(pump, "open_pump", return_value=board))
        run_id = self.detected()
        settings = dict(cylinder_pump_channel=2, cylinder_power_percent=-42, target_z=85, pulse_seconds=.125)
        review = self.send("preview dry run", run_id=run_id, **settings)
        self.assertEqual(review["cylinder_power_percent"], -42)
        for invalid in (0, 101, .5, False, "42", 42, 100):
            with self.subTest(power=invalid), self.assertRaises(ValueError):
                self.send("approve dry run", run_id=review["run_id"], clearance_confirmed=True,
                          **{**settings, "cylinder_power_percent": invalid})
        waiting = self.send("approve dry run", run_id=review["run_id"], clearance_confirmed=True, **settings)
        self.assertEqual(waiting["dry_stage"], "at_target", waiting["messages"])
        self.assertEqual(self.send("cylinder run status")["cylinder_power_percent"], -42)
        parked = self.position()
        proof = {**settings, "run_id": waiting["run_id"], "receiver_confirmed": True}
        for adjustment in ({"cylinder_power_percent": 42}, {"receiver_confirmed": False}):
            with self.assertRaises(ValueError):
                self.send("approve cylinder pulse", **{**proof, **adjustment})
        with self.assertRaises(ValueError):
            self.send("approve cylinder pulse", **{k:v for k,v in proof.items() if k != "cylinder_power_percent"})
        self.assertFalse(any(data.startswith(b"P2 -") for data, _ in sent))
        done = self.send("approve cylinder pulse", **proof)
        self.assertEqual(done["phase"], "completed", done["messages"])
        self.assertEqual([(data,pos) for data,pos in sent if data.startswith(b"P2 -")], [(b"P2 -42 0.125\n", parked)])
        self.assertEqual(self.position(), [100, 222, 200])

    def test_adjustable_power_requires_pwm_firmware_before_approach(self):
        run_id = self.detected()
        before = list(self.printer.submitted_scripts)
        with self.assertRaisesRegex(ValueError, "timed_pwm_pump"):
            self.send("preview dry run", run_id=run_id, target_z=90, pulse_seconds=.5,
                      cylinder_pump_channel=1, cylinder_power_percent=40)
        self.assertEqual(self.printer.submitted_scripts, before)

    def test_approved_pulse_occurs_once_only_at_target_then_returns_home(self):
        approval = self.arrive()
        cap_position = self.position()
        scripts = list(self.printer.submitted_scripts)
        for changes in [{"run_id": "stale"}, {"receiver_confirmed": False}, {"pulse_seconds": 1.9},
                        {"target_z": 85.5}, {"thread_id": "another"}, {"mode": "simulation"}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.send("approve cylinder pulse", **{**approval, **changes})
        for missing in ("pulse_seconds", "target_z"):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                self.send("approve cylinder pulse", **{k: value for k, value in approval.items() if k != missing})
        for command in ("approve dry run", "pump pulse 2", "pump on", "approve loop pulse", "start cylinder dry run"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                self.send(command, **approval)
        self.assertEqual(self.printer.submitted_scripts, scripts)
        self.assertTrue(all(data == b"S" for data, _ in self.serial))
        self.assertEqual(self.send("approve cylinder pulse", **approval)["phase"], "completed")
        commands = [data for data, _ in self.serial]
        self.assertEqual([(data, xyz) for data, xyz in self.serial if data.startswith(b"P")],
                         [(b"P2000\n", cap_position)])
        self.assertTrue(set(commands) <= {b"S", b"?", b"P2000\n"})
        self.assertIn(b"S", commands[commands.index(b"P2000\n") + 1:])
        self.assertEqual(self.position(), [100, 222, 200])
        waypoints = [script.splitlines()[1] for script in self.printer.submitted_scripts[len(scripts):]]
        self.assertEqual([s.split(" F")[0] for s in waypoints], ["G1 Z205.000", "G1 X100.000 Y222.000", "G1 Z200.000"])
        after = list(self.serial)
        with self.assertRaises(ValueError):
            self.send("approve cylinder pulse", **approval)
        self.assertEqual(self.serial, after)

    def test_timed_out_pulse_can_be_skipped_and_hardware_is_reserved(self):
        approval = self.arrive()
        self.app.run["expires"] = 0
        self.assertTrue(self.send("cylinder run status", run_id=approval["run_id"])["pulse_unavailable"])
        for command, extra in [("approve cylinder pulse", {}), ("pump on", {"thread_id": "other"}),
                               ("start cylinder dry run", {"thread_id": "other"}), ("cancel dry run", {})]:
            with self.subTest(command=command), self.assertRaises(ValueError):
                self.send(command, **{**approval, **extra})
        self.assertEqual(self.position()[2], 85)
        with self.assertRaises(ValueError):
            self.app.delete_thread(self.keys)
        result = self.send("return without pulse", **approval)
        self.assertEqual(result["phase"], "completed")
        self.assertEqual(self.position(), [100, 222, 200])
        self.assertTrue(all(data == b"S" for data, _ in self.serial))

    def test_operator_can_skip_without_confirming_a_receiver(self):
        approval = self.arrive(channel=2)
        result = self.send("return without pulse", run_id=approval["run_id"])
        self.assertEqual(result["phase"], "completed")
        self.assertEqual(self.position(), [100, 222, 200])
        self.assertTrue(all(data in (b"S", b"?", b"I") for data, _ in self.serial))
        with self.assertRaises(ValueError):
            self.send("approve cylinder pulse", **approval)

    def test_external_motion_during_position_check_inhibits_pulse(self):
        approval = self.arrive()
        self.printer.state["toolhead"]["print_time"] += 1
        try:
            result = self.send("approve cylinder pulse", **approval)
        except ValueError:
            pass
        else:
            self.assertNotEqual(result["phase"], "completed")
        self.assertFalse(any(data.startswith(b"P") for data, _ in self.serial))

    def test_dry_run_never_offers_a_pulse(self):
        run_id = self.detected("start cylinder dry run")
        review = self.send("preview dry run", run_id=run_id, target_z=85)
        with self.assertRaises(ValueError):
            self.send("approve cylinder pulse", run_id=review["run_id"], receiver_confirmed=True, target_z=85, pulse_seconds=2)
        result = self.send("approve dry run", run_id=review["run_id"], clearance_confirmed=True, target_z=85)
        self.assertEqual(result["phase"], "completed")
        self.assertEqual(self.position(), [100, 222, 200])
        self.assertTrue(all(data == b"S" for data, _ in self.serial))

    def test_calibrated_pump_four_pulses_only_at_corrected_target(self):
        self.board.version = "PUMP V4"
        self.offsets.write_text(json.dumps({"pump_4": {"tip_from_nozzle_mm": [12, 4, -7]}}))
        run_id = self.detected(travel_speed_mm_s=9.25)
        parameters = {"cylinder_pump_channel": 4, "target_z": 95, "pulse_seconds": 0.5}
        before = list(self.printer.submitted_scripts)
        for power in (40, -100):
            with self.subTest(power=power), self.assertRaisesRegex(ValueError, "pumps 1 and 2 only"):
                self.send("preview dry run", run_id=run_id, use_tool_offset=True,
                          cylinder_power_percent=power, **parameters)
        self.assertEqual(self.printer.submitted_scripts, before)
        preview = self.send("preview dry run", run_id=run_id, use_tool_offset=True, **parameters)
        self.assertAlmostEqual(preview["printer_target"][0], preview["cap_xy"][0] - 12)
        self.assertAlmostEqual(preview["printer_target"][1], preview["cap_xy"][1] - 4)
        self.assertEqual(preview["printer_target"][2], 102)
        parked = self.send("approve dry run", run_id=preview["run_id"], clearance_confirmed=True, **parameters)
        self.assertEqual(parked["dry_stage"], "at_target")
        pos = self.position()
        self.assertEqual(pos, list(preview["printer_target"]))
        result = self.send("approve cylinder pulse", run_id=parked["run_id"], receiver_confirmed=True,
                           travel_speed_mm_s=42, **parameters)
        self.assertEqual(result["phase"], "completed")
        self.assertIn(" F555.000000", self.printer.submitted_scripts[-2])
        self.assertEqual([(data, position) for data, position in self.serial if data[:1] in (b"P", b"p", b"Q", b"q")],
                         [(b"q0500\n", pos)])

    def test_raman_web_flow_holds_then_returns_without_pulse(self):
        self.offsets.write_text(json.dumps({"raman_probe": {
            "tip_from_nozzle_mm": [12, 4, 3], "working_distance_mm": 15
        }}))
        run_id = self.detected("start raman positioning", travel_speed_mm_s=8.75)
        preview = self.send("preview dry run", run_id=run_id, target_z=82)
        self.assertTrue(preview["raman_positioning"])
        self.assertEqual(preview["printer_target"][2], 94)
        parked = self.send("approve dry run", run_id=preview["run_id"], target_z=82, clearance_confirmed=True)
        self.assertEqual(parked["dry_stage"], "at_target")
        self.assertEqual(self.position(), list(preview["printer_target"]))
        status = self.send("cylinder run status")
        self.assertTrue(status["raman_positioning"])
        result = self.send("return without pulse", run_id=status["run_id"], travel_speed_mm_s=44)
        self.assertEqual(result["phase"], "completed")
        self.assertIn(" F525.000000", self.printer.submitted_scripts[-2])
        self.assertTrue(all(data == b"S" for data, _ in self.serial))
