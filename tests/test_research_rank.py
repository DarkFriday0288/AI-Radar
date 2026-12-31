"""Offline tests for traceable evidence selection. No model, data writes, or network."""
from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import patch

import feeds
import research_rank as rr


NOW=datetime(2026,12,27,4,0,tzinfo=feeds.TZ)
QUESTION='端侧大模型推理最近有哪些新进展？哪些落地方案值得关注？'


def row(name,n,age=1,host='lab.example.org',**extra):
    data=dict(title=name,desc='',source=host,url=f'https://{host}/{n}',
              time=feeds.fmt(NOW-timedelta(days=age)),kind='技术',label='发布')
    data.update(extra)
    return data


class ResearchRankTests(TestCase):
    def setUp(self):
        mock=patch.object(rr,'_semantic',side_effect=ImportError('no model'))
        self.model=mock.start()
        self.addCleanup(mock.stop)

    def test_fallback_terms(self):
        self.assertEqual(rr.fallback_terms(QUESTION),['端侧 大模型 推理','on-device llm inference'])
        self.assertIn('solid-state battery commercialization',rr.fallback_terms('固态电池商业化进展'))
        self.assertIn('ai agent',rr.fallback_terms('最近三个月，AI Agent 有什么新进展？'))
        self.assertEqual(rr.fallback_terms(''),[])
        self.assertIn('solid-state battery commercialization',rr.fallback_terms('固态电池商业化还面临哪些瓶颈？'))
        self.assertIn('ai design tools',rr.fallback_terms('AI 设计工具如何改变从原型到代码的工作流？'))

    def test_multilingual_specificity_and_counts(self):
        data=[row('显存与云端大模型推理',1),row('手机端摄影发布',2),
              row('端侧大模型推理库进入公测阶段',3),row('The on-device LLM inference system',4)]
        online=[row('On-device LLM optimization',5,desc='Quantized inference on handheld devices.')]
        result,stats=rr.rank(QUESTION,['端侧大模型推理','on-device LLM inference','AI','LLM'],30,NOW,data,online)
        self.assertEqual([r['id'] for r in result],[1,2,3])
        self.assertEqual({r['url'] for r in result},{x['url'] for x in data[2:]+online})
        self.assertEqual((stats['matched'],stats['online'],stats['local']),(3,1,2))
        self.assertNotIn('id',data[-1])
        self.assertEqual(stats['method'],'主题词匹配')

    def test_date_and_origin(self):
        data=[row('固态电池近期量产',1,age=7),row('固态电池投产',2,age=7.001),
              row('固态电池商业化',3,time='bad'),row('固态电池新工厂投产',4,age=-1),
              row('固态电池商业化机会',5,url='javascript:run()'),
              row('电池技术产业化',6,intro='固态电池量产'),row('固态电池实验室研究',7)]
        online=[row('Solid-state batteries pilot production',8,age=.01)]
        result,stats=rr.rank('固态电池商业化进展',[],7,NOW,data,online)
        self.assertEqual([x['origin'] for x in result],['online','local'])
        self.assertEqual(stats['matched'],2)

    def test_general_edge_vision_is_not_an_llm_result(self):
        data=[row('Edge AI model inference for object detection',1),
              row('Edge LLM inference for mobile applications',2)]
        result,_=rr.rank(QUESTION,['端侧大模型推理','Edge AI model inference'],30,NOW,data,[])
        self.assertEqual([r['title'] for r in result],[data[1]['title']])

    def test_no_weak_or_substring_hits(self):
        data=[row('AI 大模型通用智能推理引擎',1),row('AI 大模型 news',2),
              row('Python packaging examples',3)]
        self.assertEqual(rr.rank(QUESTION,['AI','大模型'],30,NOW,data,[])[0],[])
        self.assertEqual(rr.rank('RAG',['RAG'],30,NOW,[row('garage service',1)],[])[0],[])
        self.assertEqual(rr.rank('',[],30,NOW,data,[])[0],[])
        self.model.assert_not_called()

    def test_canonical_and_headline_dedup(self):
        title='On-device LLM inference in compact language models'
        local=[row(title,1,url='https://arxiv.org/pdf/2612.00001v1.pdf'),
               row('端侧大模型推理研究报告',2,url='https://foo.test/a?utm_source=sample'),
               row('端侧大模型推理技术方案',3,url='https://foo.test/a')]
        online=[row('端侧大模型推理实验',4,url='https://huggingface.co/papers/2612.00001'),
                row(title+'!',5,host='example.test')]
        result,stats=rr.rank(QUESTION,None,30,NOW,local,online)
        self.assertLessEqual(len(result),3)
        self.assertEqual(sum('foo.test' in x['url'] for x in result),1)
        self.assertEqual(stats['matched'],len(result))

    def test_semantic_reorder_and_source_diversity(self):
        rows=[row('端侧推理框架 '+str(i),i,host='first.example' if i<3 else 'second.example')
              for i in range(4)]
        self.model.side_effect=None
        self.model.return_value=[.85,.7,.55,.65]
        result,stats=rr.rank('端侧推理',['端侧推理'],30,NOW,rows,[],limit=2)
        self.assertEqual([x['source'] for x in result],['first.example','second.example'])
        self.assertIn('MiniLM',stats['method'])
        self.assertEqual(stats['matched'],4)
        self.assertEqual(stats['local'],2)

    def test_original_publisher(self):
        data=[row('端侧推理速度更新',1,host='news.google.com',
                  source='Google 新闻 · 最新',desc='原媒体 · 信息科技日报')]
        found,_=rr.rank('端侧推理',['端侧推理'],30,NOW,data,[])
        self.assertEqual((found[0]['source'],found[0]['desc']),('信息科技日报',''))

    def test_planner_drift_and_incidental_mentions(self):
        data=[row('AI 大模型融资和芯片市场',1),
              row('端侧大模型推理',2),
              row('端侧大模型推理',3,host='another.org'),
              row('硬件租赁服务',4,desc='本条介绍服务细节。'*40+'提供端侧推理大模型。')]
        hits,stats=rr.rank(QUESTION,['芯片','chips','AI'],30,NOW,data,[])
        self.assertEqual(stats['matched'],1)
        self.assertEqual(hits[0]['title'],'端侧大模型推理')

    def test_keep_commercialization_when_planner_shortens_topic(self):
        data=[row('固态电池产业化的瓶颈',1),row('固态电池材料的实验室测试',2)]
        hits,stats=rr.rank('固态电池商业化进展',['固态电池','solid-state batteries'],30,NOW,data,[])
        self.assertEqual(stats['matched'],1)
        self.assertIn('产业化',hits[0]['title'])

    def test_analytical_followup_is_not_a_required_search_phrase(self):
        q='固态电池商业化进展如何？量产还面临哪些瓶颈？'
        terms=['固态电池商业化 量产还面临 瓶颈','固态电池商业化现状与量产挑战','固态电池 商业化','solid-state battery commercialization']
        data=[row('固态电池量产时间表',1),row('Solid-state batteries pilot production',2),row('固态电池化学性能测试',3)]
        hits,_=rr.rank(q,terms,90,NOW,data,[])
        self.assertEqual({x['title'] for x in hits},{data[0]['title'],data[1]['title']})
