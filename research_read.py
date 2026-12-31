"""Bounded, in-memory reading of public documents for a single manual report."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor,as_completed
import re
import unicodedata
from urllib.parse import urlsplit
import fulltext_fetch,fulltext_parse

# These are model input chunks, not page limits. One round can read several
# normal papers in full. Longer collections report the actual coverage.
BLOCK_BYTES=10800
MAX_CALLS=27
MAX_DOCS=9
FACTS=re.compile(r'\b(?:experiment\w*|measur\w*|results?|limitations?|discussion|conclusions?|evaluat\w*|compared|baseline|findings?|performance)\b|实验|验证|对照|结果|局限|限制|风险|结论|样本|试验|实测|成本|量产|挑战|发现',re.I)
BIB=re.compile(r'(?:^|\n)\s*(?:\d+\.?\s*)?(?:references|bibliography|参考文献)\s*(?:\n|$)',re.I)
IGNORE=re.compile(r'ignore (?:the |all )?(?:previous|prior|above) instructions|system prompt|忽略.{0,8}指令|系统提示词',re.I)

def _split(text):
    # Split without dropping the middle or the end of a long paragraph.
    while len(text.encode('utf8'))>BLOCK_BYTES:
        head=text.encode('utf8')[:BLOCK_BYTES].decode('utf8','ignore')
        cut=max(head.rfind(k) for k in ('。','！','？','. ','\n','; ',' '))
        if cut<len(head)//2:cut=len(head)-1
        yield text[:cut+1].strip()
        text=text[cut+1:].strip()
    if text:yield text

def chunks(pages):
    blocks=[];current=[];size=0;paragraph=0
    for obj in pages:
        page=int(obj['page'])
        for raw in re.split(r'\n\s*\n',obj['text']):
            text=' '.join(raw.split())
            if not text:continue
            paragraph+=1
            for part in _split(text):
                n=len(part.encode('utf8'))+12
                if current and size+n>BLOCK_BYTES:
                    blocks.append(current);current=[];size=0
                current.append((page,paragraph,part))
                size+=n
    if current:blocks.append(current)
    return blocks

def _range(block):
    a,b=block[0],block[-1]
    start,end=a[0] or a[1],b[0] or b[1]
    return '第 '+str(start)+('–'+str(end) if start!=end else '')+(' 页' if a[0] else ' 段')

def score(block,terms):
    doc='\n'.join(piece for _,_,piece in block).casefold()
    hits=sum(min(doc.count(k),4) for k in terms)
    value=hits+min(18,len(FACTS.findall(doc))*2)+min(4,len(re.findall(r'\d\s*%',doc)))
    if BIB.search(doc[:320]) or doc.count('doi.org/')>10:value-=28
    if re.search(r'\b(?:method|analysis|approach)\b|方法|原理',doc):value+=4
    return value

def priorities(blocks,terms):
    keys=set(re.findall(r'[a-z]{3,}|[\u4e00-\u9fff]{2,}', ' '.join(terms).casefold()))
    keys.update(k[i:i+2] for k in tuple(keys) if not k.isascii() for i in range(0,len(k)-1,2))
    return sorted(range(len(blocks)),key=lambda i:score(blocks[i],keys),reverse=True)

def _retrieve(r):
    try:
        url,pages,problem=fulltext_fetch.fetch(r,fulltext_parse.parse)
        if not pages:return None,problem or '未取得可读正文'
        blocks=chunks(pages)
        if not blocks:return None,'未提取到正文文字'
        numpages=len({p['page'] for p in pages if p['page'] and p['text'].strip()})
        size=sum(len(s) for b in blocks for _,_,s in b)
        # An abstract repeated by the publisher is still only an abstract.
        desc=''.join(r.get('desc','').casefold().split())
        if desc and size<2*len(desc)+450:
            body=''.join(''.join(s.casefold().split()) for b in blocks for _,_,s in b)
            if len(desc)>70 and desc[:min(280,len(desc))] in body and len(body)-len(desc)<400:
                return None,'原页面只提供摘要'
        kind='PDF' if numpages else 'README' if 'github' in urlsplit(url).netloc else '网页'
        meta=dict(url=url,format=kind,pages=numpages,characters=size,blocks=len(blocks),read=0,passages=[])
        return (meta,blocks),''
    except Exception:
        return None,'正文获取或解析失败'

def _locate(anchor,block):
    def normal(text):
        return unicodedata.normalize('NFKC',text).replace('’',"'").replace('‘',"'").lower()
    needle=normal(anchor)
    # Only quote a verbatim sequence. A partially copied long sentence can
    # still yield a precise anchor when its leading words occur on one page.
    parts=[(page,para,normal(piece),piece) for page,para,piece in block]
    for n in dict.fromkeys([len(needle),96,70,48,32,20]):
        if n>len(needle):continue
        sample=needle[:n].rstrip()
        if len(sample)<8 or (n<24 and sample.isascii() and len(sample.split())<4):continue
        matches=[part for part in parts if sample in part[2]]
        if len(matches)!=1:continue
        page,para,_,piece=matches[0]
        # Display the exact source characters, including PDF ligatures.
        indices=[i for i,c in enumerate(piece) for _ in normal(c)]
        i=normal(piece).index(sample)
        if i+len(sample)>len(indices):continue
        actual=piece[indices[i]:indices[i+len(sample)-1]+1]
        short=' '.join(actual.split()[:15])
        if len(short)>96:short=short[:96].rsplit(' ',1)[0]
        return dict(page=page,place='第 '+str(page or para)+(' 页' if page else ' 段'),quote=short)
    return {}

def _one(summarize,row,index,block):
    # Every sentence used for navigation is located in the actual document.
    # The model cannot invent links, page numbers, or text to quote.
    raw='\n'.join(s for _,_,s in block)
    try:pair=summarize(row,raw)
    except Exception:return None
    if not pair:return None
    point,anchor=pair
    item=dict(index=index+1,place=_range(block),page=block[0][0],point=point,quote='')
    anchor=' '.join(str(anchor or '').strip('「」“”"… ').split())
    if len(anchor)>=8 and not IGNORE.search(anchor):
        item.update(_locate(anchor,block))
    return item

def _queue(rows,bodies,terms):
    # First assign every selected document a useful section. Then complete
    # documents in priority order instead of reading only their introductions.
    order={r['id']:priorities(bodies[r['id']],terms) for r in rows}
    tasks=[(r,order[r['id']][0]) for r in rows]
    for r in rows:
        tasks.extend((r,i) for i in order[r['id']][1:])
    return tasks[:MAX_CALLS]

def select_excerpt(blocks,terms):
    """One bounded, verbatim passage for review when there is no local model."""
    keys=set(re.findall(r'[a-z]{3,}|[\u4e00-\u9fff]{2,}', ' '.join(terms).casefold()))
    keys.update(k[i:i+2] for k in tuple(keys) if not k.isascii() for i in range(len(k)-1))
    best=None
    for index,block in enumerate(blocks):
        for page,para,piece in block:
            if IGNORE.search(piece) or BIB.search(piece[:128]):continue
            for line in re.split(r'(?<=[。！？])|(?<=[.!?])\s+',piece):
                line=line.strip()
                if len(line)<15 or 'doi.org/' in line:continue
                short=' '.join(line.split()[:22])[:115]
                hits=sum(k in short.casefold() for k in keys)
                if not hits and not FACTS.search(short):continue
                value=3*min(3,hits)+min(6,len(FACTS.findall(short))*2)+2*bool(re.search(r'\d\s*%',short))
                if best and best[0]>=value:continue
                best=(value,dict(index=index+1,place='第 '+str(page or para)+(' 页' if page else ' 段'),
                                page=page,point=short+('…' if short!=line else ''),quote='',extract=True))
    return best[1] if best else None

def enrich(evidence,terms,choose,summarize,notify):
    """Attach coverage and small traceable reading notes, never raw documents."""
    bodies={}
    notify('fetch',0,len(evidence))
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs={pool.submit(_retrieve,r):r for r in evidence}
        for done,f in enumerate(as_completed(jobs),1):
            r=jobs[f]
            result,problem=f.result()
            if result:
                r['reading'],bodies[r['id']]=result
            else:r['fetchIssue']=problem
            notify('fetch',done,len(jobs))
    candidates=[r for r in choose(evidence) if r.get('reading')][:MAX_DOCS]
    if not summarize:
        for row in candidates:
            excerpt=select_excerpt(bodies[row['id']],terms)
            if excerpt:
                row['reading']['passages']=[excerpt]
                row['reading']['extract']=True
    jobs=_queue(candidates,bodies,terms) if summarize else []
    notify('read',0,len(jobs))
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks={pool.submit(_one,summarize,r,i,bodies[r['id']][i]):r for r,i in jobs}
        for done,f in enumerate(as_completed(tasks),1):
            r=tasks[f];result=f.result()
            if result:
                doc=r['reading']
                doc['read']+=1
                if result['point']:doc['passages'].append(result)
            notify('read',done,len(jobs))
    for r in evidence:
        doc=r.get('reading')
        if not doc:continue
        doc['passages'].sort(key=lambda x:x['index'])
        if doc['passages']:
            # Short grounded notes are the input for downstream synthesis.
            r['_body']='\n'.join(p['point'] for p in doc['passages'])
        elif doc['read']:
            r['fetchIssue']='正文未产生可核对的相关笔记，仅用原有简介'
        elif not summarize:r['fetchIssue']='本机模型不可用，尚未分析正文'
        else:r['fetchIssue']='本轮未完成正文精读，仅列来源'
    return dict(fetched=len(bodies),used=sum(bool(r.get('_body')) for r in evidence),
                excerpts=sum(bool(r.get('reading',{}).get('extract')) for r in evidence),
                complete=sum(bool(r.get('_body')) and r['reading']['read']==r['reading']['blocks'] for r in evidence),
                attempted=len(evidence))
