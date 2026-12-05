"""Replay the replacement-bed nozzle check from compact original-image regions."""
from pathlib import Path
import unittest

import cv2
import numpy as np

from replacement_bed import detect_cap, load_registration


def cropped_pair(filename, cap_origins):
    # Each strip contains the cap and four original 41×41 paper-mark regions.
    path = Path(__file__).with_name("testdata") / filename
    strips = np.vsplit(cv2.imread(str(path)), 2)
    _, anchors, _, _ = load_registration()
    images = []
    for strip, (left, top), key in zip(strips, cap_origins, ("first_px", "second_px")):
        image = np.full((1080, 1920, 3), 180, dtype=np.uint8)
        image[top:top+180, left:left+170] = strip[:, :170]
        for index, anchor in enumerate(anchors):
            x, y = np.rint(anchor[key]).astype(int)
            offset = 170 + index * 41
            image[y-20:y+21, x-20:x+21] = strip[:41, offset:offset+41]
        images.append(image)
    return images


def nozzle_check_pair():
    # December 3, 11:37:31 UTC. The nozzle touched the unmarked dome at X150, Y50.
    return cropped_pair("replacement-bed-nozzle-check.jpg", [(790, 160), (715, 170)])


class ReplacementBedTests(unittest.TestCase):
    def test_nozzle_check_and_swapped_inputs(self):
        images = nozzle_check_pair()
        first = detect_cap(images)
        self.assertLess(np.linalg.norm([first["x"] - 150, first["y"] - 50]), 2)
        self.assertNotIn("z", first)
        self.assertIsNone(first["apex_mark"])
        self.assertAlmostEqual(first["cap_height_above_paper_mm"], 84.5, delta=1)
        self.assertEqual(first["view_order"], [0, 1])
        np.testing.assert_allclose(first["marks"], [[876, 251], [800, 255]], atol=1)
        swapped = detect_cap(images[::-1])
        self.assertEqual(swapped["view_order"], [1, 0])
        self.assertAlmostEqual(first["cap_height_above_paper_mm"], swapped["cap_height_above_paper_mm"])
        np.testing.assert_allclose([first["x"], first["y"]], [swapped["x"], swapped["y"]])
        np.testing.assert_allclose(swapped["marks"], first["marks"][::-1])
        self.assertEqual(swapped["image_caps"], first["image_caps"][::-1])

    def test_real_mark_triangulates_in_input_order(self):
        # December 3, 12:04:58 UTC, after the operator marked the apex.
        pair = cropped_pair("replacement-bed-marked-apex.png", [(832, 348), (725, 323)])
        result = detect_cap(pair)
        mark = result["apex_mark"]
        np.testing.assert_allclose(mark["pixels"], [[953.1, 425.3], [775.4, 394.0]], atol=.3)
        np.testing.assert_allclose(mark["xy_mm"], [132.42, 97.60], atol=.2)
        self.assertAlmostEqual(mark["height_above_paper_mm"], 81.67, delta=.2)
        self.assertAlmostEqual(result["cap_height_above_paper_mm"], 83.86, delta=.2)
        self.assertLess(max(mark["reprojection_errors_px"]), 2.5)
        swapped = detect_cap(pair[::-1])["apex_mark"]
        self.assertEqual(swapped["pixels"], mark["pixels"][::-1])
        self.assertEqual(swapped["reprojection_errors_px"], mark["reprojection_errors_px"][::-1])
        self.assertEqual(swapped["height_above_paper_mm"], mark["height_above_paper_mm"])

    def test_requires_a_unique_stereo_match_on_the_dome(self):
        # Two independent 3D locations close to the apex, projected into the unmarked nozzle-check pair.
        upper, lower = [(913, 224), (769, 228)], [(912, 245), (764, 247)]
        for locations, valid in [
                ([[upper[0]], []], False),
                ([[upper[0]], [lower[1]]], False),
                ([[upper[0], lower[0]], [upper[1], lower[1]]], False),
                ([[lower[0]], [lower[1]]], True)]:
            with self.subTest(locations=locations):
                pair = nozzle_check_pair()
                for image, centers in zip(pair, locations):
                    for center in centers:
                        cv2.ellipse(image, center, (4, 5), 5, 0, 360, (20, 18, 20), -1, cv2.LINE_AA)
                self.assertEqual(detect_cap(pair)["apex_mark"] is not None, valid)

    def test_fails_closed_on_duplicate_view_and_lost_registration(self):
        images = nozzle_check_pair()
        with self.assertRaisesRegex(ValueError, "A/B/C/D"):
            detect_cap([images[0], images[0]])
        _, anchors, _, _ = load_registration()
        # Remove one mark in both views. The surviving three per view are
        # insufficient to establish all four nozzle-referenced corners.
        for image, key in zip(images, ("first_px", "second_px")):
            x, y = np.rint(anchors[0][key]).astype(int)
            image[y-20:y+21, x-20:x+21] = 180
        with self.assertRaisesRegex(ValueError, "A/B/C/D"):
            detect_cap(images)

    def test_empty_and_multiple_red_caps_are_rejected(self):
        images = nozzle_check_pair()
        cv2.circle(images[0], (1100, 500), 64, (25, 25, 170), thickness=-1)
        with self.assertRaisesRegex(ValueError, "2 possible"):
            detect_cap(images)
        grays = [cv2.cvtColor(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR) for image in images]
        with self.assertRaisesRegex(ValueError, "0 possible"):
            detect_cap(grays)

    def test_full_resolution_is_required(self):
        pair = nozzle_check_pair()
        with self.assertRaisesRegex(ValueError, "1920"):
            detect_cap([pair[0], pair[1][::2, ::2]])


if __name__ == "__main__":
    unittest.main()
