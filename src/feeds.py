"""Read public feeds only. No cookies, no secrets, no article crawling."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl, urlencode
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener
from urllib.error import HTTPError, URLError
from xml.etree import ElementTree as ET
import gzip, io, json, os, re, ssl, subprocess, threading, time

ROOT = Path(__file__).resolve().parents[1]
TZ = timezone(timedelta(hours=8))
UA = 'AI-Radar/1.1 (personal RSS reader; metadata only)'
LIMIT = 14 * 1024 * 1024
AI = re.compile(r'(?<![a-z])(?:ai|ais|ml|genai|agi|llms?|rag|mcp|gpts?|npu|vla|vlm|aigc|mlx|gpus?|transformers?|agents?|agentic|openai|chatgpt|codex|grok|claude|xai|anthropic|gemini|deepmind|gpt|deepseek|mistral|qwen|kimi|llama|copilot|midjourney|sora|runway|openclaw|ollama|comfyui|langchain|pytorch|hugging\s*face|vllm|diffusion|perplexity|cursor|nvidia|waymo)(?![a-z])|artificial intelligence|deep learning|machine learning|large language|reinforcement learning|neural net|image generation|robotics?|world models?|multimodal|人工智能|机器学习|深度学习|大语言模型|大模型|智能体|智能驾驶|人形机器人|具身智能|文生图|文生视频|推理引擎|英伟达|通义千问|大语言模型|计算机视觉|生成式|千问|百川智能|豆包|智谱|月之暗面|大模型|多模态|硅基流动|阶跃星辰|深度求索|大模型|讯飞星火|可灵|混元|文心一言|训练集|神经网络|具身模型|自动驾驶|智能算力|向量数据库|强化学习|端侧模型|模型推理|视觉模型|模型训练|MiniMax|稀宇科技',re.I)
BUSINESS = re.compile(r'融资|收购|上市|估值|利润|营收|财报|订单|定价|签约|监管|法案|裁员|投融资|\b(ipo|revenue|acqui\w+|funding|partnership|valuation|layoffs|raises?|acquisition|regulat\w+|lawsuit|price cut|pricing|billion dollar)\b',re.I)
TRACK = re.compile(r'^(utm_.+|fbclid|gclid|mc_cid|mc_eid|ref_src|spm|igshid|mkt_tok|guccounter)$',re.I)
REGIONAL = re.compile(r'人工智慧|機器學習|生成式|智慧眼鏡|語言模型|機器人|人工知能|生成ＡＩ|世界模型|算力中心|智能芯片|A\.I\.|인공지능|생성형|알파고|자율주행|로봇|人工智能|智算|词元|机器视觉|问答模型|大模型|超大模型|Opus 5|具身|机器人|代码智能|AI芯片|AI手机|推理框架|模型权重|自動運転|大規模言語|生成モデル|データセンター|ChatGPT|xAI|OpenAI|Hunyuan|AI算力|Transformer|LLM|集群算力|基座模型',re.I)

def relevant(s,title):
    if s['mode']=='index':
        name=s.get('name','')
        if name.startswith('Bluesky') and not re.search(r'\b(?:llms?|open\s+source|models?)\b|大模型|开源',title,re.I):return False
        if name.startswith('Reddit') and (re.fullmatch(r'[ru]/[\w.-]+',title,re.I) or title.casefold() in {'command line interfaces','linux, gnu/linux, free software...'}):return False
        if name.startswith('X ·') and title.startswith('@') and len(re.sub(r'^(?:@\w+\s*)+','',title).strip())<12:return False
    if s['mode']=='newsrss':return bool(AI.search(title) or REGIONAL.search(title))
    if s['mode']=='release' and re.search(r' · (?:ciflow/|trunk/|viable/|nightly[-/]|dev-\d{8}|test/)',title,re.I):return False
    return True
def fmt(t): return t.astimezone(TZ).isoformat(timespec='seconds')

CHANNELS=('科技','商业','产品设计','科学','学习','股票')

def builtin_sources(now):
    spec=json.loads((ROOT/'config'/'sources.json').read_text(encoding='utf-8-sig'))
    groups=spec['groups']
    languages={'CN':'zh-Hans','US':'en','GB':'en','IN':'en','JP':'ja','KR':'ko'}
    groups['区域新闻索引']=[]
    for name,kind,q,region in spec['news_queries']:
        lang=languages[region]
        params=dict(q=f'({q}) when:7d',hl='zh-CN' if region=='CN' else lang,gl=region,ceid=region+':'+lang)
        groups['区域新闻索引'].append(['Google 新闻 · '+name,kind,'https://news.google.com/rss/search?'+urlencode(params),'newsrss'])
    groups['GitHub 新项目']=[
        ['GitHub · '+topic,'项目','https://api.github.com/search/repositories?q=topic:'+topic+'+created:>={month}+stars:>=10+fork:false+archived:false&sort=stars&order=desc&per_page=35','github']
        for topic in spec['github_discovery']]
    groups['GitHub 版本']=[[repo,'项目',f'https://github.com/{repo}/releases.atom','release'] for repo in spec['github_releases']]
    sources=[]
    for group,entries in groups.items():
        for name,kind,url,*m in entries:
            if kind not in ('论文','项目','技术','新闻','产业','模型'):raise ValueError('不支持的资料类型 '+kind)
            if m and m[0] not in ('feed','arxiv','filter','newsrss','anthropic','deepseek','aibase','hub','papers','works','github','hn','release','trending','starboard'):raise ValueError('未知解析方式 '+m[0])
            url=url.format(today=str(now.date()),week=str(now.date()-timedelta(days=7)),month=str(now.date()-timedelta(days=29))).replace('>','%3E')
            if urlsplit(url).scheme!='https' or not urlsplit(url).hostname:raise ValueError('无效地址 '+url)
            sources.append(dict(name=name,kind=kind,group=group,url=url,mode=m[0] if m else 'feed'))
    for catalog in (ROOT/'config'/'channels.json',ROOT/'config'/'stocks.json'):
        if not catalog.exists():continue
        groups=json.loads(catalog.read_text(encoding='utf-8-sig'))
        for channel,entries in groups.items():
            if channel not in CHANNELS:raise ValueError('不支持的个人频道 '+channel)
            for name,url in entries:
                if urlsplit(url).scheme!='https' or not urlsplit(url).hostname:raise ValueError('无效地址 '+url)
                sources.append(dict(name=name,kind='文章',group=channel,channel=channel,url=url,mode='feed'))
    extra=ROOT/'config'/'horizon_sources.json'
    if extra.is_file():
        from horizon_sources import catalog
        sources.extend(catalog(extra,now,include_disabled=True))
    for key in ('name','url'):
        if len({s[key] for s in sources})!=len(sources):raise ValueError('重复来源 '+key)
    return sources


def configured_sources(builtins,flags,entries):
    """Join a validated local configuration to the public catalog by stable name."""
    from subscriptions import check_entry
    sources=[]
    for base in builtins:
        source=base.copy()
        default_enabled=not source.pop('disabled',False)
        if not flags.get(source['name'],default_enabled):
            source['disabled']=True
        sources.append(source)
    for entry in entries:
        check_entry(entry,builtins)
        channel=entry['channel']
        item=dict(name=entry['name'],kind='文章',group=channel,channel=channel,url=entry['url'],mode='feed',custom=True)
        if not entry['enabled']:item['disabled']=True
        sources.append(item)
    return sources


def load_sources(now,include_custom=True,*,include_disabled=False):
    from subscriptions import read_settings
    flags,entries=read_settings(ROOT/'data'/'subscriptions.json')
    sources=configured_sources(builtin_sources(now),flags,entries if include_custom else [])
    return sources if include_disabled else [s for s in sources if not s.get('disabled')]

def clean(v):
    s=re.sub(r'<(?:script|style)\b[^>]*>.*?</(?:script|style)>',' ',str(v or '')[:50000],flags=re.S|re.I)
    s=re.sub(r'<[/!?a-zA-Z][^>]{0,4000}>',' ',s)
    return ' '.join(re.sub('[\u200b\ufeff\u202a-\u202e]','',unescape(s)).split())

def safe_url(url,base=''):
    if not url:return ''
    try:
        v=urlsplit(urljoin(base,unescape(url).strip()))
        if v.scheme not in ('http','https') or not v.hostname or v.username or v.password or re.search(r'[\s<>"\\\x00-\x1f]',v.netloc):return ''
        q=urlencode([(k,val) for k,val in parse_qsl(v.query,keep_blank_values=True) if not TRACK.match(k)])
        path=v.path
        if v.hostname in ('arxiv.org','www.arxiv.org','export.arxiv.org'):
            x=re.match(r'^/(?:abs|pdf|html)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?/?$',path)
            if x:return 'https://arxiv.org/abs/'+x[1]
        return urlunsplit((v.scheme,v.netloc.lower(),path,q,v.fragment if 'deepseek.com' in v.netloc else ''))
    except (ValueError,UnicodeError):return ''

def stamp(v,zone=TZ):
    if not v:return None
    if isinstance(v,datetime):dt=v
    else:
        v=' '.join(str(v).split())
        try:dt=datetime.fromisoformat(v.replace('Z','+00:00'))
        except ValueError:
            try:dt=parsedate_to_datetime(v)
            except (ValueError,TypeError,OverflowError):
                for pattern in ['%b %d, %Y','%B %d, %Y','%Y/%m/%d %H:%M:%S','%Y-%m-%d %H:%M:%S %z']:
                    try:dt=datetime.strptime(v,pattern);break
                    except ValueError:pass
                else:return None
    if dt.tzinfo is None:dt=dt.replace(tzinfo=zone)
    return dt.astimezone(TZ)

def field(node,*keys):
    for key in keys:
        for child in node:
            if child.tag.rsplit('}',1)[-1].lower()!=key:continue
            if key=='link' and child.get('rel','alternate') not in ('alternate',''):continue
            val=child.get('href') if key=='link' and child.get('href') else ''.join(child.itertext()).strip()
            if val:return val
    return ''

def xml_rows(blob,s):
    if re.search(rb'<!ENTITY',blob,re.I):raise ValueError('含非必要实体声明')
    if re.match(rb'\s*<(?:!doctype\s+)?html',blob,re.I):raise ValueError('订阅地址返回了 HTML')
    root=ET.fromstring(blob.lstrip(b'\xef\xbb\xbf \r\n\t'))
    if root.tag.rsplit('}',1)[-1].lower() not in ('rss','rdf','feed'):raise ValueError('返回的不是 RSS 或 Atom')
    for n in root.iter():
        if n.tag.rsplit('}',1)[-1].lower() not in ('entry','item'):continue
        title=field(n,'title')
        date=field(n,'pubdate','published','date','updated','issued')
        link=field(n,'link') or field(n,'guid','id')
        desc=field(n,'description','summary','content','encoded')
        label='发布' if field(n,'pubdate','published','date') else '更新'
        if not date and 'tech.meituan.com/' in link:
            match=re.search(r'/(\d{4}/\d\d/\d\d)/',link)
            if match:date=match[1].replace('/','-');label='网址标注'
        if s.get('name')=='InfoQ 中文' and date.endswith(' GMT'):
            # The channel clock and item times are CST marked as GMT.
            date=date[:-4]+' +0800'; label='发布（校正）'
        if s.get('mode') in ('newsrss','index'):
            media=field(n,'source')
            if media and title.endswith(' - '+media):title=title[:-3-len(media)]
            desc='原媒体 · '+media if media else ''
        if s['mode']=='release':
            title=s['name'].split('/')[-1]+' · '+title
            label='版本发布' if field(n,'published') else '版本更新'
        if s['mode']=='arxiv':
            change=field(n,'announce_type')
            if 'replace' in change:continue
            desc=re.sub(r'^arXiv:.*?Abstract:\s*','',desc,count=1,flags=re.S)
            label='论文公告'
        yield (title,link,date,desc,label)

def json_rows(data,s):
    m=s['mode']
    if m=='papers':
        for a in data:
            p=a.get('paper') or {}; pid=p.get('id','')
            if not re.fullmatch(r'\d{4}\.\d{4,5}',pid):continue
            yield (a.get('title') or p.get('title'),'https://huggingface.co/papers/'+pid,p.get('publishedAt') or a.get('publishedAt'),a.get('summary') or p.get('summary'),'论文发表')
    elif m=='hub':
        segment=s['url'].split('/api/')[1].split('?')[0]
        for a in data:
            if not a.get('id') or a.get('private'):continue
            link='https://huggingface.co/'+('' if segment=='models' else segment+'/')+a['id']
            detail=' · '.join(str(x) for x in [a.get('pipeline_tag'),a.get('library_name'),a.get('sdk'),str(a.get('likes',0))+' 个赞'] if x)
            yield (a['id'],link,a.get('createdAt'),detail,{'datasets':'数据集创建','models':'模型创建','spaces':'应用创建'}[segment])
    elif m=='github':
        for a in data['items']:
            detail=' · '.join(x for x in ['★ '+str(a.get('stargazers_count',0)),a.get('language'),a.get('description')] if x)
            yield (a['full_name'],a['html_url'],a['created_at'],detail,'仓库创建')
    elif m=='hn':
        for a in data['hits']:
            ident=str(a.get('objectID',''))
            if not re.fullmatch(r'[1-9][0-9]{0,19}',ident):continue
            points=a.get('points');comments=a.get('num_comments')
            points=max(0,points) if type(points) is int else 0
            comments=max(0,comments) if type(comments) is int else 0
            info=dict(hnId=ident,hnPoints=points,hnComments=comments)
            yield (a.get('title'),a.get('url') or 'https://news.ycombinator.com/item?id='+ident,a.get('created_at'),f'{points} 分 · {comments} 条评论','社区提交',info)
    elif m=='works':
        for a in data['results']:
            loc=a.get('primary_location') or {}
            yield (a['title'],a.get('doi') or loc.get('landing_page_url') or a['id'],a['publication_date'],(loc.get('source') or {}).get('display_name'),'论文发表')

def web_rows(text,s,now):
    m=s['mode']
    if m=='anthropic':
        groups=re.split(r'<time\b[^>]*>([^<]+)</time>',text)
        for date,block in zip(groups[1::2],groups[2::2]):
            a=re.search(r'<a\b[^>]*?href="([^"]+)"[^>]*>\s*<h[1-4][^>]*>(.*?)</h[1-4]>',block[:12000],re.S)
            if not a:a=re.search(r'<h[1-4][^>]*>\s*<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>',block[:12000],re.S)
            if a:yield (a[2],a[1],date,'','发布')
    elif m=='deepseek':
        for anchor,date,body in re.findall(r'<h2 [^>]*id="([^"]*?(\d{4}-\d\d-\d\d))".*?</h2>(.*?)(?=<h2 |</article>)',text,re.S):
            value=clean(body)
            yield ('DeepSeek · '+value[:60],s['url']+'#'+anchor,date,value[60:],'更新')
    elif m=='aibase':
        flat=text.replace(chr(92)+'"','"')
        times=dict(re.findall(r'"Id":\s*"?(\d{4,8})"?[,}](?:(?!"Id":).){0,30000}?"addtime":"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)"',flat,re.S))
        for href,block in re.findall(r'<a [^>]*href="(/(?:zh/)?news/\d+)"[^>]*>(.*?)</a>',text,re.S):
            title=re.search(r'<h3[^>]*>(.*?)</h3>',block,re.S)
            age=re.search(r'<span>(刚刚|刚才|\d+\s*(?:分钟|小时|天)前|\d{4}-\d\d-\d\d[^<]*)</span>',block)
            if not title or not age:continue
            date=age[1];delta=re.match(r'(\d+)\s*(分钟|小时|天)',date)
            if delta:date=now-timedelta(minutes=int(delta[1])*{'分钟':1,'小时':60,'天':1440}[delta[2]])
            elif date.startswith('刚'):date=now
            date=times.get(href.split('/')[-1],date)
            yield (title[1],href,date,clean(block[title.end():]),'发布时间约' if isinstance(date,datetime) else '发布')

def parse(blob,s,now):
    mode=s['mode']
    if mode=='trending':
        from weekly import parse_board
        rows=parse_board(blob,now,s.get('url',''))
        return rows,dict(seen=len(rows),dated=len(rows),filtered=0,latest=fmt(now))
    if mode=='starboard':
        from weekly import parse_total
        rows=parse_total(blob,now)
        return rows,dict(seen=len(rows),dated=len(rows),filtered=0,latest=max(r['time'] for r in rows))
    if mode in ('github','papers','hub','works','hn'):
        rows=json_rows(json.loads(blob),s)
    elif mode in ('anthropic','deepseek','aibase'):
        rows=web_rows(blob.decode('utf-8','replace'),s,now)
    elif mode in ('ghactivity','telegram','bluesky','mastodon','crossref','gdelt'):
        from horizon_sources import public_rows
        rows=public_rows(blob,s)
    else:rows=xml_rows(blob,s)
    result={};n=dated=skipped=0;latest=None
    for title,url,date,desc,label,*details in rows:
        n+=1
        dt=stamp(date)
        if not dt or dt>now+timedelta(minutes=1):continue
        dated+=1;latest=max(dt,latest or dt)
        if now-dt>timedelta(days=30):continue
        title=clean(title);url=safe_url(url,s['url'])
        if len(title)<3 or not url:continue
        if not relevant(s,title):skipped+=1;continue
        desc=clean(desc)
        if s.get('channel')=='股票' and 'news.google.com/' in s['url'] and title.replace(' - ',' ')==desc:desc=''
        if mode=='filter' and not (AI.search(title+' '+desc[:140]) or REGIONAL.search(title)):skipped+=1;continue
        if desc in ('点击查看原文>','点击查看原文','点击查看原文 >'):desc=''
        if mode=='hn' and s['kind']=='项目' and not AI.search(title):continue
        if mode=='arxiv' and '交互' in s['name'] and not (AI.search(title+' '+desc[:130]) or re.search(r'retrieval|machine learn|large language|language model|recommender|neural|multi-agent',title+' '+desc[:180],re.I)):continue
        k='文章' if s.get('channel') else s['kind']
        if k in ('技术','新闻','产业') and BUSINESS.search(title):k='产业'
        if k=='产业' and not BUSINESS.search(title) and s['name'] in ['36氪','TechCrunch · AI','虎嗅','钛媒体']:k='新闻'
        if len(desc)>240:desc=desc[:237].rstrip()+'…'
        if desc==title:desc=''
        if isinstance(date,str) and re.fullmatch(r'\d{4}-\d\d-\d\d|[A-Za-z]+ \d+, \d{4}',date):label+='日'
        row=dict(title=title[:320],url=url,time=fmt(dt),desc=desc,label=label,kind=k)
        if mode=='hn' and details:row.update(details[0])
        if url not in result or result[url]['time']<row['time']:result[url]=row
    if not n and mode in ('anthropic','deepseek','aibase'):raise ValueError('页面无可识别的标题和日期')
    if n and not dated:raise ValueError('未取得有效的非未来时间')
    entries=list(result.values())
    if s.get('limit'):
        entries=sorted(entries,key=lambda row:row['time'],reverse=True)[:s['limit']]
    return entries,dict(seen=n,dated=dated,filtered=skipped,latest=fmt(latest) if latest else None)

class SecureRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if urlsplit(newurl).scheme!='https':raise ValueError('拒绝降级到 HTTP')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch(s,prior):
    if s.get('custom'):
        from subscriptions import fetch_public
        return fetch_public(s,prior)
    h={'User-Agent':UA,'Accept-Encoding':'gzip','Accept':'application/rss+xml, application/atom+xml, application/json, application/xml, text/html, */*'}
    if prior.get('url')==s['url']:
        if prior.get('etag'):h['If-None-Match']=prior.get('etag')
        if prior.get('modified'):h['If-Modified-Since']=prior.get('modified')
    try:
        with build_opener(SecureRedirect).open(Request(s['url'],headers=h),timeout=12) as f:
            blob=f.read(LIMIT+1);hdr={'etag':f.headers.get('ETag'),'modified':f.headers.get('Last-Modified')}
    except HTTPError as e:
        if e.code==304 and prior.get('success'):return None,{}
        raise
    except URLError as e:
        if not isinstance(e.reason,(ssl.SSLCertVerificationError,FileNotFoundError)) or os.name!='nt':raise
        # Windows Schannel can complete a missing intermediate with the system trust store.
        cli=Path(os.environ['SystemRoot'])/'System32/curl.exe'
        cmd=[str(cli),'-q','--proto','=https','--proto-redir','=https','-fsSL','--max-redirs','4','--connect-timeout','6','--max-time','16','--max-filesize',str(LIMIT),'-A',UA,'--',s['url']]
        cp=subprocess.run(cmd,capture_output=True,timeout=21,creationflags=subprocess.CREATE_NO_WINDOW)
        if cp.returncode:
            retryable=cp.returncode in (6,7,18,28,52,55,56,0xc000013a)
            error=ConnectionError if retryable else ValueError
            raise error('系统 HTTPS 校验或连接失败 (curl '+str(cp.returncode)+')') from e
        blob=cp.stdout;hdr={}
    if len(blob)>LIMIT:raise ValueError('响应超过大小上限')
    if blob[:2]==b'\x1f\x8b':
        with gzip.GzipFile(fileobj=io.BytesIO(blob)) as f:blob=f.read(LIMIT+1)
    if len(blob)>LIMIT:raise ValueError('解压超过大小上限')
    return blob,hdr

_last={};_guard=threading.Lock()
def pace(url):
    host=urlsplit(url).hostname
    delay={'rss.arxiv.org':3.5,'github.com':0.6,'api.github.com':1.2,'huggingface.co':0.8}.get(host,0.4)
    with _guard:
        now=time.monotonic();slot=max(now,_last.get(host,0)+delay);_last[host]=slot
    if slot>now:time.sleep(slot-now)

def process(s,prior,now):
    if s.get('custom') and prior.get('url')!=s['url']:prior={}
    for attempt in range(2):
        try:
            pace(s['url'])
            blob,hdr=fetch(s,prior)
            if blob is None:
                ret=dict(prior,status='cached',success=fmt(now),error='')
                if s['mode']=='trending':
                    # This timestamp refers to the observation, not a repo creation date.
                    ret.update(latest=fmt(now),rows=[dict(r,time=fmt(now)) for r in prior['rows']])
            else:
                rows,metrics=parse(blob,s,now)
                ret=dict(**metrics,**hdr,rows=rows,status='ok',success=fmt(now),error='')
            break
        except Exception as exc:
            if not attempt and (isinstance(exc,(TimeoutError,ConnectionError,subprocess.TimeoutExpired)) or isinstance(exc,HTTPError) and exc.code in (502,503,504) or isinstance(exc,URLError) and isinstance(getattr(exc,'reason',None),(TimeoutError,ConnectionError))):
                time.sleep(1.5);continue
            err=(f'HTTP {exc.code}' if isinstance(exc,HTTPError) else str(exc))[:135]
            ret=dict(prior if prior.get('url')==s['url'] else {},status='error',error=err,rows=prior.get('rows',[]))
    if s['mode']=='release':
        ret['rows']=[r for r in ret['rows'] if relevant(s,r['title'])]
        ret['latest']=max((r['time'] for r in ret['rows']),default=None)
    ret.update(s,attempted=fmt(now))
    if s['mode'] in ('trending','starboard'):
        from weekly import attach_previous
        attach_previous(ret,prior)
    return ret

def collect(sources,old,now,progress=None):
    if progress is not None:progress('sources',0,len(sources))
    with ThreadPoolExecutor(max_workers=10) as workers:
        jobs=[workers.submit(process,s,old.get(s['name'],{}),now) for s in sources]
        results={}
        for done,job in enumerate(as_completed(jobs),1):
            val=job.result();results[val['name']]=val
            if progress is not None:progress('sources',done,len(jobs))
            print(val['name'],val['status'],len(val['rows']),val['error'],flush=True)
    return {s['name']:results[s['name']] for s in sources}
