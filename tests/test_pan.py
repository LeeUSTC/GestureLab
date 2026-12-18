"""Replay deterministic two-hand failure cases, independent of camera and OS."""
import unittest
from dataclasses import replace
from math import sin
import random

from tests.test_zoom import palms
from gesturelab.zoom import Zoom, View


def pan(i):
    # An 18% lateral move with an unintended +/-5% hand spacing variation.
    return palms(.4 + .02*sin(i*.3), .5 + .003*i, .5 - .002*i)


def lower(i, side=0):
    hands = palms()
    h = hands[side]
    hands[side] = replace(h, y=h.y + i*.025, x=h.x + i*.009)
    return hands


class PanTests(unittest.TestCase):
    def setUp(self):
        self.z = Zoom()
        self.z.wait()
        self.t = 0
        self.feed(palms(), 16)

    def feed(self, hands, n=1):
        for _ in range(n):
            self.t += 1/30
            self.z.tick(self.t, hands)

    def test_brief_dropout_holds_then_resumes_nearby(self):
        for i in range(1, 11):
            self.feed(palms(x=.5+i*.006))
        before = self.z.view
        self.feed(palms(x=.56)[:1], 2)
        self.assertEqual(self.z.view, before)
        self.feed(palms(x=.58))
        self.assertEqual(self.z.state, 'tracking')
        self.assertEqual(self.z.view, before)
        self.feed(palms(x=.60), 3)
        self.assertGreater(self.z.view.x, before.x)

    def test_far_return_and_fist_require_confirmation(self):
        self.feed([])
        self.feed(palms(x=.7))
        self.assertEqual(self.z.state, 'holding')
        self.feed(palms(), 16)
        a,b = palms()
        self.feed([a,replace(b,name='fist')])
        self.feed(palms())
        self.assertEqual(self.z.state, 'holding')
        self.assertEqual(self.z.view, View())

    def test_no_inference_from_one_hand(self):
        for i in range(1, 14):
            self.feed(palms(x=.5+i*.01)[:1])
            self.assertEqual(self.z.view, View())
        self.feed(palms(x=.55))
        self.assertEqual(self.z.state, 'holding')

    def test_weak_pair_cannot_start_or_continue_forever(self):
        a,b = palms()
        weak = [a, replace(b, confidence=.54)]
        self.feed(weak, 2)
        self.assertEqual(self.z.state, 'tracking')
        self.feed(weak, 16)
        self.assertEqual(self.z.state, 'waiting')
        self.feed(weak, 20)
        self.assertEqual(self.z.state, 'waiting')

    def test_pan_locks_scale_then_spread_unlocks(self):
        for i in range(1,61):
            self.feed(pan(i))
            self.assertAlmostEqual(self.z.view.scale, 1., delta=.015)
        self.assertGreater(self.z.view.x, .73)
        self.assertLess(self.z.view.y, .35)
        self.feed(pan(60), 12)
        self.assertAlmostEqual(self.z.view.scale, 1., delta=.015)
        for i in range(1,7):
            self.feed(palms(.385+i*.02, .68, .38))
        self.assertGreater(self.z.view.scale, 1.18)

    def test_lower_either_hand_freezes(self):
        for side in (0,1):
            self.feed(palms(), 18)
            before = self.z.view
            for i in range(1, 13):
                self.feed(lower(i,side))
                self.assertEqual(self.z.view, before)
            self.feed([], 6)
            self.feed(palms(.29, .35), 16)
            self.assertEqual(self.z.view, before)
            self.z.reset()

    def test_slow_lowering(self):
        for i in range(1, 41):
            self.feed(lower(i*.2))
        self.assertAlmostEqual(self.z.view.y, .5, delta=.015)

    def test_coordinated_downward_pan_is_allowed(self):
        for i in range(1, 19):
            self.feed(palms(y=.5+i*.01))
        self.assertGreater(self.z.view.y, .72)
        self.assertAlmostEqual(self.z.view.scale, 1.)

    def test_slow_spread_after_pan(self):
        for i in range(1, 21):
            self.feed(palms(x=.5+i*.005))
        for i in range(1, 41):
            self.feed(palms(.4+i*.002, .6))
        self.assertGreater(self.z.view.scale, 1.15)

    def test_noisy_pan_still_completes(self):
        for seed in range(100):
            rng = random.Random(seed)
            self.z.reset()
            self.feed(palms(), 16)
            scales = []
            for i in range(1,61):
                self.feed([replace(h, x=h.x+rng.gauss(0,.002), y=h.y+rng.gauss(0,.004))
                           for h in pan(i)])
                self.assertEqual(self.z.state, 'tracking', seed)
                scales.append(self.z.view.scale)
            self.assertGreater(self.z.view.x, .72, seed)
            self.assertLess(max(scales)-min(scales), .05, seed)

    def test_pause_during_gap(self):
        self.feed([])
        self.z.pause()
        self.feed(palms(x=.55), 30)
        self.assertEqual(self.z.state, 'paused')
        self.assertEqual(self.z.view, View())

    def test_change_back_to_very_slow_zoom(self):
        self.feed(palms(x=.55), 12)
        for i in range(1, 61):
            self.feed(palms(.4 + i*.001, .55))
        self.assertGreater(self.z.view.scale, 1.11)

    def test_ambiguous_lowering_then_return(self):
        self.feed(lower(1), 5)
        self.feed(palms(), 6)
        self.assertEqual(self.z.state, 'tracking')
        self.assertEqual(self.z.view, View())

    def test_repeated_drops_during_pan(self):
        for i in range(1,61):
            hands = palms(x=.5+i*.003)
            self.feed(hands[:1] if i in (11,12,31,32,51,52) else hands)
            self.assertIn(self.z.state, ('tracking','gap'))
        self.assertGreater(self.z.view.x, .74)
