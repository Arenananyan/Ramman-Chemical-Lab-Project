"""All dry-run equipment calls in this module use the simulated printer and pump."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import MagicMock, Mock, call, patch

from experiment import dry_run
from experiment.experimenter import MockPrinter
from experiment.pump_chat import PumpChat, pump
from experiment.stereo_chat import StereoSession


class DryRunTests(unittest.TestCase):
    def setUp(self):
        self.printer = MockPrinter()
        directory = self.enterContext(TemporaryDirectory())
        self.offsets = Path(directory) / "tool-offsets.local.json"
        self.enterContext(patch.object(dry_run, "TOOL_OFFSETS", self.offsets))
        self.enterContext(patch("experiment.printer_chat.SSHPrinter", return_value=self.printer))
        self.enterContext(patch.dict("os.environ", {"PRINTER_ALLOW_MOTION": "1", "SSH_HOST": "test"}))
        self.pause = self.enterContext(patch("experiment.dry_run.time.sleep"))
        self.pump = Mock()
        self.pump.respond.return_value = ("Arduino confirmed pump output OFF.", None)
        self.keys = {"thread_id": "lab", "capture_id": "this-pair", "setup_id": "cameras"}
        self.request = dict(self.keys, target_z=90)
        self.printer.state["toolhead"]["print_time"] = 20.
        self.set_position(dry_run.CAMERA_POSE)
        self.stereo = StereoSession()
        self.stereo.pair = {**self.keys, "finished": True, "reason": "", "started": time.monotonic(),
                            "reference_version": 1, "dry_cap_xy": [131.92, 97.55],
                            "before": {"capture_pose": list(dry_run.CAMERA_POSE), "motion_time": 20.}}

    def set_position(self, position):
        for group, field in (("toolhead", "position"), ("motion_report", "live_position"),
                             ("gcode_move", "position"), ("gcode_move", "gcode_position")):
            self.printer.state[group][field][:3] = position

    def approve(self, run, **changes):
        command = "approve dry preparation" if run["dry_stage"] == "prepare" else "approve dry run"
        request = {**self.request, "text": command, "run_id": run["id"], "clearance_confirmed": True, **changes}
        return dry_run.approve_route(self.stereo, self.pump, request, run)

    def test_home_preparation_lifts_then_traverses_then_lowers(self):
        self.set_position(dry_run.HOME)
        run, _ = dry_run.prepare_capture(self.keys)
        self.assertEqual(run["dry_stage"], "prepare")
        self.assertEqual(self.printer.submitted_scripts, [])
        self.pump.respond.assert_not_called()
        result, _ = self.approve(run)
        self.assertEqual(result["phase"], "completed")
        self.assertEqual(self.printer.submitted_scripts, [
            "G90\nG1 Z205.000 F300.000000\nM400",
            "G90\nG1 X100.000 Y222.940 F300.000000\nM400",
            "G90\nG1 Z200.000 F300.000000\nM400",
        ])
        self.assertEqual(self.pump.respond.call_args_list, [call(["pump", "off"])] * 2)
        self.assertIsNone(dry_run.prepare_capture(self.keys)[0])

    def test_full_route_uses_detected_xy_and_operator_z_without_pumping(self):
        self.request["target_z"] = 97.125
        run, _ = dry_run.prepare_route(self.stereo, self.request)
        self.assertIn("Z 97.125", run["motion"])
        self.assertEqual(self.printer.submitted_scripts, [])
        self.pump.respond.assert_not_called()
        result, messages = self.approve(run)
        self.assertEqual(result["phase"], "completed", messages)
        self.assertEqual(self.printer.submitted_scripts, [
            "G90\nG1 Z205.000 F300.000000\nM400",
            "G90\nG1 X131.920 Y97.550 F600.000000\nM400",
            "G90\nG1 Z112.125 F300.000000\nM400",
            "G90\nG1 Z97.125 F120.000000\nM400",
            "G90\nG1 Z205.000 F300.000000\nM400",
            "G90\nG1 X100.000 Y222.000 F600.000000\nM400",
            "G90\nG1 Z200.000 F300.000000\nM400",
        ])
        self.assertEqual(self.pump.respond.call_args_list, [call(["pump", "off"])] * 2)
        self.pause.assert_called_once_with(3)
        with self.assertRaisesRegex(ValueError, "matching"):
            self.approve(run)

    def test_no_default_z_and_require_local_clearance_and_matching_preview(self):
        invalid = [None, True, "90", float("nan"), 84, 205, 100.0001]
        for z in invalid:
            with self.subTest(z=z), self.assertRaises(ValueError):
                dry_run.prepare_route(self.stereo, dict(self.request, target_z=z))
        run, _ = dry_run.prepare_route(self.stereo, self.request)
        for changes in ({"clearance_confirmed": False}, {"target_z": 92}, {"thread_id": "other"},
                        {"run_id": "old"}, {"text": "approve move"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.approve(run, **changes)
        self.pump.respond.assert_not_called()
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_pump_four_offset_and_stale_calibration(self):
        self.request.update(cylinder_pump_channel=4, pulse_seconds=0.5, use_tool_offset=True)
        with self.assertRaisesRegex(ValueError, "Measure pump_4"):
            dry_run.prepare_route(self.stereo, self.request, with_pump=True)
        self.offsets.write_text(json.dumps({"pump_4": {"tip_from_nozzle_mm": [12, -4, -6]}}))
        run, _ = dry_run.prepare_route(self.stereo, self.request, with_pump=True)
        self.assertEqual(run["printer_target"], (119.92, 101.55, 96))

        self.offsets.write_text(json.dumps({"pump_4": {"tip_from_nozzle_mm": [12, -4, -7]}}))
        with self.assertRaisesRegex(ValueError, "calibration changed"):
            self.approve(run)
        self.assertEqual(self.printer.submitted_scripts, [])
        self.pump.respond.assert_not_called()

    def test_pump_one_reach_uses_current_travel_limits(self):
        self.offsets.write_text(json.dumps({"pump_1": {"tip_from_nozzle_mm": [-43, -11, -10]}}))
        self.printer.state["toolhead"]["axis_maximum"][:3] = [221, 223, 246]
        self.request.update(cylinder_pump_channel=1, pulse_seconds=0.5, use_tool_offset=True)
        self.stereo.pair["dry_cap_xy"] = [200, 0]
        targets = dry_run.capture_reachability(self.stereo, self.request, with_pump=True, raman=False)
        self.assertEqual(targets["xy_reach"]["pump_1"], {
            "reachable": False, "toolhead_xy_mm": [243, 11], "bounds_mm": {"x": [0, 178], "y": [0, 200]},
        })
        with self.assertRaisesRegex(ValueError, r"Pump 1 .*toolhead X 243, Y 11.*X 0–178"):
            dry_run.prepare_route(self.stereo, self.request, with_pump=True)
        self.assertEqual(self.printer.submitted_scripts, [])
        self.pump.respond.assert_not_called()

        for point, expected in (([178, 0], (221, 11, 100)), ([0, 200], (43, 211, 100))):
            with self.subTest(point=point):
                self.stereo.pair["dry_cap_xy"] = point
                preview, _ = dry_run.prepare_route(self.stereo, self.request, with_pump=True)
                self.assertEqual(preview["printer_target"], expected)

    def test_raman_working_distance_and_pump_off_return(self):
        self.offsets.write_text(json.dumps({"raman_probe": {
            "tip_from_nozzle_mm": [-9, 5, 2], "working_distance_mm": 12
        }}))
        self.request["target_z"] = 82
        run, _ = dry_run.prepare_route(self.stereo, self.request, raman=True)
        self.assertEqual(run["printer_target"], (140.92, 92.55, 92))
        parked, _ = self.approve(run)
        self.assertEqual(parked["dry_stage"], "at_target")
        self.assertEqual(self.printer.state["toolhead"]["position"][:3], [140.92, 92.55, 92])
        request = {**self.request, "text": "approve cylinder pulse", "run_id": parked["id"]}
        with self.assertRaisesRegex(ValueError, "no matching"):
            dry_run.finish_pump_run(self.stereo, self.pump, request, parked, dispense=True)
        request["text"] = "return without pulse"
        result, _ = dry_run.finish_pump_run(self.stereo, self.pump, request, parked, dispense=False)
        self.assertEqual(result["phase"], "completed")
        self.assertEqual(self.pump.respond.call_args_list, [call(["pump", "off"])] * 4)

    def test_pose_capture_revision_and_timeout_invalidate_approval(self):
        run, _ = dry_run.prepare_route(self.stereo, self.request)
        self.printer.state["toolhead"]["print_time"] += 1  # external trip back to exactly the same XYZ
        self.assertEqual(self.approve(run)[0]["phase"], "failed")
        self.printer.state["toolhead"]["print_time"] = 20.
        run, _ = dry_run.prepare_route(self.stereo, self.request)
        self.stereo.pair["reference_version"] += 1
        self.assertEqual(self.approve(run)[0]["phase"], "failed")
        run, _ = dry_run.prepare_route(self.stereo, self.request)
        run["expires"] = time.monotonic() - 1
        with self.assertRaisesRegex(ValueError, "expired"):
            self.approve(run)
        self.stereo.pair["started"] -= dry_run.FRESH_SECONDS + 1
        with self.assertRaisesRegex(ValueError, "expired"):
            dry_run.prepare_route(self.stereo, self.request)
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_z_offset_or_firmware_limits_change_blocks_dispatch(self):
        run, _ = dry_run.prepare_route(self.stereo, self.request)
        self.printer.state["toolhead"]["axis_maximum"][2] = 210
        self.assertEqual(self.approve(run)[0]["phase"], "failed")
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_failed_off_or_uncertain_waypoint_stops_sequence_without_automatic_return(self):
        run, _ = dry_run.prepare_route(self.stereo, self.request)
        self.pump.respond.side_effect = ValueError("Could not confirm OFF.")
        self.assertEqual(self.approve(run)[0]["phase"], "failed")
        self.assertEqual(self.printer.submitted_scripts, [])
        self.pump.respond.side_effect = None
        run, _ = dry_run.prepare_route(self.stereo, self.request)
        execute = dry_run.execute_move

        def fail_after_lift(leg):
            if self.printer.submitted_scripts:
                leg["phase"] = "failed"
                return "Move outcome uncertain."
            return execute(leg)

        with patch.object(dry_run, "execute_move", side_effect=fail_after_lift):
            result, messages = self.approve(run)
        self.assertEqual(result["phase"], "failed")
        self.assertIn("uncertain", messages[-1][1])
        self.assertEqual(len(self.printer.submitted_scripts), 1)
        with self.assertRaisesRegex(ValueError, "matching"):
            self.approve(run)

    def approach_for_pulse(self):
        self.request["pulse_seconds"] = .5
        plan, _ = dry_run.prepare_route(self.stereo, self.request, with_pump=True)
        self.assertEqual(self.printer.submitted_scripts, [])
        at_target, messages = self.approve(plan)
        self.assertEqual(at_target["dry_stage"], "at_target", messages)
        self.assertEqual(at_target["phase"], "awaiting")
        self.assertNotEqual(at_target["id"], plan["id"])
        self.assertEqual(self.printer.submitted_scripts[-1], "G90\nG1 Z90.000 F120.000000\nM400")
        self.assertEqual(self.pump.respond.call_args_list, [call(["pump", "off"])] * 2)
        self.pause.assert_not_called()
        return at_target

    def finish(self, run, *, dispense=True, **changes):
        request = {**self.request, "run_id": run["id"], "receiver_confirmed": True,
                   "text": "approve cylinder pulse" if dispense else "return without pulse", **changes}
        return dry_run.finish_pump_run(self.stereo, self.pump, request, run, dispense=dispense)

    def attach_simulated_board(self):
        """Exercise the actual protocol over an in-memory port; reject motion before OFF."""
        serial = MagicMock()
        serial.__enter__.return_value = serial
        serial.write.side_effect = len
        self.enterContext(patch.object(pump, "open_pump", return_value=serial))
        self.enterContext(patch.dict("os.environ", {"PUMP_PORT": "/dev/mock"}))
        self.pump = PumpChat()
        return serial

    def test_pulse_bounds_and_only_a_matching_open_receiver_approval(self):
        for duration in (None, "1", True, float("nan"), .09, 2.01):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                dry_run.prepare_route(self.stereo, dict(self.request, pulse_seconds=duration), with_pump=True)
        run = self.approach_for_pulse()
        for changes in ({"target_z": 91}, {"pulse_seconds": .2}, {"pulse_seconds": .50001}, {"text": "approve dry run"},
                        {"thread_id": "other"}, {"run_id": "stale"}, {"receiver_confirmed": False}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.finish(run, **changes)
        self.assertEqual(len(self.pump.respond.mock_calls), 2)

    def test_verified_timed_pulse_off_return_and_no_replay(self):
        run = self.approach_for_pulse()
        serial = self.attach_simulated_board()
        replies = iter((b"Pump OFF\n", b"PUMP V2\n", b"Pump ON\n", b"Pump DONE\n", b"Pump OFF\n", b"Pump OFF\n"))
        poses = []

        def read_reply(**kwargs):
            poses.append(self.printer.state["toolhead"]["position"][:3])
            return next(replies)

        serial.read_until.side_effect = read_reply
        completed, messages = self.finish(run)
        self.assertEqual(completed["phase"], "completed", messages)
        self.assertEqual([c.args[0] for c in serial.write.call_args_list], [b"S", b"?", b"P0500\n", b"S", b"S"])
        self.assertEqual(poses[:-1], [[131.92, 97.55, 90.]] * 5)
        self.assertEqual(poses[-1], list(dry_run.HOME))
        self.assertEqual(self.printer.submitted_scripts[-3:], [
            "G90\nG1 Z205.000 F300.000000\nM400",
            "G90\nG1 X100.000 Y222.000 F600.000000\nM400",
            "G90\nG1 Z200.000 F300.000000\nM400",
        ])
        with self.assertRaisesRegex(ValueError, "matching"):
            self.finish(run)

    def test_expired_pulse_can_still_return_with_pump_off(self):
        run = self.approach_for_pulse()
        run["expires"] = time.monotonic() - 1.
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.finish(run)
        result, messages = self.finish(run, dispense=False)
        self.assertEqual(result["phase"], "completed", messages)
        self.assertEqual(self.pump.respond.call_args_list, [call(["pump", "off"])] * 4)

    def test_return_recognizes_manual_recovery_at_verified_home(self):
        run = self.approach_for_pulse()
        self.printer.state["toolhead"]["print_time"] += 1
        self.set_position(dry_run.HOME)
        # Home still requires firmware bounds and OFF to match before releasing the hold.
        z_limit = self.printer.state["toolhead"]["axis_maximum"][2]
        self.printer.state["toolhead"]["axis_maximum"][2] = z_limit + 1
        pending, messages = self.finish(run, dispense=False)
        self.assertEqual(pending["phase"], "awaiting", messages)
        self.assertIn("settings changed", messages[-1][1])
        self.printer.state["toolhead"]["axis_maximum"][2] = z_limit
        self.pump.respond.side_effect = ValueError("OFF not acknowledged")
        pending, _ = self.finish(pending, dispense=False)
        self.assertEqual(pending["phase"], "awaiting")
        self.pump.respond.side_effect = None
        done, messages = self.finish(pending, dispense=False)
        self.assertEqual(done["phase"], "completed", messages)
        self.assertIn("Already stationary", messages[-1][1])
        self.assertEqual(len(self.printer.submitted_scripts), 4)
        self.assertTrue(all(c == call(["pump", "off"]) for c in self.pump.respond.call_args_list))

    def test_lost_off_acknowledgement_after_approach_preserves_return_only(self):
        self.request["pulse_seconds"] = .5
        plan, _ = dry_run.prepare_route(self.stereo, self.request, with_pump=True)
        self.pump.respond.side_effect = [("OFF", None), ValueError("OFF not acknowledged")]
        pending, messages = self.approve(plan)
        self.assertEqual((pending["phase"], pending["dry_stage"]), ("awaiting", "at_target"), messages)
        self.assertEqual(pending["thread_id"], plan["thread_id"])
        self.assertNotEqual(pending["id"], plan["id"])
        self.assertTrue(pending["pulse_unavailable"])
        self.assertEqual(len(self.printer.submitted_scripts), 4)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.finish(pending)
        self.pump.respond.side_effect = None
        result, _ = self.finish(pending, dispense=False)
        self.assertEqual(result["phase"], "completed")
        self.assertEqual(len(self.printer.submitted_scripts), 7)
        self.assertEqual(self.pump.respond.call_args_list, [call(["pump", "off"])] * 4)

    def interrupt_during_firmware_check(self, change):
        run = self.approach_for_pulse()
        serial = self.attach_simulated_board()
        replies = iter((b"Pump OFF\n", b"PUMP V2\n", b"Pump OFF\n"))

        def read_reply(**kwargs):
            reply = next(replies)
            if reply == b"PUMP V2\n":
                change(run)
            return reply

        serial.read_until.side_effect = read_reply
        pending, messages = self.finish(run)
        self.assertTrue(pending["pulse_unavailable"], messages)
        self.assertEqual([c.args[0] for c in serial.write.call_args_list], [b"S", b"?", b"S"])
        self.assertEqual(len(self.printer.submitted_scripts), 4)
        return pending

    def test_external_motion_during_serial_setup_blocks_pulse_and_return(self):
        def change_epoch(run):
            self.printer.state["toolhead"]["print_time"] += 1

        pending = self.interrupt_during_firmware_check(change_epoch)
        self.pump = Mock()
        self.pump.respond.return_value = ("OFF acknowledged", None)
        _, messages = self.finish(pending, dispense=False)
        self.assertIn("printer has moved", messages[-1][1])
        self.assertEqual(len(self.printer.submitted_scripts), 4)

    def test_expiry_during_serial_setup_blocks_pulse(self):
        self.interrupt_during_firmware_check(lambda run: run.update(expires=time.monotonic()-1))

    def test_camera_revision_changed_during_serial_setup_blocks_pulse(self):
        self.interrupt_during_firmware_check(lambda run: self.stereo.pair.update(reference_version=2))

    def test_emergency_off_during_serial_setup_blocks_pulse(self):
        self.interrupt_during_firmware_check(lambda run: run.update(pulse_unavailable=True))

    def test_failed_pulse_or_off_never_moves_or_sends_another_pulse(self):
        run = self.approach_for_pulse()
        serial = self.attach_simulated_board()
        # The board accepted the pulse but the final status was lost.
        serial.read_until.side_effect = [b"Pump OFF\n", b"PUMP V2\n", b"Pump ON\n", b"", b"Pump OFF\n"]
        pending, _ = self.finish(run)
        self.assertTrue(pending["pulse_unavailable"])
        self.assertNotEqual(run["id"], pending["id"])
        self.assertEqual(len(self.printer.submitted_scripts), 4)
        with self.assertRaisesRegex(ValueError, "matching"):
            self.finish(run)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.finish(pending)
        serial.read_until.side_effect = [b""]
        again, _ = self.finish(pending, dispense=False)
        self.assertEqual(len(self.printer.submitted_scripts), 4)
        serial.read_until.side_effect = [b"Pump OFF\n", b"Pump OFF\n"]
        self.assertEqual(self.finish(again, dispense=False)[0]["phase"], "completed")
        writes = [c.args[0] for c in serial.write.call_args_list]
        self.assertEqual(writes.count(b"P0500\n"), 1)
