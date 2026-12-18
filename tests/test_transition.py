"""Regression cases for closing a palm and losing a V at the camera boundary."""
import unittest
from gesturelab.control import Control,Hand


class TransitionTests(unittest.TestCase):
    def setUp(self):
        self.c=Control()
        self.c.arm()
        self.t=0
        self.feed(None,10)
        self.open=Hand('palm',.5,.5,.92,.28,.65)
        self.fist=Hand('fist',.52,.61,.88,.20,.42)
        self.v=Hand('peace',.55,.5,.91,.21,.55)
        self.low=Hand('peace',.55,.80,.89,.18,.39)

    def feed(self,h,n=1):
        output=[]
        for _ in range(n):
            self.t+=.04
            output+=self.c.tick(self.t,[] if h is None else [h])
        return output

    def test_curl_freezes_before_fist(self):
        self.feed(self.open,18)
        move=self.feed(Hand('palm',.51,.54,.84,.24,.57))
        self.assertEqual(move,[('move',.5,.5)])
        self.assertEqual(self.c.state,'aim')
        self.assertEqual(self.feed(None),[])
        self.assertEqual(self.feed(self.fist,40),[('click',.5,.5)])
        self.assertEqual(self.c.state,'locked')

    def test_low_confidence_transition(self):
        self.feed(self.open,18)
        self.assertFalse(self.feed(Hand('palm',.51,.56,.54)))
        self.assertEqual(self.feed(self.fist,12),[('click',.5,.5)])

    def test_suspended_hand_drift_uses_previous_aim(self):
        self.feed(self.open,18)
        drift=Hand('palm',.515,.515,.93,.28,.65)
        self.feed(drift,5)
        self.assertEqual(self.c.state,'grace')
        self.assertGreater(self.c.xy[0],.5)
        self.assertEqual(self.feed(self.fist,25),[('click',.5,.5)])

    def test_large_move_cancels_grace_immediately(self):
        self.feed(self.open,18)
        self.feed(Hand('palm',.515,.515,.93,.28,.65),5)
        self.feed(Hand('palm',.56,.52,.93,.28,.65))
        self.assertFalse(self.feed(self.fist,10))

    def test_slow_move_does_not_extend_old_aim(self):
        self.feed(self.open,18)
        for i in range(1,12):
            self.feed(Hand('palm',.5+i*.004,.5,.95,.28,.65))
        self.assertFalse(self.feed(self.fist,10))

    def test_brief_ambiguous_curl_then_fist(self):
        self.feed(self.open,18)
        self.assertFalse(self.feed(Hand('peace',.51,.53,.74,.22,.59)))
        self.assertEqual(self.feed(self.fist,16),[('click',.5,.5)])

    def test_v_cannot_arm_a_click(self):
        for confidence,n in [(.74,2),(.93,1),(.9,8)]:
            with self.subTest(confidence=confidence,n=n):
                self.feed(self.open,18)
                self.feed(Hand('peace',.51,.53,confidence,.22,.59),n)
                self.assertFalse(self.feed(self.fist,10))

    def test_lost_hand_during_grace_cancels_after_gap(self):
        self.feed(self.open,18)
        self.feed(Hand('palm',.515,.515,.93,.28,.65),5)
        self.feed(None,5)
        self.assertFalse(self.feed(self.fist,10))

    def test_multi_hand_cancels_pending_click(self):
        self.feed(self.open,18)
        self.feed(Hand('palm',.515,.515,.93,.28,.65),5)
        self.t+=.04
        self.c.tick(self.t,[self.fist,self.open])
        self.assertEqual(self.c.state,'paused')
        self.assertFalse(self.feed(self.fist,10))

    def test_expired_anchor(self):
        self.feed(self.open,18)
        self.feed(None,5)
        self.assertFalse(self.feed(self.fist,10))
        self.assertEqual(self.c.state,'unarmed_fist')

    def test_new_target_or_moving_fist_is_not_a_click(self):
        self.feed(self.open,18)
        self.feed(self.fist)
        self.assertFalse(self.feed(Hand('fist',.69,.61),8))
        self.feed(self.open,18)
        self.feed(None)
        self.assertFalse(self.feed(Hand('fist',.70,.6),10))

    def test_translation_not_held(self):
        self.feed(self.open,18)
        moves=self.feed(Hand('palm',.5,.59,.9,.28,.65))
        self.assertGreater(moves[0][2],.53)
        self.assertFalse(self.feed(self.fist,10))

    def test_edge_requires_confirmed_scroll(self):
        weak=Hand('peace',.55,.81,.59,.18,.37)
        self.assertFalse(self.feed(weak,6))
        self.feed(self.v,10)
        self.feed(Hand('peace',.55,.65),4)
        self.feed(self.low,7)
        self.assertIn(('wheel',-1),self.feed(weak,10))
        self.assertFalse(self.feed(weak,14))
        self.assertNotEqual(self.c.state,'scroll')

    def test_loss_stops_immediately_then_recovers_reference(self):
        self.feed(self.v,10)
        self.feed(Hand('peace',.55,.68),4)
        self.feed(self.low,7)
        self.assertFalse(self.feed(None,6))
        self.assertEqual(self.c.state,'edge_hold')
        self.assertEqual(self.c.anchor,.5)
        self.assertEqual(self.feed(self.low),[('wheel',-1)])
        self.assertFalse(self.feed(None,16))
        self.assertEqual(self.c.state,'paused')

    def test_weak_center_v_does_not_produce_events(self):
        self.feed(self.v,10)
        self.feed(Hand('peace',.55,.66),6)
        self.assertFalse(self.feed(Hand('peace',.55,.67,.55,.16,.2),10))


if __name__=='__main__': unittest.main()
