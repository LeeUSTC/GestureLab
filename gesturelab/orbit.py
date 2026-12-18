"""Scene-only controller. Never dispatches system events."""
from math import dist
from gesturelab.control import Control
from gesturelab.zoom import Zoom, View, clamp
from gesturelab import calibration as cal


class Orbit:
    def __init__(self, path):
        self.path = path
        self.ctl = Control(cal.load(path))
        self.zoom = Zoom()
        self.zoom.MAX_SCALE = 2.65
        self.enabled = False
        self.guide = None
        self.reset()

    def reset(self):
        self.angle, self.pitch, self.scan = -.31, .38, False
        self.zoom.reset()
        self.detach()

    def detach(self):
        self.zoom.wait()
        self.ctl.stop()
        self.pair = False
        self.previous = self.recover = None
        self.stamp = None
        self.hint = '等待手掌' if self.enabled else '按空格启用'

    def command(self, cmd):
        if cmd in ('pause', 'toggle', 'guide'):
            if self.guide and cmd == 'toggle':
                return
            self.enabled = cmd == 'toggle' and not self.enabled
            self.guide = cal.Guide() if cmd == 'guide' and not self.guide else None
            self.detach()
        elif cmd == 'reset' and not self.guide:
            self.reset()
        elif cmd == 'default' or (cmd == 'save' and self.guide and self.guide.result):
            region = cal.DEFAULT if cmd == 'default' else self.guide.result
            cal.save(self.path, region)
            self.ctl.region = region
            self.command('pause')

    def tick(self, t, hands, aspect=16/9):
        if self.guide:
            self.guide.tick(t, hands)
            return
        if not self.enabled:
            return
        if self.stamp is not None and not 0 < t-self.stamp < .2:
            self.detach()
        self.stamp = t
        if len(hands) >= 2:
            self.pair = True
            self.previous = self.recover = None
            self.ctl.stop()
            self.zoom.tick(t, hands, aspect)
            z = self.zoom
            self.hint = '双掌停稳片刻'
            if z.state == 'tracking':
                self.hint = '平移' if z.panning else '双手缩放'
            if z.release_from or z.state in ('gap','waiting'):
                self.hint = '画面已定格'
            return
        if self.pair:
            self.zoom.tick(t, [], aspect)
            self.hint = '定格 · 单掌停稳恢复旋转'
            if not hands or hands[0].name != 'palm' or hands[0].confidence < .65:
                self.recover = None
                return
            p = (hands[0].x, hands[0].y)
            if not self.recover or dist(p,self.recover[1]) > .028:
                self.recover = t,p
            if t-self.recover[0] < .5:
                return
            self.detach()
        c = self.ctl
        if c.state == 'paused':
            # The scene is local only. No system mouse or desktop arming.
            c.state, c.wait_since = 'armed', t
        actions = c.tick(t, hands)
        self.hint = '手势确认中' if hands else '定格 · 等待手掌'
        if c.state != 'move':
            self.previous = None
        if c.state == 'scroll':
            self.hint = 'V 手势 · 精调倍率'
        if c.state == 'locked':
            self.hint = '切换完成 · 张掌继续'
        for kind, *args in actions:
            if kind == 'move' and c.state == 'move':
                self.hint = '可握拳切换扫描' if c.ready else '单掌旋转'
                if self.previous is None or c.ready:
                    self.previous = args
                elif dist(self.previous, args) >= .008:
                    dx, dy = (v-u for u,v in zip(self.previous,args))
                    self.angle += 2.8*dx
                    self.pitch = clamp(self.pitch+2.65*dy, -1.49, 1.49)
                    self.previous = args
            elif kind == 'click':
                self.scan = not self.scan
            elif kind == 'wheel':
                v = self.zoom.view
                self.zoom.view = View(clamp(v.scale*1.07**args[0], .5, 2.65),v.x,v.y)

    def data(self):
        v = self.zoom.view
        g = self.guide
        return dict(angle=self.angle,pitch=self.pitch,scan=self.scan,zoom=v.scale,
                    x=clamp(v.x-.5,-.31,.22),y=clamp(v.y-.5,-.32,.32),
                    enabled=self.enabled, hint=g.title if g else self.hint,
                    personal=self.ctl.region != cal.DEFAULT,
                    guide=dict(hint=g.hint, progress=g.progress) if g else None)
