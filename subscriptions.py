"""Manage personal RSS/Atom subscriptions without changing the built-in catalog."""
from __future__ import annotations

import gzip
import http.client
import io
import ipaddress
import json
import os
import re
import socket
import tempfile
import unicodedata
from datetime import datetime
from urllib.parse import parse_qsl, quote, unquote, urljoin, urlsplit

import feeds

FILE = feeds.ROOT / 'data' / 'subscriptions.json'
CHANNELS = feeds.CHANNELS
PRIVATE = re.compile(r'(?:^|[-_])(?:pass(?:word|wd)?|auth(?:orization)?|key|api[-_]?key|'
                     r'token|access[-_]?token|secret|signature|sig|cookie|session(?:id)?)$', re.I)


def valid_url(url):
    """Pure configuration check. DNS is checked separately on every actual request."""
    if not isinstance(url,str) or not 1 <= len(url) <= 2048 or re.search(r'[\s\\<>"\x00-\x1f\x7f#]',url):
        return False
    try:
        u = urlsplit(url)
        if u.scheme != 'https' or not u.hostname or '@' in u.netloc or u.netloc.endswith(':') or u.port not in (None,443):
            return False
        host = u.hostname.encode('idna').decode('ascii').lower()
        labels = host.split('.')
        if len(host)>253 or len(labels)<2 or not re.match('[a-z]',labels[-1]):
            return False
        if any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',k) for k in labels):
            return False
        if labels[-1] in ('internal','localhost','local','home','lan','arpa','onion','invalid','test','example'):
            return False
        if any(PRIVATE.search(k) for k,_ in parse_qsl(u.query,keep_blank_values=True)):
            return False
        return not re.search(r'[\x00-\x1f\x7f]',unquote(url))
    except (UnicodeError,ValueError):
        return False


def url_key(url):
    u = urlsplit(url)
    host = u.hostname.encode('idna').decode('ascii').lower()
    args = sorted((k,v) for k,v in parse_qsl(u.query,keep_blank_values=True) if not feeds.TRACK.match(k))
    return host, quote(u.path.rstrip('/'),safe='/%:@'), tuple(args)


def _name_key(name):
    return ' '.join(unicodedata.normalize('NFKC',name).casefold().split())


def check_entry(entry,others):
    if not isinstance(entry,dict) or set(entry) != {'name','url','channel','enabled'}:
        raise ValueError('自定义订阅格式异常，请检查 data/subscriptions.json。')
    name = entry['name']
    if (not isinstance(name,str) or not name.strip() or len(name)>60 or '|' in name
            or any(unicodedata.category(c).startswith('C') for c in name)):
        raise ValueError('名称应为 1 至 60 个字符，请勿使用竖线和控制符。')
    if entry['channel'] not in CHANNELS or type(entry['enabled']) is not bool:
        raise ValueError('频道或启用状态无效。')
    if not valid_url(entry['url']):
        raise ValueError('请输入公开网站的 HTTPS 订阅地址，不含账号、密钥或片段。')
    key = url_key(entry['url'])
    for other in others:
        if _name_key(name)==_name_key(other['name']):
            raise ValueError('名称已被使用，请换一个名称。')
        if key == url_key(other['url']):
            raise ValueError('该地址已在订阅列表中，来源为「'+other['name']+'」。')


def read_settings(path=None):
    """Read old custom-only lists and atomic source-center configurations."""
    path = FILE if path is None else path
    if not path.exists():
        return {}, []
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except (ValueError, RecursionError) as exc:
        raise ValueError('无法读取 data/subscriptions.json，请先检查 JSON 格式。') from exc
    flags, entries = {}, data
    if isinstance(data,dict):
        if set(data) != {'version','builtin','custom'} or type(data['version']) is not int or data['version'] != 1:
            raise ValueError('data/subscriptions.json 版本或字段无效。')
        flags, entries = data['builtin'], data['custom']
        if not isinstance(flags,dict) or not all(isinstance(k,str) and type(v) is bool for k,v in flags.items()):
            raise ValueError('内置订阅状态格式无效。')
    if not isinstance(entries,list):
        raise ValueError('data/subscriptions.json 应包含订阅列表。')
    for index,item in enumerate(entries):
        check_entry(item,entries[:index])
    return flags, entries


def read_entries():
    return read_settings()[1]


def save_settings(flags,entries,before):
    FILE.parent.mkdir(exist_ok=True,parents=True)
    for i,entry in enumerate(entries):
        check_entry(entry,entries[:i])
    temp=tempfile.NamedTemporaryFile('w',encoding='utf8',dir=FILE.parent,delete=False)
    try:
        with temp:
            data={'version':1,'builtin':flags,'custom':entries} if flags else entries
            json.dump(data,temp,ensure_ascii=False,indent=2)
            temp.write('\n')
        if read_settings()!=before:
            raise ValueError('订阅列表已在其他窗口中更新，请刷新列表后重试。')
        os.replace(temp.name,FILE)
    finally:
        if os.path.isfile(temp.name):
            os.unlink(temp.name)


def save_entries(entries,before):
    flags,_=read_settings()
    save_settings(flags,entries,(flags,before))


class PublicConnection(http.client.HTTPSConnection):
    """Connect to the checked DNS answer and verify TLS against the original hostname."""
    def connect(self):
        answers=socket.getaddrinfo(self.host,self.port,type=socket.SOCK_STREAM)
        for *_,addr in answers:
            ip=ipaddress.ip_address(addr[0])
            ip=getattr(ip,'ipv4_mapped',None) or ip
            if not ip.is_global or ip.is_multicast or ip.is_reserved:
                raise ValueError('订阅地址指向非公网主机。')
        last_error=OSError('域名没有可用的公网地址。')
        for family,kind,proto,_,addr in answers[:4]:
            sock=socket.socket(family,kind,proto)
            try:
                sock.settimeout(self.timeout)
                sock.connect(addr)
                self.sock=self._context.wrap_socket(sock,server_hostname=self.host)
                return
            except OSError as exc:
                last_error=exc
                sock.close()
        raise last_error


def fetch_public(source,prior):
    """Verify TLS and recheck targets on every hop. Forward no credentials or cookies."""
    url=source['url']
    for _ in range(5):
        if not valid_url(url):
            raise ValueError('仅支持公开的 HTTPS 订阅地址。')
        u=urlsplit(url)
        headers={'User-Agent':feeds.UA,'Accept':'application/rss+xml, application/atom+xml, application/xml, */*'}
        if url==prior.get('url'):
            if prior.get('etag'):headers['If-None-Match']=prior['etag']
            if prior.get('modified'):headers['If-Modified-Since']=prior['modified']
        target=quote(u.path or '/',safe="/%:@!$&'()*+,;=-._~")
        if u.query:target+='?'+quote(u.query,safe="/?%:@!$&'()*+,;=-._~")
        conn=PublicConnection(u.hostname.encode('idna').decode('ascii'),443,timeout=10)
        try:
            conn.request('GET',target,headers=headers)
            resp=conn.getresponse()
            if resp.status in (301,302,303,307,308):
                location=resp.getheader('Location')
                if not location:raise ValueError('订阅重定向缺少目标地址。')
                url=urljoin(url,location)
                continue
            if resp.status==304 and prior.get('success') and url==prior.get('url'):
                return None,{}
            if resp.status!=200:raise ValueError('HTTP '+str(resp.status))
            body=resp.read(feeds.LIMIT+1)
            if len(body)>feeds.LIMIT:raise ValueError('订阅响应过大。')
            if body[:2]==b'\x1f\x8b':
                with gzip.GzipFile(fileobj=io.BytesIO(body)) as content:
                    body=content.read(feeds.LIMIT+1)
                if len(body)>feeds.LIMIT:raise ValueError('解压后的订阅响应过大。')
            return body,{'etag':resp.getheader('ETag'),'modified':resp.getheader('Last-Modified')}
        finally:
            conn.close()
    raise ValueError('订阅重定向次数过多。')


def _clean(text):
    return ''.join(c for c in text if not unicodedata.category(c).startswith('C'))


def preview(entry,now):
    source=dict(name=entry['name'],url=entry['url'],channel=entry['channel'],group=entry['channel'],
                kind='文章',mode='feed',custom=True)
    result=feeds.process(source,{},now)
    if result['status']=='error':
        raise ValueError('未能读取订阅。'+_clean(result['error']))
    if not result.get('dated'):
        raise ValueError('未找到含日期的 RSS 或 Atom 条目，请检查订阅地址。')
    return result


def add_entry(entries):
    name=input('来源名称（直接回车返回） > ').strip()
    if not name:return
    url=input('公开 RSS 或 Atom 地址（请勿输入私人订阅链接） > ').strip()
    if not url:return
    entry={'name':name,'url':url,'channel':CHANNELS[0],'enabled':True}
    now=datetime.now(feeds.TZ)
    check_entry(entry,entries+feeds.load_sources(now,include_custom=False,include_disabled=True))
    print('正在验证来源，请稍候…',flush=True)
    result=preview(entry,now)
    print('近 30 天可收录',len(result['rows']),'条。')
    for row in sorted(result['rows'],key=lambda x:x['time'],reverse=True)[:3]:
        print(' ',row['time'][:10],_clean(row['title'])[:110])
    if not result['rows']:
        print('最近的条目已超过收录期限。订阅后将等待新的内容。')
    print('    '.join(f'{i} {channel}' for i,channel in enumerate(CHANNELS,1)))
    choice=input('输入频道编号保存，直接回车取消 > ').strip()
    if not choice:return
    if choice not in {str(i) for i in range(1,len(CHANNELS)+1)}:
        raise ValueError('频道编号无效，未保存。')
    entry['channel']=CHANNELS[int(choice)-1]
    save_entries(entries+[entry],entries)
    print('已订阅「'+entry['name']+'」，频道为「'+entry['channel']+'」。')


def list_entries(entries):
    if not entries:
        print('暂无自定义订阅。')
    for i,entry in enumerate(entries,1):
        print(i,'启用' if entry['enabled'] else '暂停',entry['channel'],entry['name'],entry['url'])


def toggle_entry(entries):
    list_entries(entries)
    if not entries:return
    choice=input('输入来源编号切换暂停或恢复，直接回车取消 > ').strip()
    if not choice:return
    if choice not in {str(i) for i in range(1,len(entries)+1)}:
        raise ValueError('未找到该来源编号。')
    i=int(choice)-1
    item=entries[i]
    if not item['enabled']:
        check_entry(item,feeds.load_sources(datetime.now(feeds.TZ),include_custom=False,include_disabled=True))
    changed=entries.copy()
    changed[i]=dict(item,enabled=not item['enabled'])
    save_entries(changed,entries)
    print(('已暂停' if item['enabled'] else '已恢复')+'「'+item['name']+'」。')


def main():
    print('个人工作台 · 管理自定义订阅')
    print('设置保存后，点击工作台右上角「更新一次」采集新内容。')
    while True:
        print('\n1 查看订阅    2 添加来源    3 暂停或恢复    0 退出')
        choice=input('选择操作 > ').strip()
        if choice in ('0',''):return
        try:
            action={'1':list_entries,'2':add_entry,'3':toggle_entry}.get(choice)
            if action:action(read_entries())
            else:print('请输入 0 至 3 之间的数字。')
        except (ValueError,OSError) as exc:
            print('操作未完成。',exc)


if __name__=='__main__':
    try:main()
    except (KeyboardInterrupt,EOFError):print('\n已退出。')
