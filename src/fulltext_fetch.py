"""Bounded, anonymous HTTPS retrieval of public article and paper text."""
from __future__ import annotations

from concurrent.futures import Future, TimeoutError as FutureTimeout
import base64
from fnmatch import fnmatchcase
import gzip
from html.parser import HTMLParser
import http.client
import io
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
from urllib.parse import parse_qsl, quote, unquote, urljoin, urlsplit, urlunsplit

import feeds
from subscriptions import valid_url

TIMEOUT=18
MAX_BYTES=16*1024*1024
ROBOTS_BYTES=512*1024
MAX_REQUESTS=5
_ROBOTS={}
_ROBOTS_LOCK=threading.Lock()
_SLOTS=threading.BoundedSemaphore(10)
_SECRET=re.compile(r'(?:token|signature|authorization|authcode|credential|apikey|password|secret|session|'
                   r'^(?:sig|key|jwt|pwd|auth|sid|sso|code|access|policy|expires)$)',re.I)
_BLOCKED=re.compile(r'/(?:sign[-_]?in|log[-_]?in|captcha|checkout|paywall|subscribe|purchase)(?:/|[.?]|$)',re.I)
_GATE=re.compile(rb'["\x27]isAccessibleForFree["\x27]\s*:\s*["\x27]?false|<title[^>]*>\s*(?:sign in|log in|access denied|just a moment|captcha)|(?:subscribe|sign in|log in) to (?:continue reading|read (?:the )?full)',re.I)
_REDIRECT={301,302,303,307,308}


class _Stop(Exception):
    pass


def _url(raw,base=''):
    if not isinstance(raw,str) or not raw or len(raw)>2048 or re.search(r'[\x00-\x20\\<>"]',raw):
        raise _Stop('链接无效')
    url=urljoin(base,raw).split('#',1)[0]
    if not valid_url(url):raise _Stop('仅允许无凭据的公开 HTTPS 链接')
    u=urlsplit(url)
    if any(_SECRET.search(re.sub('[^a-zA-Z]','',unquote(k))) or
           re.search(r'(?i)(?:https?://|(?:password|token|secret|api_?key)=)',unquote(v))
           for k,v in parse_qsl(u.query,keep_blank_values=True)):
        raise _Stop('链接包含访问凭据')
    if _BLOCKED.search(unquote(u.path)):raise _Stop('访问需要登录或订阅')
    host=u.hostname.encode('idna').decode('ascii').lower()
    return urlunsplit(('https',host,quote(u.path or '/',safe="/%:@!$&'()*+,;=-._~"),
                       quote(u.query,safe="/?%:@!$&'()*+,;=-._~"),''))


def _remaining(end):
    left=end-time.monotonic()
    if left<=0:raise TimeoutError
    return min(left,6)


def _addresses(host):
    entries=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    for _,_,_,_,addr in entries:
        ip=ipaddress.ip_address(addr[0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
            or (ip.version==6 and (ip.ipv4_mapped or ip.teredo or ip.sixtofour or ip.is_site_local))):
            raise _Stop('拒绝非公网地址')
    if not entries:raise OSError
    return sorted(entries,key=lambda x:x[0]!=socket.AF_INET)


def _request(url,end,limit):
    """Pin the checked address, retaining the original host for TLS and HTTP."""
    u=urlsplit(_url(url))
    host=u.hostname
    entries=_addresses(host)
    conn=http.client.HTTPSConnection(host,timeout=_remaining(end))
    try:
        for family,kind,proto,_,addr in entries[:2]:
            sock=socket.socket(family,kind,proto)
            try:
                sock.settimeout(_remaining(end))
                sock.connect(addr)
                sock.settimeout(_remaining(end))
                conn.sock=ssl.create_default_context().wrap_socket(sock,server_hostname=host)
                break
            except OSError:
                sock.close()
        if conn.sock is None:raise OSError
        conn.sock.settimeout(_remaining(end))
        target=u.path+('?'+u.query if u.query else '')
        conn.request('GET',target,headers={'User-Agent':feeds.UA,'Accept-Encoding':'gzip','Accept':'*/*'})
        resp=conn.getresponse()
        if resp.status!=200:return resp.status,resp.getheader('Location') or '',b''
        mime=(resp.getheader('Content-Type') or '').split(';')[0].strip().lower()
        if mime in ('text/html','application/xhtml+xml'):limit=min(limit,4*1024*1024)
        if resp.length is not None and resp.length>limit:raise _Stop('文件超过大小限制')
        blob=resp.read(limit+1)
        if len(blob)>limit:raise _Stop('文件超过大小限制')
        if blob[:2]==b'\x1f\x8b':
            with gzip.GzipFile(fileobj=io.BytesIO(blob)) as stream:blob=stream.read(limit+1)
            if len(blob)>limit:raise _Stop('解压后超过大小限制')
        return resp.status,mime,blob
    finally:
        conn.close()


def _rules(blob):
    """Parse grouped product tokens. Longest matching rule wins, allow wins ties."""
    groups=[];agents=[];rules=[]
    for line in blob.decode('utf-8-sig','replace').splitlines():
        key,sep,value=line.split('#',1)[0].partition(':')
        if not sep:continue
        key=key.strip().lower();value=value.strip()
        if key=='user-agent':
            if rules:groups.append((agents,rules));agents=[];rules=[]
            if value:agents.append(value.lower())
        elif key in ('allow','disallow') and agents and value.startswith('/'):
            rules.append((unquote(value),key=='allow'))
    groups.append((agents,rules))
    robot=feeds.UA.split('/',1)[0].lower()
    explicit=any(robot in names for names,_ in groups)
    return [rule for names,items in groups if (robot if explicit else '*') in names for rule in items]


def _allowed(rules,url):
    u=urlsplit(url)
    target=unquote(u.path+('?'+u.query if u.query else ''))
    best=(-1,True)
    for path,allow in rules:
        pattern=path.removesuffix('$').replace('[','[[]').replace('?','[?]')
        if not path.endswith('$'):pattern+='*'
        if fnmatchcase(target,pattern):
            best=max(best,(len(path.removesuffix('$').replace('*','')),allow))
    return best[1]


def _robots(url,end):
    host=urlsplit(url).hostname
    with _ROBOTS_LOCK:
        now=time.monotonic()
        record=_ROBOTS.get(host)
        if not record or now-record[0]>900:
            owned=True;future=Future()
            _ROBOTS[host]=(now,future)
        else:owned=False;future=record[1]
    if owned:
        rules=None
        try:
            link='https://'+host+'/robots.txt'
            for _ in range(3):
                status,value,body=_request(link,end,ROBOTS_BYTES)
                if status in _REDIRECT and value:
                    link=_url(value,link)
                    if urlsplit(link).hostname!=host:break
                    continue
                if status in (404,410):rules=[]
                elif status==200 and b'<html' not in body[:1024].lower():rules=_rules(body)
                break
        finally:
            future.set_result(rules)
            if rules is None:
                with _ROBOTS_LOCK:_ROBOTS.pop(host,None)
    try:rules=future.result(timeout=_remaining(end))
    except FutureTimeout:raise TimeoutError from None
    if rules is None:raise _Stop('无法确认站点抓取许可')
    if not _allowed(rules,url):raise _Stop('站点禁止自动抓取此路径')


class _Citations(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=[]

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='meta' and (a.get('name') or '').lower() in ('citation_pdf_url','citation_fulltext_html_url'):
            self.links.append(a.get('content'))
        if tag=='link' and (a.get('type') or '').lower()=='application/pdf' and (a.get('rel') or '').lower()=='alternate':
            self.links.append(a.get('href'))


def _candidates(url,row):
    u=urlsplit(url)
    host=u.hostname.removeprefix('www.')
    match=re.fullmatch(r'/(?:abs/|pdf/|html/|papers/|10\.48550/arxiv\.)(\d{4}\.\d{4,5}(?:v\d+)?)(?:\.pdf)?/?',u.path,re.I)
    if host in ('arxiv.org','export.arxiv.org','huggingface.co','doi.org') and match:
        return ['https://arxiv.org/'+part+'/'+match[1] for part in ('pdf','html')]
    if host=='github.com' and re.fullmatch(r'/[\w-]+/[\w.-]+/?',u.path):
        return ['https://api.github.com/repos'+u.path.rstrip('/')+'/readme']
    links=row.get('open_urls')
    options=list(links[:3]) if isinstance(links,list) else []
    if not options and host=='doi.org' and re.fullmatch(r'/10\.\d{4,9}/[^?#]+',u.path):
        options.append('https://api.openalex.org/works/https://doi.org'+u.path+'?select=best_oa_location')
    options.append(url)
    return options


def _fetch(row,parse,end):
    origin=_url(row.get('url'))
    if urlsplit(origin).hostname in ('news.google.com','consent.google.com'):
        raise _Stop('新闻索引未提供直达原文')
    queue=_candidates(origin,row)
    seen=set()
    reason='未找到公开正文'
    while queue and len(seen)<MAX_REQUESTS:
        _remaining(end)
        try:url=_url(queue.pop(0))
        except _Stop:continue
        if url in seen:continue
        seen.add(url)
        try:
            _robots(url,end)
            status,mime,body=_request(url,end,MAX_BYTES)
        except _Stop as exc:
            reason=str(exc);continue
        except (OSError,EOFError,http.client.HTTPException):
            reason='公开链接连接失败';continue
        if status in _REDIRECT and mime:
            queue.insert(0,_url(mime,url))
            continue
        if status in (401,403,407,429,451) and urlsplit(url).hostname!='api.openalex.org':
            raise _Stop('站点限制访问（HTTP '+str(status)+'）')
        if status!=200:
            reason='未取得原文（HTTP '+str(status)+'）';continue
        host=urlsplit(url).hostname
        if host=='api.openalex.org':
            try:
                loc=json.loads(body).get('best_oa_location') or {}
                if loc.get('is_oa') is True:queue[:0]=[loc.get('pdf_url'),loc.get('landing_page_url')]
            except (ValueError,AttributeError):pass
            continue
        if host in ('news.google.com','consent.google.com'):
            reason='新闻索引未提供直达原文';continue
        if host=='api.github.com' and re.fullmatch(r'/repos/[\w-]+/[\w.-]+/readme',urlsplit(url).path):
            # The API returns the default branch's actual README and browser link.
            # No extra request to a separate content host or hardcoded branch.
            try:
                data=json.loads(body)
                if data.get('encoding')!='base64' or data.get('type')!='file':raise ValueError
                link=_url(data['html_url'])
                if urlsplit(link).hostname!='github.com' or '/blob/' not in urlsplit(link).path:raise ValueError
                body=base64.b64decode(''.join(data['content'].split()),validate=True)
                if data['size']!=len(body) or len(body)>1024*1024:raise ValueError
            except (TypeError,ValueError,AttributeError,KeyError):
                raise _Stop('未取得可读的 GitHub README') from None
            url=link
            mime='text/plain'
        if body.startswith(b'%PDF-'):mime='application/pdf'
        if host=='raw.githubusercontent.com':mime='text/plain'
        if mime in ('text/xml','application/xml'):mime='application/xml'
        if mime=='application/xhtml+xml':mime='text/html'
        if mime not in ('text/plain','text/html','application/pdf','application/xml'):
            reason='文件格式不支持';continue
        if mime=='text/html':
            if (_GATE.search(body) or '登录后阅读全文'.encode() in body or '订阅后阅读全文'.encode() in body):
                raise _Stop('需要登录、验证或订阅')
            parser=_Citations()
            parser.feed(body[:256*1024].decode('utf8','replace'))
            links=[]
            for raw in parser.links[:4]:
                try:link=_url(raw,url)
                except _Stop:continue
                if link not in seen:links.append(link)
            if links:
                queue[:0]=links
                if row.get('kind')=='论文':continue
        _remaining(end)
        try:pages=parse(body,mime,url)
        except Exception:pages=[]
        if pages:return url,pages,''
        reason='未能提取可读正文'
    return '',[],reason


def fetch(row,parse):
    """Return the actual public document URL, parsed pages, and a safe failure reason."""
    # getaddrinfo and a socket receiving a steady trickle can exceed socket timeouts.
    # Cap these workers too, including already timed-out calls awaiting OS cleanup.
    end=time.monotonic()+TIMEOUT
    if not _SLOTS.acquire(timeout=TIMEOUT):return '',[],'读取超时'
    result=Future()
    def run():
        try:result.set_result(_fetch(row,parse,end))
        except _Stop as exc:result.set_result(('',[],str(exc)))
        except TimeoutError:result.set_result(('',[],'读取超时'))
        except Exception:result.set_result(('',[],'未能读取公开原文'))
        finally:_SLOTS.release()
    threading.Thread(target=run,daemon=True).start()
    try:return result.result(timeout=max(0,end-time.monotonic()))
    except FutureTimeout:return '',[],'读取超时'
