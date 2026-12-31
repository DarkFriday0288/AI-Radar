"""Extract public article bodies in memory. No network access or page scripts."""
from __future__ import annotations

from collections import Counter
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlsplit

MAX_PDF = 16 * 1024 * 1024
MAX_MARKUP = 16 * 1024 * 1024
MAX_TEXT = 600_000
MAX_PAGES = 180
PDF_TIMEOUT = 12
ENGINE = Path(__file__).resolve().parents[1] / ".engine" / "fulltext"

# Exclude access notices even if the rest of the page is a lengthy teaser.
_GATE = re.compile(
    r"verify (?:that )?you(?:'re| are) (?:a )?human|checking your browser|"
    r"please (?:complete|solve) (?:the )?captcha|enable javascript and cookies to continue|"
    r"access denied|attention required! \| cloudflare|just a moment\.{2,}|"
    r"(?:subscribe|sign in|log in|register|purchase|become a member) (?:now )?to "
    r"(?:continue (?:reading|accessing)|read (?:more|the (?:full|rest)|this (?:article|story))|"
    r"unlock|access (?:the )?(?:full|this))|"
    r"this (?:article|story|content) is (?:only )?(?:available )?(?:to|for) subscribers|"
    r"subscription (?:is )?required|purchase (?:full[- ]text )?access|"
    r"(?:to (?:continue reading|read the full (?:article|story)),? (?:please )?(?:sign in|log in|subscribe))|"
    r"请.{0,10}(?:安全验证|人机验证|验证码)|访问验证|验证您是人类|"
    r"(?:登录|订阅|开通会员|付费|注册).{0,8}(?:阅读全文|阅读更多|继续阅读|查看全文|查看完整)|"
    r"(?:阅读全文|阅读剩余|继续阅读|查看全文).{0,10}(?:登录|付费|订阅|会员)|"
    r"仅限会员阅读|会员专享内容|本篇为付费内容|(?:会员|订阅用户)专享文章", re.I)
_BLOCKED_HTML = re.compile(
    r"<title\b[^>]*>\s*(?:captcha|just a moment|checking your browser|access denied|"
    r"verify you are human|sign in|log in|安全验证|人机验证|访问验证|验证码)|"
    r"""["']isAccessibleForFree["']\s*:\s*["']?false""", re.I)
_BIB = re.compile(r"(?:\d+\.?\s*)?(?:references(?: and notes)?|bibliography|"
                  r"literature cited|参考文献|参考资料|脚注)\s*[:：]?", re.I)
_ABSTRACT = re.compile(r"^(?:abstract\b|摘要|内容提要|paper summary\b)", re.I)
_SECTION = re.compile(r"^(?:\d+(?:\.\d+)*\.?|[IVX]{1,4}\.)?\s*"
                      r"(?:introduction|background|methods?|materials and methods|"
                      r"related work|results?|discussion|experiments?|evaluation|"
                      r"conclusions?|limitations?|appendix)\b|^(?:引言|绪论|背景|正文|实验|结果|讨论|结论)", re.I)
_CJK = re.compile(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]")
_NOISE = re.compile(r"(?:skip to (?:main )?content|share(?: this article)?|advertisement|"
                    r"read more|sign in|subscribe|click here|返回顶部|点击阅读原文|"
                    r"展开全文|相关推荐|分享至|广告|扫码关注|关注公众号)", re.I)


def _clean(text):
    return " ".join(text.replace("\u00ad", "").replace("\u200b", "").replace("\ufeff", "").split())


def _enough(text):
    # Give CJK prose a lower character threshold than Latin script.
    return sum(c.isalnum() for c in text) + len(_CJK.findall(text)) >= 220


def _document(parts):
    paragraphs = []
    for part in parts:
        line = _clean(part)
        if not line or _NOISE.fullmatch(line):
            continue
        if _BIB.fullmatch(line):
            break
        if not paragraphs or line != paragraphs[-1]:
            paragraphs.append(line)
    text = "\n\n".join(paragraphs)
    if not _enough(text) or len(text) > MAX_TEXT or _GATE.search(text):
        return []
    # A heading followed solely by an abstract/keywords is not a full article.
    for i, line in enumerate(paragraphs[:8]):
        if _ABSTRACT.match(line) and not any(_SECTION.match(s) for s in paragraphs[i+1:]):
            return []
    return [{"page": 0, "text": text}]


def _decode(blob, mime):
    if blob.startswith((b"\xff\xfe", b"\xfe\xff")):
        return blob.decode("utf-16")
    if blob.startswith(b"\xef\xbb\xbf"):
        return blob.decode("utf-8-sig")
    if b"\0" in blob:
        return ""
    declared = re.search(r"""(?:charset|encoding)\s*=\s*["']?\s*([\w.-]+)""",
                         mime + " " + blob[:2048].decode("ascii", "ignore"), re.I)
    codec = declared[1].lower() if declared else ""
    codec = {"gbk": "gb18030", "gb2312": "gb18030", "cp936": "gb18030",
             "iso-8859-1": "cp1252", "windows-1252": "cp1252"}.get(codec, codec)
    choices = [codec] if codec in ("gb18030", "big5", "shift_jis", "cp1252") else []
    for name in choices + ["utf-8", "gb18030"]:
        try:
            return blob.decode(name)
        except UnicodeDecodeError:
            continue
    return ""


_VOID = set("area base br col embed hr img input link meta param source track wbr".split())
_BLOCK = set(("article main section div p ul ol li dl dt dd br hr h1 h2 h3 h4 h5 h6 "
              "blockquote pre figure figcaption table tr header footer nav aside form "
              "body sec title list-item caption disp-quote").split())
_IGNORE = set(("script style noscript template head nav aside footer form button iframe svg "
               "canvas audio video object dialog menu abstract front back ref-list fn-group "
               "fn author-notes permissions supplementary-material").split())
_JUNK = re.compile(
    r"(?:^|[^a-z0-9])(?:ads?|adslot|advert(?:ising|isement)?|sponsored|promo|"
    r"navigation|navbar|menu|sidebar|footer|copyright|breadcrumb[s]?|comments?|"
    r"share|sharing|social|cookie[s]?|newsletter|subscribe|subscription|"
    r"recommend(?:ed|ations?)?|related|pagination|toolbar|toc|"
    r"author[-_ ]?(?:info|bio)|article[-_ ]?meta|footnotes?|ref-list|references|"
    r"abstract|bibliography|biblist|ltx_note|ltx_bibitem|ltx_role_footnote|"
    r"nav|hidden|paywall)(?:$|[^a-z0-9])", re.I)
_BODY = re.compile(r"(?:^|[\s_:-])(?:(?:article|story|post|entry|page|main|rich_media)[-_]?"
                   r"(?:body|content|text)|markdown-body|readme|main-article)(?:$|[\s_:-])", re.I)


class _Article(HTMLParser):
    """Collect visible paragraphs and prefer article regions to outer boilerplate.

    The same streaming parser recognizes Europe PMC JATS body/section tags.
    It neither expands XML declarations nor loads external resources.
    """

    def __init__(self, jats=False):
        super().__init__(convert_charrefs=True)
        self.jats = jats
        self.stack = []
        self.hide = False
        self.group = (0, 0)
        self.groups = {self.group: []}
        self.buf = []
        self.link = self.linked = 0
        self.blocked = False
        self.count = 0

    def flush(self):
        if self.buf:
            text = _clean("".join(self.buf))
            if text and len(text) < 600 and _GATE.search(text):
                self.blocked = True
            if text and (self.linked < len(text) * .75 or len(text) >= 180):
                self.groups[self.group].append(text)
            self.buf.clear()
            self.linked = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.rsplit(":", 1)[-1]
        self.count += 1
        if self.count > 180_000 or len(self.stack) > 256:
            raise ValueError("markup limit")
        attr = dict(attrs)
        mark = " ".join(attr.get(k) or "" for k in ("class", "id", "role", "itemprop"))
        if not self.hide and tag in _BLOCK:
            self.flush()
        if tag in _VOID:
            if tag == "meta" and (attr.get("itemprop") or "").lower() == "isaccessibleforfree":
                self.blocked |= (attr.get("content") or "").lower() == "false"
            return
        self.stack.append((tag, self.hide, self.group, self.link))
        if self.hide:
            return
        if not self.jats and re.search(r"(?:^|[\s_-])(?:paywall|captcha|cf-challenge)(?:$|[\s_-])", mark, re.I):
            if "hidden" not in attr and attr.get("aria-hidden") != "true":
                self.blocked = True
        style = "".join((attr.get("style") or "").lower().split())
        self.hide = (tag in _IGNORE or "hidden" in attr or attr.get("aria-hidden") == "true"
                     or "display:none" in style or "visibility:hidden" in style
                     or (not self.jats and (_JUNK.search(mark) or (tag == "header" and not self.group[0])))
                     or (tag == "xref" and attr.get("ref-type") in ("bibr", "fn")))
        if self.hide:
            return
        if tag == "a":
            self.link += 1
        if self.jats:
            priority = 3 if tag == "body" else 0
        else:
            priority = (3 if _BODY.search(mark) else 2 if tag == "article"
                        else 1 if tag == "main" or attr.get("role") == "main" else 0)
        # Keep an article's own headings and all nested body fragments together.
        if priority > self.group[0] and self.group[0] < 2:
            self.flush()
            self.group = (priority, self.group[1] if priority == 3 else self.count)
            self.groups.setdefault(self.group, [])
        if tag in ("th", "td", "break"):
            self.buf.append(" ")

    def handle_endtag(self, tag):
        tag = tag.rsplit(":", 1)[-1]
        for i in range(len(self.stack)-1, -1, -1):
            if self.stack[i][0] == tag:
                _, hide, group, link = self.stack[i]
                if not self.hide and (tag in _BLOCK or self.group != group):
                    self.flush()
                self.hide, self.group, self.link = hide, group, link
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.hide:
            return
        self.buf.append(data)
        if self.link:
            self.linked += len(data.strip())

    def extract(self, source):
        if not self.jats and _BLOCKED_HTML.search(source[:262144]):
            return []
        self.feed(source)
        self.close()
        self.flush()
        if self.blocked:
            return []
        if self.jats and len(self.groups) == 1:
            return []
        regions = list(self.groups.items())
        if len(regions) > 1:
            regions = regions[1:]
        _, parts = max(regions, key=lambda item: item[0][0] * sum(map(len, item[1])))
        return _document(parts)


def _plain(text):
    # README badges, URLs and fenced source code are poor evidence.
    text = re.sub(r"<!--.*?(?:-->|\Z)", "", text, flags=re.S)
    fence = None
    lines = []
    buf = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith((chr(96)*3, "~~~")):
            if not fence:
                fence = line[:3]
            elif fence == line[:3]:
                fence = None
            continue
        if fence:
            continue
        line = re.sub(r"!\[[^\]\n]{0,300}\]\([^)\n]{0,2000}\)", "", line)
        line = re.sub(r"\[([^\]\n]{0,400})\]\([^)\n]{0,2000}\)", r"\1", line)
        line = re.sub(r"<[a-zA-Z/][^>]{0,800}>", "", line).strip()
        if not line or line.startswith(("#", "* ", "- ", "> ")) or _BIB.fullmatch(line):
            if buf:
                lines.append(" ".join(buf))
                buf = []
            if line:
                lines.append(line.lstrip("#>*- "))
        else:
            buf.append(line)
    if buf:
        lines.append(" ".join(buf))
    return _document(lines)


def _pdf_paragraphs(raw, repeated):
    parts, buf = [], []
    rows = raw.splitlines()
    for i, row in enumerate(rows):
        s = _clean(row)
        if (i < 2 or i >= len(rows)-2) and (s in repeated or re.fullmatch(r"(?:Page )?\d+(?: of \d+)?", s, re.I)):
            continue
        heading = _BIB.fullmatch(s) or (len(s) < 100 and
                  (_SECTION.match(s) or _ABSTRACT.fullmatch(s) or re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Z]", s)))
        if not s or heading or (buf and buf[-1].endswith((".", "?", "!", "。", "？", "！"))):
            if buf:
                parts.append(" ".join(buf))
                buf = []
        if heading:
            parts.append(s)
        elif s:
            if buf and buf[-1].endswith("-") and s[0].islower():
                buf[-1] = buf[-1][:-1] + s
            else:
                buf.append(s)
    if buf:
        parts.append(" ".join(buf))
    return parts


def _extract_pdf(blob):
    """Worker only. Impose limits before parsing and before writing to stdout."""
    sys.path.insert(0, str(ENGINE))
    import pypdf

    pypdf.overwrite_configuration(page_tree_maximum_page_entries=MAX_PAGES + 1,
                                  stream_decoding_work_maximum_length=96_000_000,
                                  zlib_maximum_output_length=24_000_000)
    reader = pypdf.PdfReader(BytesIO(blob), strict=False, xref_rebuild_maximum_entries=250_000,
                            xref_stream_maximum_entries=250_000)
    if reader.is_encrypted or len(reader.pages) > MAX_PAGES:
        return []
    raw, counts, total = [], Counter(), 0
    for page in reader.pages:
        text = (page.extract_text() or "").strip()
        total += len(text)
        if total > MAX_TEXT or len(text) > 50_000:
            return []
        raw.append(text)
        rows = text.splitlines()
        counts.update({_clean(s) for s in rows[:2] + rows[-2:] if len(s) < 100})
    repeated = {s for s, count in counts.items() if count >= max(3, len(raw)*.6)}
    pages = []
    for number, text in enumerate(raw, 1):
        parts = []
        end = False
        for p in _pdf_paragraphs(text, repeated):
            if _BIB.fullmatch(p):
                end = True
                break
            parts.append(p)
        if parts:
            pages.append(dict(page=number, text="\n\n".join(parts)))
        if end:
            break
    body = "\n\n".join(page["text"] for page in pages)
    if not _enough(body) or body.count("\ufffd") * 30 > len(body) or _GATE.search(body[:1500]):
        return []
    if len(pages) == 1 and re.search(r"(?im)^(?:abstract\b|摘要)", body):
        if not any(_SECTION.match(s) for s in body.splitlines()):
            return []
    return pages


def _pdf(blob):
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        exe = exe.with_name("python.exe")
    job = subprocess.run(
        [str(exe), "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), "--extract-pdf"],
        input=blob, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=PDF_TIMEOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True)
    if len(job.stdout) > 6 * MAX_TEXT + 16_384:
        return []
    return json.loads(job.stdout)


def parse(blob: bytes, mime: str, final_url: str) -> list[dict]:
    """Return page 0 for articles or the original 1-based physical PDF pages."""
    if not blob or not isinstance(blob, bytes):
        return []
    try:
        if blob[:1024].lstrip().startswith(b"%PDF-"):
            return _pdf(blob) if len(blob) <= MAX_PDF else []
        if len(blob) > MAX_MARKUP:
            return []
        mime = (mime or "").lower()
        kind = mime.partition(";")[0].strip()
        if kind and kind not in ("text/html", "application/xhtml+xml", "application/xml",
                                 "text/xml", "text/plain", "text/markdown", "text/x-markdown"):
            return []
        url = urlsplit(final_url)
        if ((url.hostname or "").endswith("arxiv.org") and url.path.startswith("/abs/")) or (
                url.hostname == "pubmed.ncbi.nlm.nih.gov" or "abstract" in url.path.lower().split("/")):
            return []
        source = _decode(blob, mime)
        if not source:
            return []
        if kind in ("text/xml", "application/xml"):
            return _Article(jats=True).extract(source)
        if kind in ("text/html", "application/xhtml+xml") or re.search(
                r"<(?:!doctype\s+html|html|head|body|article|main)\b", source[:1000], re.I):
            return _Article().extract(source)
        return _plain(source)
    except (ValueError, OSError, subprocess.SubprocessError, AssertionError, RecursionError):
        return []


if __name__ == "__main__" and sys.argv[1:] == ["--extract-pdf"]:
    try:
        data = sys.stdin.buffer.read(MAX_PDF + 1)
        output = _extract_pdf(data) if len(data) <= MAX_PDF else []
        sys.stdout.buffer.write(json.dumps(output, ensure_ascii=False).encode("utf-8"))
    except Exception:
        # Missing engine, encrypted, unsupported or malformed files.
        sys.stdout.buffer.write(b"[]")
