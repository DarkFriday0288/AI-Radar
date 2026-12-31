"""Query fixed public search APIs on demand, independent from full feed refresh."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
import gzip
import io
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree as ET

import feeds
from subscriptions import valid_url

ENDPOINTS = {
    'cn': ('Google 新闻 · 中文','https://news.google.com/rss/search'),
    'en': ('Google 新闻 · 英文','https://news.google.com/rss/search'),
    'arxiv': ('arXiv','https://export.arxiv.org/api/query'),
    'openalex': ('OpenAlex','https://api.openalex.org/works'),
    'crossref': ('Crossref','https://api.crossref.org/works'),
    'europe': ('Europe PMC','https://www.ebi.ac.uk/europepmc/webservices/rest/search'),
    'github': ('GitHub','https://api.github.com/search/repositories'),
    'hn': ('Hacker News','https://hn.algolia.com/api/v1/search'),
}
LIMIT = 3 * 1024 * 1024
HAN = re.compile('[一-龥]')
STOP = {'a','an','to','the','of','on','in','for','or','and','with','recent','new','latest',
        'research','advances','developments','progress'}
MAX_ROWS = 24


def _keywords(terms):
    if isinstance(terms,str):terms=[terms]
    cleaned=[]
    for item in list(terms)[:8]:
        if not isinstance(item,str) or re.search(r'://|@|[\x00-\x1f]|www\.',item,re.I):continue
        value=unicodedata.normalize('NFKC',item.strip())[:96]
        words=re.findall(r'[\w][\w+#.-]*',value)
        term=' '.join(w for w in words[:12] if w.lower() not in STOP)
        if term and term not in cleaned:cleaned.append(term)
    if not cleaned:raise ValueError('请提供可检索的领域关键词。')
    zh=next((s for s in cleaned if HAN.search(s)),cleaned[0])
    en=next((s for s in cleaned if not HAN.search(s) and re.search('[A-Za-z]',s)),cleaned[0])
    return zh,en


def _queries(terms,days,now):
    if type(days) is not int or days not in (7,30,90,365):raise ValueError('不支持的时间范围')
    zh,en=_keywords(terms)
    start=now-timedelta(days=days)
    since=start.date().isoformat()
    until=now.date().isoformat()
    words=en.split()[:6]
    return {
        'cn':dict(q=f'{zh} when:{days}d',hl='zh-CN',gl='CN',ceid='CN:zh-Hans'),
        'en':dict(q=f'{en} when:{days}d',hl='en-US',gl='US',ceid='US:en'),
        'arxiv':dict(search_query=' AND '.join(f'all:"{w}"' for w in words),
                     sortBy='submittedDate',sortOrder='descending',max_results=MAX_ROWS),
        'openalex':dict(search=en,filter=f'from_publication_date:{since},to_publication_date:{until}',
                        per_page=MAX_ROWS,select='id,doi,title,publication_date,primary_location,best_oa_location,abstract_inverted_index'),
        'crossref':{'query.title':en,'filter':f'from-pub-date:{since},until-pub-date:{until}',
                    'select':'DOI,title,abstract,publisher,container-title,published-online,published,URL','rows':MAX_ROWS},
        'europe':dict(query=' AND '.join(f'TITLE_ABS:"{w}"' for w in words)+f' AND FIRST_PDATE:[{since} TO {until}]',
                      format='json',resultType='core',pageSize=16),
        'github':dict(q=f'{en} pushed:>={since} archived:false fork:false',sort='stars',order='desc',per_page=MAX_ROWS),
        'hn':dict(query=en,numericFilters='created_at_i>'+str(int(start.timestamp())),tags='story',hitsPerPage=16),
    }


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def _download(key,params):
    # User input is encoded into query values only. Never follow result links or redirects.
    endpoint=ENDPOINTS[key][1]
    url=endpoint+'?'+urlencode(params)
    headers={'User-Agent':feeds.UA,'Accept-Encoding':'gzip','Accept':'*/*'}
    try:
        with build_opener(_NoRedirect).open(Request(url,headers=headers),timeout=10) as response:
            blob=response.read(LIMIT+1)
    except HTTPError:
        raise
    except URLError as exc:
        if os.name!='nt' or not isinstance(exc.reason,(ssl.SSLCertVerificationError,FileNotFoundError)):raise
        # Windows' system certificate store can supply intermediates absent from Python.
        executable=Path(os.environ['SystemRoot'])/'System32/curl.exe'
        cmd=[str(executable),'-q','--proto','=https','-fsS','--connect-timeout','4','--max-time','10',
             '--max-filesize',str(LIMIT),'-A',feeds.UA,'--',url]
        result=subprocess.run(cmd,capture_output=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:raise ConnectionError('请求未完成') from exc
        blob=result.stdout
    if len(blob)>LIMIT:raise ValueError('响应过大')
    if blob.startswith(b'\x1f\x8b'):
        with gzip.GzipFile(fileobj=io.BytesIO(blob)) as stream:blob=stream.read(LIMIT+1)
        if len(blob)>LIMIT:raise ValueError('响应过大')
    return blob


def _abstract(index):
    if not isinstance(index,dict):return ''
    positions={}
    for word,ids in index.items():
        if isinstance(ids,list):
            for i in ids:
                if type(i) is int and 0<=i<450:positions[i]=word[:120]
    return ' '.join(positions[i] for i in sorted(positions))


def _doi(value):
    value=str(value or '').strip()
    value=re.sub(r'^https?://(?:dx\.)?doi\.org/','',value,flags=re.I)
    if not re.fullmatch(r'10\.\d{4,9}/[^\s<>"\\]+',value):return ''
    if re.fullmatch(r'10\.48550/arxiv\.\d{4}\.\d{4,5}(?:v\d+)?',value,re.I):
        return 'https://arxiv.org/abs/'+value.split('.',2)[-1]
    return 'https://doi.org/'+quote(value,safe='/;()-.:')


def _parts(row,key):
    dates=(row.get(key) or {}).get('date-parts') or []
    if not dates or len(dates[0])!=3:return ''
    return datetime(*dates[0]).date().isoformat()


def _first(value):
    if isinstance(value,list):return value[0] if value else ''
    return value if isinstance(value,str) else ''


def _extract(key,item):
    if key in ('cn','en','arxiv'):
        title,url,date,desc,label=item
        if key=='arxiv':
            if not re.fullmatch(r'https?://(?:export\.)?arxiv\.org/abs/[\w./-]+',url):return
            return title,url,date,desc,'arXiv','论文','预印本首次提交'
        media=desc.removeprefix('原媒体 · ').strip()
        if urlsplit(url).hostname!='news.google.com':return
        return title,url,date,'',media or ENDPOINTS[key][0],'产业' if feeds.BUSINESS.search(title) else '新闻','报道发布'
    r=item
    if key=='github':
        repo=r['full_name']
        if r.get('private') or r.get('archived') or r.get('fork') or not re.fullmatch(r'[\w.-]+/[\w.-]+',repo):return
        url='https://github.com/'+repo
        if r['html_url'].casefold()!=url.casefold():return
        source='GitHub · '+repo.split('/')[0]
        desc=' · '.join(s for s in (r.get('description'),r.get('language'),'★ '+str(int(r['stargazers_count']))) if s)
        return repo,url,r.get('pushed_at'),desc,source,'项目','最近代码推送'
    if key=='hn':
        post=str(r['objectID'])
        if not post.isdigit():return
        # The submission is dated, the external article may be older.
        return r.get('title'),'https://news.ycombinator.com/item?id='+post,r.get('created_at'),r.get('story_text'),'Hacker News','技术','社区提交'
    if key=='openalex':
        loc=r.get('primary_location') or {}
        source=(loc.get('source') or {}).get('display_name') or 'OpenAlex'
        url=_doi(r.get('doi')) or loc.get('landing_page_url') or r.get('id')
        return r['title'],url,r.get('publication_date'),_abstract(r.get('abstract_inverted_index')),source,'论文','收录的发表日'
    if key=='crossref':
        day=_parts(r,'published-online')
        source=_first(r.get('container-title')) or r.get('publisher') or 'Crossref'
        return (_first(r['title']),_doi(r.get('DOI')) or r.get('URL'),day or _parts(r,'published'),
                r.get('abstract'),source,'论文','在线发表日' if day else '发表日')
    if key=='europe':
        url=_doi(r.get('doi'))
        if not url and re.fullmatch(r'[A-Z]{2,5}',r.get('source','')) and re.fullmatch(r'\w+',r.get('id','')):
            url='https://europepmc.org/article/'+r['source']+'/'+r['id']
        journal=(r.get('journalInfo') or {}).get('journal') or {}
        return r['title'],url,r.get('firstPublicationDate'),r.get('abstractText'),journal.get('title') or 'Europe PMC','论文','首次发表日'


def _records(key,blob):
    if key in ('cn','en','arxiv'):
        if b'\x00' in blob:raise ValueError('非法 XML')
        mode='feed' if key=='arxiv' else 'newsrss'
        return feeds.xml_rows(blob,{'mode':mode})
    data=json.loads(blob)
    if key=='crossref':items=data['message']['items']
    elif key=='europe':items=data['resultList']['result']
    else:items=data[{'github':'items','hn':'hits','openalex':'results'}[key]]
    if not isinstance(items,list):raise ValueError('列表格式错误')
    return items


def _open_urls(key,item):
    if key=='openalex':
        for where in ('best_oa_location','primary_location'):
            loc=item.get(where)
            if isinstance(loc,dict) and loc.get('is_oa') is True:
                yield loc.get('pdf_url')
                yield loc.get('landing_page_url')
    if key=='europe' and item.get('isOpenAccess')=='Y':
        pmcid=item.get('pmcid')
        if isinstance(pmcid,str) and re.fullmatch(r'PMC[0-9]+',pmcid):
            yield 'https://www.ebi.ac.uk/europepmc/webservices/rest/'+pmcid+'/fullTextXML'
        links=item.get('fullTextUrlList') or {}
        if isinstance(links,dict):
            for loc in links.get('fullTextUrl') or []:
                if isinstance(loc,dict) and loc.get('availabilityCode') in ('OA','F'):yield loc.get('url')


def _parse(key,blob,now,days):
    result={}
    for item in _records(key,blob):
        try:
            raw=_extract(key,item)
            if not raw:continue
            title,url,date,desc,source,kind,label=raw
            dt=feeds.stamp(date)
            if not dt or dt>now or now-dt>timedelta(days=days):continue
            url=feeds.safe_url(url)
            if not valid_url(url):continue
            title=feeds.clean(title)
            if not title:continue
            desc=feeds.clean(desc)
            if desc==title:desc=''
            if len(desc)>1800:desc=desc[:1799].rstrip()+'…'
            source=feeds.clean(source)[:110] or ENDPOINTS[key][0]
            result[url]=dict(title=title[:360],url=url,source=source,desc=desc,time=feeds.fmt(dt),
                             kind=kind,label=label,provider=ENDPOINTS[key][0])
            links=list(dict.fromkeys(loc for loc in _open_urls(key,item) if valid_url(loc) and loc!=url))
            if links:result[url]['open_urls']=links[:3]
            if len(result)>=MAX_ROWS:break
        except (ValueError,KeyError,TypeError,AttributeError,IndexError,OverflowError):
            continue
    return list(result.values())


def _query(key,params,now,days):
    name=ENDPOINTS[key][0]
    try:
        items=_parse(key,_download(key,params),now,days)
        return items,dict(name=name,status='ok',count=len(items),error='')
    except HTTPError as exc:
        error=f'HTTP {exc.code}'
    except (TimeoutError,subprocess.TimeoutExpired):
        error='请求超时'
    except (ConnectionError,URLError,OSError):
        error='连接失败'
    except (TypeError,ValueError,AttributeError,KeyError,ET.ParseError,EOFError):
        error='响应格式异常'
    # Some exception texts contain a query or a complete URL. No such text is persisted.
    return [],dict(name=name,status='error',count=0,error=error)


def search(terms,days,now,progress=None):
    """Search one short topic in Chinese + English. Never write to the dashboard archive."""
    now=feeds.stamp(now)
    if not now:raise ValueError('缺少检索时间')
    plan=_queries(terms,days,now)
    return _run(plan,days,now,progress)


def supplement(terms,days,now,project=False,progress=None):
    """Second pass is restricted to three indexes with at most eight hits each."""
    options=_queries(terms,days,now)
    keys=('cn','en','hn' if project else 'openalex')
    plan={k:options[k] for k in keys}
    if project:plan['hn']['hitsPerPage']=8
    else:plan['openalex']['per_page']=8
    return _run(plan,days,now,progress,cap=8)


def _run(plan,days,now,progress,cap=MAX_ROWS):
    results={}
    if progress is not None:progress(0,len(plan))
    with ThreadPoolExecutor(max_workers=8) as pool:
        jobs={pool.submit(_query,k,p,now,days):k for k,p in plan.items()}
        for done,job in enumerate(as_completed(jobs),1):
            key=jobs[job]
            try:results[key]=job.result()
            except Exception:
                results[key]=([],dict(name=ENDPOINTS[key][0],status='error',count=0,error='检索失败'))
            if progress is not None:progress(done,len(jobs))
    unique={};checks=[]
    for key in plan:
        rows,check=results[key]
        checks.append(check)
        for row in rows[:cap]:
            url=row['url']
            if url not in unique:unique[url]=row
            else:
                if len(row['desc'])>len(unique[url]['desc']):unique[url]['desc']=row['desc']
                if row.get('open_urls'):
                    unique[url]['open_urls']=list(dict.fromkeys(unique[url].get('open_urls',[])+row['open_urls']))[:3]
    return list(unique.values()),checks
