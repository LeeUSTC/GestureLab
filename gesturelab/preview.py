"""Local preview and throughput test. No desktop input injection or video storage."""
import argparse,os,time,threading
from pathlib import Path
os.environ.setdefault('YOLO_OFFLINE','true')
os.environ.setdefault('YOLO_CONFIG_DIR',str(Path.cwd()/'.local'))
import cv2
import numpy as np
from ultralytics import YOLO
from gesturelab.control import Control,Hand

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--weights',type=Path,required=True)
    p.add_argument('--bench',type=int,default=0,help='headless benchmark duration in seconds')
    p.add_argument('--camera',type=int,default=0)
    args=p.parse_args()
    if not args.weights.is_file(): raise FileNotFoundError(args.weights)
    net=YOLO(str(args.weights))
    if not set(('palm','fist','peace')).issubset(net.names.values()): raise ValueError(net.names)
    def infer(image):
        return net.predict(image,imgsz=640,device=0,quantize=16,conf=.45,verbose=False)[0]
    for _ in range(5): infer(np.zeros((720,1280,3),np.uint8))
    c=cv2.VideoCapture(args.camera,cv2.CAP_DSHOW)
    if not c.isOpened(): raise RuntimeError('Cannot open camera')
    c.set(6,cv2.VideoWriter_fourcc(*'MJPG'))
    c.set(3,1280); c.set(4,720); c.set(5,30)
    closed=threading.Event()
    latest=[None]
    def capture():
        number=0
        while not closed.is_set():
            ok,frame=c.read()
            if not ok: break
            number+=1
            latest[0]=(number,time.perf_counter(),frame)
    thread=threading.Thread(target=capture,daemon=True)
    thread.start()
    ctl=Control()
    clicks=wheel=last=0
    started=None
    deadline=time.perf_counter()+6
    samples=[]
    try:
        while True:
            if time.perf_counter()>deadline: raise RuntimeError('Camera timeout')
            item=latest[0]
            if item is None or item[0]==last:
                time.sleep(.001)
                continue
            last,ts,frame=item
            if started is None: started=ts
            deadline=ts+3
            frame=cv2.flip(frame,1)
            h,w=frame.shape[:2]
            result=infer(frame)
            hands=[]
            for x1,y1,x2,y2,score,idx in result.boxes.data.cpu().tolist():
                name=net.names[int(idx)]
                hands.append(Hand(name,(x1+x2)/(2*w),(y1+y2)/(2*h),score,(x2-x1)/w,(y2-y1)/h))
                cv2.rectangle(frame,(int(x1),int(y1)),(int(x2),int(y2)),(90,240,100),2)
                cv2.putText(frame,f'{name} {score:.2f}',(int(x1),int(y1)-5),0,.65,(90,240,100),2)
            for event in ctl.tick(ts,hands,time.perf_counter()-ts<.15):
                if event[0]=='click': clicks+=1
                if event[0]=='wheel': wheel+=event[1]
            if ctl.xy:
                cv2.circle(frame,(int(ctl.xy[0]*(w-1)),int(ctl.xy[1]*(h-1))),10,(0,160,255),-1)
            elapsed=max(.001,time.perf_counter()-started)
            cv2.rectangle(frame,(0,0),(w,48),(42,32,24),-1)
            cv2.putText(frame,f'PREVIEW  Space: toggle   Esc: quit    {ctl.state}   Clicks {clicks}   Scroll {wheel}   FPS {len(samples)/elapsed:.1f}',(12,33),0,.7,(255,245,205),2)
            if not args.bench:
                cv2.imshow('GestureLab',frame)
                key=cv2.waitKey(1)&255
                if key==27 or cv2.getWindowProperty('GestureLab',cv2.WND_PROP_VISIBLE)<1: break
                if key==32:
                    if ctl.state=='paused': ctl.arm()
                    else: ctl.stop()
            now=time.perf_counter()
            samples.append((now-ts)*1000)
            if args.bench and now-started>=args.bench: break
    finally:
        closed.set()
        thread.join(timeout=2)
        c.release()
        if not args.bench: cv2.destroyAllWindows()
    if samples:
        print('Processed',len(samples),'Captured',last,'FPS',round(len(samples)/(now-started),2),
              'read-to-overlay ms P50/P95',np.percentile(samples,[50,95]).round(2))
if __name__=='__main__': main()
