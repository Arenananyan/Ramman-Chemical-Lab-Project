"""Exercise the read-only pump reach overlay with registered stereo images."""
from base64 import b64encode
from copy import deepcopy
from unittest import TestCase
from unittest.mock import call, patch

import cv2
import numpy as np

from experiment import dry_run
from experiment.experimenter import ROOT, MockPrinter
from experiment.glass_pump import PROJECT_OFFSETS, PUMP_GLASS_MOVE
from experiment.manager import Experiment
from replacement_bed import load_registration
from test_glass_slide import slide_pair


class PumpReachTests(TestCase):
    def setUp(self):
        self.app = Experiment()
        self.printer = MockPrinter()
        self.mock(patch.object(dry_run, "TOOL_OFFSETS", PROJECT_OFFSETS))
        self.mock(patch.dict("os.environ", {"PRINTER_ALLOW_MOTION": "1"}))
        self.mock(patch("replacement_bed.PROFILE_PATH", ROOT / "vision" / "replacement-bed-20261203.json"))
        self.mock(patch("experiment.printer_chat.SSHPrinter", return_value=self.printer))
        self.mock(patch.object(self.app.pump, "respond", side_effect=AssertionError("unexpected pump operation")))
        state = self.printer.state
        state["toolhead"].update(print_time=53., axis_minimum=[-3, 5, 0], axis_maximum=[251, 243, 260])
        for group, key in (("motion_report", "live_position"), ("toolhead", "position"),
                           ("gcode_move", "position"), ("gcode_move", "gcode_position")):
            state[group][key][:3] = dry_run.CAMERA_POSE
        self.chat("begin capture", image_size=[1920, 1080], camera_ids=["left", "right"], glass_capture=True)
        self.chat("finish capture")
        self.images = slide_pair()
        self.frames = [b64encode(cv2.imencode(".png", image)[1]).decode() for image in self.images]

    def mock(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def chat(self, text, **fields):
        return self.app.chat({"mode": "printer", "thread_id": "owner", "capture_id": "live",
                              "setup_id": "cameras", "text": text, **fields})

    def test_map_current_and_archived_frames_without_modifying_the_pending_move_or_current_targets(self):
        detected = self.chat("analyze glass frames", frames=self.frames)
        approved_pair = self.app.stereo.pair
        self.chat(PUMP_GLASS_MOVE, detection_revision=detected["detection_revision"], pump_channel=1, clearance_confirmed=True)
        pair_before = deepcopy(approved_pair)
        pending_before = deepcopy(self.app.run)
        self.assertEqual(pending_before["phase"], "awaiting")
        with patch.object(self.printer, "request", wraps=self.printer.request) as request:
            current = self.chat("map pump reach", frames=self.frames)
            archived = self.chat("map pump reach", thread_id="other", capture_id="stored", setup_id="old",
                                 frames=list(reversed(self.frames)))
            self.assertEqual(request.call_args_list, [call({"action": "status"}), call({"action": "status"})])
        self.assertEqual((current["capture_id"], archived["capture_id"]), ("live", "stored"))
        for result in (current, archived):
            self.assertFalse(result["pump_glass_target_available"])
            for key in ("run_id", "detection_revision", "capture_pair_ready", "glass_target_available"):
                self.assertNotIn(key, result)
            mapping = result["pump_reach_map"]
            self.assertEqual(mapping["bed_bounds_mm"], {"x": [0, 200], "y": [0, 200]})
            self.assertEqual(mapping["toolhead_bounds_mm"], {"x": [-3, 251], "y": [5, 243]})
            self.assertEqual(mapping["pump_head_offsets_xy_mm"], {"1": [-43, -11], "2": [-43, -17],
                                                                 "3": [-43, -24], "4": [-43, -31]})
            self.assertEqual(np.shape(mapping["bed_to_image"]), (2, 3, 3))
        projections = np.asarray(current["pump_reach_map"]["bed_to_image"])
        np.testing.assert_allclose(archived["pump_reach_map"]["bed_to_image"], projections[::-1])
        # Check against visible mark C in each saved frame, accounting for the shift from the original registration.
        _, anchors, patches, _ = load_registration()
        corner = anchors[2]
        for view, key in enumerate(("first_px", "second_px")):
            x, y = np.rint(corner[key]).astype(int)
            patch_image = patches[19 * view : 19 * view + 19, 38:57]
            search = cv2.cvtColor(self.images[view][y - 35:y + 36, x - 35:x + 36], cv2.COLOR_BGR2GRAY)
            match = cv2.matchTemplate(search, patch_image, cv2.TM_CCOEFF_NORMED)
            _, score, _, (u, v) = cv2.minMaxLoc(match)
            self.assertGreater(score, .78)
            pixel = projections[view] @ [*corner["xy_mm"], 1.]
            np.testing.assert_allclose(pixel[:2] / pixel[2], [x - 35 + u + 9, y - 35 + v + 9], atol=1.)
        self.assertIs(self.app.stereo.pair, approved_pair)
        self.assertEqual(self.app.stereo.pair, pair_before)
        self.assertEqual(self.app.run, pending_before)
        self.assertFalse(self.printer.submitted_scripts)

    def test_unavailable_machine_bounds_do_not_supply_a_reach_map_or_discard_slide_detection(self):
        self.printer.state["toolhead"]["axis_minimum"] = None
        with patch.object(self.printer, "request", wraps=self.printer.request) as request:
            detection = self.chat("analyze glass frames", frames=self.frames)
            overlay = self.chat("map pump reach", frames=self.frames)
            self.assertEqual(request.call_args_list, [call({"action": "status"}), call({"action": "status"})])
        for result in (detection, overlay):
            self.assertTrue(result["pump_reach_error"])
            self.assertNotIn("pump_reach_map", result)
            self.assertNotIn("toolhead_bounds_mm", result)
        self.assertTrue(detection["pump_glass_target_available"])
        self.assertEqual(np.shape(detection["glass_outlines"]), (2, 4, 2))
        self.assertEqual(self.app.stereo.pair["glass_xy"], detection["bed_xy_mm"])
        self.assertEqual(self.app.stereo.pair["reference_version"], detection["detection_revision"])
        self.assertIsNone(self.app.run)
        self.assertFalse(self.printer.submitted_scripts)

    def test_resized_image_cannot_get_full_resolution_projection(self):
        small = cv2.resize(self.images[0], (960, 540))
        invalid = b64encode(cv2.imencode(".png", small)[1]).decode()
        pair_before = deepcopy(self.app.stereo.pair)
        with patch.object(self.printer, "request", side_effect=AssertionError("unexpected printer read")):
            with self.assertRaisesRegex(ValueError, "1920 × 1080"):
                self.chat("map pump reach", frames=[invalid, self.frames[1]])
        self.assertEqual(self.app.stereo.pair, pair_before)
        self.assertIsNone(self.app.run)
