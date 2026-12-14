"""A registered stereo detection can lead to three single-use operator approvals."""
import unittest
from unittest.mock import patch

from experiment.experimenter import MockPrinter
from experiment.manager import Experiment


class CylinderLoopTests(unittest.TestCase):
    def setUp(self):
        self.app = Experiment()
        self.printer = MockPrinter()
        for group, field in (("motion_report", "live_position"), ("toolhead", "position"),
                             ("gcode_move", "position"), ("gcode_move", "gcode_position")):
            self.printer.state[group][field][:3] = [100, 222.94, 200]
        self.printer.state["toolhead"]["print_time"] = 105.
        self.enterContext(patch("experiment.printer_chat.SSHPrinter", return_value=self.printer))
        self.enterContext(patch.dict("os.environ", {"PRINTER_ALLOW_MOTION": "1", "PUMP_PORT": "mock"}))
        self.pump = self.enterContext(patch.object(self.app.pump, "respond"))
        self.pump.return_value = ("Simulated pump acknowledgment.", None)
        self.keys = {"thread_id": "owner", "capture_id": "pair", "setup_id": "camera"}
        self.send("begin capture", camera_order_verified=True, camera_ids=["left", "right"], image_size=[1024, 576])
        self.send("finish capture")
        self.pair = self.app.stereo.pair
        self.app.stereo.verified_setup = self.pair["setup"]
        result = {"point": {"x": 55.0, "y": 110.0, "z": 75.0031}, "marks": [], "summary": "Test fit"}
        with patch("experiment.stereo_chat.detect_object", return_value=result):
            self.send("detect object", frames=[])

    def send(self, command, **params):
        return self.app.chat({"mode": "printer", "text": command, **self.keys, **params})

    def approach(self):
        run = self.send("run cylinder loop")
        self.assertEqual(run["loop_stage"], "approach")
        self.assertIn("Z 85.004", run["motion"])
        self.assertEqual(self.printer.submitted_scripts, [])
        self.pump.assert_not_called()
        return run["run_id"]

    def pulse_stage(self):
        approach = self.approach()
        step = self.send("approve move", run_id=approach, outlet_at_nozzle_tip=True)
        self.assertEqual(step["loop_stage"], "pulse")
        self.assertNotEqual(step["run_id"], approach)
        self.assertEqual(self.pump.call_args.args, (["pump", "off"],))
        self.assertEqual(len(self.printer.submitted_scripts), 1)
        return step["run_id"]

    def test_loop_return_reuses_selected_travel_speed(self):
        run = self.send("run cylinder loop", travel_speed_mm_s=12.25)
        self.assertEqual(run["travel_speed_mm_s"], 12.25)
        pulse = self.send("approve move", run_id=run["run_id"], outlet_at_nozzle_tip=True, travel_speed_mm_s=2)
        self.assertEqual(pulse["travel_speed_mm_s"], 12.25)
        home = self.send("approve loop pulse", run_id=pulse["run_id"], open_receiver_aligned=True,
                         travel_speed_mm_s=25)
        self.assertEqual(home["travel_speed_mm_s"], 12.25)
        result = self.send("approve move", run_id=home["run_id"], travel_speed_mm_s=1)
        self.assertEqual(result["phase"], "completed")
        for script in self.printer.submitted_scripts:
            moves = [line for line in script.splitlines() if line.startswith("G1 ")]
            self.assertTrue(moves)
            self.assertTrue(all("F735.000000" in line for line in moves), script)

    def test_end_to_end_each_approval_once(self):
        pulse = self.pulse_stage()
        with self.assertRaisesRegex(ValueError, "open receiver|receiver is open"):
            self.send("approve loop pulse", run_id=pulse)
        with self.assertRaisesRegex(ValueError, "matching"):
            self.send("approve loop pulse", run_id=pulse, thread_id="other", open_receiver_aligned=True)
        home = self.send("approve loop pulse", run_id=pulse, open_receiver_aligned=True)
        self.assertEqual(home["loop_stage"], "home")
        self.assertIn("at 30 mm/s", home["motion"])
        with self.assertRaisesRegex(ValueError, "matching"):
            self.send("approve loop pulse", run_id=pulse, open_receiver_aligned=True)
        self.assertEqual(len(self.printer.submitted_scripts), 1)
        complete = self.send("approve move", run_id=home["run_id"])
        self.assertEqual(complete["phase"], "completed")
        self.assertEqual(self.printer.state["motion_report"]["live_position"][:3], [100, 222, 200])
        self.assertEqual([call.args for call in self.pump.call_args_list],
                         [(["pump", "off"],), (["pump", "pulse", "0.5"],), (["pump", "off"],)])
        self.assertIn("G1 Z200.000 F1800.000000\nM400\nG1 X100.000 Y222.000", self.printer.submitted_scripts[-1])

    def test_unconfirmed_offset_or_stale_capture_blocks_approach(self):
        run = self.approach()
        with self.assertRaisesRegex(ValueError, "outlet coincides"):
            self.send("approve move", run_id=run)
        self.assertEqual(self.printer.submitted_scripts, [])
        self.send("invalidate camera setup")
        self.assertEqual(self.send("approve move", run_id=run, outlet_at_nozzle_tip=True)["phase"], "failed")
        self.pump.assert_not_called()
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_new_analysis_invalidates_pending_stage(self):
        run = self.approach()
        with patch("experiment.stereo_chat.detect_object", side_effect=ValueError("ambiguous cylinder")):
            with self.assertRaisesRegex(ValueError, "ambiguous cylinder"):
                self.send("detect object", frames=[])
        rejected = self.send("approve move", run_id=run, outlet_at_nozzle_tip=True)
        self.assertEqual(rejected["phase"], "failed")
        self.pump.assert_not_called()
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_cancel_expired_or_deleted_chat_cannot_approve(self):
        for action in ("cancel", "expire", "delete"):
            with self.subTest(action=action):
                run = self.approach()
                if action == "cancel":
                    self.send("cancel", run_id=run)
                elif action == "expire":
                    self.app.run["expires"] = 0
                else:
                    self.app.delete_thread(self.keys)
                with self.assertRaisesRegex(ValueError, "matching|deleted"):
                    self.send("approve move", run_id=run, outlet_at_nozzle_tip=True)
        self.pump.assert_not_called()
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_printer_motion_after_approach_blocks_pulse(self):
        run = self.pulse_stage()
        self.printer.state["toolhead"]["print_time"] += 1
        result = self.send("approve loop pulse", run_id=run, open_receiver_aligned=True)
        self.assertEqual(result["phase"], "failed")
        self.assertEqual(self.pump.call_count, 1)
        self.assertEqual(len(self.printer.submitted_scripts), 1)

    def test_pump_failure_does_not_offer_return_or_repeat_pulse(self):
        run = self.pulse_stage()
        self.pump.side_effect = ValueError("No DONE acknowledgment")
        result = self.send("approve loop pulse", run_id=run, open_receiver_aligned=True)
        self.assertEqual(result["phase"], "failed")
        self.assertIn("No DONE", result["messages"][-1]["text"])
        with self.assertRaisesRegex(ValueError, "matching"):
            self.send("approve loop pulse", run_id=run, open_receiver_aligned=True)
        self.assertEqual(len(self.printer.submitted_scripts), 1)
