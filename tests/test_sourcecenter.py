"""No real subscriptions or network requests are used by these checks."""
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import feeds
import sourcecenter as center
import subscriptions as sub


NOW = datetime(2026, 12, 25, 12, tzinfo=feeds.TZ)
PERSONAL = dict(name='设计灵感', url='https://example.org/design', channel='产品设计', enabled=True)
BUILTIN = ['主题订阅', '新闻', 'https://example.org/topics']
RSS = ('<rss><channel><item><title>界面设计与阅读体验</title><link>https://example.org/test</link>'
       '<pubDate>Fri, 25 Dec 2026 01:30:00 GMT</pubDate></item></channel></rss>').encode()


class CenterTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'config').mkdir()
        self.path = self.root / 'data' / 'subscriptions.json'
        self.patch(feeds, 'ROOT', self.root)
        self.patch(sub, 'FILE', self.path)
        self.patch(center, 'datetime').now.return_value = NOW
        self.network = self.patch(sub, 'fetch_public', side_effect=AssertionError('不应联网'))
        self.patch(feeds, 'pace')
        self.write('sources.json', dict(groups={'新闻': [BUILTIN]}, news_queries=[],
                                        github_discovery=[], github_releases=[]))
        self.write('horizon_sources.json', {'科技': [['默认暂停', '文章', 'feed', 'https://example.org/paused',
                                                  {'enabled': False}]]})

    def write(self, name, data):
        (self.root / 'config' / name).write_text(json.dumps(data), encoding='utf8')

    def patch(self, target, key, *args, **kwargs):
        fixture = patch.object(target, key, *args, **kwargs)
        self.addCleanup(fixture.stop)
        return fixture.start()

    def request(self, action, **params):
        return center.handle(dict(action=action, version=center.catalog(NOW)['version'], **params))

    def names(self):
        return [s['name'] for s in feeds.load_sources(NOW)]

    def test_all_paused_then_restored_and_old_entries_survive(self):
        sub.save_entries([PERSONAL], [])
        self.assertEqual(self.names(), ['主题订阅', '设计灵感'])
        saved = self.request('set', names=self.names(), enabled=False)
        self.assertFalse(any(s['enabled'] for s in saved['catalog']['rows']))
        self.assertFalse(self.names())
        old = {'主题订阅': dict(status='ok', rows=[{'title':'昨日'}], success='last')}
        kept = center.retain_disabled({}, old, NOW)
        self.assertEqual(kept['主题订阅']['status'], 'paused')
        self.assertEqual(kept['主题订阅']['rows'], old['主题订阅']['rows'])
        self.assertEqual(old['主题订阅']['status'], 'ok')
        self.assertEqual(len(center.handle({'action':'list'})['catalog']['rows']), 3)
        self.request('set', names=['主题订阅','默认暂停','设计灵感'], enabled=True)
        self.assertEqual(self.names(), ['主题订阅', '默认暂停', '设计灵感'])
        self.assertFalse(any(s.get('disabled') for s in feeds.load_sources(NOW)))

    def test_preview_add_delete(self):
        self.network.side_effect = None
        self.network.return_value = RSS, {}
        preview = self.request('preview', entry=PERSONAL)['preview']
        self.assertEqual(preview['count'], 1)
        self.assertIn('界面设计', preview['rows'][0]['title'])
        self.assertFalse(self.path.exists())
        self.request('add', entry=PERSONAL)
        self.assertEqual(sub.read_entries(), [PERSONAL])
        self.assertTrue(self.network.call_args.args[0]['custom'])
        with self.assertRaises(ValueError):
            self.request('delete', name=BUILTIN[0])
        self.request('delete', name=PERSONAL['name'])
        self.assertFalse(sub.read_entries())

    def test_preview_denies_secrets_local_and_nonfeeds(self):
        for url in ('http://example.org/rss', 'https://127.0.0.1/rss', 'https://private.local/rss',
                    'https://example.org/rss?api_key=skip', 'https://example.org:8080/feed'):
            with self.assertRaises(ValueError):
                self.request('add', entry=dict(PERSONAL, url=url))
        self.network.assert_not_called()
        self.network.side_effect = None
        self.network.return_value = b'<html>Need sign in</html>', {}
        with self.assertRaises(ValueError):
            self.request('add', entry=PERSONAL)
        self.assertFalse(self.path.exists())

    def test_roundtrip_merge_without_network_or_implicit_delete(self):
        sub.save_entries([PERSONAL], [])
        self.request('set', names=['主题订阅'], enabled=False)
        saved = self.request('export')['data']
        self.assertFalse(saved['builtin']['主题订阅'])
        self.assertEqual(saved['custom'], [PERSONAL])
        saved['custom'] = [dict(PERSONAL, name='新频道', url='https://example.org/new', enabled=False)]
        saved['builtin'].update({'旧版入口': True, '默认暂停': True})
        before = self.path.read_bytes()
        preview = self.request('review', data=saved)['review']
        self.assertEqual(len(preview['changes']), 2)
        self.assertEqual(preview['ignored'], 1)
        self.assertEqual(self.path.read_bytes(), before)
        self.request('import', data=saved)
        self.assertEqual(self.names(), ['默认暂停', '设计灵感'])
        self.assertEqual(len(sub.read_entries()), 2)
        self.network.assert_not_called()

    def test_import_rejects_malicious_or_duplicate_values_atomically(self):
        data = self.request('export')['data']
        for custom in ([dict(PERSONAL, url='https://localhost/test')], [dict(PERSONAL, enabled=1)],
                       [PERSONAL, PERSONAL], [dict(PERSONAL, name='默认暂停')],
                       [dict(PERSONAL, url=BUILTIN[-1] + '?utm_source=test')], [dict(PERSONAL, mode='github')]):
            with self.assertRaises(ValueError):
                self.request('import', data=dict(data, custom=custom))
        with self.assertRaises(ValueError):
            self.request('import', data=dict(data, builtin={'默认暂停': 1}))
        with self.assertRaises(ValueError):
            self.request('import', data=dict(data, custom=[dict(PERSONAL, name='x'*600000)]))
        self.assertFalse(self.path.exists())

    def test_invalid_requests_and_stale_changes(self):
        version = center.catalog(NOW)['version']
        for malformed in (None, [], {}, {'action': []}, dict(action='list', extra=1),
                          dict(action='set', version=version, enabled='yes', names=['主题订阅']),
                          dict(action='set', version=version, enabled=True, names=['noSuchSource'])):
            with self.assertRaises(ValueError):
                center.handle(malformed)
        sub.save_entries([PERSONAL], [])
        with self.assertRaisesRegex(ValueError, '重新读取'):
            center.handle(dict(action='delete', version=version, name=PERSONAL['name']))
        self.assertEqual(sub.read_entries(), [PERSONAL])

    def test_cli_preserves_builtin_flags_and_broken_file_is_untouched(self):
        self.request('set', names=['主题订阅'], enabled=False)
        sub.save_entries([PERSONAL], [])
        self.assertEqual(self.names(), ['设计灵感'])
        self.path.write_text('invalid', encoding='utf8')
        self.assertTrue(center.catalog(NOW)['warning'])
        with self.assertRaises(ValueError):
            self.request('set', names=['主题订阅'], enabled=True)
        self.assertEqual(self.path.read_text(encoding='utf8'), 'invalid')


if __name__ == '__main__':
    unittest.main()
