"""GPU training entry point. Standard Ultralytics detection training + custom camera degradation."""
import argparse, hashlib, json, os, time
from pathlib import Path
os.environ.setdefault('YOLO_OFFLINE','true')
os.environ.setdefault('YOLO_CONFIG_DIR',str(Path.cwd()/'.local'))
import torch
import torch.nn.functional as F
from ultralytics import YOLO
from ultralytics.models.yolo.detect import DetectionTrainer

SHA='401cea9ab23ad19246ff7744859816bc599f350e93c9dd30367b6f0a0745d0b7'

class CameraTrainer(DetectionTrainer):
    def preprocess_batch(self,batch):
        batch=super().preprocess_batch(batch)
        if not self.model.training: return batch
        # Photometric perturbation on training images only. Geometry stays unchanged.
        x=batch['img']
        import random
        if random.random()<.25: x=x.pow(random.uniform(.70,1.55))
        if random.random()<.2: x=x+torch.randn_like(x)*random.uniform(.005,.032)
        if random.random()<.18:
            k=random.choice([3,5,7])
            shape=(1,k) if random.random()<.5 else (k,1)
            x=F.avg_pool2d(x,shape,1,(shape[0]//2,shape[1]//2),count_include_pad=False)
        batch['img']=x.clamp_(0,1)
        return batch

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--weights',type=Path,required=True)
    p.add_argument('--mode',choices=['pilot','full'],default='pilot')
    p.add_argument('--epochs',type=int,default=1)
    p.add_argument('--workers',type=int,default=0)
    p.add_argument('--batch',type=int,default=2)
    p.add_argument('--size',type=int,default=640)
    p.add_argument('--camera',action='store_true')
    a=p.parse_args()
    if hashlib.sha256(a.weights.read_bytes()).hexdigest()!=SHA: raise ValueError('Wrong YOLO26m digest')
    root=a.root.resolve()
    data=root/a.mode
    rows=[json.loads(s) for s in (root/(a.mode+'.jsonl')).read_text().splitlines()]
    if len(rows)!=(100 if a.mode=='pilot' else 22000): raise ValueError('manifest incomplete')
    owners={}
    for r in rows:
        assert owners.setdefault(r['user'],r['split'])==r['split']
        for folder,ext in [('images','.jpg'),('labels','.txt')]:
            if not (data/folder/r['split']/(r['id']+ext)).is_file(): raise ValueError('missing '+r['id'])
    model=YOLO(str(a.weights))
    def epoch_start(trainer):
        trainer.progress_count=0
        print(f'Epoch {trainer.epoch+1}/{trainer.epochs} started',flush=True)
    def batch_end(trainer):
        trainer.progress_count+=1
        if trainer.progress_count==1 or trainer.progress_count%100==0:
            print(time.strftime('%H:%M:%S'),f'Epoch {trainer.epoch+1}/{trainer.epochs} batch {trainer.progress_count}/{len(trainer.train_loader)}',flush=True)
    model.add_callback('on_train_epoch_start',epoch_start)
    model.add_callback('on_train_batch_end',batch_end)
    assert torch.cuda.is_available()
    print('GPU',torch.cuda.get_device_name(),torch.cuda.mem_get_info(),flush=True)
    t=time.monotonic()
    model.train(trainer=CameraTrainer if a.camera else DetectionTrainer,data=str(data/'data.yaml'),
                project=str(Path.cwd()/'runs'),name=a.mode+('_camera' if a.camera else '_base'),
                device=0,epochs=a.epochs,batch=a.batch,imgsz=a.size,workers=a.workers,
                amp=True,seed=42,deterministic=True,optimizer='AdamW',lr0=.001,weight_decay=.0005,
                mosaic=0.,close_mosaic=0,cache=False,patience=6,plots=False,verbose=False,
                warmup_epochs=0.0 if a.mode=='pilot' else 2.0)
    print('ELAPSED',round(time.monotonic()-t,2),'PEAK_MB',round(torch.cuda.max_memory_allocated()/2**20),
          'WEIGHTS',model.trainer.best,flush=True)
if __name__=='__main__': main()
