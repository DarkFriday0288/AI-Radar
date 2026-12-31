"""Synthetic, offline checks for the on-demand search adapters."""
from datetime import datetime, timedelta
import json
import threading
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import feeds
import research_sources as rs

NOW=datetime(2026,12,27,4,0,tzinfo=feeds.TZ)
DATE='2026-12-22'
ATOM=b"""<feed xmlns="http://www.w3.org/2005/Atom">
<entry><id>http://arxiv.org/abs/2612.12345v1</id><updated>2026-12-26T12:00:00Z</updated>
<published>2026-12-22T13:00:00Z</published><title>Paper</title>
<summary>Results &amp; data</summary><link href="http://arxiv.org/abs/2612.12345v1" rel="alternate"/></entry>
</feed>"""
RSS=b"""<rss><channel><item>
<title>New device launched - Test News</title><source>Test News</source>
<link>https://news.google.com/rss/articles/abc?utm_source=test</link>
<pubDate>Tue, 22 Dec 2026 01:02:03 GMT</pubDate>
</item></channel></rss>"""


def data(value):
    return json.dumps(value).encode()


class ResearchSourceTests(TestCase):
    def test_safe_input_and_fixed_locations(self):
        for terms,days in [([],30),(['https://example.org'],30),(['user@example.org'],30),(['topic'],0),(['topic'],360)]:
            with self.assertRaises(ValueError):rs.search(terms,days,NOW)
        plan=rs._queries(['中文主题','LLM inference &foo=bar?'],30,NOW)
        self.assertIn('中文主题',plan['cn']['q'])
        self.assertIn('LLM inference',plan['en']['q'])
        self.assertIn('pushed:>=',plan['github']['q'])
        with patch('research_sources.build_opener') as opener:
            response=opener.return_value.open.return_value.__enter__.return_value
            response.read.return_value=b'[]'
            rs._download('github',{'q':'LLM &x=https://example.org/'})
            url=opener.return_value.open.call_args.args[0].full_url
            self.assertEqual(urlsplit(url).hostname,'api.github.com')
            self.assertEqual(set(parse_qs(urlsplit(url).query)),{'q'})
            response.read.return_value=b'x'*(rs.LIMIT+1)
            with self.assertRaises(ValueError):rs._download('github',{})
        self.assertIsNone(rs._NoRedirect().redirect_request(None))

    def test_arxiv_label_and_google_source(self):
        paper=rs._parse('arxiv',ATOM,NOW,7)[0]
        self.assertEqual(paper['url'],'https://arxiv.org/abs/2612.12345')
        self.assertEqual(paper['time'],'2026-12-22T21:00:00+08:00')
        self.assertEqual(paper['desc'],'Results & data')
        news=rs._parse('cn',RSS,NOW,30)[0]
        self.assertEqual(news['title'],'New device launched')
        self.assertEqual(news['source'],'Test News')
        self.assertEqual(news['url'],'https://news.google.com/rss/articles/abc')
        self.assertEqual(news['desc'],'')
        self.assertNotIn('摘要',news['label'])

    def test_dates_and_urls(self):
        rows=[dict(title='Sample',publication_date=dt,id='https://openalex.org/W1')
              for dt in ('2026-12-28','2026-12-01',None)]
        rows.extend(dict(title='Sample',publication_date=DATE,id=url)
                    for url in ('javascript:alert(0)','http://127.0.0.1/','https://localhost/','https://u:p@example.org'))
        self.assertEqual(rs._parse('openalex',data({'results':rows}),NOW,7),[])
        rows.append(dict(title='Old',publication_date='2026-08-20',id='https://openalex.org/W2'))
        self.assertEqual(len(rs._parse('openalex',data({'results':rows}),NOW,90)),1)
        self.assertEqual(len(rs._parse('openalex',data({'results':rows}),NOW,365)),2)
        self.assertEqual(rs._doi('https://doi.org/10.48550/arXiv.2612.12345'),'https://arxiv.org/abs/2612.12345')
        self.assertFalse(rs._doi('https://example.org/'))

    def test_science_parsers(self):
        paper={'title':'Paper','publication_date':DATE,'doi':'10.1111/research',
               'abstract_inverted_index':{'works':[1],'It':[0],'unused':[50000]},
               'primary_location':{'source':{'display_name':'Test Journal'}}}
        row=rs._parse('openalex',data({'results':[paper]}),NOW,7)[0]
        self.assertEqual(row['source'],'Test Journal')
        self.assertEqual(row['desc'],'It works')
        item={'title':['Paper'],'published-online':{'date-parts':[[2026,12,22]]},
              'container-title':['Test Journal'],'abstract':'<jats:p>Details</jats:p>','DOI':'10.1111/research'}
        incomplete=dict(item,DOI='10.1111/bad',**{'published-online':{'date-parts':[[2026,12]]}})
        rows=rs._parse('crossref',data({'message':{'items':[incomplete,item]}}),NOW,7)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['desc'],'Details')
        self.assertEqual(row['url'],rows[0]['url'])
        study=dict(firstPublicationDate=DATE,title='Trial',id='123',source='MED',abstractText='Test data')
        res=rs._parse('europe',data({'resultList':{'result':[study]}}),NOW,7)[0]
        self.assertEqual(res['url'],'https://europepmc.org/article/MED/123')

    def test_projects_and_discussions(self):
        github=dict(full_name='a/demo',html_url='https://github.com/a/demo',stargazers_count=8,
                    created_at='2019-01-01',pushed_at=DATE,description='Sample')
        rows=rs._parse('github',data({'items':[dict(github,private=True),dict(github,archived=True),github]}),NOW,7)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['label'],'最近代码推送')
        post=dict(title='Sample',objectID='222',created_at=DATE,url='https://example.org')
        rows=rs._parse('hn',data({'hits':[post]}),NOW,7)
        self.assertEqual(rows[0]['url'],'https://news.ycombinator.com/item?id=222')
        self.assertEqual(rows[0]['label'],'社区提交')

    def test_partial_failure_dedup_and_progress(self):
        thread=threading.get_ident()
        progress=[]
        def record(done,total):
            self.assertEqual(threading.get_ident(),thread)
            progress.append((done,total))
        def fake(key,params):
            if key in ('cn','en'):return RSS
            if key=='arxiv':return ATOM
            if key=='openalex':return data({'results':[]})
            if key=='github':raise HTTPError('https://example.org','429','details',None,None)
            if key=='crossref':return b'not json'
            if key=='europe':raise TimeoutError('secret should stay private')
            return data({'hits':[]})
        with patch('research_sources._download',side_effect=fake):
            rows,checks=rs.search(['主题','topic'],30,NOW,record)
        self.assertEqual(len(rows),2)
        self.assertEqual(len(checks),len(rs.ENDPOINTS))
        self.assertEqual(progress,[(k,len(checks)) for k in range(len(checks)+1)])
        self.assertEqual(sum(c['status']=='error' for c in checks),3)
        self.assertEqual(sum(c['status']=='ok' and not c['count'] for c in checks),2)
        self.assertNotIn('secret',str(checks))
        for row in rows:
            self.assertTrue(all(k in row for k in ('title','source','url','desc','time','kind','label','provider')))
            self.assertTrue(NOW-timedelta(days=30)<=feeds.stamp(row['time'])<=NOW)
