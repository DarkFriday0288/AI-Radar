"""Local fixtures only. No feed reads, model calls, or HTTP requests."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta
import json
import unittest

import digest


NOW = datetime.fromisoformat('2026-12-29T10:42:07+08:00')


def row(n, title, channel='AI', score=65, hours=2, **fields):
    item = {'uid': str(n), 'title': title, 'sections': [channel], 'score': score, 'kind': '新闻',
            'source': 'source-' + str(n), 'time': (NOW - timedelta(hours=hours)).isoformat()}
    return {**item, **fields}


def picks(result, mode='8'):
    return [result['stories'][i] for i in result['picks'][mode]]


class DigestTests(unittest.TestCase):
    def test_codex_cloud_does_not_merge_competing_products_or_platforms(self):
        rows = [
            row(1, 'OpenAI 为 Codex Cloud 新增 iPhone 应用实时预览，无需电脑', score=72),
            row(2, 'OpenAI’s Codex can now preview iPhone apps in a browser, no Xcode needed'),
            row(3, '不用电脑也能做 iOS 应用？Codex Cloud 上线手机端实时预览', source='source-1'),
            row(4, 'OpenAI adds iPhone and iPad app previews to Codex Cloud, letting users prototype apps in ChatGPT'),
            row(5, 'OpenAI为Codex Cloud推出iOS应用实时预览功能，支持对话开发与交互试玩'),
            row(6, 'OpenAI为Codex Cloud上线iPhone应用实时预览 手机上实现原型开发'),
            row(7, 'AWS details its Codex-powered OpenAI agents, free during preview'),
            row(8, 'OpenAI 为 ChatGPT 提供 iPhone 应用实时预览'),
            row(9, 'OpenAI 为 Codex Cloud 增加 Android 应用实时预览'),
            row(10, 'OpenAI 取消 Codex Cloud 的 iPhone 应用实时预览'),
        ]
        before = deepcopy(rows)
        result = digest.build(rows, NOW)
        self.assertEqual(before, rows)
        self.assertEqual(result, digest.build(list(reversed(rows)), NOW))
        self.assertEqual(result['events'], 5)
        self.assertEqual(result['merged'], 1)
        event, = picks(result, 'related')
        self.assertEqual(event['ids'], list('123456'))
        self.assertEqual(event['sources'], 5)
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_separate_actions_and_versions(self):
        result = digest.build([
            row(1, '消息称英伟达重组 AI 芯片测试部门'),
            row(2, 'Nvidia restructures its chip testing division'),
            row(3, '英伟达重组AI芯片测试部门，扩大负责人职责'),
            row(4, '英伟达重组销售部门'),
            row(5, '谷歌正式发布 Gemini 4.5 Pro'),
            row(6, 'Google releases Gemini 4.5 Pro'),
            row(7, 'Google releases Gemini 4.5 Flash'),
            row(8, 'Google releases Gemini 4.6 Pro'),
            row(9, 'Google denies it will release Gemini 4.5 Pro'),
        ], NOW)
        self.assertEqual([e['ids'] for e in picks(result, 'related')], [list('123'), list('56')])

    def test_similarity_is_conservative(self):
        title = '谷歌给Gemini数学能力上锁，碰这三条红线直接拒答'
        result = digest.build([
            row(1, title), row(2, '突发！' + title),
            row(3, title, kind='论文'), row(4, title, kind='项目'),
            row(5, '大模型'), row(6, '大模型'),
        ], NOW)
        self.assertEqual([e['ids'] for e in picks(result, 'related')], [['1', '2']])
        self.assertEqual(result['events'], 5)

    def test_window_and_exclusions(self):
        rows = [
            row(1, 'older', hours=24), row(2, 'future', hours=-1),
            row(3, 'missing', time=None), row(4, 'bad', time='abc'),
            row(5, '总榜', starboard={'rank': 1}), row(6, '特刊征稿：研究成果'),
            row(7, 'weekly', 'GitHub', trend={'rank': 1}, hours=0),
            row(8, 'UTC', time='2026-12-28T02:42:08Z'),
        ]
        self.assertEqual(digest.build(rows, NOW)['articles'], 2)
        self.assertEqual(digest.build([], NOW)['picks'], {'8': [], '20': [], 'related': []})

    def test_quota_balance_and_paper_reservation(self):
        rows = [row(str(i) + c, c + ' ' + str(i), c, score=98-i if c == 'AI' else 60-i)
                for c in digest.PROFILES for i in range(12)]
        rows.append(row('paper', 'Original results', kind='论文', score=44))
        rows.append(row('shared', 'Coverage', '科技', score=50,
                        refs=[['source-shared', 'https://example.org'], ['wire', 'https://example.net']]))
        result = digest.build(rows, NOW)
        quick, full = picks(result), picks(result, '20')
        self.assertEqual(len(quick), 8)
        self.assertEqual({e['channel'] for e in quick}, set(digest.PROFILES))
        self.assertIn(['shared'], [e['ids'] for e in quick])
        self.assertIn(['paper'], [e['ids'] for e in full])
        self.assertEqual(len(full), 20)
        for channel, count in Counter(e['channel'] for e in full).items():
            self.assertLessEqual(count, digest.PROFILES[channel]['limit'])
        self.assertEqual(len(picks(digest.build(rows[:12], NOW))), digest.PROFILES['AI']['limit'])

    def test_different_reading_criteria_and_one_channel_per_row(self):
        rows = [
            row(1, '用户调研与付费转化实验', sections=['产品设计', 'AI'], score=65),
            row(2, '用户调研与付费转化实验', '学习', kind='文章', score=65),
        ]
        # Avoid clustering these two fixtures to compare per-domain scoring.
        rows[1]['title'] += ' 课程'
        rows[1]['kind'] = '项目'
        result = picks(digest.build(rows, NOW))
        self.assertEqual([(r['channel'], r['priority']) for r in result],
                         [('产品设计', 74), ('学习', 68)])
        self.assertEqual(rows[0]['score'], 65)


if __name__ == '__main__':
    unittest.main()
