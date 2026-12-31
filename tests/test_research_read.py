"""Offline integration tests for reading, attribution and plain-language output."""
from contextlib import nullcontext
from datetime import datetime
import json
from unittest import TestCase
from unittest.mock import patch,Mock

import feeds
import research
import research_read as rr

TOPIC='云计算的能耗进展如何？'

def sample(i=1):
    return dict(id=i,source='研究机构',title='云计算节能试验',url=f'https://source{i}.example.org/paper',
                kind='论文',desc='此前只公布研究目标，未提及实施方法或测量数据。'*4,
                time=feeds.fmt(datetime.now(feeds.TZ)),label='发表日',origin='online')

def body():
    return [dict(page=1,text='一、引言\n\n'+'本研究探讨云计算中心在高峰时段的供电。'*190),
            dict(page=9,text='二、现场试验\n\n'+'团队对照测试了不同调度方式。'*50+
                 '仅在夜间测试时节约能源 18%。在白天负载较高时效果仍需实测。')]

def progress(*a):
    pass

class ReadingTests(TestCase):
    def test_no_model_extracts_text_without_claiming_complete_analysis(self):
        r=sample()
        with patch.object(rr.fulltext_fetch,'fetch',return_value=('https://example.org/p.pdf',body(),'')):
            stats=rr.enrich([r],['云计算'],research.primary_rows,None,progress)
        self.assertEqual(stats['excerpts'],1)
        self.assertEqual(stats['complete'],0)
        self.assertEqual(r['reading']['read'],0)
        pages={part['page']:part['text'] for part in body()}
        self.assertIn(r['_body'].rstrip('…'),pages[r['reading']['passages'][0]['page']])
        self.assertIn('原文摘录',research.evidence_basis(r))
        self.assertFalse(research.analyze_one(None,TOPIC,r)['generated'])

    def test_all_pages_and_long_paragraphs_survive(self):
        raw='开头'+('一段长文字。'+('abcd'*98))*155+'文档最末页'
        parts=rr.chunks([dict(page=2,text=raw)])
        self.assertGreater(len(parts),2)
        self.assertEqual(''.join(t[2] for chunk in parts for t in chunk),raw)
        self.assertTrue(all(len(t[2].encode('utf8'))<=rr.BLOCK_BYTES for chunk in parts for t in chunk))

    def test_no_invented_page_or_quotation(self):
        obj=rr._one(lambda x,s:('发现了一种限制','模型编造的原文和位置'),sample(),2,[(5,1,'第一段'),(8,2,'第二段')])
        self.assertEqual(obj['place'],'第 5–8 页')
        self.assertFalse(obj['quote'])
        obj=rr._one(lambda x,s:('比较两种方式','实验条件只适合实验室'),sample(),1,[(0,4,'概述'),(0,5,'实验条件只适合实验室环境。')])
        self.assertEqual(obj['place'],'第 5 段')
        self.assertEqual(obj['quote'],'实验条件只适合实验室')

    def test_reading_capacity_and_failure_are_visible(self):
        pages=body()
        rows=[sample(),sample(2)]
        reader=lambda r,t:('结论仅限该实验环境','')
        with patch.object(rr.fulltext_fetch,'fetch',return_value=('https://example.org/p.pdf',pages,'')),patch.object(rr,'MAX_CALLS',2):
            stats=rr.enrich(rows,['云计算'],research.primary_rows,reader,progress)
        self.assertEqual(stats['complete'],0)
        self.assertEqual(stats['used'],2)
        for r in rows:
            self.assertEqual(research.evidence_basis(r),'论文正文选段')
            self.assertEqual(r['reading']['read'],1)
        r=sample()
        with patch.object(rr.fulltext_fetch,'fetch',return_value=('https://example.org/p.pdf',pages,'')):
            stats=rr.enrich([r],['云计算'],research.primary_rows,lambda *a:None,progress)
        self.assertEqual(stats['used'],0)
        self.assertEqual(research.evidence_basis(r),'论文摘要')

    def test_failed_download_and_abstract_only(self):
        row=sample()
        row['desc']*=3
        for result in [('',[],'需要订阅'),('https://example.org/record',[dict(page=0,text=row['desc'])],'')]:
            reader=Mock(side_effect=AssertionError)
            with patch.object(rr.fulltext_fetch,'fetch',return_value=result):
                stats=rr.enrich([row],['云计算'],research.primary_rows,reader,progress)
            self.assertFalse(stats['fetched'])
            self.assertTrue(row['fetchIssue'])
            reader.assert_not_called()

    def test_web_report_uses_details_only_found_on_last_page(self):
        def request(path,payload,timeout):
            purpose=payload['response_format']['json_schema']['name']
            data=json.loads(payload['messages'][1]['content'])
            if purpose=='read_passage':
                if '18%' in data['原文']:
                    out=dict(point='团队在夜间测试时节约能源 18%，白天仍需测试',anchor='仅在夜间测试时节约能源 18%')
                else:out=dict(point='',anchor='')
            elif purpose=='summary':
                self.assertIn('18%',str(data))
                out=dict(conclusion='团队在夜间进行的节能试验节约能源 18%，白天的负载下还不能确认。')
            elif purpose=='explain':
                self.assertIn('夜间',str(data))
                out=dict(takeaway='测试发现晚上可以少用电',use='如果把工作挪到夜间，机房或许能省电',limit='白天还没有实测')
            else:out={}
            return dict(choices=[dict(message=dict(content=json.dumps(out)))])
        row=sample()
        events=[]
        with patch('research._read',side_effect=lambda path,default:default),\
             patch('research.summarizer.local_engine',return_value=nullcontext(request)),\
             patch('research.research_sources.search',return_value=([row],[dict(name='资料库',status='ok',count=1)])),\
             patch('research.research_rank.rank',return_value=([row],dict(online=1,local=0,matched=1))),\
             patch.object(rr.fulltext_fetch,'fetch',return_value=('https://source1.example.org/file.pdf',body(),'')):
            result=research.run(TOPIC,progress=lambda s,*args:events.append(s))
        self.assertEqual(result['coverage']['complete'],1)
        self.assertEqual(result['plain']['refs'],[1])
        self.assertEqual(result['plain']['basis'],'正文')
        self.assertEqual(result['answer'][0]['basis'],'正文')
        self.assertIn('18%',result['answer'][0]['text'])
        self.assertEqual(row['reading']['passages'][0]['page'],9)
        self.assertNotIn('_body',row)
        self.assertNotIn('本研究探讨云计算中心',json.dumps(result,ensure_ascii=False))
        self.assertIn('read',events)
        self.assertIn('explain',events)

    def test_no_invented_plain_numbers_or_unknown_sources(self):
        self.assertFalse(research.grounded('支持 8 个芯片','仅在 8 Gen 3 芯片上测试'))
        self.assertTrue(research.grounded('研究覆盖 8 个芯片','Tests run on 8 chips.'))
        obj=dict(takeaway='耗电量降低 92%，获评第一',use='举例说明',limit='没有对照')
        row=sample()
        row['basis']='论文摘要'
        sections=[dict(findings=[dict(id=1,claim='设备仍在测试中',generated=True)])]
        with patch('research.ask',return_value=obj):
            self.assertFalse(research.explain(Mock(),TOPIC,sections,[row]))
        with patch('research.ask',return_value=dict(takeaway='设备能让视频通话不卡',use='更快',limit='需要实际测试')):
            self.assertFalse(research.explain(Mock(),TOPIC,sections,[row]))
        self.assertFalse(research.explain(None,TOPIC,sections,[row]))

    def test_unsubstantiated_example_is_excluded(self):
        row=sample()
        row['basis']='论文摘要'
        sections=[dict(findings=[dict(id=1,claim='实验室在验证固态电池如何规模化生产',generated=True)])]
        response=dict(takeaway='固态电池仍在测试生产方法',use='这种固态电池已经装进手机',limit='还需检验能否批量生产')
        with patch('research.ask',return_value=response):
            result=research.explain(Mock(),'固态电池商业化',sections,[row])
        self.assertNotIn('use',result)
        self.assertEqual(result['takeaway'],response['takeaway'])
        self.assertEqual(result['basis'],'摘要或简介')
