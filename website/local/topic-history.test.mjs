import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { feedApi, makeFeed } from "./feed.mjs";
import pack from "../industry/topics.json" with {type:"json"};

const api = (feed,path) => feedApi(path,new URLSearchParams(),feed);
const item = (uid,title,time="2026-12-24T10:00:00+08:00") => ({
  uid,title,time,url:"https://example.org/"+uid,sections:["AI"],score:12,source:"测试来源",kind:"文章"
});

test("the full catalogue works offline with no snapshot, attributed events and safe local icons",()=>{
  const feed = makeFeed();
  const list = api(feed,"/topics").topics;
  const bySlug = new Map(list.map(t=>[t.slug,t]));
  assert.equal(bySlug.size,list.length);
  for(const t of pack.topics.filter(t=>t.group!=="genre")) assert(bySlug.has(t.slug), t.slug);
  for(const [slug,type] of Object.entries({openai:"company",cursor:"product","claude-code":"product",codex:"product","glm-5-4":"model",mcp:"protocol",rag:"field"})) {
    assert.equal(bySlug.get(slug).history.type,type);
  }
  for(const {slug,brand,history} of list) {
    assert(brand.monogram && history.name, slug);
    if (brand.src) {
      assert.match(brand.src,/^\/topic-icons\/[a-z0-9-]+\.svg$/);
      const svg = readFileSync(new URL("../site/brand/topics/"+brand.src.split("/").at(-1),import.meta.url),"utf8");
      assert.match(svg,/^<svg/);
      assert.doesNotMatch(svg,/<script|<foreignObject|(?:href|src)="(?!#)/i);
    }
    const page = api(feed,"/topics/"+slug);
    const events = page.history.events;
    assert(events.length>=2,slug);
    assert.equal(history.first.title,events[0].title);
    assert.equal(history.last.date,events.at(-1).date);
    assert(page.history.related.every(t=>bySlug.has(t.slug)&&t.slug!==slug));
    for(const [i,e] of events.entries()) {
      assert.match(e.date,/^\d{4}(-\d{2}(-\d{2})?)?$/);
      assert(i===0 || events[i-1].date <= e.date,slug+" "+e.date);
      assert(e.source && e.title && e.change && Array.isArray(e.links),slug);
      assert.equal(new URL(e.url).protocol,"https:");
    }
  }
  assert.equal(bySlug.get("openai").history.first.date,"2015-12-11");
  assert.equal(bySlug.get("openai").history.last.date,"2026-12-21");
});

test("unselected reports are reachable via directory, suggestions, tags, updates and format links",()=>{
  const feed = makeFeed([item("x","MiniMax 与 Claude Code 使用随笔"), item("y","ChatGPT 的用法")]);
  const {topics} = api(feed,"/topics");
  for (const slug of ["minimax","anthropic","claude-code","openai","chatgpt"]) {
    const t = topics.find(t=>t.slug === slug);
    assert.equal(t.total,0,slug);
    assert.equal(t.poolTotal,1,slug);
    assert(t.indexable && api(feed,"/search/suggestions").topics.some(t=>t.slug===slug));
    const {events} = api(feed,"/topics/"+slug+"/activity");
    assert.equal(events.length,1);
    const detail = api(feed,"/items/"+events[0].id);
    assert(detail.topics.some(t=>t.slug===slug));
    assert(Object.values(detail.tagTopics).includes(slug));
  }
  assert.equal(api(feed,"/topics/industry").items.length,2);
  assert.equal(api(feed,"/topics/gpt/activity").events.length,0);
  assert.equal(api(feed,"/topics/claude-code/activity").events[0].id,"x");
});

test("ambiguous names do not send papers or unrelated companies to the wrong subjects",()=>{
  const feed = makeFeed([
    {...item("math","Minimax Optimal Regret and Meta-Learning"),kind:"论文"},
    {...item("real","MiniMax M4 发布研究论文"),kind:"论文"},
    item("stocks","京东方公布产能，快手股价变化"), item("kling","Kling 发布视频生成模型"),
  ]);
  const ids = slug => api(feed,"/topics/"+slug+"/activity").events.map(r=>r.id);
  assert.deepEqual(ids("minimax"),["real"]);
  assert.deepEqual(ids("jingdong"),[]);
  assert.deepEqual(ids("kling"),["kling"]);
  assert.deepEqual(ids("meta"),[]);
});

test("a later official release can extend the local timeline, a repost cannot",()=>{
  const title = "OpenAI 发布测试工具";
  const rows = [item("repost",title),{...item("primary",title),url:"https://openai.com/index/test-news/"}];
  const releases = data => api(makeFeed(data),"/topics/openai").history.events.filter(e=>e.automatic);
  assert.equal(releases(rows.slice(0,1)).length,0);
  const events = releases(rows);
  assert.equal(events.length,1);
  assert.equal(events[0].links[0].id,"primary");
  assert.equal(events[0].date,"2026-12-24");
  assert.equal(releases([]).length,0);
});
