"""Offline MiniLM inference. Only text hashes and unit vectors are stored in the cache."""
from __future__ import annotations
import hashlib, json, os, re, sqlite3, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from install_model import ENGINE, LIB, VERSION, FILES, valid_file

ROOT=Path(__file__).resolve().parents[1]
CACHE=ROOT/'data'/'vectors.sqlite3'
STAMP='minilm-v1-128-'+VERSION
DIM=384
CHANNELS=frozenset(('科技','商业','产品设计','科学','学习','股票'))

def description(r):
    """Exclude syndication metadata and repeated headlines from content evidence."""
    body=r.get('desc','')
    if body.startswith('原媒体 · ') or re.fullmatch(r'[\d,]+ 分 · [\d,]+ 条评论',body):return ''
    if r.get('url','').startswith('https://news.google.com/') and body.startswith(r['title'].rsplit(' - ',1)[0]):
        return ''
    return body

def inputs_for(r):
    # Stars and counters change often and are not evidence of semantic relevance.
    title=r['title']
    body=re.sub(r'^★\s*[\d,]+\s*·\s*','',description(r))
    body=re.sub(r'\s*·?\s*[\d,]+ 个赞$', '',body)
    body=re.sub(r'https?://\S+', '',body)
    return ' '.join((title+' '+body).split()).strip()

def libraries():
    if str(LIB) not in sys.path:sys.path.insert(0,str(LIB))
    os.environ.setdefault('TOKENIZERS_PARALLELISM','false')
    os.environ.setdefault('OPENBLAS_NUM_THREADS','2')
    import numpy as np
    return np

def encode(texts,np):
    # Import only when there are cache misses. No runtime downloads.
    for filename,check in FILES.items():
        if not valid_file(ENGINE/Path(filename).name,*check):
            raise FileNotFoundError('未安装本地模型或校验失败')
    import onnxruntime as ort
    from tokenizers import Tokenizer
    tokenizer=Tokenizer.from_file(str(ENGINE/'tokenizer.json'))
    tokenizer.enable_truncation(max_length=128)
    tokenizer.no_padding()
    options=ort.SessionOptions()
    options.intra_op_num_threads=min(6,max(1,(os.cpu_count() or 2)//2))
    options.inter_op_num_threads=1
    options.log_severity_level=3
    session=ort.InferenceSession(str(ENGINE/'model_quint8_avx2.onnx'),sess_options=options,providers=['CPUExecutionProvider'])
    fields={i.name for i in session.get_inputs()}
    tokens=sorted(((i,tokenizer.encode(s).ids) for i,s in enumerate(texts)),key=lambda p:len(p[1]))
    for start in range(0,len(tokens),24):
        batch=tokens[start:start+24]
        size=max(len(t) for _,t in batch)
        ids=np.full((len(batch),size),1,dtype=np.int64)
        mask=np.zeros_like(ids)
        for j,(_,t) in enumerate(batch):
            ids[j,:len(t)]=t
            mask[j,:len(t)]=1
        args={'input_ids':ids,'attention_mask':mask,'token_type_ids':np.zeros_like(ids)}
        y=session.run(None,{k:args[k] for k in fields})[0]
        if y.ndim!=3 or y.shape[2]!=DIM:raise ValueError('模型输出尺寸不符合预期')
        pooled=(y*mask[...,None]).sum(1)/mask.sum(1,keepdims=True)
        norms=np.linalg.norm(pooled,axis=1,keepdims=True)
        if not np.all(np.isfinite(norms)) or np.min(norms)<=0:raise ValueError('无效的向量范数')
        yield [(i,(pooled[j]/norms[j]).astype('<f2').tobytes()) for j,(i,_) in enumerate(batch)]

def vectors(texts,cache=CACHE):
    np=libraries()
    keys=[hashlib.sha256((STAMP+'\0'+t).encode('utf8')).hexdigest() for t in texts]
    current=dict(zip(keys,texts))
    cache.parent.mkdir(exist_ok=True,parents=True)
    db=sqlite3.connect(str(cache),timeout=10)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS embedding (id TEXT PRIMARY KEY, v BLOB NOT NULL, touched INTEGER NOT NULL)')
        data={}
        unique=list(current)
        for i in range(0,len(unique),400):
            group=unique[i:i+400]
            rows=db.execute('SELECT id,v FROM embedding WHERE id IN ('+','.join(['?']*len(group))+')',group)
            for key,v in rows:
                if len(v)==DIM*2:data[key]=v
        missing=[k for k in unique if k not in data]
        today=int(datetime.now(timezone.utc).timestamp())//86400
        if missing:
            written=0
            for block in encode([current[k] for k in missing],np):
                add=[(missing[i],b,today) for i,b in block]
                with db:db.executemany('INSERT OR REPLACE INTO embedding VALUES(?,?,?)',add)
                for k,v,_ in add:data[k]=v
                written+=len(add)
                if sys.stderr and sys.stderr.isatty() and (written%480==0 or written==len(missing)):
                    print('已计算向量',written,'/',len(missing),file=sys.stderr,flush=True)
        with db:
            db.executemany('UPDATE embedding SET touched=? WHERE id=? AND touched<?',((today,k,today) for k in unique))
            db.execute('DELETE FROM embedding WHERE touched<?',(today-35,))
    finally:db.close()
    matrix=np.frombuffer(b''.join(data[k] for k in keys),dtype='<f2').astype('float32').reshape((-1,DIM))
    scale=np.linalg.norm(matrix,axis=1,keepdims=True)
    if not np.all(np.isfinite(scale)) or np.min(scale)<.95 or np.max(scale)>1.05:raise ValueError('向量缓存需重建')
    return matrix/scale,dict(encoded=len(missing),cached=len(unique)-len(missing))

def analyze(items,cache=CACHE):
    """Match within each channel. Compare novelty against the whole rolling week."""
    if not items:return {},dict(encoded=0,cached=0)
    np=libraries()
    ordered=sorted(items,key=lambda r:(r['time'],r['uid']))
    groups={}
    for pos,r in enumerate(ordered):
        channel=r.get('channel')
        groups.setdefault(channel if channel in CHANNELS else '',[]).append(pos)
    profiles={}
    if '' in groups:
        profiles['']=json.loads((ROOT/'config'/'interests.json').read_text(encoding='utf-8-sig'))
    if CHANNELS.intersection(groups):
        profiles.update(json.loads((ROOT/'config'/'channel_interests.json').read_text(encoding='utf-8-sig')))
    prompts=[];spans={}
    for channel in groups:
        start=len(prompts)
        for name,queries in profiles[channel].items():
            label=channel+' · '+name if channel else name
            prompts.extend((label,t) for t in queries if t.strip())
        if len(prompts)==start:raise ValueError('关注主题为空')
        spans[channel]=(start,len(prompts))
    texts=[inputs_for(r) for r in ordered]+[p[1] for p in prompts]
    emb,stats=vectors(texts,cache)
    n=len(ordered)
    docs=emb[:n]
    best=np.empty(n,dtype=np.intp)
    affinity=np.empty(n,dtype=docs.dtype)
    # All prompts share the same encoding pass. No article is compared to prompts
    # from a different channel (for example, a science feed against AI prompts).
    for channel,positions in groups.items():
        lo,hi=spans[channel]
        matches=docs[positions]@emb[n+lo:n+hi].T
        best[positions]=lo+np.argmax(matches,axis=1)
        affinity[positions]=np.max(matches,axis=1)
    timestamps=np.array([datetime.fromisoformat(r['time']).timestamp() for r in ordered])
    out={}
    for start in range(0,n,128):
        end=min(n,start+128)
        # Limit temporary matrix size. Exclude the article itself and any later ones.
        low=int(np.searchsorted(timestamps,timestamps[start]-604800))
        similar=docs[start:end]@docs[low:end].T
        for pos in range(start,end):
            r=ordered[pos]
            offset=int(np.searchsorted(timestamps,timestamps[pos]-604800))
            candidates=similar[pos-start,offset-low:pos-low]
            idx=int(np.argmax(candidates))+offset if len(candidates) else None
            closest=round(float(similar[pos-start,idx-low]),4) if idx is not None else 0.
            r.pop('semanticNear',None)
            if closest>=.80 and idx is not None:r['semanticNear']=[ordered[idx]['uid'],closest]
            tag=prompts[int(best[pos])][0]
            out[r['uid']]=(tag,round(float(affinity[pos]),4),closest,ordered[idx]['title'] if idx is not None else '')
    return out,stats
