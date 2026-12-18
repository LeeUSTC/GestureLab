from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from gesturelab.calibration import DEFAULT, load, valid
from gesturelab.control import Hand
from gesturelab.orbit import Orbit


def palm(x=.5,y=.5):
    return Hand('palm',x,y)


class OrbitTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'mirror.json'
        self.o = Orbit(self.path)
        self.t = 0.
        self.o.command('toggle')

    def frames(self, hands, n=20):
        for _ in range(n):
            self.t += 1/30
            self.o.tick(self.t, hands)

    def test_calibration_and_reset(self):
        o = self.o
        o.command('guide')
        self.frames([palm()],8)
        self.frames([palm(),palm(.6)])
        self.assertEqual(o.guide.points,[])
        for x,y in [(.44,.54),(.28,.5),(.74,.5),(.5,.38),(.5,.72)]:
            self.frames([palm(x,y)])
        self.assertFalse(self.path.exists())
        o.command('save')
        self.assertFalse(o.enabled)
        self.assertTrue(valid(load(self.path)))
        self.assertEqual(o.ctl.project(.44,.54),(.5,.5))
        self.assertEqual(o.ctl.project(.28,.72),(0,1))
        self.assertEqual(Orbit(self.path).ctl.region,load(self.path))
        o.command('default')
        self.assertEqual(load(self.path),DEFAULT)

    def test_cancel_corrupt_and_small(self):
        self.path.write_text('[]')
        self.assertEqual(load(self.path),DEFAULT)
        self.o.command('guide')
        self.frames([palm()])
        self.frames([palm(.47)])
        self.assertEqual(len(self.o.guide.points),1)
        self.o.command('guide')
        self.assertFalse(self.o.enabled)
        self.assertEqual(self.path.read_text(),'[]')

    def test_click_once_rotate_and_freeze(self):
        self.frames([palm()])
        self.frames([palm(.61)])
        before=self.o.angle
        self.assertGreater(before,-.15)
        self.frames([Hand('fist',.61,.54)],48)
        self.assertTrue(self.o.scan)
        self.frames([])
        self.frames([palm(.31)])
        self.assertAlmostEqual(self.o.angle,before)
        self.o.command('pause')
        self.frames([palm(.54)])
        self.assertAlmostEqual(self.o.angle,before)

    def test_zoom_release_and_resume(self):
        self.frames([palm(.32),palm(.68)])
        self.frames([palm(.26),palm(.74)],8)
        before = self.o.zoom.view
        self.assertGreater(before.scale,1.1)
        self.frames([palm(.26)],9)
        self.frames([palm(.36),palm(.65)])
        self.assertEqual(before,self.o.zoom.view)
        self.frames([palm(.36)],32)
        self.assertEqual(self.o.angle,-.31)

    def test_scroll(self):
        self.frames([Hand('peace',.5,.5)])
        self.frames([Hand('peace',.5,.32)])
        self.assertGreater(self.o.zoom.view.scale,1)
        self.assertFalse(self.o.scan)

    def test_jump_time_does_not_rotate(self):
        self.frames([palm()])
        self.t+=1
        self.frames([palm(.74)])
        self.assertEqual(self.o.angle,-.31)
