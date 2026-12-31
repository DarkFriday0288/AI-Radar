"""Offline checks, including an outage, caching and hostile feed content."""
import json
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timedelta
import feeds, radar, scoring, semantic, weekly

NOW=datetime(2026,12,25,10,30,tzinfo=feeds.TZ)
SRC=dict(name='sample',kind='新闻',url='https://example.org/feed',mode='feed',group='中文资讯')
ITEM=dict(url='https://arxiv.org/abs/2612.40097',title='State in Plain Words: LLM Agents',desc='正文',kind='论文',time=feeds.fmt(NOW),label='公告')
def wrapped(item):
    return ('<rss><channel><item>'+item+'</item></channel></rss>').encode()

class FeedTests(unittest.TestCase):
    def test_manual_refresh_runs_once(self):
        with patch.object(radar,'run_once') as run,patch.object(radar.webbrowser,'open') as browser:
            radar.main([])
            run.assert_called_once()
            self.assertFalse(run.call_args.args[0].build)
            browser.assert_not_called()
            run.reset_mock()
            with patch('sys.stderr'):
                for obsolete in (['--watch','180'],['--scheduled']):
                    with self.assertRaises(SystemExit) as err:radar.main(obsolete)
                    self.assertEqual(err.exception.code,2)
            run.assert_not_called()

    def test_sources(self):
        sources=feeds.load_sources(NOW)
        self.assertGreater(len(sources),100)
        self.assertTrue(all(s['url'].startswith('https://') for s in sources))

    def test_mixed_dates(self):
        self.assertEqual(feeds.stamp('2026-12-25 10:30:00  +0800'),NOW)
        self.assertEqual(feeds.stamp('Fri, 25 Dec 2026 02:30:00 GMT'),NOW)
        self.assertEqual(feeds.stamp('2026-12-25T02:30:00.000Z'),NOW)
        self.assertEqual(feeds.stamp('2026-12-25  10:30:00'),NOW)
        self.assertIsNone(feeds.stamp('unknown'))

    def test_rss(self):
        raw=wrapped('<title>新闻 · AI</title><link>https://example.org/story?utm_source=bad&amp;p=2</link><pubDate>2026-12-25 10:30:00  +0800</pubDate><description><![CDATA[<p>测试</p>]]></description>')
        items,metrics=feeds.parse(raw,SRC,NOW)
        self.assertEqual(items[0]['desc'],'测试')
        self.assertEqual(items[0]['url'],'https://example.org/story?p=2')
        self.assertEqual(metrics['seen'],1)
        with self.assertRaises(ValueError):feeds.parse(raw,SRC,NOW-timedelta(hours=1))
        self.assertFalse(feeds.parse(raw,SRC,NOW+timedelta(days=31))[0])

    def test_atom(self):
        raw=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Agent version</title><link rel="self" href="/xml"/><link rel="alternate" href="/v2"/><updated>2026-12-25T02:30:00Z</updated></entry></feed>'
        items,_=feeds.parse(raw,SRC,NOW)
        self.assertEqual(items[0]['url'],'https://example.org/v2')

    def test_cn(self):
        raw=wrapped('<title>AI 生成式图像</title><link>/news/123</link><pubDate>Fri, 25 Dec 2026 10:30:00 GMT</pubDate>')
        items,_=feeds.parse(raw,dict(SRC,name='InfoQ 中文'),NOW)
        self.assertEqual(items[0]['time'],feeds.fmt(NOW))
        raw='<a href="/news/33000"><span>刚刚</span><h3>测试 AI 新闻</h3></a>{"Id":33000,"title":"x","addtime":"2026-12-25 08:33:00"}'.encode()
        items,_=feeds.parse(raw,dict(SRC,mode='aibase'),NOW)
        self.assertIn('08:33:00',items[0]['time'])

    def test_bad_input(self):
        with self.assertRaises(ValueError):feeds.parse(b'<html>blocked</html>',SRC,NOW)
        with self.assertRaises(ValueError):feeds.parse(b'<!ENTITY bad "stuff"><rss/>',SRC,NOW)
        for addr in ['javascript:alert(1)','data:text/html,hi','file:///secrets','https://user:pass@site.org','http://a b']:
            self.assertFalse(feeds.safe_url(addr))

    def test_github_and_hub(self):
        item={'full_name':'abc/repo','html_url':'https://github.com/abc/repo','created_at':feeds.fmt(NOW),'stargazers_count':452}
        rows,_=feeds.parse(json.dumps({'items':[item]}).encode(),dict(SRC,mode='github'),NOW)
        self.assertIn('452',rows[0]['desc'])
        paper={'paper':{'id':'2612.40097'},'title':'Paper Title','publishedAt':feeds.fmt(NOW)}
        rows,_=feeds.parse(json.dumps([paper]).encode(),dict(SRC,mode='papers'),NOW)
        self.assertTrue(rows[0]['url'].endswith('/2612.40097'))

    def test_weekly_rank_growth_and_malformed_html(self):
        def card(name,extra,language=''):
            return (f'<article class="Box-row"><h2><a href="/demo/{name}">demo / {name}</a></h2>'
                    '<p>AI tool &amp; assistant, 5,000 stars this week</p>'+language+
                    f'<a href="/demo/{name}/stargazers"><svg></svg>32,123</a><span>{extra} stars this week</span></article>')
        html=(card('one','9','<span itemprop="programmingLanguage">C++</span>')+card('two','1,260')).encode()
        rows,_=feeds.parse(html,dict(SRC,mode='trending'),NOW)
        self.assertEqual([r['trend']['rank'] for r in rows],[1,2])
        self.assertEqual([r['trend']['added'] for r in rows],[9,1260])
        self.assertEqual(rows[0]['trend']['total'],32123)
        self.assertEqual(rows[0]['trend']['language'],'C++')
        self.assertEqual(rows[1]['trend']['language'],'')
        for broken in [html.replace(b'this week',b'today'),html+html,b'<html>Login</html>',
                       html.replace(b'href="/demo/one"',b'href="https://example.org/a"')]:
            with self.assertRaises(ValueError):weekly.parse_board(broken,NOW)

    def test_total_rank_keeps_old_projects_and_rejects_incomplete_pages(self):
        raw=[dict(full_name='demo/repo-'+str(i),description='新项目',private=False,fork=False,
                  stargazers_count=200000-i,pushed_at=feeds.fmt(NOW-timedelta(days=366))) for i in range(100)]
        def page(entries,incomplete=False):
            return json.dumps(dict(items=entries,incomplete_results=incomplete)).encode()
        rows=weekly.parse_total(page(raw),NOW)
        self.assertEqual(len(rows),100)
        self.assertEqual(rows[-1]['starboard']['rank'],100)
        self.assertNotIn('added',rows[0]['starboard'])
        src={'sample':dict(SRC,mode='starboard',rows=rows,status='ok',success=feeds.fmt(NOW))}
        archive,_=radar.archive_rows({},src,NOW)
        self.assertEqual(len(archive),100)
        src['sample']['status']='error'
        self.assertEqual(radar.archive_rows(archive,src,NOW)[0],archive)
        self.assertLess(rows[0]['time'],feeds.fmt(NOW-timedelta(days=30)))
        for broken in [page(raw,True),page(raw[:-1]),page(raw[::-1]),page([raw[0]]*100),page([dict(raw[0],fork=True)]+raw[1:])]:
            with self.assertRaises(ValueError):weekly.parse_total(broken,NOW)

    def test_weekly_archive_rollover_failure_and_official_rank(self):
        def snapshot(now,history,increment=5):
            row=dict(ITEM,kind='项目',url='https://github.com/demo/repo',title='demo/repo',
                     desc='Open source LLM coding agent',time=feeds.fmt(now),trend=dict(rank=1,total=1200,added=increment,language='Python'))
            src={'sample':dict(SRC,mode='trending',success=feeds.fmt(now),rows=[row],status='ok')}
            items=radar.dedup(radar.archive_rows({},src,now)[0],src)
            with patch('semantic.analyze',side_effect=ImportError()):scoring.rate(items,src,now)
            return weekly.build(src,items,now,history)
        start=snapshot(NOW,[])['weeks']
        same=snapshot(NOW+timedelta(hours=3),start,9)['weeks']
        self.assertEqual(len(same),1)
        self.assertEqual(same[0]['rows'][0]['added'],9)
        later=snapshot(NOW+timedelta(days=7),same,12)['weeks']
        self.assertEqual(len(later),2)
        self.assertEqual(later[0]['rows'][0]['added'],12)
        self.assertEqual(later[1]['rows'][0]['added'],9)
        self.assertEqual(len(later[0]['picks']),1)
        failure=weekly.build({'sample':dict(SRC,mode='trending',status='error')},[],NOW+timedelta(days=8),later)
        self.assertTrue(failure['stale'])
        self.assertEqual(failure['weeks'],later)

    def test_weekly_and_total_dedup_share_rating(self):
        src={};row=dict(ITEM,title='demo/agent',kind='项目',url='https://github.com/demo/agent')
        for mode,extra in [('trending',dict(trend=dict(rank=2,total=15500,added=750,language='Go'))),
                           ('starboard',dict(starboard=dict(rank=71,total=15501,language='Go')))]:
            src[mode]=dict(SRC,name=mode,mode=mode,status='ok',success=feeds.fmt(NOW),rows=[dict(row,**extra)])
        items=radar.dedup(radar.archive_rows({},src,NOW)[0],src)
        with patch('semantic.analyze',side_effect=ImportError()):scoring.rate(items,src,NOW)
        board=weekly.build(src,items,NOW,[])
        a=board['weeks'][0]['rows'][0];b=board['overall']['rows'][0]
        self.assertEqual(len(items),1)
        self.assertEqual((a['uid'],a['score']),(b['uid'],b['score']))
        self.assertEqual((a['rank'],b['rank']),(2,71))
        self.assertEqual((a['total'],b['total']),(15500,15501))

    def test_dedup(self):
        source={'direct':dict(SRC,mode='arxiv'),'index':dict(SRC,mode='papers')}
        a=dict(ITEM,source='direct');b=dict(ITEM,url='https://huggingface.co/papers/2612.40097',source='index')
        item=radar.dedup({'a':a,'b':b},source)
        self.assertEqual(len(item),1)
        self.assertEqual(len(item[0]['refs']),2)
        self.assertEqual(item[0]['source'],'direct')

    def test_fail_or_unchanged(self):
        old=dict(SRC,rows=[ITEM],status='ok',success=feeds.fmt(NOW))
        with patch('feeds.pace'),patch('feeds.fetch',side_effect=ValueError('暂时离线')):
            result=feeds.process(SRC,old,NOW)
            self.assertEqual(result['rows'],[ITEM])
            self.assertEqual(result['status'],'error')
        with patch('feeds.pace'),patch('feeds.fetch',return_value=(None,{})):
            result=feeds.process(SRC,old,NOW)
            self.assertEqual(result['status'],'cached')
            self.assertEqual(result['rows'],[ITEM])

    def test_archive(self):
        src={'sample':dict(SRC,rows=[ITEM],status='ok')}
        archive,_=radar.archive_rows({},src,NOW)
        self.assertEqual(len(archive),1)
        self.assertEqual(radar.archive_rows(archive,src,NOW)[1],0)
        src['sample'].update(status='error',rows=[])
        self.assertEqual(radar.archive_rows(archive,src,NOW)[0],archive)
        self.assertFalse(radar.archive_rows(archive,src,NOW+timedelta(days=31))[0])

    def test_transient_failure_retries_once(self):
        blob=wrapped('<title>AI 测试</title><link>/a</link><pubDate>2026-12-25 10:30:00 +0800</pubDate>')
        with patch('feeds.pace'),patch('feeds.time.sleep'),patch('feeds.fetch',side_effect=[ConnectionError(),(blob,{})]) as fetch:
            result=feeds.process(SRC,{},NOW)
        self.assertEqual(fetch.call_count,2)
        self.assertEqual(result['status'],'ok')
        self.assertEqual(len(result['rows']),1)

    def assert_rating(self,r):
        info=r['rating']
        self.assertEqual(r['score'],sum(info['points']))
        self.assertEqual(len(info['reasons']),5)
        self.assertTrue(all(info['reasons']))
        self.assertEqual(len(info['points']),5)
        for point,(_,maximum) in zip(info['points'],scoring.DIMENSIONS):
            self.assertIsInstance(point,int)
            self.assertTrue(0<=point<=maximum)
        self.assertTrue(0<=r['score']<=100)

    def test_relevance_recency_and_novelty(self):
        r=dict(ITEM,desc='A practical benchmark for evaluating open source LLM agents on 32 tasks.',
               tags=['智能体'],refs=[['sample',ITEM['url']]])
        def rank(rel=.76,overlap=.32,days=0):
            return scoring.evaluate(r,SRC,NOW+timedelta(days=days),('智能体',rel,overlap,'相邻记录'))
        top,info=rank()
        self.assert_rating(dict(r,score=top,rating=info))
        self.assertEqual(info['method'],'MiniLM')
        self.assertLess(rank(rel=.10)[0],top)
        self.assertLess(rank(overlap=.99)[0],top)
        self.assertLess(rank(days=9)[0],top)
        self.assertTrue('相邻记录' in rank(overlap=.90)[1]['reasons'][3])
        self.assertLess(scoring.primary_evidence(r,dict(SRC,mode='github'))[0],
                        scoring.primary_evidence(r,dict(SRC,mode='release'))[0])

    def test_fallback_rates_raw_and_merged_records(self):
        src={'sample':dict(SRC,rows=[ITEM],status='ok'),
             'index':dict(SRC,name='index',mode='papers',status='ok',rows=[
                 dict(ITEM,url='https://huggingface.co/papers/2612.40097'),
                 dict(ITEM,url='https://example.org/2',title='AI 代码开源',desc='')])}
        archive,_=radar.archive_rows({},src,NOW)
        with patch('semantic.analyze',side_effect=ImportError('模型不可用')):
            payload=radar.build_payload(src,archive,NOW)
        self.assertEqual(payload['scoring']['method'],'规则')
        self.assertEqual(payload['scoring']['total'],2)
        self.assertEqual(payload['scoring']['ai'],0)
        self.assertEqual(payload['scoring']['raw'],3)
        for r in payload['items']:self.assert_rating(r)
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            with patch('radar.DATA',root/'data'),patch('radar.DASH',root/'desk.html'),patch('radar.render',return_value='测试'),patch('radar.ROOT',root),patch('builtins.print'):
                radar.publish(payload)
            mapping=radar.load(root/'data'/'ratings.json',[])
            self.assertEqual({x['source']+'|'+x['url'] for x in mapping},set(archive))
            self.assertEqual(len({(i['uid'],i['score']) for i in mapping}),2)

    def test_local_model_and_incremental_cache(self):
        if not (semantic.ENGINE/'model_quint8_avx2.onnx').exists():self.skipTest('未安装可选模型')
        def row(uid,days,title):
            return dict(ITEM,uid=uid,time=feeds.fmt(NOW-timedelta(days=days)),title=title)
        articles=[row('a',9,'智能体能否连续完成工具调用？'),row('b',1,'智能体能否连续完成工具调用？'),row('c',0,'智能体能否连续完成工具调用？')]
        with tempfile.TemporaryDirectory() as temp:
            db=Path(temp)/'vectors.sqlite3'
            first,stats=semantic.analyze(articles,db)
            self.assertGreater(stats['encoded'],0)
            self.assertEqual(first['b'][3],'')
            self.assertGreater(first['c'][2],.99)
            self.assertTrue(first['c'][3])
            with patch('semantic.encode',side_effect=AssertionError('缓存命中时不应推理')):
                second,stats=semantic.analyze(articles,db)
            self.assertEqual(second,first)
            self.assertEqual(stats['encoded'],0)

    def test_no_external_execution(self):
        attack='</script><script>alert(123)</script>'
        fragment=radar.render(dict(inline=True,test=attack))
        self.assertNotIn(attack,fragment)
        self.assertEqual(fragment.count('<script>'),1)
        self.assertEqual(fragment.count('</script>'),1)

    def test_preview_returns_physical_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            physical=Path(tmp).resolve()
            requested=physical/'alias'/'ai-radar.html'
            actual=physical/'current-thread'/'ai-radar.html'
            resolve=Path.resolve
            def redirect(path,*args,**kwargs):
                if path==requested.parent:return actual.parent
                return resolve(path,*args,**kwargs)
            with patch.object(Path,'resolve',redirect):
                ref=radar.write_preview(requested,'预览检查')
            self.assertEqual(ref,{'path':actual.as_posix(),'mode':'wide'})
            self.assertEqual(Path(ref['path']).read_text(encoding='utf8'),'预览检查')
            self.assertFalse(requested.exists())

    def test_snapshot(self):
        if not radar.STATE.exists():self.skipTest('本地没有快照')
        state=radar.load(radar.STATE,{})
        p=radar.build_payload(state['sources'],state['archive'],feeds.stamp(state['asOf']))
        self.assertEqual(p['schedule'],{'mode':'manual','active':False})
        self.assertEqual(p['summary']['week'],sum(p['summary']['types'].values()))
        self.assertEqual(p['summary']['scored'],len({i['uid'] for i in p['items']}))
        cutoff=feeds.fmt(feeds.stamp(state['asOf'])-timedelta(days=30))
        self.assertEqual(p['summary']['month'],sum(i['time']>=cutoff for i in p['items']))
        self.assertTrue(all(i['time']>=cutoff or 'starboard' in i for i in p['items']))
        self.assertEqual(p['scoring']['raw'],len(state['archive']))
        self.assertEqual({name+'|'+url for r in p['items'] for name,url in r['refs']},set(state['archive']))
        for r in p['items']:self.assert_rating(r)
        if (semantic.ENGINE/'model_quint8_avx2.onnx').exists():
            self.assertEqual(p['summary']['ai'],p['summary']['scored'])
        for snap in [*p['github']['weeks'][:1],p['github']['overall']]:
            ranks=[x['rank'] for x in snap['rows']]
            self.assertEqual(ranks,list(range(1,len(ranks)+1)))
            self.assertTrue(set(snap['picks'])<={r['uid'] for r in snap['rows']})
            for r in snap['rows']:self.assert_rating(r)
        self.assertTrue(all(i['time']<=p['asOf'] for i in p['items']))
        self.assertLess(len(radar.render(radar.inline_data(p)).encode()),1_000_000)
        self.assertTrue(all(feeds.safe_url(i['url']) for i in p['items']))

if __name__=='__main__':unittest.main()
