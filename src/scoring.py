"""Reading priority, not a probability or factuality verdict. All points are auditable."""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime
from urllib.parse import urlsplit
import math, re, statistics
import feeds
import semantic
import digest,modelcenter

DIMENSIONS = [('主题相关性',30),('实用线索',20),('资料依据',20),('信息增量',15),('时效',15)]
WEIGHTS={'论文':10,'项目':12,'模型':12,'技术':9,'新闻':5,'产业':6,'文章':9}
OUTPUTS=re.compile(r'\b(?:open[- ]source|github|repository|toolkit|codebase|weights|source code|dataset|checkpoint|sdk|api|library|reproduc\w*)\b|开源|教程|权重|公开代码|工具包|数据集|可复现|开发套件|源代码|公测',re.I)
METHOD=re.compile(r'评测|测试|实验|对照|性能|吞吐|基准|延迟|准确率|对比|复现|消融|\b(benchmark\w*|compar\w+|evaluat\w*|experiments?|empirical|ablation|performance|latency|throughput|accuracy|test\w*)\b',re.I)
USE=re.compile(r'推理|训练|量化|部署|开发|微调|落地|实践|教程|案例|指南|集成|工作流|实现|迁移|接入|发布|方案|上线|成本|定价|量产|融资|收购|财报|监管|\b(how to|guide|tutorial|production|deploy\w*|training|quantiz\w*|inference|integration|workflow|implementation|pricing|costs?|funding|acqui\w+|regulation|rollout|launch\w*|releases?)\b',re.I)
NUMBER=re.compile(r'\d[\d,.]*\s*(?:[%％倍个项家万亿美人款轮元例]|(?:[kmgt]b|ms|tokens?|fps|billion|million|tasks?|datasets?|models?|benchmarks?|parameters|samples?|examples?|users?|hours?|days?|times|x)\b)|[$€¥]\s*\d',re.I)
PRE=re.compile(r'(?<![a-z])(?:alpha|beta|preview|dev|rc|experimental|nightly|ciflow|canary)(?![a-z])',re.I)
BUZZ=re.compile(r'震撼|炸裂|惊呆|史上最强|绝绝子|杀疯了|惊天|颠覆一切|你敢信|别再错过|刷屏了|!!!|！！！|click here|you won.t believe|mind.blown',re.I)

# Each channel has its own topic keywords for offline fallback, three kinds of
# practical content (+4, +4, +3) and one category of traceable evidence (+2).
CHANNEL_RULES={
    '股票':(
        r'股市|股票|股价|股價|[AH]股|美股|港股|沪指|沪深|上证|深证|创业板|科创板|恒生|恒指|恆指|恒科|纳指|纳斯达克|标普|道指|道琼斯|指数|指數|证券|證券|上市|财报|財報|业绩|業績|股东|股東|回购|回購|分红|派息|\b(?:equities|stock\w*|shares?|indexes|indices|nasdaq|dow jones|s&p|earnings|dividends?|ipos?|buybacks?|nyse|hang seng)\b',
        ('市场或经营数据',r'营收|營收|收入|利润|利潤|盈利|每股收益|成交|换手|市值|收盘|收市|涨幅|跌幅|\b(?:revenue|margin\w*|earnings|profits?|volume|close\w*|market cap|eps)\b'),
        ('变化或比较',r'同比|环比|按年|按季|增长|增長|下滑|回落|上升|下降|上涨|上漲|下跌|扭亏|转亏|\b(?:growth|rose|fell|rises?|drops?|decline\w*|gains?|lost|year.over.year|quarter.over.quarter)\b'),
        ('信息披露',r'公告|财报|財報|业绩|業績|分红|派息|回购|回購|申报|并购|併購|上市|披露|\b(?:report\w*|filings?|announc\w*|dividends?|buybacks?|mergers?|ipos?|disclos\w*)\b'),
        r'交易所|上交所|深交所|港交所|联交所|聯交所|证监会|證監會|公告|年报|年報|季报|季報|财报|財報|招股书|\b(?:sec|10-[kq]|earnings report|annual report|exchange filing|prospectus|hkex)\b'),
    '科技':(
        r'科技|技术|芯片|处理器|手机|电脑|数码|硬件|软件|系统|开源|互联网|通信|网络|电池|智能|汽车|机器人|航天|\b(?:tech\w*|chips?|processors?|smartphones?|laptops?|hardware|software|computing|open source|internet|batter\w+|robot\w*|spaceflight|electric vehicles?)\b',
        ('工具或技术细节',r'开源|代码|配置|规格|工具|架构|\b(?:open source|code|tools?|specifications?|specs|architecture|configuration)\b'),
        ('性能与实测',r'实测|评测|对比|拆解|性能|功耗|续航|\b(?:reviews?|benchmarks?|teardowns?|tests?|performance|battery life)\b'),
        ('使用或选购',r'选购|兼容|教程|升级|指南|价格|部署|适配|\b(?:buying|prices?|upgrad\w*|guide|compatib\w*|deploy\w*|how to)\b'),
        r'技术文档|测试数据|白皮书|基准测试|\b(?:documentation|white paper|test results?|benchmarks?)\b'),
    '商业':(
        r'商业|企业|创业|投资|融资|并购|收购|财报|营收|利润|市场|品牌|消费|营销|增长|供应链|经济|贸易|金融|\b(?:business|compan\w+|startup\w*|invest\w*|funding|acquisitions?|earnings|revenue|profits?|markets?|marketing|consum\w*|retail|econom\w*|trade|finance|growth)\b',
        ('经营数据',r'营收|销售额|毛利|利润|成本|现金流|市场份额|\b(?:revenue|sales|margins?|earnings|profits?|costs?|cash flow|market share)\b'),
        ('趋势或案例',r'同比|环比|增长|下滑|复盘|案例|对比|趋势|\b(?:growth|decline|trends?|comparison|case stud\w+|year.over.year|quarter.over.quarter)\b'),
        ('经营决策',r'策略|战略|定价|商业模式|渠道|融资|并购|收购|供应链|\b(?:strateg\w+|pricing|business models?|funding|mergers?|acquisitions?|supply chain)\b'),
        r'财报|年报|季报|招股书|统计局|调研报告|\b(?:annual report|earnings report|quarterly report|filings?|prospectus|survey)\b'),
    '产品设计':(
        r'产品|设计|体验|交互|界面|用户|原型|排版|色彩|动效|可用性|无障碍|组件|\b(?:product\w*|design\w*|ux|ui|usability|interface\w*|interaction\w*|figma|prototyp\w+|typography|accessib\w*|components?)\b',
        ('可复用素材',r'组件|原型|模板|样式|设计系统|素材|资源包|\b(?:components?|prototyp\w+|templates?|style guides?|design systems?|kits?)\b'),
        ('用户验证',r'访谈|用户研究|调研|可用性|实验|测试|反馈|\b(?:interviews?|user research|usability|experiments?|testing|feedback)\b'),
        ('设计方法',r'流程|指南|案例|复盘|迭代|重构|改版|无障碍|实践|\b(?:process|workflows?|guide|case stud\w+|iterations?|redesign\w*|accessibility|practices?|how to)\b'),
        r'测试结果|用户研究|参与者|访谈记录|调研数据|\b(?:user research|test results?|participants?|survey data|interviews?)\b'),
    '科学':(
        r'科学|研究|发现|观测|天文|宇宙|行星|物理|数学|化学|分子|生态|生物|动物|物种|基因|细胞|医学|心理|认知|大脑|气候|地球|海洋|考古|\b(?:scien\w+|studies|study|research\w*|discover\w*|astronom\w*|space|universe|planets?|physics|math\w*|chemistry|ecosystems?|biolog\w+|genes?|brains?|cells?|disease\w*|climate|earth|ocean\w*|evolution|species)\b',
        ('观测或研究材料',r'观测|样本|样品|数据|标本|化石|测量|\b(?:observations?|samples?|data\w*|specimens?|fossils?|measurements?)\b'),
        ('研究方法',r'实验|对照|调查|综述|模拟|追踪|复现|分析|\b(?:experiments?|trials?|survey\w*|reviews?|simulations?|analysis|replication|evidence)\b'),
        ('发现与解释',r'发现|揭示|证据|解释|机制|原理|影响|局限|\b(?:discover\w*|reveal\w*|findings?|explain\w*|mechanisms?|impacts?|limitations?)\b'),
        r'论文|期刊|研究团队|对照组|样本量|同行评议|\b(?:journal|research team|paper|published in|peer.review\w*|sample size|control group|doi)\b'),
    '学习':(
        r'学习|自学|课程|教程|教材|教育|教学|入门|练习|技能|思维|思考|记忆|阅读|书籍|书单|笔记|写作|知识管理|专注|\b(?:learn\w*|education\w*|students?|teaching|courses?|tutorials?|exercises?|practice|skills?|memory|reading|books?|writing|thinking|study|notes?|focus)\b',
        ('学习材料',r'课程|书单|教材|讲义|视频|示例|案例|笔记|清单|\b(?:courses?|reading list|books?|lectures?|videos?|examples?|notes?|resources?|checklists?)\b'),
        ('练习或反馈',r'练习|测验|习题|作业|反馈|复盘|复习|实战|项目|\b(?:exercises?|quizzes|quiz|assignment\w*|practice|feedback|projects?|reviews?|hands.on)\b'),
        ('学习步骤',r'步骤|入门|方法|教程|如何|指南|路线|计划|技巧|\b(?:steps?|beginner\w*|method\w*|tutorials?|how to|guides?|roadmaps?|plans?|tips?|strategies)\b'),
        r'参考文献|课程大纲|参考资料|答案解析|评分标准|\b(?:references?|syllabus|worked examples?|rubrics?|bibliography)\b')
}
CHANNEL_NUMBER=re.compile(r'\d[\d,.]*\s*(?:名|位|份|组|台|种|个|本|门|人次|小时|分钟|公里|光年|摄氏度|千瓦时|亿元|美元|港元|點|点|股|億|°[CF]|(?:GHz|MHz|GB|TB|kWh|mAh|MP|km|kg|years?|minutes?|students?|participants?|people|companies|respondents?|shares?|points?)\b)',re.I)

def channel_matches(channel,text):
    """Return practical points and the exact cues that prompted them."""
    _, *patterns, _=CHANNEL_RULES[channel]
    points=0;labels=[]
    for value,(label,pattern) in zip((4,4,3),patterns):
        match=re.search(pattern,text,re.I)
        if match:
            points+=value
            labels.append(f'{label}「{match[0]}」+{value}')
    return points,labels

def bound(value,maximum):
    return max(0,min(maximum,int(round(value))))

def primary_evidence(r,s):
    if s['mode'] in ('arxiv','papers','works'):return 12,'论文或学术索引'
    if s['mode']=='github':return 5,'新仓库自述，项目归属和代码尚未核验'
    if s['mode']=='trending':return 8,'GitHub 热榜与仓库简介，未核验代码'
    if s['mode']=='starboard':return 9,'GitHub 仓库元数据，未核验代码'
    if s['mode']=='release':return 13,'跟踪仓库的发布记录'
    if s['mode']=='hub':return 10,'模型或数据集主页'
    if s['mode'] in ('newsrss','index') or r.get('url','').startswith('https://news.google.com/'):return 5,'聚合新闻索引'
    if s['mode']=='hn' or s.get('name','').startswith(('V2EX','DEV ·','Lobsters')):return 6,'社区提交'
    if s.get('group') in ('实验室与厂商','政策与标准','模型与数据'):return 12,'机构或厂商发布'
    if r.get('channel') in CHANNEL_RULES:return 8,r['channel']+'频道订阅'
    return 8,'媒体或技术文章'

def lexical(items):
    """Conservative fallback when the neural model is unavailable."""
    previous=defaultdict(list)
    for r in sorted(items,key=lambda i:(i['time'],i['uid'])):
        title=re.sub(r'\W','',r['title'].lower())
        chunks={title[i:i+3] for i in range(len(title)-2)}
        dt=datetime.fromisoformat(r['time'])
        tags=[t for t in r.get('tags',[]) if t!='综合动态']
        key=r['channel'] if r.get('channel') in CHANNEL_RULES else tags[0] if tags else r['kind']
        best,other=0,''
        for moment,grams,headline in reversed(previous[key]):
            if (dt-moment).days>=7:break
            j=len(chunks&grams)/max(1,len(chunks|grams))
            if j>best:best,other=j,headline
        previous[key].append((dt,chunks,r['title']))
        yield r['uid'],(key,None,best,other)

def evaluate(r,s,now,analysis):
    title=r['title']
    desc=semantic.description(r)
    text=title+' '+desc
    mode=s['mode']
    topic,similarity,closest,other=analysis
    channel=r.get('channel') or s.get('channel')
    rules=CHANNEL_RULES.get(channel)
    if similarity is None and rules:
        terms=list(dict.fromkeys(hit[0].casefold() for hit in re.finditer(rules[0],text,re.I)))
        relevance=bound(6+6*bool(terms)+4*min(len(terms),3),30)
        topic=channel
        basis='「'+channel+'」频道关键词'+('命中 '+'、'.join(terms[:3]) if terms else '未命中')
    elif similarity is None:
        tagged=any(t!='综合动态' for t in r.get('tags',[]))
        relevance=bound(6+9*tagged+6*bool(feeds.AI.search(text))+3*(r['kind'] in ('论文','技术','模型','项目')),30)
        basis='关键词匹配「'+topic+'」'
    else:
        # Calibrated cosine range, not a percentage of correctness.
        relevance=bound(30*(similarity-.13)/.52,30)
        basis='最接近「'+topic+'」，语义相似度 '+format(similarity,'.2f')
    practical=WEIGHTS[r['kind']]
    cues=[r['kind']+'基础分 '+str(WEIGHTS[r['kind']])]
    if rules:
        bonus,labels=channel_matches(channel,text)
        practical+=bonus
        cues.extend(labels)
    else:
        tool=bool(OUTPUTS.search(text)) or mode in ('github','hub','release','trending','starboard')
        benchmark=bool(METHOD.search(text))
        use=bool(USE.search(text))
        practical+=4*tool+4*benchmark+3*use
        if tool:cues.append('有代码、数据或工具线索')
        if benchmark:cues.append('涉及评测或比较')
        if use:cues.append('有实施或决策线索')
    if mode=='release' and PRE.search(title):
        practical-=4;cues.append('预览或开发版降权')
    if BUZZ.search(title):
        practical-=3;cues.append('含夸张措辞')
    section=next((k for k in r.get('sections',[]) if k in digest.PROFILES),channel or 'AI')
    ruleset=digest.PROFILES.get(section,digest.PROFILES['AI'])
    half_life=max(12,min(720,int(ruleset.get('halfLifeHours',120))))
    signals=[m[0] for p in digest.SIGNALS.get(section,[]) if (m:=p.search(text))]
    before=bound(practical,20)
    useful=bound(practical+min(3,len(signals)),20)
    if signals:cues.append('领域线索 '+'、'.join(signals[:3])+'，实加 '+str(useful-before)+' 分')
    base,source=primary_evidence(r,s)
    text_size=len(re.sub(r'\s+','',desc))
    depth=3 if text_size>=70 else (2 if text_size>=32 else (1 if text_size>=12 else 0))
    has_number=bool(NUMBER.search(text) or rules and CHANNEL_NUMBER.search(text))
    hosts={urlsplit(link).hostname for _,link in r['refs']}
    trace=re.search(rules[-1],text,re.I) if rules else None
    evidence=bound(base+depth+2*has_number+2*(len(hosts)>1)+2*bool(trace),20)
    hints=[source,'有摘要或描述' if depth else '可用描述较少']
    if trace:hints.append('提及「'+trace[0]+'」')
    if has_number:hints.append('含量化指标')
    if len(hosts)>1:hints.append('有多个域名可追溯')
    if similarity is None:
        novelty=bound(12*(1-max(0,closest-.18)/.72),12)
        fresh='按标题字片段比较，匹配度 '+format(closest,'.2f')
    else:
        novelty=bound(15*(.95-closest)/.43,15)
        fresh='与前 7 天库内记录的最高相似度 '+format(closest,'.2f') if other else '此前 7 天没有更早的入库记录可比较'
    if other and closest>=.73:
        fresh+='，相近条目为「'+other[:54]+('…' if len(other)>54 else '')+'」'
    if not depth:
        novelty=min(novelty,10)
        fresh+='，描述较少时最多 10 分'
    age=max(0,(now-datetime.fromisoformat(r['time'])).total_seconds()/3600)
    timeliness=bound(15*math.pow(2,-age/half_life),15)
    when=('不到 1 小时' if age<1 else '约 '+str(round(age))+' 小时前' if age<48 else '约 '+format(age/24,'.1f')+' 天前')+'，按'+section+'模板 '+format(half_life/24,'g')+' 天半衰期计算'
    if mode=='trending':when='热榜采集于'+when+'，与仓库创建时间无关'
    if mode=='starboard':when=r['label']+'时间为'+when
    scores=[relevance,useful,evidence,novelty,timeliness]
    reasons=[basis,'，'.join(cues),'，'.join(hints),fresh,when]
    return sum(scores),dict(method='MiniLM' if similarity is not None else '规则',points=scores,reasons=reasons,interest=topic)

def rate(items,sources,now):
    """Every published record gets a fresh score including cached and historical records."""
    stats={'method':'MiniLM','encoded':0,'cached':0,'error':''}
    if items:
        for r in items:
            if not r.get('channel') and sources[r['source']].get('channel') in CHANNEL_RULES:
                r['channel']=sources[r['source']]['channel']
        manual_rules=modelcenter.load()['scoring']=='rules'
        try:
            if manual_rules:raise RuntimeError('rules')
            lookup,details=semantic.analyze(items)
            if len(lookup)!=len(items):raise ValueError('向量覆盖不完整')
            stats.update(details)
        except Exception as exc:
            # Do not send input to a remote service if the local engine cannot run.
            stats.update(method='规则',error=type(exc).__name__+' · 本地模型不可用，使用关键词和标题去重')
            if manual_rules:stats['error']='已选择规则评分'
            lookup=dict(lexical(items))
        for r in items:
            r['score'],r['rating']=evaluate(r,sources[r['source']],now,lookup[r['uid']])
    stats.update(dimensions=DIMENSIONS,version=2,total=len(items),ai=sum(r['rating']['method']=='MiniLM' for r in items),
                 high=sum(r['score']>=80 for r in items),mean=round(statistics.mean([r['score'] for r in items]),1) if items else 0)
    return stats
