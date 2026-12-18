import unittest
from gesturelab.control import Hand,Control

class Tests(unittest.TestCase):
    def setUp(self):
        self.c=Control()
        self.t=0
        self.c.arm()
        self.play(None,9)

    def play(self,name,n,y=.50,x=.50):
        out=[]
        for i in range(n):
            self.t+=.05
            out.extend(self.c.tick(self.t,[Hand(name,x,y)] if name else []))
        return out

    def test_one_click(self):
        self.play('palm',15)
        self.assertEqual(self.play('fist',45,x=.56),[('click',.5,.5)])
        self.play('palm',4)
        self.assertFalse(self.play('fist',9))
        self.play('palm',15)
        self.assertEqual(len(self.play('fist',6)),1)
    def test_no_click_after_motion(self):
        self.play('palm',14)
        self.play('palm',1,x=.61)
        self.assertFalse(self.play('fist',8))
    def test_safety(self):
        self.assertFalse(self.play('fist',15))
        self.play('palm',15)
        self.assertFalse(self.play(None,14))
        self.assertEqual(self.c.state,'paused')
        self.assertFalse(self.play('palm',15))
    def test_wheel(self):
        self.play('peace',10)
        slow=self.play('peace',20,.39)
        self.play('peace',6)
        fast=self.play('peace',20,.72)
        self.assertEqual(slow,[('wheel',1)]*2)
        self.assertTrue(len(fast)>=4 and all(a==('wheel',-1) for a in fast))
    def test_multi(self):
        self.c.tick(1,[Hand('fist',0,0)]*2)
        self.assertEqual(self.c.state,'paused')
    def test_invalid(self):
        self.play('palm',10)
        self.c.tick(self.t+.04,[],False)
        self.assertEqual(self.c.state,'paused')

if __name__=='__main__': unittest.main()
