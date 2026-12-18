"""Windows output guard tests. Never call real cursor or input APIs."""
import ctypes as ct
import unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace
from gesturelab import practice
from gesturelab.control import Control,Hand

class Safety(unittest.TestCase):
    def setUp(self):
        p=patch.object(practice,'user')
        self.u=p.start()
        self.addCleanup(p.stop)
        self.pad=Mock()
        self.pad.winfo_id.return_value=25
        self.pad.winfo_rootx.return_value=100
        self.pad.winfo_rooty.return_value=50
        self.u.GetAncestor.return_value=22
        self.u.GetForegroundWindow.return_value=22
        self.u.WindowFromPoint.return_value=25
        self.u.GetAsyncKeyState.return_value=0
        self.u.SetCursorPos.return_value=True
        def read(pt):
            pt._obj.x=125; pt._obj.y=70
            return True
        self.u.GetCursorPos.side_effect=read
        self.u.SendInput.side_effect=lambda n,p,s:n
    def emit(self,action):
        return practice.dispatch(self.pad,action,25,20)
    def test_foreground_guard(self):
        self.u.GetForegroundWindow.return_value=48
        self.assertFalse(self.emit(('move',)))
        self.u.SetCursorPos.assert_not_called()
    def test_covered(self):
        self.u.WindowFromPoint.return_value=27
        self.assertFalse(self.emit(('click',)))
        self.u.SendInput.assert_not_called()
    def test_loss_during_click(self):
        self.u.WindowFromPoint.side_effect=[25,30]
        self.assertFalse(self.emit(('click',)))
        self.u.SendInput.assert_not_called()
    def test_escape(self):
        self.u.GetAsyncKeyState.side_effect=lambda v:0x8000 if v==27 else 0
        self.assertFalse(self.emit(('wheel',-1)))
        self.u.SendInput.assert_not_called()
    def test_click(self):
        self.assertTrue(self.emit(('click',)))
        n,p,size=self.u.SendInput.call_args.args
        self.assertEqual((n,p[0].mouse.flags,p[1].mouse.flags),(2,2,4))
        self.assertEqual(size,40 if ct.sizeof(ct.c_void_p)==8 else 28)
    def test_wheel(self):
        for d in [1,-1]:
            self.assertTrue(self.emit(('wheel',d)))
            n,p,_=self.u.SendInput.call_args.args
            self.assertEqual(n,1)
            self.assertEqual(ct.c_int32(p[0].mouse.data).value,120*d)
    def test_wait(self):
        c=Control()
        c.arm()
        for i in range(41): c.tick(i/20,[])
        self.assertEqual(c.state,'armed')
        for i in range(41,126): c.tick(i/20,[])
        self.assertEqual(c.state,'paused')
    def test_focusout(self):
        obj=practice.App.__new__(practice.App)
        obj.ctl=Control(); obj.ctl.arm(); obj.system=True
        obj.lose_focus()
        self.assertFalse(obj.system)
        self.assertEqual(obj.ctl.state,'paused')

if __name__=='__main__':unittest.main()
