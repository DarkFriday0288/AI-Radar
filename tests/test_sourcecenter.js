// Local DOM and bridge doubles only. Run with node --test tests/test_sourcecenter.js.
'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm');
const source=require('node:fs').readFileSync(require('node:path').join(__dirname,'..','desktop','js','sourcecenter.js'),'utf8');
function launch(stored=null){
  const listeners={},boxes={},browse={},calls=[];
  const el=name=>boxes[name]??(boxes[name]={dataset:{},focus(){},scrollIntoView(){}});
  const desk={addEventListener:(name,fn)=>listeners[name]=fn,querySelector:()=>null,querySelectorAll:()=>[]};
  const definitions=[
    {name:'技术日报',group:'科技',enabled:true},{name:'商业研究',group:'商业',enabled:true},
    {name:'<设计>&周刊',group:'设计',enabled:false,custom:true}
  ].map((s,i)=>({...s,mode:'feed',host:'example.org',url:'https://example.org/'+i}));
  const feed={asOf:'2026-12-25T10:00:00+08:00',catalog:{version:'1',channels:['科技'],rows:definitions},
    sources:[{name:'技术日报',count:12,latest:'2026-12-25T05:00:00+08:00',status:'ok'},
      {name:'商业研究',count:0,latest:'2026-11-29T05:00:00+08:00',status:'error',error:'<地址有误>'}]};
  const env={document:{getElementById:el},desk,state:{v:13},feed,byId:()=>browse,location:{pathname:'/workbench'},
    localStorage:{getItem:()=>stored,setItem:(k,v)=>stored=v},stamp:x=>x||'—',link:(url,title)=>title,
    esc:x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;'),
    async localAction(category,payload){
      assert.equal(category,'sources');calls.push(payload);
      if(payload.action==='preview')return {preview:{count:1,rows:[{title:'文章预览',time:'2026-12-25'}]}};
      if(payload.action==='review')return {review:{changes:[{name:'商业研究',action:'暂停'}],ignored:0}};
      const rows=definitions.filter(s=>s.name!==payload.name).map(s=>
        payload.names?.includes(s.name)?{...s,enabled:payload.enabled}:s);
      return {catalog:{...feed.catalog,version:'2',rows},message:'成功'};
    }};
  vm.runInNewContext(source+'\nthis.api=sourceCenter;',env);
  env.api.view();
  const click=(sc,index='')=>listeners.click({target:{closest:()=>({dataset:{sc,index}})}});
  const filter=(scf,value)=>listeners.change({target:{dataset:{scf},value}});
  const input=(id,value)=>{el('sc-'+id).value=value;listeners.input({target:el('sc-'+id)})};
  return {browse,env,el,listeners,click,filter,input,calls,results:()=>el('sc-results').innerHTML,storage:()=>stored};
}

test('catalog browses and filters without invoking the bridge',async()=>{
  const h=launch();
  assert.match(h.results(),/&lt;设计&gt;&amp;周刊/);
  assert.doesNotMatch(h.results(),/<地址有误>/);
  await h.filter('status','error');assert.match(h.results(),/商业研究/);assert.doesNotMatch(h.results(),/技术日报/);
  h.click('reset');await h.filter('amount','many');assert.match(h.results(),/技术日报/);assert.doesNotMatch(h.results(),/商业研究/);
  h.click('reset');await h.filter('age','old');assert.match(h.results(),/商业研究/);assert.doesNotMatch(h.results(),/技术日报/);
  h.click('reset');h.input('q','日报');assert.doesNotMatch(h.results(),/商业研究/);
  assert.equal(h.calls.length,0);
});

test('batch changes require confirmation, persist locally and retain a path to restore',async()=>{
  const h=launch();
  h.click('select');h.click('disable');assert.equal(h.calls.length,0);
  assert.match(h.browse.innerHTML,/确认暂停 2 个来源/);
  await h.click('confirm');
  assert.deepEqual([...h.calls[0].names],['技术日报','商业研究']);
  assert.equal(h.calls[0].enabled,false);assert.match(h.browse.innerHTML,/手动更新生效/);
  const reopened=launch(h.storage());assert.match(reopened.browse.innerHTML,/全部来源已暂停/);
  await reopened.click('toggle','0');assert.equal(reopened.calls[0].enabled,true);
  assert.equal(reopened.calls[0].version,'2');
});

test('adding uses an explicit preview that is invalidated on edit',async()=>{
  const h=launch();
  h.click('add');h.el('sc-channel').value='科技';h.input('name','新来源');h.input('url','https://example.org/new');
  await h.click('preview');assert.match(h.browse.innerHTML,/文章预览/);assert.equal(h.calls.length,1);
  h.input('url','https://example.org/edit');assert.match(h.el('sc-add-actions').innerHTML,/验证并预览/);
  await h.click('preview');await h.click('save');
  assert.equal(h.calls.at(-1).entry.url,'https://example.org/edit');assert.equal(h.calls.at(-1).action,'add');
});

test('import review and delete may both be cancelled without a write',async()=>{
  const h=launch();
  h.el('sc-file').files=[{size:2,text:async()=>'{}'}];
  await h.listeners.change({target:h.el('sc-file')});
  assert.match(h.browse.innerHTML,/确认合并/);h.click('cancel');
  h.click('delete','2');assert.match(h.browse.innerHTML,/删除「/);h.click('cancel');
  assert.deepEqual(h.calls.map(x=>x.action),['review']);
  h.click('delete','2');await h.click('confirm');assert.equal(h.calls.at(-1).action,'delete');
});
