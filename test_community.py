"""Public HN discussion enrichment never changes the scored sources."""
from copy import deepcopy
from datetime import datetime,timedelta
import json
import unittest
from unittest.mock import patch

import community,feeds

NOW=datetime(2026,12,29,10,0,tzinfo=feeds.TZ)


def article(key,points=200,count=13):
    return dict(url=f'https://example.org/story/{key}',title='Example',hnId=str(key),
                hnPoints=points,hnComments=count,time=feeds.fmt(NOW))


def sources(*rows):
    return {'hn':dict(mode='hn',status='ok',rows=list(rows))}


def fake(key,timeout):
    assert 0<timeout<=3
    n=int(key)
    if n<1000:
        return dict(type='story',id=n,kids=[n*1000+4,n*1000+1,n*1000+3,n*1000+2])
    return dict(type='comment',id=n,parent=n//1000,by='alex',
                text='<p>One &amp; <i>two</i></p><script>secret()</script> &lt;b&gt;three&lt;/b&gt;')


class DiscussionTests(unittest.TestCase):
    def test_uses_display_order_keeps_attribution_and_leaves_article_unchanged(self):
        row=article(17)
        src=sources(row)
        before=deepcopy(src)
        with patch('community._fetch',side_effect=fake) as fetch:
            out=community.collect(src,{},NOW)
        self.assertEqual(src,before)
        d=out[row['url']]
        self.assertEqual(d['storyUrl'],'https://news.ycombinator.com/item?id=17')
        self.assertEqual([v['rank'] for v in d['comments']],[1,2,3])
        self.assertEqual([v['url'].split('=')[-1] for v in d['comments']],['17004','17001','17003'])
        self.assertEqual(d['comments'][0]['text'],'One & two three')
        self.assertEqual(d['comments'][0]['author'],'alex')
        self.assertEqual(fetch.call_count,4)

    def test_limit_dedup_and_prioritize_only_recent_hn_rows(self):
        rows=[article(key,key) for key in range(10,18)]
        rows+=[article(17,15),dict(article(19,900),url=rows[-1]['url']),article(1,980,count=1),
               dict(article(2,1000),time=feeds.fmt(NOW-timedelta(days=9))),article('https://example.org',999)]
        src=sources(*rows)
        src['failed']=dict(mode='hn',status='error',rows=[article(3,900)])
        src['rss']=dict(mode='feed',status='ok',rows=[article(4,900)])
        with patch('community._fetch',side_effect=fake) as fetch:
            cache=community.collect(src,{},NOW)
        self.assertEqual(len(cache),5)
        self.assertEqual(fetch.call_count,20)
        self.assertEqual({v['storyId'] for v in cache.values()},{'19','16','15','14','13'})

    def test_failures_deleted_and_nested_replies_never_leak_into_other_threads(self):
        def read(key,timeout):
            if key=='17004':return dict(fake(key,timeout),dead=True)
            if key=='17001':return dict(fake(key,timeout),parent=42)
            if key=='17003':return dict(fake(key,timeout),text='long '*250)
            if key=='18004':raise TimeoutError()
            if key=='18001':return dict(fake(key,timeout),deleted=True)
            if key=='18003':return dict(fake(key,timeout),by=None)
            return fake(key,timeout)
        row=article(17)
        with patch('community._fetch',side_effect=read):
            out=community.collect(sources(row,article(18)),{},NOW)
        self.assertEqual(list(out),[row['url']])
        comment,=out[row['url']]['comments']
        self.assertEqual(comment['rank'],3)
        self.assertTrue(comment['text'].endswith('…'))
        self.assertLessEqual(len(comment['text']),480)

    def test_cache_reuse_retry_and_expiry(self):
        src=sources(article(18))
        with patch('community._fetch',side_effect=fake):
            cache=community.collect(src,None,NOW)
        with patch('community._fetch',side_effect=TimeoutError) as fetch:
            self.assertEqual(community.collect(src,cache,NOW+timedelta(hours=1)),cache)
            fetch.assert_not_called()
            src['hn']['rows'][0]['hnComments']+=1
            self.assertEqual(community.collect(src,cache,NOW+timedelta(hours=2)),cache)
            self.assertEqual(fetch.call_count,1)
            self.assertFalse(community.collect(src,cache,NOW+timedelta(days=8)))
        with patch('community._fetch',return_value=dict(id=18,deleted=True)):
            self.assertFalse(community.collect(src,cache,NOW+timedelta(hours=7)))

    def test_only_official_api_urls_are_requested_and_payloads_bounded(self):
        with patch('community.build_opener') as opener:
            with self.assertRaises(ValueError):community._fetch('3/../../9',1)
            opener.assert_not_called()
            request=opener.return_value.open
            body=request.return_value.__enter__.return_value.read
            body.return_value=json.dumps(dict(id=18)).encode()
            self.assertIsNone(community._fetch('19',1))
            self.assertEqual(request.call_args.args[0].full_url,'https://hacker-news.firebaseio.com/v0/item/19.json')
            body.return_value=b'x'*(community.MAX_BYTES+1)
            with self.assertRaises(ValueError):community._fetch('19',1)
        self.assertIsNone(community.NoRedirect().redirect_request(None,None,302,'','', 'https://example.org'))


if __name__=='__main__':unittest.main()
