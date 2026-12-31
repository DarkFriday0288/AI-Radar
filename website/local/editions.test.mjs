import test from "node:test";
import assert from "node:assert/strict";
import { editionApi, hotStrip, populateEditions, storyFor } from "./editions.mjs";
import { makeFeed, feedApi } from "./feed.mjs";

const asOf = "2026-01-02T12:00:00+08:00";
const time = hours => new Date(Date.parse(asOf) - hours * 3600_000).toISOString();
const row = (uid, source, hours, data = {}) => ({
  uid, source, title: "合成报道 " + uid, url: "https://example.org/" + uid, time: time(hours),
  kind: "文章", desc: "用于测试的合成摘要", score: 80, ...data,
});
function snapshot(items, groups = [], status = {}) {
  return makeFeed(items, { asOf, digest: { stories: groups.map(ids => ({ ids })) }, ...status });
}
const get = (f, path, query = "") => editionApi(path, new URLSearchParams(query), f);

test("heat uses publication time, one contribution per source and the open 48-hour boundary", () => {
  const f = snapshot([
    row("a", "甲", 0), row("a2", "甲", 7), row("b", "乙", 24),
    row("c", "丙", 48), row("future", "未来", -1), row("single", "丁", 0),
  ], [["a", "a2", "b", "c", "future"]]);
  assert.equal(get(f, "/hot").entries.length, 1);
  const [hot] = f.hot.entries;
  assert.equal(hot.heat, 15);
  assert.equal(hot.participantCount, 2);
  assert.equal(hot.spark.length, 25);
  assert.equal(hot.spark.at(-1), 15);
  assert.equal(hot.heatHistory.length, 289);
  assert.equal(Date.parse(hot.heatHistory[1].hour) - Date.parse(hot.heatHistory[0].hour), 300_000);
  assert.equal(hot.trend, "down");
  assert.equal(hotStrip(f), null);
  const path = "/stories/" + hot.story.publicId;
  const detail = get(f, path);
  assert.deepEqual(detail.timeline.map(r => r.id), ["a", "a2", "b", "c"]);
  assert.equal(detail.whyHot.newParticipants6h, 0);
  assert.equal(detail.whyHot.rankingHeat.heat, 15);
  assert.equal(detail.heatHistory.at(-1).reconstructed, true);
  assert.equal(get(f, path + "/followups", "exclude=a,b").items.length, 2);
  assert.equal(get(f, "/stories").entries[0].publicId, detail.publicId);
  assert.equal(storyFor(f, "b").publicId, detail.publicId);
  assert.equal(storyFor(f, "single"), null);
  assert.equal(JSON.stringify(detail).includes('"raw"'), false);
});

test("top ten, home strip, surge, unknown growth for a failed source", () => {
  const items = [], groups = [];
  for (let i = 0; i < 11; i++) {
    const ids = ["a" + i, "b" + i, "c" + i];
    groups.push(ids);
    ids.forEach((id, j) => items.push(row(id, "来源" + j, i / 3)));
  }
  const f = snapshot(items, groups);
  assert.equal(f.hot.entries.length, 10);
  assert.equal(hotStrip(f).length, 5);
  assert.deepEqual(f.hot.entries[0].badges, ["surge", "new"]);
  assert.equal(f.hot.entries[0].trend, "new");
  assert.equal(get(f, "/stories").total, 11);
  const failed = snapshot([row("a", "甲", 1), row("b", "乙", 7)], [["a", "b"]],
    { sources: [{ name: "乙", status: "error" }] });
  assert.equal(failed.hot.entries[0].trend, "unknown");
  assert.equal(failed.hot.entries[0].trendPct, null);
});

test("merged article references are clickable and repeated URLs never add heat", () => {
  const f = snapshot([row("x", "甲", 1, {
    refs: [["甲", "https://example.org/x"], ["乙", "https://example.net/article"], ["丙", "https://example.net/article"]],
  })]);
  const detail = get(f, "/stories/" + f.items[0].story.publicId);
  assert.equal(detail.sourceCount, 2);
  assert.equal(detail.developments.length, 1);
  const alias = detail.timeline.find(t => t.id !== "x");
  assert.ok(alias.id.startsWith("ref_"));
  assert.equal(feedApi("/items/" + alias.id, new URLSearchParams(), f).links.original, "https://example.net/article");
  assert.equal(f.items.length, 1);
  assert.equal(f.hot.entries[0].participantCount, 2);
  assert.equal(f.items[0].daily.lead, true);
});

test("daily source cap, 12 main stories, 10 flashes and 3 highlights", () => {
  const rows = Array.from({ length: 25 }, (_, i) => row("d" + i, "来源" + Math.floor(i / 3), 1, { score: 99 - i }));
  const f = snapshot(rows);
  const { index, report } = get(f, "/reports/daily/latest-page");
  assert.equal(index[0].count, 22);
  assert.equal(report.leadItemId, "d0");
  const main = report.sections.flatMap(s => s.items);
  assert.equal(main.length, 12);
  assert.equal(main.filter(c => c.sourceName === "来源0").length, 2);
  assert.equal(report.flashes.length, 10);
  assert.equal(report.highlights.length, 3);
  assert.deepEqual(f.byId.get("d0").daily, { key: "2026-01-02", lead: true });
  assert.equal(get(f, "/reports/daily/months/2026-01").items.length, 1);
  assert.deepEqual(get(f, "/reports/daily/navigation/" + report.key).items, index);
  assert.equal(get(f, "/reports/daily/" + report.key), report);
});

test("Beijing midnight, ISO week crossing years, period deduplication and follow-up memory", () => {
  const f = snapshot([
    row("old", "甲", 37, { title: "同一事件的原始报道内容" }),
    row("repeat", "乙", 36, { title: "同一事件的原始报道内容" }),
    row("yesterday", "丙", 36),
    row("update", "丁", 12, { title: "事件后续公布了新的证据" }),
    row("today", "戊", 1),
  ], [["old", "repeat", "update"]]);
  assert.equal(f.dailies, 3);
  const current = get(f, "/reports/daily/latest-page").report;
  assert.equal(current.key, "2026-01-02");
  assert.equal(current.prev, "2026-01-01");
  assert.equal(current.flashes[0].followUp, "2025-12-31");
  assert.equal(get(f, "/reports/daily/2026-01-01").metrics.totalEvents, 1);
  assert.equal(get(f, "/reports/daily/2025-12-31").next, "2026-01-01");
  const weekly = get(f, "/reports/weekly/latest-page").report;
  assert.equal(weekly.key, "2026-W01");
  assert.equal(weekly.metrics.reportsCovered, 3);
  assert.equal(weekly.metrics.totalEvents, 3);
  assert.equal(get(f, "/reports/monthly/latest-page").report.prev, "2025-12");
  assert.equal(get(f, "/reports/monthly").items.length, 2);
});

test("empty and missing resources, explicit snapshot stays stable without a timer", () => {
  const f = snapshot([]);
  assert.equal(populateEditions(f), f);
  assert.deepEqual(get(f, "/reports/weekly/latest-page"), { report: null, index: [] });
  assert.deepEqual(get(f, "/hot"), { computedAt: time(0), windowHours: 48, entries: [] });
  assert.equal(get(f, "/reports/daily/2026-02-31"), undefined);
  assert.equal(get(f, "/stories/nonexistent"), undefined);
  assert.equal(get(f, "/stories", "page=0"), undefined);
  assert.equal(get(f, "/other"), undefined);
});

const aiRow = (uid, title, fields = {}) => row(uid, "来源 " + uid, 1, { sections: ["AI"], title, ...fields });
const allCitations = report => [...report.sections.flatMap(s => s.items), ...report.flashes];
const latest = (f, kind) => get(f, "/reports/" + kind + "/latest-page").report;

test("only AI reports contribute to the desk, with no heat for tracking links or cross-channel copies", () => {
  const f = snapshot([
    aiRow("report", "人工智能实验室开放语音识别模型权重", { sections: ["科技", "AI"],
      refs: [["转载", "https://example.org/report?utm_source=rss#top"]] }),
    aiRow("business", "企业季度营收增长并公布最新财报", { sections: ["商业"], score: 99 }),
    aiRow("recap", "AI 周报汇总：一周内推出的十款产品", { score: 100 }),
    aiRow("promo", "限时抢购：免费领取大模型课程", { score: 100 }),
    aiRow("link", "https://example.org/advert", { score: 100, desc: "" }),
  ], [["report", "business", "promo", "recap"]]);
  assert.equal(f.items.length, 5);
  assert.equal(f.hot.entries.length, 0);
  for (const kind of ["daily", "weekly", "monthly"]) {
    const report = latest(f, kind);
    assert.deepEqual(allCitations(report).map(c => c.itemId), ["report"]);
    assert.equal(report.metrics.sourcesCount, 1);
    assert.equal(report.sections[0].items[0].otherSources, 0);
  }
});

test("a translated edition prefers Chinese headlines without inventing additional evidence", () => {
  const pairs = [], rows = [], translations = {};
  for (let i = 0; i < 5; i++) {
    const ids = ["original" + i, "other" + i];
    pairs.push(ids);
    const original = "New inference benchmark for experimental system " + i;
    rows.push(aiRow(ids[0], original, { score: 76, desc: "Results for system " + i }),
      aiRow(ids[1], "Second report on inference system " + i, { score: 95, desc: "Results", time: time(0) }));
    translations[ids[0]] = { sourceTitle: original, title: "实验室发布第" + i + "套模型推理基准",
      summary: "团队公布了测试数据，并提供可复现的评测脚本。" };
  }
  for (let i = 0; i < 4; i++) rows.push(aiRow("en" + i, "Most discussed foreign language story " + i, { time: time(0), desc: "An update." }));
  pairs.push(["en0", "en1", "en2", "en3"]);
  const f = makeFeed(rows, { asOf, digest: { stories: pairs.map(ids => ({ ids })) } }, translations);
  const strip = hotStrip(f);
  assert.equal(strip.length, 5);
  for (const e of strip) {
    assert.match(e.title, /^实验室发布/);
    assert.equal(e.participantCount, 2);
    assert.equal(e.heat, 19.7);
    assert.match(f.byId.get(e.itemId).originalTitle, /^New inference/);
    assert.equal(get(f, "/stories/" + e.storyPublicId).title, e.title);
  }
  assert.ok(f.hot.entries.every(e => e.latest === null && e.summary.includes("公布")));
  assert.ok(allCitations(latest(f, "daily")).every(c => c.title.startsWith("实验室发布")));
});

test("research cannot crowd out model, product and industry developments across editions", () => {
  const rows = Array.from({ length: 14 }, (_, i) => aiRow("p" + i, "研究团队提出第" + i + "种视觉模型训练方法",
    { category: "paper", kind: "论文", score: 99 - i, desc: "团队公布了独立验证集的评估结果。" }));
  rows.push(aiRow("model", "实验室开源新一代语音模型权重", { category: "ai-models",
    desc: "实验室同时发布了离线推理工具。" }),
    aiRow("product", "编程助手新增代码审查功能", { category: "ai-products",
      desc: "开发者可以在编辑器中直接启动审查。" }),
    aiRow("policy", "人工智能行业标准通过评审", { category: "industry",
      desc: "行业协会公布了模型评测标准的适用范围。" }));
  const f = snapshot(rows);
  for (const kind of ["daily", "weekly", "monthly"]) {
    const report = latest(f, kind);
    const body = report.sections.flatMap(s => s.items);
    assert.equal(report.sections.length, 4);
    assert.ok(body.filter(c => c.itemId.startsWith("p") && /^p\d/.test(c.itemId)).length <= (kind === "daily" ? 2 : 3));
    assert.ok(report.flashes.filter(c => /^p\d/.test(c.itemId)).length <= 1);
    const front = new Set([report.leadItemId, ...report.highlights.map(c => c.itemId)]);
    assert.ok(["policy", "model", "product"].every(id => front.has(id)));
    if (kind !== "daily") assert.match(report.overview, /公布了独立验证集|发布了离线推理工具/);
  }
});

test("all-English sources remain available when no Chinese coverage exists", () => {
  const f = snapshot([
    aiRow("a", "New speech model opens its weights", { desc: "The model is now available." }),
    aiRow("b", "Lab publishes open speech model", { desc: "A new release." }),
  ], [["a", "b"]]);
  assert.equal(f.hot.entries.length, 1);
  assert.equal(f.hot.entries[0].participantCount, 2);
  assert.match(latest(f, "daily").title, /speech model/);
});

test("reporting of one disputed development is grouped, preserving attribution and separate launches", () => {
  const rows = [
    aiRow("claim", "实验室被曝借 Claude 训练 Grok，双方回应报道"),
    aiRow("mirror", "Grok 蒸馏 Claude 的报道引发争议"),
    aiRow("other", "Gemini 与 Claude 开展独立评测"),
    aiRow("unrelated", "Grok 推出语音交互功能，Claude 更新定价"),
    aiRow("roundup", "本年度 AI 趣闻集合：Grok 蒸馏 Claude", { score: 99 }),
    aiRow("old", "更早的 Grok 蒸馏 Claude 争议", { time: time(80) }),
  ];
  const f = snapshot(rows);
  const [entry] = f.hot.entries;
  assert.equal(f.hot.entries.length, 1);
  assert.equal(entry.participantCount, 2);
  assert.match(entry.story.title, /被曝.*回应/);
  assert.equal(f.byId.get("old").story, null);
  assert.equal(f.byId.get("other").story, null);
  assert.equal(f.byId.get("unrelated").story, null);
  assert.ok(!allCitations(latest(f, "daily")).some(c => c.itemId === "roundup"));
});

test("a paper index and news syndication do not count as independent publications", () => {
  const f = snapshot([
    aiRow("paper", "AlphaCoder：新方法降低了模型训练成本", {
      url: "https://arxiv.org/abs/2601.12345v2", category: "paper", kind: "论文",
      refs: [["论文索引", "https://huggingface.co/papers/2601.12345"], ["原文", "https://arxiv.org/pdf/2601.12345.pdf"]],
    }),
    aiRow("policy", "人工智能行业标准新增透明度要求"),
    aiRow("index", "人工智能行业标准新增透明度要求｜行业头条", { url: "https://news.google.com/articles/example" }),
  ], [["policy", "index"]]);
  assert.equal(f.hot.entries.length, 0);
  assert.ok(allCitations(latest(f, "daily")).every(c => c.otherSources === 0));
  assert.equal(f.groups.get("paper").reports.length, 3);
});

test("a corroborated release outranks generic high-score software and a single-source preprint", () => {
  const f = snapshot([
    aiRow("generic", "管理系统 2.0 正式发布，开源企业培训与在线考试平台", { category: "ai-products", score: 100 }),
    aiRow("preprint", "一种算法显著降低大模型推理延迟", { kind: "论文", category: "paper", score: 98 }),
    aiRow("release", "实验室开源全新语音模型 MiniCPM-o 7.5", { category: "ai-models", score: 75,
      url: "https://openai.com/example/model" }),
    aiRow("review", "独立团队实测 MiniCPM-o 7.5 的多轮语音响应", { score: 68 }),
    aiRow("update", "实验室开源全新语音模型 MiniCPM-o 7.6", { category: "ai-models", score: 74 }),
  ]);
  assert.equal(f.hot.entries.length, 1);
  assert.equal(f.hot.entries[0].participantCount, 2);
  assert.equal(f.byId.get("update").story, null);
  for (const kind of ["daily", "weekly", "monthly"]) {
    const report = latest(f, kind);
    assert.equal(report.leadItemId, "release");
    assert.ok(!allCitations(report).some(c => c.itemId === "generic"));
  }
});
