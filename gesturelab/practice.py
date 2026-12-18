"""GestureLab: bounded mouse practice, photos and opt-in slide-show control."""
import argparse, ctypes as ct, json, os, sys, threading, time
from ctypes import wintypes as wt
from pathlib import Path
from collections import deque
import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image, ImageDraw, ImageTk
from gesturelab.control import Control,Hand
from gesturelab import calibration as cal
from gesturelab.photo_view import PhotoView
from gesturelab.zoom import Zoom
from gesturelab.presenter import Presenter, STATUS as SLIDE_STATUS

HERE=Path(__file__).resolve().parents[1]
os.environ.setdefault('YOLO_OFFLINE','true')
os.environ.setdefault('YOLO_AUTOINSTALL','false')
os.environ.setdefault('YOLO_CONFIG_DIR',str(HERE/'.local'))
os.environ.setdefault('MPLCONFIGDIR',str(HERE/'.local'/'mpl'))
clock=time.perf_counter
user=ct.WinDLL('user32',use_last_error=True)
user.GetForegroundWindow.restype=wt.HWND
user.WindowFromPoint.argtypes=[wt.POINT]
user.WindowFromPoint.restype=wt.HWND
user.GetAncestor.argtypes=[wt.HWND,wt.UINT]
user.GetAncestor.restype=wt.HWND
user.GetAsyncKeyState.restype=ct.c_short

class Mouse(ct.Structure):
    _fields_=[('dx',wt.LONG),('dy',wt.LONG),('data',wt.DWORD),('flags',wt.DWORD),
              ('time',wt.DWORD),('extra',ct.c_size_t)]
class Input(ct.Structure):
    _fields_=[('kind',wt.DWORD),('mouse',Mouse)]

def foreground(widget):
    return user.GetForegroundWindow()==user.GetAncestor(widget.winfo_id(),2)

def dispatch(widget,action,x,y):
    """Only emit on the practice canvas; no clicks in another top-level window."""
    px,py=widget.winfo_rootx()+x,widget.winfo_rooty()+y
    def safe():
        return (foreground(widget) and user.WindowFromPoint(wt.POINT(px,py))==widget.winfo_id()
                and not any(user.GetAsyncKeyState(k)&0x8000 for k in (1,2,16,17,18,27,91,92)))
    if not safe() or not user.SetCursorPos(px,py): return False
    if action[0]=='move': return True
    if action[0]=='click':
        messages=(Input(0,Mouse(flags=2)),Input(0,Mouse(flags=4)))
    else:
        messages=(Input(0,Mouse(flags=0x0800,data=120*action[1])),)
    pt=wt.POINT()
    if not safe() or not user.GetCursorPos(ct.byref(pt)) or (pt.x,pt.y)!=(px,py): return False
    packet=(Input*len(messages))(*messages)
    n=user.SendInput(len(messages),packet,ct.sizeof(Input))
    if n==1 and len(messages)==2:
        user.SendInput(1,ct.byref(packet[1]),ct.sizeof(Input))
    return n==len(messages)

def camera(app):
    import cv2
    import numpy as np
    from ultralytics import YOLO
    cv2.setNumThreads(1)
    net=YOLO(str(app.args.weights))
    if net.names!={0:'palm',1:'peace',2:'fist'}: raise ValueError('请选择本项目训练的三类权重')
    def predict(frame):
        return net.predict(frame,device=0,conf=.45,quantize=16,imgsz=640,verbose=False)[0]
    for _ in range(4): predict(np.zeros((720,1280,3),np.uint8))
    if app.closed.is_set(): return
    cam=cv2.VideoCapture(app.args.camera,cv2.CAP_DSHOW)
    if not cam.isOpened(): raise RuntimeError('摄像头不可用，请关闭占用相机的程序后重试')
    cam.set(6,cv2.VideoWriter_fourcc(*'MJPG'))
    cam.set(3,1280); cam.set(4,720); cam.set(5,30)
    latest=[None]
    def capture():
        try:
            while not app.closed.is_set():
                ok,frame=cam.read()
                if not ok:
                    app.error='摄像头断流，已暂停'
                    return
                latest[0]=(clock(),frame)
        finally: cam.release()
    t=threading.Thread(target=capture,daemon=True)
    t.start()
    last=0
    try:
        while not app.closed.is_set() and not app.error:
            pair=latest[0]
            if pair is None or pair[0]==last:
                time.sleep(.002)
                continue
            last,raw=pair
            frame=cv2.flip(raw,1)
            h,w=frame.shape[:2]
            pred=predict(frame)
            hands=[]
            for l,u,r,d,conf,k in pred.boxes.data.cpu().tolist():
                name=net.names[int(k)]
                hands.append(Hand(name,(l+r)/(2*w),(u+d)/(2*h),conf,(r-l)/w,(d-u)/h))
                color=(111,231,142) if conf>=.65 else (70,177,254)
                cv2.rectangle(frame,(int(l),int(u)),(int(r),int(d)),color,3)
                cv2.putText(frame,f'{name} {conf:.2f}',(int(l),max(30,int(u)-8)),0,1,color,2)
            if not app.picture and not app.presenting:
                guide=app.guide
                l,top,r,b,cx,cy=(guide.result if guide else None) or app.ctl.region
                cv2.rectangle(frame,(int(l*w),int(top*h)),(int(r*w),int(b*h)),(197,194,119),2)
                cv2.drawMarker(frame,(int(cx*w),int(cy*h)),(197,194,119),cv2.MARKER_CROSS,30,3)
            img=cv2.resize(frame,(416,234))
            app.latest=(last,hands,Image.fromarray(cv2.cvtColor(img,cv2.COLOR_BGR2RGB)),w/h)
    finally:
        app.closed.set()
        t.join(1)

def worker(app):
    try: camera(app)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        app.error=str(exc)[:140]

BG='#0c1728'; PANEL='#17283d'; WHITE='#f3f7fc'; GREY='#a8bdd0'; GREEN='#72e2bf'
FONT='Microsoft YaHei UI'
MODES={'paused':'已暂停','neutral':'请移开双手','armed':'请伸出手掌','confirm':'确认中','move':'指针移动','grace':'可握拳单击',
       'aim':'落点已锁定','locked':'已单击','unarmed_fist':'未单击','scroll':'滚动模式',
       'edge_hold':'已停滚 · 等待 V 手势','hold':'未识别到手'}
MOUSE_TIPS=[('01    张掌移动','用青框内的手掌中心定位，停稳后光标变绿。'),
            ('02    握拳单击','对准目标后握拳，松开再点。长握只触发一次。'),
            ('03    V 手势滚动','在画面中间比 V，移到快档即可，不用伸到边缘。')]
PHOTO_TIPS=[('01    双掌定位','掌心朝向镜头，左右分开，稳住 0.4 秒。'),
            ('02    开合缩放','两手向外分开放大，向内合拢缩小。'),
            ('03    同向平移','双手一起移动。单手握拳或放下定格。')]
PHOTO_STATES={'paused':'已暂停','waiting':'等待双掌','holding':'双掌定位中','tracking':'正在跟踪',
              'gap':'短暂丢失 · 已定格'}

SLIDE_TIPS=[('01    张掌准备','一只手掌放在蓝框中央，停到圆点变绿。'),
            ('02    绿点越过黄线','整只手左右平移。向左下一页，向右上一页。'),
            ('03    握拳定格','张掌回中恢复。按 C 连接正在放映的 PPT。')]

class App:
    picture=False
    presenting=False
    def __init__(self,root,args):
        self.root=root; self.args=args
        self.closed=threading.Event()
        self.profile=cal.profile(getattr(args,'camera',0))
        self.guide=None
        self.ctl=Control(cal.load(self.profile));self.latest=None;self.error=''
        self.zoom=Zoom()
        self.slides=Presenter()
        self.viewer=None
        self.trace=None
        self.slide_trace=getattr(args,'slides',False)
        if getattr(args,'trace',False):
            folder=HERE/'traces'
            folder.mkdir(exist_ok=True)
            prefix='slides' if self.slide_trace else 'zoom'
            path=folder/f'{prefix}-{time.time_ns()}.jsonl'
            self.trace=path.open('x',encoding='utf-8')
            print('Gesture trace:',path,flush=True)
        self.bench=args.bench
        self.hotkey=None
        self.system=False;self.last=0.;self.first=0.;self.n=0;self.times=deque(maxlen=45)
        self.delays=[];self.cool=0.; self.started=clock()
        self.points=[(.5,.5),(.22,.32),(.78,.68),(.78,.32),(.22,.68)]
        self.hits=0;self.clicks=0;self.scroll=0;self.x=.5;self.y=.5
        root.title('GestureLab   /   手势交互实验台')
        root.configure(bg=BG)
        root.geometry('1080x610')
        root.minsize(940,560)
        def label(parent,txt,size,color=WHITE,bold=False):
            return tk.Label(parent,text=txt,bg=BG,fg=color,anchor='w',font=(FONT,size,'bold' if bold else 'normal'))
        bar=tk.Frame(root,bg=BG)
        bar.pack(fill='x',padx=22,pady=(15,12))
        label(bar,'GestureLab   /   手势交互实验台',16,WHITE,True).pack(side='left')
        self.switch=label(bar,'',10,GREEN,True)
        self.switch.configure(bg=PANEL,padx=12,pady=5,cursor='hand2')
        self.switch.pack(side='left',padx=22)
        self.switch.bind('<Button-1>',lambda e:self.change_mode())
        self.slide_button=label(bar,'P   演示',10,GREEN,True)
        self.slide_button.configure(bg=PANEL,padx=10,pady=5,cursor='hand2')
        self.slide_button.pack(side='left',padx=(0,12))
        self.slide_button.bind('<Button-1>',lambda e:self.slide_mode())
        self.open_button=label(bar,'O   打开图片',10,GREEN,True)
        self.open_button.configure(bg=PANEL,padx=12,pady=5,cursor='hand2')
        self.open_button.bind('<Button-1>',lambda e:self.open_photo())
        self.status=label(bar,'正在加载 YOLO26m…',12,GREEN,True)
        self.status.pack(side='right')
        self.footer=label(root,'',10,GREY)
        self.footer.pack(side='bottom',fill='x',padx=22,pady=13)
        side=tk.Frame(root,bg=BG,width=416)
        side.pack(side='left',fill='y',padx=(22,16))
        self.view=tk.Label(side,bg=PANEL,bd=0)
        self.view.pack()
        self.info=label(side,'相机准备中…',11,GREEN)
        self.info.pack(anchor='w',pady=9)
        self.tips=[]
        for _ in range(3):
            title=label(side,'',11,WHITE,True)
            title.pack(anchor='w',pady=(5,1))
            desc=label(side,'',10,GREY)
            desc.pack(anchor='w')
            self.tips.append((title,desc))
        self.pad=tk.Canvas(root,bg=PANEL,highlightthickness=0,width=600,height=480)
        self.pad.pack(fill='both',expand=True,padx=(0,22))
        self.pad.bind('<Configure>',lambda e:self.draw())
        self.pad.bind('<Button-1>',lambda e:self.tap(e.x,e.y))
        self.pad.bind('<MouseWheel>',lambda e:self.roll(1 if e.delta>0 else -1))
        root.bind('<Escape>',lambda e:self.close())
        root.bind('<space>',lambda e:self.toggle(False))
        root.bind('<F8>',lambda e:self.toggle(True))
        root.bind('<KeyRelease-F8>',lambda e:self.release('F8'))
        root.bind('<KeyRelease-space>',lambda e:self.release('space'))
        root.bind('<Key-r>',lambda e:self.reset())
        root.bind('<Key-k>',self.calibrate)
        root.bind('<KeyRelease-k>',lambda e:self.release('k'))
        root.bind('<Return>',self.accept)
        root.bind('<Key-d>',self.defaults)
        root.bind('<Key-m>',self.switch_key)
        root.bind('<KeyRelease-m>',lambda e:self.release('m'))
        root.bind('<Key-o>',lambda e:self.open_photo())
        root.bind('<Key-p>',self.slide_mode)
        root.bind('<KeyRelease-p>',lambda e:self.release('p'))
        root.bind('<Key-c>',self.connect_show)
        root.bind('<KeyRelease-c>',lambda e:self.release('c'))
        root.bind('<FocusOut>',lambda e:self.lose_focus())
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.set_mode(args.photo,getattr(args,'slides',False))
        root.after(8,self.update)
    def change_mode(self):
        self.set_mode(not self.picture)
    def slide_mode(self,event=None):
        if event is not None:
            if self.hotkey is not None:return
            self.hotkey='p'
        self.set_mode(False,not self.presenting)
    def connect_show(self,event=None):
        if not self.presenting or self.hotkey or self.bench or not foreground(self.pad):return
        self.hotkey='c'
        self.slides.connect(user.GetAncestor(self.pad.winfo_id(),2))
        self.draw()
    def switch_key(self,event):
        if self.hotkey is None:
            self.hotkey='m'
            self.change_mode()
    def set_mode(self,picture,presenting=False):
        self.guide=None
        self.pause()
        self.slides.disconnect()
        self.presenting=presenting
        self.picture=picture
        self.slide_button.configure(text='P   鼠标练习' if presenting else 'P   演示')
        if presenting:
            self.open_button.pack_forget()
            self.switch.configure(text='M   双手看图')
            note='记录坐标和页码，不保存画面' if self.trace and self.slide_trace else '握拳定格'
            self.footer.configure(text='空格  启用 / 暂停       C  连接 / 断开放映       R  重置练习       Esc  退出       ·       '+note)
        elif picture:
            if self.viewer is None:self.viewer=PhotoView()
            self.open_button.pack(side='left')
            self.switch.configure(text='M   切到鼠标练习')
            note='正在记录手势坐标，不保存图像' if self.trace and not self.slide_trace else '仅操作本页图片'
            self.footer.configure(text='空格  启用 / 暂停       O  打开图片       R  还原       Esc  退出       ·       '+note)
        else:
            self.open_button.pack_forget()
            self.switch.configure(text='M   切到双手看图')
            self.footer.configure(text='空格  模拟 / 暂停      F8  窗内鼠标      K  校准 / 取消      Enter  保存      D  默认范围      R  清零      Esc  退出')
        tips=SLIDE_TIPS if presenting else PHOTO_TIPS if picture else MOUSE_TIPS
        for (title,desc),(a,b) in zip(self.tips,tips):
            title.configure(text=a)
            desc.configure(text=b)
        self.draw()
    def calibrate(self,event=None):
        if self.picture or self.presenting or self.bench or self.hotkey:return
        self.hotkey='k'
        self.pause()
        self.guide=None if self.guide else cal.Guide()
        self.draw()
    def accept(self,event=None):
        if self.guide and self.guide.result:self.store_region(self.guide.result)
    def defaults(self,event=None):
        if not self.picture and not self.presenting and not self.bench:
            self.store_region(cal.DEFAULT)
    def store_region(self,region):
        self.pause()
        try:cal.save(self.profile,region)
        except OSError:
            messagebox.showerror('保存失败','无法写入个人设置，原设置仍有效。')
            return
        self.ctl.region=region
        self.guide=None
        self.draw()
    def open_photo(self):
        if not self.picture or self.bench:return
        self.pause()
        path=filedialog.askopenfilename(parent=self.root,title='选择图片',
            filetypes=[('图片','*.jpg *.jpeg *.png *.webp *.bmp')])
        if path:
            try:
                self.viewer.open(path)
                self.reset()
            except (OSError, ValueError, Image.DecompressionBombError):
                messagebox.showerror('图片打开失败','请换一张较小的有效图片。',parent=self.root)
    def pause(self):
        self.ctl.stop();self.system=False
        if self.picture:self.zoom.pause()
        if self.presenting:self.slides.pause()
    def release(self,key):
        if self.hotkey==key:self.hotkey=None
    def lose_focus(self):
        self.hotkey=None
        self.guide=None
        if self.presenting and self.slides.accepts(user.GetForegroundWindow()):
            if self.slides.swipe.state!='paused':self.slides.swipe.arm()
            return
        self.pause()
    def toggle(self,system):
        if self.guide or self.hotkey is not None:return
        self.hotkey='F8' if system else 'space'
        if (self.picture or self.presenting) and system:return
        controller=self.slides.swipe if self.presenting else self.zoom if self.picture else self.ctl
        if controller.state!='paused':
            self.pause()
            return
        if self.presenting and self.slides.bridge and not self.slides.connected:return
        if self.bench or self.error or not self.last or clock()-self.last>.15 or clock()<self.cool: return
        self.cool=clock()+.45
        if foreground(self.pad):
            if self.presenting:
                self.slides.swipe.arm()
                return
            if self.picture:
                self.zoom.wait()
                return
            self.system=system
            self.ctl.arm()
    def reset(self):
        if self.guide:return
        if self.presenting:
            if not self.slides.bridge:self.slides.reset()
            self.draw()
            return
        if self.picture:
            self.zoom.reset()
            self.draw()
            return
        self.pause();self.hits=self.clicks=self.scroll=0;self.draw()
    def close(self):
        self.pause();self.closed.set()
        self.slides.disconnect()
        if self.trace:self.trace.close()
        self.root.destroy()
    def location(self,xy=None):
        w,h=self.pad.winfo_width(),self.pad.winfo_height()
        x,y=xy if xy is not None else (self.x,self.y)
        return round(14+x*(w-28)),round(62+y*(h-122))
    def target(self):
        w,h=self.pad.winfo_width(),self.pad.winfo_height()
        x,y=self.points[self.hits%len(self.points)]
        return round(w*x),round(h*y)
    def tap(self,x,y):
        if self.guide or self.picture or self.presenting:return
        self.clicks+=1
        tx,ty=self.target()
        if (tx-x)**2+(ty-y)**2<=38**2: self.hits+=1
        self.draw()
    def roll(self,d):
        if self.guide or self.picture or self.presenting:return
        self.scroll=max(-100,min(100,self.scroll+d))
        self.draw()
    def draw(self):
        p=self.pad; w,h=p.winfo_width(),p.winfo_height()
        p.delete('all')
        if self.guide:
            g=self.guide
            p.create_text(w/2,36,text=g.title,fill=GREEN,font=(FONT,18,'bold'))
            for i,(x,y) in enumerate(((.5,.5),(.19,.5),(.81,.5),(.5,.26),(.5,.74))):
                x*=w;y*=h
                color=GREEN if i<len(g.points) else '#ffb668' if i==len(g.points) else GREY
                p.create_oval(x-21,y-21,x+21,y+21,outline=color,width=2)
                p.create_text(x,y,text=str(i+1),fill=color,font=(FONT,13))
            p.create_text(w/2,h-50,text=g.hint,fill=WHITE,font=(FONT,12))
            p.create_rectangle(32,h-24,32+(w-64)*g.progress,h-20,fill=GREEN,outline='')
            return
        if self.presenting:
            if w>100 and h>200:self.slides.draw(p,w,h)
            return
        if self.picture:
            self.draw_photo(w,h)
            return
        for line in range(-6,7):
            y=h//2+line*67+(self.scroll*19)%67
            if 58<y<h-49:
                p.create_line(22,y,w-22,y,fill='#2b4057',dash=(4,6))
                p.create_text(32,y-12,text=str(line-(self.scroll*19)//67),fill='#8196ab',font=('Consolas',10))
        p.create_text(20,26,anchor='w',text=f'目标命中  {self.hits}      单击  {self.clicks}',fill=WHITE,font=(FONT,12,'bold'))
        p.create_text(w-20,26,anchor='e',text=f'滚动  {self.scroll:+d}',fill=GREEN,font=(FONT,12,'bold'))
        x,y=self.target()
        p.create_oval(x-38,y-38,x+38,y+38,fill='#29485f',outline=GREEN,width=2)
        p.create_text(x,y,text=str(self.hits+1).zfill(2),fill=WHITE,font=('Consolas',19,'bold'))
        if self.ctl.state not in ('neutral','paused'):
            x,y=self.location()
            if self.ctl.state=='grace':
                ax,ay=self.location(self.ctl.aim[1:3])
                p.create_oval(ax-13,ay-13,ax+13,ay+13,outline=GREEN,width=2)
            p.create_oval(x-9,y-9,x+9,y+9,outline=WHITE,width=2,fill=GREEN if self.ctl.ready or self.ctl.state=='grace' else '#ffaf65')
        msg={'paused':'按空格开始模拟，或按 F8 启用窗内鼠标','neutral':'先将手移出画面约半秒','armed':'请在画面中央张开手掌',
             'grace':'现在握拳可点击绿圈位置','aim':'保持握拳确认单击','locked':'已单击，张掌恢复移动',
             'unarmed_fist':'未单击，请张掌停到光标变绿再握拳',
             'edge_hold':'已停止滚动，请将手掌移回画面',
             'scroll':'回到起始高度停滚'}.get(self.ctl.state,'停稳后握拳，点击圆形目标')
        if self.ctl.state=='scroll':
            direction={1:'向上',-1:'向下',0:'回中停滚'}[self.ctl.direction]
            speed=('快档' if self.ctl.fast else '慢档') if self.ctl.direction else ''
            msg=direction+speed+'   ·   '+('靠近画面边缘，请向中间收回' if self.ctl.edge else '回到起始高度停滚')
        p.create_text(w//2,h-24,text=msg,fill=GREY,font=(FONT,11))
    def draw_photo(self,w,h):
        if w<2 or h<110:return
        z=self.zoom
        p=self.pad
        view=z.view
        p.create_image(0,48,anchor='nw',image=self.viewer.render(view,w,h-100))
        name=self.viewer.name
        if len(name)>18:name=name[:14]+'…'+name[-4:]
        p.create_text(18,24,anchor='w',text=name,fill=WHITE,font=(FONT,11,'bold'))
        p.create_text(w-18,24,anchor='e',text=f'{view.scale:.0%}',fill=GREEN,font=('Consolas',17,'bold'))
        message={'paused':'按空格启用双手控制','waiting':'画面已固定，举起双掌继续',
                 'gap':'画面已固定，等待双掌恢复',
                 'holding':'请保持双掌不动','tracking':'分合缩放  ·  同向平移  ·  放下一只手定格'}[z.state]
        if z.state=='tracking' and z.panning:
            message='同向平移  ·  倍率保持  ·  双掌分合恢复缩放'
        if z.release_from:
            message='画面已固定'
        if z.state=='holding':
            p.create_rectangle(0,h-52,w*z.progress,h-48,fill=GREEN,outline='')
        p.create_text(w//2,h-25,text=message,fill=GREY,font=(FONT,11))
    def log_frame(self,hands,aspect,**details):
        sample=dict(t=round(self.last-self.started,6),aspect=aspect,hands=[vars(h) for h in hands],**details)
        try:
            self.trace.write(json.dumps(sample)+'\n')
        except OSError:
            self.trace=None
            self.footer.configure(text='坐标记录中断，请检查可用磁盘空间。按 Esc 退出。')
    def photo_frame(self,hands,img,aspect):
        if clock()-self.last>=.15:self.pause()
        self.zoom.tick(self.last,hands,aspect)
        z=self.zoom
        if self.trace and not self.slide_trace:
            self.log_frame(hands,aspect,state=z.state,pan=z.panning,
                           release=bool(z.release_from),view=vars(z.view))
        pair=z.previous
        if pair and z.state in ('tracking','holding'):
            img=img.copy()
            pen=ImageDraw.Draw(img)
            points=[(round(x*img.width),round(y*img.height)) for x,y in pair[:2]]
            color=GREEN if z.state=='tracking' and not z.release_from else '#ffaf65'
            pen.line(points,fill=color,width=3)
            for x,y in points:
                pen.ellipse((x-5,y-5,x+5,y+5),fill=color,outline=BG,width=2)
        status=PHOTO_STATES[z.state]
        if z.state=='tracking' and z.panning:status='平移中 · 倍率保持'
        if z.release_from:status='收手定格'
        self.status.configure(text='双手看图    /    '+status)
        return img
    def mouse_frame(self,hands):
        events=self.ctl.tick(self.last,hands,clock()-self.last<.15)
        if self.ctl.state=='paused':self.system=False
        for action in events:
            if action[0] in ('move','click'):self.x,self.y=action[1:]
            x,y=self.location()
            if self.system:
                if not dispatch(self.pad,action,x,y):
                    self.pause()
                    break
            elif action[0]=='click':self.tap(x,y)
            elif action[0]=='wheel':self.roll(action[1])
        mode='窗内鼠标' if self.system else '模拟'
        tag='个人范围' if self.ctl.region!=cal.DEFAULT else '默认范围'
        self.status.configure(text=f'{tag}  /  {mode}  /  {MODES[self.ctl.state]}')
    def update(self):
        now=clock()
        if self.presenting:self.slides.poll()
        on_show=self.presenting and self.slides.accepts(user.GetForegroundWindow())
        if on_show and user.GetAsyncKeyState(27)&0x8000:
            self.slides.disconnect("放映已断开")
        if not self.bench and (self.ctl.state!='paused' or foreground(self.pad)) and user.GetAsyncKeyState(27)&0x8000:
            self.close();return
        if not self.bench and not foreground(self.pad) and not on_show:self.pause()
        item=self.latest
        if self.error or (item and now-item[0]>.15):
            if self.guide:self.guide.clear('等待新画面')
            # A late frame must never trigger a turn. For a brief stall require
            # a new hold instead of requiring the operator to find the keyboard.
            if (self.presenting and not self.error and now-item[0]<.50 and
                    self.slides.swipe.state!='paused'):
                self.slides.swipe.reset()
                self.status.configure(text='轨迹已清除 · 等待新画面')
            else:
                self.pause()
                self.status.configure(text='已暂停 · 相机不可用或延迟过高')
            self.info.configure(text=self.error[:30] or '等待新画面')
            self.draw()
        elif item and item[0]!=self.last:
            self.last,hands,img,aspect=item
            if not self.first:self.first=now
            if self.bench:self.pause()
            if self.presenting:
                if clock()-self.last<.15:
                    self.slides.tick(self.last,hands)
                elif self.slides.swipe.state!='paused':
                    self.slides.swipe.reset()
                if self.trace and self.slide_trace:
                    self.log_frame(hands,aspect,state=self.slides.swipe.state,slide=self.slides.index,
                                   turns=self.slides.turns,connected=self.slides.connected)
                img=self.slides.overlay(img)
                status='暂时丢手' if self.slides.swipe.missing else SLIDE_STATUS[self.slides.swipe.state]
                self.status.configure(text='演示    /    '+status)
            elif self.picture:
                img=self.photo_frame(hands,img,aspect)
            self.photo=ImageTk.PhotoImage(img)
            self.view.configure(image=self.photo)
            if self.guide:
                if foreground(self.pad) and clock()-self.last<.15:self.guide.tick(self.last,hands)
                self.status.configure(text='校准中 · 已暂停操作')
            elif not self.picture and not self.presenting:self.mouse_frame(hands)
            self.times.append(now)
            fps=(len(self.times)-1)/max(.001,now-self.times[0])
            self.info.configure(text=f'{fps:4.1f} FPS     ·     '+('   '.join(f'{h.name} {h.confidence:.0%}' for h in hands[:2]) or '无目标'))
            self.draw()
            self.n+=1
            if self.bench: self.delays.append((clock()-self.last)*1000)
        if self.bench:
            if self.error or now-self.started>self.bench+55:
                self.error=self.error or 'benchmark timeout'
                self.close();return
            if self.first and now-self.first>=self.bench:
                import numpy as np
                print('Frames',self.n,'FPS',round((self.n-1)/(now-self.first),2),
                      'Frame read to UI update ms P50/P95',np.percentile(self.delays,[50,95]).round(2),flush=True)
                self.close();return
        self.root.after(6,self.update)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--weights',type=Path,default=HERE/'best.pt')
    p.add_argument('--camera',type=int,default=0)
    p.add_argument('--bench',type=int,default=0)
    modes=p.add_mutually_exclusive_group()
    modes.add_argument('--photo',action='store_true',help='Start in two-palm image mode')
    modes.add_argument('--slides',action='store_true',help='Start in presentation practice mode')
    p.add_argument('--trace',action='store_true',help='Log local coordinates and state for photo or --slides, without images')
    args=p.parse_args()
    user.SetProcessDPIAware()
    root=tk.Tk()
    if args.bench:root.withdraw()
    app=App(root,args)
    task=threading.Thread(target=worker,args=(app,),daemon=True)
    task.start()
    root.mainloop()
    app.closed.set()
    task.join(2)
    if app.error: sys.exit(app.error)
