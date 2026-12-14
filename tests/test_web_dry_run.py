"""Exercise the chat contract with the replacement-bed image features and simulated devices."""
from base64 import b64encode
import os
from unittest import TestCase
from unittest.mock import patch

import cv2

from experiment.experimenter import MockPrinter
from experiment.manager import Experiment
from test_replacement_bed import nozzle_check_pair


class WebDryRunTests(TestCase):
    def setUp(self):
        self.app = Experiment()
        self.printer = MockPrinter()
        for group, field in (("motion_report", "live_position"), ("toolhead", "position"),
                             ("gcode_move", "position"), ("gcode_move", "gcode_position")):
            self.printer.state[group][field][:3] = [100, 222, 200]
        self.printer.state["toolhead"]["print_time"] = 123
        self.enterContext(patch("experiment.printer_chat.SSHPrinter", return_value=self.printer))
        self.enterContext(patch.dict(os.environ, {"PRINTER_ALLOW_MOTION": "1"}))
        self.enterContext(patch("experiment.dry_run.time.sleep"))
        self.pump = self.enterContext(patch.object(self.app.pump, "respond", return_value=("Pump output OFF.", None)))
        self.keys = {"thread_id": "operator", "capture_id": "photo", "setup_id": "cameras"}

    def send(self, text, **kwargs):
        return self.app.chat({"mode": "printer", "text": text, **self.keys, **kwargs})

    def capture(self, **settings):
        prep = self.send("start cylinder dry run", **settings)
        self.assertEqual(prep["dry_stage"], "prepare")
        self.assertEqual(self.printer.submitted_scripts, [])
        capture = self.send("approve dry preparation", run_id=prep["run_id"], clearance_confirmed=True)
        self.assertEqual(capture["dry_stage"], "capture")
        run_id = capture["run_id"]
        self.send("begin capture", run_id=run_id, image_size=[1920, 1080], camera_ids=["a", "b"],
                  registration="replacement-bed")
        self.assertFalse(self.send("finish capture", run_id=run_id)["pose_error"])
        frames = [b64encode(cv2.imencode(".png", view)[1]).decode("ascii") for view in nozzle_check_pair()]
        result = self.send("detect dry cylinder", run_id=run_id, frames=frames)
        self.assertEqual(result["dry_stage"], "target")
        self.assertEqual(len(result["marks"]), 2)
        self.assertAlmostEqual(result["cap_height_above_paper_mm"], 84.5, delta=1)
        self.assertNotIn("target_z", result)
        return result

    def test_travel_speed_carries_through_capture_and_only_changes_on_new_route_preview(self):
        self.printer.state["motion_limits"]["max_z_velocity"] = 12.5
        detected = self.capture(travel_speed_mm_s=42.5)
        self.assertEqual(detected["travel_speed_mm_s"], 42.5)
        self.assertEqual([script.split(" F")[1].splitlines()[0] for script in self.printer.submitted_scripts],
                         ["750.000000", "2550.000000", "750.000000"])
        initial = self.send("preview dry run", run_id=detected["run_id"], target_z=95.5)
        self.assertEqual([v for _, v in self.app.run["legs"]], [12.5, 42.5, 12.5, 2, 5, 42.5, 12.5])
        self.assertIn("at 42.5 mm/s", initial["motion"])
        revised = self.send("preview dry run", run_id=initial["run_id"], target_z=95.5, travel_speed_mm_s=8.25)
        self.assertNotEqual(initial["run_id"], revised["run_id"])
        self.assertEqual(revised["travel_speed_mm_s"], 8.25)
        start = len(self.printer.submitted_scripts)
        confirmed = self.send("approve dry run", run_id=revised["run_id"], clearance_confirmed=True,
                              target_z=95.5, travel_speed_mm_s=50)
        self.assertEqual(confirmed["phase"], "completed")
        feeds = [float(script.split(" F")[1].splitlines()[0]) for script in self.printer.submitted_scripts[start:]]
        self.assertEqual(feeds, [495, 495, 495, 120, 300, 495, 495])

    def test_invalid_speed_and_slow_route_are_rejected_before_movement(self):
        with self.assertRaisesRegex(ValueError, "speed"):
            self.send("start cylinder dry run", travel_speed_mm_s=True)
        self.pump.assert_not_called()
        detected = self.capture()
        before = list(self.printer.submitted_scripts)
        with self.assertRaisesRegex(ValueError, "watchdog"):
            self.send("preview dry run", run_id=detected["run_id"], target_z=95.5, travel_speed_mm_s=.1)
        self.assertEqual(self.printer.submitted_scripts, before)
        self.assertEqual(self.app.run["id"], detected["run_id"])

    def test_detect_preview_confirm_return_and_no_pump_activation(self):
        detection = self.capture()
        with self.assertRaises(ValueError):
            self.send("preview dry run", run_id=detection["run_id"])
        preview = self.send("preview dry run", run_id=detection["run_id"], target_z=95.5)
        self.assertEqual(preview["dry_stage"], "review")
        self.assertEqual(preview["target_z"], 95.5)
        self.assertEqual(preview["cap_height_above_paper_mm"], detection["cap_height_above_paper_mm"])
        before = list(self.printer.submitted_scripts)
        for text, extras in [
            ("approve move", {}), ("pump on", {}), ("pump pulse 0.5", {}),
            ("approve loop pulse", {}), ("pump on", {"thread_id": "other"}),
            ("start demo", {"mode": "live", "thread_id": "other"}),
            ("approve dry run", {"clearance_confirmed": True, "target_z": 90}),
            ("approve dry run", {"target_z": 95.5}),
            ("approve dry run", {"clearance_confirmed": True, "target_z": 95.5, "thread_id": "other"}),
        ]:
            with self.subTest(text=text, extras=extras), self.assertRaises(ValueError):
                self.send(text, run_id=preview["run_id"], **extras)
        self.assertEqual(self.printer.submitted_scripts, before)
        confirmation = dict(run_id=preview["run_id"], clearance_confirmed=True, target_z=95.5)
        result = self.send("approve dry run", **confirmation)
        self.assertEqual(result["phase"], "completed", result["messages"])
        self.assertEqual(self.printer.state["motion_report"]["live_position"][:3], [100, 222, 200])
        self.assertTrue(all(c.args == (["pump", "off"],) for c in self.pump.call_args_list))
        finished = list(self.printer.submitted_scripts)
        with self.assertRaises(ValueError):
            self.send("approve dry run", **confirmation)
        self.assertEqual(self.printer.submitted_scripts, finished)

    def test_camera_change_cancels_preview_before_motion(self):
        result = self.capture()
        review = self.send("preview dry run", run_id=result["run_id"], target_z=90)
        before = list(self.printer.submitted_scripts)
        self.send("invalidate camera setup")
        with self.assertRaises(ValueError):
            self.send("approve dry run", run_id=review["run_id"], target_z=90, clearance_confirmed=True)
        self.assertEqual(self.printer.submitted_scripts, before)

    def test_mesh_clear_resumes_only_the_initial_cylinder_preview(self):
        self.printer.state["bed_mesh"]["profile_name"] = "default"
        prompt = self.send("start cylinder pump run", travel_speed_mm_s=18.75)
        self.assertTrue(prompt["mesh_clear_required"])
        self.assertEqual(self.printer.state["bed_mesh"]["profile_name"], "default")
        result = self.send("clear mesh and retry preview", run_id=prompt["run_id"], travel_speed_mm_s=2)
        self.assertTrue(result["pump_enabled"])
        self.assertEqual(result["dry_stage"], "prepare")
        self.assertEqual(result["travel_speed_mm_s"], 18.75)
        self.assertEqual(result["phase"], "awaiting")
        self.assertNotEqual(result["run_id"], prompt["run_id"])
        self.assertEqual(self.printer.submitted_scripts, [])
        self.assertTrue(all(c.args == (["pump", "off"],) for c in self.pump.call_args_list))
