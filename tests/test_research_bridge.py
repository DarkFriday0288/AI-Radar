"""In-process protocol tests. All status writes target temporary directories."""
import base64
from contextlib import contextmanager, nullcontext, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import workbench_link as button


class ResearchBridgeTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.radar=Mock()
        self.radar.single_writer.return_value=nullcontext(True)
        self.engine=Mock()
        self.engine.run.return_value={'summary':'答复'}
        for p in (patch.multiple(button,DATA=self.folder,LINK=self.folder/'workbench-link.js'),
                  patch.dict(sys.modules,{'research':self.engine,'radar':self.radar}),
                  patch.object(button.os,'chdir'),patch.object(sys,'path',sys.path[:])):
            p.start()
            self.addCleanup(p.stop)
        self.uid='42'*16
        self.ticket='a1'*16
        self.prefix=f'{button.SCHEME}://research/{self.ticket}/{self.uid}/'
        self.payload=dict(q='最近端侧推理进展？',days=30,mode='web')
        button.atomic_js(button.LINK,button.ASSIGN,dict(scheme=button.SCHEME,ticket=self.ticket))

    def envelope(self,raw):
        return self.prefix+base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')

    def uri(self,**changes):
        data=dict(self.payload,**changes)
        return self.envelope(json.dumps(data,ensure_ascii=False,separators=(',',':')).encode('utf8'))

    def status(self,name='progress'):
        text=(self.folder/f'research-{name}.js').read_text('utf8')
        self.assertTrue(text.startswith('window.radarResearch=') and text.endswith(';'))
        return json.loads(text[len('window.radarResearch='):-1])

    def test_accept_and_reject_payloads(self):
        for days in (7,30,90,365):
            for mode in ('web','local'):
                q='汉'*180
                self.assertEqual(button.validate_research(self.uri(q=q,days=days,mode=mode)),
                                 (self.uid,q,days,mode))
        for fields in (dict(days=7.0),dict(days='90'),dict(days=False),dict(days=1),
                       dict(mode=[]),dict(mode='Web'),dict(q=None),dict(q=''),dict(q='  '),
                       dict(q='中'*181),dict(q='测\x00试'),dict(q='问题\n'),dict(q='\u202e控制'),
                       dict(q='分\u2029隔'),dict(extra='--install')):
            self.assertEqual(button.main(['--from-page',self.uri(**fields)]),2)
        for bad in (b'{"q":"a","days":7,"mode":"local","mode":"web"}',b'[]',b'{}',b'\xff',
                    b'{"q":"\\udc01","days":7,"mode":"web"}',b'{"q":"a","days":7}'):
            self.assertEqual(button.main(['--from-page',self.envelope(bad)]),2)
        self.radar.single_writer.assert_not_called()
        self.engine.run.assert_not_called()

    def test_reject_untrusted_envelopes(self):
        uri=self.uri()
        for bad in (uri+'/',uri+'?extra=1',uri+'#copy',uri+'=',uri+' --install',uri+'\n',
                    uri.replace(self.ticket,'b'*32),uri.replace(self.uid,'c'*33),
                    uri.replace('research','refresh'),uri.replace(button.SCHEME,'other'),
                    self.prefix+'eA%3D%3D',self.prefix+'a',self.prefix+'A'*1537):
            self.assertEqual(button.main(['--from-page',bad]),2)
        self.assertEqual(button.main(['--from-page',uri,'--remove']),2)
        button.atomic_js(button.LINK,button.ASSIGN,None)
        self.assertEqual(button.main(['--from-page',uri]),2)
        self.radar.single_writer.assert_not_called()
        self.assertEqual(len(list(self.folder.iterdir())),1)

    def test_two_round_dispatch(self):
        for bad in (3,True,None,'2',0):
            self.assertIsNone(button.validate_research(self.uri(rounds=bad)))
        self.assertEqual(button.main(['--from-page',self.uri(rounds=2)]),0)
        self.assertEqual(self.engine.run.call_args.kwargs,{'rounds':2})

    def test_success_report_and_safe_serialization(self):
        q='C++ & SQL 2026 的新趋势？'
        value={'question':q,'summary':'</script><script>1</script>\u2028中"文','sources':[1,2]}
        stages=[]
        def run(question,days,mode,cb):
            self.assertEqual((question,days,mode),(q,7,'local'))
            self.assertEqual(self.status()['stage'],'starting')
            for stage in ('plan','search','rank','analyze','write'):
                cb(stage,1,2)
                row=self.status()
                self.assertEqual((row['job'],row['stage'],row['done'],row['total']),
                                 (self.uid,stage,1,2))
                self.assertIsInstance(row['at'],int)
                self.assertNotIn('report',row)
                stages.append(stage)
            cb('unexpected',0,0)
            self.assertEqual(self.status()['stage'],'write')
            return value
        self.engine.run.side_effect=run
        self.assertEqual(button.main(['--from-page',self.uri(q=q,days=7,mode='local')]),0)
        row=self.status()
        self.assertEqual((row['stage'],row['report']),('done',value))
        self.assertEqual(len(stages),5)
        self.engine.run.assert_called_once()
        self.radar.refresh.assert_not_called()
        raw=(self.folder/'research-progress.js').read_text('utf8')
        self.assertNotIn('<',raw)
        self.assertNotIn(self.ticket,raw)
        self.assertTrue(raw.isascii())
        self.assertEqual(len(list(self.folder.iterdir())),2)

    def test_busy_never_alters_existing_report(self):
        self.radar.single_writer.return_value=nullcontext(False)
        button.atomic_js(self.folder/'research-progress.js',button.RESEARCH_ASSIGN,dict(job='active'))
        self.assertEqual(button.main(['--from-page',self.uri()]),0)
        self.assertEqual(self.status(),dict(job='active'))
        self.assertEqual(self.status('busy')['stage'],'busy')
        self.engine.run.assert_not_called()

    def test_failure_status_is_private_and_written_under_lock(self):
        seen=[]
        @contextmanager
        def lock():
            yield True
            seen.append(self.status()['stage'])
        self.radar.single_writer.side_effect=lock
        for error,reason in ((TimeoutError,'network'),(PermissionError,'files'),(ValueError,'failed')):
            self.engine.run.side_effect=error(self.ticket)
            stream=StringIO()
            with redirect_stdout(stream),redirect_stderr(stream):
                self.assertEqual(button.main(['--from-page',self.uri()]),1)
            self.assertEqual(stream.getvalue(),'')
            row=self.status()
            self.assertEqual((row['stage'],row['reason']),('error',reason))
            self.assertNotIn(self.ticket,str(row))
            self.assertNotIn(self.payload['q'],str(row))
        self.assertEqual(seen,['error']*3)

    def test_previous_result_is_replaced_and_nan_is_rejected(self):
        self.assertEqual(button.main(['--from-page',self.uri()]),0)
        self.assertEqual(self.status()['report']['summary'],'答复')
        self.engine.run.return_value={'result':float('nan')}
        self.assertEqual(button.main(['--from-page',self.uri()]),1)
        self.assertEqual(self.status()['stage'],'error')
        self.assertNotIn('report',self.status())
        self.assertFalse(list(self.folder.glob('*.tmp')))
