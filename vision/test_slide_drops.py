"""Replay source pixels from the two December 10 slide captures and the empty slide."""
import unittest

import cv2
import numpy as np

from glass_slide import MARGIN, SCALE, glass_geometry
from slide_drops import ViewDrop, detect_drops, match_views
from test_glass_slide import slide_pair


def slide_pixel(transform, xy):
    point = np.float32([[np.asarray(xy) * SCALE + MARGIN]])
    pixel = cv2.perspectiveTransform(point, np.linalg.inv(transform))[0, 0]
    return tuple(np.rint(pixel).astype(int))


class SlideDropTests(unittest.TestCase):
    def test_two_and_three_drop_captures(self):
        for name, expected in (
            ("two", [("yellow", [167, 62]), ("clear", [145, 59])]),
            ("three", [("blue", [193, 57]), ("yellow", [167, 63]), ("clear", [145, 60])]),
        ):
            with self.subTest(name=name):
                images = slide_pair(f"slide-{name}-drops.png")
                rows = detect_drops(images)["drops"]
                self.assertEqual(len(rows), len(expected))
                for index, (row, (color, xy)) in enumerate(zip(rows, expected), 1):
                    self.assertEqual((row["id"], row["color"], row["status"]), (index, color, "matched"))
                    np.testing.assert_allclose(row["bed_xy_mm"], xy, atol=2)
                    self.assertEqual(np.shape(row["pixels"]), (2, 2))
                swapped = detect_drops(images[::-1])["drops"]
                for row, other in zip(rows, swapped, strict=True):
                    self.assertEqual(row["id"], other["id"])
                    np.testing.assert_allclose(row["bed_xy_mm"], other["bed_xy_mm"], atol=.01)
                    np.testing.assert_allclose(row["pixels"], other["pixels"][::-1], atol=.01)

    def test_slide_with_broad_glare_and_elongated_yellow_drop(self):
        images = slide_pair("slide-bright-reflection.png")
        # Independently marked centers of the liquid footprints in the original
        # two views. The centers of the specular patches differ from these points.
        expected = [
            ("yellow", [[567, 515], [779, 546]], [196.4, 119.2]),
            ("yellow", [[625, 511], [822, 535]], [178.4, 115.0]),
            ("clear", [[704, 538], [882, 545]], [152.1, 117.8]),
        ]
        for views, reverse in ((images, False), (images[::-1], True)):
            rows = detect_drops(views)["drops"]
            self.assertEqual(len(rows), 3)
            for index, (row, (color, pixels, xy)) in enumerate(zip(rows, expected, strict=True), 1):
                self.assertEqual((row["id"], row["status"], row["color"]), (index, "matched", color))
                np.testing.assert_allclose(row["pixels"], pixels[::-1] if reverse else pixels, atol=4)
                np.testing.assert_allclose(row["bed_xy_mm"], xy, atol=1.6)

    def test_bright_slide_with_independent_camera_exposure_changes(self):
        original = slide_pair("slide-bright-reflection.png")
        for camera in (0, 1):
            for gain in (.90, 1.10):
                with self.subTest(camera=camera, gain=gain):
                    images = original.copy()
                    images[camera] = cv2.convertScaleAbs(images[camera], alpha=gain)
                    rows = detect_drops(images)["drops"]
                    matches = [row for row in rows if row["status"] == "matched"]
                    self.assertEqual([row["color"] for row in matches], ["yellow", "yellow", "clear"])
                    np.testing.assert_allclose([row["bed_xy_mm"] for row in matches],
                                               [[196.4, 119.2], [178.4, 115.0], [152.1, 117.8]], atol=1.6)
                    self.assertTrue(all(row["bed_xy_mm"] is None for row in rows if row["status"] == "review"))

    def test_no_drop_and_single_view_glare(self):
        images = slide_pair()
        self.assertEqual(detect_drops(images)["drops"], [])
        cv2.circle(images[0], (663, 330), 4, (232, 232, 232), -1, cv2.LINE_AA)
        rows = detect_drops(images)["drops"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "review")
        self.assertEqual(rows[0]["review_reason"], "one_view")
        self.assertIsNone(rows[0]["bed_xy_mm"])
        self.assertIsNone(rows[0]["pixels"][1])
        np.testing.assert_allclose(rows[0]["pixels"][0], (663, 330), atol=4)

    def test_glints_in_both_views_need_corresponding_drop_rims(self):
        images = slide_pair()
        _, transforms = glass_geometry(images)
        for image, transform in zip(images, transforms):
            cv2.circle(image, slide_pixel(transform, (169, 59)), 4, (240, 240, 240), -1, cv2.LINE_AA)
        rows = detect_drops(images)["drops"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["review_reason"], "reflection")
        self.assertEqual(rows[0]["status"], "review")
        self.assertIsNone(rows[0]["bed_xy_mm"])

    def test_flat_printed_marks_in_both_views_never_supply_a_target(self):
        images = slide_pair()
        _, transforms = glass_geometry(images)
        angles = np.linspace(0, 2 * np.pi, 48, endpoint=False)
        dot = np.column_stack((159 + 4 * np.cos(angles), 59 + 4 * np.sin(angles)))
        rectangle = [(174, 56), (182, 56), (182, 62), (174, 62)]
        for image, transform in zip(images, transforms):
            for outline in (dot, rectangle):
                pixels = np.int32([slide_pixel(transform, xy) for xy in outline])
                cv2.fillConvexPoly(image, pixels, (48, 48, 48), cv2.LINE_AA)
        for row in detect_drops(images)["drops"]:
            self.assertEqual(row["status"], "review")
            self.assertIsNone(row["bed_xy_mm"])

    def test_one_view_shadow_and_unrelated_glint_never_match(self):
        # Real empty slide and registration marks, with lighting artifacts added at
        # different bed points. Both exposures must be safe in either camera order.
        for shadow_view in (0, 1):
            with self.subTest(shadow_view=shadow_view):
                images = slide_pair()
                _, transforms = glass_geometry(images)
                centers = []
                for i, transform in enumerate(transforms):
                    bed = (169, 59) if i == shadow_view else (148, 58)
                    centers.append(slide_pixel(transform, bed))
                shadow = np.zeros(images[shadow_view].shape[:2], np.float32)
                cv2.ellipse(shadow, centers[shadow_view], (13, 9), 10, 0, 360, .45, -1)
                attenuation = 1 - cv2.GaussianBlur(shadow, (0, 0), 1.8)
                images[shadow_view][:] = np.uint8(images[shadow_view] * attenuation[:, :, None])
                cv2.circle(images[1 - shadow_view], centers[1 - shadow_view], 4, (245, 245, 245), -1, cv2.LINE_AA)
                rows = detect_drops(images)["drops"]
                self.assertTrue(rows)
                for row in rows:
                    self.assertEqual(row["status"], "review")
                    self.assertIsNone(row["bed_xy_mm"])
                    self.assertEqual(sum(p is not None for p in row["pixels"]), 1)

    def test_smooth_shadow_in_both_views_has_no_drop_coordinates(self):
        images = slide_pair()
        _, transforms = glass_geometry(images)
        for image, transform in zip(images, transforms):
            center = slide_pixel(transform, (169, 59))
            shadow = np.zeros(image.shape[:2], np.float32)
            cv2.ellipse(shadow, center, (13, 9), 10, 0, 360, .65, -1)
            attenuation = 1 - cv2.GaussianBlur(shadow, (0, 0), 2.5)
            image[:] = np.uint8(image * attenuation[:, :, None])
        for row in detect_drops(images)["drops"]:
            self.assertEqual(row["status"], "review")
            self.assertIsNone(row["bed_xy_mm"])

    def test_two_nearby_rims_against_one_rim_in_the_other_view(self):
        for crowded_view in (0, 1):
            with self.subTest(crowded_view=crowded_view):
                images = slide_pair()
                _, transforms = glass_geometry(images)
                for i, (image, transform) in enumerate(zip(images, transforms)):
                    for x in ((163.5, 170.5) if i == crowded_view else (167.,)):
                        u, v = slide_pixel(transform, (x, 59))
                        cv2.circle(image, (u, v), 4, (152, 180, 210), -1, cv2.LINE_AA)
                        cv2.circle(image, (u, v), 4, (85, 100, 130), 1, cv2.LINE_AA)
                        cv2.circle(image, (u - 1, v + 1), 1, (235, 235, 235), -1, cv2.LINE_AA)
                rows = detect_drops(images)["drops"]
                self.assertTrue(rows)
                for row in rows:
                    self.assertEqual(row["status"], "review")
                    self.assertIsNone(row["bed_xy_mm"])

    def test_overlapping_correspondences_do_not_supply_target_coordinates(self):
        # Both nearby candidates have convincing rims, but only one opposite-view
        # candidate is present. The isolated blue drop remains an unambiguous match.
        def candidate(x):
            return ViewDrop(pixel=[100 + x, 90.], bed_xy=np.array([x, 61.]), chroma=11., rim_visible=True)

        crowded = [candidate(x) for x in (145, 151, 174)]
        sparse = [candidate(x) for x in (148, 174)]
        for first, second in ((crowded, sparse), (sparse, crowded)):
            rows = match_views(first, second)
            self.assertEqual(len(rows), 4)
            matched = [row for row in rows if row["status"] == "matched"]
            self.assertEqual(len(matched), 1)
            np.testing.assert_allclose(matched[0]["bed_xy_mm"], [174, 61])
            for row in rows:
                if row["status"] == "review":
                    self.assertEqual(row["review_reason"], "ambiguous")
                    self.assertIsNone(row["bed_xy_mm"])
