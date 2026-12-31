// Read-only UI smoke test on a separate loopback server. Never uses a personal browser profile.
import { chromium } from "@playwright/test";
import { randomBytes, createHmac } from "node:crypto";
import { resolve } from "node:path";
import { mkdirSync } from "node:fs";
import assert from "node:assert/strict";
const key = randomBytes(32).toString("hex");
process.env.PIXEL_LAUNCH_KEY = key;
process.env.RADAR_PORT = "19759";
const origin = "http://127.0.0.1:19759";
await import("./server.mjs");
const dir = resolve(import.meta.dirname, "../../work/website-check");
mkdirSync(dir, {recursive:true});
let browser;
try {
  const {topics} = await fetch(origin+"/api/site/topics").then(r => r.json());
  const subjects = topics.filter(t => t.group !== "genre");
  console.log("Subjects", subjects.length);
  for (const t of subjects) {
    assert(t.history && t.brand, t.slug);
    if (t.brand.src) {
      const icon = await fetch(origin+t.brand.src);
      assert(icon.ok && icon.headers.get("content-type").includes("image/svg+xml"),t.slug);
      await icon.arrayBuffer();
    }
    const data = await fetch(origin+"/api/site/topics/"+t.slug).then(r => r.json());
    assert(data.history?.events.length && data.topic.poolTotal === t.poolTotal, t.slug);
  }
  browser = await chromium.launch({headless:true, executablePath:process.env.CHROME_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe",args:["--disable-background-networking"]});
  const page = await browser.newPage({locale:"zh-CN",viewport:{width:1440,height:900},colorScheme:"light"});
  page.setDefaultTimeout(5500);
  const errors = new Set();
  page.on("pageerror",e=>errors.add(e.message));
  page.on("response",r=>{ if (r.status() >= 400) errors.add(r.status()+" "+r.url()); });
  await page.route("**/*",r=>r.request().method()==="GET" && r.request().url().startsWith(origin+"/") ? r.continue() : r.abort());
  const goto = async path => {
    const response = await page.goto(origin+path,{waitUntil:"networkidle"});
    assert.equal(response.status(),200,path);
  };
  const shot = async name => {
    const width = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    await page.screenshot({path:resolve(dir,"theme-"+name+".png")});
    assert(width <= 1,name+" overflows by "+width);
  };
  const button = name => page.getByRole("button",{name,exact:true});
  const tabs = page.getByRole("navigation",{name:"阅读方式"});
  await goto("/topics");
  await shot("desktop");
  for (const [name,type] of [["公司","company"],["产品","product"],["模型","model"],["技术与协议","field"],["全部","all"]]) {
    await page.getByRole("group",{name:"主题分类"}).getByRole("button",{name,exact:true}).click();
    const n = subjects.filter(t=>type==="all" || t.history.type===type || type==="field" && t.history.type==="protocol").length;
    await page.locator("span[role=status]").filter({hasText:n+" 个主题"}).waitFor();
    console.log(name,n);
  }
  const input = page.getByRole("searchbox",{name:"搜索主题"});
  await input.fill("ChatGPT");
  await input.press("Enter");
  await page.waitForURL(origin+"/topics/chatgpt");
  await goto("/topics/openai");
  await shot("openai");
  await button("展开全部历程").click();
  await button("2015").click();
  await page.getByRole("heading",{name:"OpenAI 宣布成立"}).waitFor();
  await page.locator("details[data-evidence] summary").first().click();
  assert.match(await page.locator("details[open] a").first().getAttribute("href"),/^https:/);
  await button("日期范围").click();
  await page.locator('input[type=date]').first().fill("2024-01-01");
  if (subjects.find(t=>t.slug==="openai").total>20) {
    await tabs.getByRole("button",{name:/精选归档/}).click();
    await page.locator('a[href="/topics/openai/page/2"]:visible').first().click();
    await page.waitForURL(origin+"/topics/openai/page/2");
    await page.locator('a[href="/topics/openai#archive"]:visible').first().click();
    await page.waitForURL(origin+"/topics/openai#archive");
  }
  const noPick = subjects.find(t => !t.total && t.poolTotal);
  if(noPick) {
    await goto("/topics/"+noPick.slug);
    await tabs.getByRole("button",{name:/相关动态/}).click();
    await page.locator("article h3 a").first().waitFor();
    await shot("coverage");
    await tabs.getByRole("button",{name:/精选归档/}).click();
    await page.getByRole("link",{name:/查看全部.*条相关动态/}).click();
    await page.locator("article h3 a").first().waitFor();
    await page.locator("article h3 a").first().click();
    await page.waitForURL(/\/items\//);
  }
  await page.setViewportSize({width:375,height:812});
  await goto("/topics");
  await shot("mobile");
  await goto("/topics/openai");
  await shot("phone-reader");
  await page.emulateMedia({colorScheme:"dark"});
  await goto("/topics");
  await shot("dark");
  assert.deepEqual([...errors],[]);
  console.log("All topic views passed");
} finally {
  await browser?.close();
  const sig = createHmac("sha256",key).update("stop").digest("hex");
  await fetch(origin+"/_pixel/stop",{method:"POST",headers:{"X-Pixel-Stop":sig}});
}
