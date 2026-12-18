"""Exercise the Tk event paths with synthetic detections and mocked system APIs."""
from types import SimpleNamespace
import io
import json
import unittest
from unittest.mock import Mock, patch
from PIL import Image

from gesturelab import practice
from tests.test_zoom import palms
from tests.test_swipe import stroke
from gesturelab.control import Hand


class Switching(unittest.TestCase):
    def setUp(self):
        for name in ("user", "dispatch", "foreground", "clock"):
            patcher = patch.object(practice, name)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.user.GetAsyncKeyState.return_value = 0
        self.foreground.return_value = True
        self.t = 100.
        self.clock.side_effect = lambda: self.t
        root = practice.tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        root.after = Mock()
        self.app = practice.App(root, SimpleNamespace(photo=False, bench=0))
        self.app.pad.winfo_width = lambda: 600
        self.app.pad.winfo_height = lambda: 480
        self.img = Image.new("RGB", (416,234))
        self.frame([])

    def frame(self, hands, n=1):
        for _ in range(n):
            self.t += 1/30
            self.app.latest = (self.t, hands, self.img, 16/9)
            self.app.update()

    def key(self, system=False):
        self.app.toggle(system)
        self.app.release("F8" if system else "space")

    def track(self):
        self.app.change_mode()
        self.key()
        self.frame(palms(), 16)
        self.assertEqual(self.app.zoom.state, "tracking")
        self.frame(palms(.5), 8)
        self.assertGreater(self.app.zoom.view.scale, 1.15)

    def test_switch_from_real_mouse_and_back(self):
        app = self.app
        self.key(True)
        self.frame([], 16)
        self.assertTrue(app.system)
        self.assertEqual(app.ctl.state, "armed")
        self.track()
        self.key(True)
        app.tap(1,2)
        app.roll(1)
        self.assertEqual((app.clicks,app.scroll), (0,0))
        self.assertFalse(app.system)
        self.assertEqual(app.ctl.state, "paused")
        app.change_mode()
        self.frame(palms(), 5)
        self.assertFalse(app.system)
        self.assertEqual(app.zoom.state, "paused")
        self.assertEqual(app.ctl.state, "paused")
        self.key(True)
        self.assertEqual(app.ctl.state, "neutral")
        self.frame(palms())
        self.assertEqual(app.ctl.state, "paused")
        self.dispatch.assert_not_called()

    def test_focus_and_stale_frame(self):
        self.track()
        saved = self.app.zoom.view
        self.foreground.return_value = False
        self.frame(palms(.6))
        self.assertEqual(self.app.zoom.state, "paused")
        self.assertEqual(self.app.zoom.view, saved)
        self.foreground.return_value = True
        self.key()
        self.frame(palms(), 16)
        self.assertEqual(self.app.zoom.state, "tracking")
        self.t += .2
        self.app.update()
        self.assertEqual(self.app.zoom.state, "paused")
        self.assertEqual(self.app.zoom.view, saved)
        self.dispatch.assert_not_called()

    def test_reset_and_cancel_file(self):
        self.track()
        self.app.reset()
        self.assertEqual(self.app.zoom.view.scale, 1)
        self.assertEqual(self.app.zoom.state, "waiting")
        with patch.object(practice.filedialog, "askopenfilename", return_value=""):
            self.app.open_photo()
        self.assertEqual(self.app.zoom.state, "paused")
        self.dispatch.assert_not_called()

    def test_gap_and_trace_do_not_emit_mouse_or_images(self):
        self.track()
        app = self.app
        app.trace = io.StringIO()
        self.frame(palms(.5)[:1])
        self.assertEqual(app.zoom.state, "gap")
        self.assertIn("定格", app.status.cget("text"))
        self.frame(palms(.5))
        rows = [json.loads(line) for line in app.trace.getvalue().splitlines()]
        self.assertEqual([s["state"] for s in rows], ["gap", "tracking"])
        self.assertEqual(rows[0]["view"], rows[1]["view"])
        self.assertEqual(set(rows[0]), {"t","aspect","hands","state","pan","release","view"})
        self.assertEqual(set(rows[1]["hands"][0]), {"x","y","width","height","name","confidence"})
        app.change_mode()
        saved = app.trace.getvalue()
        self.frame(palms())
        self.assertEqual(app.trace.getvalue(), saved)
        self.dispatch.assert_not_called()

    def test_local_slides_and_mode_guards(self):
        app = self.app
        app.slide_trace=True
        app.trace=io.StringIO()
        self.key(True)
        self.frame([],16)
        app.slide_mode()
        self.assertFalse(app.system)
        self.assertEqual(app.ctl.state,"paused")
        self.key(True)
        self.assertEqual(app.slides.swipe.state,"paused")
        self.key()
        self.frame([Hand("palm",.5,.5)],12)
        for x in stroke():
            self.frame([Hand("palm",x,.5)])
        self.assertEqual(app.slides.index,2)
        row=json.loads(app.trace.getvalue().splitlines()[-1])
        self.assertEqual((row['slide'],row['turns'],row['connected']),(2,1,False))
        self.frame([Hand("fist",.5,.5)],6)
        self.assertEqual(app.slides.swipe.state,"frozen")
        app.roll(1)
        app.tap(30,30)
        self.assertEqual((app.clicks,app.scroll),(0,0))
        self.foreground.return_value=False
        self.frame([])
        self.assertEqual(app.slides.swipe.state,"paused")
        app.change_mode()
        self.assertTrue(app.picture)
        self.assertFalse(app.presenting)
        saved=app.trace.getvalue()
        self.frame(palms())
        self.assertEqual(saved,app.trace.getvalue())
        self.dispatch.assert_not_called()

    def test_stalled_camera_cancels_swipe_and_requires_fresh_hold(self):
        app = self.app
        app.slide_mode()
        self.key()
        self.frame([Hand("palm",.5,.5)],12)
        for x in (.46,.42,.38):
            self.frame([Hand("palm",x,.5)])
        self.t+=.19
        app.update()
        self.assertEqual(app.slides.swipe.state,'waiting')
        self.frame([Hand("palm",.26,.5)],6)
        self.assertEqual(app.slides.index,1)
        self.frame([Hand("palm",.5,.5)],12)
        self.assertEqual(app.slides.swipe.state,'ready')
        self.t+=.51
        app.update()
        self.assertEqual(app.slides.swipe.state,'paused')
        self.dispatch.assert_not_called()

    def test_only_connected_show_can_keep_focus(self):
        app = self.app
        app.slide_mode()
        app.slides.bridge = Mock(hwnd=77,pending=None)
        app.slides.bridge.poll.return_value = None
        self.key()
        self.foreground.return_value = False
        self.user.GetForegroundWindow.return_value = 77
        app.lose_focus()
        self.frame([Hand("palm",.5,.5)],12)
        self.assertEqual(app.slides.swipe.state,"ready")
        self.user.GetForegroundWindow.return_value = 78
        self.frame([Hand("palm",.46,.5)])
        self.assertEqual(app.slides.swipe.state,"paused")
        app.slides.bridge.send.assert_not_called()
        self.dispatch.assert_not_called()
