"""Optional Hacker News reading notes for a manual refresh, separate from scored items."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
import re
from time import monotonic
from urllib.request import HTTPRedirectHandler,Request,build_opener

import feeds

ITEM='https://hacker-news.firebaseio.com/v0/item/{}.json'
THREAD='https://news.ycombinator.com/item?id={}'
MAX_STORIES=5
MAX_COMMENTS=3
MAX_BYTES=256*1024
BUDGET=8.0


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def _id(value):
    digits=str(value)
    return digits if re.fullmatch(r'[1-9][0-9]{0,11}',digits) else ''


def _fetch(key,timeout):
    # Article links and user-generated URLs are never requested.
    if not _id(key):raise ValueError('无效的 HN 编号')
    req=Request(ITEM.format(key),headers={'User-Agent':feeds.UA,'Accept':'application/json'})
    with build_opener(NoRedirect).open(req,timeout=timeout) as response:
        body=response.read(MAX_BYTES+1)
    if len(body)>MAX_BYTES:raise ValueError('HN 讨论超出大小限制')
    data=json.loads(body)
    if isinstance(data,dict) and _id(data.get('id'))==key:return data


def _batch(keys,deadline):
    def read(key):
        remaining=deadline-monotonic()
        if remaining<0.15:return None
        try:
            return _fetch(key,min(remaining,3.0))
        except Exception:
            # Individual comments may time out, disappear or contain malformed JSON.
            return None
    ids=list(dict.fromkeys(keys))
    if not ids:return {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        return dict(zip(ids,pool.map(read,ids)))


def _candidates(sources,now):
    recent=feeds.fmt(now-timedelta(days=7))
    rows=[]
    for s in sources.values():
        if s.get('mode')!='hn' or s.get('status') not in ('ok','cached'):continue
        for r in s.get('rows',[]):
            if not _id(r.get('hnId')) or not r.get('url') or not r.get('title'):continue
            if not isinstance(r.get('time'),str) or not recent<=r['time']<=feeds.fmt(now):continue
            if type(r.get('hnComments')) is not int or r['hnComments']<3:continue
            if type(r.get('hnPoints')) is not int or r['hnPoints']<1:continue
            rows.append(r)
    seen=set()
    for r in sorted(rows,key=lambda x:(x['hnPoints'],x['hnComments'],x['time']),reverse=True):
        key=_id(r['hnId'])
        if key in seen or r['url'] in seen:continue
        seen.update([key,r['url']])
        yield r


def _comment(item,story_id,rank):
    if not item or item.get('deleted') or item.get('dead') or item.get('type')!='comment':return None
    if _id(item.get('parent'))!=story_id:return None
    author=feeds.clean(item.get('by'))
    text=feeds.clean(feeds.clean(item.get('text')))
    if not author or not text or text in ('[deleted]','[dead]'):return None
    if len(text)>480:text=text[:479].rstrip()+'…'
    return dict(author=author[:80],url=THREAD.format(item['id']),text=text,rank=rank)


def collect(sources,previous,now):
    """Return notes keyed by the exact source URL. Call only on manual network refreshes."""
    cutoff=feeds.fmt(now-timedelta(days=7))
    fresh=feeds.fmt(now-timedelta(hours=6))
    cache={link:d for link,d in (previous if isinstance(previous,dict) else {}).items()
           if isinstance(d,dict) and d.get('comments') and isinstance(d.get('asOf'),str)
           and cutoff<=d['asOf']<=feeds.fmt(now)}
    selected={}
    for row in _candidates(sources,now):
        old=cache.get(row['url'],{})
        key=_id(row['hnId'])
        if old.get('storyId')==key and old.get('count')==row['hnComments'] and old.get('asOf','')>=fresh:continue
        selected[key]=row
        if len(selected)>=MAX_STORIES:break

    deadline=monotonic()+BUDGET
    stories=_batch(selected,deadline)
    ordered={}
    for key,story in stories.items():
        if not story:continue
        link=selected[key]['url']
        if story.get('deleted') or story.get('dead'):
            cache.pop(link,None)
            continue
        if story.get('type')!='story' or not isinstance(story.get('kids'),list):continue
        # HN's official API lists top-level kids in ranked display order.
        ordered[key]={}
        for rank,raw in enumerate(story['kids'][:MAX_COMMENTS],1):
            if child:=_id(raw):ordered[key].setdefault(child,rank)
    replies=_batch((k for ids in ordered.values() for k in ids),deadline)
    for key,ids in ordered.items():
        row=selected[key]
        comments=[c for k,rank in ids.items() if (c:=_comment(replies[k],key,rank))]
        if comments:
            cache[row['url']]=dict(storyId=key,storyUrl=THREAD.format(key),title=row['title'],
                                   points=row['hnPoints'],count=row['hnComments'],asOf=feeds.fmt(now),
                                   comments=comments)
        elif all(replies[k] is not None for k in ids):
            cache.pop(row['url'],None)
    return dict(sorted(cache.items(),key=lambda x:x[1]['asOf'],reverse=True)[:35])
