"""Offline coverage for the optional Horizon catalog and manual collection."""
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
import json
import unittest

import feeds
import horizon_sources

NOW = datetime(2026, 12, 25, 10, tzinfo=feeds.TZ)
DATE = '2026-12-25T01:30:00Z'


def source(mode, **options):
    return dict(mode=mode, name='Example', url='https://example.org/feed', kind='技术', group='工程与社区', **options)


def rows(data, mode, **options):
    blob = data.encode() if isinstance(data, str) else json.dumps(data).encode()
    return feeds.parse(blob, source(mode, **options), NOW)[0]


class HorizonSourceTests(unittest.TestCase):
    def test_index_omits_subreddit_and_account_headers(self):
        self.assertFalse(feeds.relevant(dict(mode='index',name='Reddit · r/robotics'),'r/robotics'))
        self.assertFalse(feeds.relevant(dict(mode='index',name='Bluesky · 开源大模型'),'User (@user.bsky.social)'))
        self.assertTrue(feeds.relevant(dict(mode='index',name='Bluesky · 开源大模型'),'New open source LLMs'))

    def test_catalog_integrated_without_network_or_duplicate_urls(self):
        extra = horizon_sources.catalog(Path(__file__).resolve().parents[1] / 'config' / 'horizon_sources.json', NOW)
        with patch.object(feeds, 'fetch') as fetch:
            sources = feeds.load_sources(NOW, include_custom=False)
            fetch.assert_not_called()
        self.assertTrue(all(entry in sources for entry in extra))
        urls = [s['url'].casefold() for s in sources]
        self.assertEqual(len(urls), len(set(urls)))
        self.assertTrue(all(s['url'].startswith('https://') and '{' not in s['url'] for s in extra))
        names = {s['name'] for s in extra}
        self.assertFalse(names.intersection(('量子位', 'Quanta Magazine', 'Simon Willison', 'vllm-project/vllm', 'sgl-project/sglang')))
        self.assertTrue({'astral-sh/uv', 'triton-lang/triton', 'rust-lang/rust', 'ziglang/zig', 'neovim/neovim'} <= names)
        self.assertEqual(sum(s['name'].startswith('Reddit · r/') for s in extra), 12)
        self.assertIn('until-pub-date:2026-12-25', next(s['url'] for s in extra if s['mode'] == 'crossref'))

    def test_activity_requires_author_public_and_valid_ref(self):
        payload = dict(head='a' * 40, ref='refs/heads/main')
        push = dict(type='PushEvent', actor=dict(login='actor'), public=True, repo=dict(name='actor/repo'),
                    created_at=DATE, payload=payload)
        events = [push, dict(push, public=False), dict(push, actor=dict(login='impostor')),
                  dict(push, payload=dict(head='../bad')), dict(push, repo=dict(name='not/a/repo'))]
        items = rows(events, 'ghactivity', account='actor')
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['url'], 'https://github.com/actor/repo/commit/' + 'a' * 40)
        self.assertIn('main', items[0]['desc'])
        self.assertEqual(rows([], 'ghactivity', account='actor'), [])

    def test_telegram_excludes_reply_quotes_and_other_channels(self):
        html = ('<div data-post="sample/12">'
                '<div class="tgme_widget_message_text js-message_reply_text">引用内容</div>'
                '<div class="tgme_widget_message_text js-message_text"><b>机器人研究的进展</b><br/>细节与链接</div>'
                f'<time datetime="{DATE}"></time></div>')
        result = rows(html + html.replace('sample/', 'another/'), 'telegram', account='sample')
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['url'], 'https://t.me/sample/12')
        self.assertEqual(result[0]['title'], '机器人研究的进展')
        self.assertEqual(result[0]['desc'], '细节与链接')
        with self.assertRaises(ValueError):
            rows('<html>Unavailable</html>', 'telegram', account='sample')

    def test_bluesky_excludes_reposts_and_replies(self):
        post = dict(uri='at://did:plc:test/app.bsky.feed.post/abc',
                    author=dict(handle='sample.test'), record=dict(text='The public post', createdAt=DATE))
        result = rows(dict(feed=[dict(post=post), dict(post=post, reason={'by': {}}),
                                 dict(post=post, reply={'parent': {}})]), 'bluesky', account='sample.test')
        self.assertEqual(result[0]['url'], 'https://bsky.app/profile/sample.test/post/abc')
        self.assertFalse(rows(dict(feed=[dict(post=post)]), 'bluesky', account='another.test'))
        self.assertFalse(rows(dict(feed=[dict(post=post, reason={'by': {}})]), 'bluesky', account='sample.test'))
        self.assertEqual(rows(dict(posts=[post]), 'bluesky')[0]['title'], 'The public post')

    def test_mastodon_public_only(self):
        post = dict(visibility='public', account=dict(acct='author'), language='en',
                    content='<p>What changed</p><p>Details</p>', url='https://example.org/1', created_at=DATE)
        self.assertEqual(rows([post], 'mastodon', account='author')[0]['desc'], 'Details')
        for skip in (dict(visibility='unlisted'), dict(sensitive=True), dict(reblog={'id': '2'}),
                     dict(in_reply_to_id='1'), dict(language='ja'), dict(account=dict(acct='other'))):
            self.assertFalse(rows([dict(post, **skip)], 'mastodon', account='author', language='en'))

    def test_crossref_dates_and_doi(self):
        paper = dict(title=['A result'], DOI='10.1038/example', published={'date-parts': [[2026, 12, 23]]})
        paper['published-online'] = {'date-parts': [[2026, 12, 22]]}
        result = rows(dict(message=dict(items=[paper, dict(paper, DOI='')])),'crossref')
        self.assertEqual(result[0]['url'], 'https://doi.org/10.1038/example')
        self.assertTrue(result[0]['time'].startswith('2026-12-22'))
        paper['published-online']['date-parts'] = [[2026, 12]]
        self.assertFalse(rows(dict(message=dict(items=[paper])), 'crossref'))

    def test_gdelt_timestamps_are_observation_times(self):
        item = dict(title='New topic', url='https://example.org/story', seendate='20261225T013000Z')
        result = rows(dict(articles=[item]), 'gdelt')
        self.assertEqual(result[0]['time'], '2026-12-25T09:30:00+08:00')
        self.assertEqual(result[0]['label'], '收录')

    def test_index_retains_non_ai_content_and_sorts_before_limit(self):
        def item(n):
            return (f'<item><title>Compiler news {n} - Reddit</title><source>Reddit</source>'
                    f'<link>https://example.org/{n}</link><pubDate>2026-12-2{n}</pubDate></item>')
        result = rows('<rss><channel>' + item(1) + item(3) + item(2) + '</channel></rss>',
                      'index', limit=1, channel='学习')
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['title'], 'Compiler news 3')
        self.assertEqual(result[0]['kind'], '文章')

    def test_hacker_news_preserves_story_id_without_replacing_original_link(self):
        item = dict(title='Compiler implementation', points=158, num_comments=12, objectID='12345',
                    url='https://example.org/story', created_at=DATE)
        result = rows(dict(hits=[item, dict(item, objectID='../bad', url=None)]), 'hn')
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['url'], item['url'])
        self.assertEqual(result[0]['hnId'], '12345')
        self.assertEqual(result[0]['hnComments'], 12)
        self.assertEqual(result[0]['hnPoints'], 158)
        original = rows(dict(hits=[dict(item, url=None, num_comments=None)]), 'hn')[0]
        self.assertEqual(original['hnComments'], 0)
        self.assertEqual(original['url'], 'https://news.ycombinator.com/item?id=12345')

    def test_api_outage_keeps_last_successful_rows(self):
        entry = source('mastodon')
        prior = dict(entry, rows=[dict(title='Known')], success=DATE)
        with patch.object(feeds, 'pace'), patch.object(feeds, 'fetch', return_value=(b'{"error":"offline"}', {})):
            item = feeds.process(entry, prior, NOW)
        self.assertEqual(item['status'], 'error')
        self.assertEqual(item['rows'], prior['rows'])
        self.assertEqual(item['success'], DATE)


if __name__ == '__main__':
    unittest.main()
