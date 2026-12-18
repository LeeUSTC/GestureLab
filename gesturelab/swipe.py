"""Mirror coordinates: a leftward open-palm stroke advances one slide."""
from math import dist
from statistics import median


class Swipe:
    HOLD = .30
    COOLDOWN = .50
    DISTANCE = .19
    TARGET = .11
    SETTLE = .075
    LOST = .36
    ONSET = .032
    MIN_SPEED = .45
    LEFT, RIGHT = .40, .60
    MAX_GAP = .145
    MAX_TIME = .60

    def __init__(self):
        self.pause()

    def pause(self):
        self.arm()
        self.state = "paused"

    def arm(self):
        self.last = None
        self.until = 0.
        self.return_x = None
        self.reset()

    def reset(self, state="waiting"):
        self.state = state
        self.progress = 0.
        self.trail = []
        self.anchor = None
        self.motion_start = None
        self.settle = None
        self.missing = False
        self.seen = None
        self.point = None
        self.after_gap = 0

    def home(self):
        if self.return_x is None:
            return self.LEFT,self.RIGHT
        return max(self.LEFT,self.return_x-.085),min(self.RIGHT,self.return_x+.085)

    def tick(self, t, hands):
        """Return +1 (next), -1 (previous), or 0. No OS side effects."""
        if self.state == "paused":
            return 0
        if self.last is not None and (t <= self.last or t-self.last > self.MAX_GAP):
            self.reset()
        self.last = t
        # Only bridge a gap in an already established stroke. Never act on
        # missing frames or carry an old endpoint across a gap.
        if (not hands and self.state == "moving" and len(self.trail) >= 4
                and abs(self.trail[-1][0]-self.anchor[0]) >= .045
                and t-self.seen <= self.LOST):
            self.missing = True
            self.after_gap = 2
            self.settle = None
            return 0
        if len(hands) != 1:
            self.reset()
            return 0
        hand = hands[0]
        if hand.name == "fist" and hand.confidence >= .65:
            self.reset("frozen")
            return 0
        minimum = .50 if self.state == "moving" else .65
        if hand.name != "palm" or hand.confidence < minimum:
            self.reset()
            return 0
        if t < self.until:
            self.state = "cooldown"
            return 0

        p = (hand.x, hand.y)
        if self.missing:
            dx0 = self.trail[-1][0]-self.anchor[0]
            if (t-self.seen > self.LOST or (p[0]-self.trail[-1][0])*dx0 < -.001
                    or abs(p[1]-self.trail[-1][1]) > .07):
                self.reset()
                return 0
            self.missing = False
        self.point = p
        self.seen = t
        self.after_gap = max(0,self.after_gap-1)
        if self.state not in ("ready", "moving"):
            left,right = self.home()
            if not (left <= hand.x <= right and .18 <= hand.y <= .82):
                self.reset()
                return 0
            if self.state != "holding" or dist(p, self.trail[0]) > .045:
                self.reset("holding")
                self.since = t
            self.trail.append(p)
            self.progress = min(1., (t-self.since)/self.HOLD)
            if self.progress >= 1 and len(self.trail) >= 4:
                self.anchor = tuple(map(median, zip(*self.trail)))
                self.trail = [self.anchor]
                self.return_x = None
                self.state = "ready"
            return 0

        dx, dy = hand.x - self.anchor[0], hand.y - self.anchor[1]
        if abs(dy) > .115 or dist(p, self.trail[-1]) > .145:
            self.reset()
            return 0
        if self.state == "ready":
            if abs(dx) < self.ONSET:
                if abs(dy) > .06:
                    self.reset()
                return 0
            self.motion_start = t
            self.state = "moving"
        self.trail.append(p)
        elapsed = t-self.motion_start
        self.progress = min(1., abs(dx)/self.TARGET)
        path = sum(abs(a[0]-b[0]) for a,b in zip(self.trail,self.trail[1:]))
        if elapsed > self.MAX_TIME or path-abs(dx) > .055:
            self.reset()
            return 0
        # Either sweep through quickly, or move past the visible target
        # and stop. A short stop distinguishes a deliberate reach from drift.
        if abs(dx) < self.TARGET:
            self.settle = None
        elif self.settle is None or dist(p,self.settle[1]) > .021:
            self.settle = (t,p)
        settled = (self.settle is not None and t-self.settle[0] >= self.SETTLE
                   and self.settle[0]-self.motion_start <= .45)
        fast = abs(dx) >= self.DISTANCE and abs(dx)-self.ONSET >= self.MIN_SPEED*elapsed
        if (len(self.trail) >= 4 and elapsed >= .065 and hand.confidence >= .65 and not self.after_gap
                and (fast or settled) and abs(dy) <= .60*abs(dx) and abs(dx) >= .80*path):
            self.until = t + self.COOLDOWN
            self.return_x = self.anchor[0]
            self.state = "cooldown"
            return 1 if dx < 0 else -1
        return 0
