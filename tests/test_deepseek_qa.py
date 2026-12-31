import io,json,os,queue,threading,tempfile,unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch,Mock
from urllib.error import HTTPError
import deepseek_qa as qa
import workbench_link as link

DEMO='local-only-fake-key-123456'
JOB='2'*32
CAP='a'*64

class QaTests(unittest.TestCase):
    def setUp(self):
        self.payload=dict(model='deepseek-flash',question='有哪些进展？',previous='',
                          materials=[dict(title='标题1',date='2026-12-29',source='来源',text='来源简介')])

    def test_protocol(self):
        for op in ('ask','setup'):
            uri=link.SCHEME+'://'+op+'/'+'f'*32+'/'+JOB+'/'+CAP
            with patch.object(link,'current_ticket',return_value='f'*32):
                self.assertEqual(link.validate_qa(uri),(op,JOB,CAP))
                for bad in [uri+'/',uri[:-1],uri+'?x',uri.replace('f'*32,'e'*32),uri.replace(op,'chat')]:
                    self.assertIsNone(link.validate_qa(bad))
                self.assertIsNone(link.validate(uri))
                self.assertIsNone(link.validate_research(uri))

    @unittest.skipUnless(os.name=='nt','Windows only')
    def test_dpapi(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(qa,'SECRET',Path(tmp)/'demo'),patch.dict(os.environ,DEEPSEEK_API_KEY=''):
            qa.store_token(DEMO)
            self.assertEqual(qa.token(),DEMO)
            self.assertNotIn(DEMO.encode(),qa.SECRET.read_bytes())
            self.assertRaises(ValueError,qa.store_token,'bad')
            qa.SECRET.write_bytes(b'bad')
            self.assertFalse(qa.token())

    def test_missing_never_calls_network(self):
        opener=Mock()
        with patch.object(qa,'token',return_value=''),patch.object(qa,'serve') as serve:
            states=[]
            qa.launch('ask',JOB,CAP,states.append)
            self.assertEqual(states,[dict(job=JOB,stage='missing',port=0)])
            serve.assert_not_called()
        self.assertEqual(qa.ask(self.payload,'',opener=opener),dict(error='missing'))
        opener.open.assert_not_called()

    def test_api(self):
        opener=Mock()
        choice=dict(message={'content':'测试 [1]、[9] '+DEMO},finish_reason='length')
        opener.open.return_value=io.BytesIO(json.dumps(dict(choices=[choice])).encode())
        outcome=qa.ask(self.payload,DEMO,opener=opener)
        self.assertTrue(outcome['truncated'])
        self.assertIn('[1]',outcome['answer'])
        self.assertNotIn('[9]',outcome['answer'])
        self.assertNotIn(DEMO,outcome['answer'])
        req=opener.open.call_args.args[0]
        self.assertEqual(req.full_url,'https://api.deepseek.com/chat/completions')
        self.assertEqual(req.get_header('Authorization'),'Bearer '+DEMO)
        self.assertNotIn(DEMO.encode(),req.data)
        body=json.loads(req.data)
        self.assertEqual(body['model'],self.payload['model'])
        self.assertEqual(json.loads(body['messages'][1]['content'])['materials'][0]['id'],1)
        self.assertNotIn('tools',body)

    def test_sensitive_exceptions(self):
        for code,result in [(401,'auth'),(402,'balance'),(429,'rate'),(500,'service')]:
            opener=Mock()
            opener.open.side_effect=HTTPError(qa.ENDPOINT,code,DEMO,{},None)
            self.assertEqual(qa.ask(self.payload,DEMO,opener=opener),{'error':result})

    def test_strict_fields(self):
        for change in [dict(question=''),dict(model='other'),dict(url='example.com'),dict(previous='x'*3501),
                       dict(materials=self.payload['materials']*9),dict(materials=[dict(self.payload['materials'][0],note='secret')])]:
            self.assertRaises(ValueError,qa.check_payload,dict(self.payload,**change))
        self.assertFalse(qa.check_payload(dict(self.payload,materials=[]))[1]['materials'])

    def test_single_use_loopback(self):
        ports=queue.Queue()
        responder=Mock(return_value=dict(answer='本地模拟'))
        thread=threading.Thread(target=qa.serve,args=(CAP,ports.put,DEMO),kwargs=dict(responder=responder,life=5),daemon=True)
        thread.start()
        port=ports.get(timeout=3)
        def send(method='POST',origin='null',cap=CAP):
            c=HTTPConnection('127.0.0.1',port,timeout=3)
            try:
                c.request(method,'/ask',json.dumps(self.payload),{'Origin':origin,'X-Radar-Once':cap,'Content-Type':'application/json'})
                res=c.getresponse()
                return res.status,res.read()
            finally:c.close()
        self.assertEqual(send('OPTIONS')[0],204)
        self.assertEqual(send(cap='bad')[0],403)
        self.assertEqual(send(origin='https://unrelated.example')[0],403)
        self.assertEqual(json.loads(send()[1]),{'answer':'本地模拟'})
        thread.join(timeout=2)
        self.assertFalse(thread.is_alive())
        responder.assert_called_once_with(self.payload,DEMO)
