"""Local subscription checks. No live network access or writes to the real catalog."""
import io
import json
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import feeds
import subscriptions as sub

ROW=dict(name='个人来源',url='https://example.org/feed',channel='商业',enabled=True)
RSS=('<rss><channel><item><title>品牌与设计</title><link>https://example.org/item</link>'
     '<pubDate>2026-12-25 10:30:00 +0800</pubDate></item></channel></rss>').encode()
NOW=datetime(2026,12,25,12,0,tzinfo=feeds.TZ)


class SubscriptionTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        target=patch.object(sub,'FILE',self.root/'data'/'subscriptions.json')
        target.start()
        self.addCleanup(target.stop)

    def test_public_url_without_network(self):
        with patch.object(sub.socket,'getaddrinfo',side_effect=AssertionError('不应发出 DNS 请求')):
            for url in [ROW['url'],'https://例子.中国/订阅','https://x.example.org:443/feed.xml?tag=design']:
                self.assertTrue(sub.valid_url(url),url)
            for url in [None,123,'','http://example.org/rss','file:///private','https://127.0.0.1/rss',
                        'https://[::1]/feed','https://localhost/rss','https://db.local/feed','https://example.org./',
                        'https://user:secret@example.org/rss','https://example.org/feed?api_key=private',
                        'https://example.org/feed?access_token=private','https://example.org:8888/rss','https://internal',
                        'https://example.org/foo#bar','https://example.org/one%0d%0a2','https://example.org:invalid/rss']:
                self.assertFalse(sub.valid_url(url),url)

    def test_add_preview_and_toggle(self):
        sub.save_entries([ROW],[])
        with patch('builtins.input',side_effect=['设计与品牌','https://example.org/design','3']),\
             patch.object(sub,'datetime') as dt,patch.object(sub,'fetch_public',return_value=(RSS,{})) as fetch,\
             patch('feeds.pace'),redirect_stdout(io.StringIO()) as log:
            dt.now.return_value=NOW
            sub.add_entry(sub.read_entries())
        self.assertIn('品牌与设计',log.getvalue())
        self.assertEqual(fetch.call_count,1)
        added=dict(ROW,name='设计与品牌',url='https://example.org/design',channel='产品设计')
        self.assertEqual(sub.read_entries(),[ROW,added])
        with patch('builtins.input',return_value='2'),redirect_stdout(io.StringIO()):
            sub.toggle_entry(sub.read_entries())
            self.assertEqual(sub.read_entries(),[ROW,dict(added,enabled=False)])
            sub.toggle_entry(sub.read_entries())
        self.assertEqual(sub.read_entries(),[ROW,added])

    def test_duplicate_builtin_and_custom(self):
        builtin=feeds.load_sources(NOW,include_custom=False)[0]
        with self.assertRaises(ValueError):sub.check_entry(dict(ROW,name=builtin['name']),[builtin])
        with self.assertRaises(ValueError):sub.check_entry(dict(ROW,url=builtin['url']),[builtin])
        dormant=dict(ROW,enabled=False)
        with self.assertRaises(ValueError):
            sub.check_entry(dict(ROW,name='新名称',url='https://EXAMPLE.ORG:443/feed/?utm_source=x'),[dormant])
        with self.assertRaises(ValueError):sub.check_entry(dict(ROW,url='https://example.org/2'),[dormant])
        with self.assertRaises(ValueError):sub.check_entry(dict(ROW,channel='其它'),[])

    def test_failed_preview_or_cancel_no_save(self):
        with patch('builtins.input',side_effect=['测试','https://example.org/feed']),\
             patch.object(sub,'fetch_public',return_value=(b'<html>not a feed</html>',{})),\
             patch('feeds.pace'),redirect_stdout(io.StringIO()):
            with self.assertRaises(ValueError):sub.add_entry([])
        self.assertFalse(sub.FILE.exists())
        with patch('builtins.input',side_effect=['测试','https://example.org/feed','']),\
             patch.object(sub,'fetch_public',return_value=(RSS,{})),patch('feeds.pace'),redirect_stdout(io.StringIO()):
            sub.add_entry([])
        self.assertFalse(sub.FILE.exists())

    def test_broken_config_and_conflict_preserved(self):
        sub.save_entries([ROW],[])
        with self.assertRaises(ValueError):sub.save_entries([],[])
        self.assertEqual(sub.read_entries(),[ROW])
        sub.FILE.write_text('broken',encoding='utf8')
        with self.assertRaises(ValueError):sub.read_entries()
        with self.assertRaises(ValueError):sub.save_entries([ROW],[])
        self.assertEqual(sub.FILE.read_text(encoding='utf8'),'broken')

    def test_local_dns_and_redirect(self):
        with patch.object(sub.socket,'getaddrinfo',return_value=[(2,1,6,'',('10.1.1.2',443))]),\
             patch.object(sub.socket,'socket',side_effect=AssertionError('不得连接内网')):
            with self.assertRaises(ValueError):sub.fetch_public(ROW,{})
        with patch.object(sub,'PublicConnection') as conn:
            reply=conn.return_value.getresponse.return_value
            reply.status=302
            reply.getheader.return_value='https://localhost/private.xml'
            with self.assertRaises(ValueError):sub.fetch_public(ROW,{})
            self.assertEqual(conn.call_count,1)

    def test_conditional_fetch_and_size_limit(self):
        with patch.object(sub,'PublicConnection') as conn:
            reply=conn.return_value.getresponse.return_value
            reply.status=304
            self.assertEqual(sub.fetch_public(ROW,dict(ROW,success='OK',etag='abc')),(None,{}))
            self.assertEqual(conn.return_value.request.call_args.kwargs['headers']['If-None-Match'],'abc')
            reply.status=200
            reply.read.return_value=RSS
            with patch.object(feeds,'LIMIT',20):
                with self.assertRaises(ValueError):sub.fetch_public(ROW,{})

    def test_load_only_enabled(self):
        catalog={'groups':{},'news_queries':[],'github_discovery':[],'github_releases':[]}
        (self.root/'config').mkdir()
        (self.root/'config'/'sources.json').write_text(json.dumps(catalog),encoding='utf8')
        sub.save_entries([ROW,dict(ROW,name='暂停',url='https://example.org/2',enabled=False)],[])
        with patch.object(feeds,'ROOT',self.root):
            self.assertEqual(feeds.load_sources(NOW,include_custom=False),[])
            sources=feeds.load_sources(NOW)
        self.assertEqual(len(sources),1)
        self.assertTrue(sources[0]['custom'])
        self.assertEqual((sources[0]['kind'],sources[0]['group']),('文章','商业'))


if __name__=='__main__':
    unittest.main()
