"""Offline integration of local model preferences with the existing manual workflow."""
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json,os
import modelcenter as models
import workbench_link as bridge
import feeds,scoring,summarizer,radar,digest

class ModelCenterTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.path=self.home/'data'/'profile.json'
        for p in (patch.multiple(models,ROOT=self.home,FILE=self.path),
                  patch.dict(os.environ,RADAR_GGUF='',OLLAMA_MODELS=str(self.home/'ollama')),
                  patch('deepseek_qa.token',return_value='mock-secret-not-sent')):
            p.start()
            self.addCleanup(p.stop)

    def save(self,**opts):
        return models.handle(dict(op='save',profile=dict(models.DEFAULTS,**opts)))

    def test_profiles_allow_only_known_choices(self):
        self.assertEqual(models.load(),models.DEFAULTS)
        saved=self.save(qa='deepseek-v4-pro',research='off',scoring='rules')
        self.assertNotIn('mock-secret',json.dumps(saved))
        self.assertNotIn('mock-secret',self.path.read_text('utf8'))
        self.assertEqual(models.load(),saved['profile'])
        self.assertRaises(FileNotFoundError,models.selected,'research')
        for opts in (dict(token='key'),dict(qa='arbitrary'),dict(qa=[]),dict(research='../elsewhere'),
                     dict(summary='gguf-'+'a'*24),dict(scoring='url')):
            self.assertRaises(ValueError,self.save,**opts)
        self.assertEqual(models.load(),saved['profile'])

    def test_select_local_file_changes_cache_identity(self):
        folder=self.home/'.engine/gguf';folder.mkdir(parents=True)
        path=folder/'local.gguf'
        path.write_bytes(b'GGUF-test')
        (folder/'bad.gguf').write_bytes(b'unrecognized')
        options=models.handle({'op':'inspect'})['choices']
        self.assertEqual(len(options),1)
        key=options[0]['id']
        self.save(summary=key)
        self.assertEqual(models.selected('summary')[0],path)
        self.assertEqual(summarizer.model_label('summary'),path.name)
        path.write_bytes(b'GGUF-a-different-model')
        self.assertNotIn(key,models.available())
        self.assertRaises(FileNotFoundError,models.selected,'summary')

    def test_ollama_default_manifest(self):
        digest='7'*64
        manifest=self.home/'ollama/manifests/registry.ollama.ai/library/qwen3.5/2b'
        blob=self.home/'ollama/blobs'/('sha256-'+digest)
        manifest.parent.mkdir(parents=True)
        blob.parent.mkdir(parents=True)
        blob.write_bytes(b'GGUF-example')
        manifest.write_text(json.dumps({'layers':[{'mediaType':'application/vnd.ollama.image.model','digest':'sha256:'+digest}]}))
        self.assertEqual(models.selected('research'),(blob,'qwen3.5:2b'))

    def test_disable_summary_and_semantics(self):
        self.save(summary='off',scoring='rules')
        now=datetime.now(feeds.TZ)
        items=[dict(uid='a',title='开源研究',time=feeds.fmt(now),desc='新工具',kind='技术',url='https://example.org/a',source='A',refs=[['A','https://example.org/a']],sections=['AI'],tags=[])]
        with patch('summarizer.local_engine') as gen,patch('semantic.analyze') as embed:
            summary=summarizer.enrich(items,cache=self.home/'test.db')
            stats=scoring.rate(items,{'A':dict(mode='feed',group='技术')},now)
            gen.assert_not_called()
            embed.assert_not_called()
        self.assertFalse(summary['generated'])
        self.assertEqual(stats['method'],'规则')
        self.assertIn('AI模板',items[0]['rating']['reasons'][-1])
        self.assertEqual(sum(items[0]['rating']['points']),items[0]['score'])

    def test_router_is_exclusive_and_validates_action(self):
        with patch('radar.single_writer',return_value=nullcontext(False)):
            self.assertIn('problem',bridge.settings_action('models',{'op':'inspect'}))
        with patch('radar.single_writer',return_value=nullcontext(True)):
            self.assertIn('result',bridge.settings_action('models',{'op':'inspect'}))
            self.assertIn('problem',bridge.settings_action('models',{'op':'invalid'}))
            self.assertIn('problem',bridge.settings_action('else',{}))
        self.assertFalse(self.path.exists())

    def test_paused_sources_keep_history_not_new_material(self):
        now=datetime.now(feeds.TZ)
        old={'original':dict(title='记录',source='A',time=feeds.fmt(now))}
        sources={'A':dict(mode='feed',status='paused',rows=[{'title':'新内容'}])}
        archive,new=radar.archive_rows(old,sources,now)
        self.assertEqual(archive,old)
        self.assertEqual(new,0)

    def test_semantic_group_needs_corroborating_names(self):
        a=digest._signature('OpenAI Codex client switches to cloud browsing')
        b=digest._signature('OpenAI Codex supports remote tasks')
        c=digest._signature('Google Gemini supports remote tasks')
        self.assertFalse(digest._same(a,c,True))
        self.assertFalse(digest._same(a,b))
        self.assertTrue(digest._same(a,b,True))
