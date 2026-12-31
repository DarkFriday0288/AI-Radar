"""Catalog and validated local changes for the manual source manager."""
from datetime import datetime
from hashlib import sha256
import json
from urllib.parse import urlsplit

import feeds
import subscriptions as sub


FORMAT = 'ai-radar.sources.v1'
MAX_CUSTOM = 250
MAX_IMPORT = 512 * 1024


def _version(base, settings):
    # Ignore dates interpolated into rolling queries. The form can remain open overnight.
    defaults = [(s['name'], bool(s.get('disabled'))) for s in base]
    return sha256(json.dumps([defaults, settings], sort_keys=True).encode()).hexdigest()


def _directory(base, settings, warning=''):
    rows = []
    for source in feeds.configured_sources(base, *settings):
        rows.append(dict(name=source['name'], group=source['group'], mode=source['mode'],
                         channel=source.get('channel', ''), url=source['url'],
                         host=urlsplit(source['url']).hostname.removeprefix('www.'),
                         custom=bool(source.get('custom')), enabled=not source.get('disabled')))
    return dict(version=_version(base, settings), channels=list(feeds.CHANNELS), rows=rows, warning=warning)


def catalog(now):
    """Embed only public source metadata. A broken local file must never be overwritten."""
    base = feeds.builtin_sources(now)
    try:
        return _directory(base, sub.read_settings())
    except (OSError, ValueError) as exc:
        warning = str(exc) if isinstance(exc, ValueError) else '无法读取本机来源配置。'
        return _directory(base, ({}, []), warning + ' 当前仅展示内置默认值。')


def retain_disabled(current, previous, now):
    """Keep paused sources in the archive index without submitting them for collection."""
    result = current.copy()
    for entry in feeds.load_sources(now, include_disabled=True):
        name = entry['name']
        if not entry.get('disabled') or name in result or name not in previous:
            continue
        old = previous[name]
        if entry.get('custom') and old.get('url') != entry['url']:
            continue
        result[name] = dict(old, status='paused', error='')
    return result


def _fields(value, fields):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError('请求格式不正确，请重新读取配置后再试。')


def _validate_entry(entry, others):
    _fields(entry, ('name', 'channel', 'enabled', 'url'))
    if not all(isinstance(entry[key], str) and entry[key] == entry[key].strip()
               for key in ('name', 'url', 'channel')):
        raise ValueError('来源名称、地址和频道应是无首尾空格的文字。')
    sub.check_entry(entry, others)


def _preview(entry, others, now):
    _validate_entry(entry, others)
    result = sub.preview(entry, now)
    sample = sorted(result['rows'], key=lambda r: r['time'], reverse=True)[:3]
    return dict(count=len(result['rows']), latest=result['latest'],
                rows=[dict(title=r['title'], time=r['time']) for r in sample])


def _import(data, base, settings):
    """Validate and merge an export. Never fetch network locations from an import."""
    _fields(data, ('format', 'builtin', 'custom'))
    if data['format'] != FORMAT or not isinstance(data['custom'], list) or not isinstance(data['builtin'], dict):
        raise ValueError('请选择由信息源管理中心导出的 JSON 文件。')
    if len(data['custom']) > MAX_CUSTOM or len(data['builtin']) > 2000:
        raise ValueError('导入的来源过多，请拆分配置。')
    flags, entries = settings
    flags = flags.copy()
    entries = entries.copy()
    defaults = {s['name']: not s.get('disabled') for s in base}
    changes = []
    ignored = 0
    for name, enabled in data['builtin'].items():
        if not isinstance(name, str) or not 0 < len(name) <= 180 or type(enabled) is not bool:
            raise ValueError('内置来源的名称或开关无效。')
        if name not in defaults:
            ignored += 1
            continue
        if flags.get(name, defaults[name]) != enabled:
            flags[name] = enabled
            changes.append(dict(name=name, action='启用' if enabled else '暂停'))
    by_name = {item['name']: index for index, item in enumerate(entries)}
    seen = set()
    for item in data['custom']:
        _fields(item, ('name', 'channel', 'enabled', 'url'))
        name = item['name']
        if not isinstance(name, str) or name in seen:
            raise ValueError('自订来源名称无效或重复。')
        seen.add(name)
        i = by_name.get(name)
        _validate_entry(item, base + [other for j, other in enumerate(entries) if j != i])
        if i is not None and entries[i]['url'] != item['url']:
            raise ValueError('同名自订来源使用了不同地址，请先核对「' + name + '」。')
        if i is None:
            entries.append(item)
            action = '新增'
        elif item != entries[i]:
            entries[i] = item
            action = '变更'
        else:
            continue
        changes.append(dict(name=name, url=item['url'], action=action + ' · ' + item['channel'] +
                            (' · 启用' if item['enabled'] else ' · 暂停')))
    return (flags, entries), dict(changes=changes, ignored=ignored)


def _size(value):
    try:
        return len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf8'))
    except (UnicodeError, TypeError, ValueError, RecursionError) as exc:
        raise ValueError('来源配置包含无法读取的字符或数据。') from exc


def handle(payload):
    """Perform one action. The caller holds the same single-writer lock as manual updates."""
    actions = {'list': (), 'export': (), 'preview': ('entry',), 'add': ('entry',),
               'set': ('names', 'enabled'), 'delete': ('name',), 'review': ('data',), 'import': ('data',)}
    action = payload.get('action') if isinstance(payload, dict) else None
    if not isinstance(action, str) or action not in actions:
        raise ValueError('不支持此来源操作。')
    fields = ('action',) if action == 'list' else ('action', 'version', *actions[action])
    _fields(payload, fields)
    now = datetime.now(feeds.TZ)
    if action == 'list':
        return {'catalog': catalog(now)}
    base = feeds.builtin_sources(now)
    original = sub.read_settings()
    directory = _directory(base, original)
    if payload['version'] != directory['version']:
        raise ValueError('本机配置已有变化，请点击「重新读取」后重试。')
    flags, entries = original[0].copy(), original[1].copy()
    builtin = {row['name']: row['enabled'] for row in directory['rows'] if not row['custom']}
    if action == 'export':
        return dict(data=dict(format=FORMAT, builtin=builtin, custom=entries))
    if action in ('review', 'import'):
        if _size(payload['data']) > MAX_IMPORT:
            raise ValueError('配置超过 512 KB，请拆分后重试。')
        (flags, entries), report = _import(payload['data'], base, original)
        message = '已合并 ' + str(len(report['changes'])) + ' 项配置。'
    elif action in ('preview', 'add'):
        entry = payload['entry']
        preview = _preview(entry, base + entries, now)
        if action == 'preview':
            return {'preview': preview}
        entries.append(entry)
        message = '已添加「' + entry['name'] + '」。'
    elif action == 'delete':
        name = payload['name']
        if not isinstance(name, str) or not any(s['name'] == name for s in entries):
            raise ValueError('仅可删除已添加的自订来源。')
        entries = [s for s in entries if s['name'] != name]
        message = '已删除自订来源「' + name + '」。'
    else:
        names = payload['names']
        enabled = payload['enabled']
        if (not isinstance(names, list) or not names or len(names) > len(directory['rows'])
                or not all(isinstance(n, str) for n in names) or type(enabled) is not bool
                or len(names) != len(set(names)) or not set(names) <= {r['name'] for r in directory['rows']}):
            raise ValueError('请选择有效的来源和开关状态。')
        chosen = set(names)
        flags.update({key: enabled for key in chosen if key in builtin})
        entries = [dict(s, enabled=enabled) if s['name'] in chosen else s for s in entries]
        message = ('已启用 ' if enabled else '已暂停 ') + str(len(names)) + ' 个来源。'
    if len(entries) > MAX_CUSTOM and len(entries) > len(original[1]):
        raise ValueError('最多可保存 250 个自订来源。')
    updated = _directory(base, (flags, entries))
    exported = dict(format=FORMAT, builtin={r['name']: r['enabled'] for r in updated['rows'] if not r['custom']},
                    custom=entries)
    if _size(exported) > MAX_IMPORT and action in ('review', 'import', 'add'):
        raise ValueError('合并后的配置超过 512 KB，请减少订阅。')
    if action == 'review':
        return {'review': report}
    sub.save_settings(flags, entries, original)
    return dict(catalog=updated, message=message)
