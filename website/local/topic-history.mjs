// Editorial milestones are durable. News, tags and references are rebuilt only from the local snapshot.
import core from "./history-core.json" with { type: "json" };
import china from "./history-china.json" with { type: "json" };
import global from "./history-global.json" with { type: "json" };
import technology from "./history-tech.json" with { type: "json" };
import series from "./history-series.json" with { type: "json" };
import { beijingDate } from "../packages/contracts/src/time.ts";
import { PUBLISHER_DOMAINS } from "../industry/taxonomy.ts";

const records = { ...core, ...china, ...global, ...technology, ...series };
const names = {
  openai:"OpenAI", anthropic:"Anthropic", google:"Google", kimi:"月之暗面", zhipu:"智谱",
  xai:"xAI", meta:"Meta", microsoft:"Microsoft", nvidia:"NVIDIA", bytedance:"字节跳动",
  tencent:"腾讯", baidu:"百度", "ant-group":"蚂蚁集团", xiaomi:"小米", kling:"可灵",
  meituan:"美团", sensetime:"商汤科技", shengshu:"生数科技", xiaohongshu:"小红书",
  jingdong:"京东", unitree:"宇树科技", cognition:"Cognition", amazon:"Amazon", agent:"Agent",
  mcp:"MCP",
};
const icons = {
  openai:"openai", anthropic:"anthropic", google:"google-color", deepseek:"deepseek-color",
  qwen:"qwen-color", kimi:"moonshot", minimax:"minimax-color", zhipu:"zhipu-color", xai:"xai",
  meta:"meta-color", microsoft:"microsoft-color", nvidia:"nvidia-color", "hugging-face":"huggingface-color",
  cursor:"cursor", openrouter:"openrouter-color", bytedance:"bytedance-color", tencent:"tencent-color",
  baidu:"baidu-color", "ant-group":"antgroup-color", stepfun:"stepfun-color", xiaomi:"xiaomimimo",
  kling:"kling-color", manus:"manus", mistral:"mistral-color", cohere:"cohere-color",
  perplexity:"perplexity-color", midjourney:"midjourney", elevenlabs:"elevenlabs", suno:"suno",
  "luma-ai":"luma-color", pixverse:"pixverse-color", apple:"apple", mcp:"mcp", codex:"codex-color",
  "claude-code":"claudecode-color", "glm-5-4":"zai", chatgpt:"openai", copilot:"copilot-color",
  gpt:"openai", claude:"claude-color", gemini:"gemini-color", llama:"meta-color", grok:"grok",
};
const typeBySlug = {
  cursor:"product", kling:"product", codex:"product", "claude-code":"product", "glm-5-4":"model",
  mcp:"protocol", chatgpt:"product", copilot:"product", gpt:"model", claude:"model", gemini:"model",
  llama:"model", grok:"model",
};

// The original tags still reach the parent company. Specific products and models also have their own filters.
export const seriesTopics = [
  ["chatgpt","ChatGPT","OpenAI 的对话助手，涵盖搜索、深度研究和智能体功能。","openai",["ChatGPT","Chat GPT"]],
  ["copilot","Copilot","微软在 Windows、网页、办公和开发工具中的 AI 助手。","microsoft",["Copilot"]],
  ["gpt","GPT","OpenAI 的 GPT 模型系列，关注语言、多模态和推理能力。","openai",["GPT"]],
  ["claude","Claude","Anthropic 的 Claude 模型系列，涵盖长文本、推理、编程与工具调用。","anthropic",["Claude"]],
  ["gemini","Gemini","Google 的 Gemini 多模态模型系列，覆盖云端、设备端和智能体。","google",["Gemini"]],
  ["llama","Llama","Meta 的 Llama 模型系列，关注开放权重、微调和本地部署。","meta",["Llama"]],
  ["grok","Grok","xAI 的 Grok 系列，关注模型推理、检索和应用。","xai",["Grok"]],
].map(([slug,name,definition,parent,titleTerms]) => ({slug,name,definition,parent,titleTerms,group:"field"}));

const families = [
  ["openai","chatgpt","gpt","codex","agent"], ["anthropic","claude","claude-code","mcp"],
  ["google","gemini","multimodal","search"], ["zhipu","glm-5-4","coding"], ["xai","grok","reasoning"],
  ["meta","llama","open-source"], ["microsoft","copilot","coding"], ["cursor","coding","codex","claude-code"],
  ["kling","video","image-gen","multimodal"], ["rag","search","agent","mcp"], ["nvidia","amd","engineering","on-device"],
  ["apple","xiaomi","on-device"], ["voice","multimodal","elevenlabs","suno"], ["deepseek","qwen","kimi","reasoning"],
  ["stepfun","qwen","deepseek","kimi"], ["kunlun","xiaohongshu","multimodal","open-source"],
  ["shengshu","pixverse","luma-ai","kling","video"], ["midjourney","image-gen","multimodal"],
  ["world-labs","waymo","embodied","google"], ["safe-superintelligence","safety","thinking-machines"],
  ["unitree","embodied","figure-ai","physical-intelligence"], ["open-source","data-training","hugging-face","safety"],
];
const report = item => ({ id:item.id, title:item.title, date:beijingDate(item.timelineAt), source:item.source.name });
const short = ({date,title}) => ({date,title});
const publisherHosts = new Map(PUBLISHER_DOMAINS.map(p => [p.entityId,p.domains]));

// A high score alone never promotes a press mention to a milestone. Keep a small, clearly labelled
// supplement of dated release notices from the publisher, and retain every other article under Updates.
function announcements(t, after, through) {
  const hosts = publisherHosts.get(t.parent ?? t.entityId);
  if (!hosts) return [];
  const dates = new Set();
  const result = [];
  for (const item of t.pool) {
    if (!item.publishedAt || item.timelineAt > through) continue;
    const date = beijingDate(item.timelineAt);
    if (date <= after || dates.has(date) || records[t.slug].some(e => e[4] === item.links.original)) continue;
    if (!/发布|推出|上线|开源|正式开放|开放下载/.test(item.title) || item.title.length > 90) continue;
    const url = new URL(item.links.original);
    if (url.protocol !== "https:" || !hosts.includes(url.hostname.replace(/^www[.]/, "")) || !/^\/(index|news|blog|blogs|research|releases?|announcements?)\//.test(url.pathname)) continue;
    if (!t.match?.test(item.title) || !t.match.test(item.raw.title)) continue;
    dates.add(date);
    result.push({date,stage:"近期官方发布",title:item.title,change:item.summary === item.title ? "" : item.summary || "",
      url:url.href,source:item.source.name,automatic:true,links:[report(item)]});
    if (result.length === 5) break;
  }
  return result.reverse();
}

function related(t, bySlug) {
  const suggestions = new Set(families.filter(group => group.includes(t.slug)).flat());
  const counts = new Map();
  for (const item of t.pool) {
    for (const tag of item.tags) counts.set(tag, (counts.get(tag) ?? 0) + 1);
  }
  const others = [...bySlug.values()].filter(other => other.group !== "genre" && other.slug !== t.slug);
  const overlap = other => Math.max(...(other.tags ?? [other.chip]).map(tag => counts.get(tag) ?? 0));
  return others.filter(other => suggestions.has(other.slug) || overlap(other))
    .sort((a,b) => Number(suggestions.has(b.slug)) - Number(suggestions.has(a.slug)) || overlap(b) - overlap(a))
    .slice(0,5).map(({slug,name}) => ({slug,name}));
}

export function addHistories(bySlug, through) {
  for (const t of bySlug.values()) {
    if (t.group === "genre") continue;
    const name = names[t.slug] ?? t.name;
    const type = typeBySlug[t.slug] ?? t.group;
    const aliases = [...new Set([t.name, ...t.terms, ...(t.aliases ?? [])])].filter(s => s !== name);
    t.name = name;
    t.terms = aliases;
    const icon = icons[t.slug];
    t.brand = { src:icon ? "/topic-icons/" + icon + ".svg" : null, monogram:Array.from(name)[0].toUpperCase(), raster:false };
    const rows = records[t.slug];
    if (!rows?.length) continue;
    const events = rows.map(([date,title,change,source,url],i) => ({
      date, title, change, source, url, stage:i === 0 ? "起点" : "关键进展",
      // Keep the earliest record from each year in the short view, plus the final reviewed milestone.
      major:i === 0 || i === rows.length - 1 || date.slice(0,4) !== rows[i - 1][0].slice(0,4),
      links:t.pool.filter(item => item.links.original === url).map(report),
    }));
    events.push(...announcements(t, events.at(-1).date, through));
    t.history = { intro:t.definition, events, related:[] };
    t.historyCard = { name, type, aliases, first:short(events[0]), last:short(events.at(-1)) };
  }
  for (const t of bySlug.values()) if (t.history) t.history.related = related(t, bySlug);
}
