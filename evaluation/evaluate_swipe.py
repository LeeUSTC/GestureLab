"""Repeatable synthetic swipe trials. These are not human accuracy estimates."""
from collections import Counter
from random import Random
from gesturelab.control import Hand
from gesturelab.swipe import Swipe


def trial(seed, fps, direction):
    rng = Random(seed)
    ctrl = Swipe()
    ctrl.arm()
    x = rng.uniform(.46,.54)
    y = rng.uniform(.32,.68)
    width = rng.uniform(.23,.30)
    drift = rng.uniform(-.06,.06)
    length = round(rng.uniform(.24,.42)*fps)
    path = [0.]*round(.55*fps) + [i/length for i in range(1,length+1)]
    path += [1.]*round(.2*fps) + [i/length for i in reversed(range(length))] + [0.]*fps
    events = []
    for i, f in enumerate(path):
        hand = Hand("palm", x-direction*width*f+rng.gauss(0,.003),
                    y+drift*f+rng.gauss(0,.004), .92)
        step = ctrl.tick(i/fps, [hand])
        if step:
            events.append(step)
    if not events:
        return "miss"
    if len(events)>1:
        return "duplicate"
    return "correct" if events[0]==direction else "wrong"


if __name__ == "__main__":
    for fps in (15,20,25,30):
        for direction in (1,-1):
            results = Counter(trial(seed,fps,direction) for seed in range(50))
            print(fps, "next" if direction==1 else "previous", dict(results))
