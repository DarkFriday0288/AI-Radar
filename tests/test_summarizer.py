"""Offline checks for local summaries, fallbacks, cache keys and release filtering."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from contextlib import contextmanager

import summarizer as llm
import radar, feeds

class SummaryTests(unittest.TestCase):
    def test_reject_bad_responses(self):
        for text in ('', 'Only English.', '翻译结果 테스트 内容。', '<b>中文有脚本标记</b>','请提供原文以便阅读。'):
            self.assertFalse(llm.usable(text))
        original='OpenAIが未公開だった7つの社内限定AIモデルを追加'
        for text in ('微软发布新模型。','OpenAI 发布 5 个模型。','OpenAI 发布五款模型。'):
            self.assertFalse(llm.supported(original,text))
        self.assertTrue(llm.supported(original,'OpenAI 增加了 7 个之前仅内部使用的模型。'))
        self.assertTrue(llm.supported('a $73 million investment','该投资规模为 7300 万美元。'))
        self.assertFalse(llm.supported('2307件/小时','每小时处理 230 件。'))

    def test_retry_and_share_cache(self):
        calls=[]
        def request(path,params):
            calls.append(params['messages'])
            text='nothing here' if len(calls)==1 else '研究人员介绍了观测星空的方法。'
            return dict(choices=[dict(message=dict(content=text),finish_reason='stop')])
        @contextmanager
        def fake_engine():yield request
        row={'kind':'文章','channel':'科学','title':'观测记录','desc':'天文科学家介绍夜空观测方法','note':'绝密笔记'}
        with tempfile.TemporaryDirectory() as temp,patch.object(llm,'local_engine',fake_engine):
            path=Path(temp)/'digest.db'
            rows=[row.copy(),row.copy()]
            result=llm.enrich(rows,cache=path)
            self.assertEqual((result['covered'],result['generated'],len(calls)),(2,1,2))
            self.assertEqual(rows[0]['intro'],rows[1]['intro'])
            self.assertNotIn('绝密笔记',json.dumps(calls,ensure_ascii=False))
            more=[row.copy(),dict(row,title='新标题')]
            self.assertEqual(llm.enrich(more,cache=path,limit=0)['covered'],1)
            self.assertNotIn('intro',more[1])
            self.assertEqual(len(calls),2)

    def test_unavailable_model(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(llm,'local_engine',side_effect=FileNotFoundError()):
            r={'kind':'文章','title':'科技','desc':'原文摘要'}
            stats=llm.enrich([r],cache=Path(temp)/'s.db')
            self.assertEqual(stats['covered'],0)
            self.assertIn('FileNotFoundError',stats['error'])
            self.assertNotIn('intro',r)
            self.assertEqual(r['desc'],'原文摘要')

    def test_ignore_cached_ci_tags(self):
        now=feeds.stamp('2026-12-25T00:00:00+08:00')
        row={'title':'pytorch · ciflow/trunk/211169: Update','source':'torch','time':feeds.fmt(now)}
        sources={'torch':{'mode':'release','status':'cached','rows':[row]}}
        self.assertEqual(radar.archive_rows({'example':row},sources,now),({},0))

if __name__=='__main__':unittest.main()
