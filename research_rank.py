"""Evidence retrieval for a single question. Never write to the feed or model caches."""
from __future__ import annotations
from collections import Counter
from datetime import timedelta
from urllib.parse import urlsplit
import hashlib
import math
import re
import sqlite3
import unicodedata

import feeds
import pulse
import semantic
from subscriptions import valid_url


def _norm(value):
    text=unicodedata.normalize('NFKC',str(value or '')).casefold()
    return re.sub(r'[\s‐–—_-]+',' ',text).strip()


def _word(word):
    """Latin aliases such as AI and RAG must not match a longer word."""
    return (r'(?<![a-z0-9])' if word[0].isascii() and word[0].isalnum() else '')+re.escape(word)+(
        r'(?![a-z0-9])' if word[-1].isascii() and word[-1].isalnum() else '')


# Reuse the application's entity vocabulary. These additional phrases make
# commonly combined concepts independently searchable, including in English.
_GROUPS={
    **pulse.ALIASES,
    '人工智能':'AI|artificial intelligence|人工智慧',
    '大模型':pulse.ALIASES['大模型']+'|大語言模型|语言模型|language model|language models',
    '推理':'inference|inferencing','模型':'model|models','机器学习':'machine learning',
    '端侧':'on device|edge AI|edge inference|端上|端側|本地推理|边缘端|手机端|边缘设备|edge devices|edge device|mobile inference|edge computing|edge clusters|edge deployment|edge NPUs|edge NPU|边缘推理|edge LLM|edge LLMs|at the edge|on the edge',
    '量化':'quantization|quantisation|quantized|量化压缩','部署':'deployment|deploying|deploy',
    '显存':'GPU memory|VRAM','记忆':'memory|memories','长期记忆':'long term memory|长时记忆',
    '智能体':pulse.ALIASES['智能体']+'|智能代理|AI代理|AI agent|AI agents|AI智能体|AI Agentic',
    '视频生成':'video generation|text to video|文生视频|生成视频|image to video|图生视频',
    '图像生成':'image generation|text to image|文生图|生成图像','语音合成':'speech synthesis|text to speech|TTS',
    '编程':'coding|programming|software engineering|编写代码','工具调用':'tool calling|tool use|function calling',
    '开源':'open source|open weight|open weights',
    '商业化':'commercialization|commercialisation|产业落地|产业化|商业落地|投产|装车|投运|交付|出货|量产|mass production|pilot production|commercial production|commercial deployment|commercial scale|scaling up',
    '量产':'mass production|批量生产','半导体':'semiconductor|semiconductors',
    '固态电池':'solid state battery|solid state batteries|固態電池',
    '钠离子电池':'sodium ion battery|sodium ion batteries|钠电池',
    '脑机接口':'brain computer interface|brain computer interfaces|BCI',
    '量子计算':'quantum computing|quantum computer|quantum computers',
    '云计算':'cloud computing','投资':'investment|investments','可靠性':'reliability|可靠|reliable',
    '供应链':'supply chain|supply chains|产业链','储能':'energy storage','医疗':'healthcare|medical',
    '制造业':'manufacturing|工业制造','教育':'education|教学','搜索引擎':'search engine|search engines',
    '核聚变':'nuclear fusion|fusion energy|可控核聚变','光伏':'photovoltaic|photovoltaics',
    '交互设计':'interaction design','设计工具':'design tools|design tool',
    '芯片':pulse.ALIASES['芯片']+'|晶片',
}
_ALIASES={_norm(k):list(dict.fromkeys(_norm(x) for x in [k,*v.split('|')] if x)) for k,v in _GROUPS.items()}
_KEYS={word:key for key,words in _ALIASES.items() for word in words}
_DETECT=re.compile('|'.join(_word(w) for w in sorted(_KEYS,key=lambda x:(-len(x),x))))
_WEAK={'人工智能','大模型','模型','推理','部署','开源','技术','应用','领域','研究','github','软件','行业','学习'}
_FILLER=re.compile(r'(?:请你|请帮我|请问|帮忙|帮我|我想了解|我想知道|请|重点关注|重点分析|深度研究|深入研究|研究一下|分析一下|'
                   r'目前|近期|最近|近来|今年|过去|现在|当下|最新消息|最新|国内外|全球|从|关于|针对|截至|今天|本周|本月|'
                   r'(?:\d+|[一二三四五六七八九十百两]+)\s*(?:天|周|个月|年|日)(?:内|以来)?|有哪些|有何|有什么|怎么样|如何|哪些|什么|'
                   r'研究进展|新进展|进展|前沿|新变化|变化|发展趋势|突破|动态|趋势|分析|进度|'
                   r'以及|的|在|与|和|及|对比|前景|相关|领域|情况|方面|总结|资料|吗|吧|呢|了|发展方向|发展状况|系统更|'
                   r'(?<![a-z])(?:the|a|an|for|in|and|or|on|new|latest|recent|what|is|are|how|has|have|about|to|of|'
                   r'advances?|developments|trends|progress|updates|last|past|days?|weeks?|months?|do|we|please|'
                   r'give|me|show|find|which|explain|survey|summarize|emerging)(?![a-z]))',re.I)
_PIECES=re.compile(r'[一-龥]{2,}|[a-z0-9]+(?:[.][0-9a-z]+)*|[\u3040-\u30ff\uac00-\ud7af]{2,}')
_IGNORE={'应用','场景','技术','行业','研究','发展','项目','哪些','支持','探索','作用','关键','用于','方法','问题','市场','值得','关注','当前','主要','重要','最近','实际','使用','能力','提升','方向','产品','新闻','paper','papers','news','research','technology','using'}


def _aspects(text):
    text=_norm(text)
    text=re.sub(r'\bedge (?=llms?\b)','on device ',text)
    out=[]
    def append_unknown(value):
        for word in _PIECES.findall(_FILLER.sub(' ',value)):
            if len(word)>1 and word not in _IGNORE and not (word.isdigit() and len(word)<4):
                out.append(word)
    start=0
    for m in _DETECT.finditer(text):
        append_unknown(text[start:m.start()])
        out.append(_KEYS[m[0]])
        start=m.end()
    append_unknown(text[start:])
    keys=list(dict.fromkeys(out))
    if len(keys)>1:
        keys=[k for k in keys if k not in ('落地','现状','through','about','current','technology','papers','system','systems')]
    return keys[:9]


def fallback_terms(question):
    """Extract concise search terms without any inference engine or network."""
    topic=re.split(r'[，,。！？?!；;\n]',str(question).strip())
    # A predicate such as “如何改变…” describes the analysis to perform. If
    # a recognizable subject precedes it, avoid requiring that wording in a hit.
    for i,part in enumerate(topic):
        noun=re.split(r'如何|还?面临|有(?:哪些|什么|何)|能否|是否|怎么样|怎样',part,maxsplit=1)[0]
        known=set(_aspects(noun))
        if known-_WEAK and known<=_ALIASES.keys():topic[i]=noun
    groups=[_aspects(part) for part in topic]
    keys=next((g for g in groups if g),[])
    if not keys:return []
    primary=' '.join(keys)[:80]
    words=[]
    for k in keys:
        english={'智能体':'ai agent','端侧':'on-device','固态电池':'solid-state battery'}.get(k)
        if not english:english=next((v for v in _ALIASES.get(k,[k]) if v.isascii()),None)
        if not english:return [primary]
        words.append(english)
    return list(dict.fromkeys([primary,' '.join(words)[:80]]))

def known_topic(question):
    """The first concrete subject can be searched separately from later questions."""
    terms=fallback_terms(question)
    keys=set(_aspects(terms[0])) if terms else set()
    if keys-_WEAK and keys<=_ALIASES.keys():return terms
    return []


def _phrases(question,terms):
    """Keep topical anchors mandatory. Search expansions alone cannot admit a hit."""
    pairs=[(p,str(t)) for t in terms[:4] if t and (p:=tuple(_aspects(t)))]
    fallback=fallback_terms(question)
    original=tuple(_aspects(fallback[0])) if fallback else ()
    if not pairs:return [original] if original else []
    # Keep explicit, known constraints if the query planner returned a
    # shortened phrase, e.g. "solid-state battery" without commercialization.
    primary=set(pairs[0][0])
    known=set(original)<=_ALIASES.keys()
    explicit={k for k in original if k not in _WEAK and k in _ALIASES}
    if original and ((not primary-_WEAK and set(original)-_WEAK) or
                     (known and explicit and primary!=set(original))):
        pairs.insert(0,(original,fallback[0]))
    base,text=pairs[0]
    # Keep named model classes distinct from general AI or vision workloads.
    if '大模型' in original and '大模型' not in base and set(original)<=_ALIASES.keys():
        base=original
    anchors=set(base)-_WEAK
    accepted=[base]
    for i,(p,other) in enumerate(pairs[1:],1):
        if p in accepted:continue
        if '大模型' in base and '大模型' not in p:continue
        strong=set(p)-_WEAK
        bilingual=i==1 and bool(re.search('[一-龥]',text))!=bool(re.search('[一-龥]',other))
        if anchors and not strong:continue
        if anchors.issubset(strong) and len(p)>=min(2,len(base)) and (anchors or set(base).issubset(p)):
            accepted.append(p)
        elif bilingual and strong and not (strong & anchors) and any(k not in _ALIASES for k in base):
            accepted.append(p)
    return accepted


def _matches(phrases):
    patterns={key:re.compile('|'.join(_word(alias) for alias in _ALIASES.get(key,[key])))
              for key in {k for p in phrases for k in p}}
    # A multi-word topic needs the specific concepts and, when specified, at
    # least one of its generic qualifiers. The same rule runs with no AI model.
    def score(title,desc):
        head={k for k,p in patterns.items() if p.search(title)}
        hits=head|{k for k,p in patterns.items() if k not in head and p.search(desc)}
        best=0
        for phrase in phrases:
            keys=set(phrase)
            strong=keys-_WEAK
            exact=keys & hits
            if not exact:continue
            if '大模型' in keys and '大模型' not in exact:continue
            if len(strong&hits)<min(len(strong),max(2,math.ceil(len(strong)*.75))):continue
            # A lone mention near the end of a long article is not enough.
            if strong and not strong&head and not any(patterns[k].search(desc[:260]) for k in strong):continue
            qualifiers=keys&_WEAK
            if qualifiers and not exact&qualifiers and not (strong and qualifiers=={'人工智能'}):continue
            if not strong and len(exact)!=len(keys):continue
            coverage=len(exact)/len(keys)
            title_coverage=len(head&keys)/len(keys)
            best=max(best,round(35*coverage+25*title_coverage))
        return best
    return score


def _row(r,origin,lo,hi):
    try:
        when=feeds.stamp(r.get('time'))
        if not when or not lo<=when<=hi:return None
        title=' '.join(str(r.get('title') or '').split())[:360]
        url=feeds.safe_url(r.get('url'))
        if not title or not url or re.search(r'[\s<>"\\\x00-\x1f]',url):return None
        host=urlsplit(url).hostname
        if not host:return None
    except (AttributeError,TypeError,ValueError,OverflowError):return None
    source=str(r.get('source') or host)[:100]
    desc=' '.join(str(r.get('desc') or '').split())
    if desc.startswith('原媒体 · '):
        source=desc.removeprefix('原媒体 · ')[:100] or source
        desc=''
    if re.fullmatch(r'[\d,]+ 分 · [\d,]+ 条评论',desc):desc=''
    if host=='news.google.com':
        if desc.startswith(title.rsplit(' - ',1)[0]):desc=''
        if source.startswith('Google 新闻') and ' - ' in title:
            source=title.rsplit(' - ',1)[1][:100] or source
        if title.endswith(' - '+source):title=title[:-len(source)-3]
    row=dict(title=title,url=url,source=source,desc=desc[:1500],time=feeds.fmt(when),
             kind=str(r.get('kind') or '新闻')[:20],label=str(r.get('label') or '发布')[:40],origin=origin)
    if isinstance(r.get('open_urls'),list):
        links=[link for link in r['open_urls'][:3] if valid_url(link)]
        if links:row['open_urls']=links
    return row


def _link(url):
    paper=re.search(r'(?:arxiv\.org/abs/|huggingface\.co/papers/|doi\.org/10\.48550/arxiv\.)(\d{4}\.\d{4,5})',url,re.I)
    if paper:return 'paper:'+paper[1]
    parts=urlsplit(url)
    path=parts.path.rstrip('/')
    if parts.hostname in ('github.com','doi.org'):path=path.casefold()
    return (parts.hostname.removeprefix('www.'),path,parts.query)


def _semantic(queries,rows):
    """Reuse cached vectors read-only. Queries and uncached hits stay in memory."""
    np=semantic.libraries()
    texts=queries+[semantic.inputs_for(r) for r in rows]
    ids=[hashlib.sha256((semantic.STAMP+'\0'+t).encode()).hexdigest() for t in texts]
    data={}
    if semantic.CACHE.is_file():
        try:
            db=sqlite3.connect(semantic.CACHE.as_uri()+'?mode=ro',uri=True,timeout=.2)
            try:
                sql='SELECT id,v FROM embedding WHERE id IN ('+','.join('?' for _ in ids)+')'
                data={k:v for k,v in db.execute(sql,ids) if len(v)==semantic.DIM*2}
            finally:db.close()
        except sqlite3.Error:pass
    unknown=[i for i,k in enumerate(ids) if k not in data]
    if unknown:
        for block in semantic.encode([texts[i] for i in unknown],np):
            for i,v in block:data[ids[unknown[i]]]=v
    emb=np.frombuffer(b''.join(data[k] for k in ids),dtype='<f2').astype('float32').reshape(-1,semantic.DIM)
    if not np.isfinite(emb).all():raise ValueError('向量异常')
    n=len(queries)
    return (emb[n:] @ emb[:n].T).max(axis=1).tolist()


def _unique(candidates):
    seen=set()
    headlines=[]
    for score,row in sorted(candidates,key=lambda c:(c[0],c[1]['time'],c[1]['origin']),reverse=True):
        link=_link(row['url'])
        if link in seen:continue
        seen.add(link)
        title=re.sub(r'\W+','',_norm(row['title']))
        if len(title)>=8 or len(re.findall('[一-龥]',title))>=5:
            if title in seen:continue
            seen.add(title)
            if len(title)>=16:
                grams={title[i:i+3] for i in range(len(title)-2)}
                nums=re.findall(r'[0-9]+',title)
                if any(nums==n and len(grams&other)>=.83*max(len(grams),len(other)) for n,other in headlines):continue
                headlines.append((nums,grams))
        yield score,row


def _outlet(row):
    domain=urlsplit(row['url']).hostname.removeprefix('www.')
    return _norm(row['source']) if domain=='news.google.com' else domain


def additions(previous,rows):
    """Prefer existing IDs on duplicate links, identifiers or syndicated headlines."""
    ranked=[(2,r) for r in previous]+[(1,r) for r in rows]
    keep={id(r) for score,r in _unique(ranked) if score==1}
    return [r for r in rows if id(r) in keep]


def rank(question,terms,days,now,local,online,limit=18):
    """Return only anchored, dated evidence. IDs are stable within this report."""
    hi=feeds.stamp(now)
    lo=hi-timedelta(days=days)
    if isinstance(terms,str):terms=[terms]
    terms=[str(t) for t in terms or [] if t]
    phrases=_phrases(question,terms)
    match=_matches(phrases)
    candidates=[]
    for origin,rows in (('online',online),('local',local)):
        for raw in rows if phrases else ():
            row=_row(raw,origin,lo,hi)
            if not row:continue
            title,desc=_norm(row['title']),_norm(row['desc'])
            score=match(title,desc)
            if row['url'].startswith('https://github.com/') and terms:
                full_name=urlsplit(row['url']).path.strip('/')
                if full_name.count('/')==1 and full_name.replace('/',' ').casefold()==terms[0].casefold():
                    score=max(score,200)
            if not score:continue
            age=(hi-feeds.stamp(row['time'])).total_seconds()/86400
            freshness=18*(.5**(age/max(3,days*.3)))
            details=min(14,len(desc)/24)
            penalty=0
            if row['label'] in ('周榜采集','日榜采集','月榜采集','最近推送','版本更新'):penalty+=5
            if score<=35 and row['kind'] not in ('论文','项目'):
                penalty+=6
            if re.search(r'数据集|\bdataset\b',title) and not re.search(r'数据集|\bdataset\b',question,re.I):
                penalty+=6
            if re.search(r'概念股|涨停|跌停|龙虎榜|主力资金|资金流向|盘中异动|领涨|概念涨|概念跌|涨幅|跌幅',title) and not re.search(
                    r'股|证券|资金|行情|市场|投资|stock',question,re.I):continue
            candidates.append((score+freshness+details-penalty,row))
    ranked=list(_unique(candidates))
    stats={'matched':len(ranked),'local':0,'online':0,'method':'主题词匹配'}
    if not ranked or limit<=0:return [],stats
    # Keep the CPU cost bounded even for a broad topic like "AI".
    pool=ranked[:max(limit,96)]
    queries=list(dict.fromkeys([question,*terms[:2]]))
    try:
        affinity=_semantic(queries,[r for _,r in pool])
    except Exception:
        affinity=[0.0]*len(pool)
    else:
        stats['method']='主题词 + MiniLM'
    pool=[(s+26*a,row,_outlet(row)) for (s,row),a in zip(pool,affinity)]
    selected=[]
    hosts=Counter()
    categories=Counter()
    while pool and len(selected)<limit:
        def value(hit):
            score,row,host=hit
            return (score-7*hosts[host]-2*categories[row['kind']],row['time'],row['origin'])
        item=max(pool,key=value)
        pool.remove(item)
        _,row,host=item
        hosts[host]+=1
        categories[row['kind']]+=1
        stats[row['origin']]+=1
        selected.append(dict(id=len(selected)+1,**row))
    return selected,stats
