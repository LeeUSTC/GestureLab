"""Five comfortable positions in mirrored image coordinates. No image storage."""
import json
from math import dist, isfinite
from pathlib import Path
from statistics import median

DEFAULT = (.15, .15, .85, .85, .5, .5)
LABELS = ('自然居中', '向左', '向右', '向上', '向下')


def valid(r):
    if len(r) != 6 or not all(type(v) in (float, int) and isfinite(v) and 0 <= v <= 1 for v in r):
        return False
    l, t, right, b, x, y = r
    return min(x-l, right-x, y-t, b-y) >= .105


def profile(camera):
    return Path(__file__).resolve().parents[1] / '.local' / f'mirror-{camera}.json'


def load(path):
    try:
        obj = json.loads(path.read_text(encoding='utf8'))
        r = tuple(obj['region'])
        if obj['version'] == 1 and valid(r):
            return r
    except (KeyError, TypeError, ValueError, OSError):
        pass
    return DEFAULT


def save(path, region):
    if not valid(region):
        raise ValueError('无效范围')
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(dict(version=1, region=region)), encoding='utf8')
    temp.replace(path)


class Guide:
    def __init__(self):
        self.points = []
        self.samples = []
        self.result = None
        self.progress = 0.
        self.hint = '掌心朝向镜头，保持舒适坐姿'

    @property
    def title(self):
        if self.result:
            return '范围已生成 · Enter 保存'
        return f'{len(self.points)+1} / 5    {LABELS[len(self.points)]}'

    def clear(self, message):
        self.samples.clear()
        self.progress = 0.
        self.hint = message

    def tick(self, t, hands):
        if self.result:
            return
        if len(hands) != 1 or hands[0].name != 'palm' or hands[0].confidence < .65:
            return self.clear('请只伸出一只张开的手掌')
        h = hands[0]
        p = (h.x, h.y)
        if not all(0 <= v <= 1 for v in p):
            return self.clear('手掌移回画面')
        i = len(self.points)
        if i:
            x, y = self.points[0]
            if (x-h.x, h.x-x, y-h.y, h.y-y)[i-1] < .106:
                return self.clear('向提示方向再移动一点')
        if self.samples and (not 0 < t-self.samples[-1][0] <= .17 or dist(p, self.samples[0][1]) > .026):
            self.clear('')
        self.samples.append((t, p))
        self.progress = min(1., (t-self.samples[0][0])/.5, len(self.samples)/6)
        self.hint = '到舒适边界后停稳半秒' if i else '自然放松，停稳半秒'
        if self.progress >= 1:
            self.points.append(tuple(map(median, zip(*(v for _, v in self.samples)))))
            self.clear('请按新方向移动')
            if len(self.points) == 5:
                c, l, r, u, d = self.points
                self.result = (l[0], u[1], r[0], d[1], *c)
                self.hint = '确认青色范围，或按 K 取消'
                self.progress = 1.
