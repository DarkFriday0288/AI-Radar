"""Offline checks for independent daily, weekly, monthly and cumulative rankings."""
import unittest
from datetime import datetime,timedelta
from unittest.mock import patch
import feeds,radar,scoring,weekly

NOW=datetime(2026,12,25,10,30,tzinfo=feeds.TZ)


def card(repo,stars,suffix):
    return (f'<article><h2><a href="/sample/{repo}">sample / {repo}</a></h2>'
            '<p>AI coding agent, 500 stars today, 900 stars this month</p>'
            f'<a href="/sample/{repo}/stargazers">12,345</a>'
            f'<span>{stars} stars {suffix}</span></article>').encode()


def rated(src):
    archive,_=radar.archive_rows({},src,NOW)
    items=radar.dedup(archive,src)
    with patch('semantic.analyze',side_effect=ImportError()):
        scoring.rate(items,src,NOW)
    return items


class GitHubBoardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources={s['url']:s for s in feeds.load_sources(NOW,include_custom=False) if s['mode']=='trending'}

    def source(self,url,names,count=12):
        meta=self.sources[url]
        suffix=weekly.PERIODS[weekly.period(url)][1]
        blob=b''.join(card(name,count,suffix) for name in names)
        rows,_=feeds.parse(blob,meta,NOW)
        return dict(meta,status='ok',rows=rows,success=feeds.fmt(NOW))

    def test_counter_must_match_source_even_if_description_mentions_other_periods(self):
        for url,label,suffix in [(weekly.DAILY_URL,'日榜','today'),(weekly.MONTHLY_URL,'月榜','this month'),
                                 (weekly.URL,'周榜','this week')]:
            with self.subTest(url=url):
                meta=self.sources[url]
                rows,_=feeds.parse(card('one','1,200',suffix),meta,NOW)
                self.assertEqual(rows[0]['trend']['added'],1200)
                self.assertEqual(rows[0]['trend']['period'],weekly.period(url))
                self.assertEqual(rows[0]['label'],label+'采集')
                for other in {'today','this week','this month'}-{suffix}:
                    with self.assertRaises(ValueError):feeds.parse(card('one',200,other),meta,NOW)
        self.assertEqual(weekly.parse_board(card('old',20,'this week'),NOW)[0]['label'],'周榜采集')

    def test_source_order_does_not_mix_ranks_and_shared_item_ids(self):
        sources=[self.source(weekly.MONTHLY_URL,['m','n','same','o'],3500),
                 self.source(weekly.DAILY_URL,['same','d','e','f'],6),
                 self.source(weekly.URL,['w','same','v','u'],780)]
        src={s['name']:s for s in sources}
        items=rated(src)
        self.assertEqual(len(items),10)
        shared=next(i for i in items if i['title']=='sample/same')
        self.assertEqual(shared['label'],'周榜采集')
        self.assertEqual(shared['trend']['added'],780)
        self.assertEqual(next(i for i in items if i['title']=='sample/d')['label'],'日榜采集')
        self.assertEqual(next(i for i in items if i['title']=='sample/m')['label'],'月榜采集')
        data=weekly.build(src,items,NOW,[])
        self.assertEqual(len(data['weeks']),1)
        seen=set()
        for snapshot,rank,added in [(data['daily'],1,6),(data['weeks'][0],2,780),(data['monthly'],3,3500)]:
            row=next(r for r in snapshot['rows'] if r['title']=='sample/same')
            self.assertEqual((row['rank'],row['added']),(rank,added))
            self.assertEqual(len(snapshot['picks']),3)
            seen.add((row['uid'],row['score']))
        self.assertEqual(len(seen),1)
        self.assertFalse(data['overall']['rows'])

    def test_missing_period_and_staleness_are_independent(self):
        day=self.source(weekly.DAILY_URL,['one'])
        month=self.source(weekly.MONTHLY_URL,['two'])
        src={s['name']:s for s in [day,month]}
        items=rated(src)
        day['status']='error'
        data=weekly.build(src,items,NOW,[])
        self.assertTrue(data['daily']['stale'])
        self.assertEqual(len(data['daily']['rows']),1)
        self.assertFalse(data['monthly']['stale'])
        self.assertFalse(data['weeks'])
        self.assertTrue(data['stale'])
        history=[dict(week='2026-W51',asOf=feeds.fmt(NOW-timedelta(days=7)),rows=[],picks=[])]
        partial=weekly.build(src,items,NOW,history)
        self.assertEqual(partial['weeks'],history)
        self.assertTrue(partial['stale'])
        expired=weekly.build(src,items,NOW+timedelta(days=2),[])
        self.assertTrue(expired['monthly']['stale'])

    def test_rank_delta_compares_only_last_success_and_never_nests_history(self):
        source=self.sources[weekly.DAILY_URL]
        old=self.source(weekly.DAILY_URL,['one','two'])
        with patch('feeds.pace'),patch('feeds.fetch',return_value=(card('two',80,'today')+card('three',6,'today'),{})):
            fresh=feeds.process(source,old,NOW+timedelta(hours=1))
        link='https://github.com/sample/two'
        self.assertEqual(fresh['previous']['ranks'][link],2)
        self.assertEqual(fresh['rows'][0]['trend']['rank'],1)
        with patch('feeds.pace'),patch('feeds.fetch',side_effect=ValueError('offline')):
            offline=feeds.process(source,fresh,NOW+timedelta(hours=2))
        self.assertEqual(offline['previous'],fresh['previous'])
        with patch('feeds.pace'),patch('feeds.fetch',return_value=(None,{})):
            cached=feeds.process(source,offline,NOW+timedelta(hours=3))
        self.assertEqual(cached['previous']['ranks'][link],1)
        self.assertEqual(cached['previous']['asOf'],fresh['success'])
        self.assertEqual(set(cached['previous']),{'ranks','asOf'})
        other=self.source(weekly.MONTHLY_URL,['two'])
        weekly.attach_previous(other,fresh)
        self.assertNotIn('previous',other)

    def test_total_rank_has_no_growth_period(self):
        row=dict(url='https://github.com/sample/old',starboard=dict(rank=57,total=15000))
        prior=dict(status='ok',success=feeds.fmt(NOW),rows=[row],url=weekly.TOTAL_URL)
        new=dict(prior,rows=[dict(row,starboard=dict(rank=55,total=15100))])
        weekly.attach_previous(new,prior)
        self.assertEqual(new['previous']['ranks'],{row['url']:57})


if __name__=='__main__':unittest.main()
