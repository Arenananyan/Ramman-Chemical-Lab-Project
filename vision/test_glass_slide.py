"""Replay cropped slide and registration evidence from the lab cameras."""

from pathlib import Path
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from glass_slide import bed_to_image, detect_glass, registered_bed_views
from replacement_bed import load_registration


def slide_pair(filename="glass-slide.jpg", *, origins=None, keys=("first_px", "second_px")):
    path = Path(__file__).with_name("testdata") / filename
    strips = np.vsplit(cv2.imread(str(path)), 2)
    _, anchors, _, _ = load_registration()
    images = []
    if origins is None:
        origins = [(512, 436), (730, 480)] if filename == "slide-bright-reflection.png" else [(520, 208), (715, 275)]
    for strip, (x, y), key in zip(strips, origins, keys):
        height, width = strip.shape[0], strip.shape[1] - len(anchors) * 92
        image = np.full((1080, 1920, 3), 180, np.uint8)
        image[y : y + height, x : x + width] = strip[:, :width]
        for j, mark in enumerate(anchors):
            u, v = np.rint(mark[key]).astype(int)
            image[v - 46 : v + 46, u - 46 : u + 46] = strip[:92, width + j * 92 : width + (j + 1) * 92]
        images.append(image)
    return images


class GlassSlideTests(unittest.TestCase):
    @patch("replacement_bed.PROFILE_PATH", Path(__file__).with_name("replacement-bed-20261212.json"))
    def test_reach_projection_uses_captured_marks_in_frame_order_without_a_slide(self):
        # Blank only the glass crop. Registration for the reach map needs the four paper marks.
        images = slide_pair("slide-dec14-marks-and-glass.jpg",
                            origins=[(765, 250), (825, 215)], keys=("second_px", "first_px"))
        images[0][250:460, 765:1035] = 180
        images[1][215:425, 825:1095] = 180
        _, anchors, _, _ = load_registration()
        points = np.float32([[mark["xy_mm"] for mark in anchors]])
        matrices = bed_to_image(*registered_bed_views(images))
        for matrix, key in zip(matrices, ("second_px", "first_px")):
            pixels = cv2.perspectiveTransform(points, np.asarray(matrix))[0]
            np.testing.assert_allclose(pixels, [mark[key] for mark in anchors], atol=6)
        np.testing.assert_allclose(bed_to_image(*registered_bed_views(images[::-1])), matrices[::-1])

    @patch("replacement_bed.PROFILE_PATH", Path(__file__).with_name("replacement-bed-20261212.json"))
    def test_low_contrast_b_registers_only_while_visible(self):
        images = slide_pair("slide-dec14-marks-and-glass.jpg",
                            origins=[(765, 250), (825, 215)], keys=("second_px", "first_px"))
        result = detect_glass(images)
        np.testing.assert_allclose(result["bed_xy_mm"], [113, 32], atol=2)
        np.testing.assert_allclose(np.mean(result["glass_outlines"], axis=1),
                                   [[892, 361], [949, 325]], atol=5)
        # Cover only B in the first displayed view. Both photos still contain the slide.
        images[0][310:362, 670:722] = 180
        with self.assertRaisesRegex(ValueError, "four bed marks"):
            detect_glass(images)

    def test_slide_center_and_polygons_follow_capture_order(self):
        images = slide_pair()
        result = detect_glass(images)
        np.testing.assert_allclose(result["bed_xy_mm"], [171, 59], atol=2)
        self.assertEqual(np.shape(result["glass_outlines"]), (2, 4, 2))
        swapped = detect_glass(images[::-1])
        np.testing.assert_allclose(swapped["glass_outlines"], result["glass_outlines"][::-1])

    def test_requires_evidence_in_both_distinct_views(self):
        images = slide_pair()
        with self.assertRaises(ValueError):
            detect_glass([images[0], images[0]])
        images[0][240:411, 560:805] = 180
        with self.assertRaisesRegex(ValueError, "No matching"):
            detect_glass(images)
        images[1][315:430, 770:980] = 180
        with self.assertRaisesRegex(ValueError, "No matching"):
            detect_glass(images)
