"""Presentation practice surface and opt-in live slide-show controls."""
from PIL import ImageDraw
from gesturelab.ppt_bridge import Bridge
from gesturelab.swipe import Swipe

MINT = "#72e2bf"
WHITE = "#f3f7fc"
MUTED = "#b5c9df"
FONT = "Microsoft YaHei UI"
CARDS = [
    ("01", "隔空翻页", "掌心朝向镜头，张掌停在蓝框里。", "绿点向左越过黄线，停一下就翻页。", "#72e2bf"),
    ("02", "识别手势", "YOLO26m 检测张掌、握拳和 V 手势。", "演示模式只跟踪一只张开的手掌。", "#8ec6ff"),
    ("03", "读懂轨迹", "连续记录手掌中心，计算横向位移。", "结合用时和方向，排除晃动和折返。", "#ffc584"),
    ("04", "一次只翻一页", "触发后等待手掌回中并停稳。", "握拳可以随时中断还未完成的挥手。", "#c3b3ff"),
    ("05", "回到上一页", "现在试试向右挥手。", "首尾页自动停止，按 R 返回练习首页。", "#72e2bf"),
]
STATUS = {"paused":"已暂停", "waiting":"请张掌回中", "holding":"定位中",
          "ready":"可以挥手", "moving":"识别轨迹", "cooldown":"等待回中", "frozen":"握拳定格"}
ERRORS = {"count":"请先在 PowerPoint 中启动且只保留一个放映",
          "dependency":"PowerPoint 接口缺少 pywin32，仍可用内置练习",
          "focus":"焦点已变化或指令已过期，已停止连接",
          "closed":"放映已变化或不可用，请按 C 重连",
          "timeout":"连接超时，请检查 PowerPoint 是否正在等待操作"}


class Presenter:
    def __init__(self):
        self.swipe = Swipe()
        self.bridge = None
        self.reset()

    def reset(self):
        self.swipe.pause()
        self.index, self.total = 1, len(CARDS)
        self.note = ""
        self.turns = 0
        self.last_direction = 0

    def disconnect(self, note=""):
        if self.bridge:
            self.bridge.close()
            self.bridge = None
        self.reset()
        self.note = note

    def connect(self, parent):
        if self.bridge:
            self.disconnect("已断开，回到内置练习")
            return
        self.reset()
        try:
            self.bridge = Bridge(parent)
            self.note = "正在连接 PowerPoint…"
        except OSError:
            self.note = ERRORS["dependency"]

    @property
    def connected(self):
        return self.bridge is not None and self.bridge.hwnd is not None

    def accepts(self, hwnd):
        return bool(hwnd and self.connected and self.bridge.hwnd == hwnd)

    def pause(self):
        self.swipe.pause()
        if self.connected and self.bridge.pending:
            self.disconnect("已暂停，按 C 重新连接")

    def poll(self):
        if not self.bridge:
            return
        msg = self.bridge.poll()
        if not msg:
            return
        if "error" in msg:
            self.disconnect(ERRORS.get(msg["error"], ERRORS["closed"]))
            return
        self.index, self.total = msg["index"], msg["count"]
        if "hwnd" in msg:
            self.note = ("已连接，按空格启用，可切换到全屏放映" if msg["hwnd"]
                         else "已连接，保持实验台在前台，按空格启用")
        else:
            self.result(msg["moved"])

    def result(self, moved):
        if moved:
            self.turns += 1
            self.note = "←  下一页" if self.last_direction == 1 else "上一页  →"
        else:
            self.note = "已到末页  ·  向右返回" if self.last_direction == 1 else "已到首页  ·  向左翻页"

    def tick(self, t, hands):
        if self.bridge and self.bridge.pending:
            return
        step = self.swipe.tick(t, hands)
        if not step:
            return
        self.last_direction = step
        if self.bridge:
            try:
                if not self.bridge.send(step):
                    self.disconnect(ERRORS["closed"])
            except OSError:
                self.disconnect(ERRORS["closed"])
        else:
            moved = 1 <= self.index + step <= self.total
            if moved:
                self.index += step
            self.result(moved)

    def overlay(self, image):
        image = image.copy()
        pen = ImageDraw.Draw(image)
        w,h = image.size
        s = self.swipe
        if s.state not in ("ready","moving","cooldown"):
            left,right = s.home()
            pen.rectangle((w*left,h*.18,w*right,h*.82),outline="#85b9ef",width=2)
        if s.state in ("ready","moving"):
            x0,y0 = int(s.anchor[0]*w),int(s.anchor[1]*h)
            for direction, available in ((-1,self.index<self.total),(1,self.index>1)):
                if not available:
                    continue
                x = round((s.anchor[0]+direction*s.TARGET)*w)
                color = "#ffda58"
                for ink,width in (("#182437",6),(color,3)):
                    pen.line((x,y0-35,x,y0+35),fill=ink,width=width)
                    tip=x-direction*5
                    pen.line((x0+direction*9,y0,tip,y0),fill=ink,width=width)
                    pen.line([(tip-direction*8,y0-7),(tip,y0),(tip-direction*8,y0+7)],
                             fill=ink,width=width)
        points = [(int(x*w),int(y*h)) for x,y in s.trail]
        if s.state=="ready" and s.point:
            points=[(int(s.point[0]*w),int(s.point[1]*h))]
        if points:
            color = "#ffbd77" if s.state=="holding" or s.missing else MINT
            if len(points)>1:
                pen.line(points,fill=color,width=3)
            x,y = points[-1]
            pen.ellipse((x-6,y-6,x+6,y+6),fill=color,outline="#0c1728",width=2)
        return image

    def draw(self, pad, w, h):
        s = self.swipe
        def label(x,y,text,size,color=WHITE,bold=False,anchor="w"):
            pad.create_text(x,y,text=text,fill=color,anchor=anchor,
                            font=(FONT,size,"bold" if bold else "normal"))
        if self.bridge:
            accent = MINT
            mode = "PowerPoint 放映"
            title = f"第 {self.index} 页" if self.connected else "正在连接"
            a = "仅控制已连接的放映，按 C 断开。"
            b = "绿点越过黄线稍停，向左下一页，向右上一页。"
        else:
            _,title,a,b,accent = CARDS[self.index-1]
            mode = "内置练习"
        label(22,27,mode,11,accent,True)
        label(w-22,27,f"{self.index:02d}   /   {self.total:02d}",12,WHITE,True,"e")
        pad.create_rectangle(18,54,w-18,h-117,fill="#102137",outline="")
        pad.create_rectangle(18,54,23,h-117,fill=accent,outline="")
        pad.create_line(44,h-143,w-44,h-143,fill="#314761",width=3)
        pad.create_line(44,h-143,44+(w-88)*self.index/self.total,h-143,fill=accent,width=3)
        mid = (h-63)//2
        label(46,mid-54,title,23,WHITE,True)
        label(46,mid+1,a,12)
        label(46,mid+36,b,11,MUTED)
        if s.state in ("moving","holding"):
            pad.create_rectangle(18,h-115,18+(w-36)*s.progress,h-111,fill=MINT,outline="")
        label(22,h-81,self.note or "←  下一页      ·      上一页  →",10,accent,True)
        label(w-20,h-81,f"翻页 {self.turns}",10,MUTED,False,"e")
        hint = {"paused":"按空格开始，或按 C 连接已有放映", "frozen":"已定格，张掌回中停稳后恢复",
                "cooldown":"请张掌回到中央，再次停稳"}.get(s.state,"在蓝框中央张掌，停稳 0.3 秒")
        if s.state in ("ready","moving"):
            hint="绿点越过黄线稍停，向左下一页，向右上一页"
            if self.index==1:
                hint="已到首页，向左移过黄线稍停  ←"
            elif self.index==self.total:
                hint="已到末页，向右移过黄线稍停  →"
            if self.total==1:
                hint="只有一页，无法翻页"
            elif s.missing:
                hint="手掌暂时丢失，请把掌心朝向镜头"
            elif s.settle and (self.index<self.total if s.point[0]<s.anchor[0] else self.index>1):
                hint="已越线，稍停一下"
        if self.connected and s.state=="paused":
            hint = "按空格启用放映控制，按 C 断开"
        label(w//2,h-32,hint,11,WHITE,False,"center")
