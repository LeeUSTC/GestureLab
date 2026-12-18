"""Paired comparison of a two-hand controller with and without scale locking."""
import argparse
import json
import math
from pathlib import Path
from statistics import median

from gesturelab.control import Hand
from gesturelab.zoom import Zoom


class Unlocked(Zoom):
    def pan_lock(self, pair):
        # Single intervention: keep updating the inter-hand distance during pan.
        pass


def measure(samples):
    controllers = (Unlocked(), Zoom())
    for controller in controllers:
        controller.wait()
    paths = [[], []]
    for t, hands, aspect in samples:
        for ctl, path in zip(controllers, paths):
            ctl.tick(t, hands, aspect)
            if ctl.state == "tracking":
                path.append((t, ctl.view))
    if not paths[0] or [t for t, _ in paths[0]] != [t for t, _ in paths[1]]:
        raise ValueError("Expected matching nonempty tracking intervals")
    result = dict(frames=len(paths[0]), duration_s=round(paths[0][-1][0]-paths[0][0][0], 5))
    for k, path in zip(("unlocked", "locked"), paths):
        first, last = path[0][1], path[-1][1]
        ratios = [v.scale/first.scale for _, v in path]
        result[k] = dict(range_pct=100*(max(ratios)-min(ratios)),
                         displacement=math.hypot(last.x-first.x, last.y-first.y),
                         final_ratio=ratios[-1])
    return result


def synthetic(fps, phase, task):
    for i in range(3*fps+1):
        t = i/fps
        u = min(1., max(0., (t-.7)/2))
        mid = .5 + (.18*u if task != "zoom" else 0)
        span = .4
        if task == "pan":
            span += .02*math.sin(4*math.pi*u + phase)
        else:
            span += .12*u
        yield t, [Hand("palm", mid+sign*span/2, .5, .95, .1, .2)
                  for sign in (-1, 1)], 16/9


def recorded(path):
    # One contiguous interval of the annotated development recording.
    # Include its preceding stationary acquisition and rebase both to 1x.
    rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    start = next(i for i, row in enumerate(rows)
                 if 203.48 <= row["t"] < 203.51 and row["state"] == "tracking")
    while start > 0 and rows[start-1]["state"] == "holding":
        start -= 1
    for row in rows[start:]:
        if row["t"] >= 217.14:
            break
        yield row["t"], [Hand(**item) for item in row["hands"]], row["aspect"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trace", type=Path)
    a = parser.parse_args()
    stats = {}
    for task in ("pan", "zoom", "combined"):
        pairs = [measure(synthetic(fps, phase, task)) for fps in (15, 20, 25, 30)
                 for phase in ([i*math.pi/10 for i in range(20)] if task == "pan" else [0])]
        stats[task] = dict(trials=len(pairs))
        for key in ("unlocked", "locked"):
            stats[task][key] = {metric: round(median(p[key][metric] for p in pairs), 6)
                                for metric in pairs[0][key]}
    if a.trace:
        stats["recorded"] = measure(recorded(a.trace))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
