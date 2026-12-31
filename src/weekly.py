"""GitHub Trending, the all-time Stars leaderboard and local weekly snapshots."""
from __future__ import annotations
from datetime import timedelta
from urllib.parse import parse_qs,urlsplit
import json,re

import feeds

URL='https://github.com/trending?since=weekly'
DAILY_URL='https://github.com/trending?since=daily'
MONTHLY_URL='https://github.com/trending?since=monthly'
PERIODS={'weekly':('周榜','this week'),'daily':('日榜','today'),'monthly':('月榜','this month')}
TOTAL_URL='https://github.com/search?q=stars%3A%3E10000+fork%3Afalse&type=repositories&s=stars&o=desc'
REPO=r'[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_.-]{1,100}'
COUNT=r'(?:\d{1,3}(?:,\d{3})+|\d+)'
HISTORY_LIMIT=8

def parse_total(blob,now):
    """Only admit a complete, globally ordered response to the Top 100 endpoint."""
    data=json.loads(blob)
    repos=data.get('items',[])
    if data.get('incomplete_results') is not False or len(repos)!=100:
        raise ValueError('GitHub 总榜未返回完整的 100 个仓库，保留上次总榜')
    rows=[];seen=set();previous=None
    for i,x in enumerate(repos,1):
        name=x.get('full_name','')
        if (not re.fullmatch(REPO,name) or name.split('/')[1] in ('.','..') or
            name.casefold() in seen or x.get('fork') is not False or x.get('private') is not False):
            raise ValueError('GitHub 总榜仓库不符合查询条件')
        seen.add(name.casefold())
        total=x.get('stargazers_count')
        if type(total) is not int or total<=10000 or (previous is not None and total>previous):
            raise ValueError('GitHub 总榜 Star 数或排序异常')
        previous=total
        stamp=feeds.stamp(x.get('pushed_at')) or feeds.stamp(x.get('created_at'))
        if not stamp or stamp>now+timedelta(minutes=1):raise ValueError('GitHub 总榜时间异常')
        stats=dict(rank=i,total=total,language=feeds.clean(x.get('language'))[:64],archived=bool(x.get('archived')))
        rows.append(dict(title=name,url='https://github.com/'+name,kind='项目',desc=feeds.clean(x.get('description'))[:300],
                         time=feeds.fmt(stamp),label='最近推送' if x.get('pushed_at') else '仓库创建',starboard=stats,
                         repoTopics=[feeds.clean(t)[:60] for t in (x.get('topics') or [])[:20]]))
    return rows

def period(url):
    # Legacy weekly sources had no period field. Only accept the configured periods.
    since=parse_qs(urlsplit(url or '').query).get('since',['weekly'])[0]
    if since not in PERIODS:raise ValueError('不支持的 GitHub Trending 周期')
    return since

def parse_board(blob,now,url=''):
    """Reject partial pages or counters from another period."""
    since=period(url)
    label,counter=PERIODS[since]
    text=blob.decode('utf-8','replace')
    cards=re.findall(r'<article\b[^>]*>(.*?)</article\s*>',text,re.S|re.I)
    if not cards:raise ValueError(f'GitHub {label}没有可识别的仓库，保留上次结果')
    result=[];seen=set()
    for rank,card in enumerate(cards,1):
        heading=re.search(r'<h[23]\b[^>]*>(.*?)</h[23]\s*>',card,re.S|re.I)
        repo=re.search(r'\shref=["\']/('+REPO+r')/?["\']',heading[1] if heading else '',re.I)
        if not repo or repo[1].split('/')[1] in ('.','..') or repo[1].casefold() in seen:
            raise ValueError(f'GitHub {label}仓库地址发生变化或重复')
        name=repo[1];seen.add(name.casefold())
        star_link=re.search(r'<a\b[^>]*\shref=["\']/'+re.escape(name)+r'/stargazers/?["\'][^>]*>(.*?)</a\s*>',card,re.S|re.I)
        total=feeds.clean(star_link[1]) if star_link else ''
        # Only count stars below the stargazers link, never a number in a description.
        growth=re.search(r'(?<![\d,.])('+COUNT+r')\s+stars?\s+'+counter+r'\b',feeds.clean(card[star_link.end():]),re.I) if star_link else None
        if not re.fullmatch(COUNT,total) or not growth:
            raise ValueError(f'GitHub {label}缺少对应周期或累计 Star 数，保留上次结果')
        language=re.search(r'<span\b[^>]*itemprop=["\']programmingLanguage["\'][^>]*>(.*?)</span>',card,re.S|re.I)
        description=re.search(r'<p\b[^>]*>(.*?)</p\s*>',card,re.S|re.I)
        desc=feeds.clean(description[1]) if description else ''
        meta=dict(rank=rank,period=since,added=int(growth[1].replace(',','')),total=int(total.replace(',','')),
                  language=feeds.clean(language[1])[:64] if language else '')
        result.append(dict(title=name,kind='项目',url='https://github.com/'+name,desc=desc[:320],
                           label=label+'采集',time=feeds.fmt(now),trend=meta))
    return result

def attach_previous(ret,prior):
    """Compare only with the last successful refresh of this exact source."""
    if not prior or not prior.get('success') or not prior.get('rows') or ret.get('status')=='error':return
    if prior.get('url')!=ret.get('url'):return
    ranks={r['url']:r.get('trend',r.get('starboard',{})).get('rank') for r in prior['rows']}
    if all(type(rank) is int and rank>0 for rank in ranks.values()):
        ret['previous']=dict(asOf=prior['success'],ranks=ranks)

# The catalog adds concise Chinese annotations to known projects. Membership, ranking and
# counters come exclusively from the current GitHub response. New repos use topic guidance.
def load_notes():
    try:
        notes=json.loads((feeds.ROOT/'config'/'repo_notes.json').read_text(encoding='utf-8-sig'))
        return {k.casefold():v for k,v in notes.items() if isinstance(v,list) and 2<=len(v)<=3 and all(isinstance(x,str) for x in v)}
    except (OSError,ValueError,AttributeError):
        return {}

GUIDES=[
    (r'coding agent|codex|claude code|编程|code review','AI 编程','用一条有现成测试的需求，比较助手介入前后的修改量和测试结果。'),
    (r'\brag\b|retrieval|embedding|document|ocr|检索|文档','文档检索','适合搭建知识库的团队，先用带标准答案的问题检查引用能否回到原文。'),
    (r'inference|training|quantiz|gpu\b|推理|训练','模型工程','适合模型工程师，优先核对硬件要求，再比较同一工作负载下的时延和显存。'),
    (r'voice|speech|audio|语音','语音处理','可用一小段有背景噪声的录音，检查人名和数字的识别效果。'),
    (r'image|video|vision|motion|diffusion|图像|视频','多模态','适合内容团队，用同一组素材对比生成时间和多次输出的一致性。'),
    (r'agent|mcp\b|智能体','智能体','适合研究工作流自动化，先比较同一个多步任务的完成率和人工接管次数。'),
    (r'benchmark|evaluat|评测','评测工具','适合选型时使用，先检查任务样例是否接近你的真实场景。'),
]
SPECIALIST=re.compile(r'vulnerab|pentest|reverse.engineer|offensive security|malware|exploit|trading|stock market|交易|漏洞|渗透',re.I)

def annotate(r,notes):
    name=r['title'].casefold()
    text=r['title']+' '+r['desc']
    signals=text+' '+' '.join(r.get('repoTopics',[]))
    ai=bool(feeds.AI.search(signals) or feeds.REGIONAL.search(signals) or re.search(r'\bagentic\b|machine.learning|模型训练|deep.learning|pytorch|transformers\b|stable.diffusion',signals,re.I))
    category,why=next(((kind,note) for pattern,kind,note in GUIDES if re.search(pattern,text,re.I)),
                      ('AI 应用','适合关注 AI 落地的开发者，先核对示例的输入输出、运行环境和许可证。') if ai else ('开源项目',''))
    summary=r['desc'] or '仓库暂未提供简介。'
    if name in notes:
        category,summary=notes[name][:2]
        if len(notes[name])==3:why=notes[name][2]
    return dict(ai=ai,topic=category,summary=summary,why='' if SPECIALIST.search(text) or r.get('starboard',{}).get('archived') else why)

def recommend(rows):
    """One project per AI use case first, keeping the source's order within each pass."""
    candidates=[r for r in rows if r['ai'] and r['why']]
    choices=[];topics=set()
    for r in candidates:
        if r['topic'] in topics:continue
        topics.add(r['topic']);choices.append(r)
    choices.extend(r for r in candidates if r not in choices)
    return [r['uid'] for r in choices[:3]]

def linked_rows(source,items,key):
    notes=load_notes()
    by_link={link:item for item in items for name,link in item['refs'] if name==source['name']}
    rows=[]
    for raw in source['rows']:
        item=by_link.get(raw['url'])
        if not item:continue
        rows.append(dict(uid=item['uid'],title=raw['title'],url=raw['url'],desc=raw['desc'],intro=item.get('intro',''),
                         score=item['score'],rating=item['rating'],**raw[key],**annotate(raw,notes)))
    return rows if len(rows)==len(source['rows']) else []

def latest(source,items,now,url,key='trend'):
    date=source.get('success') if source else None
    rows=linked_rows(source,items,key) if date else []
    return dict(url=url,asOf=date,rows=rows,picks=recommend(rows),
                previous=(source or {}).get('previous'),
                stale=not rows or source['status'] in ('error','paused') or now-feeds.stamp(date)>timedelta(days=1))

def build(sources,items,now,history):
    """Keep the last confirmed board for each observed ISO week, never add rolling counts."""
    trending={period(s.get('url')):s for s in sources.values() if s['mode']=='trending'}
    source=trending.get('weekly')
    weeks=list(history) if trending else []
    stale=not source or source['status'] in ('error','paused')
    date=source.get('success') if source else None
    if date and (not stale or not weeks):
        rows=linked_rows(source,items,'trend')
        if rows:
            key=feeds.stamp(date).strftime('%G-W%V')
            snapshot=dict(week=key,asOf=date,rows=rows,picks=recommend(rows),previous=source.get('previous'))
            weeks=[snapshot]+[w for w in weeks if w['week']!=key and w['asOf']<date]
        else:stale=True
    total=next((s for s in sources.values() if s['mode']=='starboard'),None)
    return dict(url=URL,stale=stale or not weeks or now-feeds.stamp(weeks[0]['asOf'])>timedelta(days=1),
                weeks=weeks[:HISTORY_LIMIT],overall=latest(total,items,now,TOTAL_URL,'starboard'),
                daily=latest(trending.get('daily'),items,now,DAILY_URL),
                monthly=latest(trending.get('monthly'),items,now,MONTHLY_URL))

def total_digest(board,full=False):
    data=board['overall']
    lines=['# GitHub 累计 Star 总榜' if full else '## GitHub 总榜推荐','']
    if not data['rows']:return lines+['暂未取得总榜数据。','']
    time=data['asOf'][:16].replace('T',' ')
    prefix='本轮未能刷新，沿用 ' if data['stale'] else ''
    lines+=[f'{prefix}{time} 北京时间采集 · [GitHub 公开仓库]({TOTAL_URL}) · 排除 Fork，按累计 Star 取前 100 名。','']
    rows=data['rows'];lookup={r['uid']:r for r in rows}
    for uid in data['picks']:
        r=lookup[uid]
        lines.append(f"- [{r['title']}]({r['url']}) · 全站第 {r['rank']} 名 · {r['total']:,} Star · 阅读评分 {r['score']}。{r['summary']} {r['why']}")
    if not full:return lines+['','[查看完整 GitHub 总榜](GitHub总榜.md)','']
    lines+=['','## 累计 Star 前 100 名','','| 排名 | 仓库 | 语言 | 累计 Star | 阅读评分 | 方向 |',
            '|---:|---|---|---:|---:|---|']
    for r in rows:
        language=r['language'].replace('|','/') or '—'
        lines.append(f"| {r['rank']} | [{r['title']}]({r['url']}) | {language} | {r['total']:,} | {r['score']} | {r['topic']} |")
    return lines+['']

def digest(board,full=False):
    lines=['# GitHub 每周热门项目' if full else '## GitHub 周榜推荐','']
    if not board['weeks']:return lines+['暂未取得 GitHub 周榜。','']
    w=board['weeks'][0];rows=w['rows']
    lookup={r['uid']:r for r in rows}
    stamp=w['asOf'][:16].replace('T',' ')
    prefix='本轮未能刷新，沿用 ' if board['stale'] else ''
    lines+=[f"{prefix}{stamp} 北京时间采集 · [GitHub Trending 周榜]({URL}) · {len(rows)} 个项目",'']
    for uid in w['picks']:
        r=lookup[uid]
        lines.extend([f"- [{r['title']}]({r['url']}) · 官方第 {r['rank']} 名 · 本周 +{r['added']:,} Star · 阅读评分 {r['score']}。{r['summary']} {r['why']}"])
    if not w['picks']:lines.append('本期未找到适合自动推荐的 AI 项目，可查阅官方排名。')
    lines.append('')
    if not full:return lines+['[查看完整 GitHub 周榜](GitHub周榜.md)','']
    leader=max(rows,key=lambda r:r['added'])
    lines+=[f"本期榜内周增 Star 最多的是 [{leader['title']}]({leader['url']})，新增 {leader['added']:,}。",'',
            '## 全部上榜项目','',
            '| 官方排名 | 仓库 | 语言 | 本周新增 Star | 累计 Star | 阅读评分 | 方向 |',
            '|---:|---|---|---:|---:|---:|---|']
    for r in rows:
        language=r['language'].replace('|','/') or '—'
        lines.append(f"| {r['rank']} | [{r['title']}]({r['url']}) | {language} | +{r['added']:,} | {r['total']:,} | {r['score']} | {r['topic']} |")
    return lines+['','推荐优先考虑官方排名靠前、用途不同的 AI 研究、开发和应用项目。新增 Star 取自 GitHub 的本周统计。阅读评分用于选读，项目的安全性和实际表现仍需自行核验。','']
