"""HaGRIDv2 range sampler. Source and redistribution terms in README."""
import argparse, binascii, concurrent.futures as cf, hashlib, http.client, io
import json, math, os, random, re, shutil, struct, threading, time, zipfile, zlib
from pathlib import Path
from PIL import Image

HOST = 'rndml-team-cv.obs.ru-moscow-1.hc.sbercloud.ru'
BASE = '/datasets/hagrid/hagrid_dataset_new_554800/hagrid_dataset/'
V2 = '/datasets/hagrid_v2/'
CLASSES = ('palm','peace','fist')
SOURCES = CLASSES + ('no_gesture','like','two_up')
SPLITS = ('train','val','test')
local = threading.local()

def location(name):
    if name == 'annotations':
        return V2+'annotations_with_landmarks/annotations.zip'
    return (V2+'hagrid_v2_zip/' if name == 'no_gesture' else BASE)+name+'.zip'

def read_range(name, start, count, etag=None):
    span = f'{start}-{start+count-1}' if start>=0 else f'-{count}'
    for trial in range(5):
        try:
            if not getattr(local,'conn',None):
                local.conn = http.client.HTTPSConnection(HOST,timeout=40)
            headers={'Range':'bytes='+span, 'Accept-Encoding':'identity'}
            if etag: headers['If-Match']=etag
            local.conn.request('GET',location(name),headers=headers)
            with local.conn.getresponse() as res:
                cr=res.getheader('Content-Range','')
                if res.status!=206:
                    raise OSError(f'{name} HTTP {res.status} {cr}')
                total=int(cr.split('/')[-1])
                offset=start if start>=0 else total+start
                if cr!=f'bytes {offset}-{offset+count-1}/{total}':
                    raise ValueError(cr)
                data=res.read(count+1)
                if len(data)!=count: raise OSError('short read')
                return data,total,res.getheader('ETag')
        except (OSError,http.client.HTTPException) as exc:
            if getattr(local,'conn',None): local.conn.close()
            local.conn=None
            if trial==4: raise
            print('Retry',name,trial+1,str(exc)[:90],flush=True)
            time.sleep(1+trial*2)

def atomic(path, data):
    temp=path.with_suffix(path.suffix+'.part')
    temp.write_bytes(data)
    temp.replace(path)

class Archive:
    def __init__(self,name,cache):
        self.name=name
        tail,self.size,self.tag=read_range(name,-32768,32768)
        token=hashlib.sha256(tail).hexdigest()[:16]
        self.base=cache/(name+'-'+token)
        path=self.base.with_suffix('.dir')
        if not path.exists():
            # Locate both classic ZIP and ZIP64 central directories.
            if tail[-22:-18]!=b'PK\x05\x06': raise ValueError('unexpected ZIP comment')
            start=(struct.unpack_from('<Q',tail,-50)[0] if tail[-98:-94]==b'PK\x06\x06'
                   else struct.unpack_from('<I',tail,-6)[0])
            if not 0<self.size-start<12_000_000: raise ValueError('directory size')
            raw=tail[start-self.size:] if self.size-start<=len(tail) else read_range(name,start,self.size-start,self.tag)[0]
            atomic(path,raw)
        raw=bytearray(path.read_bytes())
        # Relocate only the directory and locator pointers into this in-memory slice.
        # Local member offsets remain absolute in the original object.
        if raw[-98:-94]==b'PK\x06\x06':
            struct.pack_into('<Q',raw,len(raw)-34,len(raw)-98)
            struct.pack_into('<Q',raw,len(raw)-50,0)
        struct.pack_into('<I',raw,len(raw)-6,0)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            self.index={}
            for ent in z.infolist():
                if ent.is_dir(): continue
                key=ent.filename if name=='annotations' else Path(ent.filename).stem
                self.index[key]=ent
        print(name,len(self.index),self.size,self.tag,flush=True)

    def member(self,key):
        e=self.index[key]
        if e.file_size>180_000_000 or e.compress_size>45_000_000: raise ValueError(key)
        start=e.header_offset
        count=min(self.size-start,e.compress_size+512)
        raw=read_range(self.name,start,count,self.tag)[0]
        n,x=struct.unpack_from('<HH',raw,26)
        if raw[:4]!=b'PK\x03\x04' or raw[30:30+n].decode()!=e.filename: raise ValueError('header')
        data=raw[30+n+x:30+n+x+e.compress_size]
        if e.compress_type==8: data=zlib.decompress(data,-15)
        if len(data)!=e.file_size or binascii.crc32(data)!=e.CRC: raise ValueError('CRC')
        return data

    def labels(self,split,group):
        path=Path(str(self.base)+'-'+split+'-'+group+'.z')
        if not path.exists():
            data=self.member(f'annotations/{split}/{group}.json')
            atomic(path,zlib.compress(data,1))
        return json.loads(zlib.decompress(path.read_bytes()))

def convert(record):
    labels=record['labels']
    if len(record['bboxes'])!=len(labels): return None
    lines=[]
    for label,box in zip(labels,record['bboxes']):
        if label not in CLASSES: continue
        x,y,w,h=box
        if not all(math.isfinite(i) for i in box): return None
        right,bottom=min(1,x+w),min(1,y+h)
        x,y=max(0,x),max(0,y)
        if right<=x or bottom<=y: return None
        lines.append('%d %.7f %.7f %.7f %.7f'%(CLASSES.index(label),(right+x)/2,(bottom+y)/2,right-x,bottom-y))
    return '\n'.join(lines)

def make_plan(root,mode,workers):
    cache=root/'meta'
    cache.mkdir(exist_ok=True)
    groups=SOURCES[:4] if mode=='pilot' else SOURCES
    with cf.ThreadPoolExecutor(workers) as pool:
        archives=dict(zip(('annotations',)+groups,pool.map(lambda g: Archive(g,cache),('annotations',)+groups)))
    sizes={'pilot':[(20,20,20,20),(5,5,5,5)],
           'full':[(5000,5000,5000,1200,900,900),(500,500,500,150,175,175),(500,500,500,400,50,50)]}[mode]
    # Preserve the official held-out copy of byte-identical frames.
    excluded=Path(__file__).with_name('duplicate_ids.txt')
    people={}; seen=set(excluded.read_text().split()) if mode=='full' else set(); splits=[]
    for split,limits in zip(SPLITS,sizes):
        sets=[]
        with cf.ThreadPoolExecutor(min(3,workers)) as pool:
            data=pool.map(lambda g: archives['annotations'].labels(split,g),groups)
            for group,limit,records in zip(groups,limits,data):
                rows=[]
                for key in sorted(records,key=lambda k:hashlib.sha256(('42'+k).encode()).digest()):
                    rec=records[key]
                    if key not in archives[group].index or key in seen or not re.fullmatch('[a-zA-Z0-9_-]+',key): continue
                    uid=str(rec.get('user_id') or '')
                    if not uid or people.get(uid,split)!=split: continue
                    label=convert(rec)
                    if label is None or (group in CLASSES)!=bool(label): continue
                    seen.add(key);people[uid]=split
                    rows.append(dict(id=key,split=split,source=group,user=uid,boxes=label))
                    if len(rows)==limit: break
                print(split,group,len(rows),'/',limit,flush=True)
                if len(rows)!=limit: raise ValueError(f'insufficient {group} in {split}')
                sets.append(rows)
        splits.append(sorted(sum(sets,[]),key=lambda x:hashlib.md5(x['id'].encode()).digest()))
    rows=sum(splits,[])
    manifest=root/(mode+'.jsonl')
    if manifest.exists() and mode=='full':
        old=[json.loads(s) for s in manifest.read_text().splitlines()]
        removed={r['id'] for r in old}-{r['id'] for r in rows}
        if removed-set(excluded.read_text().split()): raise ValueError('Unexpected manifest change')
        if removed:
            backup=root/'quarantine'
            backup.mkdir(exist_ok=True)
            if not (backup/manifest.name).exists(): shutil.copy2(manifest,backup/manifest.name)
            for r in old:
                if r['id'] not in removed: continue
                for folder,ext in [('images','.jpg'),('labels','.txt')]:
                    src=root/mode/folder/r['split']/(r['id']+ext)
                    if src.exists():
                        assert src.resolve().is_relative_to((root/mode).resolve())
                        src.rename(backup/src.name)
            print('Quarantined duplicates',len(removed),flush=True)
    atomic(manifest,('\n'.join(map(json.dumps,rows))+'\n').encode())
    atomic(root/(mode+'-sources.json'),json.dumps({n:[HOST+location(n),a.tag,a.size] for n,a in archives.items()},indent=2).encode())
    return archives,rows

def run(root,mode,workers):
    root.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(root).free<20*1024**3: raise RuntimeError('disk reserve 20 GiB')
    tic=time.monotonic()
    archives,rows=make_plan(root,mode,workers)
    out=root/mode
    for folder in ['images','labels']:
        for split in SPLITS: (out/folder/split).mkdir(parents=True,exist_ok=True)
    (out/'data.yaml').write_text(f'path: {out.resolve().as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\nnames: [palm, peace, fist]\n',encoding='utf8')
    def fetch(r):
        if shutil.disk_usage(root).free<20*1024**3: raise RuntimeError('disk reserve 20 GiB')
        f=r['split']+'/'+r['id']
        img=out/'images'/(f+'.jpg')
        lab=out/'labels'/(f+'.txt')
        if img.exists() and lab.exists(): return 0
        src=archives[r['source']].member(r['id'])
        with Image.open(io.BytesIO(src)) as im:
            im.thumbnail((960,960),Image.Resampling.LANCZOS,reducing_gap=2)
            buf=io.BytesIO()
            im.convert('RGB').save(buf,'JPEG',quality=92)
        atomic(lab,r['boxes'].encode())
        atomic(img,buf.getvalue())
        return len(src)
    total=done=0
    rows.sort(key=lambda x:x['id'])
    with cf.ThreadPoolExecutor(workers) as pool:
        for start in range(0,len(rows),100):
            # Interleave splits for early evaluation and resumability.
            batch=rows[start:start+100]
            for size in pool.map(fetch,batch):
                done+=1;total+=size
            print(f'completed {done}/{len(rows)} received {total/1e6:.1f} MB time {time.monotonic()-tic:.1f}s',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--mode',choices=['pilot','full'],default='pilot')
    p.add_argument('--workers',type=int,default=5)
    a=p.parse_args()
    run(a.root.resolve(),a.mode,a.workers)
