"""Public index history from Tencent Finance. Completed daily bars only."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import json

import feeds

INDICES = (
    ('sh000001', '上证指数', 'A 股'),
    ('sh000300', '沪深300', 'A 股'),
    ('hkHSI', '恒生指数', '港股'),
    ('hkHSTECH', '恒生科技', '港股'),
    ('us.INX', '标普500', '美股'),
    ('us.IXIC', '纳斯达克综合', '美股'),
)
SOURCE = '腾讯证券'
SOURCE_URL = 'https://stock.qq.com/'
API = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={},day,,,30,qfq'
NOTE = '历史收盘点位，非实时行情。涨跌幅相对上一交易日，日期按各市场当地交易日显示。'
# Wait conservatively beyond the close and the delayed quote window. US day D
# is eligible only on D+1 after 06:00 Beijing, including outside daylight time.
LAG_HOURS = {'A 股': 16, '港股': 18, '美股': 30}

def _last_day(market, now):
    return (now.astimezone(feeds.TZ) - timedelta(hours=LAG_HOURS[market])).date()

def _parse(raw, spec, now):
    symbol, name, market = spec
    reply = json.loads(raw)
    if reply.get('code') != 0:
        raise ValueError('指数数据暂不可用')
    index = reply['data'][symbol]
    cutoff = _last_day(market, now)
    prices = {}
    for bar in index['day']:
        # Tencent day: date, open, close, high, low, volume.
        day = date.fromisoformat(bar[0])
        if day > cutoff:
            continue
        if day in prices or day.weekday() >= 5:
            raise ValueError('交易日期重复或无效')
        closing, high, low = (Decimal(str(v)) for v in bar[2:5])
        if not all(v.is_finite() for v in (closing, high, low)) or not 0 < low <= closing <= high:
            raise ValueError('收盘数据无效')
        prices[day] = closing
    days = sorted(prices)[-20:]
    if len(days) < 2:
        raise ValueError('没有足够的历史收盘记录')
    # On a completed session, check against the quote shipped alongside the
    # daily bars. This guards against schema changes or out-of-sync prices.
    quote = index.get('qt', {}).get(symbol, [])
    if len(quote) > 30:
        quote_day = ''.join(c for c in str(quote[30]) if c.isdigit())[:8]
        if quote_day == days[-1].strftime('%Y%m%d'):
            if abs(Decimal(str(quote[3])) - prices[days[-1]]) > Decimal('.01'):
                raise ValueError('日线与收盘报价不一致')
    latest, previous = prices[days[-1]], prices[days[-2]]
    percent = ((latest / previous - 1) * 100).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
    # A long closure can trigger a conservative freshness warning; never pad data.
    stale = (cutoff - days[-1]).days > 7
    return dict(name=name, market=market, symbol=symbol, close=float(latest),
                percent=float(percent), date=days[-1].isoformat(),
                dates=[d.isoformat() for d in days], history=[float(prices[d]) for d in days],
                url='https://gu.qq.com/' + symbol, dataUrl=API.format(symbol), stale=stale,
                asOf=feeds.fmt(now), cached=False)

def _download(spec, now):
    addr = API.format(spec[0])
    feeds.pace(addr)
    raw, _ = feeds.fetch({'url': addr}, {})
    return _parse(raw, spec, now)

def collect(previous: dict | None, now: datetime) -> dict:
    """Fetch independent series. Never replace a newer cached close with older data."""
    if now.tzinfo is None:
        raise ValueError('需传入带时区的采集时间')
    cached = {r['symbol']: r for r in (previous or {}).get('rows', []) if isinstance(r, dict) and 'symbol' in r}
    rows, missing, failed = [], [], []
    with ThreadPoolExecutor(max_workers=3) as pool:
        requests = [(spec, pool.submit(_download, spec, now)) for spec in INDICES]
        for (symbol, name, market), future in requests:
            old = cached.get(symbol)
            try:
                current = future.result()
                if old and old.get('date', '') > current['date']:
                    raise ValueError('新响应早于上次取得的收盘记录')
            except Exception:
                # HTTP, decoding or data validation failure affects only one index.
                failed.append(name)
                if not old or not old.get('history') or old.get('date', '') > _last_day(market, now).isoformat():
                    missing.append(name)
                    continue
                current = dict(old, stale=True, cached=True)
            rows.append(current)
    stamp = feeds.fmt(now)
    if len(failed) == len(INDICES):
        stamp = (previous or {}).get('asOf') or stamp
    return dict(source=SOURCE, url=SOURCE_URL, asOf=stamp, attempted=feeds.fmt(now),
                stale=bool(missing or any(r['stale'] for r in rows)), rows=rows,
                missing=missing, failed=failed, note=NOTE)
