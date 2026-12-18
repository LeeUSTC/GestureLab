"""Replay one fixed, manually reviewed click interval. Input contains coordinates only."""
import argparse
import csv
import json
from pathlib import Path
from statistics import median
from gesturelab.control import Control, Hand

STARTS = [1084,1184,1257,1389,1450,1504,1572,1638]


def compare(path):
    with path.open(encoding='utf-8-sig') as f:
        rows = [r for r in csv.DictReader(f) if 520 <= int(r['frame']) <= 2482]
    if [int(r['frame']) for r in rows] != list(range(520,2483)):
        raise ValueError('Expected development recording frames 520..2482')
    times = {int(r['frame']):float(r['t']) for r in rows}
    starts = [times[i] for i in STARTS]
    c = Control()
    c.arm()
    events = {'raw':[], 'edge':[], 'state':[]}
    previous = False
    for row in rows:
        t = float(row['t'])
        count = int(row['count'])
        h = Hand(row['label'],float(row['x'])/416,float(row['y'])/234,
                 float(row['conf']),float(row['w'])/416,float(row['h'])/234)
        positive = count == 1 and h.name == 'fist' and h.confidence >= .65
        if positive:
            events['raw'].append(t)
            if not previous:
                events['edge'].append(t)
        previous = positive
        if c.state == 'paused':
            c.arm()
        if any(a[0]=='click' for a in c.tick(t,[h]*count)):
            events['state'].append(t)
    duration = times[2482]-times[520]
    result = dict(frames=len(rows), seconds=round(duration,3), start_frames=STARTS, window_s=1.8)
    for kind, emitted in events.items():
        groups = [[t-start for t in emitted if start<=t<start+1.8] for start in starts]
        delays = [s[0]*1000 for s in groups if s]
        extra = len(emitted)-len(delays)
        result[kind] = dict(total=len(emitted),counts=[len(g) for g in groups],
            misses=len(starts)-len(delays),additional=extra,
            first_ms=[round(s[0]*1000,1) if s else None for s in groups],
            outside=len(emitted)-sum(map(len,groups)),additional_per_min=round(60*extra/duration,2),
            median_ms=round(median(delays),1) if delays else None)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('csv', type=Path)
    print(json.dumps(compare(parser.parse_args().csv), indent=2))
