"""Reproducible two-palm trajectories. No camera or Windows input."""
import unittest
from dataclasses import replace
from math import hypot

from PIL import Image
from gesturelab.control import Hand
from gesturelab.photo_view import viewport
from gesturelab.zoom import View, Zoom, palm_pair


def palms(span=.4, x=.5, y=.5):
    return [Hand("palm", x + sign * span/2, y, .92, .12, .22) for sign in (-1, 1)]


class ZoomTests(unittest.TestCase):
    def setUp(self):
        self.z = Zoom()
        self.t = 0.
        self.z.wait()

    def feed(self, hands, n=1):
        for _ in range(n):
            self.t += 1/30
            self.z.tick(self.t, hands)

    def grip(self, hands=None):
        self.feed(palms() if hands is None else hands, 15)
        self.assertEqual(self.z.state, "tracking")

    def test_confirm_then_open_and_close(self):
        self.feed(palms(), 11)
        self.assertEqual(self.z.state, "holding")
        self.grip()
        scales = []
        for i in range(1, 21):
            self.feed(palms(.4 + i*.02)[::-1])
            scales.append(self.z.view.scale)
        self.assertEqual(scales, sorted(scales))
        self.feed(palms(.8), 15)
        self.assertAlmostEqual(self.z.view.scale, 2., delta=.035)
        for i in range(1, 33):
            self.feed(palms(.8 - i*.02))
        self.feed(palms(.16), 15)
        self.assertEqual(self.z.view.scale, .5)

    def test_maximum(self):
        self.grip(palms(.12))
        for i in range(1, 31):
            self.feed(palms(.12+i*.02))
        self.assertEqual(self.z.view.scale, 5.)

    def test_correct_for_aspect(self):
        a, b = palms(.3)
        pair = palm_pair([a, replace(b, y=.9)], 16/9)
        self.assertAlmostEqual(pair[2], hypot(.3, .4*9/16))

    def test_pan_both_axes(self):
        self.grip()
        self.feed(palms(x=.57, y=.42), 25)
        self.assertAlmostEqual(self.z.view.x, .605, delta=.012)
        self.assertAlmostEqual(self.z.view.y, .38, delta=.012)
        self.assertEqual(self.z.view.scale, 1.)

    def test_off_centre_pivot(self):
        self.grip(palms(.2, .35))
        for i in range(1, 11):
            self.feed(palms(.2+i*.02, .35))
        self.assertAlmostEqual((.35-self.z.view.x)/self.z.view.scale, -.15)

    def test_must_hold_still(self):
        for i in range(40):
            self.feed(palms(x=.45+.08*(i%2)))
        self.assertEqual(self.z.state, "holding")
        self.assertEqual(self.z.view, View())

    def test_micro_jitter(self):
        self.grip()
        for i in range(150):
            s = (-1)**i
            self.feed(palms(.4+s*.004, .5+s*.003, .5-s*.003))
            self.assertEqual(self.z.view, View())

    def test_invalid_pairs_and_loss(self):
        a, b = palms()
        for bad in ([], [a], [a,b,a], [a,replace(b,name="peace")], [a,replace(b,name="fist")],
                    [a,replace(b,confidence=.64)], [a,a], palms(.09),
                    [replace(a,width=.6),replace(b,width=.6)]):
            self.grip()
            self.feed(palms(.48), 4)
            saved = self.z.view
            self.feed(bad, 16)
            self.assertEqual(self.z.state, "waiting")
            self.grip(palms(.26, .32))
            self.assertEqual(self.z.view, saved)
            self.z.reset()

    def test_discontinuity(self):
        self.grip()
        self.feed(palms(x=.73))
        self.assertEqual(self.z.state, "holding")
        self.grip()
        self.t += .18
        self.feed(palms(.5))
        self.assertEqual(self.z.state, "holding")
        self.assertEqual(self.z.view, View())

    def test_pause_and_reset(self):
        self.grip()
        self.feed(palms(.5), 8)
        saved = self.z.view
        self.z.pause()
        self.feed(palms(.6), 20)
        self.assertEqual(self.z.view, saved)
        self.z.reset()
        self.assertEqual(self.z.view, View())
        self.assertEqual(self.z.state, "paused")

    def test_viewport_moves_pixels_and_keeps_portrait_visible(self):
        image = Image.new("RGB", (120, 80), "black")
        image.paste("white", (58, 38, 62, 42))
        result = viewport(image, View(2, .75, .25), 120, 80)
        self.assertEqual(result.getpixel((90,20)), (255,255,255))
        self.assertEqual(result.getpixel((60,40)), (0,0,0))
        portrait = Image.new("RGB", (50, 500), "white")
        result = viewport(portrait, View(5, -1.8, 2.), 600, 300)
        self.assertEqual(result.getpixel((10,280)), (255,255,255))
