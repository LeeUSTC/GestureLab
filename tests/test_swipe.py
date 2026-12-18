"""No camera, mouse, keyboard or Office calls."""
import unittest
from PIL import Image
from types import SimpleNamespace
from unittest.mock import Mock
from gesturelab.control import Hand
from gesturelab.presenter import Presenter
from gesturelab.swipe import Swipe
from gesturelab.ppt_bridge import Show


def stroke(direction=1, fps=20, duration=.3):
    frames = round(fps*duration)
    return [.5 - direction*.25*i/frames for i in range(1,frames+1)]


class Gestures(unittest.TestCase):
    def setUp(self):
        self.ctrl = Swipe()
        self.t = 0.
        self.ctrl.arm()

    def feed(self, xs, fps=20, kind="palm", confidence=.93, y=.5):
        events = []
        for x in xs:
            self.t += 1/fps
            if x is None:
                hands = []
            elif isinstance(x,list):
                hands = x
            else:
                hands = [Hand(kind,x,y,confidence)]
            result = self.ctrl.tick(self.t,hands)
            if result:
                events.append(result)
        return events

    def ready(self, fps=20):
        self.assertFalse(self.feed([.5]*round(.5*fps), fps))
        self.assertEqual(self.ctrl.state, "ready")

    def test_directions_at_variable_rates(self):
        for fps in (15,20,25,30):
            for step in (-1,1):
                self.ctrl.arm()
                self.ready(fps)
                self.assertEqual(self.feed(stroke(step,fps),fps),[step])

    def test_return_leg_and_rearm(self):
        self.ready()
        self.assertEqual(self.feed(stroke()), [1])
        self.assertFalse(self.feed([.25]*22 + list(reversed(stroke())) + stroke(-1)))
        self.ready()
        self.assertEqual(self.feed(stroke(-1)), [-1])

    def test_fist_midway_requires_new_hold(self):
        self.ready()
        self.feed([.46,.42,.37])
        self.feed([.36]*5,kind="fist")
        self.assertEqual(self.ctrl.state, "frozen")
        self.assertFalse(self.feed([.32,.28,.24]))
        self.ready()
        self.assertEqual(self.feed(stroke()), [1])

    def test_pause_ignores_everything(self):
        self.ctrl.pause()
        self.assertFalse(self.feed([.5]*12+stroke()))
        self.assertEqual(self.ctrl.state,"paused")

    def test_slow_drift_v_vertical_and_reversal(self):
        for xs in (stroke(duration=1.5), stroke(duration=.70), [.5,.45,.4,.35,.41,.45,.52,.58,.65,.72],
                   [.5,.23,.23,.23], [.5,.49,.51]*15):
            self.ctrl.arm()
            self.ready()
            self.assertFalse(self.feed(xs))
        self.ready()
        self.assertFalse(self.feed(stroke(),y=.7))
        self.assertFalse(self.feed([.5]*15+stroke(),kind="peace"))
        self.assertFalse(self.feed([.5]*15+stroke(),confidence=.63))

    def test_invalid_observation_cancels_motion(self):
        for invalid in (None,[Hand("palm",.43,.5), Hand("palm",.7,.4)]):
            self.ready()
            self.assertFalse(self.feed([.45,.4,invalid,.34,.30,.26]))
        self.ready()
        self.feed([.45,.4])
        self.t += .2
        self.assertFalse(self.feed([.35,.31,.26]))

    def test_no_stationary_hold(self):
        self.assertFalse(self.feed([.5,.51]+stroke()))
        self.assertFalse(self.feed([.25]*20+[.21,.16,.1,.05]))

    def test_short_reach_and_stop(self):
        for direction in (1,-1):
            self.ctrl.arm()
            self.ready()
            reach = [.5-direction*x for x in (.04,.06,.08,.10,.12,.125,.13,.13)]
            self.assertEqual(self.feed(reach),[direction])
            self.assertFalse(self.feed([reach[-1]]*30 + list(reversed(reach))))

    def test_blurred_stroke_with_confirmed_endpoint(self):
        self.ready()
        self.assertFalse(self.feed([.46,.45,.44]))
        self.assertFalse(self.feed([None]*5))
        self.assertTrue(self.ctrl.missing)
        self.assertFalse(self.feed([.37],confidence=.53))
        self.assertEqual(self.feed([.37,.37,.37]),[1])

    def test_disappearance_and_single_frame_return_never_turn(self):
        self.ready()
        self.assertFalse(self.feed([.46,.45,.44,None,.30,None]))
        self.assertFalse(self.feed([None]*10+[.29]*15))

    def test_missing_hand_cannot_be_replaced_by_reverse_or_fist(self):
        for replacement in (.55,[Hand("fist",.35,.5)],[Hand("peace",.35,.5)]):
            self.ready()
            self.assertFalse(self.feed([.46,.44,.42,None,replacement,.35,.34,.34,.34]))

    def test_wrist_rock_and_subthreshold_hold(self):
        self.ready()
        self.assertFalse(self.feed([.48,.45,.41]+[.41]*12+[.46,.5,.54,.5]*6))


class PresentationTests(unittest.TestCase):
    def test_first_page_shows_only_left_target_and_feedback(self):
        p = Presenter()
        p.swipe.arm()
        for i in range(10):
            p.tick(i/20,[Hand("palm",.5,.5)])
        image=p.overlay(Image.new("RGB",(416,234)))
        self.assertEqual(image.getpixel((162,100)),(255,218,88))
        self.assertEqual(image.getpixel((254,100)),(0,0,0))
        for i,x in enumerate(stroke(-1)):
            p.tick(.5+i/20,[Hand("palm",x,.5)])
        self.assertEqual(p.index,1)
        self.assertIn("向左",p.note)

    def test_local_limits(self):
        p = Presenter()
        p.swipe.arm()
        t = 0.
        for direction, expected in [(-1,1),(1,2),(1,3),(1,4),(1,5),(1,5),(-1,4)]:
            for x in [.5]*20 + stroke(direction):
                t += .05
                p.tick(t, [Hand("palm",x,.5)])
            self.assertEqual(p.index,expected)
        self.assertEqual(p.turns,5)

    def test_bridge_failure_never_retries(self):
        p = Presenter()
        bridge = p.bridge = Mock(hwnd=123,pending=None)
        p.swipe.arm()
        self.assertTrue(p.accepts(123))
        self.assertFalse(p.accepts(124))
        bridge.poll.return_value = dict(error="closed")
        p.poll()
        bridge.close.assert_called_once()
        self.assertIsNone(p.bridge)
        self.assertEqual(p.swipe.state, "paused")

    def test_outstanding_request_blocks_new_turn(self):
        p = Presenter()
        p.swipe.arm()
        bridge = p.bridge = Mock(hwnd=123,pending=True)
        for i,x in enumerate([.5]*20+stroke()):
            p.tick(i/20,[Hand("palm",x,.5)])
        bridge.send.assert_not_called()
        p.pause()
        self.assertIsNone(p.bridge)


class OfficeTests(unittest.TestCase):
    def setUp(self):
        self.app = Mock()
        self.windows = self.app.SlideShowWindows
        self.windows.Count = 1
        w = self.windows.Item.return_value
        w.IsFullScreen = 0
        self.view = w.View
        self.view.Slide.SlideIndex = 1
        self.view.GotoSlide.side_effect = lambda i:setattr(self.view.Slide,"SlideIndex",i)
        slides = w.Presentation.Slides
        slides.Count = 3
        slides.Item.side_effect = lambda i:SimpleNamespace(
            SlideShowTransition=SimpleNamespace(Hidden=i==2))
        self.show = Show(self.app)

    def test_no_foreground(self):
        with self.assertRaisesRegex(ValueError,"focus"):
            self.show.turn(1,lambda:False)
        self.view.GotoSlide.assert_not_called()

    def test_changed_window(self):
        self.windows.Item.return_value = Mock()
        with self.assertRaisesRegex(ValueError,"closed"):
            self.show.turn(1,lambda:True)
        self.view.GotoSlide.assert_not_called()

    def test_multiple_shows(self):
        for i in (0,2):
            self.windows.Count = i
            with self.assertRaisesRegex(ValueError,"count"):
                Show(self.app)

    def test_skip_hidden_and_stay_in_bounds(self):
        self.assertEqual(self.show.turn(-1,lambda:True),(1,3,False))
        self.assertEqual(self.show.turn(1,lambda:True),(3,3,True))
        self.assertEqual(self.show.turn(1,lambda:True),(3,3,False))
        self.assertEqual(self.show.turn(-1,lambda:True),(1,3,True))
        self.assertEqual(self.view.GotoSlide.call_count,2)
