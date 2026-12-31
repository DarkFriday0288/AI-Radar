"""Offline topic monitoring. Counts refer to collected items, never search volume."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import unicodedata

TZ = timezone(timedelta(hours=8))
RUNS = Path(__file__).resolve().parents[1] / 'data' / 'runs.jsonl'
DAY = timedelta(days=1)

# An item can be relevant to more than one sector. Keep the sector definitions
# independent of the popularity of individual companies.
SECTORS = {
    '半导体与算力': r'半导体|芯片|显卡|存储器|算力|光刻|晶圆|台积电|中芯国际|英伟达|寒武纪|semiconductor|\b(?:chips?|gpu[s]?|cpu[s]?|nvidia|tsmc|amd|cuda|hbm|asic|nvda)\b',
    '机器人': r'机器人|人形机|机械臂|具身|自动驾驶|无人驾驶|智驾|世界模型|robot|humanoid|self.driving|embodied|autonomous driv|world models?',
    '智能体': r'智能体|智能體|多代理|工具调用|openclaw|langgraph|agentic|\b(?:agents?|mcp|tool calling)\b',
    'AI 编程': r'ai\s*编程|代码生成|代码审查|编程助手|编程智能体|编程代理|\b(?:codex|cursor|copilot|claude code|opencode|coding agents?|code generation|ai coding|swe.bench)\b',
    '大模型与推理': r'大模型|语言模型|模型训练|模型推理|推理部署|模型蒸馏|预训练|微调|量化推理|language models?|transformers?|\b(?:llms?|inference|distillation|quantization|vllm|chatgpt|deepseek|qwen|gemini|claude|gpt)\b',
    '多模态': r'多模态|文生图|图像生成|视频生成|语音合成|视觉模型|multimodal|multi-modal|text.to.(?:image|video)|image generation|video generation|vision.language|speech synthesis|diffusion model',
    '科技与硬件': r'消费电子|消费科技|手机|智能眼镜|可穿戴|科技|硬件|笔记本电脑|iphone|macbook|smartphones?|wearables?|hardware',
    '商业与投融资': r'商业|并购|收购|融资|营收|财报|上市公司|净利润|创业|创投|创业公司|\b(?:startup[s]?|acqui\w+|earnings|revenue|funding|merger|venture capital|ipo)\b',
    '股票市场': r'股票|美股|港股|[abＡＢ]股|股市|股价|股指|股息|沪指|上证|深证|科创板|创业板|纳指|纳斯达克|恒生指数|标普|涨停|跌停|证券|stock market|shares?|nasdaq|s&p 500|\betfs?\b',
    '产品设计': r'产品设计|交互设计|用户体验|用户研究|设计系统|设计师|产品经理|界面设计|原型设计|figma|\b(?:ux|ui|accessibility|typography|product design|user experience|design system[s]?)\b',
    '科学研究': r'科学|天文|航天|物理|化学|生物学|医学|量子|地球|宇宙|考古|星系|科学家|astronom|physics|biology|quantum|galaxies|\bnasa\b',
    '教育与学习': r'教育|学习资源|学习方法|课程|教程|公开课|入门|教材|教学|自学|education|tutorials?|course[s]?\b|learning resources',
}
SECTOR_MATCHERS = [(name,re.compile(expr,re.I)) for name,expr in SECTORS.items()]
CHANNEL_MAP = {'科技':'科技与硬件','商业':'商业与投融资','股票':'股票市场',
               '产品设计':'产品设计','科学':'科学研究','学习':'教育与学习'}

# Edit a canonical name and its aliases together. Longest matches win so that
# "Claude Code" is a product and "Claude" alone is a different signal.
ALIASES = {
    'OpenAI':'Open AI|奥尔特曼|Sam Altman', 'ChatGPT':'Chat GPT','Codex':'',
    'Anthropic':'','Claude Code':'ClaudeCode','Claude':'','Gemini':'双子座模型',
    'GitHub Copilot':'Copilot','Cursor':'','OpenCode':'','MCP':'模型上下文协议',
    'DeepSeek':'深度求索','通义千问':'Qwen|千问','豆包':'Doubao','Kimi':'月之暗面|Moonshot AI',
    '智谱':'智谱AI|智谱清言|Zhipu|GLM','MiniMax':'稀宇科技','腾讯混元':'混元|Hunyuan',
    'OpenClaw':'','LangChain':'','LangGraph':'','Dify':'','Ollama':'','vLLM':'',
    'Hugging Face':'HuggingFace','PyTorch':'','TensorFlow':'','ComfyUI':'',
    'Stable Diffusion':'','Midjourney':'','Sora':'','可灵':'Kling AI','Grok':'','xAI':'',
    'RAG':'检索增强生成','智能体':'智能體|Agent|Agents|Agentic','大模型':'大语言模型|LLM|LLMs|Large Language Model|Large Language Models',
    '多模态':'multimodal|multi-modal','强化学习':'reinforcement learning','模型蒸馏':'knowledge distillation',
    '世界模型':'world model|world models','具身智能':'embodied AI|embodied intelligence',
    '机器人':'robots|robot|robotics|機器人','人形机器人':'humanoid|humanoids|humanoid robot|humanoid robots',
    '自动驾驶':'无人驾驶|self-driving|autonomous driving','宇树科技':'宇树|Unitree','智元机器人':'智元|AgiBot',
    '英伟达':'輝達|辉达|NVIDIA|NVDA','AMD':'超威半导体','英特尔':'Intel|INTC','台积电':'台積電|TSMC|TSM',
    'ASML':'阿斯麦','中芯国际':'SMIC','寒武纪':'Cambricon','高通':'Qualcomm|QCOM',
    '博通':'Broadcom|AVGO','美光科技':'美光|Micron','半导体':'semiconductor|semiconductors',
    '芯片':'chip|chips','GPU':'GPUs|图形处理器','CUDA':'','HBM':'','算力':'','数据中心':'data center|data centers',
    '苹果':'苹果公司|Apple|AAPL','iPhone':'','苹果芯片':'Apple Silicon','谷歌':'Google|GOOG|GOOGL|Alphabet',
    '微软':'Microsoft|MSFT','亚马逊':'Amazon|AMZN','AWS':'','Meta':'Facebook','特斯拉':'Tesla|TSLA',
    '马斯克':'Elon Musk','SpaceX':'','星链':'Starlink','三星':'Samsung','索尼':'Sony',
    '小米':'Xiaomi|小米集团|1810.HK','华为':'Huawei','鸿蒙':'HarmonyOS','字节跳动':'字节|ByteDance',
    '腾讯':'Tencent|腾讯控股|0700.HK|00700.HK','阿里巴巴':'阿里|Alibaba|BABA|9988.HK','阿里云':'Alibaba Cloud','百度':'Baidu|BIDU',
    '比亚迪':'BYD|002594.SZ','宁德时代':'CATL|300750.SZ','美团':'Meituan|3690.HK','京东':'京东集团','拼多多':'Pinduoduo|PDD',
    '贵州茅台':'茅台|600519.SH','中国平安':'601318.SH','工商银行':'工行|601398.SH','招商银行':'招行|600036.SH',
    '上交所':'上海证券交易所','深交所':'深圳证券交易所','港交所':'香港交易所','恒生科技':'恒生科技指数|恒科指',
    '美股':'美国股市|US stocks','A股':'A 股','港股':'香港股市','上证指数':'沪指|上证综指',
    '恒生指数':'恒指|Hang Seng','沪深300':'沪深 300|CSI 300','标普500':'标普 500|S&P 500|S&P500',
    '纳斯达克':'纳指|纳斯达克指数|NASDAQ','道琼斯':'道指|道琼斯工业平均指数|Dow Jones',
    '美联储':'Federal Reserve|Fed','中国人民银行':'中国央行|人民银行','ETF':'ETFs','IPO':'首次公开募股',
    '财报':'earnings report','融资':'funding round','收购':'acquisition','黄金':'gold','原油':'crude oil',
    '比特币':'Bitcoin|BTC','人民币':'CNY|RMB','美元':'USD','通胀':'通货膨胀|inflation','降息':'rate cut',
    'Figma':'','Notion':'','Canva':'','Adobe':'','设计系统':'design system|design systems',
    '用户体验':'UX|user experience','产品设计':'product design','用户研究':'user research',
    '量子计算':'quantum computing','NASA':'美国宇航局|美国航天局','黑洞':'black hole|black holes',
    '火星':'Mars','月球':'','气候变化':'climate change','太阳能':'solar energy','锂电池':'',
    'Python':'','Rust':'','JavaScript':'','TypeScript':'','Kubernetes':'K8s','Docker':'','Linux':'',
    '安卓':'Android','iOS':'','Windows':'','macOS':'','小红书':'','抖音':'TikTok','微信':'WeChat','YouTube':'',
}


def _compile_aliases():
    keys={}
    for term,aliases in ALIASES.items():
        for raw in [term,*aliases.split('|')]:
            if raw:keys[raw.casefold()]=term
    groups=defaultdict(list)
    for key in sorted(keys,key=lambda s:(-len(s),s)):
        groups[key[0].isascii(),key[-1].isascii()].append(re.escape(key))
    pieces=[]
    for (left,right),words in groups.items():
        pieces.append((r'(?<![a-z0-9])' if left else '')+'(?:'+'|'.join(words)+')'+(r'(?![a-z0-9])' if right else ''))
    return keys,re.compile('|'.join(pieces),re.I)


KEYS,KNOWN = _compile_aliases()
LATIN = re.compile(r'(?<![a-zA-Z0-9])([a-zA-Z][a-zA-Z0-9]*(?:[-.][a-zA-Z0-9]+)*)(?![a-zA-Z0-9])')
CHINESE = re.compile(r'[《「“【]([\u4e00-\u9fff]{2,8})[》」”】]|(?:^|[，：！、\s|])([\u4e00-\u9fff]{2,8})(?=首次发布|发布|宣布|获投|完成融资|回应|推出|上线|提交招股书|完成首飞|正式开源)')
GENERIC = {'ai','ml','api','llm','llms','ai-news','ainews','pdf','www','git','github','rss','open','news','how','new','the','with','for','and','from','this','that','not','why','what','usa','ubs','https','http','top','ceo','cto','cfo','sota','arxiv','app','apps','ai工具','快讯','专访','图解','最新','重磅','独家','首发','日报','深度','今日','直播','最新消息','公告','市场','公司','正式','研究','数据','视频','解读','全球','中国','美国','我们','今年','明年','今天','新闻','记者','产品'}
VERSION=re.compile(r'^(?:v?\d[\d.-]*|[a-z]{1,3}-?\d+(?:[.-]\d+)*)$',re.I)


def _tokens(title):
    terms=set()
    for match in KNOWN.finditer(title):
        name=KEYS.get(match[0].casefold())
        if name:terms.add(name)
    # New entities can enter automatically, without a dictionary update.
    remainder=KNOWN.sub(' ',title)
    for m in LATIN.finditer(remainder):
        token=m[1].strip('-.')
        if not 2<=len(token)<=26 or token.casefold() in GENERIC or VERSION.fullmatch(token):continue
        if (re.search(r'[a-z][A-Z]|[A-Z]{2}[a-z]|[a-zA-Z]\d',token)
            or token.isupper() and 3<=len(token)<=7
            or re.match(r'\s+(?:launches|unveils|announces|releases|raises|shares)\b',remainder[m.end():],re.I)):
            terms.add(token)
    for m in CHINESE.finditer(remainder):
        word=m[1] or m[2]
        if word not in GENERIC and not re.search(r'[的了是和在还将或让与到]|^第|最新|消息|刚刚|突然',word):
            terms.add(word)
    return terms


def _time(value):
    try:
        dt=value if isinstance(value,datetime) else datetime.fromisoformat(value.replace('Z','+00:00'))
        return dt.astimezone(TZ) if dt.tzinfo else dt.replace(tzinfo=TZ)
    except (AttributeError,TypeError,ValueError,OverflowError):
        return None


def _history():
    # Publication dates can predate collection by weeks. Backfill alone does not
    # establish that two observation periods had similar source coverage.
    try:
        with RUNS.open(encoding='utf8') as f:
            for line in f:
                try:entry=json.loads(line)
                except ValueError:continue
                if isinstance(entry,dict) and entry.get('ok',1):
                    yield entry.get('asOf')
    except OSError:
        return


def _covered(times,start,now):
    prior=[d for d in times if d<=start]
    if not prior:return False
    sequence=[max(prior),*sorted(d for d in times if start<d<now),now]
    return all(b-a<=DAY for a,b in zip(sequence,sequence[1:]))


@dataclass
class Document:
    uid:str
    time:datetime
    source:str
    score:int
    sectors:set
    terms:set


def _documents(items,now):
    seen=set()
    for row in items:
        when=_time(row.get('time'))
        if not when or not now-14*DAY<when<=now:continue
        uid=row.get('uid')
        source=row.get('source','').strip()
        label=row.get('label','')
        if ('trend' in row or 'starboard' in row or row.get('mode') in ('trending','starboard','release')
            or label in ('周榜采集','总榜采集','版本发布','版本更新') or source.startswith(('GitHub Trending','GitHub Stars'))):
            continue
        title=' '.join(unicodedata.normalize('NFKC',row.get('title','')).split())
        if not uid or not title:continue
        if 'GitHub' in row.get('sections',()) and re.search(r' · (?:v?\d+\.\d+|nightly|ciflow/)',title,re.I):continue
        headline=re.sub(r'\W+','',title.casefold())
        keys={('uid',uid)}
        if len(headline)>=16:keys.add(('title',headline))
        if row.get('url'):keys.add(('url',row['url']))
        if seen & keys:continue
        seen.update(keys)
        desc=row.get('desc','')
        if desc.startswith('原媒体 · '):source=desc[len('原媒体 · '):].strip() or source
        if source.startswith(('arXiv · ','GitHub · ','Hugging Face · ','Google 新闻 · ')):
            source=source.split(' · ')[0]
        body=title+' '+' '.join(row.get('tags') or ())
        sectors={name for name,matcher in SECTOR_MATCHERS if matcher.search(body)}
        sectors.update(CHANNEL_MAP[c] for c in row.get('sections',()) if c in CHANNEL_MAP)
        yield Document(uid,when,source,row.get('score',0),sectors,_tokens(title))


def _window(docs,now,days,history):
    start=now-days*DAY
    current=[d for d in docs if d.time>start]
    previous=[d for d in docs if start-days*DAY<d.time<=start]
    comparable=len(previous)>=3 and _covered(history,start-days*DAY,now)
    result={'label':'近 24 小时' if days==1 else '近 7 天','total':len(current),
            'previous':len(previous),'comparable':comparable}
    for field,key in [('sectors','industries'),('terms','terms')]:
        groups=defaultdict(list)
        for d in current:
            for name in getattr(d,field):groups[name].append(d)
        old=Counter(name for d in previous for name in getattr(d,field))
        timeline=Counter((name,d.time.date()) for d in docs for name in getattr(d,field))
        rows=[]
        for name,items in groups.items():
            count=len(items)
            n_sources=len({d.source for d in items if d.source})
            if field=='terms' and (count<2 or name not in ALIASES and count<3 and n_sources<2):continue
            uids=[d.uid for d in sorted(items,key=lambda d:(-d.score,-d.time.timestamp(),d.uid))]
            daily=[timeline[name,now.date()-i*DAY] for i in range(6,-1,-1)]
            rows.append(dict(name=name,count=count,sources=n_sources,previous=old[name],
                             comparable=comparable and old[name]>=3,daily=daily,uids=uids))
        rows.sort(key=lambda r:(-r['count'],-r['sources'],r['name']))
        result[key]=rows[:40] if field=='terms' else rows
    return result


def analyze(items,now,observations=None):
    """Rolling periods, with seven Beijing calendar-day bins ending today."""
    now=_time(now)
    if not now:raise ValueError('缺少分析时间')
    history=[dt for v in (_history() if observations is None else observations) if (dt:=_time(v)) and dt<=now]
    docs=list(_documents(items,now))
    return dict(asOf=now.isoformat(timespec='seconds'),
                notice='统计去重后的资料收录量，按标题识别热词。行业可重叠，排除 GitHub 榜单与版本推送。近 7 个自然日含今天，历史回填可能不完整。观察不足两期、采集中断或上期少于 3 条时不比较涨跌。',
                dates=[(now.date()-i*DAY).strftime('%m-%d') for i in range(6,-1,-1)],
                day=_window(docs,now,1,history),week=_window(docs,now,7,history))


def compact(analysis):
    """Keep metrics intact but link only a representative sample in the chat view."""
    result=dict(analysis)
    for key in ('day','week'):
        block=dict(analysis[key])
        for section,limit in [('industries',12),('terms',15)]:
            block[section]=[dict(row,uids=row['uids'][:3]) for row in block[section][:limit]]
        result[key]=block
    return result
