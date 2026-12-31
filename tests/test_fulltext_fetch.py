"""All HTTP, DNS, TLS and parser work in this suite uses local test doubles."""
import gzip
import json
import socket
import threading
import time
from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock, patch

import feeds
import fulltext_fetch as f
import research_sources
import research_rank

BASE='https://example.org/'
PAGES=[dict(page=1,text='公开原文')]


class FetchTests(TestCase):
    def setUp(self):
        self.urls=[]
        self.routes={}
        self.parser=Mock(return_value=PAGES)
        p=patch.dict(f._ROBOTS,{},clear=True)
        p.start()
        self.addCleanup(p.stop)

    def request(self,url,deadline,limit):
        self.urls.append(url)
        if url.endswith('/robots.txt'):return self.routes.get(url,(404,'',b''))
        return self.routes.get(url,(404,'',b''))

    def read(self,url,kind='文章',**kwargs):
        with patch('fulltext_fetch._request',side_effect=self.request):
            return f.fetch(dict(url=url,kind=kind,**kwargs),self.parser)

    def test_arxiv_public_pdf(self):
        url='https://arxiv.org/pdf/2612.12345'
        self.routes[url]=(200,'application/octet-stream',b'%PDF-1.7')
        self.assertEqual(self.read('https://arxiv.org/abs/2612.12345','论文'),(url,PAGES,''))
        self.parser.assert_called_once_with(b'%PDF-1.7','application/pdf',url)
        self.assertEqual(self.urls,['https://arxiv.org/robots.txt',url])

    def test_robots_specific_groups_and_cached_rules(self):
        self.routes[BASE+'robots.txt']=(200,'text/plain',b'User-agent: *\nAllow: /\nUser-agent: AI-Radar\n'
                                          b'Disallow: /a/*/download$\nAllow: /a/public/download\n')
        denied=BASE+'a/blocked/download'
        self.assertIn('禁止',self.read(denied)[2])
        self.assertNotIn(denied,self.urls)
        allowed=BASE+'a/public/download'
        self.routes[allowed]=(200,'text/html',b'Allowed')
        self.assertEqual(self.read(allowed),(allowed,PAGES,''))
        self.assertEqual(self.urls.count(BASE+'robots.txt'),1)

    def test_no_robots_no_access(self):
        self.routes[BASE+'robots.txt']=(503,'',b'')
        self.assertTrue(self.read(BASE+'paper')[2])
        self.assertNotIn(BASE+'paper',self.urls)
        self.parser.assert_not_called()

    def test_signed_private_and_login_redirects(self):
        for destination in ('http://example.org/paper','https://user:pw@example.org/','https://localhost/path',
                            'https://169.254.169.254/latest','https://[::1]/','/login?from=paper',
                            '/paper?x-amz-signature=private','/article?api_key=secret','/a?authToken=private'):
            self.urls.clear()
            self.routes[BASE+'start']=(302,destination,b'')
            result=self.read(BASE+'start')
            self.assertTrue(result[2])
            self.assertFalse(result[0])
            self.assertNotIn('private',result[2])
            self.assertNotIn(destination,self.urls)
        self.parser.assert_not_called()

    def test_redirects_recheck_target_robots(self):
        self.routes[BASE+'start']=(302,'https://www.example.org/no',b'')
        self.routes['https://www.example.org/robots.txt']=(200,'text/plain',b'User-agent: *\nDisallow: /no')
        self.assertIn('禁止',self.read(BASE+'start')[2])
        self.assertNotIn('https://www.example.org/no',self.urls)

    def test_citation_and_paywall(self):
        paper=BASE+'papers/1'
        page=b'<meta name="citation_pdf_url" content="/paper.pdf">'
        self.routes[paper]=(200,'text/html',page)
        self.routes[BASE+'paper.pdf']=(200,'application/pdf',b'%PDF-1')
        self.assertEqual(self.read(paper,'论文'),(BASE+'paper.pdf',PAGES,''))
        self.urls.clear()
        self.routes[paper]=(200,'text/html',page+b'<script>{"isAccessibleForFree": false}</script>')
        self.assertIn('订阅',self.read(paper,'论文')[2])
        self.assertNotIn(BASE+'paper.pdf',self.urls)

    def test_open_access_link_propagation(self):
        now=datetime(2026,12,27,12,tzinfo=feeds.TZ)
        item={'doi':'10.1111/abcd','title':'paper','publication_date':'2026-12-26',
              'best_oa_location':{'is_oa':True,'pdf_url':BASE+'paper.pdf'}}
        results=research_sources._parse('openalex',json.dumps({'results':[item]}).encode(),now,7)
        row=research_rank._row(results[0],'online',feeds.stamp('2026-12-20'),now)
        self.assertEqual(row['open_urls'],[BASE+'paper.pdf'])
        self.routes[BASE+'paper.pdf']=(200,'application/pdf',b'%PDF-1')
        self.assertEqual(self.read(row['url'],'论文',open_urls=row['open_urls']),(BASE+'paper.pdf',PAGES,''))
        self.assertNotIn(row['url'],self.urls)
        self.assertTrue(list(research_sources._open_urls('europe',{'pmcid':'PMC123','isOpenAccess':'Y'}))[0].endswith('PMC123/fullTextXML'))

    def test_doi_discovery_and_github_readme(self):
        doi='https://doi.org/10.1111/abc'
        api='https://api.openalex.org/works/'+doi+'?select=best_oa_location'
        self.routes[api]=(200,'application/json',json.dumps(dict(best_oa_location=dict(
            is_oa=True,pdf_url=BASE+'file.pdf'))).encode())
        self.routes[BASE+'file.pdf']=(200,'application/pdf',b'%PDF-1')
        self.assertEqual(self.read(doi,'论文'),(BASE+'file.pdf',PAGES,''))
        link='https://github.com/org/repo/blob/master/README.md'
        api='https://api.github.com/repos/org/repo/readme'
        self.routes[api]=(200,'application/json',json.dumps(dict(type='file',encoding='base64',size=5,
                             html_url=link,content='SGVsbG8=\n')).encode())
        self.assertEqual(self.read('https://github.com/org/repo','项目'),(link,PAGES,''))
        self.parser.assert_called_with(b'Hello','text/plain',link)
        self.assertNotIn(link,self.urls)
        self.routes[api]=(200,'application/json',b'{}')
        self.assertIn('README',self.read('https://github.com/org/repo','项目')[2])

    def test_no_fetch_for_google_news_index(self):
        self.assertIn('索引',self.read('https://news.google.com/rss/articles/abc')[2])
        self.assertEqual(self.urls,[])

    def test_mixed_private_dns_rejected_before_connect(self):
        for ip in ('10.3.4.5','169.254.169.254','100.64.0.1','127.0.0.1','::1','fc00::1',
                   '::ffff:127.0.0.1','2002:7f00:1::','224.0.0.1'):
            entries=[(socket.AF_INET,1,6,'',(addr,443)) for addr in ('1.1.1.1',ip)]
            with patch('socket.getaddrinfo',return_value=entries),patch('socket.socket') as sock:
                with self.assertRaises(f._Stop):f._request(BASE,time.monotonic()+1,200)
                sock.assert_not_called()

    def test_pinned_tls_and_size_limits(self):
        entries=[(socket.AF_INET,1,6,'',('1.1.1.1',443))]
        with patch('socket.getaddrinfo',return_value=entries) as dns,patch('socket.socket') as sock,\
             patch('http.client.HTTPSConnection') as connection,patch('ssl.create_default_context') as context:
            conn=connection.return_value
            conn.sock=None
            resp=conn.getresponse.return_value
            resp.status=200
            resp.getheader.return_value='text/html; charset=utf-8'
            resp.length=None
            resp.read.return_value=gzip.compress(b'a'*10000)
            with self.assertRaises(f._Stop):f._request(BASE,time.monotonic()+1,100)
            sock.return_value.connect.assert_called_once_with(('1.1.1.1',443))
            context.return_value.wrap_socket.assert_called_once_with(sock.return_value,server_hostname='example.org')
            dns.assert_called_once()
            conn.close.assert_called_once()

    def test_total_deadline(self):
        release=threading.Event()
        def slow(*args):
            release.wait(2)
            return 404,'',b''
        start=time.monotonic()
        try:
            with patch('fulltext_fetch.TIMEOUT',.04),patch('fulltext_fetch._request',side_effect=slow):
                self.assertIn('超时',f.fetch({'url':BASE},self.parser)[2])
            self.assertLess(time.monotonic()-start,1)
        finally:
            release.set()
