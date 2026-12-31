"""Offline fixtures. All PDF data travels through memory and pipes."""
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

import fulltext_parse as parser

URL = "https://example.org/story"
EN = ("We evaluated ten independent samples using a predefined method. "
      "The analysis compares laboratory observations with field measurements. "
      "The new prototype operated for twenty hours under the same conditions. "
      "We measured a lower latency while the power consumption remained stable. "
      "Additional trials will be necessary to determine the underlying causes.")
CN = ("研究团队在统一的实验条件下比较了三种系统的运行效率，"
      "记录每一次实验的实际功耗和设备温度，并公布了完整的误差分析。"
      "初步结果表明新方案能显著降低延迟，同时保留原来的精度。"
      "后续工作将检验样本量、测试环境及设备差异对评估结果的影响，进一步验证长期稳定性。")
ENGINE_PRESENT = (parser.ENGINE / "pypdf").is_dir()
PYTHONW = Path(sys.executable).with_name("pythonw.exe")


def html(body):
    return parser.parse(body.encode(), "text/html", URL)


def pdf(*pages, encrypted=False):
    with mock.patch.object(sys, "path", [str(parser.ENGINE), *sys.path]):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject as Name
    writer = PdfWriter()
    font = DictionaryObject({Name("/Type"): Name("/Font"), Name("/Subtype"): Name("/Type1"),
                             Name("/BaseFont"): Name("/Helvetica")})
    for lines in pages:
        page = writer.add_blank_page(width=595, height=842)
        if not lines:
            continue
        page[Name("/Resources")] = DictionaryObject({
            Name("/Font"): DictionaryObject({Name("/F1"): font})})
        content = DecodedStreamObject()
        rows = "".join(f"({s}) Tj 0 -14 Td\n" for s in lines)
        content.set_data(f"BT /F1 10 Tf 40 800 Td\n{rows}ET".encode("ascii"))
        page[Name("/Contents")] = writer._add_object(content)
    if encrypted:
        writer.encrypt("private")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


class ArticleTest(unittest.TestCase):
    def test_chinese_encoding_and_semantics(self):
        raw = (f'<meta charset="gb2312"><nav>{EN}</nav><main><div id="article-content">'
               f'<h2>测试方法</h2><div class="ad-box">广告内容</div><p>{CN}</p>'
               f'<p>{CN[:6]}<em>最新研究</em>确认。</p><p hidden>隐藏文字</p>'
               f'<button>分享文章</button><style>.test</style><script>alert(1)</script>'
               f'</div><aside>{EN}</aside></main><footer>网站版权</footer>')
        self.assertEqual(parser.parse(raw.encode("gb18030"), "text/html", URL), [
            dict(page=0, text=f"测试方法\n\n{CN}\n\n{CN[:6]}最新研究确认。")])

    def test_arxiv(self):
        raw = (f'<article class="ltx_document"><h1>Trial</h1><div class="ltx_abstract">{CN}</div>'
               f'<section class="ltx_section"><h2>1 Introduction</h2><div class="ltx_para">'
               f'<p class="ltx_p">{EN}<span class="ltx_note">footnote</span></p></div>'
               f'</section><section class="ltx_bibliography">DOI list</section></article>')
        self.assertEqual(html(raw), [dict(page=0, text=f"Trial\n\n1 Introduction\n\n{EN}")])
        self.assertFalse(parser.parse(raw.encode(), "text/html", "https://arxiv.org/abs/1234.5678"))

    def test_pmc(self):
        raw = (f'<div class="abstract"><h2>Abstract</h2>{EN}</div><article>'
               f'<section class="body main-article"><h2>研究方法</h2><p>{CN}</p></section>'
               f'<section class="ref-list"><p>{EN}</p></section></article>')
        self.assertEqual(html(raw), [dict(page=0, text="研究方法\n\n" + CN)])

    def test_long_article_with_sibling_paragraph_containers(self):
        raw = (f'<article><h1>Title</h1><div class="article-body">{CN}</div>'
               f'<section class="post-content"><h2>Second section</h2><p>{EN}</p></section>'
               f'<h2>References</h2><p>DOI list</p></article>')
        self.assertEqual(html(raw), [dict(page=0, text=f"Title\n\n{CN}\n\nSecond section\n\n{EN}")])

    def test_article_fragments_inside_main(self):
        raw = (f'<main><div id="article-content">{CN}</div>'
               f'<div class="article-body">{EN}</div></main>')
        self.assertEqual(html(raw), [dict(page=0, text=f"{CN}\n\n{EN}")])

    def test_jats_body_only(self):
        raw = (f'<?xml version="1.0" encoding="utf-8"?><article xmlns="urn:jats">'
               f'<front><abstract><p>{CN}</p></abstract></front><body><sec>'
               f'<title>Discussion</title><p>The <italic>data</italic> support this.'
               f'<xref ref-type="bibr">[25]</xref></p><p>{EN}</p>'
               f'<fn-group><fn>private note</fn></fn-group></sec></body>'
               f'<back><ref-list><p>{CN}</p></ref-list></back></article>')
        self.assertEqual(parser.parse(raw.encode(), "application/xml", URL), [
            dict(page=0, text="Discussion\n\nThe data support this.\n\n" + EN)])
        self.assertFalse(parser.parse(f"<article><front>{EN}</front></article>".encode(), "application/xml", URL))

    def test_readme(self):
        fence = chr(96)*3
        source = (f"# Release Notes\n\n[![CI](image)](url)\nRead [our test](https://example.com).\n"
                  f"See results below.\n\n{fence}bash\nsome command\n{fence}\n\n{EN}")
        self.assertEqual(parser.parse(source.encode(), "text/plain", URL),
                         [dict(page=0, text="Release Notes\n\nRead our test. See results below.\n\n" + EN)])

    def test_reject_challenges_teasers_and_empty(self):
        for source in ("", "<p>短讯</p>", "<script>" + EN + "</script>",
                       f"<main>Verify you are human<p>{EN}</p></main>",
                       f"<article><h2>Abstract</h2><p>{EN}</p></article>",
                       f"<article><h2>摘要</h2><p>{CN}</p></article>",
                       f"<article><p>{EN}</p><p>Subscribe to continue reading</p></article>",
                       f"<article><p>{CN}</p><p>请登录后阅读全文</p></article>",
                       f"<title>安全验证</title><article>{CN}</article>",
                       f"<article>{EN}</article><div>Sign in to read the full article</div>",
                       '<script type="application/ld+json">{"isAccessibleForFree":false}</script>' + EN,
                       f'<div class="captcha">{EN}</div>', f'<section class="abstract">{EN}</section>'):
            with self.subTest(prefix=source[:40]):
                self.assertFalse(html(source))

    def test_reject_binary_and_limits(self):
        self.assertFalse(parser.parse(b"\x00" + EN.encode(), "text/plain", URL))
        self.assertFalse(parser.parse(EN.encode(), "image/jpeg", URL))
        with mock.patch.object(parser, "MAX_MARKUP", 100):
            self.assertFalse(html(EN))
        with mock.patch.object(parser, "MAX_PDF", 100), mock.patch.object(subprocess, "run") as run:
            self.assertFalse(parser.parse(b"%PDF-" + EN.encode(), "application/pdf", URL))
            run.assert_not_called()

    def test_timeout(self):
        with mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("worker", 1)) as run:
            self.assertFalse(parser.parse(b"%PDF-1.5", "application/pdf", URL))
            self.assertEqual(run.call_args.kwargs["timeout"], parser.PDF_TIMEOUT)


@unittest.skipUnless(ENGINE_PRESENT, "pypdf runtime not installed")
class PdfTest(unittest.TestCase):
    def test_physical_pages_and_references(self):
        raw = pdf([], ["1 Introduction", EN], ["2 Results", "Stable performance."],
                  ["References", "Citation 1"])
        self.assertEqual(parser.parse(raw, "application/pdf", URL), [
            dict(page=2, text="1 Introduction\n\n" + EN),
            dict(page=3, text="2 Results\n\nStable performance.")])

    def test_invalid_scanned_encrypted_abstract(self):
        for raw in (b"%PDF-1.7\nbad", pdf([]), pdf([EN], encrypted=True), pdf(["Abstract", EN])):
            with self.subTest(size=len(raw)):
                self.assertFalse(parser.parse(raw, "application/pdf", URL))

    def test_running_headers_and_hyphenation(self):
        raw = pdf(*[["Product Evaluation", f"Trial {i}", "Measure the differ-", "ence in performance.", EN,
                     "Journal Footer", str(i)] for i in range(1, 4)])
        pages = parser.parse(raw, "application/pdf", URL)
        self.assertEqual([p["page"] for p in pages], [1, 2, 3])
        for row in pages:
            self.assertNotIn("Product Evaluation", row["text"])
            self.assertNotIn("Journal Footer", row["text"])
            self.assertIn("Measure the difference in performance.", row["text"])

    @unittest.skipUnless(PYTHONW.is_file(), "Windows only")
    def test_windowless_python(self):
        cmd = ("import fulltext_parse,sys,json;"
               "result=fulltext_parse.parse(sys.stdin.buffer.read(),'application/pdf','https://example.org/');"
               "sys.stdout.buffer.write(json.dumps(result).encode())")
        result = subprocess.run([str(PYTHONW), "-B", "-X", "utf8", "-c", cmd], input=pdf([EN]),
                                capture_output=True, cwd=Path(parser.__file__).resolve().parent, timeout=30, check=True)
        self.assertEqual(json.loads(result.stdout), [dict(page=1, text=EN)])


if __name__ == "__main__":
    unittest.main()
