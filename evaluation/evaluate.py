"""Locked HaGRIDv2 test subset, COCO-style validation plus operating-point counts."""
import argparse, hashlib, json, os
from pathlib import Path
os.environ.setdefault('YOLO_OFFLINE','True')
import numpy as np
from ultralytics import YOLO
from ultralytics.models.yolo.detect import DetectionValidator

class TestValidator(DetectionValidator):
    def update_metrics(self,preds,batch):
        super().update_metrics(preds,batch)
        for p,g in zip(preds,self._prepare_batch(batch)):
            pred=self._prepare_pred(p)
            sel=pred['conf']>=.65
            pc=pred['cls'][sel].cpu().numpy().astype(int)
            gt=g['cls'].cpu().numpy().astype(int).ravel()
            key=Path(g['im_file']).stem
            assert key in split and key not in visited and len(gt)<=1
            visited.add(key)
            if not len(gt):
                if len(pc): neg_errors[split[key]]+=1
            else:
                truth[gt[0]]+=1
                box=pred['bboxes'][sel].cpu().numpy()
                ref=g['bboxes'].cpu().numpy()[0]
                lt=np.maximum(box[:,:2],ref[:2])
                rb=np.minimum(box[:,2:],ref[2:])
                inter=np.maximum(0,rb-lt).prod(axis=1)
                union=(box[:,2:]-box[:,:2]).prod(axis=1)+(ref[2:]-ref[:2]).prod()-inter
                hit[gt[0]]+=int(np.any((pc==gt[0]) & (inter>=.5*union)))
            predicted[:]+=np.bincount(pc,minlength=3)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--weights',type=Path,required=True)
    parser.add_argument('--report',type=Path,required=True)
    a=parser.parse_args()
    split={r['id']:r['source'] for r in map(json.loads,(a.root/'full.jsonl').read_text().splitlines()) if r['split']=='test'}
    assert len(split)==2000
    visited=set()
    truth=np.zeros(3,dtype=int)
    hit=truth.copy()
    predicted=truth.copy()
    neg_errors=dict.fromkeys(['no_gesture','like','two_up'],0)
    model=YOLO(str(a.weights))
    assert list(model.names.values())==['palm','peace','fist']
    v=model.val(validator=TestValidator,split='test',data=str(a.root/'full/data.yaml'),imgsz=640,batch=8,device=0,workers=2,conf=.001,iou=.7,plots=False,verbose=False,project=str(Path.cwd()/'runs'),name='test_final')
    assert len(visited)==2000 and truth.tolist()==[500,500,500]
    stats=dict(sha256=hashlib.sha256(a.weights.read_bytes()).hexdigest(),images=len(visited),map50=v.box.map50,map5095=v.box.map,
               negative_frame_errors=neg_errors,negative_frames={k:list(split.values()).count(k) for k in neg_errors},classes={})
    for i,name in model.names.items():
        stats['classes'][name]=dict(ap50=v.box.ap50[i],ap5095=v.box.ap[i],tp=int(hit[i]),fp=int(predicted[i]-hit[i]),fn=int(truth[i]-hit[i]),
                                  precision=hit[i]/max(predicted[i],1),recall=hit[i]/truth[i])
    s=json.dumps(stats,indent=2,default=float)
    a.report.write_text(s,encoding='utf8')
    print(s)
