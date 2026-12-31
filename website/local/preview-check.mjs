// Run against an isolated port. Blocks external traffic and never starts collection or opens native windows.
import { chromium } from '@playwright/test';
import { randomBytes, createHmac } from 'node:crypto';
import { resolve } from 'node:path';
import { mkdirSync } from 'node:fs';
import { strict as assert } from 'node:assert';
const key = randomBytes(32).toString('hex');
process.env.PIXEL_LAUNCH_KEY=key;
process.env.RADAR_PORT='19753';
const origin='http://127.0.0.1:19753';
await import('./server.mjs');
const dir = resolve(import.meta.dirname,'../../work/website-check');
mkdirSync(dir,{recursive:true});
const errors = new Set();
let browser;
try {
  const api = await fetch(origin+'/api/health').then(r=>r.json());
  console.log('Snapshot:',api.count);
  assert.equal((await fetch(origin+'/_radar/update',{method:'POST'})).status,403);
  assert.equal((await fetch(origin+'/_radar/update',{method:'POST',headers:{Origin:'https://example.net','X-Radar-Action':'manual'}})).status,403);
  assert.equal((await fetch(origin+'/_pixel/stop',{method:'POST'})).status,403);
  assert.equal((await fetch(origin+'/_radar/open?view=invalid',{method:'POST',headers:{Origin:origin,'X-Radar-Action':'manual'}})).status,400);
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-background-networking']});
  const page=await browser.newPage({viewport:{width:1440,height:900},locale:'zh-CN',colorScheme:'light'});
  page.on('pageerror',e=>errors.add(String(e).slice(0,200)));
  page.on('console',m=>{if (m.type()==='error') errors.add(m.text().slice(0,155));});
  page.on('response',r=>{if (r.status()>=400) errors.add(r.status()+' '+r.url().slice(0,140));});
  await page.route('**/*',route=>{
    const req=route.request();
    if(!req.url().startsWith(origin+'/') || req.method()!=='GET') return route.abort();
    return route.continue();
  });
  const shot = name=>page.screenshot({path:resolve(dir,name+'.png')});
  const goto = async path=>{
    const res=await page.goto(origin+path,{waitUntil:'networkidle'});
    const width=await page.evaluate(()=>document.documentElement.scrollWidth - innerWidth);
    console.log(path.split('/').slice(0,2).join('/').slice(0,28),res.status(),(await page.title()).slice(-24),width);
    if(width>1)errors.add('overflow '+path);
  };
  await goto('/all');
  await shot('desktop');
  await page.locator('a[aria-label^="查看全部语言"]:visible').first().click();
  await page.waitForURL(u=>u.searchParams.get('lang')==='all');
  await page.getByRole('button',{name:'补译中文'}).waitFor();
  await page.locator('a[aria-label="切换到中文阅读"]:visible').first().click();
  await page.waitForURL(origin+'/all');
  page.setDefaultTimeout(4500);
  let submitting=0;
  // Route both phases within the test browser. No request can reach the actual collector.
  await page.route(origin+'/_radar/update',route=>{
    if(route.request().method()==='POST') {
      submitting++;
      assert.equal(route.request().headers()['x-radar-action'],'manual');
      return route.fulfill({json:{state:'running',stage:'sources',at:2,total:5}});
    }
    return route.fulfill({json:{state:'done',asOf:api.asOf}});
  });
  await page.getByRole('button',{name:'手动更新',exact:true}).click();
  const waiting=page.getByRole('button',{name:'采集 2/5'});
  await waiting.waitFor();
  assert.ok(await waiting.isDisabled());
  await page.waitForEvent('load',{timeout:9000});
  await page.getByRole('button',{name:'手动更新',exact:true}).waitFor();
  assert.equal(submitting,1);
  await page.unroute(origin+'/_radar/update');
  const selector = page.getByLabel('切换资讯频道');
  assert.equal(await selector.inputValue(),'AI');
  await selector.selectOption('科技');
  await page.waitForURL(u=>u.searchParams.get('scope')==='科技');
  await selector.selectOption('AI');
  await page.waitForURL(origin+'/all');
  await page.locator('button[aria-label="收藏"]:visible').first().click();
  await page.locator('button[aria-label="取消收藏"]:visible').first().waitFor();
  await page.reload({waitUntil:'networkidle'});
  await page.locator('button[aria-label="取消收藏"]:visible').first().click();
  await page.getByRole('button',{name:'筛选',exact:true}).first().click();
  await page.getByPlaceholder('自定义',{exact:true}).fill('75');
  await page.getByRole('button',{name:'查看动态'}).click();
  await page.waitForURL(u=>u.searchParams.has('tab'));
  await page.locator('[aria-label^="取消最低评分"]:visible').first().waitFor();
  await page.waitForLoadState('networkidle');
  await shot('filtered');
  const scores = await page.locator('[aria-label^="AI 评分"]:visible').evaluateAll(els=>els.map(e=>Number(e.ariaLabel.match(/\d+/)[0])));
  assert.ok(scores.length && scores.every(s=>s>=75));
  const input = page.locator('#site-search');
  await input.fill('AI');
  await input.press('Enter');
  await page.waitForURL(u=>u.searchParams.get('q')==='AI');
  await page.locator('a[href="/github"]:visible').first().click();
  await page.waitForURL(origin+'/github');
  await page.getByRole('link',{name:'总榜',exact:true}).first().click();
  await page.waitForURL(u=>u.searchParams.get('tab')==='overall');
  await page.waitForLoadState('networkidle');
  assert.ok(await page.locator('ol a[href^="https://github.com/"]').count()>0);
  await goto('/all');
  const item = await page.locator('a[href^="/items/"]').first().getAttribute('href',{timeout:3000});
  await goto(item);
  const original = page.locator('details').filter({hasText:'查看原文摘录'}).first();
  if (await original.count()) { await original.locator('summary').click(); assert.ok(await original.locator('p').count()); }
  await shot('item');
  for (const p of ['/','/hot','/daily','/weekly','/monthly','/topics','/github','/github?tab=overall','/starred','/more','/terms','/privacy','/about','/changelog','/all?q=AI','/all?page=2']) {
    await goto(p);
    if(p==='/') {
      const labels = await page.locator('article[data-item-id] h3').allTextContents();
      assert.ok(labels.length>0 && labels.every(t=>/\p{Script=Han}/u.test(t)));
      assert.equal(await page.locator('#hot-topics').count(),1);
    }
    if(['/','/daily','/hot','/topics','/github'].includes(p)) await shot(p.slice(1)||'home');
    if(p==='/topics' || p==='/hot') {
      const path = await page.locator(p==='/topics' ? 'a[href^="/topics/"]':'a[href^="/story/"]').first().getAttribute('href',{timeout:900}).catch(()=>null);
      if(path) await goto(path);
    }
  }
  await page.emulateMedia({colorScheme:'dark'});
  await goto('/all');
  await shot('dark');
  await goto('/');
  await shot('dark-home');
  await page.emulateMedia({colorScheme:'light'});
  await page.setViewportSize({width:390,height:844});
  await goto('/all');
  await shot('mobile');
  await goto('/');
  await shot('mobile-home');
  await goto('/github');
  await shot('gh-mobile');
  await goto('/more');
  await shot('tools');
  console.log('Errors',Array.from(errors).slice(0,16));
  assert.equal(errors.size,0);
} finally {
  await browser?.close();
  const sig=createHmac('sha256',key).update('stop').digest('hex');
  await fetch(origin+'/_pixel/stop',{method:'POST',headers:{'X-Pixel-Stop':sig}}).then(r=>r.text());
}
