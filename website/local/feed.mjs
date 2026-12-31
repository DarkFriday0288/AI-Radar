// AI-Radar items.json -> AIHOT's first-party /api/site reading contracts.
// Build one index per snapshot. Only the explicit view models below cross the HTTP boundary.
import { createHash } from "node:crypto";
import pack from "../industry/topics.json" with { type: "json" };
import { ENTITIES, PUBLISHER_DOMAINS, TOPIC_IDENTITIES } from "../industry/taxonomy.ts";
import { parsePoolTab } from "../packages/contracts/src/pool-filters.ts";
import { ARTICLE_ID_PATTERN, isCategoryKey, isChannelKey } from "../packages/contracts/src/taxonomy.ts";
import { beijingDate } from "../packages/contracts/src/time.ts";
import { hotStrip, populateEditions, storyFor } from "./editions.mjs";
import { chineseCopy } from "./chinese.mjs";
import { addHistories, seriesTopics } from "./topic-history.mjs";

const DAY = 86400000;
const text = s => typeof s === "string" ? s.trim() : "";
const strings = a => Array.isArray(a) ? a.map(text).filter(Boolean) : [];
const norm = s => s.normalize("NFKC").toLowerCase();
const iso = s => Number.isFinite(Date.parse(s)) ? new Date(s).toISOString() : null;
const hash = s => createHash("sha256").update(s).digest("hex").slice(0, 16);
function bound(s, max, fallback = 1) {
  const n = Number.parseInt(s, 10);
  return Number.isFinite(n) ? Math.min(max, Math.max(1, n)) : fallback;
}
const within = (host, domain) => host === domain || host.endsWith("." + domain);
const count = a => Object.fromEntries(Object.entries(Object.groupBy(a, s => s)).map(([k, v]) => [k, v.length]));

function original(value) {
  const url = URL.parse(text(value));
  return url && ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url : null;
}

const radarTags = new Map([
  ["智能体", "Agent"], ["推理部署", "部署/工程"], ["AI 编程", "编码"], ["检索文档", "RAG"],
  ["机器人", "具身智能"], ["评测安全", "评测/基准"], ["模型训练", "数据/训练"],
]);
const categoryTag = {
  "ai-models": "模型发布", "ai-products": "产品更新", industry: "行业动态",
  paper: "论文/研究", tip: "教程/实践", opinion: "大佬观点",
};

function categoryOf(raw) {
  if (isCategoryKey(raw.category)) return raw.category;
  if (/监管|提案|政策|法案|并购|诉讼|起诉|股权|收购|融资|禁令|侵权|版权争议/.test(raw.title)) return "industry";
  if (raw.kind === "论文" || /论文|新研究|研究团队|研究人员|研究称|提出.{0,40}(?:框架|方法|物理理解)|基准发布|等将.{1,20}率从/.test(raw.title)) return "paper";
  if (raw.kind === "模型") return "ai-models";
  if (model.test(raw.title) && (launch.test(raw.title) || pricing.test(raw.title)) && !/发布.{0,10}(?:芯片|显卡|GPU|服务器)/i.test(raw.title)) return "ai-models";
  if (/发布.{0,10}(?:芯片|显卡|GPU|服务器)/i.test(raw.title)) return "ai-products";
  if (/(?:发布|推出|开源).{0,44}(?:模型|大语言模型)|\b(?:releases?|launches?|introduces?|unveils?)\b.{1,60}\b(?:models?|LLMs?)\b/i.test(raw.title)) return "ai-models";
  if (raw.kind === "项目" || raw.kind === "产品") return "ai-products";
  if (raw.kind === "观点" || /访谈|观点|社论|评论[：:]|\b(opinion|interview)\b/i.test(raw.title)) return "opinion";
  if (raw.channel === "学习" || /教程|指南|实践|实战|入门|\b(how to|tutorial|guide|step by step|walkthrough)\b/i.test(raw.title)) return "tip";
  if (raw.channel === "产品设计") return "ai-products";
  return "industry";
}

// Keep the collector's channel memberships, then add the pack's more granular field chips.
const signals = [
  ["Agent", /\bagents?\b|agentic|智能体/i], ["编码", /\b(coding|codex|claude code|copilot)\b|编程/i],
  ["推理", /\breasoning\b|推理能力/i], ["图像生成", /文生图|图像生成|image generation/i],
  ["视频", /视频|\bvideos?\b/i], ["语音", /语音|音频|\b(audio|voice|speech)\b/i],
  ["端侧", /端侧|本地运行|\bon.device\b/i], ["开源生态", /开源|\bopen.source\b/i],
  ["安全/对齐", /安全|对齐|\b(safety|alignment|security)\b/i], ["MCP/工具调用", /\bmcp\b|工具调用/i],
  ["RAG", /\brag\b|检索增强/i], ["搜索", /搜索|深度研究|\bsearch\b/i],
  ["政策/监管", /政策|监管|\b(regulation|policy)\b/i], ["现象/趋势", /趋势|\btrends?\b/i],
];
const topics = [...pack.topics, ...seriesTopics].map(t => {
  const entity = ENTITIES[t.entityId];
  const terms = [...new Set([...(t.titleTerms ?? entity?.aliases ?? []), ...(TOPIC_IDENTITIES[t.slug] ?? [])])];
  if (t.slug === "kling") terms.push("Kling", "可靈");
  // Do not match "Meta" in "metadata", but allow versions like GPT-5 and Qwen3.
  const match = terms.length ? new RegExp("(?<![a-z])(?:" + terms.map(RegExp.escape).join("|") + ")(?![a-z])", "i") : null;
  return { ...t, terms, match, chip: entity?.displayTag ?? entity?.name ?? t.name };
});
const topicByTag = new Map(topics.flatMap(t => [t.chip, ...(t.tags ?? [])].map(tag => [tag, t.slug])));

// Brand names can also be mathematical terms, unrelated company names, or parts of model names.
function headlineMatches(topic, headline, paper) {
  if (!topic.match?.test(headline)) return false;
  switch (topic.slug) {
    case "jingdong": return /京东(?!方)|JoyAI/i.test(headline);
    case "kling": return /可灵|可靈|\bKling\b/i.test(headline);
    case "minimax": return !paper || /MiniMax|海螺|[Mm]inimax[- ]?[Mm]\d/.test(headline);
    case "cohere": return !paper || /Cohere( Labs)?\b|Command[- ]R/.test(headline);
    case "cognition": return /\bDevin\b|\bCognition (?:AI|Labs)\b|^Cognition\b/i.test(headline) || /\bCognition\b/.test(headline) && !paper;
    case "meta": return !paper || /\bMeta (?:AI|Platforms|Research)\b|\bLlama\b/i.test(headline);
    default: return true;
  }
}

function tagsFor(raw, category, publisher) {
  const tags = new Set(strings(raw.tags).filter(t => t !== "综合动态").map(t => radarTags.get(t) ?? t));
  for (const section of [...strings(raw.sections), text(raw.channel)]) if (section && section !== "AI") tags.add(section);
  const headline = text(raw.title);
  for (const t of topics) {
    if ((publisher && t.entityId === publisher) || headlineMatches(t, headline, raw.kind === "论文")) tags.add(t.chip);
  }
  if (raw.kind === "项目") tags.add("开源/仓库");
  for (const [tag, re] of signals) if (re.test(headline)) tags.add(tag);
  tags.add(categoryTag[category]);
  if (raw.sections?.includes("AI")) tags.add("AI");
  return [...tags];
}

function indexTopics(items, freshness) {
  const bySlug = new Map(topics.map(t => [t.slug, { ...t, pool: [], picks: [] }]));
  const links = new Map();
  for (const item of items) {
    const slugs = new Set(item.tags.map(tag => topicByTag.get(tag)).filter(Boolean));
    links.set(item.id, [...slugs]);
    for (const slug of slugs) {
      const t = bySlug.get(slug);
      t.pool.push(item);
      if (item.selected) t.picks.push(item);
    }
  }
  addHistories(bySlug, freshness);
  const topicLinks = item => (links.get(item.id) ?? []).map(slug => ({ slug, name: bySlug.get(slug).name }));
  const tagTopics = rows => Object.fromEntries(rows.flatMap(item =>
    item.tags.flatMap(tag => {
      const slug = topicByTag.get(tag);
      return bySlug.get(slug)?.pool.length ? [[tag, slug]] : [];
    })));
  return { bySlug, topicLinks, tagTopics };
}

// Metadata such as "原媒体 · 路透社" is not Chinese reading material.
const han = value => !/[\u3040-\u30ff]/u.test(value) && /\p{Script=Han}.*\p{Script=Han}.*\p{Script=Han}/su.test(value);
const prose = item => /^(?:原媒体\s*·|\d+ 分 · \d+ 条评论|★ )/.test(item.summary) ? "" : text(item.summary);
const readable = item => han(item.title + prose(item));
const aiSubject = /(?<![a-z])(?:ai|llms?|gpt|chatgpt|openai|claude|codex|anthropic|deepmind|gemini|grok|llama|qwen|deepseek|copilot|mcp|rag|vllm|pytorch|ollama|agentic|agents?|gpu|nvidia|mistral|openclaw|transformers?)(?![a-z])|人工智能|大模型|语言模型|多模态|深度学习|机器学习|计算机视觉|智能体|生成式|模型训练|神经网络|自动驾驶|具身智能|机器人|英伟达|豆包|千问|智谱|深度求索|通义|阶跃星辰|混元|文生图|文生视频|端侧模型|强化学习|模型推理/i;
const aiResearch = /(?:语音|图像|视觉|基础|多模态|生成|推理|开源)模型|模型权重|(?:视频|图像|文本|语音)生成|视觉理解|注意力机制|多智能体|向量检索|机器翻译|扩散模型|具身|神经元|上下文窗口|知识图谱|世界模型|推荐系统|模型蒸馏|\b(?:machine learning|language models?|artificial intelligence|deep learning|computer vision|neural networks?|speech models?|multimodal|diffusion|embeddings?|robotics|fine.tuning|reasoning models?)\b/i;
const noise = /征稿|招募|招聘|抽奖|报名|广告位|限时福利|优惠券|加群|带货|涨停|股价|短线|每日早报|每日速览|今日要闻|周报汇总|一周回顾|收藏必备|震惊|炸裂|杀疯了|颠覆一切|爆肝|全网最全|[！!]{2}|call for papers|jobs? board|ciflow\/|nightly[-/]|click here|giveaway|sponsored post|weekly roundup/i;
const model = /(?<![a-z])(?:gpt|gemini|claude|deepseek|qwen|llama|grok|glm|kimi|mistral|千问|minicpm|xing)(?:[ -](?:opus|sonnet|haiku|image|audio|o))?[\s-]*[vrk]?\d+(?:\.\d+)*o?(?:[ -](?:pro|flash|mini|nano|max|lite|turbo))?/i;
const launch = /发布|上线|推出|开源|开放权重|\b(?:introduc(?:es?|ing)|unveils?|release[sd]?|launch(?:es|ed)?|open.source[sd]?)\b/i;
const pricing = /降价|涨价|下调.{0,6}价格|计费|定价|收费|价格|\b(?:pricing|prices?|cheaper)\b/i;
const available = /开源|开放权重|公开权重|开放模型权重|开放源代码|open[ -](?:source|weights?)/i;
const experiment = /实验|消融|测试|评测|基准|对照|对比|benchmark|ablation|evaluat/i;
const material = /参数|上下文|推理|训练|部署|数据集|算力|芯片|融资|收购|投资|财报|监管|法案|提案|诉讼|许可|漏洞|标准|合规|安全|风险|开源|下架|下线|暂停|泄露|召回|并购|扩产|签约|协议|升级|新功能|吞吐|延迟|准确率|错误率|降低|缩短|首次|提出|新增|实测|funding|acqui[rs]|regulat|policy|throughput|latency|accuracy|deploy|dataset|inference|training/i;
const benchmark = /(?:SWE[- ]?bench(?: Verified)?|GPQA(?: Diamond)?|MMLU(?:-Pro)?|HumanEval|GSM8K|AIME(?: 20\d\d)?|LiveCodeBench|MMMU|ImageNet|LongBench|ARC-AGI(?:-\d)?)/i;
const measure = /(?:[$¥￥]\s?\d[\d,.]*|\d[\d,.]*\s?(?:%|％|倍|亿?美元|亿元|元|万亿|万条|万个|小时|毫秒|秒|万字|万张|万次|亿参数|万参数|[kmgt]b|ms|tokens?|[kmgb]\b))/i;
const methods = [
  ["知识蒸馏", /蒸馏|distillation/i], ["量化", /量化|quantization/i],
  ["强化学习", /强化学习|reinforcement learning|GRPO/i], ["检索增强", /检索增强|\bRAG\b|retrieval.augmented/i],
  ["微调", /微调|fine.tun|LoRA\b/i], ["稀疏注意力", /稀疏注意力|sparse attention/i],
  ["混合专家", /混合专家|mixture.of.experts|\bMoE\b/i], ["推测解码", /推测解码|投机解码|speculative decoding/i],
  ["多智能体协作", /多智能体|multi.agent/i], ["长上下文", /长上下文|long.context/i],
];

function evidence(item) {
  const body = [item.title, prose(item), item.originalTitle, text(item.raw.desc)].join(" ");
  const method = methods.find(([, re]) => re.test(body))?.[0];
  const test = body.match(benchmark)?.[0];
  const metric = body.match(measure)?.[0];
  const price = pricing.test(body), open = available.test(body), release = launch.test(body);
  const substance = material.test(body) || experiment.test(body) || !!(method || price || open || release || test);
  return { method, test, metric, price, open, substance };
}

// Only add information beyond the headline and summary. A version mentioned in
// a comparison is not necessarily the subject. Never infer the publisher from it.
function selectReason(item, facts, reports) {
  const body = item.title + "。" + prose(item);
  const change = body.match(/(准确率|召回率|错误率|重复作答率|成功率|通过率|命中率|误报率|覆盖率|识别率)\s*(?:从|由)\s*(\d+(?:\.\d+)?)\s*[%％]\s*(?:上升|提升|提高|降|下降|降低|增|升)(?:至|到)\s*(\d+(?:\.\d+)?)\s*[%％]/);
  if (change && !body.includes("个百分点")) {
    const delta = +(+change[3] - +change[2]).toFixed(3);
    if (delta && +change[3] <= 100 && +change[2] <= 100)
      return "按文中数据折算，" + change[1] + (delta > 0 ? "提高 " : "下降 ") + Math.abs(delta) + " 个百分点。";
  }
  const tariff = body.match(/每百万\s*tokens?\s*输入\s*(\d+(?:\.\d+)?)\s*(元|美元)[、，,]\s*输出\s*(\d+(?:\.\d+)?)\s*\2/i);
  if (tariff) {
    const multiple = +tariff[3] / +tariff[1];
    if (Number.isInteger(multiple) && multiple > 1 && multiple <= 100)
      return "按公布的单价，同样数量的 token，输出费用是输入的 " + multiple + " 倍。";
  }
  const other = [...new Set(reports.map(r => r.source.name).filter(name => name !== item.source.name && !/新闻索引|Google 新闻/.test(name)))];
  if (other.length) return "另有" + other.slice(0, 2).join("、") + (other.length > 2 ? "等 " + other.length + " 家来源" : "") + "的报道可供对照。";
  if (item.category === "paper" && facts.method && facts.test && text(item.raw.desc).includes(facts.test) && !body.includes(facts.test))
    return "这篇论文讨论" + facts.method + "，原始摘要还列出了 " + facts.test + " 评测。";
  const license = text(item.raw.desc).match(/\b(?:Apache[- ]2\.0|MIT License|CC BY(?:-NC)? 4\.0|GPLv3)\b/i)?.[0];
  if (facts.open && license && !body.includes(license)) return "原文还提到 " + license + "，商用或再分发时需核对许可范围。";
  return null;
}

function classify(raw, source, host) {
  const publisher = PUBLISHER_DOMAINS.find(p => p.domains.some(d => within(host, d)))?.entityId;
  const firstParty = !!publisher || ["实验室与厂商", "政策与标准", "模型与数据"].includes(source?.group)
    || ["release", "arxiv", "hub", "anthropic", "deepseek"].includes(source?.mode)
    || within(host, "arxiv.org") || within(host, "github.com");
  const channel = within(host, "x.com") || within(host, "twitter.com") ? "x" : "news";
  const category = categoryOf(raw);
  return { firstParty, channel, category, tags: tagsFor(raw, category, publisher) };
}

// Radar has already merged matching URLs and titles. Only distinct original URLs
// supply additional reports. Each gets a stable item link without doubling pool counts.
function indexReports(items) {
  const groups = new Map(), alternates = new Map();
  for (const item of items) {
    if (!Array.isArray(item.raw.refs)) continue;
    const reports = [item], seen = new Set([item.links.original]);
    for (const ref of item.raw.refs) {
      if (!Array.isArray(ref)) continue;
      const name = text(ref[0]), url = original(ref[1])?.href;
      if (!name || !url || seen.has(url)) continue;
      seen.add(url);
      const id = "ref_" + hash(item.id + "|" + url);
      const alt = { id, source: { name }, links: { original: url }, parent: item };
      alternates.set(id, alt);
      reports.push(alt);
    }
    if (reports.length > 1) {
      const additionalSourceCount = new Set(reports.map(r => r.source.name)).size - 1;
      const group = { factId: item.id, additionalSourceCount, reportCount: reports.length, memberIds: [item.id] };
      groups.set(item.id, { group, reports: reports.map(({ id, source, links }) =>
        ({ id, source, originalUrl: links.original, title: item.title, timelineAt: item.timelineAt })) });
    }
  }
  return { groups, alternates };
}

const reject = /赞助内容|限时抢购|扫码(?:关注|进群|领取)|免费领取|优惠码|每日精选|今日精选|评选|年度风光|一键生成|用.{1,22}就行|考试平台|培训平台|免费试用|助力.{0,20}转型|高质量发展|加速.{1,20}落地|全新赋能|^.{0,12}(?:早报|晚报|日报|周报|周刊|晨报|快讯合集|8点1氪)|(?:AI|人工智能|论文|科技|行业|本周|每日)\s*(?:资讯|新闻|动态|热点)?\s*(?:合集|盘点|速览)|daily digest|weekly newsletter|github trending|GitHub\s*(?:热榜|周榜|总榜)/i;
const fluff = /连夜卸载|蠢货|废如话|暴涨|疯涨|杀手锏|震撼来袭|题材股|板块走高|ETF|首发评测送|建议收藏|神仙工具|开箱即赢|模型或数据集|^该(?:模型|数据集|工具|应用|项目)(?:是|为|包含)|^文章(?:介绍|探讨)|^做了(?:一?个|一款)|^写了(?:一?个|一款)|^分享(?:一下|一款)|^自荐|^大佬们/i;
const perCategory = { "ai-models": 4, "ai-products": 4, industry: 5, paper: 3, tip: 2, opinion: 1 };
const groupKey = s => norm(s).replace(/[^\p{L}\p{N}.]/gu, "");

function candidate(item, feed, digest) {
  const { raw, title, score, source, category } = item;
  const meta = feed.sources.get(source.name);
  const channels = strings(raw.sections);
  const primary = channels.length ? channels.includes("AI") : !raw.channel || raw.channel === "AI";
  const headlines = title + " " + text(item.originalTitle);
  // The hub listing contains model IDs, pipeline tags and likes only. It is not a release note.
  if (raw.trend || raw.starboard || ["trending", "starboard", "ghactivity", "hub"].includes(meta?.mode)
    || channels.length === 1 && channels[0] === "GitHub" && meta?.mode !== "release"
    || !han(title) || noise.test(headlines) || reject.test(headlines) || fluff.test(headlines) || meta?.status === "paused"
    || reject.test(prose(item).slice(0, 90)) || title.length < 6 || title.length > 130
    || /^(?:\d+ 分 · \d+ 条评论|无标题|原文链接|点击查看|暂无标题|https?:\/\/|[\w.-]+\/[\w.-]+$)/i.test(title)
    || item.timelineAt > feed.freshness) return;

  const facts = evidence(item);
  const official = feed.firstParty.has(item.id);
  const named = aiSubject.test(headlines) || aiResearch.test(headlines);
  const depth = prose(item).length;
  const indirect = ["newsrss", "index", "gdelt", "hn", "telegram", "mastodon", "bluesky"].includes(meta?.mode);
  const press = !indirect && !official && /机器之心|量子位|新智元|InfoQ|极客公园|MIT Technology Review|Reuters|财新|新华社|The Verge|TechCrunch|IT之家/i.test(source.name);
  // A personal or regional feed can carry a genuine AI announcement. A generic
  // company name or a high personal-interest score alone cannot earn a place.
  if (!primary && (!named || !facts.substance || !depth)) return;
  if (!named) {
    const context = prose(item) + " " + text(raw.desc);
    if ((!official && !["paper", "ai-models"].includes(category))
      || !(facts.method || facts.test || aiResearch.test(context) || aiSubject.test(context))) return;
  }
  if (!facts.substance && !facts.metric && !official && depth < 28) return;
  if (raw.kind === "项目" && !official && !facts.substance && !facts.method && !facts.test) return;
  if (indirect && depth < 12 && !model.test(headlines) && !facts.metric && !digest.has(item.id)) return;

  const reports = feed.groups.get(item.id)?.reports.slice() ?? [{
    id: item.id, title, source, timelineAt: item.timelineAt, originalUrl: item.links.original,
  }];
  const key = groupKey(title.replace(/正式|重磅|最新|官宣|刚刚|快讯/g, "").replace(/推出|上线|公布/g, "发布"));
  const grams = new Set(Array.from({ length: key.length - 2 }, (_, i) => key.slice(i, i + 3)));
  const version = /超过|超越|超\s?[a-z]|对标|相比|比肩|对比|媲美|优于|领先|跑出|调用|接入|搭载|vs\.?/i.test(headlines) ? "" : groupKey(headlines.match(model)?.[0] ?? "");
  const action = /降价|下调价格/i.test(headlines) ? "cut" : /涨价|上调价格/i.test(headlines) ? "raise"
    : launch.test(headlines) ? "launch" : pricing.test(headlines) ? "price" : "";
  const numbers = (key.match(/\d+(?:\.\d+)*/g) ?? []).join("/");
  const quality = (item.reason ? 11 : 0)
    + (score ?? 45) * .45 + (primary ? 10 : 0) + (named ? 5 : 0)
    + (official ? 16 : press ? 7 : indirect ? -9 : 0) + (depth >= 25 ? 7 : depth ? 3 : -4)
    + (facts.substance ? 8 : 0) + (facts.method || facts.test ? 6 : 0) + (facts.metric ? 5 : 0)
    + (facts.open || facts.price ? 4 : 0) + (digest.has(item.id) ? 3 : 0)
    + (reports.length > 1 ? 5 : 0) - (title.length > 82 ? 6 : 0)
    + (/提出|首次|突破|对照实验|新研究|权重|降价|调价|收购|提案|法案|基准测试|发布.{0,26}模型/.test(title) ? 8 : 0)
    - (/写了个|我给|我做|实在|太强|手把手|最好用|有点多|AI时代|淘金|爆火|风口|年终|如何|几大预测/.test(title) ? 8 : 0);
  if (quality < 48) return;
  // Apply translation uncertainty and publication quality to ranking, not to eligibility.
  const rank = quality - (item.machine ? 17 : 0)
    + (model.test(title) && launch.test(title) ? 15 : 0)
    - (/^(?:DEV ·|Product Hunt|V2EX|Hacker News)/i.test(source.name) ? 10 : 0);
  return { item, facts, primary, quality: rank, key, grams, version, action, numbers, digest: digest.get(item.id), reports };
}

function sameNews(a, b) {
  if (a.key === b.key || a.digest != null && a.digest === b.digest) return true;
  if (a.action && b.action && a.action !== b.action) return false;
  if (a.version && b.version && a.version !== b.version) return false;
  if (a.version && a.version === b.version && a.action === b.action && a.action &&
      a.item.category !== "paper" && b.item.category !== "paper") return true;
  if (a.numbers && b.numbers && a.numbers !== b.numbers) return false;
  const [small, large] = a.grams.size <= b.grams.size ? [a.grams, b.grams] : [b.grams, a.grams];
  if (small.size < 6) return false;
  let common = 0;
  for (const gram of small) if (large.has(gram)) common++;
  return common >= small.size * .72 && common >= large.size * .5;
}

function curate(feed) {
  const digest = new Map();
  for (const story of feed.status.digest?.stories ?? []) {
    if (story.ids?.length > 1) for (const id of story.ids) digest.set(id, story.ids[0]);
  }
  const days = Map.groupBy(feed.items, i => beijingDate(i.timelineAt));
  const picks = new Set();
  for (const daily of days.values()) {
    const ranked = daily.map(item => candidate(item, feed, digest)).filter(Boolean)
      .sort((a, b) => b.quality - a.quality || b.item.score - a.item.score);
    const chosen = [], sources = new Map(), categories = new Map(), reasons = new Set();
    let secondary = 0;
    // Start with different publishers. A second report needs a different event.
    for (const sourceCap of [1, 2]) {
      for (const entry of ranked) {
        const { item, primary } = entry;
        const source = item.source.name, kind = item.category;
        if (chosen.length >= 12) break;
        if (picks.has(item.id) || (sources.get(source) ?? 0) >= sourceCap
          || (categories.get(kind) ?? 0) >= perCategory[kind] || (!primary && secondary >= 2)
          || chosen.some(other => sameNews(entry, other))) continue;
        chosen.push(entry);
        picks.add(item.id);
        sources.set(source, (sources.get(source) ?? 0) + 1);
        categories.set(kind, (categories.get(kind) ?? 0) + 1);
        if (!primary) secondary++;
      }
    }
    // Attach suppressed coverage to its selected headline. The original records
    // remain individually searchable in 全部 and keep their own permalinks.
    for (const entry of ranked) {
      if (picks.has(entry.item.id)) continue;
      const lead = chosen.find(other => sameNews(entry, other));
      if (lead) lead.reports.push(...entry.reports);
    }
    for (const { item, facts, reports } of chosen) {
      const unique = [...new Map(reports.map(r => [r.originalUrl, r])).values()];
      if (unique.length > 1) {
        const additionalSourceCount = new Set(unique.map(r => r.source.name)).size - 1;
        const group = { factId: item.id, additionalSourceCount, reportCount: unique.length, memberIds: [item.id] };
        feed.groups.set(item.id, { group, reports: unique });
      }
      item.selected = true;
      const reason = item.reason || selectReason(item, facts, unique);
      if (reason && !reasons.has(reason)) {
        item.reason = reason;
        reasons.add(reason);
      }
    }
  }
  return picks;
}

export function makeFeed(rawItems = [], status = {}, translations = {}) {
  const sources = new Map((status.sources ?? []).filter(s => s?.name).map(s => [s.name, s]));
  const leads = new Set((status.summary?.daily ?? []).map(r => r.uid));
  const firstParty = new Set(), byId = new Map();
  for (const raw of rawItems) {
    const url = original(raw?.url), at = iso(raw?.time);
    if (!url || !text(raw?.title) || !at) continue;
    const id = ARTICLE_ID_PATTERN.test(text(raw.uid)) ? text(raw.uid) : hash(url.href);
    if (byId.has(id)) continue;
    const name = text(raw.source) || url.hostname;
    const copy = chineseCopy(raw, translations[raw.uid]);
    const info = classify(raw, sources.get(name), url.hostname);
    if (info.firstParty) firstParty.add(id);
    const score = Number.isFinite(raw.score) ? Math.min(100, Math.max(0, Math.round(raw.score))) : null;
    // Old snapshots predate the channel field. Preserve their report eligibility,
    // while applying today's curation rules to every home timeline.
    const selected = !Array.isArray(raw.sections) && (score >= 70 || leads.has(id));
    byId.set(id, {
      id, title: copy.title, originalTitle: copy.originalTitle, summary: copy.summary, reason: copy.reason, machine:copy.machine,
      source: { name }, links: { original: url.href }, publishedAt: /约$/.test(raw.label) || raw.trend ? null : at,
      discoveredAt: at, timelineAt: at, category: info.category, tags: info.tags, score, selected,
      channel: info.channel, x: null, story: null, raw,
    });
  }
  const items = [...byId.values()].sort((a, b) => b.timelineAt.localeCompare(a.timelineAt) || b.id.localeCompare(a.id));
  const freshness = iso(status.asOf) ?? items[0]?.timelineAt ?? new Date().toISOString();
  const feed = { items, byId, firstParty, sources, status, freshness, asOf: freshness, ...indexReports(items) };
  feed.picks = curate(feed);
  return populateEditions(Object.assign(feed, indexTopics(items, freshness)));
}

// Explicit projection also protects new private fields added to a collector snapshot.
function card({ id, title, summary, reason, machine, source, publishedAt, timelineAt, category, tags, score, selected, channel }) {
  return { id, title, summary, reason, machine, source, publishedAt, timelineAt, category, tags, score, selected, channel, x: null };
}

function filtersFor(params) {
  const channel = params.get("channel"), category = params.get("category");
  return {
    channel: isChannelKey(channel) ? channel : "all",
    category: isCategoryKey(category) ? category : null,
    tag: text(params.get("tag")).slice(0, 80) || null,
  };
}

function matches(item, f, feed) {
  if (f.channel === "firstParty" ? !feed.firstParty.has(item.id) : f.channel !== "all" && item.channel !== f.channel) return false;
  if (f.category && f.category !== item.category) return false;
  if (f.tag && !item.tags.includes(radarTags.get(f.tag) ?? f.tag)) return false;
  if (f.minScore != null && (item.score ?? 0) < f.minScore) return false;
  return !f.fields?.length || item.tags.some(tag => f.fields.includes(topicByTag.get(tag)));
}

// Scores only break search ties, never determine whether a result is visible.
// Include cached plain text in relevance mode. This endpoint never fetches documents.
const articleText = raw => text(raw.fulltext) || text(raw.fullText);
function search(items, q, relevance) {
  const words = [...new Set(norm(q).split(/\s+/))];
  const hits = [];
  for (const item of items) {
    const title = norm([item.title, item.originalTitle, text(item.raw.title)].join(" "));
    const summary = norm([item.summary, text(item.raw.desc), text(item.raw.intro), item.source.name, ...item.tags, ...strings(item.raw.tags)].join(" "));
    const body = relevance ? norm(articleText(item.raw)) : "";
    let rank = 0;
    for (const word of words) {
      if (title.includes(word)) rank += 8;
      else if (summary.includes(word)) rank += 3;
      else if (body.includes(word)) rank++;
      else { rank = 0; break; }
    }
    if (rank) hits.push({ item, rank });
  }
  if (relevance) hits.sort((a, b) => b.rank - a.rank || b.item.score - a.item.score);
  return hits.map(hit => hit.item);
}

function pool(params, feed) {
  const q = text(params.get("q")).slice(0, 200) || null;
  const filters = { ...filtersFor(params), ...parsePoolTab(params.get("tab")), q };
  const page = bound(params.get("page"), 50);
  const scope = params.get("scope");
  const zh = params.get("lang") === "zh";
  let rows = feed.items.filter(item => {
    if (zh && !readable(item)) return false;
    const sections = strings(item.raw.sections);
    const belongs = !scope || scope === "all" || (sections.length ? sections.includes(scope) : (item.raw.channel || "AI") === scope);
    return belongs && matches(item, filters, feed);
  });
  if (q) rows = search(rows, q, filters.tab === "relevance");
  const today = beijingDate(Date.now());
  const todayCount = rows.filter(item => beijingDate(item.timelineAt) === today).length;
  const items = rows.slice((page - 1) * 40, page * 40).map(card);
  return {
    filters, items, tagTopics: feed.tagTopics(items), page, pageCount: Math.max(1, Math.min(50, Math.ceil(rows.length / 40))),
    total: rows.length, todayCount, freshness: feed.freshness,
  };
}

const rowFor = (item, feed) => ({ anchorAt: item.timelineAt, group: feed.groups.get(item.id)?.group ?? null });

function timeline(params, feed) {
  const filters = filtersFor(params);
  const cursor = params.get("cursor");
  const limit = bound(params.get("limit"), 40, 20);
  const rows = feed.items.filter(item => feed.picks.has(item.id) && matches(item, filters, feed));
  // Anchor on a stable id so a manual update inserting newer items cannot repeat the last page.
  const start = cursor ? rows.findIndex(i => i.id === cursor) + 1 : 0;
  const cards = rows.slice(start, start + limit).map(item => ({ key: item.id, ...rowFor(item, feed), item: card(item) }));
  const nextCursor = start + limit < rows.length ? cards.at(-1).key : null;
  const unfiltered = !cursor && filters.channel === "all" && !filters.category && !filters.tag;
  return {
    filters, cards, nextCursor, hot: unfiltered ? hotStrip(feed)?.filter(h => han(h.title)) ?? null : null,
    dayCounts: count(rows.map(item => beijingDate(item.timelineAt))),
  };
}

function lookup(id, feed) {
  const alias = feed.alternates.get(id);
  const item = alias?.parent ?? feed.byId.get(id);
  if (!item) return;
  return {
    item, source: alias?.source ?? item.source, links: alias?.links ?? item.links,
    body: alias ? "" : articleText(item.raw),
  };
}

function availability(params, feed) {
  const ids = (params.get("ids") ?? "").split(",").filter(id => ARTICLE_ID_PATTERN.test(id)).slice(0, 100);
  return Object.fromEntries(ids.map(id => {
    const record = lookup(id, feed);
    return [id, record ? {
      status: record.body ? "public" : "summary-only", title: record.item.title,
      summary: record.item.summary, sourceName: record.source.name,
    } : { status: "unavailable" }];
  }));
}

function detail(id, feed) {
  const record = lookup(id, feed);
  if (!record) return;
  const { item, source, links, body } = record;
  const html = body && body.split(/\n+/).map(p =>
    "<p>" + p.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;") + "</p>").join("");
  return {
    ...card(item), id, source, links, originalTitle: item.originalTitle,
    originalExcerpt: item.originalTitle && item.id === id ? text(item.raw.desc).slice(0,520) || null : null, author: null, discoveredAt: item.discoveredAt,
    publishedDay: /日$/.test(item.raw.label) ? beijingDate(item.timelineAt) : null,
    story: storyFor(feed, item.id), relatedStories: [], daily: item.daily ?? null,
    readingMode: body ? "full" : "summary-only", outline: [], bodyLanguage: "original", hasTranslation: false,
    body: body ? { original: html, zh: null, zhKind: null, complete: true } : null,
    group: feed.groups.get(item.id)?.group ?? null, topics: feed.topicLinks(item), tagTopics: feed.tagTopics([item]),
    indexable: false, googleNoindex: true, markdownAvailable: false, mentions: [],
  };
}

// Topic histories keep a separate picks archive. Format links and feed-only topics open all their reports.
const archiveRows = t => t.history ? t.picks : t.pool;
function topicSummary(t) {
  const { slug, name, group, definition, brand, historyCard, pool } = t;
  const rows = archiveRows(t);
  const first = rows[0], since = Date.now() - 30 * DAY;
  return {
    slug, name, group, definition, brand: brand ?? null, history: historyCard, poolTotal: pool.length,
    indexable: !!historyCard || pool.length > 0, total: rows.length,
    recent: rows.filter(i => Date.parse(i.timelineAt) >= since).length,
    latest: first ? { id: first.id, title: first.title, at: first.timelineAt } : null,
  };
}

function topicPage(t, params, feed) {
  const pageSize = 20;
  const rows = archiveRows(t);
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const page = bound(params.get("page"), pageCount);
  const listed = rows.slice((page - 1) * pageSize, page * pageSize);
  const groupName = pack.groups.find(g => g.key === t.group)?.name ?? "";
  return {
    topic: { ...topicSummary(t), groupName }, history: page === 1 ? t.history : undefined, modules: {},
    items: listed.map(card), rows: listed.map(i => rowFor(i, feed)), tagTopics: feed.tagTopics(listed),
    page, pageCount, pageSize,
  };
}

function activity(t, feed) {
  const events = t.pool.map(i => ({
    id: i.id, title: i.title, date: beijingDate(i.timelineAt), source: i.source.name, more: [],
    kind: i.category === "tip" ? "guide" : i.category === "opinion" ? "opinion" : "news",
  }));
  const through = beijingDate(feed.freshness);
  return { since: events.at(-1)?.date ?? through, through, events };
}

function suggestions(listed, feed) {
  const topics = listed.map(({ name, slug, group, terms }) => ({ name, slug, group, aliases: terms }));
  // Unlike the home strip, search shows useful links even if fewer than three events are hot.
  const hot = feed.hot.entries.slice(0, 5).map(({ rank, story }) =>
    ({ rank, title: story.title, to: "/story/" + story.publicId }));
  return { topics, hot };
}

function sourceKind(mode) {
  if (["feed", "filter", "release", "arxiv", "newsrss", "index"].includes(mode)) return "rss";
  if (["anthropic", "deepseek", "aibase", "trending", "telegram"].includes(mode)) return "web_list";
  return "json_list";
}

function stats(feed) {
  const sources = feed.sources.size
    ? [...feed.sources.values()].filter(s => s.status !== "paused")
    : [...new Set(feed.items.map(i => i.source.name))].map(name => ({ name }));
  const sampleSources = sources.map(s => ({ name: text(s.name), kind: sourceKind(s.mode), heatOnly: false }));
  const latest = feed.items.filter(i => i.selected);
  const day = feed.items.filter(i => Date.parse(i.timelineAt) >= Date.now() - DAY);
  return {
    sources: sources.length, sourceKinds: count(sampleSources.map(s => s.kind)), sampleSources,
    items: feed.items.length, selected: latest.length, dailies: feed.dailies,
    day: { collected: day.length, selected: day.filter(i => i.selected).length },
    latest: latest.slice(0, 8).map(({ id, title, source }) => ({ id, title, source: source.name })),
  };
}

export function feedApi(path, params, feed) {
  if (path === "/pool") return pool(params, feed);
  if (path === "/timeline") return timeline(params, feed);
  if (path === "/items/availability") return availability(params, feed);
  if (path === "/stats") return stats(feed);
  const item = path.match(/^\/items\/([\w-]{1,80})(?:\/original)?$/);
  if (item) return detail(item[1], feed);
  const group = path.match(/^\/groups\/([\w-]{1,80})\/reports$/);
  if (group) {
    const reports = feed.groups.get(group[1])?.reports;
    if (reports) return { factId: group[1], reports };
    return;
  }
  if (path === "/topics" || path === "/search/suggestions") {
    const listed = [...feed.bySlug.values()].filter(t => t.pool.length || t.historyCard);
    return path === "/topics" ? { groups: pack.groups, topics: listed.map(topicSummary) } : suggestions(listed, feed);
  }
  const topic = path.match(/^\/topics\/([\w-]+)(\/activity)?$/);
  if (topic) {
    const t = feed.bySlug.get(topic[1]);
    if (t) return topic[2] ? activity(t, feed) : topicPage(t, params, feed);
  }
}
