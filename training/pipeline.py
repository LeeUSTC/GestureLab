"""Verify the dataset manifest and launch a full training run."""
import argparse,collections,hashlib,io,json,shutil,subprocess,sys,time
from pathlib import Path
from PIL import Image

def audit(root,mode):
    target=root/mode
    rows=[json.loads(s) for s in (root/(mode+'.jsonl')).read_text().splitlines()]
    counts=collections.Counter(r['split'] for r in rows)
    expected={'train':18000,'val':2000,'test':2000} if mode=='full' else {'train':80,'val':20}
    if counts!=expected or len(set(r['id'] for r in rows))!=len(rows):
        raise ValueError('Wrong split sizes or duplicate IDs')
    for split,count in counts.items():
        if len(list((target/'images'/split).glob('*.jpg')))!=count:
            raise ValueError('Missing or stale images')
    users={}; seen={}
    print('Auditing',len(rows),'files',flush=True)
    for index,r in enumerate(rows):
        if index and index%2000==0: print('Checked',index,'/',len(rows),flush=True)
        split=r['split']
        if users.setdefault(r['user'],split)!=split: raise ValueError('User leakage')
        jpg=target/'images'/split/(r['id']+'.jpg')
        lab=target/'labels'/split/(r['id']+'.txt')
        if lab.read_text().strip()!=r['boxes'].strip(): raise ValueError(lab)
        for row in r['boxes'].splitlines():
            k,x,y,w,h=map(float,row.split())
            if k not in (0,1,2) or not (0<=x<=1 and 0<=y<=1 and 0<w<=1 and 0<h<=1):
                raise ValueError(lab)
        raw=jpg.read_bytes()
        if not raw.endswith(b'\xff\xd9'): raise ValueError(jpg)
        digest=hashlib.sha256(raw).digest()
        if digest in seen: raise ValueError('Duplicate image '+str(jpg)+' previously in '+seen[digest])
        seen[digest]=split
        with Image.open(io.BytesIO(raw)) as im:
            im.verify()
    print('Audit OK',dict(counts),'unique users',len(users),'unique JPEGs',len(seen),flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--root',required=True,type=Path)
    p.add_argument('--pilot-audit',action='store_true')
    p.add_argument('--audit-only',action='store_true')
    p.add_argument('--weights',type=Path)
    p.add_argument('--wait-log',type=Path)
    a=p.parse_args()
    if a.audit_only:
        audit(a.root,'full')
        return
    if a.pilot_audit:
        audit(a.root,'pilot')
        return
    if not a.weights or not a.weights.is_file(): p.error('weights needed')
    if a.wait_log:
        print('Waiting for 22000/22000',flush=True)
        last=None
        since=time.monotonic()
        while True:
            if Path('STOP_QUEUE').exists(): return
            log=a.wait_log.read_text(encoding='utf8',errors='replace')
            if 'completed 22000/22000 ' in log: break
            if log!=last:
                print(time.strftime('%H:%M:%S'),log.splitlines()[-1] if log else 'starting',flush=True)
                last=log
                since=time.monotonic()
            if time.monotonic()-since>1200: raise TimeoutError('No progress for 20 min. Inspect sampler log.')
            time.sleep(20)
    audit(a.root,'full')
    if Path('STOP_QUEUE').exists(): return
    if shutil.disk_usage(a.root).free<20*1024**3 or shutil.disk_usage('.').free<6*1024**3:
        raise RuntimeError('Insufficient disk reserve')
    print('Starting 20 epoch camera run',flush=True)
    subprocess.run([sys.executable,'-u',str(Path(__file__).with_name('train.py')),
                    '--mode','full','--weights',str(a.weights.resolve()),'--root',str(a.root.resolve()),
                    '--epochs','20','--batch','4','--workers','2','--camera'],check=True)
    print('Finished',flush=True)
if __name__=='__main__': main()
