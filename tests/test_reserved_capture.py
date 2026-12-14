"""Verify capture-pose reservations with an in-memory printer."""
from unittest import TestCase
from unittest.mock import patch

from experiment.experimenter import MockPrinter
from experiment.stereo_chat import StereoSession


TARGET = (100, 222.94, 200)


class ReservedCaptureTests(TestCase):
    def setUp(self):
        self.session = StereoSession()
        self.request = dict(thread_id="desk", setup_id="cameras", capture_id="photo",
                            camera_ids=["left", "right"], image_size=[1920, 1080], glass_capture=True)
        self.state = MockPrinter().state
        self.state["toolhead"]["print_time"] = 45.
        self.position(TARGET)
        self.status = self.enter_patch("experiment.stereo_chat.printer_query", return_value={"state": self.state})
        self.clock = self.enter_patch("experiment.stereo_chat.time.monotonic", return_value=100.)

    def enter_patch(self, target, **kwargs):
        patcher = patch(target, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def position(self, xyz):
        for section, key in (("motion_report", "live_position"), ("toolhead", "position"), ("gcode_move", "position")):
            self.state[section][key][:3] = xyz

    def test_start_requires_ready_homed_stationary_and_valid_clock_at_target(self):
        for section, key, invalid in (("webhooks", "state", "shutdown"), ("toolhead", "homed_axes", "xy"),
                                      ("print_stats", "state", "printing"), ("motion_report", "live_velocity", 1.),
                                      ("toolhead", "position", [100, 222.94, 201]),
                                      ("toolhead", "print_time", None), ("toolhead", "print_time", float("nan"))):
            with self.subTest(key=key, invalid=invalid), patch.dict(self.state[section], {key: invalid}):
                with self.assertRaises(ValueError):
                    self.session.begin(self.request, capture_target=TARGET)
                self.assertIsNone(self.session.pair)

    def test_failed_begin_revokes_old_data_and_ignores_client_target(self):
        self.session.begin(self.request, capture_target=TARGET)
        self.session.finish(self.request)
        self.position((100, 222, 200))
        request = {**self.request, "capture_target": [100, 222, 200]}
        with self.assertRaisesRegex(ValueError, "capture position"):
            self.session.begin(request, capture_target=TARGET)
        with self.assertRaisesRegex(ValueError, "no longer current"):
            self.session.finish(self.request)

    def test_finish_rechecks_original_target_even_within_frame_to_frame_tolerance(self):
        self.position((100.004, *TARGET[1:]))
        self.session.begin(self.request, capture_target=TARGET)
        self.position((100.006, *TARGET[1:]))
        with self.assertRaisesRegex(ValueError, "capture position"):
            self.session.finish({**self.request, "capture_target": [100.006, *TARGET[1:]]})
        self.assertIsNone(self.session.pair)

    def test_timestamp_change_or_missing_clock_invalidates_the_capture(self):
        for clock in (46., None, float("inf"), True):
            self.session.begin(self.request, capture_target=TARGET)
            with self.subTest(clock=clock), patch.dict(self.state["toolhead"], {"print_time": clock}):
                with self.assertRaises(ValueError):
                    self.session.finish(self.request)
                self.assertIsNone(self.session.pair)

    def test_slow_final_status_or_expired_capture_cannot_supply_a_pair(self):
        for delayed in (True, False):
            self.clock.return_value = 100.
            self.session.begin(self.request, capture_target=TARGET)
            self.clock.side_effect = [114., 116.] if delayed else [116.]
            with self.subTest(delayed=delayed), self.assertRaisesRegex(ValueError, "too long"):
                self.session.finish(self.request)
            self.assertIsNone(self.session.pair)
            self.clock.side_effect = None

    def test_correct_capture_finishes_once_and_raw_capture_preserves_fallback(self):
        self.session.begin(self.request, capture_target=TARGET)
        with self.assertRaisesRegex(ValueError, "no longer current"):
            self.session.finish({**self.request, "thread_id": "other"})
        self.assertEqual(self.session.finish(self.request)["capture_pose"], list(TARGET))
        self.assertTrue(self.session.require_current(self.request)["finished"])
        with self.assertRaisesRegex(ValueError, "already captured"):
            self.session.finish(self.request)
        self.status.side_effect = ValueError("Printer is offline.")
        self.session.begin(self.request)
        self.assertEqual(self.session.finish(self.request)["pose_error"], "Printer is offline.")
