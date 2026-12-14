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

    def capture(self):
        prep = self.send("start cylinder dry run")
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
        prompt = self.send("start cylinder pump run")
        self.assertTrue(prompt["mesh_clear_required"])
        self.assertEqual(self.printer.state["bed_mesh"]["profile_name"], "default")
        result = self.send("clear mesh and retry preview", run_id=prompt["run_id"])
        self.assertTrue(result["pump_enabled"])
        self.assertEqual(result["dry_stage"], "prepare")
        self.assertEqual(result["phase"], "awaiting")
        self.assertNotEqual(result["run_id"], prompt["run_id"])
        self.assertEqual(self.printer.submitted_scripts, [])
        self.assertTrue(all(c.args == (["pump", "off"],) for c in self.pump.call_args_list))
