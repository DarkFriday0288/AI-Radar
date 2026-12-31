import test from "node:test";
import assert from "node:assert/strict";
import { feedApi, makeFeed } from "./feed.mjs";

const at = "2026-03-24T00:20:00+08:00";
const row = (uid, extra) => ({
  uid, title: "采集样本 " + uid, time: at, kind: "新闻", score: 75, desc: "简短描述",
  source: "公开测试源", url: "https://example.org/" + uid, sections: ["AI"], ...extra,
});
const read = (feed, path, query) => feedApi(path, new URLSearchParams(query), feed);
const ids = response => response.items.map(i => i.id);

test("AI scope, cross-listed topics and personal channels can be switched independently", () => {
  const feed = makeFeed([
    row("a", {title:"Company releases new speech models",kind:"技术",desc:"语音模型的评测延迟为 150 毫秒。",rating:{reasons:["最接近「语音」，语义相似度 0.55","涉及评测或比较"]}}),
    row("b", {sections:["科技"]}),
    row("c", {sections:["AI","科技"],score:41})
  ], {}, { a: { title: "语音公司发布新模型", summary: "语音模型的评测延迟为 150 毫秒。" } });
  assert.deepEqual(ids(read(feed,"/pool",{scope:"AI",tab:"time.70"})),["a"]);
  assert.equal(read(feed,"/pool",{scope:"科技"}).total,2);
  assert.equal(read(feed,"/pool",{scope:"all"}).total,3);
  assert.equal(feed.byId.get("a").category,"ai-models");
  assert.match(feed.byId.get("a").summary, /150 毫秒/);
  assert.equal(feed.byId.get("a").reason, null, "do not echo a metric or a ranking explanation as a recommendation");
});

test("only the site view models leave the local feed", () => {
  const item = row("a", {
    title: "人工智能芯片进入新一轮测试", desc: "", intro: "实验步骤和数据已经公开。", rating: { reasons: ["主题命中", "有可复现实验"] },
    privateNote: "do-not-export", refs: [["原始来源", "https://example.org/a"]],
  });
  const feed = makeFeed([item], {
    asOf: at, sources: [{ name: item.source, mode: "feed", error: "do-not-export" }],
    modelPlan: { key: "do-not-export" },
  });
  assert.equal(feed.byId.get("a").raw, item);
  const detail = read(feed, "/items/a");
  assert.equal(detail.summary, "实验步骤和数据已经公开。");
  assert.doesNotMatch(detail.reason ?? "", /主题命中|语义相似度/);
  assert.equal(detail.readingMode, "summary-only");
  assert.equal(detail.body, null);
  assert.equal(detail.links.original, item.url);
  assert.deepEqual(detail.daily, feed.items[0].daily);
  assert.deepEqual(read(feed, "/items/a/original"), detail);
  for (const path of ["/pool", "/timeline", "/items/a", "/topics", "/topics/industry", "/topics/industry/activity", "/search/suggestions", "/stats"]) {
    const answer = read(feed, path);
    assert.ok(answer, path);
    assert.doesNotMatch(JSON.stringify(answer), /do-not-export|"raw":|"refs":|"rating":/, path);
  }
});

test("pool filters, pagination and Beijing-day cursor work on a stable snapshot", () => {
  const rows = Array.from({ length: 43 }, (_, i) => row("item" + i, {
    title: "人工智能组件新增第 " + i + " 组推理实验",
    kind: i === 0 ? "论文" : "项目", tags: i % 2 ? ["AI 编程"] : ["多模态"],
    time: new Date(Date.parse(at) - i * 60000).toISOString(),
    url: i === 0 ? "https://arxiv.org/abs/2603.00001" : i === 1 ? "https://x.com/a/status/1" : "https://example.org/" + i,
    score: i === 1 ? 85 : i === 2 ? 42 : 70,
  }));
  const feed = makeFeed(rows.toReversed(), { asOf: at });
  const pool = read(feed, "/pool");
  assert.deepEqual([pool.total, pool.pageCount, pool.items.length], [43, 2, 40]);
  assert.deepEqual(ids(read(feed, "/pool", { page: 2 })), ["item40", "item41", "item42"]);
  assert.deepEqual(ids(read(feed, "/pool", { category: "paper", channel: "firstParty" })), ["item0"]);
  assert.deepEqual(ids(read(feed, "/pool", { tab: "time.coding.video.80" })), ["item1"]);
  assert.deepEqual(ids(read(feed, "/pool", { channel: "x", tag: "AI 编程" })), ["item1"]);
  assert.equal(read(feed, "/pool", { channel: "news" }).total, 42);
  const page = read(feed, "/timeline", { limit: 2 });
  assert.deepEqual(page.cards.map(c => c.item.id), ["item0", "item1"]);
  assert.deepEqual(page.dayCounts, { "2026-03-24": 2, "2026-03-23": 2 });
  const next = read(feed, "/timeline", { cursor: page.nextCursor, limit: 40 });
  assert.equal(next.cards[0].item.id, "item21");
  assert.equal(next.nextCursor, null);
  assert.equal(next.hot, null);
  assert.equal(read(feed, "/timeline", { tag: "编码" }).cards[0].item.id, "item1");
});

test("relevance includes stored article text, search terms are literal and article HTML is escaped", () => {
  const feed = makeFeed([
    row("a", { title: "【MCP】指南", fulltext: "<img src=x onerror=x> & 示例\n仅在正文中出现" }),
    row("b", { desc: "MCP 指南的摘要", score: 95, time: "2026-03-24T00:21:00+08:00" }),
  ]);
  assert.deepEqual(ids(read(feed, "/pool", { q: "ｍｃｐ 指南" })), ["b", "a"]);
  assert.deepEqual(ids(read(feed, "/pool", { q: "ｍｃｐ 指南", tab: "relevance" })), ["a", "b"]);
  assert.deepEqual(ids(read(feed, "/pool", { q: "仅在正文" })), []);
  assert.deepEqual(ids(read(feed, "/pool", { q: "仅在正文", tab: "relevance" })), ["a"]);
  assert.equal(read(feed, "/pool", { q: ".*" }).total, 0);
  assert.equal(read(feed, "/items/a").body.original, "<p>&lt;img src=x onerror=x&gt; &amp; 示例</p><p>仅在正文中出现</p>");
  const stars = read(feed, "/items/availability", { ids: "a,b,missing" });
  assert.equal(stars.a.status, "public");
  assert.equal(stars.b.status, "summary-only");
  assert.deepEqual(stars.missing, { status: "unavailable" });
});

test("merged articles keep resolvable source links, including after starring", () => {
  const feed = makeFeed([row("report", { refs: [
    ["同网址", "https://example.org/report"], ["第二来源", "https://example.net/article"],
    ["重复", "https://example.net/article"], ["非法网址", "javascript:alert(1)"],
  ] })]);
  const { group } = read(feed, "/items/report");
  assert.equal(group.reportCount, 2);
  assert.equal(group.additionalSourceCount, 1);
  const { reports } = read(feed, "/groups/" + group.factId + "/reports");
  const second = reports[1];
  assert.equal(second.source.name, "第二来源");
  assert.equal(read(feed, "/items/" + second.id).links.original, second.originalUrl);
  assert.equal(read(feed, "/items/availability", { ids: second.id })[second.id].sourceName, "第二来源");
  assert.equal(read(feed, "/pool").total, 1);
});

test("topic filters use the AIHOT vocabulary while retaining personal channels", () => {
  const feed = makeFeed([
    row("a", { kind: "论文", title: "OpenAI 公开智能体推理实验", tags: ["智能体"], sections: ["AI", "科学"] }),
    row("b", { kind: "模型", title: "第三方复现 GPT-5", tags: ["智能体"], score: 42 }),
    row("c", { kind: "文章", title: "手绘笔记", score: 46, channel: "学习", sections: ["学习"] }),
  ], { summary: { daily: [{ channel: "学习", uid: "c" }] } });
  const listing = read(feed, "/topics").topics;
  assert.ok(listing.some(t => t.slug === "openai" && t.total === 1));
  const topic = read(feed, "/topics/agent");
  assert.deepEqual([topic.topic.total, topic.topic.poolTotal], [1, 2]);
  assert.deepEqual(ids(topic), ["a"]);
  assert.equal(topic.rows[0].anchorAt, topic.items[0].timelineAt);
  assert.equal(read(feed, "/topics/agent/activity").events.length, 2);
  assert.equal(read(feed, "/pool").tagTopics.Agent, "agent");
  assert.deepEqual(ids(read(feed, "/pool", { tag: "科学" })), ["a"]);
  assert.deepEqual(ids(read(feed, "/pool", { category: "tip" })), ["c"]);
  assert.deepEqual(read(feed, "/timeline", { category: "tip" }).cards, []);
  assert.ok(read(feed, "/search/suggestions").topics.some(t => t.slug === "openai"));
});

test("timeline and suggestions link to actual multi-source events", () => {
  const rows = [1, 2, 3].flatMap(n => ["a", "b"].map(s => row(s + n, {
    title: "科技公司公开年度报告第" + n + "期", source: "测试来源" + s,
  })));
  const feed = makeFeed(rows, { asOf: at });
  const hot = read(feed, "/timeline").hot;
  assert.equal(hot.length, 3);
  const first = hot[0];
  assert.equal(read(feed, "/items/" + first.itemId).story.publicId, first.storyPublicId);
  assert.equal(read(feed, "/search/suggestions").hot[0].to, "/story/" + first.storyPublicId);
});

test("invalid rows, empty archives and unknown paths stay local and well-defined", () => {
  const feed = makeFeed([null, row("a", { time: "bad" }), row("b", { url: "file:///private" }), row("c", { url: "https://name:secret@example.test/" })]);
  assert.equal(read(feed, "/pool").total, 0);
  assert.deepEqual(read(feed, "/timeline").cards, []);
  assert.equal(read(feed, "/stats").dailies, 0);
  for (const path of ["/items/missing", "/items/b", "/topics/missing", "/other"]) assert.equal(read(feed, path), undefined);
});

test("Chinese reading mode is optional on the pool and searches both original and translated copy", () => {
  const original = "Acme introduces a speech model with streaming inference";
  const title = "实验室公布语音模型的流式推理测试";
  const source = row("en", { title: original, kind: "模型", desc: "First token latency from a controlled experiment." });
  const feed = makeFeed([source,
    row("plain", { title: "Raw English news", desc: "An untranslated development.", score: 100 }),
    row("meta", { title: "Another newsletter", desc: "原媒体 · 新闻索引" }),
    row("ja", { title: "人工知能モデルを発表しました", desc: "" }),
  ], {}, { en: { title, summary: "对比不同设备发出首个音节的时间。", sourceTitle: original } });
  assert.equal(read(feed, "/pool").total, 4);
  assert.deepEqual(ids(read(feed, "/pool", { lang: "zh" })), ["en"]);
  for (const q of ["Acme", "语音模型", "controlled experiment", "不同设备"]) {
    assert.deepEqual(ids(read(feed, "/pool", { q, lang: "zh" })), ["en"]);
  }
  assert.deepEqual(read(feed, "/timeline").cards.map(c => c.item.id), ["en"]);
  const detail = read(feed, "/items/en");
  assert.equal(detail.title, title);
  assert.equal(detail.originalTitle, original);
  assert.equal(detail.links.original, source.url);
  assert.equal(source.title, original);
});

test("home prioritizes primary coverage and links duplicate reports but keeps a distinct release", () => {
  const feed = makeFeed([
    row("release", { title: "实验室发布 GPT-6.2 新模型", score: 64, source: "模型实验室", url: "https://openai.com/research/demo" }),
    row("second", { title: "GPT-6.2 正式上线，推理能力升级", score: 91, source: "科技观察" }),
    row("older", { title: "同日推出 GPT-6.1 模型", score: 89, source: "旧版跟踪" }),
    row("price", { title: "GPT-6.2 API 降价，每百万Token输入2元、输出8元", score: 79, source: "价格观察" }),
  ]);
  const home = read(feed, "/timeline").cards;
  assert.deepEqual(home.map(c => c.item.id).sort(), ["older", "price", "release"]);
  assert.equal(read(feed, "/pool").total, 4);
  assert.match(read(feed, "/items/release").reason, /科技观察/);
  assert.match(read(feed, "/items/price").reason, /4 倍/);
  const group = read(feed, "/groups/release/reports");
  assert.deepEqual(group.reports.map(r => r.id).sort(), ["release", "second"]);
  assert.equal(read(feed, "/items/second").selected, false);
});

test("high scores do not override promotion, directory, roundup and board exclusions", () => {
  const junk = [
    { title: "新闻评选年度风光公司，AI 企业占比创新高" },
    { title: "青禾培训与考试平台 1.0.0 正式发布", kind: "项目" },
    { title: "AI一键生成3D酷炫网页，用WorkBuddy就行" },
    { title: "派早报：开源模型上线" },
    { title: "AI 推理项目周榜更新", trend: { rank: 1 } },
    { title: "AI 推理项目累计星数排行榜", starboard: { rank: 1 } },
    { title: "该模型是图像转文本的开源模型", kind: "模型", source: "模型目录" },
    { title: "开源训练项目发布", kind: "项目", sections: ["GitHub"] },
    { title: "证券交易所今日发布行业数据", sections: ["股票"] },
  ];
  const feed = makeFeed(junk.map((data, i) => row("noise" + i, { ...data, score: 100 })), {
    sources: [{ name: "模型目录", mode: "hub" }], summary: { daily: [{ uid: "noise1" }] },
  });
  assert.deepEqual(read(feed, "/timeline").cards, []);
  assert.equal(read(feed, "/pool").total, junk.length);
});

test("daily selections enforce both category and publisher limits", () => {
  const kinds = ["模型", "项目", "新闻", "论文"];
  const rows = Array.from({ length: 48 }, (_, i) => row("candidate" + i, {
    title: "人工智能实验室第 " + i + " 项推理实验完成",
    source: "测试源 " + i % 9, kind: kinds[i % kinds.length], score: 90 - i % 10,
  }));
  const cards = read(makeFeed(rows), "/timeline").cards;
  assert.equal(cards.length, 12);
  assert.ok(cards.filter(c => c.item.category === "paper").length <= 3);
  for (const group of Object.values(Object.groupBy(cards, c => c.item.source.name))) assert.ok(group.length <= 2);
});

test("avoid attributing a launch to a comparator or repeating the summary as a reason", () => {
  const feed = makeFeed([
    row("compare", { title: "研究院开源 Xing4.1-Flash，大模型推理速度超 DeepSeek-V4", desc: "训练过程使用 8192 张芯片，公布了推理测试结果。" }),
    row("measure", { title: "研究团队将 Qwen3.5 重复作答率从 86.6% 降至 2.1%" }),
    row("paper", { title: "知识蒸馏如何改善语言模型的推理能力", kind: "论文", source: "论文索引", desc: "Knowledge distillation on MMLU and general transfer." }),
  ]);
  assert.equal(read(feed, "/items/compare").reason, null);
  assert.match(read(feed, "/items/measure").reason, /下降 84\.5 个百分点/);
  assert.match(read(feed, "/items/paper").reason, /知识蒸馏.*MMLU/);
});
