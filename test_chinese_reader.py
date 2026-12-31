"""No network and no model process. Check translation, caching and manual mode."""
import json
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import chinese_reader as zh

class ChineseReaderTests(TestCase):
    def setUp(self):
        self.article = dict(uid='a', title='New example model supports 15 languages',desc='Library 2.1 supports speech recognition.')
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cache = Path(temp.name)/'reader-zh.json'

    def test_reject_extra_numbers_and_instructions(self):
        self.assertIsNone(zh.parse(self.article,'新模型支持 150 种语言'))
        self.assertIsNone(zh.parse(self.article,'请提供更多材料'))
        self.assertIsNone(zh.parse(self.article,'<think>想一想</think>'))
        answer = zh.parse(self.article,'标题：新模型支持 15 种语言\n摘要：语音识别库更新到 2.1 版。')
        self.assertEqual(answer['title'],'新模型支持 15 种语言')
        self.assertEqual(answer['summary'],'语音识别库更新到 2.1 版。')

    def test_cache_and_skip_local_headlines(self):
        items=[self.article,dict(uid='b', title='国内团队开源语音模型',desc='')]
        def fake_request(path,data,timeout):
            self.assertNotIn('notes',str(data))
            return {'choices':[{'message':{'content':'新模型支持 15 种语言\n语音识别库更新到 2.1 版。'}}]}
        with patch('summarizer.local_engine',return_value=nullcontext(fake_request)) as launch:
            a=zh.enrich(items,cache=self.cache)
            b=zh.enrich(items,cache=self.cache)
            self.assertEqual((a['generated'],b['generated'],launch.call_count),(1,0,1))
            self.assertEqual(self.article['title'],'New example model supports 15 languages')
            self.assertEqual(self.article['intro'],'语音识别库更新到 2.1 版。')
            self.assertNotIn('b',json.loads(self.cache.read_text(encoding='utf-8')))

    def test_no_engine_when_disabled(self):
        with patch('modelcenter.load',return_value={'summary':'off'}),patch('summarizer.local_engine') as launch:
            self.assertEqual(zh.enrich([self.article],cache=self.cache)['attempted'],0)
            launch.assert_not_called()
