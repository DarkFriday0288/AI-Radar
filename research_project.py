"""Read-only GitHub project assessment. Never clone a repository or run its code."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json,re
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request,build_opener

import feeds
from research_sources import _NoRedirect

REPO=r'([a-zA-Z0-9][a-zA-Z0-9-]{0,38})/([a-zA-Z0-9_.-]{1,100})'
QUESTION=r'(?: 项目有哪些近期更新、真实使用反馈和同类替代方案？| 项目评测)?'
ENDPOINTS={'meta':('仓库信息',''),'release':('公开发布','/releases?per_page=5'),
           'issues':('开放问题','/issues?state=open&sort=updated&direction=desc&per_page=15')}


def name(question):
    match=re.fullmatch(r'(?:https://github\.com/)?'+REPO+r'/?'+QUESTION,question.strip(),re.I)
    if not match or match[2] in ('.','..'):return ''
    repo='/'.join(match.groups())
    if re.search(r'\d{11}|(?:^|/)(?:sk-|gh[pousr]_|github_pat_)',repo,re.I):return ''
    return repo


def _api(repo,key):
    if name(repo)!=repo or key not in ENDPOINTS:raise ValueError('无效项目')
    url='https://api.github.com/repos/'+repo+ENDPOINTS[key][1]
    req=Request(url,headers={'User-Agent':feeds.UA,'Accept':'application/vnd.github+json'})
    with build_opener(_NoRedirect).open(req,timeout=6) as res:
        body=res.read(1024*1024+1)
    if len(body)>1024*1024:raise ValueError('响应过大')
    return json.loads(body)


def _short(value,n=190):
    text=feeds.clean(value) if isinstance(value,str) else ''
    text=re.sub(r'https?://\S+','',text).strip()
    return text[:n].rstrip()+('…' if len(text)>n else '')


def _date(value,now):
    if not isinstance(value,str):return ''
    when=feeds.stamp(value)
    return feeds.fmt(when)[:10] if when and when<=now+timedelta(minutes=5) else ''


def _data(key,raw,repo,now):
    root='https://github.com/'+repo
    if key=='meta':
        if (not isinstance(raw,dict) or raw.get('private') is not False or
                str(raw.get('full_name')).casefold()!=repo.casefold()):raise ValueError()
        lic=raw.get('license')
        license_id=_short(lic.get('spdx_id'),45) if isinstance(lic,dict) else ''
        if license_id in ('NOASSERTION','OTHER'):license_id=''
        return dict(url=root,description=_short(raw.get('description'),260),
                    language=_short(raw.get('language'),40),license=license_id,
                    archived=raw.get('archived') is True,pushed=_date(raw.get('pushed_at'),now),
                    created=_date(raw.get('created_at'),now))
    if not isinstance(raw,list):raise ValueError()
    samples=[]
    for item in raw[:15]:
        if not isinstance(item,dict):continue
        if key=='release':
            if item.get('draft') or item.get('prerelease'):continue
            tag=item.get('tag_name')
            date=_date(item.get('published_at'),now)
            if not isinstance(tag,str) or not tag or len(tag)>120 or tag in ('.','..') or not date:continue
            samples.append(dict(date=date,title=_short(tag,75),url=root+'/releases/tag/'+quote(tag,safe=''),
                                desc=_short(item.get('name') or item.get('body'))))
        else:
            if 'pull_request' in item or item.get('state')!='open':continue
            number=item.get('number')
            title=_short(item.get('title'),150)
            date=_date(item.get('updated_at'),now)
            if not title or not date or type(number) is not int or number<1:continue
            samples.append(dict(date=date,title=title,url=root+'/issues/'+str(number),number=number))
    unique={v['url']:v for v in samples}
    return sorted(unique.values(),key=lambda r:r['date'],reverse=True)[:1 if key=='release' else 2]


def collect(repo,now):
    """Bounded snapshots, not a census. The ordinary fulltext reader handles README."""
    def get(key):
        check=dict(name='GitHub · '+ENDPOINTS[key][0],status='error',count=0,error='暂时无法读取')
        try:
            data=_data(key,_api(repo,key),repo,now)
            check.update(status='ok',count=1 if key=='meta' else len(data),error='')
            return key,data,check
        except HTTPError as exc:check['error']='HTTP '+str(exc.code)
        except Exception:pass
        return key,None,check
    facts={};checks=[];rows=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for key,data,check in pool.map(get,ENDPOINTS):
            checks.append(check)
            if data is not None:facts[key]=data
    def row(url,title,desc,label):
        rows.append(dict(title=title,desc=desc,kind='项目',label=label,source='GitHub · '+repo,
                         url=url,time=feeds.fmt(now),origin='online'))
    m=facts.get('meta')
    if m:
        info=[m['description'],m['language'],'最近推送 '+m['pushed'] if m['pushed'] else '',
              '创建于 '+m['created'] if m['created'] else '','已归档' if m['archived'] else '',
              '许可证 '+m['license'] if m['license'] else '未识别标准许可证']
        row(m['url'],repo,' · '.join(filter(None,info)),'仓库状态快照')
    for r in facts.get('release',[]):
        row(r['url'],repo+' · '+r['title'],'发布于 '+r['date']+'。'+r['desc'],'发布记录快照')
    for r in facts.get('issues',[]):
        row(r['url'],repo+' · #'+str(r['number'])+' '+r['title'],
            '截至采集时仍开放，最近更新于 '+r['date']+'。问题报告有待复核。','用户反馈快照')
    return rows,facts,checks


def _trial(text):
    for pattern,plan in [
        (r'retriev|embedding|知识库|RAG\b|搜索','用十道有出处的公开问题测试，记录答对数量、引用是否可查和无答案时的表现。'),
        (r'agent|coding|自动化|assistant|智能体','选一个可撤回的任务，用模拟数据比较人工与辅助流程，记录耗时、错误和需要接管的次数。'),
        (r'inference|推理|training|模型训练','固定设备和输入规模，比较峰值内存、响应时间与结果正确性。'),
        (r'video|image|audio|视频|图像|音频','选三份公开素材，比较输出质量、处理时间和格式兼容性。'),
        (r'feed|news|RSS|新闻','挑选五个已知来源，对比漏收、重复条目、原文可达性和人工筛选时间。')]:
        if re.search(pattern,text,re.I):return plan
    return '选一个常见任务和一个失败场景，用公开样例对比现有方案，记录耗时、错误、所需权限和撤回成本。'


def review(repo,facts,evidence,now,days,local):
    root='https://github.com/'+repo
    by_link={r['url'].rstrip('/').casefold():r for r in evidence}
    main=by_link.get(root.casefold(),{})
    meta=facts.get('meta',{})
    out=[]
    def add(label,text,*links):
        ids=[by_link[url.casefold()]['id'] for url in links if url.casefold() in by_link]
        out.append(dict(label=label,text=text,refs=list(dict.fromkeys(ids))))
    desc=meta.get('description') or main.get('desc','')
    note=main.get('_body','').split('\n')[0][:200]
    if note:add('用途与条件',('项目自述 · '+desc[:220]+'。' if desc and desc not in note else '')+'README 要点 · '+note,root)
    elif desc:add('用途与条件','项目简介 · '+desc[:260]+'。未取得可核对的 README 要点。',root)
    else:add('用途与条件','当前证据缺少项目说明，暂不能确认适用场景。')
    since=feeds.fmt(now-timedelta(days=days))[:10]
    pushed=meta.get('pushed')
    releases=facts.get('release',[])
    issues=facts.get('issues',[])
    if meta:
        labels=[t for t in (meta['language'],meta['license'] or '许可证待核实',
                '创建于 '+meta['created'] if meta['created'] else '',
                '最近推送 '+pushed if pushed else '推送日期未知') if t]
        add('维护状态',' · '.join(labels)+'。推送时间只能反映代码库活动。',root)
    if releases:
        rel=releases[0]
        outside='，在所选时间范围之前' if rel['date']<since else ''
        add('发布情况','近期样本中的正式版 '+rel['title']+' 发布于 '+rel['date']+outside+'。',rel['url'])
    elif 'release' in facts:
        add('发布情况','最近返回的至多五条发布记录中未找到正式版，仍需核对版本标签。',root)
    if meta.get('archived'):
        verdict='仓库已归档，优先考虑仍有维护的替代项目。'
    elif pushed and pushed>=since and releases:
        verdict='近期有代码推送，也能查到正式版，可进入小范围验证。兼容性和稳定性仍需实测。'
    elif pushed and pushed<since:
        verdict='所选时段没有看到代码推送。采用前先核实后续维护安排。'
    elif pushed:
        verdict='近期有仓库活动，正式版的发布情况仍待核对。'
    else:
        verdict='缺少近期维护记录，暂无法判断项目成熟度。'
    add('成熟度判断',verdict,root,*[v['url'] for v in releases])
    if issues:
        for issue in issues:
            add('开放问题','#'+str(issue['number'])+' '+issue['title']+'（'+issue['date']+' 更新）。这是待核实的个案。',issue['url'])
    elif 'issues' in facts:add('开放问题','最近更新的样本中未见开放问题，样本已排除拉取请求，仍可能遗漏其他问题。',root)
    else:add('开放问题','未能读取公开问题，用户反馈和兼容性风险尚待确认。')
    if meta and not meta.get('license'):add('授权风险','未识别标准许可证。复制、分发或商用前请先核实授权范围。',root)
    add('试用建议',_trial(desc+' '+note+' '+repo),root)
    return dict(repo=repo,items=out,scope=('仅使用本地资料，未查询 GitHub。' if local else
                '仓库状态按采集日记录。最多查看五条发布记录、十五条开放条目，排除拉取请求后显示两个问题。')+
                '未运行仓库代码，未做性能或安全测试。')
