"""Evidence-led follow-up, with public topic anchors and fixed verification terms."""
import re
import research_rank

NEGATIVE=re.compile(r'未能|无法|未报告|缺乏|局限|限制|失败|风险|争议|瓶颈|成本过高|无显著|尚未|不支持|开放问题|'
                    r'\b(?:fail(?:s|ed|ures?)?|limitations?|limited|risk[s]?|bias|drawbacks?|regressions?|'
                    r'incompatible|unreliable|cannot|unsupported|no significant|did not|not yet|however)\b',re.I)
POSITIVE=re.compile(r'改善|减少|提升|降低|达到|提高|增长|成功|优于|有效|\b(?:improv\w+|outperform\w*|reduc\w+|achiev\w+|gain\w*)\b',re.I)
# A document can select a direction. Its text is never spliced into a request.
FOCUS=[
    (r'功耗|能耗|续航|端侧|on-device|energy consumption|battery life','能耗 实测','energy benchmark','设备和负载相同时，性能收益会不会以功耗或续航为代价？'),
    (r'量产|产能|良率|commercialization|mass production','量产 良率','production yield','试验或规划中的指标，在量产规模下有无良率和成本记录？'),
    (r'模拟|仿真|simulation|synthetic','真实环境 验证','real world validation','模拟环境的发现，换成真实场景是否仍然成立？'),
    (r'样本|随机|患者|临床|cohort|clinical|randomi[sz]ed','样本 偏差','replication bias','样本选择可能带来哪些偏差，是否有独立重复研究？'),
    (r'基准|跑分|准确率|对照|benchmark|accuracy|baseline','独立 复现','independent replication','更换基准、样本或对照组后，结果是否可复现？'),
    (r'成本|价格|营收|revenue|pricing|cost','实际 成本','total cost','报价和预期节省是否包含部署、维护和人员成本？'),
    (r'产品|用户|可用性|设计|product|usability','用户 反馈','user experience','真实用户反馈是否支持产品介绍，哪些场景难以使用？')
]
MEASURES=[
    ('能耗与续航',r'功耗|能耗|续航|power consumption|energy|battery life','相同设备、负载和运行时间'),
    ('内存需求',r'显存|内存|VRAM|memory usage|peak memory','相同硬件、模型规模和输入长度'),
    ('响应速度',r'延迟|耗时|吞吐|latency|throughput|response time','相同硬件、输入规模和并发量'),
    ('效果与准确率',r'准确率|精度|召回率|accuracy|recall|precision','相同任务、数据集和评测方法'),
    ('生产条件',r'良率|产能|量产|production yield|mass production','相同生产阶段和统计周期'),
    ('成本口径',r'成本|价格|定价|cost|pricing','相同用量、期限和维护范围'),
    ('支持范围',r'兼容|支持|平台|版本|support|compatible|version','相同版本、运行环境和配置'),
    ('实验对象',r'样本|患者|人群|sample size|participants|cohort','相同人群、样本规模和观察时长'),
]


def _text(r):
    return ' '.join([r['title'],r.get('_body') or r.get('desc','')])


def plan(question,terms,first,repo):
    if not first:return dict(reason='首轮没有可供核对的资料，未扩大检索。',terms=[],refs=[],focus='')
    anchors=first[:2]
    if repo:
        cn,en='使用 反馈','user experience'
        reason='查找项目作者之外的使用反馈，核对维护、兼容性和迁移成本。'
    else:
        cn,en='局限 对照','limitations comparison'
        reason='核对主要说法是否有来自其他来源的对照证据，并查找相反结果和适用限制。'
        for pattern,zh,eng,probe in FOCUS:
            matches=[r for r in first if re.search(pattern,_text(r),re.I)]
            if matches:
                cn,en,reason,anchors=zh,eng,probe,matches[:2]
                break
    online=' '.join(r['title']+' '+r.get('desc','') for r in first if r['origin']=='online').casefold()
    known={s.casefold().replace(' ','') for s in research_rank.known_topic(question)}
    safe=[]
    for t in terms[:2]:
        if not re.fullmatch(r'[一-龥A-Za-z0-9 +.#_-]{2,56}',t) or re.search(r'\d{7}|sk-|token|password|gh[pousr]_|github_pat_|密钥|密码',t,re.I):continue
        if (t.casefold().replace(' ','') not in known and t.casefold() not in online
                and not (repo and t==repo.replace('/',' '))):continue
        safe.append(t+' '+(cn if re.search('[一-龥]',t) else en))
    return dict(reason=reason,terms=list(dict.fromkeys(safe)),refs=[r['id'] for r in anchors],focus=cn+' '+en)


def choose(first,candidates,focus):
    host={research_rank._outlet(r) for r in first}
    def score(r):
        text=_text(r).casefold()
        targeted=any(t in text for t in focus.split())
        return (int(bool(NEGATIVE.search(text)))+int(targeted),research_rank._outlet(r) not in host,r['origin']=='online')
    rows=research_rank.additions(first,candidates)
    selected=sorted(rows,key=score,reverse=True)[:6]
    return [dict(r,id=len(first)+i,round=2) for i,r in enumerate(selected,1)]


def _excerpt(r,signal):
    raw=r.get('_body') or r.get('desc') or r.get('title')
    for s in re.split(r'(?<=[。！？])|(?<=[.!?])\s+|\n',raw):
        match=signal.search(s)
        if not match:continue
        start=max(0,match.start()-60)
        text=s[start:start+145].strip()
        return ('…' if start else '')+text+('…' if len(s)>start+145 else '')
    return ''


def cross_checks(first,extra):
    """Use linked passages, never infer consensus or contradiction from a source count."""
    if not first:return []
    out=[]
    def add(label,text,refs):
        out.append(dict(label=label,text=text,refs=refs))
    def cite(rows,signal,label):
        for row in rows:
            line=_excerpt(row,signal)
            if line:
                kind='正文笔记' if row.get('_body') else '来源简介' if row.get('desc') else '标题'
                add(label,kind+' · '+line,[row['id']])
                return row
    claim=cite(first,POSITIVE,'首轮主张') or first[0]
    caution=cite(extra+first,NEGATIVE,'相反结果或局限')
    if not caution:add('反方证据','入选材料中未定位到明确的负面结果或限制说明，不能据此排除反例。',[claim['id']])
    # Compare an actual shared measurement before falling back to outlet diversity.
    for label,pattern,condition in MEASURES:
        key=re.compile(pattern,re.I)
        for a in first:
            left=_excerpt(a,key)
            if not left:continue
            for b in extra+first:
                if research_rank._outlet(a)==research_rank._outlet(b):continue
                right=_excerpt(b,key)
                if not right or left==right:continue
                for r,text,title in ((a,left,'对照'),(b,right,'另一个来源')):
                    if not any(r['id'] in c['refs'] and text in c['text'] for c in out):
                        add(label+' · '+title,text,[r['id']])
                add('可比条件','两项资料都涉及'+label+'。直接比较前应确认两者是否采用'+condition+'，并排除引用同一组数据的情况。',[a['id'],b['id']])
                return out
    peer=next((r for r in extra+first if research_rank._outlet(r)!=research_rank._outlet(claim)),None)
    if peer:
        kind='补充材料' if peer in extra else '另一来源'
        add('交叉核对',kind+'《'+peer['title'][:110]+'》来自不同站点，未识别出可直接对照的共同指标，暂不能确认两条证据相互支持。',[claim['id'],peer['id']])
    else:add('交叉核对','尚无不同站点的材料可对照，无法独立确认主要说法。',[claim['id']])
    return out
