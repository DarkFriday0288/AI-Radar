"""Offline regression tests for both monitoring windows and article drill-down."""
from datetime import datetime,timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pulse

NOW=datetime(2026,12,26,13,tzinfo=pulse.TZ)
OBSERVED=[NOW-i*pulse.DAY for i in range(16)]

def article(uid,title,age=1,**fields):
    row=dict(uid=str(uid),title=title,source='来源'+str(uid),desc='',sections=['股票'],
             tags=[],kind='文章',time=(NOW-timedelta(hours=age)).isoformat())
    row.update(fields)
    return row

def find(rows,name):
    return next(r for r in rows if r['name']==name)


class PulseTests(unittest.TestCase):
    def test_aliases_boundary_counts_and_titles(self):
        items=[article('x','英伟达与 NVDA 盘后股价',score=75),
               article('y','2. NVIDIA 新消息',23,score=88),
               article(3,'NVDA 财报日',24),article(4,'英伟达昨日收盘',36),
               article(5,'芯片供给影响 NVIDIA',47),article(6,'NVDA 更早的消息',48)]
        out=pulse.analyze(items,NOW,OBSERVED)
        self.assertEqual(out['day']['total'],2)
        row=find(out['day']['terms'],'英伟达')
        self.assertEqual((row['count'],row['previous'],row['sources']),(2,3,2))
        self.assertTrue(row['comparable'])
        self.assertEqual(row['uids'],['y','x'])
        self.assertEqual(len(row['daily']),7)
        self.assertEqual(sum(row['daily']),6)
        self.assertEqual(row['daily'][-1],1)
        self.assertEqual(find(out['week']['industries'],'股票市场')['count'],6)
        self.assertFalse(find(out['week']['terms'],'英伟达')['comparable'])

    def test_noise_dedup_and_dynamic_terms(self):
        items=[article(1,'澄海科技发布新模型 HyperLynx'),article(2,'澄海科技推出 HyperLynx 测试版'),
               article(2,'澄海科技发言'),article(3,'GitHub 版本',label='版本发布'),
               article(4,'测试仓库',trend={}),article(5,'网站排名',starboard={}),
               article(6,'Show HN: DemoProject'),article(7,'Show HN: DemoLimit'),
               article(8,'超过两周的资料',14*24),article(9,'未来的消息',-1)]
        out=pulse.analyze(items,NOW,[])
        self.assertEqual(out['day']['total'],4)
        self.assertEqual({r['name'] for r in out['day']['terms']},{'HyperLynx','澄海科技'})
        self.assertFalse(out['week']['comparable'])

    def test_coverage_and_compaction(self):
        items=[article(i,f'OpenAI 快讯 {i}',i*3) for i in range(16)]
        with TemporaryDirectory() as root,patch.object(pulse,'RUNS',Path(root)/'runs.jsonl'):
            pulse.RUNS.write_text('bad line\n'+json.dumps(dict(ok=3,asOf=NOW.isoformat())),encoding='utf8')
            out=pulse.analyze(items,NOW)
        self.assertFalse(out['day']['comparable'])
        self.assertFalse(out['day']['terms'][0]['comparable'])
        reduced=pulse.compact(out)
        self.assertEqual(len(reduced['week']['terms'][0]['uids']),3)
        self.assertEqual(len(out['week']['terms'][0]['uids']),16)
        self.assertEqual(pulse.compact(pulse.analyze([],NOW,[]))['day']['total'],0)


if __name__=='__main__':
    unittest.main()
