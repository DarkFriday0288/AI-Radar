"""Exercise one-off research with in-memory sources and simulated model replies."""
from contextlib import nullcontext
from datetime import datetime, timedelta
import json
from threading import get_ident
from unittest import TestCase
from unittest.mock import Mock, patch

import feeds
import research


TOPIC='端侧大模型推理最近有哪些新进展？'
NOW=datetime.now(feeds.TZ)
CACHED=feeds.fmt(NOW-timedelta(hours=2))
ABSTRACT=('研究团队对便携设备上的端侧大模型推理进行对照测试，采用分块缓存减少峰值显存占用。'
          '报告称在相同测试条件下显存占用下降 18.5%，未报告设备功耗或续航的变化。')


def article(i,kind='论文',desc=ABSTRACT):
    return dict(id=i,title='端侧大模型推理的缓存优化方案 '+str(i),kind=kind,
                label='论文发表日' if kind=='论文' else '发布',time=CACHED,
                url=f'https://source{i}.example.org/item',source=f'来源{i}',desc=desc)


def outlet(status='ok',count=0):
    return dict(name='测试入口'+status,status=status,count=count,
                error='暂不可用' if status=='error' else '')


def reply(data,finish='stop'):
    return {'choices':[{'finish_reason':finish,'message':{'content':json.dumps(data,ensure_ascii=False)}}]}


class ResearchTests(TestCase):
    def setUp(self):
        self.archive=[article(1)]
        self.progress=[]
        self.thread=get_ident()

        def stub(name,**kwargs):
            ctx=patch(name,**kwargs)
            self.addCleanup(ctx.stop)
            return ctx.start()

        def read(path,default):
            self.assertIn(path.name,('items.json','status.json'))
            return self.archive if path.name=='items.json' else {'asOf':CACHED}

        self.read=stub('research._read',side_effect=read)
        self.engine=stub('research.summarizer.local_engine',side_effect=FileNotFoundError())
        self.search=stub('research.research_sources.search',side_effect=AssertionError('不应调用外部检索'))
        self.fetch=stub('research_read.fulltext_fetch.fetch',return_value=('',[],'测试未取正文'))
        stub('research.research_rank._semantic',side_effect=ImportError('无嵌入模型'))
        stub('socket.socket.connect',side_effect=AssertionError('禁止测试联网'))

    def notify(self,stage,done,total):
        self.assertEqual(self.thread,get_ident())
        self.progress.append((stage,done,total))

    def run_web(self,rows,checks):
        def search(terms,days,now,progress):
            self.assertEqual(days,30)
            self.assertTrue(terms)
            self.assertNotIn(TOPIC,terms)
            progress(len(checks),len(checks))
            return rows,checks
        self.search.side_effect=search
        result=research.run(TOPIC,mode='web',progress=self.notify)
        self.search.assert_called_once()
        return result

    def test_repo_question(self):
        for value in ['example/project 项目有哪些近期更新、真实使用反馈和同类替代方案？','https://github.com/example/project']:
            self.assertEqual(research.planning(value,None)[0],['example project'])
        for value in ['https://github.com/example/project?token=abc','https://another.example/owner/project']:
            self.assertFalse(research.planning(value,None)[0])

    def test_local_model_unavailable_only_returns_sourced_material(self):
        result=research.run(TOPIC,days=7,mode='local',progress=self.notify)
        self.search.assert_not_called()
        self.fetch.assert_not_called()
        self.assertEqual((result['cached'],result['days'],result['mode']),(CACHED,7,'local'))
        self.assertEqual(result['checks'],[])
        self.assertEqual(result['stats']['local'],1)
        self.assertEqual(result['stats']['online'],0)
        self.assertEqual(result['model'],'')
        self.assertFalse(result['answer'])
        self.assertTrue(any('模型' in w for w in result['warnings']))
        first=result['sections'][0]['findings'][0]
        self.assertFalse(first['generated'])
        self.assertEqual(first['claim'],self.archive[0]['title'])
        self.assertEqual(first['id'],result['evidence'][0]['id'])
        self.assertEqual(self.progress[0],('plan',0,1))
        self.assertIn(('write',1,1),self.progress)
        self.assertEqual(self.progress[-1],('explain',1,1))

    def test_web_partial_failure_keeps_online_and_local_evidence(self):
        checks=[outlet('ok',1),outlet('error')]
        result=self.run_web([article(2,'项目')],checks)
        self.assertEqual(result['checks'],checks)
        self.assertIn(('search',2,2),self.progress)
        self.assertEqual({r['origin'] for r in result['evidence']},{'local','online'})
        self.assertEqual({x['id'] for s in result['sections'] for x in s['findings']},{1,2})
        self.assertEqual(result['counts'],{'论文':1,'项目':1})
        self.assertTrue(any('部分' in text for text in result['warnings']))

    def test_search_outage_is_not_misrepresented_as_fresh_evidence(self):
        self.search.side_effect=OSError('模拟离线')
        result=research.run(TOPIC,mode='web')
        self.assertEqual(result['checks'][0]['status'],'error')
        self.assertEqual(result['stats']['online'],0)
        self.assertEqual([r['origin'] for r in result['evidence']],['local'])
        self.assertTrue(any('缓存' in w for w in result['warnings']))

    def test_successful_search_without_relevant_hits(self):
        self.archive=[]
        result=self.run_web([], [outlet('ok')])
        self.assertEqual(result['checks'][0]['status'],'ok')
        self.assertEqual(result['stats']['matched'],0)
        self.assertFalse(result['evidence'] or result['sections'] or result['answer'])
        self.assertTrue(any('相关' in w for w in result['warnings']))
        self.assertNotIn('analyze',[stage for stage,_,_ in self.progress])

    def test_private_question_never_sent_even_if_planner_proposes_terms(self):
        self.engine.side_effect=None
        self.engine.return_value=nullcontext(Mock(return_value=reply({'zh':'端侧大模型推理','en':'on-device LLM'})))
        for value in ('user@example.org','https://example.org/private','密钥：仅供个人','13800138000'):
            with self.subTest(value=value):
                result=research.run(TOPIC+' '+value,mode='web')
                self.assertFalse(result['terms'] or result['checks'])
                self.assertTrue(any('本地' in text or '私人' in text for text in result['warnings']))
        self.search.assert_not_called()

    def test_invalid_requests_are_rejected_before_search_or_model(self):
        for q,days,mode in [(' ',7,'local'),('a'*181,7,'web'),(TOPIC,12,'web'),(TOPIC,90,'other')]:
            with self.subTest(q=q,days=days,mode=mode),self.assertRaises(ValueError):
                research.run(q,days,mode)
        self.engine.assert_not_called()
        self.search.assert_not_called()
        self.read.assert_not_called()

    def test_unsupported_numbers_and_inline_reference_markers_are_rejected(self):
        self.assertTrue(research.grounded('峰值下降 18.5%。','实测下降 １８.５％。'))
        self.assertTrue(research.grounded('共有 1000 个样本。','共 1,000 个样本。'))
        for claim in ('显存占用下降 18.6%','显存占用下降 185%','显存占用下降 18.5% [2]','参见【3】'):
            with self.subTest(claim=claim):
                self.assertFalse(research.grounded(claim,ABSTRACT))

    def test_each_finding_is_bound_to_its_own_record(self):
        row=article(7)
        request=Mock(return_value=reply({'id':88,'claim':'显存占用降低了 65%','meaning':'效果如何？'}))
        result=research.analyze_one(request,TOPIC,row)
        self.assertEqual(result['id'],7)
        self.assertFalse(result['generated'])
        self.assertEqual(result['claim'],row['title'])
        request.return_value=reply({'id':88,'claim':'研究团队对便携设备上的端侧大模型推理进行对照测试，采用分块缓存减少峰值显存占用。报告称在相同测试条件下显存占用下降 18.5%。','meaning':'是否持续 72 小时？'})
        checked=research.analyze_one(request,TOPIC,row)
        self.assertTrue(checked['generated'])
        self.assertEqual(checked['id'],7)
        self.assertNotIn('72',checked['meaning'])

    def test_citation_ids_come_from_the_selected_material(self):
        rows=[article(i) for i in (2,4,6)]
        findings=[dict(id=r['id'],claim=r['title'],meaning='',generated=False) for r in rows]
        sections=[dict(name='研究与技术',findings=findings)]
        def request(path,body,timeout):
            name=body['response_format']['json_schema']['name']
            if name=='summary':
                return reply({'refs':[999],'conclusion':'便携设备上的端侧大模型推理采用分块缓存减少峰值显存占用，报告称在相同测试条件下显存占用下降 18.5%，但设备功耗和实际续航仍缺少可比数据。'})
            return reply({'gap':'缺少设备功耗测量。','nextA':'如何比较功耗？','nextB':'设备表现是否一致？'})
        answer,_,_=research.synthesize(request,TOPIC,sections,rows)
        self.assertTrue(answer)
        self.assertEqual(set(answer[0]['refs']),{2,4,6})
        false_reply=Mock(return_value=reply({'conclusion':'所有设备都能降低 91% 的显存占用'}))
        self.assertEqual(research.synthesize(false_reply,TOPIC,sections,rows)[0],[])

    def test_title_only_and_incomplete_generation_are_not_summaries(self):
        request=Mock(return_value=reply({'claim':'新的成果。'},finish='length'))
        first=research.analyze_one(request,TOPIC,article(1,desc=''))
        self.assertFalse(first['generated'])
        request.assert_not_called()
        second=research.analyze_one(request,TOPIC,article(2))
        self.assertFalse(second['generated'])
        request.assert_called_once()

    def test_evidence_context_and_unsupported_interpretation(self):
        title=article(1,desc='')
        report=[dict(findings=[dict(id=1,generated=False,claim=title['title'])])]
        request=Mock(side_effect=AssertionError('标题不用于综合'))
        self.assertEqual(research.synthesize(request,TOPIC,report,[title]),([],'',[]))
        self.assertEqual(research.evidence_basis(title),'仅标题')
        self.assertEqual(research.evidence_basis(article(1,'项目')),'项目自述')
        sim=article(2,desc='This simulation with representative parameters suggests a 50ms latency.')
        self.assertIn('仿真',research.evidence_basis(sim))
        estimate=Mock(return_value=reply({'claim':'实测设备可以在 50ms 内响应。','meaning':'如何验证？'}))
        self.assertFalse(research.analyze_one(estimate,TOPIC,sim)['generated'])
        self.assertFalse(research.grounded('响应速度提高了 10 个百分点','two workloads, 10 points apart'))
        self.assertFalse(research.grounded('已公开基准测试结果','an on-device demo'))

    def test_preserve_specific_terms(self):
        planner=Mock(return_value=reply({'zh':'端侧大模型推理','en':'Edge AI Model Inference'}))
        terms,_=research.planning(TOPIC,planner)
        self.assertEqual(terms[:2],['端侧大模型推理','on-device llm inference'])
