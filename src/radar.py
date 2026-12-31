"""AI Radar: collect, merge, and generate an offline research desk. Python 3.10+."""
from __future__ import annotations
import argparse, hashlib, json, os, re, sys, webbrowser
from contextlib import contextmanager
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
import digest as curated
import community
import sourcecenter,modelcenter
import feeds, scoring, weekly, summarizer, pulse, markets

ROOT=feeds.ROOT
DATA=ROOT/'data'
STATE=DATA/'state.json'
DASH=ROOT/'ai-radar.html'
DESKTOP=ROOT/'desktop'
TZ=feeds.TZ
TOPICS={
    '智能体':r'agent(?:s|ic)?\b|tool.use|tool.call|智能体|智能體|AI代理|多代理|mcp\b|openclaw|browser.use|autogen|langgraph',
    '推理部署':r'kv[ -]?cache|quantiz|vllm|gguf|llama\.cpp|ollama|sglang|turboquant|edge ai|on.device|speculative decod|inference|prefill|low.precision|吞吐|推理引擎|推理框架|本地部署|端侧|显存|量化|算力|算力芯片|gpu\b|cuda|tensorrt|deepEP|mlx\b',
    '多模态':r'visual|video|image|vision|multi.modal|multimodal|audio|music|diffusion|voice|speech|text.to.|3d\b|comfyui|tts\b|图像|图片|绘图|多模态|视频|语音|音乐|视觉|音频|生成图|文生图|可灵|sora\b',
    'AI 编程':r'programming|software engineering|codex|copilot|\bcode\b|coding|gemini.cli|swe.bench|cursor|developer tools|编程|写代码|代码|程序员|开发工具|软件工程|代码审查',
    '检索文档':r'\brag\b|retriev|embedding|vector database|knowledge.graph|document|ocr\b|rerank|milvus|ragflow|qdrant|mineru|pdf\b|知识库|知识图谱|文档|检索|向量|表格|搜索引擎',
    '机器人':r'robot|embodied|humanoid|self.driving|autonomous driving|physical ai|world.model|robotic manipulation|机器人|具身|自动驾驶|世界模型|无人驾驶|智驾',
    '评测安全':r'bench(mark)?|evalua|evaluating|fairness|safety|alignment|guardrail|reliab|robust|hallucin|评测|测评|安全|幻觉|对齐|基准|可靠',
    '模型训练':r'distill|pretrain|pre.train|post.train|finetun|fine.tun|reinforcement learning|reward model|architectur|transformer|attention|optimizer|distillation|rlhf|训练|强化学习|预训练|微调|蒸馏|架构|注意力',
    '企业与政策':r'监管|融资|收购|定价|估值|上市|法规|政策|裁员|合规|签约|商业化|财报|\bIPO\b|startup|acquisition|funding|revenue|governance|regulation|legislat|investment|public policy|\bvaluation|layoff|partnership',
}
TAGS=[(k,re.compile(v,re.I)) for k,v in TOPICS.items()]
PICKS={'2612.40097':'智能体','2612.40067':'推理部署','2612.39960':'检索文档','2612.40054':'AI 编程'}
def classify(r):
    if r.get('channel'):return [r['channel']]
    title=r['title'];summary=r['desc'][:165]
    keys=[k for k,p in TAGS if p.search(title)]
    if not keys:keys=[k for k,p in TAGS if p.search(summary)]
    for code,topic in PICKS.items():
        if r['url'].endswith('/'+code) and topic not in keys:keys.insert(0,topic)
    if r['kind']=='产业' and '企业与政策' not in keys:keys.append('企业与政策')
    return keys[:4] or ['综合动态']

def compact(o):
    return json.dumps(o,ensure_ascii=False,separators=(',',':'))

def output(dest,content):
    # Resolve the existing directory once. A Windows profile junction can span volumes.
    path=Path(dest).parent.resolve()/Path(dest).name
    path.parent.mkdir(exist_ok=True,parents=True)
    tmp=path.with_name(path.name+'.'+str(os.getpid())+'.tmp')
    tmp.write_text(content,encoding='utf-8',newline='\n')
    os.replace(tmp,path)
    return path

def write_preview(destination,content):
    # Return the physical path used for the write. A display client that checks
    # each ancestor with lstat rejects a junction even when normal reads succeed.
    actual=output(destination,content).resolve(strict=True)
    if not actual.is_file() or actual.read_bytes()!=content.encode('utf-8'):
        raise OSError('会话预览写入后校验未通过')
    return {'path':actual.as_posix(),'mode':'wide'}

def load(path,default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default

def normalized(url):
    bits=urlsplit(url)
    m=re.search(r'(?:arxiv\.org/(?:abs|html|pdf)/|huggingface\.co/papers/|doi\.org/10\.48550/arxiv\.)(\d{4}\.\d{4,5})',url,re.I)
    if m:return 'arxiv:'+m[1]
    return (bits.netloc.lower().removeprefix('www.')+bits.path.rstrip('/')+('?'+bits.query if bits.query else '')+('#'+bits.fragment if bits.fragment else ''))

def archive_rows(old,sources,now):
    cutoff=feeds.fmt(now-timedelta(days=30))
    archive={k:r for k,r in old.items() if r['time']>=cutoff and r['source'] in sources and
             sources[r['source']]['mode']!='starboard' and
             (sources[r['source']]['mode']!='release' or feeds.relevant(sources[r['source']],r['title']))}
    new=0
    for name,s in sources.items():
        # The cumulative ranking is a current catalog. Even a dormant repo with no
        # push in 30 days belongs on it. Only retain the latest confirmed 100.
        catalog=s['mode']=='starboard'
        if s['status'] in ('error','paused') and not catalog:continue
        for item in s.get('rows',[]):
            if s['mode']=='release' and not feeds.relevant(s,item['title']):continue
            if item['time']<cutoff and not catalog:continue
            key=name+'|'+item['url']
            row=dict(item,source=name)
            if s.get('channel'):row.update(channel=s['channel'],kind='文章')
            if key in archive and row['label'].endswith('约'):row['time']=min(archive[key]['time'],row['time'])
            if key not in old:new+=1
            archive[key]=row
    return archive,new

def dedup(archive,sources):
    # Only merge matching permalinks, explicit paper identifiers or long identical headlines.
    # Subject similarity is deliberately not an event key.
    by_url={};by_title={};merged=[]
    rank={'arxiv':0,'release':0,'papers':1,'github':1,'hub':1,'trending':1,'starboard':2,'hn':4,'newsrss':5,'index':5}
    for r in sorted(archive.values(),key=lambda r:(bool(r.get('channel')),rank.get(sources[r['source']]['mode'],2),r.get('trend',{}).get('period','weekly')!='weekly',r['time'])):
        link=normalized(r['url'])
        title=r['title']
        if r.get('channel')=='股票' and 'news.google.com' in r['url']:title=title.rsplit(' - ',1)[0]
        headline=re.sub(r'\W+','',title.casefold())
        merge_title=(len(headline)>=16 and r['kind'] not in ('模型','项目') and not link.startswith('arxiv:'))
        j=by_url.get(link)
        if j is None and merge_title:j=by_title.get(headline)
        if j is None:
            j=len(merged)
            merged.append(dict(r,uid=hashlib.sha256(link.encode()).hexdigest()[:16],refs=[],tags=classify(r)))
        ref=[r['source'],r['url']]
        out=merged[j]
        if r.get('channel') and r['channel'] not in out['tags']:out['tags'].append(r['channel'])
        if ref not in out['refs']:out['refs'].append(ref)
        if not out['desc'] and r['desc'] and sources[r['source']]['mode'] not in ('newsrss','index','hn'):out['desc']=r['desc']
        by_url[link]=j
        if merge_title:by_title[headline]=j
    return sorted(merged,key=lambda a:a['time'],reverse=True)

def assign_sections(items,sources):
    for r in items:
        # Keep all channel memberships on a merged URL, including AI / GitHub.
        channels=[]
        for name,_ in r['refs']:
            src=sources[name]
            key=src.get('channel') or ('GitHub' if src['mode'] in ('release','github','trending','starboard','ghactivity') else 'AI')
            if key not in channels:channels.append(key)
        r['sections']=channels

def make_daily(items,now):
    """One lead per channel. Rank within each channel instead of by raw feed volume."""
    leads=[];seen=set()
    for channel in (*feeds.CHANNELS,'AI','GitHub'):
        def value(r):
            hours=max(0,(now-feeds.stamp(r['time'])).total_seconds()/3600)
            return (r['score']-min(hours,720)*.14+6*bool(re.search('[一-龥]',r['title']))+
                    4*bool(r['desc'])-15*bool(r.get('starboard'))-6*('原媒体 ·' in r['desc'])-
                    25*bool(re.search(r'征稿|招聘|特刊|抽奖|广告位|ciflow/|call for papers',r['title'],re.I)),r['time'])
        for horizon in (1,7,30):
            recent=feeds.fmt(now-timedelta(days=horizon))
            matches=[r for r in items if r['time']>=recent and r['uid'] not in seen and channel in r['sections']]
            if matches:
                lead=max(matches,key=value)
                leads.append(dict(channel=channel,uid=lead['uid']))
                seen.add(lead['uid'])
                break
    return leads

def build_payload(sources,archive,now,*,generate=False,market=None,progress=None,chinese=False):
    items=dedup(archive,sources)
    assign_sections(items,sources)
    if progress is not None:progress('score',0,len(items))
    ratings=scoring.rate(items,sources,now)
    if progress is not None:progress('score',len(items),len(items))
    digest=summarizer.enrich(items,limit=None if generate and not chinese else 0,progress=progress)
    if chinese and generate:
        import chinese_reader
        try:
            result=chinese_reader.enrich(items,progress=progress)
            digest.update(generated=result['generated'],covered=sum(bool(i.get('intro')) for i in items),
                          error='部分文章未能翻译' if result['failed'] else '')
            if modelcenter.load()['summary']=='off':digest['error']='已关闭生成，只使用现有中文内容'
        except (OSError,ValueError,RuntimeError) as error:
            digest['error']='本地中文编译未完成 · '+type(error).__name__
    # Input records with identical content share the same published score.
    ratings['raw']=sum(len(r['refs']) for r in items)
    if ratings['raw']!=len(archive):raise ValueError('评分未覆盖所有来源记录')
    wk=feeds.fmt(now-timedelta(days=7))
    week=[i for i in items if i['time']>=wk]
    stats=[];active=set()
    for name,s in sources.items():
        successful=s['status'] not in ('error','paused')
        n=sum(x['time']>=wk for x in s['rows']) if successful else 0
        host=urlsplit(s['url']).hostname.removeprefix('www.')
        if n:active.add(host)
        stats.append(dict(name=name,url=s['url'],group=s['group'],mode=s['mode'],host=host,status=s['status'],count=n,latest=s.get('latest'),success=s.get('success'),error=s.get('error',''),read=s.get('seen',0)))
        if s.get('channel'):stats[-1].update(channel=s['channel'],custom=bool(s.get('custom')))
    direct={s['host'] for s in stats if s['count'] and s['mode'] not in ('newsrss','index')}
    day=feeds.fmt(now-timedelta(days=1))
    month=feeds.fmt(now-timedelta(days=30))
    summary=dict(total=sum(s['status']!='paused' for s in stats),paused=sum(s['status']=='paused' for s in stats),
                 ok=sum(s['status'] not in ('error','paused') for s in stats),active=sum(bool(s['count']) for s in stats),
                 hosts=len(active),directHosts=len(direct),week=len(week),day=sum(i['time']>=day for i in items),
                 month=sum(i['time']>=month for i in items),merged=len(archive)-len(items),
                 types=dict(Counter(i['kind'] for i in week)),zh=sum(bool(re.search('[\u4e00-\u9fff]',i['title'])) for i in week))
    counts={tag:dict(Counter(x['kind'] for x in week if tag in x['tags'])) for tag in TOPICS}
    summary.update(scored=ratings['total'],ai=ratings['ai'],priority=sum(r['score']>=70 for r in week))
    summary.update(daily=make_daily(items,now),channels={k:sum(k in r['sections'] for r in week) for k in (*feeds.CHANNELS,'AI','GitHub')})
    github=weekly.build(sources,items,now,load(DATA/'github-weeks.json',[]))
    activity=pulse.analyze(items,now)
    if market is None:market=load(DATA/'markets.json',{'rows':[],'stale':True})
    return dict(asOf=feeds.fmt(now),summary=summary,counts=counts,sources=stats,items=items,
                catalog=sourcecenter.catalog(now),modelPlan=modelcenter.load(),
                aiSummary=digest,digest=curated.build(items,now),community=load(DATA/'community.json',{}),pulse=activity,market=market,
                scoring=ratings,schedule={'active':False,'mode':'manual'},github=github,inline=False)

def excerpt(text,limit=155):
    if len(text)<=limit:return text
    part=text[:limit].rstrip()
    if re.search('[A-Za-z0-9]$',part) and re.match('[A-Za-z0-9]',text[limit:]):
        part=part.rsplit(' ',1)[0]
    return part.rstrip(' ,，、;；:：')+'…'

def commercial(r):
    return bool(feeds.BUSINESS.search(r['title']) or re.search(r'成本|采购|涨价|商业化|创业|初创|企业服务|芯片投资|commercial|enterprise|startup|million|growth|investor|market share',r['title'],re.I))

def inline_data(payload):
    # A bounded sample per topic and kind keeps the chat view readable. Full history stays local.
    wk=feeds.fmt(feeds.stamp(payload['asOf'])-timedelta(days=7))
    chosen={}
    activity=pulse.compact(payload['pulse'])
    related={uid for win in ('day','week') for key in ('terms','industries') for row in activity[win][key] for uid in row['uids']}
    for r in payload['items']:
        if r['uid'] in related:chosen[r['uid']]=dict(r,desc=excerpt(r['desc']),refs=r['refs'][:3])
    pool=sorted((r for r in payload['items'] if r['time']>=wk),key=lambda r:-r['score'])
    leads={p['uid'] for p in payload['summary']['daily']}
    for row in payload['items']:
        if row['uid'] in leads:chosen[row['uid']]=row
    for channel in feeds.CHANNELS:
        rows=[r for r in pool if channel in r['sections']]
        for r in rows[:10]+sorted(rows,key=lambda r:r['time'],reverse=True)[:8]:
            chosen[r['uid']]=r
    for row in pool:
        if row['url'].split('/')[-1] in PICKS:chosen[row['uid']]=row
    for row in pool[:12]:chosen[row['uid']]=row
    for tag in list(TOPICS)+['综合动态']:
        for kind in ['论文','项目','模型','技术','新闻','产业']:
            seen=set()
            for item in pool:
                if tag not in item['tags'] or item['kind']!=kind or item['source'] in seen:continue
                seen.add(item['source'])
                x=dict(item,desc=excerpt(item['desc']),refs=item['refs'][:3])
                chosen[x['uid']]=x
                if len(seen)>=3:break
    github=dict(payload['github'],daily=None,monthly=None,weeks=payload['github']['weeks'][:1])
    active_ids={r['uid'] for w in github['weeks'] for r in w['rows']}
    for row in pool:
        if row['uid'] in active_ids:chosen[row['uid']]=row
    return dict(payload,digest=None,community={},catalog=None,modelPlan=None,inline=True,github=github,pulse=activity,items=sorted(chosen.values(),key=lambda r:r['time'],reverse=True))

def desktop_asset(name):
    folder = Path(name).suffix.lstrip('.')
    return (DESKTOP / folder / name).read_text(encoding='utf-8')

def render(payload):
    template=(DESKTOP/'desk.html').read_text(encoding='utf-8')
    for part in ('inbox.css','inbox.js','pulse.js','pulse.css','market.js','market.css','githubplus.css','githubplus.js'):
        marker='/*'+part+'*/'
        if marker in template:template=template.replace(marker,desktop_asset(part))
    for part in ('research.css','research.js','digest.css','digest.js','qa.css','qa.js',
                 'settings.js','settings.css','sourcecenter.js','sourcecenter.css',
                 'tracking.js','tracking.css','knowledge.js','knowledge.css'):
        replacement=desktop_asset(part) if not payload['inline'] else ('const investigations=null;' if part=='research.js' else '')
        template=template.replace('/*'+part+'*/',replacement)
    assert template.count('/*RADAR_PAYLOAD*/')==1 and template.rstrip().endswith('</script>')
    data=compact(payload).replace('&',r'\u0026').replace('<',r'\u003c').replace('>',r'\u003e').replace('\u2028',r'\u2028').replace('\u2029',r'\u2029')
    # Keep quoted headline characters as Unicode escapes inside the inline payload.
    data=re.sub(r'(?<!\\)\\"',lambda _:r'\u0022',data)
    fragment=template.replace('/*RADAR_PAYLOAD*/',data)
    if payload['inline']:
        if len(fragment.encode())>990000:raise ValueError('会话预览超过 990 KB')
        return fragment
    header=(DESKTOP/'shell.html').read_text(encoding='utf-8')
    controls=(DESKTOP/'manual-update.html').read_text(encoding='utf-8')
    return header.replace('<!--MANUAL-UPDATE-->',controls).replace('<!--DESK-->',fragment)

def daily_brief(payload):
    by_id={r['uid']:r for r in payload['items']}
    out=['# 信息雷达 · 今日速览','',payload['asOf'][:16].replace('T',' ')+' 北京时间更新。每个频道优先选取近 24 小时的内容，没有新稿时列出近期选读。','']
    for pick in payload['summary']['daily']:
        r=by_id[pick['uid']]
        title=re.sub(r'[\[\]<>*`\\]','',r['title'])
        link=r['url'].replace('<','%3C').replace('>','%3E').replace(' ','%20')
        summary=re.sub(r'[\[\]<>*`\\]','',r.get('intro') or excerpt(r['desc']))
        out.extend(['## '+pick['channel'], '', f"[{title}](<{link}>)", '',
                    f"{r['source']} · {r['time'][5:16].replace('T',' ')} · {r['score']} 分",''])
        if summary:out.extend([summary,''])
    return '\n'.join(out)

def brief(payload):
    out=['# 信息雷达 · 本周简报','',payload['asOf'][:16].replace('T',' ')+' 北京时间更新。下列条目按主题选取，点击标题查看原文。','']
    wk=feeds.fmt(feeds.stamp(payload['asOf'])-timedelta(days=7))
    week=[i for i in payload['items'] if i['time']>=wk]
    counts=payload['summary']
    out+=['近 7 天收录 '+str(len(week))+' 条。'+str(counts['active'])+' 个入口在本轮提供近期内容。','',
          '## 优先阅读','',
          '分数反映阅读优先级，依据主题相关性、实用线索、资料依据、信息增量和时效计算。评分方式为 '+payload['scoring']['method']+'。','']
    def entry(item):
        title=re.sub(r'[\[\]<>*]','',item['title'])
        href=item['url'].replace('<','%3C').replace('>','%3E').replace(' ','%20')
        return f"- **{item['score']} 分** · {item['kind']} · [{title}](<{href}>)　{item['source']} · {item['time'][5:10]}"
    ranked=sorted(week,key=lambda item:-item['score'])
    for channel in feeds.CHANNELS:
        shortlist=[];seen=set()
        for item in ranked:
            if channel not in item['sections'] or item['source'] in seen:continue
            seen.add(item['source']);shortlist.append(entry(item))
            if len(shortlist)==3:break
        if shortlist:out+=['### '+channel,'',*shortlist,'']
    out+=['### AI 与开源','']
    for category in ['论文','项目','技术','模型','新闻','产业']:
        choice=next((i for i in ranked if i['kind']==category),None)
        if choice:out.append(entry(choice))
    out.append('')
    out+=weekly.digest(payload['github'])+weekly.total_digest(payload['github'])
    used=set()
    for tag in TOPICS:
        choices=[]
        for k in ['论文','项目','技术','模型','新闻','产业']:
            picks=[i for i in week if tag in i['tags'] and i['kind']==k and i['uid'] not in used]
            if picks:
                a=max(picks,key=lambda r:r['score'])
                used.add(a['uid'])
                choices.append(entry(a))
        if choices:out+=['## '+tag,'']+choices+['']
    return '\n'.join(out)

def publish(payload,fragment=None):
    html=render(payload)
    if fragment:preview=render(inline_data(payload))
    output(DATA/'items.json',compact(payload['items']))
    output(DATA/'markets.json',compact(payload['market']))
    if 'community' in payload:output(DATA/'community.json',compact(payload['community']))
    mapping=[dict(source=name,url=link,uid=x['uid'],score=x['score'],method=x['rating']['method'])
             for x in payload['items'] for name,link in x['refs']]
    output(DATA/'ratings.json',compact(mapping))
    board=payload['github']
    if board['weeks'] and not board['stale']:
        output(DATA/'github-weeks.json',compact(board['weeks']))
    output(ROOT/'GitHub周榜.md','\n'.join(weekly.digest(board,full=True)))
    output(ROOT/'GitHub总榜.md','\n'.join(weekly.total_digest(board,full=True)))
    output(DATA/'status.json',json.dumps({k:v for k,v in payload.items() if k!='items'},ensure_ascii=False,indent=2))
    output(ROOT/'本周简报.md',brief(payload))
    output(ROOT/'今日速览.md',daily_brief(payload))
    output(DASH,html)
    result=dict(payload['summary'],summaries=payload['aiSummary'])
    if fragment:result['visualization']=write_preview(fragment,preview)
    print(json.dumps(result,ensure_ascii=False))

def refresh(args,progress=None):
    """Process one update. All progress notifications run on the calling thread."""
    def result(payload,new):
        return dict(asOf=state['asOf'],new=new,ok=payload['summary']['ok'],total=payload['summary']['total'],
                    covered=payload['aiSummary']['covered'],items=len(payload['items']))

    state=load(STATE,{'sources':{},'archive':{}})
    if args.build:
        if not state.get('asOf'):raise ValueError('首次运行需要先采集')
        payload=build_payload(state['sources'],state['archive'],feeds.stamp(state['asOf']),generate=args.summarize,progress=progress)
        if progress is not None:progress('publish',0,1)
        publish(payload,args.fragment)
        if progress is not None:progress('publish',1,1)
        return result(payload,0)
    if args.snapshot:
        sources=load(Path(args.snapshot),{})
        if not sources:raise ValueError('快照为空')
        if progress is not None:progress('sources',len(sources),len(sources))
        now=max(feeds.stamp(r['attempted']) for r in sources.values())
    else:
        start=datetime.now(TZ)
        enabled=feeds.load_sources(start)
        if not enabled:raise RuntimeError('全部来源已暂停，请先在信息源管理中恢复订阅。')
        sources=feeds.collect(enabled,state['sources'],start,progress=progress)
        now=datetime.now(TZ)
    if not any(s['status']!='error' and s['rows'] for s in sources.values()):
        output(DATA/'last-error.json',compact(dict(asOf=feeds.fmt(now),errors={n:s['error'] for n,s in sources.items()})))
        raise RuntimeError('本轮未获得可用条目，保留已有结果。请查看 data/last-error.json')
    prior=state['archive']
    if not args.snapshot:
        sources=sourcecenter.retain_disabled(sources,state['sources'],now)
        changed={k for k,s in sources.items() if s.get('custom') and k in state['sources']
                 and state['sources'][k].get('url')!=s['url']}
        if changed:prior={k:v for k,v in prior.items() if v.get('source') not in changed}
    archive,new=archive_rows(prior,sources,now)
    market=load(DATA/'markets.json',None)
    if not args.snapshot:
        if progress is not None:progress('market',0,1)
        market=markets.collect(market,now)
        if progress is not None:progress('market',1,1)
    payload=build_payload(sources,archive,now,market=market,generate=not args.snapshot or args.summarize,progress=progress,
                          chinese=getattr(args,'chinese',False))
    if not args.snapshot:
        try:payload['community']=community.collect(sources,payload.get('community',{}),now)
        except (OSError,LookupError,ValueError,TypeError,RuntimeError):pass
    state=dict(asOf=feeds.fmt(now),sources=sources,archive=archive)
    if progress is not None:progress('publish',0,1)
    publish(payload,args.fragment)
    output(STATE,compact(state))
    with (DATA/'runs.jsonl').open('a',encoding='utf-8') as f:
        f.write(compact(dict(asOf=state['asOf'],addedBeforeMerge=new,trigger='手动',
                             **payload['summary'],engine=payload['scoring']['method'],newVectors=payload['scoring']['encoded'],
                             summarized=payload['aiSummary']['covered']))+'\n')
    if progress is not None:progress('publish',1,1)
    return result(payload,new)

@contextmanager
def single_writer():
    """Prevent a double click from starting two simultaneous updates."""
    DATA.mkdir(exist_ok=True,parents=True)
    with (DATA/'refresh.lock').open('a+b') as guard:
        if not guard.tell():guard.write(b'0');guard.flush()
        guard.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True

def run_once(args):
    with single_writer() as acquired:
        if not acquired:
            print('已有一轮采集在运行，跳过重复请求。')
            return
        def notify(stage, at, total):
            print('RADAR', stage, at, total, flush=True)
        refresh(args, progress=notify if getattr(args, 'progress', False) else None)

def main(argv=None):
    parser=argparse.ArgumentParser(description='信息雷达 · 手动采集一次，处理完毕后退出',allow_abbrev=False)
    parser.add_argument('--build',action='store_true',help='使用本地缓存生成')
    parser.add_argument('--summarize',action='store_true',help='用本地大模型补齐尚未生成的中文摘要')
    parser.add_argument('--snapshot',type=Path,help='从保存的采集结果生成')
    parser.add_argument('--fragment',type=Path,help='生成精简会话预览，在结果的 visualization 字段返回校验过的实际读取路径')
    parser.add_argument('--open',action='store_true',help='用默认浏览器打开一次')
    parser.add_argument('--progress',action='store_true',help='输出本地工作台进度')
    parser.add_argument('--chinese',action='store_true',help='优先为网页生成中文标题和摘要')
    args=parser.parse_args(argv)
    run_once(args)
    if args.open and DASH.exists():webbrowser.open(DASH.as_uri())

if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(errors='replace')
    main()
