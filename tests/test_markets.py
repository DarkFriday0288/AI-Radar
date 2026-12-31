"""Offline tests for the index collector. Quotes are from the Tencent 2026-12-26 snapshot."""
from datetime import datetime, timedelta
import json
import unittest
from unittest.mock import patch

import feeds
import markets

NOW = datetime(2026, 12, 26, 11, 52, 55, tzinfo=feeds.TZ)
SH = markets.INDICES[0]
BARS = [
    ['2026-12-24', '3578.350', '3583.720', '3586.270', '3568.090', '380765575.000'],
    ['2026-12-25', '3577.830', '3557.740', '3600.390', '3555.590', '386261986.000']
]

def sample(bars, quote=None):
    item = dict(day=bars)
    if quote is not None:
        item['qt'] = {SH[0]: quote}
    return json.dumps(dict(code=0, data={SH[0]: item})).encode('utf-8')

class MarketTests(unittest.TestCase):
    def test_quote_percent_and_alignment(self):
        row = markets._parse(sample(BARS[::-1]), SH, NOW)
        self.assertEqual(row['close'], 3557.74)
        self.assertEqual(row['percent'], -0.72)
        self.assertEqual(row['history'], [3583.72, 3557.74])
        self.assertEqual(row['dates'], ['2026-12-24', '2026-12-25'])
        self.assertFalse(row['stale'])
        self.assertEqual(row['history'][-1], row['close'])
        self.assertEqual(row['dates'][-1], row['date'])
        self.assertTrue(row['dataUrl'].startswith('https://'))

    def test_delayed_cutoffs(self):
        # Conservative eligibility, including weekends, early closures and US DST.
        for market, hour in [('A 股', 16), ('港股', 18), ('美股', 30)]:
            midnight = NOW.replace(hour=0, minute=0, second=0)
            at = midnight + timedelta(hours=hour)
            self.assertEqual(markets._last_day(market, at), midnight.date())
            self.assertEqual(markets._last_day(market, at-timedelta(seconds=1)), midnight.date()-timedelta(days=1))
        with self.assertRaises(ValueError):
            markets._parse(sample(BARS), SH, NOW-timedelta(days=1))
        self.assertTrue(markets._parse(sample(BARS), SH, NOW+timedelta(days=12))['stale'])

    def test_bad_quotes_rejected(self):
        wrong = ['']*31
        wrong[30] = '20261225161427'
        wrong[3] = BARS[0][2]
        for bad in [sample([]), sample(BARS+BARS), sample(BARS, wrong), b'{"code": 404}',
                    sample(BARS).replace(b'3557.740', b'NaN'),
                    sample(BARS).replace(b'3557.740', b'12345')]:
            with self.assertRaises(ValueError):
                markets._parse(bad, SH, NOW)

    def test_outage_isolated_and_regression(self):
        ok = markets._parse(sample(BARS), SH, NOW)
        with patch.object(markets, 'INDICES', markets.INDICES[:2]), patch('markets._download') as download:
            def mixed(spec, now):
                if spec == SH: return ok
                raise TimeoutError()
            download.side_effect = mixed
            result = markets.collect(None, NOW)
            self.assertEqual(result['missing'], ['沪深300'])
            self.assertTrue(result['stale'])
            self.assertEqual(result['rows'], [ok])
            download.side_effect = TimeoutError()
            stale = markets.collect(result, NOW+timedelta(hours=3))
            self.assertEqual(stale['asOf'], result['asOf'])
            self.assertTrue(stale['rows'][0]['cached'])
            self.assertTrue(stale['rows'][0]['stale'])
            self.assertFalse(ok['stale'])
            self.assertEqual(stale['rows'][0]['history'], ok['history'])
            download.side_effect = None
            download.return_value = dict(ok, date='2026-12-24')
            with patch.object(markets, 'INDICES', [SH]):
                unchanged = markets.collect(result, NOW)
                self.assertEqual(unchanged['rows'][0]['date'], '2026-12-25')
                self.assertTrue(unchanged['stale'])

    def test_full_outage_no_spurious_zero(self):
        with patch('markets._download', side_effect=TimeoutError()):
            blank = markets.collect(None, NOW)
        self.assertTrue(blank['stale'])
        self.assertEqual(blank['rows'], [])
        self.assertEqual(len(blank['missing']), len(markets.INDICES))

if __name__ == '__main__':
    unittest.main()
