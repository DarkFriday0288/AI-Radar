// Adapted from AIHOT packages/backend/src/{events/hot,reports/edition}.ts (MIT, see ../LICENSE).
// A manual update is one snapshot. Reconstruct heat from publication times in that snapshot;
// do not poll, fabricate five-minute readings, or turn the local clock into a second collection.
import { createHash } from "node:crypto";
import { beijingDate, beijingMidnight, isoWeekLabel, isoWeekRange, monthRange } from "../packages/contracts/src/time.ts";
import { CATEGORIES } from "../industry/taxonomy.ts";

const HOUR = 3600_000, DAY = 24 * HOUR;
const cache = new WeakMap();
const iso = (ms) => new Date(ms).toISOString();
const hash = (key) => createHash("sha256").update(key).digest("hex").slice(0, 16);
const firstParty = (feed, item) => !!feed.firstParty?.has(item.id);
const byTime = (a, b) => a.at - b.at || Number(a.alternate) - Number(b.alternate) || a.item.id.localeCompare(b.item.id);
const sourceKey = (item) => item.source.id || item.source.name;
const sections = new Map(CATEGORIES.map(c => [c.key, c.section]));
const commentary = new Set(CATEGORIES.filter(c => c.commentary).map(c => c.key));

// Classify the copy already provided by the feed. Keep the original item unchanged
// for search and the article page. Old snapshots without sections remain usable.
const promotion = /赞助内容|付费推广|商务合作|限时抢购|扫码(?:关注|进群|领取)|免费领取|点击领取|优惠码|优惠券|福利大放送|(?:^|【|\[)(?:广告|推广)(?:】|\]|[：:])|\b(?:sponsored (?:by|post|content)|promo code|paid promotion|advertorial)\b/i;
const noise = /征稿|招聘|抽奖|报名通道|招商|限时福利|进群|收藏必备|震惊|炸裂|杀疯了|颠覆一切|全网最全|[！!]{2}|^\s*(?:原媒体\s*·|来源[：:]|★\s*[\d,]+)|\b(?:call for papers|jobs? board|giveaway|nightly build)\b/i;
const roundup = /(?:AI|人工智能|大模型|机器学习|科技|行业|论文|每日|今日|本周|本月)\s*(?:资讯|新闻|动态|热点|要闻|论文|进展|工具)?\s*(?:早报|晚报|日报|周报|月报|周刊|简报|合集|汇总|速览|精选|盘点)|^(?:早报|晚报|周刊|日报|每日一读|读报|一周回顾)[\s:：|｜]|\b(?:daily papers|daily digest|weekly (?:roundup|digest|newsletter)|AI news roundup|github trending)\b/i;
const placeholder = /^(?:无标题|暂无标题|原文链接|点击查看(?:全文)?|阅读全文|查看详情|未命名|今日热点|AI资讯|AI新闻|AI动态|新闻快讯|快讯|untitled|no title|read more|click here|n\/a|https?:\/\/\S+|[\w.-]+\/[\w.-]+)[。.!！\s]*$/i;
const change = /发布|推出|上线|开源|开放|首次|新增|升级|更新|加入|下调|降价|调整|上调|获得|融资|收购|签署|投入|投资|批准|通过|生效|起诉|暂停|下架|终止|修复|突破|证实|发现|提出|训练|测评|实测|支持|节省|减少|降低|提高|提升|缩短|部署|落地|合作|启动|成立|公布|实现|引入|接入|扩展/;
const cleaned = text => text?.replace(/\s+/g, " ").trim() || "";
const aiSubject = /(?<![a-z])(?:ai|llms?|gpt|openai|chatgpt|claude|anthropic|gemini|grok|agent[s]?|mcp|rag|gpu|nvidia|kimi|codex|deepseek|deepmind|llama|qwen|mistral|glm|copilot|minimax|minicpm|pytorch|hugging face)(?![a-z])|人工智能|大模型|模型(?:推理|权重|训练|部署|蒸馏)|语言模型|语音模型|智能体|生成式|具身智能|机器[人狗]|机器学习|多模态|推理成本|编程助手|国产算力|英伟达|昇腾|智谱|豆包|千问|算法备案|深度学习|神经网络|自动驾驶|人工智慧|晶片適配/i;
const release = /发布|推出|上线|开源|开放权重|首发|登场|问世|\b(?:introducing|releases?|launch(?:es)?|unveils?|open[- ]sources?)\b/i;
const modelVersion = /\b(?:gpt|gemini|claude|deepseek|qwen(?:-image)?|llama|grok|mistral|glm|kimi|magi|xing|minicpm(?:-[a-z]+)?|seedance|veo)(?:[ -](?:opus|sonnet|haiku))?[\s-]*[vrk]?\d+(?:\.\d+)*(?:[ -](?:pro|flash|mini|nano|max|lite|turbo))?\b/gi;
const versionOf = text => text.match(modelVersion)?.[0]?.toLowerCase().replace(/[\s-]/g, "");
const familyOf = text => versionOf(text)?.replace(/[vrk]?\d.*$/, "");
const collection = /(?:年度|全年|年终|年度盘点).{0,18}(?:集合|合集|盘点|榜单|评选|大赏)|^(?:AIHOT\s*|派)?(?:早报|晚报|日报|周报|月报)[ ·｜|丨:：]|^\d+ 分 · \d+ 条评论|(?:[；;][^；;]{8,}){2}|疯话|限免来了|王炸|封神|怒斥.{0,15}垃圾/i;

function chinese(text) {
  const han = text.match(/\p{Script=Han}/gu)?.length ?? 0;
  return han >= 4 && han * 6 >= text.length && !/[\u3040-\u30ff]/u.test(text);
}

function firstSentence(text) {
  const line = text.match(/^[^。！？\n]{8,90}(?:[。！？]|$)/u)?.[0];
  return line && !/[.…]{2,}$|…$/.test(line) ? line : "";
}

function editorialCopy(item) {
  const scope = item.raw?.sections;
  let title = cleaned(item.title);
  let summary = cleaned(item.summary)
    .replace(/^原文标题[：:]\s*《.{1,160}》\s*/, "")
    .replace(/^(?:(?:文|作者|编辑|编译)[｜|：:]\s*\S{1,12}\s+){1,3}/, "");
  const original = cleaned(item.originalTitle);
  const reject = [title, original].some(t => promotion.test(t) || roundup.test(t) || noise.test(t) || collection.test(t))
    || promotion.test(summary.slice(0, 90));
  const vague = placeholder.test(title) || title === item.source.name || !/[\p{L}\p{N}]/u.test(title);
  // An existing, self-contained sentence can stand in for an untranslated headline.
  // Never invent a translation, append template text or borrow another article's facts.
  const sentence = firstSentence(summary);
  const model = versionOf(title);
  const promotional = model && model === versionOf(sentence) && /最强|重磅|登场|边.{1,5}边/.test(title);
  if ((!chinese(title) || vague || promotional) && chinese(sentence) && change.test(sentence)
    && !/^(?:本文|本篇|文章|该|这[一篇项个]|作者|我们|据悉|它|在这里)/.test(sentence)
    && !roundup.test(sentence)) {
    title = sentence.replace(/。$/, "");
    summary = summary.slice(sentence.length).trim();
  }
  // Prefer a complete factual clause over a long headline's teaser. Keep rebuttals,
  // caveats and attribution intact. The article page always carries the full title.
  if (title.length > 42 && /^\d[^:：]{6,25}之差[:：]/.test(title)) title = title.replace(/^\d[^:：]{6,25}之差[:：]\s*/, "");
  const clause = title.match(/^([^，。！？]{18,48})，(.+)$/);
  if (title.length > 52 && clause && change.test(clause[1]) && !/否认|回应|不过|但|指控|澄清|尚未|存疑|未经|辟谣|被曝/.test(title)) {
    title = clause[1];
  }
  const zh = chinese(title);
  const progress = change.test(title) || /蒸馏|封禁|否认|发起|调查|被盗|提案|开训|交付|法案|量产|适配/.test(title);
  const namedModel = !!title.match(modelVersion);
  const relevant = aiSubject.test(title) || namedModel || item.category === "paper";
  const major = release.test(title) && (namedModel || (item.category === "ai-models" && relevant))
    && !/(?:将|拟|计划|预计|即将|有望).{0,12}(?:发布|开源|推出)|消息发布/.test(title);
  const generalSoftware = item.category === "ai-products" && !relevant && !/模型|智能|人工智慧|推理|神经|视觉/.test(title);
  const allowed = (!Array.isArray(scope) || (scope.includes("AI") && !generalSoftware)) && !reject
    && !(vague && title === cleaned(item.title)) && (!scope?.length || title.length >= 5);
  if ((zh && !chinese(summary)) || summary.replace(/。$/, "") === title || promotion.test(summary)
    || /^(?:原媒体\s*·|来源[：:]|\d+ 分 · \d+ 条评论|★\s*[\d,]+)/.test(summary)) summary = "";
  const quality = (progress ? 6 : 0) + (summary.length >= 20 ? 3 : 0) + (major ? 16 : 0)
    + (relevant && /法案|融资|收购|投资|调查|泄露|禁令|适配|降价|量产/.test(title) ? 8 : 0)
    - (item.machine ? 8 : 0) - (title.length > 68 ? 8 : 0) - (commentary.has(item.category) ? 3 : 0)
    - (scope?.length && !relevant ? 12 : 0)
    - (/我[们用做给让]|自己做|做了[个款]|写了[个本]|踩坑|靠 AI|经验分享/.test(title) ? 12 : 0);
  return { allowed, title, summary: summary || null, zh, progress, quality, relevant, major };
}

function bucket(map, key, value) {
  if (!map.has(key)) map.set(key, []);
  map.get(key).push(value);
}

function representative(rows) {
  return [...rows].sort((a, b) => Number(a.alternate) - Number(b.alternate)
    || Number(b.copy.allowed) - Number(a.copy.allowed)
    || Number(b.copy.zh) - Number(a.copy.zh)
    || Number(a.item.machine === true) - Number(b.item.machine === true)
    || Number(b.copy.major) - Number(a.copy.major)
    || Number(/被曝|据报道|否认|回应/.test(b.copy.title)) - Number(/被曝|据报道|否认|回应/.test(a.copy.title))
    || Number(b.copy.progress) - Number(a.copy.progress)
    || Number(b.item.selected) - Number(a.item.selected)
    || Number(b.official) - Number(a.official)
    || (b.item.score ?? 0) - (a.item.score ?? 0) || byTime(a, b))[0];
}

// digest.py supplies cross-language/near-duplicate groups for the latest day. For older
// issues only join identical normalized headlines and explicit, versioned model launches.
function headline(item) {
  const title = (item.originalTitle || item.title).normalize("NFKC").toLowerCase();
  const clean = title.replace(/[^\p{Letter}\p{Number}.]/gu, "");
  return clean.length >= 8 ? clean : item.id;
}

// A shared company name is not a story. Match a specific release, a named
// research artifact, or the same action *and* the same participating parties.
function eventKey(item, methods) {
  const title = (item.originalTitle || item.title).normalize("NFKC");
  const method = title.match(/\b[A-Z][A-Za-z0-9-]{6,40}\b/g)?.filter(token => methods.has(token));
  if (method?.length === 1 && (item.category === "paper" || /提出|研究|方法|实验|模型|算法|基准/.test(title)))
    return "research:" + method[0];
  if (["项目", "论文"].includes(item.raw?.kind)) return item.id;
  const models = title.match(modelVersion);
  if (models?.length === 1 && (release.test(title) || /实测|测评|本地部署|review|benchmark/i.test(title)))
    return "release:" + models[0].toLowerCase().replace(/[\s-]/g, "");
  const parties = new Set((title.match(/(?<![a-z])(?:gpt|chatgpt|openai|gemini|claude|anthropic|deepseek|qwen|llama|grok|mistral|kimi)(?![a-z])/ig) ?? [])
    .map(s => s.toLowerCase().replace(/^anthropic$/, "claude").replace(/^(?:chatgpt|openai)$/, "gpt")));
  if (parties.size === 2 && (/蒸[馏餾]|distill/i.test(title) ||
    (/训[练練]|练\s*[a-z]|train/i.test(title) && /被曝|报道|透露|回应|否认|report|dispute/i.test(title))))
    return "news:training-claim:" + [...parties].sort().join("-");
  const chipVendor = title.match(/智谱|千问|豆包|腾讯|百度|阿里|华为|阶跃星辰|深度求索|deepseek|minimax|kimi/i)?.[0];
  if (chipVendor && /国产(?:芯片|晶片|算力|GPU)适配|适配.{0,6}国产(?:芯片|晶片|算力|GPU)/i.test(title))
    return "news:hardware-support:" + chipVendor.toLowerCase();
  if (parties.size === 1 && /模型代码被盗|源代码泄露|被黑了|模型遭入侵|model code (?:stolen|leaked)/i.test(title))
    return "news:incident:" + [...parties][0];
  if (item.raw?.kind === "模型") return item.id;
  return "title:" + headline(item);
}

function makeEvents(feed, now) {
  const rows = [];
  const keys = new Map();
  const originals = new Set(feed.items.map(i => i.links.original));
  const methods = new Set();
  for (const item of feed.items) {
    if (item.category !== "paper") continue;
    const token = (item.originalTitle || item.title).match(/^([A-Z][A-Za-z0-9-]{6,40})\s*[:：]/)?.[1];
    if (token && /[a-z][A-Z]/.test(token) && !aiSubject.test(token)) methods.add(token);
  }
  for (const item of feed.items) {
    const at = Date.parse(item.publishedAt || item.timelineAt);
    if (!Number.isFinite(at) || at > now || item.raw?.starboard) continue;
    const fact = headline(item);
    const key = eventKey(item, methods);
    const copy = editorialCopy(item);
    rows.push({ item, at, copy, official: firstParty(feed, item), fact, alternate: false });
    keys.set(item.id, key);
    // indexReports already validates distinct original links and provides clickable
    // local aliases. The collector stored one timestamp for all versions of the fact.
    for (const alt of feed.groups?.get(item.id)?.reports ?? []) {
      if (originals.has(alt.originalUrl)) continue;
      originals.add(alt.originalUrl);
      keys.set(alt.id, key);
      rows.push({ fact, at, copy, alternate: true, official: false, item: {
        ...item, id: alt.id, source: alt.source, links: { original: alt.originalUrl },
      } });
    }
  }
  const aliases = new Map();
  for (const group of feed.status?.digest?.stories ?? []) {
    const ids = (group.ids ?? []).map(id => keys.get(id)).filter(Boolean);
    if (ids.length < 2) continue;
    const key = ids.find(k => k.startsWith("release:")) || ids.sort()[0];
    for (const id of ids) aliases.set(id, key);
  }
  const groups = new Map(), claims = new Map();
  for (const row of rows.sort(byTime)) {
    const key = keys.get(row.item.id);
    let group = aliases.get(key) || key;
    // The same labs can feature in a different story later. Do not connect
    // claims across unrelated news cycles or infer a confirmed fact.
    if (group.startsWith("news:")) {
      const first = claims.get(group);
      if (first == null || row.at - first > 2 * DAY) claims.set(group, row.at);
      group += ":" + beijingDate(claims.get(group));
    }
    bucket(groups, group, row);
  }
  const events = [];
  for (const [key, group] of groups) {
    const { item: lead, copy } = representative(group);
    const sourceCount = new Set(group.map(r => sourceKey(r.item))).size;
    const ref = { publicId: hash(key), title: copy.title, indexable: sourceCount >= 2 };
    const first = group[0].at, last = group.at(-1).at;
    events.push({ rows: group, ref, lead, copy, sourceCount, first, last });
  }
  return events;
}

// The archive keeps all channels. Count only AI coverage in the editions and heat,
// even if a collector group also contains a business story or a promotional recap.
function editionEvent(event) {
  const seen = new Set();
  const direct = event.rows.filter(r => r.copy.allowed && !r.item.links.original.startsWith("https://news.google.com/"));
  const rows = event.rows.filter(row => {
    if (!row.copy.allowed) return false;
    const url = new URL(row.item.links.original);
    url.hash = "";
    for (const key of [...url.searchParams.keys()]) if (/^(?:utm_|gclid$|fbclid$)/i.test(key)) url.searchParams.delete(key);
    // A syndication link to the same headline is not a second publisher.
    if (url.hostname === "news.google.com" && direct.some(r =>
      r.fact === row.fact || (r.fact.length >= 12 && row.fact.startsWith(r.fact)))) return false;
    // Hugging Face's paper listing, an arXiv PDF and its abstract refer to one work.
    const paper = /^(?:arxiv\.org|huggingface\.co)$/.test(url.hostname)
      && url.pathname.match(/^\/(?:abs|pdf|papers)\/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?\/?$/);
    const key = paper ? "arxiv:" + paper[1] : url.href;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  if (!rows.length) return null;
  if (rows.length === event.rows.length) return event;
  const { item: lead, copy } = representative(rows);
  return { ...event, rows, lead, copy, ref: { ...event.ref, title: copy.title }, first: rows[0].at, last: rows.at(-1).at };
}

// AIHOT heat-v1-48h-halflife24h, interval (at - 48h, at]. Each source contributes
// exactly its newest report, but "new in 6h" depends on its first report in the window.
function observation(event, at, excluded) {
  const active = new Map();
  for (const { item, at: time, official } of event.rows) {
    if (time <= at - 48 * HOUR || time > at || excluded?.has(item.source.name) || item.raw?.trend) continue;
    const key = sourceKey(item);
    const prev = active.get(key);
    const editorial = prev?.editorial || item.channel !== "x" || official;
    active.set(key, { source: item.source, editorial, first: prev?.first ?? time, last: time });
  }
  let sum = 0, recent = 0;
  for (const { first, last } of active.values()) {
    sum += 0.5 ** ((at - last) / (24 * HOUR));
    if (first > at - 6 * HOUR) recent++;
  }
  return { active, sum, heat: Math.round(sum * 100) / 10, recent };
}

// AIHOT splits reconstructed chart lines whenever two points lie more than five
// minutes apart. Evaluate the same saved evidence on that grid only when needed.
function history(event, now, hours) {
  const points = [];
  if (event.last <= now - (hours + 48) * HOUR) return points;
  const step = 5 * 60_000;
  const slots = Math.min(hours * 12, Math.floor((now - event.first) / step));
  for (let h = slots; h >= 0; h--) {
    const time = now - h * step;
    const { heat, active } = observation(event, time);
    points.push({ hour: iso(time), heat, participants: active.size, reconstructed: true });
  }
  return points;
}

const hourly = points => points.filter((_, i) => (points.length - 1 - i) % 12 === 0);

function ranking(events, now, behind) {
  const qualified = events.filter(event => event.last > now - 48 * HOUR)
    .map(event => ({ event, current: observation(event, now) }))
    .filter(e => e.current.active.size >= 2 && [...e.current.active.values()].some(p => p.editorial))
    .sort((a, b) => b.current.sum - a.current.sum || b.event.last - a.event.last
      || a.event.ref.publicId.localeCompare(b.event.ref.publicId));
  // Select the readable pool first. Keep heat and its ordering untouched within it.
  // If there is no Chinese coverage, the original-language ranking is still useful.
  const chinesePool = qualified.filter(e => e.event.copy.zh);
  const pool = chinesePool.length ? chinesePool : qualified;
  const concrete = pool.filter(e => e.event.copy.progress && e.event.copy.relevant);
  const base = concrete.length >= 5 ? concrete : pool;
  const families = new Set();
  const varied = base.filter(e => {
    const family = familyOf(e.event.copy.title);
    if (!family) return true;
    if (families.has(family)) return false;
    families.add(family);
    return true;
  });
  const list = varied.length >= 5 ? varied : base;
  const nonPapers = list.filter(e => e.event.lead.category !== "paper").length;
  let papers = 0;
  const entries = list.filter(e => e.event.lead.category !== "paper" || ++papers <= Math.max(2, 5 - nonPapers))
    .slice(0, 10).map(({ event, current }, i) => {
      const { heat, active, recent } = current;
      const prevAll = observation(event, now - 6 * HOUR).heat;
      const prev = behind.size ? observation(event, now - 6 * HOUR, behind).heat : prevAll;
      const cur = behind.size ? observation(event, now, behind).heat : heat;
      const pct = prev > 0 ? (cur - prev) / prev : null;
      const surge = recent >= 3 && recent / active.size >= 0.5;
      const badges = [];
      if (surge) badges.push("surge");
      if (now - event.first < 6 * HOUR) badges.push("new");
      if (!surge && pct !== null && pct > 0.15) badges.push("rising");
      const participants = [...active.values()].sort((a, b) => Number(b.editorial) - Number(a.editorial) || b.last - a.last)
        .map(({ source, editorial }) => ({ sourceId: source.id, name: source.name, kind: editorial ? "editorial" : "signal" }));
      const sources = participants.filter(p => p.kind === "editorial");
      const heatHistory = history(event, now, 24);
      const spark = hourly(heatHistory).map(p => p.heat);
      const latest = event.rows.at(-1).copy;
      return {
        rank: i + 1, story: event.ref, heat,
        trend: prevAll <= 0 ? "new" : pct === null ? "unknown" : pct > .1 ? "up" : pct < -.1 ? "down" : "flat",
        trendPct: pct === null ? null : Math.round(pct * 1000) / 10,
        badges, participantCount: active.size, sourceCount: sources.length,
        sourceNames: sources.slice(0, 8).map(p => p.name), participants,
        spark: [...Array(25 - spark.length).fill(null), ...spark],
        heatHistory, summary: event.copy.summary, cover: null,
        latest: latest.title !== event.ref.title && (!event.copy.zh || latest.zh) ? latest.title : null,
      };
    });
  return { computedAt: now ? iso(now) : null, windowHours: 48, entries };
}

function archiveEntry(feed, event, now) {
  const age = now - event.last;
  const topics = new Map();
  for (const { item } of event.rows) {
    for (const topic of feed.topicLinks?.(item) ?? []) topics.set(topic.slug ?? topic.name, topic);
  }
  return {
    publicId: event.ref.publicId, title: event.ref.title, summary: event.copy.summary,
    status: age < 2 * DAY ? "active" : age < 7 * DAY ? "watching" : "settled",
    sourceCount: event.sourceCount, reportCount: event.rows.length,
    firstReportAt: iso(event.first), latestAt: iso(event.last), topics: [...topics.values()].slice(0, 6),
  };
}

function reportView({ item, official, at }) {
  return { id: item.id, title: item.title, summary: item.summary, source: { ...item.source, firstParty: official },
    publishedAt: iso(at), selected: item.selected };
}

function facts(event) {
  const grouped = new Map();
  for (const row of event.rows) bucket(grouped, row.fact, row);
  return [...grouped.values()].reverse().map(rows => {
    const rep = representative(rows);
    return { factId: rep.item.id, title: rep.item.title, firstReportAt: iso(rows[0].at),
      reportCount: rows.length, representative: reportView(rep) };
  });
}

function storyPage(feed, event, now, hot) {
  const basis = event.edition ?? event;
  const current = observation(basis, now);
  const ranked = hot.entries.find(e => e.story.publicId === event.ref.publicId);
  const timeline = [...event.rows].reverse().map(reportView);
  const heat = history(basis, now, 7 * 24);
  return {
    ...archiveEntry(feed, event, now), digest: null, digestUpdatedAt: null, excerpt: null,
    latest: timeline[0].title, latestReport: { id: timeline[0].id },
    whyHot: {
      participants48h: current.active.size, newParticipants6h: current.recent,
      recentReports24h: basis.rows.filter(r => r.at > now - DAY).length,
      observationComplete: false, rank: ranked?.rank ?? null,
      ...(ranked && { rankingHeat: { heat: ranked.heat, computedAt: hot.computedAt } }),
    },
    developments: facts(event), officialReports: timeline.filter(t => t.source.firstParty),
    timeline, heat: hourly(heat), heatHistory: heat, related: [], mentions: [],
  };
}

function followups(event, params) {
  const excluded = new Set((params.get("exclude") || "").split(","));
  const rows = facts(event).filter(f => !excluded.has(f.factId));
  const items = rows.slice(0, 3).map(({factId, representative: r}) => ({
    factId, representative: { id: r.id, title: r.title, source: r.source, timelineAt: r.publishedAt },
  }));
  return { items, more: rows.length > items.length };
}

function citation({ item, copy, official, at }) {
  return { itemId: item.id, title: copy.title, summary: copy.summary, sourceId: item.source.id,
    sourceName: item.source.name, sourceUrl: item.links.original, sourceIconUrl: null,
    firstParty: official, publishedAt: iso(at), available: true };
}

// One candidate per event. Nothing published later can change the representative or
// source count of a previous issue. A recurring headline needs a genuinely new fact.
function dailyCandidate(event, rows, memory) {
  const fresh = rows.filter(r => !memory?.facts.has(r.fact));
  if (!fresh.length) return null;
  const rep = representative(fresh);
  const participants = new Set(rows.map(r => sourceKey(r.item))).size;
  const score = Math.max(rep.item.score ?? 0, ...fresh.filter(r => r.item.selected).map(r => r.item.score ?? 0));
  const official = fresh.some(r => r.official);
  const comment = commentary.has(rep.item.category);
  const selected = fresh.some(r => r.item.selected);
  // Consensus can lift a missed official announcement or a widely reported story.
  const officialSources = new Set(rows.filter(r => r.fact === rep.fact).map(r => sourceKey(r.item))).size;
  const consensus = (rep.official && (officialSources >= 3 || (participants >= 6 && score > 50)))
    || (!rep.official && !comment && participants >= 10 && score >= 65);
  const importance = score + 5 * Math.log2(1 + participants) + editorialWeight(rep, participants, official)
    - (memory ? 6 : 0) + rep.copy.quality;
  const entry = {
    ...citation(rep), otherSources: participants - 1,
    ...(event.rows.length > 1 && { storyId: event.ref.publicId }),
    ...(memory && { followUp: memory.key }),
    related: fresh.filter(r => r !== rep && r.fact !== rep.fact && !r.alternate && (!rep.copy.zh || r.copy.zh))
      .slice(0, 3).map(citation),
  };
  // A strict home shortlist can omit a Chinese development covered later that day.
  const extra = rep.item.raw?.sections?.includes("AI") && (rep.copy.zh
    ? (rep.copy.relevant && ((score >= 60 && rep.copy.progress) || (score >= 45 && participants >= 2)))
      || (score >= 60 && official)
    : score >= 70);
  return { event, rows, rep, entry, score, importance, participants, eligible: selected || consensus || extra,
    earned: !memory || (official && !comment) || participants >= 4 };
}

function priority(a, b) {
  return Number(b.rep.copy.zh) - Number(a.rep.copy.zh) || b.importance - a.importance || byTime(a.rep, b.rep);
}

function editorialWeight(rep, participants, official) {
  // A paper's own abstract is valuable primary material, but alone it does not
  // carry the same editorial signal as a deployment or an independently tested release.
  if (rep.item.category === "paper" && participants === 1) return -4;
  return (official ? 10 : 0) + (participants >= 2 ? (rep.copy.major ? 13 : 8) : 0);
}

// Spend the first four positions on distinct desks where possible. The rest keep
// importance order. Limit research across publishers, not just within one feed.
function balanced(entries, limit, maxPerSource, maxPapers) {
  const picked = new Set(), desks = new Set(), counts = new Map();
  // When editorial scores are close, put an announced release with independent
  // coverage on the cover. Preserve a standout result or a major industry event.
  const top = entries[0];
  if (top?.rep.item.category === "paper") {
    const release = entries.find(e => e.rep.copy.major && (e.participants >= 2 || e.rep.official)
      && e.importance >= top.importance - 12);
    if (release) entries = [release, ...entries];
  }
  let papers = 0;
  for (const front of [true, false]) {
    for (const e of entries) {
      if (picked.size >= (front ? 4 : limit)) break;
      const desk = sections.get(e.rep.item.category) ?? "行业动态";
      const source = sourceKey(e.rep.item);
      const n = counts.get(source) ?? 0;
      const paper = e.rep.item.category === "paper";
      if (picked.has(e) || (front && desks.has(desk)) || n >= maxPerSource || (paper && papers >= maxPapers)) continue;
      picked.add(e);
      desks.add(desk);
      counts.set(source, n + 1);
      if (paper) papers++;
    }
  }
  return [...picked];
}

// AIHOT arrangeDaily: give follow-ups the flash slot unless they earn full coverage,
// except when all stories are follow-ups. No more than two main entries per source.
function arrangeDaily(entries) {
  const localized = entries.filter(c => c.rep.copy.zh);
  const pool = localized.length ? localized : entries;
  const earned = pool.filter(e => e.earned);
  const main = balanced(earned.length ? earned : pool, 12, 2, 2);
  const rest = pool.filter(c => !main.includes(c));
  let papers = 0;
  const flashes = rest.filter(c => c.rep.item.category !== "paper" || ++papers <= 1).slice(0, 10);
  return { main, flashes };
}

function dailyIssues(events) {
  const days = new Map(), memory = new Map(), result = [];
  for (const event of events) {
    const groups = new Map();
    for (const row of event.rows) bucket(groups, beijingDate(row.at), row);
    for (const [key, rows] of groups) bucket(days, key, { event, rows });
  }
  for (const key of [...days.keys()].sort()) {
    const today = beijingMidnight(key).getTime();
    const candidates = [];
    for (const { event, rows } of days.get(key)) {
      let previous = memory.get(event);
      if (previous && today - previous.time > 7 * DAY) previous = null;
      const candidate = dailyCandidate(event, rows, previous);
      if (candidate) candidates.push(candidate);
    }
    candidates.sort(priority);
    const { main, flashes } = arrangeDaily(candidates.filter(c => c.eligible));
    if (!main.length) continue;
    const highlights = main.slice(1, 4);
    if (highlights.length < 3) {
      const extra = candidates.filter(c => !c.eligible && c.score >= 60 && c.rep.item.category !== "paper"
        && (!main[0].rep.copy.zh || c.rep.copy.zh));
      highlights.push(...extra.slice(0, 3 - highlights.length));
    }
    for (const c of [...main, ...flashes]) {
      const seen = c.entry.followUp ? memory.get(c.event).facts : new Set();
      for (const row of c.rows) seen.add(row.fact);
      memory.set(c.event, { key, time: today, facts: seen });
    }
    result.push({ key, main, flashes, highlights });
  }
  return result;
}

// Re-rank the actual daily entries. A story covered on several days has one seat.
function periodIssues(kind, days) {
  const periods = new Map();
  for (const d of days) bucket(periods, kind === "weekly" ? isoWeekLabel(d.key) : d.key.slice(0, 7), d);
  return [...periods].map(([key, issues]) => {
    const groups = new Map();
    for (const issue of issues) {
      for (const c of [...issue.main, ...issue.flashes]) {
        bucket(groups, c.event, { ...c, lead: c === issue.main[0], highlight: issue.highlights.includes(c) });
      }
    }
    const ranked = [...groups.values()].map(group => {
      const rep = group.sort((a, b) => Number(b.rep.copy.zh) - Number(a.rep.copy.zh)
        || b.participants - a.participants || priority(a, b))[0];
      const importance = Math.max(...group.map(c => c.score)) + 5 * Math.log2(1 + rep.participants)
        + (group.some(c => c.lead) ? 6 : 0) + (group.some(c => c.highlight) ? 3 : 0)
        + 4 * (group.length - 1) + rep.rep.copy.quality
        + editorialWeight(rep.rep, rep.participants, rep.rep.official);
      return { ...rep, importance };
    }).sort(priority);
    const localized = ranked.filter(c => c.rep.copy.zh);
    const main = balanced(localized.length ? localized : ranked, kind === "weekly" ? 24 : 36,
      kind === "weekly" ? 4 : 6, kind === "weekly" ? 4 : 6);
    return { key, main, flashes: [], highlights: main.slice(0, 4), reportsCovered: issues.length };
  });
}

function periodOverview(main) {
  const lines = [];
  const desks = new Set();
  for (const { entry, rep } of main) {
    const desk = sections.get(rep.item.category);
    if (desks.has(desk) || !rep.copy.zh) continue;
    const sentence = firstSentence(entry.summary || "");
    // An overview is an extract, never a claim about the importance of an event.
    const technical = aiSubject.test(sentence) || /验证集|推理工具|模型评测|参数量|推理速度/.test(sentence);
    if (!sentence || sentence === entry.title + "。" || !change.test(sentence) || !technical
      || /^(?:本文|本篇|文章|该|这|作者|我|你|它|前者|后者|做了|写了|据悉|近日有|原文|其中)/.test(sentence)) continue;
    lines.push(/[。！？]$/.test(sentence) ? sentence : sentence + "。");
    desks.add(desk);
    if (lines.length === 3) break;
  }
  return lines.length > 1 ? lines.join("") : null;
}

function makeReports(kind, issues, now, dailies) {
  const reports = new Map();
  const index = issues.map(({ key, main, highlights, flashes, reportsCovered }, i) => {
    const lead = main[0].entry;
    const all = [...main, ...flashes];
    const grouped = new Map();
    for (const { rep, entry } of main) bucket(grouped, sections.get(rep.item.category) ?? "行业动态", entry);
    const ordered = [...new Set([...sections.values(), ...grouped.keys()])].filter(label => grouped.has(label));
    const metrics = {
      totalEvents: all.length, sourcesCount: new Set(all.flatMap(c => c.rows.map(r => sourceKey(r.item)))).size,
      firstPartyEvents: all.filter(c => c.rows.some(r => r.official)).length,
      ...(reportsCovered ? { reportsCovered } : {}),
    };
    if (kind === "daily") {
      for (const { entry } of all) dailies.set(entry.itemId, { key, lead: entry === lead });
    }
    // Manual reports cover Beijing calendar days to the saved snapshot, including a
    // partial current day. This avoids hiding today's news until a scheduled 08:00 run.
    const range = kind === "daily" ? { start: key, end: key } : kind === "weekly" ? isoWeekRange(key) : monthRange(key);
    const start = beijingMidnight(range.start).getTime();
    const end = Math.min(beijingMidnight(range.end).getTime() + DAY, now + 1);
    const chars = all.reduce((n, { entry: e }) => n + e.title.length + (e.summary?.length ?? 0), 0);
    const overview = reportsCovered ? periodOverview(main) : null;
    const report = {
      kind, key, issueNumber: i + 1, title: lead.title, generatedAt: iso(now),
      windowStart: iso(start), windowEnd: iso(end),
      lead: { title: lead.title, leadParagraph: lead.summary ?? "" }, leadItemId: lead.itemId, overview,
      highlights: highlights.map(c => c.entry),
      sections: ordered.map(label => ({ label, summary: null, items: grouped.get(label) })),
      flashes: flashes.map(c => c.entry), cover: null, metrics, readingMinutes: Math.max(1, Math.ceil(chars / 400)),
      prev: issues[i - 1]?.key ?? null, next: issues[i + 1]?.key ?? null, mentions: [],
    };
    reports.set(key, report);
    return { key, title: report.title, issueNumber: report.issueNumber, count: all.length };
  }).reverse();
  return { index, reports };
}

function snapshot(feed) {
  if (cache.has(feed)) return cache.get(feed);
  const saved = Date.parse(feed.status?.asOf || feed.asOf);
  const now = Number.isFinite(saved) ? saved : feed.items.reduce((t, i) => Math.max(t, Date.parse(i.timelineAt) || 0), 0);
  const events = makeEvents(feed, now);
  const editorial = [];
  for (const event of events) {
    const edition = editionEvent(event);
    if (!edition) continue;
    editorial.push(edition);
    if (edition !== event) event.edition = edition;
  }
  const stories = events.filter(e => e.rows.length > 1).sort((a, b) => b.last - a.last || a.ref.publicId.localeCompare(b.ref.publicId));
  const byStory = new Map(stories.map(e => [e.ref.publicId, e]));
  const byItem = new Map();
  for (const story of stories) for (const row of story.rows) byItem.set(row.item.id, story.ref);
  const behind = new Set((feed.status?.sources ?? []).filter(s => s && ["error", "paused"].includes(s.status)).map(s => s.name));
  const hot = ranking(editorial.filter(e => e.rows.length > 1), now, behind);
  const dailies = new Map(), daily = dailyIssues(editorial);
  const reports = { daily: makeReports("daily", daily, now, dailies) };
  for (const kind of ["weekly", "monthly"]) reports[kind] = makeReports(kind, periodIssues(kind, daily), now, dailies);
  const state = { now, stories, byStory, byItem, hot, dailies, reports };
  cache.set(feed, state);
  return state;
}

export function populateEditions(feed) {
  const state = snapshot(feed);
  feed.hot = state.hot;
  feed.dailies = state.reports.daily.index.length;
  for (const item of feed.items) {
    item.story = state.byItem.get(item.id) ?? null;
    item.daily = state.dailies.get(item.id) ?? null;
  }
  return feed;
}

export function storyFor(feed, itemId) {
  return snapshot(feed).byItem.get(itemId) ?? null;
}

export function hotStrip(feed) {
  const { hot, byStory } = snapshot(feed);
  if (hot.entries.length < 3 && !hot.entries.some(e => byStory.get(e.story.publicId).lead.raw?.sections?.includes("AI"))) return null;
  return hot.entries.slice(0, 5).map(e => ({
    computedAt: hot.computedAt, heatHistory: e.heatHistory, rank: e.rank, title: e.story.title,
    heat: e.heat, trend: e.trend, storyPublicId: e.story.publicId, itemId: byStory.get(e.story.publicId).lead.id,
    participants: e.participants, participantCount: e.participantCount,
  }));
}

export function editionApi(path, params, feed) {
  if (path === "/hot") return snapshot(feed).hot;
  if (path === "/stories") {
    const { stories, now } = snapshot(feed);
    const page = Number(params.get("page") || 1);
    const pageSize = 30;
    const archive = stories.filter(s => s.ref.indexable);
    const pageCount = Math.max(1, Math.ceil(archive.length / pageSize));
    if (!Number.isInteger(page) || page < 1 || page > pageCount) return undefined;
    const entries = archive.slice((page - 1) * pageSize, page * pageSize).map(s => archiveEntry(feed, s, now));
    return { entries, page, pageCount, pageSize, total: archive.length, latestAt: archive.length ? iso(archive[0].last) : null };
  }
  const story = /^\/stories\/([^/]+)(\/followups)?$/.exec(path);
  if (story) {
    const { byStory, now, hot } = snapshot(feed);
    const event = byStory.get(story[1]);
    if (!event) return undefined;
    return story[2] ? followups(event, params) : storyPage(feed, event, now, hot);
  }
  const route = /^\/reports\/(daily|weekly|monthly)(?:\/(?:(navigation|months)\/)?([^/]+))?$/.exec(path);
  if (!route) return undefined;
  const [, kind, nav, key] = route;
  const { index, reports } = snapshot(feed).reports[kind];
  if (!key) return { kind, items: index };
  if (nav === "months") {
    if (kind !== "daily" || !monthRange(key)) return undefined;
    return { items: index.filter(e => e.key.startsWith(key + "-")) };
  }
  if (nav === "navigation") return reports.has(key) ? { items: index } : undefined;
  if (key === "latest-page") return { index, report: reports.get(index[0]?.key) ?? null };
  if (key === "latest") return reports.get(index[0]?.key);
  return reports.get(key);
}
