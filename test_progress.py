"""Exercise manual refresh progress with temporary files and no network or models."""
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import get_ident
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import feeds
import radar
import summarizer


class ManualProgressTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.cache=root/'summaries.sqlite3'
        self.thread=get_ident()
        self.events=[]
        self.workers=set()
        self.args=SimpleNamespace(build=False,snapshot=None,summarize=False,fragment=None)
        self.when=feeds.fmt(datetime.now(feeds.TZ)-timedelta(hours=1))
        self.entries=[dict(name=f'订阅{i}',group='测试',mode='feed',kind='新闻',url=f'https://example.org/{i}')
                      for i in range(3)]

        def fake_process(s,prior,now):
            self.workers.add(get_ident())
            # Two distinct URLs use the same prompt, one source is unavailable.
            row=dict(title='新产品发布',desc='',url=s['url'],label='发布',time=self.when,kind='新闻')
            if s is self.entries[2]:
                return dict(s,status='error',rows=[],error='测试离线')
            return dict(s,status='ok',rows=[row],error='')

        def fake_score(items,sources,now):
            for item in items:item['score']=71
            return dict(method='规则',encoded=0,total=len(items),ai=0)

        def fake_answer(request,material):
            self.workers.add(get_ident())
            return '新产品正式发布。'

        real_enrich=summarizer.enrich
        def isolated_enrich(items,**kwargs):
            return real_enrich(items,cache=self.cache,**kwargs)

        def mock(path,**kwargs):
            p=patch(path,**kwargs)
            self.addCleanup(p.stop)
            return p.start()

        mock('radar.DATA',new=root)
        mock('radar.STATE',new=root/'state.json')
        self.publish=mock('radar.publish')
        self.market=mock('radar.markets.collect',return_value={'rows':[]})
        mock('radar.scoring.rate',side_effect=fake_score)
        mock('radar.weekly.build',return_value={})
        mock('radar.pulse.analyze',return_value={})
        mock('feeds.load_sources',return_value=self.entries)
        self.process=mock('feeds.process',side_effect=fake_process)
        mock('feeds.fetch',side_effect=AssertionError('不应联网'))
        mock('summarizer.enrich',side_effect=isolated_enrich)
        self.engine=mock('summarizer.local_engine',return_value=nullcontext(None))
        self.answer=mock('summarizer.answer',side_effect=fake_answer)
        mock('builtins.print')

    def progress(self,stage,done,total):
        self.events.append((stage,done,total,get_ident()))

    def test_manual_refresh_and_cached_rebuild(self):
        with radar.single_writer() as acquired:
            self.assertTrue(acquired)
            result=radar.refresh(self.args,self.progress)
        self.assertEqual(result,dict(asOf=radar.load(radar.STATE,{})['asOf'],new=2,ok=2,total=3,covered=2,items=2))
        self.assertNotIn(self.thread,self.workers)
        self.assertTrue(self.workers)
        self.assertEqual({r[-1] for r in self.events},{self.thread})
        self.assertEqual([r[:3] for r in self.events],[
            ('sources',0,3),('sources',1,3),('sources',2,3),('sources',3,3),
            ('market',0,1),('market',1,1),('score',0,2),('score',2,2),
            ('summary',0,2),('summary',2,2),('publish',0,1),('publish',1,1)])
        self.assertEqual(self.answer.call_count,1)
        self.args.build=True
        self.events.clear()
        result=radar.refresh(self.args,self.progress)
        self.assertEqual(result['new'],0)
        self.assertEqual(result['covered'],2)
        self.assertEqual([r[:3] for r in self.events],[
            ('score',0,2),('score',2,2),('summary',0,2),('summary',2,2),
            ('publish',0,1),('publish',1,1)])
        self.assertEqual(self.engine.call_count,1)
        self.assertEqual(self.market.call_count,1)
        self.assertEqual(self.publish.call_count,2)

    def test_no_callback_compatible(self):
        self.assertEqual(radar.refresh(self.args)['items'],2)
        self.assertEqual(radar.refresh(self.args)['new'],0)

    def test_no_sources_succeeded_does_not_publish(self):
        self.process.side_effect=lambda s,prior,now:dict(s,status='error',error='离线',rows=[])
        with self.assertRaises(RuntimeError):
            radar.refresh(self.args,self.progress)
        self.assertEqual(self.events[-1][:3],('sources',3,3))
        self.market.assert_not_called()
        self.engine.assert_not_called()
        self.publish.assert_not_called()
        self.assertFalse(radar.STATE.exists())

    def test_summary_failure_counts_attempts_separately(self):
        self.answer.side_effect=ValueError('无有效摘要')
        result=radar.refresh(self.args,self.progress)
        self.assertEqual(result['covered'],0)
        self.assertIn(('summary',2,2,self.thread),self.events)
        self.assertEqual(self.events[-1][:3],('publish',1,1))

    def test_publish_failure_does_not_claim_completion(self):
        self.publish.side_effect=OSError('写入失败')
        with self.assertRaises(OSError):
            radar.refresh(self.args,self.progress)
        self.assertEqual(self.events[-1][:3],('publish',0,1))
        self.assertFalse(radar.STATE.exists())
