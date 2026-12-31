"""Offline checks for additional channels. Never write to the production cache."""
import json, tempfile, unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import feeds, scoring, semantic

NOW=datetime(2026,12,26,8,tzinfo=feeds.TZ)
EXAMPLES={
    '股票':('港股上市公司公告季度财报，营业收入同比增长 12%','US stocks closed higher as the company reported earnings growth and a dividend.'),
    '科技':('手机芯片性能实测：续航和升级指南','The processor benchmarks include phone hardware specifications and upgrade costs.'),
    '商业':('企业财报和经营策略：营收同比增长 12%','Company earnings report tracks profit growth and pricing strategies.'),
    '产品设计':('设计系统与无障碍改版，用户研究有哪些发现','User interviews and usability testing inform an accessible design system redesign.'),
    '科学':('研究团队通过对照实验揭示星系演化机制','The research team presents new telescope observations and experiments on galaxy evolution.'),
    '学习':('自学课程计划与实战练习，含参考资料','A learning plan with exercises, reading lists and worked examples for beginners.')
}

def fixture(channel,uid,text,days=0):
    url='https://example.org/'+uid
    return dict(title=text,desc='',source=channel,channel=channel,kind='文章',
                uid=uid,time=feeds.fmt(NOW-timedelta(days=days)),url=url,refs=[[channel,url]])

def batch():
    items=[fixture(channel,f'{i}-{j}',text) for i,(channel,texts) in enumerate(EXAMPLES.items()) for j,text in enumerate(texts)]
    sources={c:dict(mode='feed',name=c,channel=c) for c in EXAMPLES}
    return items,sources

class ChannelChecks(unittest.TestCase):
    def test_profiles(self):
        profiles=json.loads((semantic.ROOT/'config'/'channel_interests.json').read_text(encoding='utf-8'))
        self.assertEqual(set(profiles),set(scoring.CHANNEL_RULES))
        self.assertEqual(set(profiles),semantic.CHANNELS)
        self.assertEqual(sum(n for _,n in scoring.DIMENSIONS),100)
        for name,topics in profiles.items():
            for prompts in topics.values():
                self.assertRegex(' '.join(prompts),'[一-龥]')
                self.assertRegex(' '.join(prompts),'[a-zA-Z]')

    def test_channel_rules(self):
        items,sources=batch()
        # Simulate sources which only carry a channel on the subscription.
        items[0].pop('channel')
        with patch('semantic.analyze',side_effect=RuntimeError('模型不可用')):
            stats=scoring.rate(items,sources,NOW)
        self.assertEqual((stats['method'],stats['ai'],stats['total']),('规则',0,len(items)))
        for r in items:
            with self.subTest(title=r['title']):
                channel=r['source']
                info=r['rating']
                self.assertEqual(channel,info['interest'])
                self.assertEqual(sum(info['points']),r['score'])
                self.assertEqual(len(info['reasons']),5)
                self.assertTrue(0<=r['score']<=100)
                self.assertIn(channel,info['reasons'][0])
                self.assertGreater(info['points'][1],9)
                _,irrelevant=scoring.evaluate(dict(r,title='ChatGPT'),sources[channel],NOW,(channel,None,0,''))
                self.assertGreater(info['points'][0],irrelevant['points'][0])

    def test_market_news_duplicate_summary(self):
        r=fixture('股票','sample','港股上市公司公布业绩 - 中文财经媒体')
        r.update(desc='港股上市公司公布业绩 中文财经媒体',url='https://news.google.com/rss/articles/sample')
        self.assertEqual(semantic.inputs_for(r),r['title'])
        _,info=scoring.evaluate(r,dict(mode='feed'),NOW,('股票',None,0,''))
        self.assertIn('聚合新闻索引',info['reasons'][2])
        self.assertIn('描述较少',info['reasons'][2])
        self.assertLessEqual(info['points'][3],10)

    def test_evidence_time_and_repetition(self):
        article=fixture('商业','sample','某公司财报显示营收增长 10%')
        source=dict(name='商业',mode='feed')
        def evaluate(r,dt=NOW,closest=.11):
            return scoring.evaluate(r,source,dt,('商业 · 公司与行业',.54,closest,'同期报道'))[1]['points']
        points=evaluate(article)
        self.assertGreater(points[2],evaluate(dict(article,title='某公司营收增长'))[2])
        self.assertGreater(points[3],evaluate(article,closest=.99)[3])
        self.assertGreater(points[4],evaluate(article,dt=NOW+timedelta(days=8))[4])

    def test_semantic_channel_isolation_and_cache(self):
        if not (semantic.ENGINE/'model_quint8_avx2.onnx').exists():
            self.skipTest('可选模型未安装')
        items,sources=batch()
        # Identical article text must still use distinct channels for topic selection.
        items.append(fixture('学习','repeat',EXAMPLES['科技'][0]))
        original=fixture('legacy','old','Using agents to generate and review code')
        original.pop('channel')
        original.update(kind='论文',tags=['AI 编程'])
        items.append(original)
        sources['legacy']=dict(mode='arxiv',name='原订阅')
        real_analyze=semantic.analyze
        with tempfile.TemporaryDirectory() as temp:
            cache=Path(temp)/'test.sqlite3'
            with patch('semantic.analyze',side_effect=lambda rows:real_analyze(rows,cache)):
                stats=scoring.rate(items,sources,NOW)
            self.assertEqual(stats['ai'],len(items),stats)
            self.assertTrue(stats['encoded']>0)
            with patch('semantic.encode',side_effect=AssertionError('不应重复计算')):
                second,details=real_analyze(items,cache)
            self.assertEqual(details['encoded'],0)
            for r in items:
                info=r['rating']
                self.assertEqual(sum(info['points']),r['score'])
                self.assertEqual(second[r['uid']][0],info['interest'])
                self.assertTrue(all(0<=p<=n for p,(_,n) in zip(info['points'],scoring.DIMENSIONS)))
                if r.get('channel'):
                    self.assertTrue(info['interest'].startswith(r['channel']+' · '),info)
            self.assertNotIn('channel',original)
            self.assertIn(original['rating']['interest'],json.loads((semantic.ROOT/'config'/'interests.json').read_text(encoding='utf-8')))
            self.assertGreater(second['repeat'][2],.99)

if __name__=='__main__':unittest.main()
