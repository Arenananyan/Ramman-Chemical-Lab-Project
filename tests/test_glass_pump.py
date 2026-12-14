"""Position a pump outlet using a detected slide and an in-memory printer."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from experiment import dry_run
from experiment.experimenter import MockPrinter
from experiment.glass_pump import PUMP_GLASS_MOVE, reach_limits
from experiment.manager import Experiment


class GlassPumpTests(TestCase):
    def setUp(self):
        self.app = Experiment()
        self.printer = MockPrinter()
        self.printer.state["toolhead"]["print_time"] = 50.
        self.position(dry_run.CAMERA_POSE)
        self.mock(patch("experiment.printer_chat.SSHPrinter", return_value=self.printer))
        self.mock(patch.dict("os.environ", {"PRINTER_ALLOW_MOTION": "1", "RAMAN_AUTO_CLEAR_MESH": "0"}))
        self.mock(patch.object(self.app.pump, "respond", side_effect=AssertionError("did not request a pump command")))
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "offsets.json"
        self.mock(patch.object(dry_run, "TOOL_OFFSETS", self.path))
        self.profiles = {"pump_1": {"tip_from_nozzle_mm": [-43, -11, -3]}, "pump_4": {"tip_from_nozzle_mm": [-43, -31, 0]}}
        self.update_profiles()
        self.keys = {"thread_id": "desk", "capture_id": "pair", "setup_id": "cameras"}
        self.chat("begin capture", image_size=[1920, 1080], camera_ids=["left", "right"], glass_capture=True)
        self.chat("finish capture")
        self.mock(patch("experiment.stereo_chat.read_pair", return_value=[None, None]))
        self.mock(patch("glass_slide.detect_glass", side_effect=lambda _: {"bed_xy_mm": [100., 110.]}))
        self.detection = self.detect()

    def mock(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def position(self, xyz):
        for group, key in (("motion_report", "live_position"), ("toolhead", "position"),
                           ("gcode_move", "position"), ("gcode_move", "gcode_position")):
            self.printer.state[group][key][:3] = xyz

    def update_profiles(self):
        self.path.write_text(json.dumps(self.profiles))

    def chat(self, text, **fields):
        return self.app.chat({"mode": "printer", "text": text, **self.keys, **fields})

    def detect(self):
        return self.chat("analyze glass frames", frames=["mock", "mock"])

    def preview(self, channel=1, **fields):
        defaults = {"pump_channel": channel, "detection_revision": self.detection["detection_revision"], "clearance_confirmed": True}
        return self.chat(PUMP_GLASS_MOVE, **{**defaults, **fields})

    def test_center_minus_selected_saved_shift_preserves_capture_height(self):
        self.assertTrue(self.detection["pump_glass_target_available"])
        self.assertEqual(self.detection["pump_head_offsets_xy_mm"], {"1": [-43, -11], "4": [-43, -31]})
        for channel, y in ((1, 121.), (4, 141.)):
            plan = self.preview(channel, bed_xy_mm=[0, 0], spot_offset_mm=[1, 1])
            self.assertEqual(self.app.run["plan"]["end"], [143., y, 200.])
            self.assertEqual(plan["glass_pump_channel"], channel)
            self.assertNotIn("pump_channel", plan)
            self.assertIn(f"Pump {channel}", plan["messages"][0]["text"])
            self.assertFalse(self.printer.submitted_scripts)
            if channel == 1:
                self.chat("cancel", run_id=plan["run_id"])
        with self.assertRaises(ValueError):
            self.chat("approve move", run_id=plan["run_id"], thread_id="other")
        self.assertEqual(self.chat("approve move", run_id=plan["run_id"])["phase"], "completed")
        self.assertEqual(self.printer.state["toolhead"]["position"][:3], [143., 141., 200.])

    def test_status_analysis_preview_and_approval_share_the_bundled_offsets_when_local_file_is_absent(self):
        self.path.unlink()
        measured = {"1": [-43, -11], "2": [-43, -17], "3": [-43, -24], "4": [-43, -31]}
        with patch("experiment.printer_chat.printer_query", side_effect=AssertionError("unexpected status read")):
            self.assertEqual(self.app.available()["pump_head_offsets_xy_mm"], measured)
        self.assertEqual(dry_run.read_tool_profiles(), {})
        self.detection = self.detect()
        self.assertEqual(self.detection["pump_head_offsets_xy_mm"], measured)
        plan = self.preview(2)
        self.assertEqual(plan["pump_tip_offset_xy_mm"], [-43, -17])
        self.assertEqual(self.app.run["plan"]["end"], [143., 127., 200.])
        self.assertEqual(self.chat("approve move", run_id=plan["run_id"])["phase"], "completed")

    def test_reach_limits_uses_one_read_and_returns_only_valid_machine_xy(self):
        toolhead = self.printer.state["toolhead"]
        toolhead.update(axis_minimum=[-3, 5, 0], axis_maximum=[230, 251, 280])
        with patch.object(self.printer, "request", wraps=self.printer.request) as request:
            self.assertEqual(reach_limits(), {"x": [-3, 230], "y": [5, 251]})
            request.assert_called_once_with({"action": "status"})
        toolhead["axis_maximum"][0] = -4
        with self.assertRaisesRegex(ValueError, "limits"):
            reach_limits()
        self.assertFalse(self.printer.submitted_scripts)

    def test_existing_null_or_malformed_local_profile_never_mixes_in_project_measurements(self):
        self.profiles = {"pump_1": None, "pump_2": {"tip_from_nozzle_mm": [1, 2, 0]}, "pump_4": {"tip_from_nozzle_mm": [5]}}
        self.update_profiles()
        self.detection = self.detect()
        for result in (self.app.available(), self.detection):
            self.assertEqual(result["pump_head_offsets_xy_mm"], {"2": [1, 2]})
            self.assertNotIn("pump_calibration_error", result)
            self.assertEqual(set(result["pump_channel_calibration_errors"]), {"4"})
            self.assertIn("Pump 4", result["pump_channel_calibration_errors"]["4"])
        valid = self.preview(2)
        self.assertEqual(valid["phase"], "awaiting")
        self.chat("cancel", run_id=valid["run_id"])
        for channel in (1, 3, 4):
            with self.subTest(channel=channel), self.assertRaises(ValueError):
                self.preview(channel)
        self.path.write_text("{")
        for result in (self.app.available(), self.detect()):
            self.assertEqual(result["pump_head_offsets_xy_mm"], {})
            self.assertIn("Cannot read", result["pump_calibration_error"])
        self.assertFalse(self.printer.submitted_scripts)

    def test_new_local_profile_after_bundled_preview_requires_fresh_calibration(self):
        self.path.unlink()
        self.detection = self.detect()
        plan = self.preview(3)
        self.update_profiles()
        self.assertEqual(self.chat("approve move", run_id=plan["run_id"])["phase"], "cancelled")
        self.assertFalse(self.printer.submitted_scripts)

    def test_raw_capture_off_the_registered_pose_is_for_image_analysis_only_for_pumps(self):
        self.position([100., 222., 200.])
        self.chat("begin capture", image_size=[1920, 1080], camera_ids=["left", "right"], glass_capture=True)
        self.chat("finish capture")
        self.detection = self.detect()
        self.assertEqual(self.detection["bed_xy_mm"], [100., 110.])
        self.assertTrue(self.detection["glass_target_available"])
        self.assertFalse(self.detection["pump_glass_target_available"])
        self.assertEqual(self.detection["pump_head_offsets_xy_mm"]["4"], [-43, -31])
        self.assertIn("capture position", self.detection["pump_capture_pose_error"])
        self.assertNotIn("pump_calibration_error", self.detection)
        with self.assertRaisesRegex(ValueError, "capture position"):
            self.preview(pump_tip_offset_xy_mm=[0, 0])
        self.assertFalse(self.printer.submitted_scripts)

    def test_approved_camera_panel_pair_can_detect_and_preview_without_the_workspace_flag(self):
        self.keys["capture_id"] = "camera-panel"
        for size in ([1920, 1080], [1024, 576]):
            with self.subTest(size=size):
                rid = self.chat("prepare capture pair")["run_id"]
                self.chat("approve capture pair", run_id=rid)
                self.chat("begin capture", run_id=rid, capture_pair_run=True, camera_ids=["left", "right"], image_size=size)
                finished = self.chat("finish capture", run_id=rid, capture_pair_run=True)
                self.assertIn("reference_projections", finished)
                self.assertEqual(finished["pose_error"], "")
                self.assertFalse(self.app.stereo.pair["glass_capture"])
                self.detection = self.detect()
                if size == [1920, 1080]:
                    self.assertTrue(self.detection["pump_glass_target_available"])
                    self.assertGreater(self.detection["preview_remaining_seconds"], 0.)
                    pending = self.preview(4)
                    self.assertEqual(pending["phase"], "awaiting")
                    self.assertEqual(self.app.run["plan"]["end"], [143., 141., 200.])
                    self.chat("cancel", run_id=pending["run_id"])
                    self.app.stereo.pair["started"] -= 121
                    self.detection = self.detect()
                self.assertNotIn("detection_revision", self.detection)
                self.assertFalse(self.detection["pump_glass_target_available"])
        self.assertFalse(self.printer.submitted_scripts)

    def test_client_supplied_capture_target_cannot_make_an_ordinary_camera_pair_eligible(self):
        self.chat("begin capture", camera_ids=["left", "right"], image_size=[1920, 1080],
                  capture_target=list(dry_run.CAMERA_POSE))
        self.chat("finish capture")
        self.detection = self.detect()
        self.assertFalse(self.detection["pump_glass_target_available"])
        self.assertNotIn("detection_revision", self.detection)
        self.assertEqual(self.detection["bed_xy_mm"], [100., 110.])

    def test_archived_and_expired_analysis_show_shifts_without_a_move_target(self):
        archived = self.chat("analyze glass frames", thread_id="another", frames=["mock", "mock"])
        self.app.stereo.pair["started"] -= 121
        expired = self.detect()
        for result in (archived, expired):
            self.assertFalse(result["pump_glass_target_available"])
            self.assertNotIn("detection_revision", result)
            self.assertEqual(result["pump_head_offsets_xy_mm"], {"1": [-43, -11], "4": [-43, -31]})
        self.path.write_text("invalid json")
        invalid = self.detect()
        self.assertFalse(invalid["pump_glass_target_available"])
        self.assertEqual(invalid["pump_head_offsets_xy_mm"], {})
        self.assertIn("Cannot read", invalid["pump_calibration_error"])

    def test_explicit_measured_offset_can_supply_missing_calibration_without_saving(self):
        old_json = self.path.read_text()
        with self.assertRaisesRegex(ValueError, "measured XY"):
            self.preview(2)
        for shift, target in (([12, -4], [88., 114., 7.]), ([0, 0], [100., 110., 7.])):
            plan = self.preview(2, pump_tip_offset_xy_mm=shift, working_z_mm=7)
            self.assertEqual(plan["pump_tip_offset_xy_mm"], shift)
            self.assertEqual(self.app.run["plan"]["end"], target)
            self.chat("cancel", run_id=plan["run_id"])
        self.assertEqual(self.path.read_text(), old_json)
        self.assertFalse(self.printer.submitted_scripts)

    def test_missing_clearance_invalid_channel_shift_and_unreachable_target_do_not_move(self):
        for fields in ({"pump_channel": True}, {"pump_channel": 5}, {"clearance_confirmed": False},
                       {"drop_id": 1}, {"detection_revision": -1}, {"pump_tip_offset_xy_mm": [1]},
                       {"pump_tip_offset_xy_mm": [False, 3]}, {"pump_tip_offset_xy_mm": [0, float("inf")]},
                       {"pump_tip_offset_xy_mm": [-600, 0]}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.preview(**fields)
        self.profiles["pump_1"] = {"tip_from_nozzle_mm": [3]}
        self.update_profiles()
        with self.assertRaises(ValueError):
            self.preview(pump_tip_offset_xy_mm=[1, 2])
        self.assertFalse(self.printer.submitted_scripts)

    def test_approval_cancels_on_calibration_change_even_when_override_was_used(self):
        plan = self.preview(pump_tip_offset_xy_mm=[2, 4])
        self.profiles["pump_1"]["tip_from_nozzle_mm"][0] -= 3
        self.update_profiles()
        self.assertEqual(self.chat("approve move", run_id=plan["run_id"])["phase"], "cancelled")
        with self.assertRaisesRegex(ValueError, "calibration changed"):
            self.preview()
        self.assertFalse(self.printer.submitted_scripts)

    def test_another_detection_or_changed_channel_cannot_dispatch_existing_approval(self):
        preview = self.preview(pump_tip_offset_xy_mm=[0, 0])
        self.assertEqual(self.chat("approve move", run_id=preview["run_id"], pump_channel=4)["phase"], "cancelled")
        preview = self.preview()
        self.detection = self.detect()
        self.assertEqual(self.chat("approve move", run_id=preview["run_id"])["phase"], "cancelled")
        with self.assertRaisesRegex(ValueError, "no longer current"):
            self.preview(capture_id="archive")
        self.printer.state["toolhead"]["print_time"] += 1
        with self.assertRaisesRegex(ValueError, "moved since"):
            self.preview()
        self.assertFalse(self.printer.submitted_scripts)

    def test_pump_and_positioning_exclude_each_other(self):
        for attribute in ("port", "timed"):
            with self.subTest(attribute=attribute), patch.object(self.app.pump, attribute, object()), self.assertRaises(ValueError):
                self.preview()
        self.preview()
        for command in ("pump 1 on", "pump 1 run 50", "pump pulse 1", "start cylinder pump run"):
            with self.subTest(command=command), self.assertRaisesRegex(ValueError, "pump head approach"):
                self.chat(command, thread_id="other")
        self.assertFalse(self.printer.submitted_scripts)

    def test_mesh_retry_freezes_channel_offset_and_detection_before_motion_approval(self):
        self.printer.state["bed_mesh"]["profile_name"] = "default"
        mesh = self.preview(4, pump_tip_offset_xy_mm=[10, -3], working_z_mm=8, travel_speed_mm_s=52)
        self.assertTrue(mesh["mesh_clear_required"])
        plan = self.chat("clear mesh and retry preview", run_id=mesh["run_id"], pump_channel=1,
                         pump_tip_offset_xy_mm=[0, 0], travel_speed_mm_s=3)
        self.assertEqual(self.app.run["plan"]["step_speeds_mm_s"], [52, 30])
        self.assertEqual(plan["glass_pump_channel"], 4)
        self.assertEqual(plan["pump_tip_offset_xy_mm"], [10, -3])
        self.assertEqual(self.app.run["plan"]["end"], [90., 113., 8.])
        self.assertFalse(self.printer.submitted_scripts)
        self.chat("cancel", run_id=plan["run_id"])
        self.printer.state["bed_mesh"]["profile_name"] = "default"
        mesh = self.preview(4)
        self.profiles["pump_4"] = None
        self.update_profiles()
        failed = self.chat("clear mesh and retry preview", run_id=mesh["run_id"])
        self.assertEqual(failed["phase"], "failed")
        self.assertEqual(self.printer.state["bed_mesh"]["profile_name"], "default")
        self.assertFalse(self.printer.submitted_scripts)
