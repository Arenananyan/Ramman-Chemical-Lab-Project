"""Replay the slide and bed marks from the December 10 camera pair."""

from pathlib import Path
import unittest

import cv2
import numpy as np

from glass_slide import detect_glass
from replacement_bed import load_registration


def slide_pair(filename="glass-slide.jpg"):
    path = Path(__file__).with_name("testdata") / filename
    strips = np.vsplit(cv2.imread(str(path)), 2)
    _, anchors, _, _ = load_registration()
    images = []
    origins = [(512, 436), (730, 480)] if filename == "slide-bright-reflection.png" else [(520, 208), (715, 275)]
    for strip, (x, y), key in zip(strips, origins, ("first_px", "second_px")):
        height, width = strip.shape[0], strip.shape[1] - len(anchors) * 92
        image = np.full((1080, 1920, 3), 180, np.uint8)
        image[y : y + height, x : x + width] = strip[:, :width]
        for j, mark in enumerate(anchors):
            u, v = np.rint(mark[key]).astype(int)
            image[v - 46 : v + 46, u - 46 : u + 46] = strip[:92, width + j * 92 : width + (j + 1) * 92]
        images.append(image)
    return images


class GlassSlideTests(unittest.TestCase):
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
