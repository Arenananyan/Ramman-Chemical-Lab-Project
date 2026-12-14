"""Server-owned captures, physical registration checks, and point approvals."""
from base64 import b64encode
import os

import cv2
from unittest import TestCase
from unittest.mock import patch

from experiment.experimenter import MockPrinter
from experiment.manager import Experiment

from case_fit import project
from measure_point import cameras_for_size, load_registration
import numpy as np


class StereoCaptureTests(TestCase):
    def setUp(self):
        self.app = Experiment()
        self.addCleanup(self.app.pump.close)
        self.printer = MockPrinter()
        self.state = self.printer.state
        for group, field in (("motion_report", "live_position"), ("toolhead", "position"),
                             ("gcode_move", "position"), ("gcode_move", "gcode_position")):
            self.state[group][field][1] = 222.94
        self.state["toolhead"]["print_time"] = 1087.24
        printer = patch("experiment.printer_chat.SSHPrinter", return_value=self.printer)
        printer.start()
        self.addCleanup(printer.stop)
        allow = patch.dict(os.environ, {"PRINTER_ALLOW_MOTION": "1"})
        allow.start()
        self.addCleanup(allow.stop)
        self.ids = {"capture_id": "first", "setup_id": "ordered", "thread_id": "thread1"}
        profile, calibration = load_registration()
        cameras = cameras_for_size(calibration, (1920, 1080), same_framing=True)
        matrix = np.array(profile["printer_xyz_from_stereo_xyz1"])
        self.known_xyz = [164.55, 35.83, 66.75]
        stereo_xyz = np.linalg.solve(matrix[:, :3], np.array(self.known_xyz) - matrix[:, 3])
        self.point_picks = [project(np.array([stereo_xyz]), cam)[0].tolist() for cam in cameras]
        self.clicks = {mark["mark"]: [project(np.array([mark["stereo_xyz_mm"]]), cam)[0].tolist()
                                     for cam in cameras] for mark in profile["registration_points"]}

    def chat(self, command, **extra):
        return self.app.chat({"mode": "printer", "text": command, **self.ids, **extra})

    def begin(self, **changes):
        return self.chat("begin capture", **{"camera_ids": ["113", "114"], "image_size": [1920, 1080],
                                             "camera_order_verified": True, **changes})

    def capture(self, **changes):
        self.begin(**changes)
        return self.chat("finish capture")

    def verify(self):
        return self.chat("verify reference", reference_pixels=self.clicks)

    def measure(self):
        return self.chat("measure point", pixels=self.point_picks)

    def test_raman_preview_uses_current_slide_and_signed_spot_offset(self):
        from test_glass_slide import slide_pair
        from experiment.stereo_chat import GLASS_MOVE

        frames = [b64encode(cv2.imencode(".png", frame)[1]).decode() for frame in slide_pair()]
        self.capture(glass_capture=True)
        result = self.chat("analyze glass frames", frames=frames)
        self.assertTrue(result["glass_target_available"])
        setup = {"spot_offset_mm": [12, -5], "clearance_confirmed": True}
        preview = self.chat(GLASS_MOVE, travel_speed_mm_s=17, **setup)
        self.assertEqual(self.app.run["plan"]["step_speeds_mm_s"], [17])
        x, y = result["bed_xy_mm"]
        np.testing.assert_allclose(self.app.run["plan"]["end"], [x - 12, y + 5, self.state["motion_report"]["live_position"][2]], atol=.001)
        self.assertEqual(self.printer.submitted_scripts, [])
        self.state["toolhead"]["print_time"] += 1
        self.assertEqual(self.chat("approve move", run_id=preview["run_id"])["phase"], "cancelled")
        self.assertEqual(self.printer.submitted_scripts, [])

        self.capture(glass_capture=True)
        self.chat("analyze glass frames", frames=frames)
        self.assertEqual(result["raman_spot_offset_xy_mm"], [48, 1])
        calibrated = self.chat(GLASS_MOVE, clearance_confirmed=True)
        np.testing.assert_allclose(self.app.run["plan"]["end"],
                                   [x - 48, y - 1, self.state["motion_report"]["live_position"][2]], atol=.001)
        self.assertEqual(self.printer.submitted_scripts, [])
        self.chat("cancel", run_id=calibrated["run_id"])
        with self.assertRaises(ValueError):
            self.chat(GLASS_MOVE, spot_offset_mm=[0, 0])
        preview = self.chat(GLASS_MOVE, working_z_mm=25, **setup)
        self.assertEqual(self.app.run["plan"]["end"][2], 25)
        self.assertEqual(self.chat("approve move", run_id=preview["run_id"])["phase"], "completed")

    def test_archived_glass_detection_is_image_only(self):
        from test_glass_slide import slide_pair
        from experiment.stereo_chat import GLASS_MOVE

        frames = [b64encode(cv2.imencode(".png", frame)[1]).decode() for frame in slide_pair()]
        self.capture()
        self.assertNotIn("glass_target_available", self.chat("analyze glass frames", frames=frames))
        with self.assertRaisesRegex(ValueError, "Capture a fresh pair"):
            self.chat(GLASS_MOVE, spot_offset_mm=[1, 1], clearance_confirmed=True)
        self.assertFalse(self.printer.submitted_scripts)

    def analyze_drops(self, **request):
        detections = {"summary": "Drops detected", "bed_xy_mm": [170., 61.], "glass_outlines": [],
                      "drops": [{"id": 1, "color": "yellow", "status": "matched", "bed_xy_mm": [167., 63.],
                                 "pixels": [[672, 346], [876, 385]]},
                                {"id": 2, "color": "unknown", "status": "review", "bed_xy_mm": None,
                                 "pixels": [[733, 354], None], "review_reason": "single_view"}]}
        with (patch("experiment.stereo_chat.read_pair", return_value=[None, None]),
              patch("slide_drops.detect_drops", return_value=detections)):
            return self.chat("analyze drops frames", **request)

    def test_drop_targets_use_saved_calibration_and_approved_server_plan(self):
        from experiment.stereo_chat import GLASS_MOVE

        self.capture(glass_capture=True)
        with patch("experiment.stereo_chat.capture_pose") as read_printer:
            result = self.analyze_drops()
            read_printer.assert_not_called()
        self.assertEqual(result["drops"][0]["raman_xy_mm"], [119., 62.])
        self.assertIsNone(result["drops"][1]["raman_xy_mm"])
        revision = result["detection_revision"]
        with self.assertRaisesRegex(ValueError, "matched in both"):
            self.chat(GLASS_MOVE, drop_id=2, detection_revision=revision)
        for invalid_id in (True, "1", None):
            with self.assertRaises(ValueError):
                self.chat(GLASS_MOVE, drop_id=invalid_id, detection_revision=revision)
        with self.assertRaisesRegex(ValueError, "detection changed"):
            self.chat(GLASS_MOVE, drop_id=1, detection_revision=revision - 1)
        preview = self.chat(GLASS_MOVE, drop_id=1, detection_revision=revision, travel_speed_mm_s=37.5,
                            bed_xy_mm=[0, 0], raman_xy_mm=[0, 0], spot_offset_mm=[0, 0])
        self.assertEqual(preview["drop_id"], 1)
        self.assertEqual(self.app.run["plan"]["end"], [119., 62., self.state["motion_report"]["live_position"][2]])
        self.assertIn("drop 1", preview["messages"][0]["text"])
        with self.assertRaisesRegex(ValueError, "clearance"):
            self.chat("approve move", run_id=preview["run_id"])
        self.assertEqual(self.printer.submitted_scripts, [])
        self.assertEqual(self.chat("approve move", run_id=preview["run_id"], clearance_confirmed=True)["phase"], "completed")
        self.assertIn("F2250.000000", self.printer.submitted_scripts[0])

    def test_mesh_retry_preserves_selected_drop_and_approval(self):
        from experiment.stereo_chat import GLASS_MOVE

        self.capture(glass_capture=True)
        result = self.analyze_drops()
        self.state["bed_mesh"]["profile_name"] = "default"
        mesh = self.chat(GLASS_MOVE, drop_id=1, detection_revision=result["detection_revision"])
        self.assertTrue(mesh["mesh_clear_required"])
        preview = self.chat("clear mesh and retry preview", run_id=mesh["run_id"])
        self.assertEqual(preview["drop_id"], 1)
        self.assertEqual(preview["phase"], "awaiting")
        np.testing.assert_allclose(self.app.run["plan"]["end"][:2], [119., 62.])
        self.assertEqual(self.state["bed_mesh"]["profile_name"], "")
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_redetection_other_chat_and_changed_offset_cannot_actuate_stale_drop(self):
        from experiment.stereo_chat import GLASS_MOVE

        self.capture(glass_capture=True)
        result = self.analyze_drops()
        archive = self.analyze_drops(thread_id="other")
        self.assertEqual(archive["drops"][0]["raman_xy_mm"], [119., 62.])
        self.assertNotIn("detection_revision", archive)
        evidence = {"drop_id": 1, "detection_revision": result["detection_revision"]}
        with self.assertRaisesRegex(ValueError, "no longer current"):
            self.chat(GLASS_MOVE, thread_id="other", **evidence)
        preview = self.chat(GLASS_MOVE, **evidence)
        revised = self.analyze_drops()
        self.assertNotEqual(result["detection_revision"], revised["detection_revision"])
        self.assertEqual(self.chat("approve move", run_id=preview["run_id"], clearance_confirmed=True)["phase"], "cancelled")
        with patch("experiment.stereo_chat.measured_raman_offset_xy", return_value=[1, 2]):
            with self.assertRaisesRegex(ValueError, "calibration changed"):
                self.chat(GLASS_MOVE, drop_id=1, detection_revision=revised["detection_revision"])
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_scaling_requires_verified_physical_reference_and_calibration_order(self):
        self.capture()
        with self.assertRaisesRegex(ValueError, "Verify physical registration"):
            self.measure()
        bad = {k: list(reversed(v)) for k, v in self.clicks.items()}
        with self.assertRaisesRegex(ValueError, "camera order"):
            self.chat("verify reference", reference_pixels=bad)
        self.assertTrue(self.verify()["framing_verified"])
        result = self.measure()
        self.assertEqual(result["point_number"], 1)
        self.assertEqual(result["capture_id"], "first")
        np.testing.assert_allclose(list(result["point"].values()), [164.55, 35.83, 66.75], atol=.025)
        self.assertIn("Reprojection error", result["summary"])
        with self.assertRaisesRegex(ValueError, "disagree"):
            self.chat("measure point", pixels=[[340, 360], [1800, 740]])
        with self.assertRaisesRegex(ValueError, "two distinct"):
            self.begin(camera_ids=["113","113"])

    def test_full_hd_cylinder_has_registered_top_and_two_view_evidence(self):
        self.capture(camera_order_verified=False)
        profile, calibration = load_registration()
        cameras = cameras_for_size(calibration, (1920, 1080), same_framing=True)
        # Build the independent reference in world coordinates directly above the paper.
        # x=80,y=105 on this shallow incline is within .1 mm of the plane's local XY.
        a, b, c, d = np.array(profile["paper_plane_stereo"])
        normal = np.array([a, b, c])
        normal /= np.linalg.norm(normal)
        angles = np.linspace(0, 2*np.pi, 360, endpoint=False)
        x, y = 80 + 20.2*np.cos(angles), 105 + 20.2*np.sin(angles)
        base_ring = np.column_stack((x, y, -(a*x + b*y + d) / c))
        top_ring = base_ring + normal * 53.3
        frames = []
        for index, camera in enumerate(cameras):
            image = np.full((1080, 1920, 3), 206, dtype=np.uint8)
            base, top = (np.rint(16 * project(ring, camera)).astype(np.int32) for ring in (base_ring, top_ring))
            cv2.fillConvexPoly(image, cv2.convexHull(np.vstack((base, top))), (108,116,127), cv2.LINE_AA, shift=4)
            cv2.fillConvexPoly(image, top, (51,66,85), cv2.LINE_AA, shift=4)
            for picks in self.clicks.values():
                cv2.circle(image, np.rint(picks[index]).astype(int), 5, (25,25,25), -1)
            # An extra dot in the wider search window lies outside the allowed residual.
            x_a, y_a = np.rint(self.clicks["A"][index]).astype(int)
            cv2.circle(image, (x_a + 21, y_a), 4, (25,25,25), -1)
            frames.append(b64encode(cv2.imencode(".jpg", image)[1]).decode("ascii"))
        with self.assertRaisesRegex(ValueError, "no clear dot"):
            self.chat("verify reference", frames=frames[::-1])
        checked = self.chat("verify reference", frames=frames)
        self.assertTrue(checked["framing_verified"])
        for name, picks in self.clicks.items():
            np.testing.assert_allclose(checked["reference_pixels"][name], picks, atol=1)
        result = self.chat("detect object", frames=frames)
        self.assertEqual(result["point_number"], 1)
        self.assertIn("Rim coverage", result["summary"])
        self.assertIn("silhouette overlap", result["summary"])
        reference_xyz = np.array(profile["printer_xyz_from_stereo_xyz1"]) @ np.r_[top_ring.mean(axis=0), 1.]
        np.testing.assert_allclose(list(result["point"].values()), reference_xyz, atol=1)
        self.assertEqual(self.printer.submitted_scripts, [])

    def test_automatic_reference_rejects_hidden_ambiguous_and_displaced_dots(self):
        self.capture()
        for offsets, error in [([], "no clear dot"), ([-5, 5], "multiple possible"), ([-9, 9], "nearest candidate differs"), ([12], "differs")]:
            frames = []
            for index in range(2):
                image = np.full((1080, 1920), 208, np.uint8)
                for name, picks in self.clicks.items():
                    x, y = np.rint(picks[index]).astype(int)
                    for dx in offsets if name == "B" and index == 1 else [0]:
                        cv2.circle(image, (x + dx, y), 4, 20, -1)
                frames.append(b64encode(cv2.imencode(".png", image)[1]).decode("ascii"))
            with self.subTest(offsets=offsets), self.assertRaisesRegex(ValueError, error):
                self.chat("verify reference", frames=frames)
            with self.assertRaisesRegex(ValueError, "Verify physical registration"):
                self.measure()

    def test_changes_between_capture_readings_do_not_produce_points(self):
        self.begin()
        self.state["toolhead"]["print_time"] += 1
        self.assertIn("scheduled during", self.chat("finish capture")["pose_error"])
        with self.assertRaisesRegex(ValueError, "scheduled during"):
            self.verify()
        self.begin()
        self.state["motion_report"]["live_velocity"] = 2
        self.assertIn("idle", self.chat("finish capture")["pose_error"])
        self.state["motion_report"]["live_velocity"] = 0
        self.begin()
        self.state["toolhead"].pop("print_time")
        self.assertIn("timestamps", self.chat("finish capture")["pose_error"])

    def test_home_preset_does_not_satisfy_capture_y(self):
        for group, field in (("motion_report", "live_position"), ("toolhead", "position"),
                             ("gcode_move", "position"), ("gcode_move", "gcode_position")):
            self.state[group][field][1] = 222
        self.assertIn("222.94", self.capture()["pose_error"])
        with self.assertRaisesRegex(ValueError, "222.94"):
            self.chat("measure point", capture_before=[100,222.94,200], capture_after=[100,222.94,200])

    def test_setup_refresh_rejects_old_points_and_registration(self):
        self.capture()
        self.verify()
        self.measure()
        self.ids["capture_id"] = "new"
        self.assertTrue(self.capture()["framing_verified"])
        with self.assertRaisesRegex(ValueError, "current"):
            self.chat("move to point 1 80", capture_id="first")
        with self.assertRaisesRegex(ValueError, "point number"):
            self.chat("move to point 1 80")
        self.ids["setup_id"] = "swapped"
        self.assertFalse(self.capture(camera_ids=["114", "113"])["framing_verified"])
        with self.assertRaisesRegex(ValueError, "Verify physical"):
            self.chat("detect object")
        self.chat("invalidate camera setup")
        with self.assertRaisesRegex(ValueError, "no longer current"):
            self.verify()

    def test_staged_measured_preview_and_cross_thread_or_stale_approval(self):
        self.capture()
        self.verify()
        self.measure()
        with self.assertRaisesRegex(ValueError, "above"):
            self.chat("move to point 1 74")
        with self.assertRaisesRegex(ValueError, "current"):
            self.chat("move to point 1 80 5", thread_id="other")
        preview = self.chat("move to point 1 80 5")
        self.assertEqual(preview["phase"], "awaiting")
        self.assertIn("80.000", preview["motion"])
        self.assertEqual(self.printer.submitted_scripts, [])
        stale = self.chat("approve move", run_id=preview["run_id"], setup_id="reloaded")
        self.assertEqual(stale["phase"], "cancelled")
        self.assertEqual(self.printer.submitted_scripts, [])
        preview = self.chat("move to point 1 80 5")
        with self.assertRaisesRegex(ValueError, "Select registration"):
            self.chat("verify reference", reference_pixels={})
        self.assertEqual(self.chat("approve move", run_id=preview["run_id"])["phase"], "cancelled")
        self.verify()
        self.measure()
        preview = self.chat("move to point 1 80", travel_speed_mm_s=45)
        self.assertEqual(self.app.run["plan"]["step_speeds_mm_s"], [30, 45])
        result = self.chat("approve move", run_id=preview["run_id"], travel_speed_mm_s=3)
        self.assertEqual(result["phase"], "completed", result)
        self.assertTrue(self.printer.submitted_scripts)
