"""No HTTP traffic or real registry access during tests."""
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch,Mock
import json
import workbench_link as button

class ButtonTests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        mock=patch.multiple(button,DATA=self.folder,LINK=self.folder/'workbench-link.js')
        mock.start()
        self.addCleanup(mock.stop)
        self.uid='f'*32
        self.ticket='a'*32
        self.uri=button.SCHEME+'://refresh/'+self.ticket+'/'+self.uid
        button.atomic_js(button.LINK,button.ASSIGN,dict(scheme=button.SCHEME,ticket=self.ticket))
        self.radar=Mock()
        self.radar.single_writer.return_value=nullcontext(True)

    def status(self,name='progress'):
        value=(self.folder/('manual-'+name+'.js')).read_text('utf8')
        return json.loads(value.removeprefix('window.radarJob=').removesuffix(';'))

    def test_link_is_installation_specific(self):
        self.assertEqual(button.validate(self.uri),self.uid)
        for bad in (self.uri+'/',self.uri+'?x=1',self.uri.replace('refresh','open'),
                    self.uri.replace(self.ticket,'b'*32),'https://example.org/',''):
            self.assertIsNone(button.validate(bad))
        self.assertEqual(button.main(['--from-page',self.uri,'extra']),2)
        button.atomic_js(button.LINK,button.ASSIGN,None)
        self.assertEqual(button.main(['--from-page',self.uri]),2)

    def test_progress_and_done(self):
        def refresh(args,progress):
            self.assertFalse(args.build)
            self.assertIsNone(args.snapshot)
            self.assertEqual(self.status()['stage'],'starting')
            progress('sources',7,25)
            self.assertEqual(self.status()['done'],7)
            return dict(ok=24,total=25,covered=65,items=66,new=3,asOf='2026-12-26')
        self.radar.refresh.side_effect=refresh
        self.assertEqual(button.collect_once(self.uid,self.radar),0)
        result=self.status()
        self.assertEqual((result['stage'],result['total'],result['new']),('done',25,3))
        self.assertEqual(result['job'],self.uid)
        self.radar.refresh.assert_called_once()

    def test_duplicate_request_does_not_overwrite_active_job(self):
        self.radar.single_writer.return_value=nullcontext(False)
        button.atomic_js(self.folder/'manual-progress.js','window.radarJob=',dict(job='first'))
        self.assertEqual(button.collect_once(self.uid,self.radar),0)
        self.assertEqual(self.status()['job'],'first')
        self.assertEqual(self.status('busy')['stage'],'busy')
        self.radar.refresh.assert_not_called()

    def test_failure_is_reported_without_private_details(self):
        self.radar.refresh.side_effect=RuntimeError('未获得可用条目 https://private.example')
        self.assertEqual(button.collect_once(self.uid,self.radar),1)
        row=self.status()
        self.assertEqual((row['stage'],row['reason']),('error','network'))
        self.assertNotIn('private.example',str(row))
