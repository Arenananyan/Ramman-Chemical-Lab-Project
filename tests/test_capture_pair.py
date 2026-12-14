"""Exercise the Capture pair chat workflow without cameras or a physical printer."""
import unittest
from unittest.mock import patch

from experiment.experimenter import MockPrinter
from experiment.manager import Experiment


CAMERA_POSITION = [100., 222.94, 200.]
HOME = [100., 222., 200.]


class CapturePairRoutingTests(unittest.TestCase):
    def setUp(self):
        self.app = Experiment()
        self.printer = MockPrinter()
        self.printer.state["toolhead"]["print_time"] = 12.
        self.position(CAMERA_POSITION)
        self.mock(patch("experiment.printer_chat.SSHPrinter", return_value=self.printer))
        self.mock(patch.dict("os.environ", {"PRINTER_ALLOW_MOTION": "1", "RAMAN_AUTO_CLEAR_MESH": "0"}))
        self.mock(patch.object(self.app.pump, "respond", side_effect=AssertionError("unexpected pump command")))
        self.addCleanup(self.app.pump.close)

    def mock(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def position(self, xyz):
        for group, key in (("motion_report", "live_position"), ("toolhead", "position"),
                           ("gcode_move", "position"), ("gcode_move", "gcode_position")):
            self.printer.state[group][key][:3] = xyz

    def chat(self, text, **fields):
        return self.app.chat({"mode": "printer", "thread_id": "desk", "text": text, **fields})

    def frame(self, text, run, **fields):
        request = dict(run_id=run, capture_pair_run=True, setup_id="setup", capture_id="pair",
                       image_size=[1920, 1080], camera_ids=["left", "right"], glass_capture=True)
        return self.chat(text, **{**request, **fields})

    def test_both_positions_require_consent_and_complete_one_pair_at_the_calibrated_target(self):
        for starting_point in (CAMERA_POSITION, HOME):
            with self.subTest(starting_point=starting_point):
                self.position(starting_point)
                self.printer.submitted_scripts.clear()
                preview = self.chat("prepare capture pair", capture_target=[0, 0, 0])
                self.assertTrue(preview["capture_pair_pending"])
                self.assertEqual(preview["phase"], "awaiting")
                self.assertIn("?", preview["messages"][-1]["text"])
                self.assertNotIn("capture_pair_ready", preview)
                rid = preview["run_id"]
                for command, fields in (("approve move", {}), ("yes", {}), ("approve capture pair", {"thread_id": "elsewhere"}),
                                        ("approve capture pair", {"run_id": "old"}), ("begin capture", {})):
                    with self.subTest(command=command, fields=fields), self.assertRaises(ValueError):
                        self.chat(command, **{"run_id": rid, **fields})
                self.assertFalse(self.printer.submitted_scripts)
                ready = self.chat("approve capture pair", run_id=rid, target=[0, 0, 0])
                self.assertTrue(ready["capture_pair_ready"])
                self.assertEqual((ready["phase"], ready["run_id"]), ("capture_ready", rid))
                moved = self.printer.submitted_scripts.copy()
                self.assertEqual(bool(moved), starting_point != CAMERA_POSITION)
                self.assertEqual(self.printer.state["toolhead"]["position"][:3], CAMERA_POSITION)
                with self.assertRaises(ValueError):
                    self.chat("approve capture pair", run_id=rid)
                self.assertEqual(self.frame("begin capture", rid)["phase"], "capturing")
                result = self.frame("finish capture", rid)
                self.assertEqual((result["phase"], result["capture_pose"], result["pose_error"]), ("completed", CAMERA_POSITION, ""))
                for command in ("begin capture", "finish capture", "approve capture pair"):
                    with self.subTest(command=command), self.assertRaises(ValueError):
                        self.frame(command, rid)
                self.assertEqual(self.printer.submitted_scripts, moved)

    def test_raw_or_mismatched_frame_calls_cannot_bypass_an_active_reservation(self):
        rid = self.chat("prepare capture pair")["run_id"]
        for phase in ("awaiting", "capture_ready", "capturing"):
            with self.subTest(phase=phase):
                for command in ("begin capture", "finish capture"):
                    for fields in ({"capture_pair_run": False}, {"thread_id": "another"},
                                   {"run_id": "expired"}, {"registration": "replacement-bed"}):
                        with self.subTest(command=command, fields=fields), self.assertRaises(ValueError):
                            self.frame(command, rid, **fields)
                        self.assertEqual(self.app.run["phase"], phase)
                if phase == "awaiting":
                    self.chat("approve capture pair", run_id=rid)
                elif phase == "capture_ready":
                    self.frame("begin capture", rid)
        for key in ("capture_id", "setup_id"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.frame("finish capture", rid, **{key: "changed"})
        self.assertEqual(self.frame("finish capture", rid)["phase"], "completed")

    def test_expired_or_cancelled_approval_never_moves_or_reopens_the_pair(self):
        self.position(HOME)
        for resolution in ("cancel", "expire"):
            rid = self.chat("prepare capture pair")["run_id"]
            if resolution == "cancel":
                self.chat("cancel", run_id=rid)
            else:
                self.app.run["expires"] = 0
            with self.subTest(resolution=resolution), self.assertRaises(ValueError):
                self.chat("approve capture pair", run_id=rid)
            with self.assertRaises(ValueError):
                self.frame("begin capture", rid)
        self.assertFalse(self.printer.submitted_scripts)

    def test_capture_approval_cannot_execute_a_generic_move(self):
        rid = self.chat("move 101 220 185")["run_id"]
        with self.assertRaises(ValueError):
            self.chat("approve capture pair", run_id=rid)
        with self.assertRaises(ValueError):
            self.chat("prepare capture pair", run_id=rid, thread_id="other")
        self.assertEqual(self.app.run["phase"], "awaiting")
        self.assertFalse(self.printer.submitted_scripts)

    def test_stale_observation_at_any_boundary_aborts_and_consumes_the_reservation(self):
        for boundary in ("approve capture pair", "begin capture", "finish capture"):
            rid = self.chat("prepare capture pair")["run_id"]
            if boundary != "approve capture pair":
                self.chat("approve capture pair", run_id=rid)
            if boundary == "finish capture":
                self.frame("begin capture", rid)
            self.printer.state["toolhead"]["print_time"] += 1
            with self.subTest(boundary=boundary), self.assertRaises(ValueError):
                self.frame(boundary, rid)
            self.assertEqual(self.app.run["phase"], "failed")
            with self.assertRaises(ValueError):
                self.frame(boundary, rid)
            self.assertIsNone(self.app.stereo.pair)
        self.assertFalse(self.printer.submitted_scripts)

    def test_unconsumed_or_in_progress_capture_expires_without_leaving_an_image_target(self):
        for phase in ("capture_ready", "capturing"):
            rid = self.chat("prepare capture pair")["run_id"]
            self.chat("approve capture pair", run_id=rid)
            if phase == "capturing":
                self.frame("begin capture", rid)
            self.app.run["expires"] = 0
            with self.subTest(phase=phase), self.assertRaises(ValueError):
                self.frame("finish capture" if phase == "capturing" else "begin capture", rid)
            self.assertEqual(self.app.run["phase"], "expired")
            self.assertIsNone(self.app.stereo.pair)

    def test_manual_and_automatic_mesh_recovery_only_recreate_the_preview(self):
        self.position(HOME)
        for automatic in (False, True):
            with self.subTest(automatic=automatic), patch.dict("os.environ", {"RAMAN_AUTO_CLEAR_MESH": "1" if automatic else "0"}):
                self.printer.state["bed_mesh"]["profile_name"] = "default"
                preview = self.chat("prepare capture pair", capture_speed_mm_s=47.5)
                if not automatic:
                    self.assertTrue(preview["mesh_clear_required"])
                    old_token = preview["run_id"]
                    with self.assertRaises(ValueError):
                        self.chat("approve capture pair", run_id=old_token)
                    preview = self.chat("clear mesh and retry preview", run_id=old_token, capture_speed_mm_s=3)
                    self.assertNotEqual(preview["run_id"], old_token)
                self.assertTrue(preview["capture_pair_pending"])
                self.assertEqual(preview["capture_speed_mm_s"], 47.5)
                self.assertEqual([speed for _, speed in self.app.run["legs"]], [30, 47.5, 30])
                self.assertEqual(preview["phase"], "awaiting")
                self.assertNotIn("capture_pair_ready", preview)
                self.assertEqual(self.printer.state["bed_mesh"]["profile_name"], "")
                self.assertFalse(self.printer.submitted_scripts)
                self.assertIsNone(self.app.stereo.pair)
                self.chat("cancel", run_id=preview["run_id"])

    def test_capture_speed_limits_each_axis_and_approval_uses_the_reviewed_speeds(self):
        self.position(HOME)
        self.printer.state["toolhead"]["max_velocity"] = 51
        self.printer.state["motion_limits"]["max_z_velocity"] = 12.5
        plan = self.chat("prepare capture pair", travel_speed_mm_s=60, capture_speed_mm_s=2)
        self.assertEqual(plan["capture_speed_mm_s"], 60)
        self.assertEqual(plan["travel_speed_mm_s"], 60)
        self.assertEqual([speed for _, speed in self.app.run["legs"]], [12.5, 51, 12.5])
        self.assertIn("at 51 mm/s", plan["motion"])
        self.assertIn("at 12.5 mm/s", plan["motion"])
        self.assertFalse(self.printer.submitted_scripts)
        self.chat("approve capture pair", run_id=plan["run_id"], travel_speed_mm_s=1)
        self.assertEqual(self.printer.submitted_scripts, ["G90\nG1 Z205.000 F750.000000\nM400",
                                                        "G90\nG1 X100.000 Y222.940 F3060.000000\nM400",
                                                        "G90\nG1 Z200.000 F750.000000\nM400"])

    def test_speed_range_firmware_fallback_and_lower_watchdog_boundary(self):
        self.position(HOME)
        for speed in (True, None, "30", .099, 0, 60.01, float("nan"), float("inf")):
            with self.subTest(speed=speed), self.assertRaisesRegex(ValueError, "speed"):
                self.chat("prepare capture pair", capture_speed_mm_s=speed)
        default = self.chat("prepare capture pair")
        self.assertEqual(default["capture_speed_mm_s"], 30)
        self.chat("cancel", run_id=default["run_id"])
        self.printer.state.pop("motion_limits")
        plan = self.chat("prepare capture pair", capture_speed_mm_s=60)
        self.assertEqual([speed for _, speed in self.app.run["legs"]], [20, 20, 20])
        self.chat("cancel", run_id=plan["run_id"])
        plan = self.chat("prepare capture pair", capture_speed_mm_s=.1)
        self.assertEqual([speed for _, speed in self.app.run["legs"]], [.1, .1, .1])
        self.chat("cancel", run_id=plan["run_id"])
        self.position([10, 10, 200])
        with self.assertRaisesRegex(ValueError, "watchdog deadline"):
            self.chat("prepare capture pair", capture_speed_mm_s=.1)
        self.assertFalse(self.printer.submitted_scripts)
