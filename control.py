"""Deterministic controller. All coordinates normalized, preview mirrored once upstream."""
from dataclasses import dataclass
from math import dist,exp
from statistics import median

def clamp(v):
    return min(1.,max(0.,v))

@dataclass(frozen=True)
class Hand:
    name:str
    x:float
    y:float
    confidence:float=1.
    width:float=0.
    height:float=0.

class Control:
    # A settled pointer may drift briefly before the detector reports a fist.
    # These limits do not slow down or constrain the visible pointer.
    AIM_LIFETIME=.26
    MAX_GAP=.17

    def __init__(self,region=(.15,.15,.85,.85)):
        self.region=region
        self.stop()

    def stop(self):
        self.state='paused'
        self.last=None
        self.gesture=None
        self.absent=None
        self.ready=False
        self.anchor=None
        self.still=None
        self.xy=None
        self.rest=None
        self.next_click=0.
        self.trail=[]
        self.neutral=None
        self.raw=None
        self.stable=[]
        self.aim=None
        self.last_palm=None
        self.clicked=False
        self.last_seen=None
        self.last_strong_v=None
        self.fist_origin=None
        self.edge=False
        self.fast=False

    def arm(self):
        self.stop()
        self.state='neutral'

    def project(self,x,y):
        l,t,r,b,*origin=self.region
        cx,cy=origin or ((l+r)/2,(t+b)/2)
        def axis(v,low,mid,high):
            return clamp(.5+.5*(v-mid)/((mid-low) if v<mid else (high-mid)))
        return axis(x,l,cx,r),axis(y,t,cy,b)

    def _remember(self,t,h):
        # Only coordinates acquired while the pointer is stable are eligible.
        self.stable=[s for s in self.stable if t-s[0]<=.16]
        self.stable.append((t,*self.xy,h.x,h.y,h.width,h.height))
        self.aim=(t,*(median(c) for c in list(zip(*self.stable))[1:]))

    def _closing(self,t,h):
        if not self.aim or not h.height: return False
        stamp,_,_,x,y,w,height=self.aim
        # A curling hand shrinks from its fingertips. A translating palm moves
        # both the top and the wrist, and should keep the normal response.
        # The extra grace period is for retaining a click candidate. Do not
        # pin an open palm that is already moving away.
        return (t-stamp<=self.AIM_LIFETIME and (self.ready or h.confidence<.85)
                and abs(h.x-x)<.045 and .009<=h.y-y<.14 and
                abs(h.y-y+(h.height-height)/2)<.043 and
                (h.height<.96*height or (h.width<.91*w and h.height<.985*height)
                 or (h.confidence<.85 and h.width<.95*w and h.height<.985*height)))

    def _near_aim(self,t,dest):
        if self.aim is None or t-self.aim[0]>self.AIM_LIFETIME:
            return False
        origin=self.aim[1:3]
        return dist(self.xy,origin)<=.032 and dist(dest,origin)<=.048

    def _can_click(self,t,h):
        if not self.aim or t<self.next_click: return False
        stamp,_,_,x,y,_,height=self.aim
        return (t-stamp<=self.AIM_LIFETIME and t-self.last_palm<=self.MAX_GAP and
                abs(h.x-x)<=.105 and
                abs(h.y-y)<=min(.23,max(.095,height*.36)))

    def tick(self,t,hands,valid=True):
        if not valid or len(hands)>1 or (self.last is not None and (t<=self.last or t-self.last>.5)):
            self.stop()
        if self.state=='paused': return []
        dt=min(.1,t-self.last) if self.last is not None else 0.
        self.last=t
        h=hands[0] if hands and hands[0].confidence>=.65 else None
        if self.state=='neutral':
            if hands: self.neutral=None
            elif self.neutral is None: self.neutral=t
            elif t-self.neutral>=.3:
                self.state='armed'
                self.wait_since=t
            return []
        # Give the operator time to bring the first hand into view after neutral.
        if self.state=='armed' and h is None:
            if t-self.wait_since>=5: self.stop()
            return []
        # A lower threshold is allowed only to continue a nearby, already
        # confirmed V at the image boundary. Never initiate an action with it.
        if self.gesture=='peace' and self.anchor is not None and hands:
            v=hands[0]
            border=v.y-v.height/2<.035 or v.y+v.height/2>.965
            if (v.name=='peace' and border and v.confidence>=.50 and t-self.last_strong_v<=.5 and
                self.raw and dist(self.raw,(v.x,v.y))<.085 and t-self.last_seen<=.16):
                h=v
        if h is None or h.name not in ('palm','peace','fist'):
            self.ready=False
            if self.absent is None: self.absent=t
            if (self.gesture=='peace' and self.anchor is not None and
                t-self.last_seen<=.35 and (not hands or hands[0].name=='peace')):
                self.state='edge_hold'
                self.trail.clear()
                self.direction=0
                return []
            # Brief transition frames may be unclassified. Emit nothing,
            # and expire the pre-click position on a real loss or another pose.
            if (not self.aim or self.gesture not in ('palm',None) or
                t-self.aim[0]>self.AIM_LIFETIME or t-self.last_palm>self.MAX_GAP or
                (hands and hands[0].name not in ('palm','fist'))):
                self.aim=None
            self.stable.clear()
            self.anchor=self.gesture=self.raw=self.still=None
            self.state='hold'
            self.trail.clear()
            if t-self.absent>=.5: self.stop()
            return []
        self.absent=None
        self.last_seen=t
        if h.name=='peace' and h.confidence>=.65: self.last_strong_v=t
        if self.raw and dist(self.raw,(h.x,h.y))>.28:
            self.stop()
            return []
        self.raw=(h.x,h.y)
        if h.name!=self.gesture:
            # One ambiguous folding frame can resemble a V. It cannot emit
            # a wheel event; a second V frame cancels the previous aim.
            folding_v=(self.gesture=='palm' and h.name=='peace' and
                       h.confidence<.80 and self._closing(t,h))
            self.ready=h.name=='fist' and self._can_click(t,h)
            self.fist_origin=self.raw if self.ready else None
            if self.ready: self.xy=self.aim[1:3]
            if not folding_v: self.aim=None
            self.stable.clear()
            self.clicked=False
            self.gesture=h.name
            self.start=t
            self.frames=0
            self.anchor=self.still=None
            self.state='confirm'
            self.trail=[]
        self.frames+=1
        if h.name=='peace' and self.frames>1: self.aim=None
        age=t-self.start
        if h.name=='fist' and self.ready and dist(self.fist_origin,self.raw)>.10:
            self.ready=False
        if age<(.15 if h.name=='fist' else .1) or self.frames<3: return []
        if h.name=='palm':
            self.state='move'
            self.last_palm=t
            if self._closing(t,h):
                self.xy=self.aim[1:3]
                self.state='aim'
                return [('move',*self.xy)]
            dest=self.project(h.x,h.y)
            if self.xy is None: self.xy=dest
            gap=dist(dest,self.xy)
            if gap>.003:
                tau=.080-.045*clamp(gap/.08)
                a=1-exp(-dt/tau)
                self.xy=tuple(p+a*(q-p) for p,q in zip(self.xy,dest))
            # Small tremors after settling should not restart the dwell timer.
            radius=.018 if self.ready else .012
            if self.still is None or dist(self.rest,self.xy)>radius or gap>.025:
                self.still=t
                self.rest=self.xy
            self.ready=(t-self.still>=.20 and age>=.25 and t>=self.next_click)
            if self.ready:
                self._remember(t,h)
            elif self._near_aim(t,dest):
                # Keep the last good aim, without refreshing its timestamp.
                self.state='grace'
            else:
                self.stable.clear()
                self.aim=None
            return [('move',*self.xy)]
        if h.name=='fist':
            if self.ready and age<=.45 and self.xy is not None:
                self.ready=False
                self.clicked=True
                self.state='locked'
                self.next_click=t+.5
                return [('click',*self.xy)]
            self.state='locked' if self.clicked else 'unarmed_fist'
            return []
        self.state='scroll'
        self.edge=h.y-h.height/2<.035 or h.y+h.height/2>.965
        self.trail.append(h.y)
        self.trail=self.trail[-3:]
        if self.anchor is None:
            self.anchor=h.y
            self.direction=0
            self.next_step=t
        delta=self.anchor-median(self.trail)
        direction=1 if delta>0 else -1
        if abs(delta)<.05 or self.direction!=direction:
            self.direction=0
            self.next_step=t
        if abs(delta)>=.08: self.direction=direction
        self.fast=abs(delta)>.18
        if self.direction and t>=self.next_step:
            self.next_step=t+(0.2 if self.fast else .5)
            return [('wheel',self.direction)]
        return []
