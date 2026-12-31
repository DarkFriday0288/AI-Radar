"""Read-only, deterministic picks from a completed local collection."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import timedelta
import json
from pathlib import Path
import re
import unicodedata

import pulse


PROFILES = json.loads((Path(__file__).resolve().parents[1] / 'config' / 'digest_profiles.json').read_text('utf8'))
SIGNALS = {key: [re.compile(pattern, re.I) for pattern in profile['signals']]
           for key, profile in PROFILES.items()}
NOTICE = re.compile(r'征稿|青年编委|文献清单|编委招募|call for papers', re.I)

# Require a specific action and object for translated titles. Merely sharing a
# company, product, or a generic word such as "launch" is insufficient.
ACTIONS = {
    'preview': r'预览|preview(?:s|ed|ing)?',
    'reorganize': r'重组|改组|reorgani[zs]|reshuffl|restructur',
    'discontinue': r'下线|取消|停止支持|关闭|终止|shuts? down|discontinu|retir(?:e|ing)|cancel',
    'price_cut': r'降价|下调价格|price cuts?|cuts? (?:its )?prices?|slashes? prices?',
    'price_hike': r'涨价|提价|上调价格|price hikes?|raises? (?:its )?prices?',
    'fix': r'修复|修补|patches|fix(?:es|ed)',
    'leak': r'泄露|泄漏|leaks?|breach',
    'donate': r'捐赠|捐出|donat',
    'recall': r'召回|recalls?',
    'deny': r'否认|辟谣|澄清|denies|refutes',
}
OBJECTS = {
    'iOS': r'iphone|ipad|(?<![a-z])ios(?![a-z])|苹果手机|手机端',
    'android': r'android|安卓',
    'windows': r'windows|win11',
    'mac': r'macos|macbook|mac 版',
    'testing': r'芯片测试|测试部门|chip testing|testing division',
    'stock': r'股票|股份|shares|stocks',
    'subscription': r'订阅|subscription',
    'tokens': r'每百万|tokens?',
    'password': r'密码|password',
}
PAIRINGS = {
    'preview': {'iOS', 'android', 'windows', 'mac'},
    'reorganize': {'testing'}, 'donate': {'stock'},
    'price_cut': {'tokens', 'subscription'}, 'price_hike': {'tokens', 'subscription'},
    'leak': {'password'},
}
ACTIONS = {k: re.compile(v, re.I) for k, v in ACTIONS.items()}
OBJECTS = {k: re.compile(v, re.I) for k, v in OBJECTS.items()}
GENERIC = {'智能体', '大模型', 'MCP', 'RAG', '机器人', '芯片', 'GPU', '半导体', '数据中心',
           'iPhone', 'iOS', '安卓', 'Windows', 'macOS', '算力', '多模态', '自动驾驶'}
# Avoid merging competing products just because they belong to one company.
PRODUCTS = {'Codex', 'ChatGPT', 'Gemini', 'Claude', 'Claude Code', 'GitHub Copilot',
            'Cursor', 'Sora', 'Grok', 'OpenCode', '通义千问', '豆包', 'Kimi'}
LAUNCH = re.compile(r'正式推出|发布|上线|推出|releases?|launch(?:es)?|unveils?', re.I)
VERSION = re.compile(r'(?<![a-z])(?:gpt|gemini|claude|deepseek|qwen|llama|grok)'
                     r'(?:[ -](?:opus|sonnet|haiku))?[\s-]*v?\d+(?:\.\d+)*'
                     r'(?:[ -](?:pro|flash|mini|nano|max|lite))?', re.I)


@dataclass
class Signature:
    normalized: str
    grams: set
    names: set
    actions: set
    objects: set
    numbers: set
    releases: set


def _signature(title):
    raw = unicodedata.normalize('NFKC', title)[:360]
    names = pulse._tokens(raw) - GENERIC
    value = ''.join(char for char in raw.casefold() if char.isalnum())
    releases = {re.sub(r'[\s-]', '', match.lower()) for match in VERSION.findall(raw)} if LAUNCH.search(raw) else set()
    return Signature(value, {value[i:i + 4] for i in range(len(value) - 3)}, names,
                     {key for key, pattern in ACTIONS.items() if pattern.search(raw)},
                     {key for key, pattern in OBJECTS.items() if pattern.search(raw)},
                     set(re.findall(r'\d+(?:\.\d+)*', raw)), releases)


def _same(a, b, near=False):
    if len(a.normalized) < 8 or len(b.normalized) < 8:
        return False
    if a.actions != b.actions or (a.numbers and b.numbers and a.numbers != b.numbers):
        return False
    if a.normalized == b.normalized:
        return True
    if a.releases and b.releases and a.releases != b.releases:
        return False
    common = a.names & b.names
    if (a.names | b.names) & PRODUCTS and not common & PRODUCTS:
        return False
    if a.objects and b.objects and a.objects.isdisjoint(b.objects):
        return False
    if near and common and (a.actions or a.objects & b.objects or len(common)>=2):
        return True
    if a.releases and a.releases == b.releases and not a.actions and a.objects == b.objects:
        return True
    if common and len(a.actions) == 1:
        # "preview" is also widely used as a release stage. Require a product
        # as well as a target platform to interpret it as a feature.
        action = next(iter(a.actions))
        if a.objects & b.objects & PAIRINGS.get(action, set()):
            return action != 'preview' or bool(common & PRODUCTS)
    overlap = len(a.grams & b.grams)
    shortest, longest = sorted((len(a.grams), len(b.grams)))
    if a.names and b.names and not common:
        return False
    return (overlap >= 8 and overlap >= .84 * shortest and
            (overlap >= .60 * longest or (bool(common) and overlap >= 12)))


def _groups(rows):
    """Match against one stable representative to avoid transitive merges."""
    groups, anchors = [], []
    index = defaultdict(set)
    for row in rows:
        if row.get('kind') in {'项目', '模型', '论文'}:
            groups.append([row])
            continue
        title = _signature(row['title'])
        keys = title.grams | {':' + name for name in title.names} | title.releases
        possible = set()
        for key in keys:
            possible.update(index.get(key, ()))
        def matches(i):
            other,group=anchors[i]
            lead=group[0]
            near=any(a.get('semanticNear') and a['semanticNear'][0]==b['uid'] and a['semanticNear'][1]>=.84
                     for a,b in ((row,lead),(lead,row)))
            return _same(title,other,near)
        match = next((i for i in sorted(possible) if matches(i)), None)
        if match is not None:
            anchors[match][1].append(row)
        else:
            for key in keys:
                index[key].add(len(anchors))
            groups.append([row])
            anchors.append((title, groups[-1]))
    return groups


def _channel(row):
    return next((s for s in row.get('sections', []) if s in PROFILES), None)


def _event(rows):
    lead = rows[0]
    channel = _channel(lead)
    content = lead['title'] + ' ' + (lead.get('desc') or '')[:450]
    signals = [match[0] for p in SIGNALS[channel] if (match := p.search(content))]
    sources = {r.get('source') for r in rows}
    sources.update(source for r in rows for source, _ in r.get('refs', []))
    sources.discard(None)
    sources.discard('')
    return {'ids': [r['uid'] for r in rows], 'channel': channel, 'sources': len(sources),
            'paper': lead.get('kind') == '论文',
            'signals': signals, 'priority': lead['score'] + 3 * len(signals)}


def _select(events, size):
    chosen, counts = [], Counter()

    def take(i):
        channel = events[i]['channel']
        if (len(chosen) < size and i not in chosen and
                counts[channel] < PROFILES[channel]['limit']):
            chosen.append(i)
            counts[channel] += 1

    # Reserve a slot for a widely reported story, then cover every non-empty
    # section before filling open slots. Each story counts against one quota.
    shared = [i for i, e in enumerate(events) if e['sources'] >= 2]
    if shared:
        take(max(shared, key=lambda i: events[i]['sources']))
    for i, event in enumerate(events):
        if not counts[event['channel']]:
            take(i)
    if size == 20 and not any(events[i]['paper'] for i in chosen):
        paper = next((i for i, e in enumerate(events) if e['paper']), None)
        if paper is not None:
            take(paper)
    for i in range(len(events)):
        take(i)
    return sorted(chosen)


def build(items, now):
    """IDs reference the existing feed. No edits, extra fetches or model calls."""
    cutoff = now - timedelta(days=1)
    recent = [(row, dt) for row in items
              if _channel(row) and not row.get('starboard') and not NOTICE.search(row['title'])
              and (dt := pulse._time(row.get('time'))) and cutoff < dt <= now]
    recent.sort(key=lambda pair: (-pair[0]['score'], -pair[1].timestamp(), pair[0]['uid']))
    events = [_event(group) for group in _groups([row for row, _ in recent])]
    events.sort(key=lambda e: -e['priority'])
    picks = {str(n): _select(events, n) for n in (8, 20)}
    picks['related'] = [i for i, event in enumerate(events) if len(event['ids']) > 1]
    selected = sorted(set().union(*picks.values()))
    positions = {i: pos for pos, i in enumerate(selected)}
    return {
        'profiles': {name: {'limit': p['limit'], 'focus': p['focus']} for name, p in PROFILES.items()},
        'articles': len(recent), 'events': len(events), 'merged': sum(len(e['ids']) > 1 for e in events),
        'stories': [events[i] for i in selected],
        'picks': {size: [positions[i] for i in which] for size, which in picks.items()},
    }
