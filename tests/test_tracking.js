// node --test tests/test_tracking.js  — in-memory snapshots only
'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm');
const source=require('node:fs').readFileSync(require('node:path').join(__dirname,'..','desktop','js','tracking.js'),'utf8');
const day=n=>new Date(Date.UTC(2026,0,n,8)).toISOString();
const row=(id,title='Codex Cloud',extra={})=>({uid:String(id),title,url:'https://example.test/'+id,
  time:day(1),desc:'First version',score:70,source:'Test',...extra});
function setup(items,asOf=day(2),stored=null){
  const events={},browse={},status={scrollIntoView(){}},state={v:11},boxes={};
  const desk={addEventListener:(name,f)=>{events[name]=f},querySelector:s=>s==='#tk-status'?status:boxes[s]??(boxes[s]={})};
  const calls=[],feed={asOf,items,community:{}};
  const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
  const env={
    desk,state,feed,esc,num:String,URL,link:(url,text)=>esc(text),byId:()=>browse,
    localStorage:{getItem:()=>stored,setItem:(k,v)=>{stored=v}},
    qa:{open:(rows,question)=>calls.push({rows,question})},save(){},paint:()=>env.tracking.view(),confirm:()=>true,
    FormData:class{constructor(f){this.fields=f.fields}get(k){return this.fields[k]||''}has(k){return Boolean(this.fields[k])}}
  };
  vm.runInNewContext(source+'\nthis.tracking=tracking;',env);
  const click=dataset=>events.click({target:{closest:()=>({dataset})}});
  const act=(tk,value='')=>click({tk,value});
  const submit=(id,fields)=>events.submit({target:{id,fields},preventDefault(){}});
  const make=(fields={})=>{act('create');submit('tk-form',{title:'Codex Cloud',terms:'Codex',...fields})};
  const pick=tkPick=>events.change({target:{dataset:{tkPick},checked:true}});
  return {click,act,submit,make,pick,feed,env,events,browse,status,calls,api:env.tracking,raw:()=>stored,
    read:()=>JSON.parse(stored)?.topics[0],sync:(n,items)=>{feed.asOf=day(n);feed.items=items;env.tracking.sync()}};
}

test('only later snapshots count, replays and offline rebuilds are idempotent',()=>{
  const h=setup([row(1)]);h.make();
  const baseline=h.raw();
  h.sync(2,[row(1),row(2)]);h.sync(1,[row(3)]);
  assert.equal(h.raw(),baseline);
  h.sync(3,[row(1,'Codex Cloud',{score:90,intro:'AI summary'}),row(2)]);
  assert.equal(h.read().added,1);assert.equal(h.read().changed,0);
  const second=setup([row(1),row(2)],day(3),h.raw());
  second.api.sync();assert.equal(second.raw(),h.raw());
  h.sync(4,[row(2,'Codex Cloud',{desc:'Correction'})]);
  assert.equal(h.read().changed,1);
  assert.match(h.read().items[0].before.text,/First version/);
  h.act('analyze');assert.equal(h.calls[0].rows.length,2);assert.match(h.calls[0].rows[0].body.text,/Correction/);
  h.act('read');assert.equal(h.read().readAt,day(4));assert.equal(h.read().added+h.read().changed,0);
  h.sync(5,[row(1),row(2,'Codex Cloud',{desc:'Correction'})]);
  assert.equal(h.read().added+h.read().changed,0);
});

test('phrase matching, all/any, exclusions, starter IDs and filter changes',()=>{
  const h=setup([row(1,'OpenAI Codex Cloud'),row(2,'OpenAI Codex'),row(3,'云开发'),row(4,'Codex Cloud 招聘'),row(5,'AI')]);
  h.click({trackTopic:'云开发',trackIds:'3,4'});h.submit('tk-form',{title:'云开发',terms:'Codex，Cloud',all:'on',exclude:'招聘'});
  assert.deepEqual(h.read().items.map(r=>r.uid),['3','1']); // start with the requested seed on ties
  h.act('edit');h.submit('tk-form',{title:'AI 课题',terms:'ai'});
  assert.equal(h.read().matches,3); // two starting IDs plus literal AI, excluding OpenAI
  assert.equal(h.read().added,0);
  const ctx=h.api.context()[0];ctx.items[0].title='changed outside';
  assert.notEqual(h.api.context()[0].items[0].title,'changed outside');
  h.api.show(ctx.id);assert.match(h.browse.innerHTML,/AI 课题/);
});

test('HN and other community evidence remain distinct, with traceable links',()=>{
  const h=setup([row(1),row(2,'Codex Cloud',{source:'V2EX',desc:'我质疑这次结果'}),
    row(3,'Codex Cloud',{source:'Reddit · r/linux',desc:'原媒体 · Reddit'}),
    row(4,'Codex Cloud',{source:'Hacker News',desc:'8 分 · 2 条评论'})]);
  h.feed.community[row(1).url]={comments:[{url:'https://news.ycombinator.com/item?id=1',text:'I agree with the author.',author:'Ada'}]};
  h.make();h.act('tab','voices');
  assert.match(h.browse.innerHTML,/支持线索/);assert.match(h.browse.innerHTML,/质疑线索/);
  h.feed.community[row(1).url].comments.push({url:'https://news.ycombinator.com/item?id=2',text:'I agree but I doubt this part.',author:'Lee'});
  h.sync(3,h.feed.items);assert.equal(h.read().changed,1);
  h.act('tab','voices');assert.match(h.browse.innerHTML,/中性或未判明/);
  h.act('compare');assert.equal(h.calls[0].rows.length,3);
  assert.ok(h.calls[0].rows.every(r=>r.url.startsWith('https://')));
  h.feed.community={};h.sync(4,h.feed.items);assert.equal(h.read().changed,1);
});

test('pinned items, linked notes and high-score memories outlive rotation',()=>{
  const h=setup(Array.from({length:95},(_,i)=>row(i)));h.make();
  assert.equal(h.read().items.length,56);
  h.act('pin','1');h.pick('1');h.act('tab','memory');h.submit('tk-note',{text:'Personal conclusion'});
  h.sync(40,[row(101)]);
  const t=h.read();
  assert.ok(t.items.some(r=>r.uid==='1'&&r.pinned));assert.equal(t.items.length,10);
  assert.equal(t.notes[0].refs[0].url,row(1).url);
  h.pick('1');h.act('ask');assert.equal(h.calls[0].rows.length,1);
  assert.doesNotMatch(JSON.stringify(h.calls),/Personal conclusion/);
  h.sync(41,[row(88),row(101)]);assert.equal(h.read().added,1);
});

test('selected history and automatic comparisons use at most eight materials',()=>{
  const h=setup([row(1)]);h.make();
  h.sync(3,Array.from({length:12},(_,i)=>row(i+2)));
  for(let i=2;i<=10;i++)h.pick(String(i));
  h.act('ask');h.act('analyze');
  assert.deepEqual(h.calls.map(c=>c.rows.length),[8,8]);
  assert.ok(h.calls[1].rows.some(r=>r.url===row(1).url));
});

test('malformed backups, stale writes, blocked storage and HTML injection are handled safely',()=>{
  const h=setup([row(1,'Codex <img src=x>'),row(2,'Codex',{url:'javascript:foo()'})]);
  h.make({title:'"><svg onload="bad">'});assert.equal(h.read().matches,1);
  assert.doesNotMatch(h.browse.innerHTML,/<img|<svg/);
  const data=JSON.parse(h.raw());data.topics[0].items[0].url='javascript:alert(1)';
  const bad=setup([],day(3),JSON.stringify(data));bad.api.sync();assert.equal(bad.api.context().length,0);
  const old=h.raw();h.env.localStorage.getItem=()=>old+' ';
  h.sync(4,[row(3)]);assert.equal(h.raw(),old);
  const quota=setup([row(1)]);quota.env.localStorage.setItem=()=>{throw new Error('Quota')};
  quota.make();assert.equal(quota.raw(),null);assert.match(quota.status.textContent,/存储/);
});

test('backup requires confirmation, rejects malformed URLs and preserves saved notes',async()=>{
  const backup=setup([row(1)]);backup.make();
  backup.submit('tk-note',{text:'Personal note'});
  const h=setup([row(2)]);h.make({title:'old'});const original=h.raw();
  async function restore(payload){
    h.events.change({target:{id:'tk-import',files:[{size:payload.length,text:async()=>payload}]}});
    await new Promise(resolve=>setImmediate(resolve));
  }
  h.env.confirm=()=>false;
  await restore(backup.raw());assert.equal(h.raw(),original);
  h.env.confirm=()=>true;
  await restore(backup.raw().replace('https://example.test/','javascript:'));
  assert.equal(h.raw(),original);
  await restore(backup.raw());assert.equal(h.read().notes[0].text,'Personal note');
});

test('related news remains grouped and all eligible reports are selectable',()=>{
  const h=setup([row(1),row(2),row(3)]);
  h.feed.digest={stories:[{ids:['1','2']}]};
  h.make();assert.match(h.browse.innerHTML,/展开另外 1 篇报道/);
  h.pick('1');h.pick('2');h.act('ask');assert.equal(h.calls[0].rows.length,2);
});
