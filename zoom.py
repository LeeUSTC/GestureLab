"""Two open palms control an image only. No mouse or UI dependencies."""
from dataclasses import dataclass
from math import dist, exp, hypot, log


@dataclass(frozen=True)
class View:
    scale: float = 1.
    x: float = .5  # image centre, in viewport fractions
    y: float = .5


def clamp(value, lo, hi):
    return max(lo, min(hi, value))


def palm_pair(hands, aspect, min_confidence=.65):
    """Return left/right centres and distance in units of frame width."""
    if len(hands) != 2 or any(h.name != "palm" or h.confidence < min_confidence for h in hands):
        return None
    a, b = sorted(hands, key=lambda h: h.x)
    if b.x - a.x < max(.105, .35 * (a.width + b.width)):
        return None  # hands touching, crossing or duplicate boxes
    left, right = (a.x, a.y), (b.x, b.y)
    return left, right, hypot(b.x - a.x, (b.y - a.y) / aspect)


class Zoom:
    HOLD = .4
    RECOVER = .15
    MIN_SCALE, MAX_SCALE = .5, 5.

    def __init__(self):
        self.view = View()
        self.pause()

    def pause(self):
        self.wait()
        self.state = "paused"

    def wait(self):
        self.state = "waiting"
        self.progress = 0.
        self.previous = None
        self.last = None
        self.anchor = None
        self.strong = None
        self.panning = False
        self.release_from = None
        self.history = []

    def reset(self):
        self.view = View()
        if self.state != "paused":
            self.wait()

    def start(self, t, pair):
        self.state = "tracking"
        self.base = self.view
        self.origin = self.mid = self.centre(pair)
        self.span = self.filtered_span = pair[2]
        self.history = [(t, pair)]
        self.panning = False
        self.release_from = None

    def candidate(self, t, hands, aspect):
        pair = palm_pair(hands, aspect)
        if pair is not None:
            self.strong = t
            return pair
        # Only a recently confirmed pair can survive a dip in confidence.
        if (self.state in ("tracking", "gap") and 0 < t-self.strong <= self.RECOVER
                and len(hands) <= 2 and all(h.name == "palm" for h in hands)):
            weak = palm_pair(hands, aspect, .50)
            if (weak and self.state == "tracking"
                    and max(dist(weak[i], self.previous[i]) for i in (0, 1)) < .045
                    and abs(log(weak[2]/self.previous[2])) < .08):
                return weak
            # Never extrapolate from one hand. Keep the view still until both
            # return. Overlap or a different gesture cancels the grip instead.
            if len(hands) < 2 or palm_pair(hands, aspect, .45):
                self.state = "gap"
                return None
        self.wait()
        return None

    @staticmethod
    def drop_distance(ref, pair):
        for i in (0, 1):
            dy = pair[i][1] - ref[i][1]
            dx = abs(pair[i][0] - ref[i][0])
            other = pair[1-i][1] - ref[1-i][1]
            if dy > 1.15*dx and abs(other) < .35*dy:
                return dy
        return 0.

    def lowering(self, t, pair):
        # A single noisy frame can look like a release. Freeze immediately,
        # but only disengage if the same hand continues down.
        if self.release_from:
            since, ref = self.release_from
            dy = self.drop_distance(ref, pair)
            if dy > .010:
                if dy >= .038 or t-since >= .15:
                    self.wait()
                return True
            self.release_from = None
        for _, ref in self.history:
            dy = self.drop_distance(ref, pair)
            if dy >= .038:
                self.wait()
                return True
            if dy >= .014:
                self.release_from = (t, ref)
                return True
        return False

    def pan_lock(self, pair):
        # Common motion means pan. Keep that scale until a deliberate
        # separation change dominates translation, even if the hands stop.
        ref = self.history[0][1]
        shift = dist(self.centre(pair), self.centre(ref))
        spread = abs(pair[2] - ref[2])
        if shift > .006 and spread < 1.8*shift:
            self.panning = True
            self.pan_span = pair[2]
        elif self.panning and (spread > max(.008, 2*shift) or
                               (shift <= .006 and abs(pair[2]-self.pan_span) > .04*self.pan_span)):
            self.panning = False
            self.base = self.view
            self.origin = self.mid
            self.span = self.filtered_span = self.pan_span

    def tick(self, t, hands, aspect=16/9):
        if self.state == "paused":
            return
        pair = self.candidate(t, hands, aspect)
        if not pair:
            return
        if self.last is not None:
            dt = t - self.last
            jump = max(dist(pair[i], self.previous[i]) for i in (0, 1))
            ratio = abs(log(pair[2]/self.previous[2]))
            if not 0 < dt <= self.RECOVER or jump > .14 or ratio > .36:
                self.wait()
            elif self.state == "gap":
                if jump <= .085 and ratio <= .16 and self.drop_distance(self.previous, pair) < .014:
                    # For a continuing pan keep the original mapping. A changed
                    # grip gets a new baseline. Both paths freeze the first frame.
                    if not (self.panning and jump <= .045 and ratio < .055):
                        self.start(t, pair)
                    else:
                        self.state = "tracking"
                        self.history = [(t, pair)]
                        self.pan_span = pair[2]
                    self.last, self.previous = t, pair
                    return
                self.wait()
        self.last, self.previous = t, pair
        if self.state != "tracking":
            if self.anchor is None or max(dist(pair[i], self.anchor[i]) for i in (0, 1)) > .045:
                self.anchor, self.since = pair, t
            self.state = "holding"
            self.progress = min(1., (t - self.since) / self.HOLD)
            if self.progress >= 1:
                self.strong = t
                self.start(t, pair)
            return

        self.history = [(stamp, p) for stamp, p in self.history if t-stamp <= .18]
        if self.lowering(t, pair):
            return
        if not self.history:
            # A release candidate held the image still for the entire history.
            # Resume from that view, without chasing a stale midpoint.
            self.start(t, pair)
            return
        self.pan_lock(pair)
        self.history.append((t, pair))

        # Absolute displacement from the grip, never integrate frame-to-frame noise.
        # Freeze small errors, shorten the filter time constant for fast motion.
        mid = self.centre(pair)
        error = dist(mid, self.mid)
        if error > .007:
            alpha = 1 - exp(-dt * min(30, 10 + 240 * error))
            self.mid = tuple(p + alpha * (q-p) for p, q in zip(self.mid, mid))
        error = abs(log(pair[2] / self.filtered_span))
        if not self.panning and error > .015:
            alpha = 1 - exp(-dt * min(30, 10 + 90 * error))
            self.filtered_span += alpha * (pair[2] - self.filtered_span)

        scale = clamp(self.base.scale * self.filtered_span / self.span,
                      self.MIN_SCALE, self.MAX_SCALE)
        # Preserve the point under the initial midpoint as the hands spread.
        def position(initial, current, centre):
            value = initial + 1.5 * (current-initial) + (centre-initial) * scale / self.base.scale
            limit = .38 + .5 * max(0., scale-1)
            return clamp(value, .5-limit, .5+limit)
        x, y = (position(p, q, c) for p, q, c in zip(self.origin, self.mid, (self.base.x, self.base.y)))
        self.view = View(scale, x, y)

    @staticmethod
    def centre(pair):
        return tuple((a+b)/2 for a, b in zip(pair[0], pair[1]))
