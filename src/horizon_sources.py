"""Additional public sources for AI-Radar's manual collection pipeline."""
from datetime import datetime
from urllib.parse import quote
import json
import re

from feeds import CHANNELS, clean
from subscriptions import valid_url


def catalog(path, now, *, include_disabled=False):
    """Read local source metadata only. All network I/O stays in feeds.collect."""
    groups = json.loads(path.read_text(encoding='utf-8-sig'))
    result = []
    for group, entries in groups.items():
        for name, kind, mode, url, *settings in entries:
            options = dict(settings[0]) if settings else {}
            if not options.pop('enabled', True):
                if not include_disabled:
                    continue
                options['disabled'] = True
            url = url.format(today=now.date().isoformat())
            if not valid_url(url):
                raise ValueError('无效公开来源地址 ' + name)
            if group in CHANNELS:
                options['channel'] = group
            result.append(dict(name=name, kind=kind, group=group, mode=mode, url=url, **options))
    return result


def _activity(events, user):
    for event in events:
        if event.get('public') is not True or (event.get('actor') or {}).get('login') != user:
            continue
        repo = (event.get('repo') or {}).get('name', '')
        if not re.fullmatch(r'[\w-]+/[\w.-]+', repo) or repo.split('/')[1] in ('.', '..'):
            continue
        link = 'https://github.com/' + repo
        payload = event.get('payload') or {}
        kind = event.get('type')
        detail = ''
        if kind == 'PushEvent':
            commit = payload.get('head', '')
            if not re.fullmatch(r'[a-f0-9]{40}', commit):
                continue
            link += '/commit/' + commit
            action = '推送 ' + repo + ' · ' + commit[:8]
            detail = '分支 ' + payload.get('ref', '').removeprefix('refs/heads/')
        elif kind in ('IssuesEvent', 'PullRequestEvent', 'IssueCommentEvent'):
            item = payload.get('issue') or payload.get('pull_request') or {}
            number = item.get('number') or payload.get('number')
            if not isinstance(number, int):
                continue
            link += '/issues/' + str(number)
            action = repo + ' #' + str(number) + ' · ' + str(item.get('title') or payload.get('action') or '讨论')
            detail = (payload.get('comment') or {}).get('body')
        elif kind == 'ReleaseEvent':
            release = payload.get('release') or {}
            tag = release.get('tag_name')
            if not tag or release.get('draft'):
                continue
            link += '/releases/tag/' + quote(tag, safe='')
            action = '发布 ' + repo + ' · ' + tag
            detail = release.get('body')
        elif kind == 'WatchEvent':
            action = '收藏 ' + repo
        elif kind == 'ForkEvent':
            action = '派生 ' + repo
        elif kind == 'PublicEvent' or (kind == 'CreateEvent' and payload.get('ref_type') == 'repository'):
            action = '公开仓库 ' + repo
            detail = payload.get('description')
        else:
            continue
        yield '@' + user + ' · ' + action, link, event.get('created_at'), detail, '公开动态'


def _headline(text):
    """Use a readable opening line for public posts without titles."""
    parts = re.split(r'<br\s*/?>|</p>|\r?\n', text, flags=re.I)
    body = clean(text)
    first = clean(parts[0])
    if len(first) < 8:
        first = body
    headline = first if len(first) <= 104 else first[:103].rstrip() + '…'
    return headline, body.removeprefix(headline.rstrip('…')).strip()


def _telegram(text, user):
    blocks = re.split(r'\bdata-post="([^"]+)"', text)
    if len(blocks) < 3:
        raise ValueError('频道未返回公开消息')
    for path, block in zip(blocks[1::2], blocks[2::2]):
        if not re.fullmatch(re.escape(user) + r'/\d+', path):
            continue
        # Reply previews use js-message_reply_text and may quote a different author.
        message = re.search(r'<div\b[^>]*class="[^"]*\bjs-message_text\b[^"]*"[^>]*>(.*?)</div>', block, re.S)
        date = re.search(r'<time\b[^>]*\bdatetime="([^"]+)"', block)
        if not message or not date:
            continue
        title, detail = _headline(message[1])
        yield title, 'https://t.me/' + path, date[1], detail, '频道发布'


def _bluesky(data, user):
    posts = (item['post'] for item in data['feed'] if not item.get('reason') and not item.get('reply')) if user else data['posts']
    for post in posts:
        record = post.get('record') or {}
        author = (post.get('author') or {}).get('handle', '')
        if record.get('reply') or not author or (user and author != user):
            continue
        uri = re.fullmatch(r'at://[^/]+/app\.bsky\.feed\.post/([\w-]+)', post.get('uri', ''))
        if not uri:
            continue
        title, detail = _headline(record.get('text') or '')
        link = 'https://bsky.app/profile/' + quote(author, safe='') + '/post/' + uri[1]
        yield title, link, record.get('createdAt'), detail, '公开发帖'


def _mastodon(data, user, language):
    for status in data:
        if status.get('visibility') != 'public' or status.get('sensitive') or status.get('reblog') or status.get('in_reply_to_id'):
            continue
        if user and (status.get('account') or {}).get('acct', '').casefold() != user.casefold():
            continue
        if language and status.get('language') != language:
            continue
        title, detail = _headline(status.get('content') or '')
        yield title, status.get('url'), status.get('created_at'), detail, '公开发帖'


def _crossref(data):
    for item in data['message']['items']:
        published = item.get('published-online') or item.get('published') or {}
        date = (published.get('date-parts') or [[]])[0]
        title = (item.get('title') or [''])[0]
        doi = item.get('DOI', '')
        if len(date) != 3 or not doi.startswith('10.1038/'):
            continue
        try:
            day = datetime(*date).date().isoformat()
        except (TypeError, ValueError):
            continue
        yield title, 'https://doi.org/' + doi, day, item.get('abstract'), '期刊发表'


def _gdelt(data):
    for article in data['articles']:
        try:
            timestamp = datetime.strptime(article.get('seendate', ''), '%Y%m%dT%H%M%S%z')
        except (TypeError, ValueError):
            continue
        yield article.get('title'), article.get('url'), timestamp, article.get('domain'), '收录'


def public_rows(blob, source):
    mode = source['mode']
    user = source.get('account')
    if mode == 'telegram':
        return _telegram(blob.decode('utf-8', 'replace'), user)
    data = json.loads(blob)
    if mode == 'ghactivity':
        return _activity(data, user)
    if mode == 'bluesky':
        return _bluesky(data, user)
    if mode == 'mastodon':
        return _mastodon(data, user, source.get('language'))
    if mode == 'crossref':
        return _crossref(data)
    if mode == 'gdelt':
        return _gdelt(data)
    raise ValueError('未知公开来源 ' + mode)
