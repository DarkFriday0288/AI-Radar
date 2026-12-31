  const knowledge=(()=>{
    const key='radar.knowledge.v1',labels=['全部','笔记','收藏','稍后读','研究报告','跟踪课题','问答','归档'];
    const safeUrl=v=>{try{const u=new URL(v);return /^https?:$/.test(u.protocol)&&!u.username&&!u.password?u.href:''}catch{return ''}};
    const cut=(v,n)=>String(v??'').slice(0,n).replace(/[\uD800-\uDBFF]$/,'');
    const idFor=v=>{let a=2166136261,b=2038074743;for(const c of String(v)){a=Math.imul(a^c.codePointAt(0),16777619);b=Math.imul(b^c.codePointAt(0),2246822519)}return (a>>>0).toString(16)+(b>>>0).toString(16)};
    const date=v=>Number.isFinite(new Date(v).getTime())?new Date(v).toISOString():'';
    const day=v=>date(v)?new Date(v).toLocaleDateString('zh-CN'):'';
    const validId=s=>typeof s==='string'&&/^[A-Za-z0-9_.-]{1,100}$/.test(s);
    function clean(r){
      if(!r||!validId(r.id)||!r.title||typeof r.title!=='string'||!Array.isArray(r.tags)||!Array.isArray(r.refs))throw Error('记录格式无效');
      return {id:r.id,title:cut(r.title,350),url:safeUrl(r.url),date:date(r.date),text:cut(r.text,20000),source:cut(r.source,110),
        type:r.type==='问答'?'问答':'归档',tags:uniq(r.tags.map(x=>cut(x,45)).filter(Boolean)).slice(0,15),
        refs:r.refs.slice(0,24).map(x=>({title:cut(x.title,350),url:safeUrl(x.url)}))};
    }
    function parse(obj){
      if(obj?.format!=='radar.knowledge.v1'||!Array.isArray(obj.cards)||obj.cards.length>2500||!Array.isArray(obj.edges)||obj.edges.length>4000)throw Error('请选择有效的知识库备份。');
      const cards=obj.cards.map(clean),edges=obj.edges.map(pair=>{
        if(!Array.isArray(pair)||pair.length!==2||!pair.every(validId)||pair[0]===pair[1])throw Error('无效的关联记录');
        return pair.slice().sort();
      });
      return {format:obj.format,cards,edges};
    }
    let book={format:key,cards:[],edges:[]},message='',blocked=false,filter='',type='全部',active='',page=0,connecting=false,removing=false;
    let chosen=new Set(),index=[],map=new Map();
    try{const raw=localStorage.getItem(key);if(raw)book=parse(JSON.parse(raw))}catch{blocked=true;message='原知识库无法读取，未覆盖原始数据。请检查浏览器存储。'}
    function commit(next){
      if(blocked)throw Error('知识库当前只读。');
      try{localStorage.setItem(key,JSON.stringify(next))}catch{throw Error('存储空间不足，未保存。请先备份或释放浏览器空间。')}
      book=next;
    }
    function collect(){
      const all=new Map(book.cards.map(r=>[r.id,r]));
      for(const e of inbox.qaSaved()){
        const r=e.item;
        const categories=[...(e.note||r.uid.startsWith('m_')?['笔记']:[]),...(e.star?['收藏']:[]),...(e.later?['稍后读']:[])];
        all.set('i-'+r.uid,{id:'i-'+r.uid,uid:r.uid,title:r.title,url:r.url,source:r.source,date:date(e.updated),categories,
          type:categories[0]||'笔记',text:uniq([e.note?'个人笔记 · '+e.note:'',r.intro,r.desc].filter(Boolean)).join('\n\n'),tags:e.tags,refs:[]});
      }
      investigations.reports().forEach((r,i)=>{
        const id='r-'+idFor(r.asOf+r.question);
        const analysis=[...(r.review?.items||[]),...(r.crossChecks||[])].map(f=>f.label+' · '+f.text);
        const findings=r.sections.flatMap(s=>s.findings.map(f=>f.claim)),lines=[r.plain?.takeaway,...r.answer.map(a=>a.text),...analysis,...findings,r.gap];
        all.set(id,{id,report:i,title:r.question,source:'深度研究',date:r.asOf,type:'研究报告',text:cut(uniq(lines.filter(Boolean)).join('\n'),12000),tags:r.terms||[],refs:r.evidence.map(t=>({title:t.title,url:safeUrl(t.url)}))});
      });
      for(const t of tracking.context()){
        const id='t-'+idFor(t.id),selected=t.items.filter(x=>x.pinned),material=selected.length?selected:t.items.slice(0,6);
        const text=[...t.notes.map(n=>day(n.date)+' 个人结论 · '+n.text),...material.map(x=>day(x.date)+' '+x.title+' '+x.text)];
        all.set(id,{id,topic:t.id,title:t.title,date:t.asOf,source:'课题追踪',type:'跟踪课题',tags:t.terms,text:cut(text.join('\n'),12000),refs:material.map(x=>({title:x.title,url:x.url}))});
      }
      return [...all.values()].sort((a,b)=>(Date.parse(b.date)||0)-(Date.parse(a.date)||0));
    }
    function asDoc(r){
      return {url:r.url,links:r.refs||[],body:{title:cut(r.title,350),source:cut(r.type+' · '+r.source,110),date:day(r.date),text:cut(r.text,2600)}};
    }
    const rows=()=>collect().map(asDoc);
    function record({q,reply,refs}){
      try{
        const id='q-'+idFor(q+reply.answer),card=clean({id,type:'问答',title:q,text:reply.answer,source:reply.model,date:new Date().toISOString(),tags:['DeepSeek'],
          refs:refs.map(r=>({title:r.body.title,url:r.url||r.links?.[0]?.url}))});
        if(book.cards.some(x=>x.id===id))return '本次问答已在知识库中。';
        if(book.cards.length>=2500)throw Error('请先导出并整理知识库。');
        const links=refs.filter(x=>x.url).map(x=>safeUrl(x.url)).filter(Boolean),edges=book.edges.slice();
        for(const x of collect())if(x.url&&links.includes(safeUrl(x.url))&&edges.length<4000)edges.push([id,x.id].sort());
        commit({...book,cards:[card,...book.cards],edges});
        return '已保存到知识库，含回答与来源目录。';
      }catch(e){return e.message}
    }
    const btn=(act,text,id='',c='')=>'<button type="button" data-kb="'+act+'" data-value="'+esc(id)+'" class="'+c+'">'+text+'</button>';
    function refresh(){
      index=collect();map=new Map(index.map(x=>[x.id,x]));
      chosen=new Set([...chosen].filter(id=>map.has(id)));
      if(!map.has(active))active=index[0]?.id||'';
    }
    function show(msg=''){
      const node=desk.querySelector('#kb-status');message=msg;if(node)node.textContent=msg;
    }
    function words(r){
      const raw=(r.title+' '+r.tags.join(' ')).normalize('NFKC').toLowerCase();
      const terms=raw.match(/[a-z][a-z0-9._+-]{1,}|[\u3400-\u9fff]{2,}/g)||[];
      return new Set([...terms.flatMap(w=>w.length>2&&/^[\u3400-\u9fff]/.test(w)?Array.from(w.slice(1),(_,i)=>w.slice(i,i+2)):[w]),...r.tags.map(x=>x.toLowerCase())]
        .filter(t=>!['and','that','from','how','for','the','with','项目','哪些','如何','一个','什么','最新','最近','研究','进展','哪些','可以','报告','介绍','使用','问题'].includes(t)).slice(0,110));
    }
    const edge=(a,b)=>JSON.stringify([a,b].sort());
    const neighbors=id=>new Set(book.edges.filter(pair=>pair.includes(id)).map(pair=>pair.find(x=>x!==id)).filter(x=>map.has(x)));
    function related(r){
      const linked=neighbors(r.id),tokens=words(r),urls=new Set([r.url,...r.refs.map(x=>x.url)].filter(Boolean));
      const rows=[];
      for(const other of index){
        if(other.id===r.id||linked.has(other.id))continue;
        const shared=[...words(other)].filter(x=>tokens.has(x));
        const same=[other.url,...other.refs.map(x=>x.url)].some(u=>u&&urls.has(u));
        const tags=other.tags.filter(x=>r.tags.includes(x));
        const near=r.uid&&other.uid&&[inbox.lookup(r.uid)?.semanticNear?.[0]===other.uid,inbox.lookup(other.uid)?.semanticNear?.[0]===r.uid].some(Boolean);
        const score=(same?80:0)+(near?30:0)+tags.length*12+shared.reduce((v,t)=>v+(t.length>3?4:1),0);
        if(score>1)rows.push({other,score,reason:same?'共同出处':near?'MiniLM 相似':tags.length?'共同标签 · '+tags.slice(0,2).join('、'):'共同词 · '+shared.slice(0,3).join('、')});
      }
      return rows.sort((a,b)=>b.score-a.score).slice(0,5);
    }
    const pairRow=(x,label,manual=false)=>'<div class="kb-match"><div><small>'+esc(label)+'</small>'+btn('go',esc(x.title),x.id)+'</div>'+btn(manual?'unlink':'link',manual?'解除':'关联',x.id)+'</div>';
    function detail(r){
      if(!r)return '<div class="kb-empty"><h3>开始积累自己的资料</h3><p>收藏文章、记录笔记、追踪课题，或在问答后点击「存入知识库」。</p>'+button('rd-see','view',9,'去读精选简报 '+icon('arrow',14))+'</div>';
      const linked=neighbors(r.id),matches=related(r);
      const tags=r.tags.map(t=>btn('tag','#'+esc(t),t)).join('');
      const edit=r.uid?'<button type="button" data-ib="edit" data-id="'+esc(r.uid)+'">编辑笔记</button>':r.topic?btn('topic','查看追踪'):r.report!==undefined?btn('report','打开报告'):'';
      const archived=book.cards.some(x=>x.id===r.id);
      const controls=btn('ask','问 DeepSeek','','kb-primary')+edit+(archived?btn('remove',removing?'确认删除归档':'删除归档'):btn('pin','保留快照'))+
        '<button type="button" data-study-topic="'+esc(cut(r.title,180))+'">深入研究</button>';
      return '<div class="kb-type">'+esc(r.type)+' · '+esc(r.source)+' · '+esc(day(r.date))+'</div><h3>'+esc(r.title)+'</h3>'+
        '<div class="kb-row">'+controls+'</div><div class="kb-tags">'+tags+'</div>'+
        '<div class="kb-text">'+esc(r.text||'此条仅保存了标题和链接。')+'</div>'+link(r.url,r.url?'打开原文 ↗':'')+
        (r.refs.length?'<details class="kb-refs"><summary>'+r.refs.length+' 条来源</summary>'+r.refs.map((x,i)=>'<div>['+(i+1)+'] '+link(x.url,x.title)+'</div>').join('')+'</details>':'')+
        '<div class="kb-row kb-divider"><b>已关联 · '+linked.size+'</b>'+btn('connect',connecting?'结束关联':'手动关联')+(linked.size?btn('together','对比关联资料'):'')+'</div>'+
        (connecting?'<p>请在列表内点击目标旁的「关联」，可先用关键词筛选。</p>':'')+
        [...linked].map(k=>pairRow(map.get(k),map.get(k).type,true)).join('')+
        '<div class="kb-divider"><b>可能相关</b><small>依据来源、标签、词语或本地语义匹配</small></div>'+
        (matches.map(x=>pairRow(x.other,x.reason)).join('')||'<p>暂时没有匹配资料，可自行建立关联。</p>');
    }
    function list(){
      const q=filter.toLowerCase().trim().split(/\s+/).filter(Boolean);
      const filtered=index.filter(r=>(type==='全部'||(r.categories||[r.type]).includes(type))&&q.every(t=>[r.title,r.text,r.source,...r.tags,...r.refs.map(x=>x.title)].join(' ').toLowerCase().includes(t)));
      const pages=Math.max(1,Math.ceil(filtered.length/12));page=Math.min(Math.max(0,page),pages-1);
      const html=filtered.slice(page*12,page*12+12).map(r=>'<div class="kb-item" data-active="'+(active===r.id)+'">'+
        '<input type="checkbox" data-kb-select="'+esc(r.id)+'" aria-label="选中 '+esc(r.title)+'" '+(chosen.has(r.id)?'checked':'')+'>'+
        btn('pick','<small>'+esc(r.type)+' · '+esc(day(r.date))+'</small>'+esc(r.title),r.id,'kb-title')+
        (connecting&&r.id!==active?btn('link','关联',r.id):'')+'</div>').join('');
      desk.querySelector('#kb-list').innerHTML=(html||'<p>没有符合条件的资料。</p>')+'<div class="kb-row"><small>'+filtered.length+' 条 · '+(page+1)+' / '+pages+'</small>'+(page?btn('prev','上一页'):'')+(page+1<pages?btn('next','下一页'):'')+'</div>';
    }
    function view(){
      if(state.v!==12)return;
      refresh();
      byId('browse').innerHTML='<div class="kb-wrap"><div class="kb-row kb-head"><h2>个人知识库</h2><small>'+index.length+' 条资料 · '+book.edges.filter(([a,b])=>map.has(a)&&map.has(b)).length+' 个关联</small><i></i>'+
        '<button data-ib="add" data-id="" class="kb-primary" type="button">'+icon('plus',14)+'写笔记</button>'+btn('backup','导出知识库')+btn('restore','导入备份')+'<input id="kb-file" type="file" accept=".json" hidden></div>'+
        '<p>汇集此浏览器的笔记、收藏、稍后读、研究、追踪和主动保存的问答。保留快照可在原记录移除后继续查阅。导出文件包含私人内容，请妥善保管。</p>'+
        '<div role="status" id="kb-status">'+esc(message)+'</div><div class="kb-grid"><section><div class="kb-row kb-search"><input id="kb-search" type="search" placeholder="搜索标题、正文、标签和出处" aria-label="搜索知识库" value="'+esc(filter)+'"><select id="kb-kind" aria-label="知识类型">'+labels.map(t=>'<option '+(type===t?'selected':'')+'>'+t+'</option>').join('')+'</select></div>'+
        '<div class="kb-row">'+btn('batch','对比所选 · '+chosen.size+'/8')+(chosen.size?btn('clear','清空选择'):'')+'</div><div id="kb-list"></div></section>'+
        '<section id="kb-detail">'+detail(map.get(active))+'</section></div></div>';
      list();
    }
    function backup(){
      const cards=new Map(book.cards.map(r=>[r.id,r]));
      for(const r of index)cards.set(r.id,clean(r));
      const file={...book,cards:[...cards.values()]};
      parse(file);
      const a=document.createElement('a'),url=URL.createObjectURL(new Blob([JSON.stringify(file)],{type:'application/json'}));
      a.href=url;a.download='知识库-'+feed.asOf.slice(0,10)+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
      show('已导出当前知识条目、出处与关联。恢复为存档快照，持续追踪规则请在课题追踪页单独备份。');
    }
    async function restore(file){
      if(!file)return;
      try{
        if(file.size>8*1024*1024)throw Error('备份超过 8 MB。');
        const imported=parse(JSON.parse(await file.text())),cards=new Map(book.cards.map(r=>[r.id,r]));
        for(const r of imported.cards)if(!cards.has(r.id))cards.set(r.id,r);
        const edges=new Map([...book.edges,...imported.edges].map(x=>[JSON.stringify(x),x]));
        const next=parse({format:key,cards:[...cards.values()],edges:[...edges.values()]});
        commit(next);message='已合并备份。当前笔记和课题未被覆盖。';
      }catch(e){message='未导入。'+e.message}
      view();
    }
    desk.addEventListener('input',e=>{if(e.target.id==='kb-search'){filter=e.target.value;page=0;list()}});
    desk.addEventListener('change',e=>{
      const t=e.target;
      if(t.id==='kb-kind'){type=t.value;page=0;list()}
      if(t.id==='kb-file')restore(t.files[0]);
      if(t.dataset.kbSelect){
        const k=t.dataset.kbSelect;
        if(t.checked&&chosen.size>=8){t.checked=false;show('一次最多选择 8 条资料。');return}
        if(t.checked)chosen.add(k);else chosen.delete(k);view();
      }
    });
    desk.addEventListener('click',e=>{
      const b=e.target.closest('button[data-kb]');if(!b)return;
      const {kb:op,value:k}=b.dataset,r=map.get(active);
      message='';
      if(op!=='remove')removing=false;
      try{
        if(op==='restore'){desk.querySelector('#kb-file').click();return}
        if(op==='backup'){backup();return}
        if(op==='next'||op==='prev'){page+=op==='next'?1:-1;list();return}
        if(op==='go'||op==='pick'){
          if(op==='go'){type='全部';filter='';page=Math.max(0,Math.floor(index.findIndex(x=>x.id===k)/12))}
          active=k;connecting=false;
        }
        if(op==='clear')chosen.clear();
        if(op==='connect')connecting=!connecting;
        if(op==='tag'){filter=k;type='全部';page=0}
        if(op==='link'||op==='unlink'){
          if(!map.has(k)||active===k)return;
          const edges=book.edges.filter(pair=>JSON.stringify(pair)!==edge(active,k));
          if(op==='link')edges.push([active,k].sort());
          commit(parse({...book,edges}));message=op==='link'?'双向关联已保存。':'已解除关联。';
        }
        if(op==='topic'){tracking.show(r.topic);return}
        if(op==='report'){if(!investigations.openReport(r.report))show('请等当前研究结束后再打开报告。');return}
        if(op==='pin'){commit(parse({...book,cards:[...book.cards,clean(r)]}));message='已保留本地快照。原始资料更新时优先显示最新内容。'}
        if(op==='remove'){
          if(!removing){removing=true;view();return}
          const keep=r.uid||r.topic||r.report!==undefined;
          commit({...book,cards:book.cards.filter(x=>x.id!==active),edges:keep?book.edges:book.edges.filter(p=>!p.includes(active))});
          removing=false;message=keep?'已移除快照，原始资料仍然保留。':'已删除此归档。';
        }
        if(['ask','batch','together'].includes(op)){
          const docs=(op==='ask'?[r]:op==='batch'?[...chosen].map(id=>map.get(id)):[r,...[...neighbors(active)].map(id=>map.get(id))]).filter(Boolean).slice(0,8);
          if(!docs.length){show('先勾选列表中的资料。');return}
          qa.open(docs.map(asDoc),docs.length>1?'对照资料，梳理共同结论、意见分歧和仍需验证的部分。请区分笔记与原始出处。':'请通俗解释这份资料的关键信息和实际用途，说明仍需验证的内容。');return;
        }
        view();
        if((op==='pick'||op==='go')&&desk.clientWidth<760)desk.querySelector('#kb-detail').scrollIntoView({block:'start'});
      }catch(e){show(e.message)}
    });
    window.addEventListener('storage',e=>{
      if(e.key===key&&e.newValue){try{book=parse(JSON.parse(e.newValue));view()}catch{blocked=true}}
    });
    return {view,rows,record};
  })();
