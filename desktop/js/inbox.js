  // Personal data is intentionally separate from the rotating feed and public snapshots.
  const inbox=(()=>{
    const key='radar.personal.v1';
    const channels=['科技','商业','产品设计','科学','学习','股票','AI','GitHub'];
    const palette=['blue','amber','violet','teal','blue','teal','violet','amber'];
    const groups={today:'今日速览',all:'全部收件',watch:'关键词关注',later:'稍后读',star:'我的收藏',notes:'我的笔记',backup:'数据管理'};
    const glyphs={
      today:'M12 3v2m0 14v2M3 12h2m14 0h2M5.6 5.6 7 7m10 10 1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0',
      all:'M2 13l4-9h12l4 9v7H2Zm0 0h6l1.5 3h5l1.5-3h6',
      later:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2',
      notes:'M5 4h8M4 5v15h15v-9M9 15l1-4L19 2l3 3-9 9-4 1Z',
      backup:'M4 6a8 3 0 1 1 16 0 8 3 0 1 1-16 0Zm0 0v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0',
      search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6',
      watch:'M3 4h9l9 9-8 8-10-10V4ZM8 8h.01',
      trend:'M3 18l6-7 4 3 8-9m-6 0h6v6',
      chip:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3',
      design:'M3 3h18v18H3zM3 9h18M10 9v12',
      branch:'M8 5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm0 14a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm13-14a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0ZM5.5 8v8m13-8c0 6-13 1-13 8',
      spark:'m10 3 2.6 7.4L20 13l-7.4 2.6L10 23l-2.6-7.4L0 13l7.4-2.6ZM19 1v6m-3-3h6',
      close:'M6 6l12 12M6 18 18 6'
    };
    Object.assign(lineIcons,glyphs);
    const symbols=['chip','brief','design','lab','book','trend','spark','branch'];
    const byUid=new Map(feed.items.map(r=>[r.uid,r]));
    const repos=new Map();
    for(const snap of [...boards.weeks,boards.overall,boards.daily,boards.monthly].filter(Boolean))for(const r of snap.rows){
      if(!repos.has(r.uid))repos.set(r.uid,{...r,kind:'项目',source:'GitHub',sections:['GitHub'],tags:[r.topic],time:snap.asOf,desc:r.summary});
    }
    const labels={...groups,...Object.fromEntries(channels.map(s=>[s,s==='AI'?'AI 前沿':s]))};
    const btn=(op,label,arg='',cls='',attrs='')=>'<button type="button" class="cursor-interaction '+cls+'" data-ib="'+op+'" data-id="'+esc(arg)+'" '+attrs+'>'+label+'</button>';
    const pill=(op,label,k,p)=>btn(op,label,k,'ib-link','aria-pressed="'+p+'"');
    const opts=(arr,selected)=>arr.map(t=>'<option value="'+esc(t)+'" '+(t===selected?'selected':'')+'>'+esc(labels[t]||t)+'</option>').join('');
    const src=(uid)=>byUid.get(uid)||repos.get(uid)||data.saved[uid]?.item;
    const empty=()=>({saved:{},read:{},terms:[]});
    let data=empty(),area='today',q='',unread=false,sort='智能推荐',period='近 7 天',page=0,tag='',form=null,warn='',toast='';
    const safeId=id=>typeof id==='string'&&/^(?:[a-f0-9]{16}|m_[a-f0-9]{12,36})$/.test(id);
    function safeUrl(s){
      if(!s)return '';
      try{const u=new URL(s);if(['http:','https:'].includes(u.protocol)&&!u.username&&!u.password)return u.href}catch{}
      return '';
    }
    function simple(r){
      return {uid:r.uid,title:String(r.title||'').slice(0,350),url:safeUrl(r.url),desc:String(r.desc||'').slice(0,500),intro:String(r.intro||'').slice(0,240),
        tags:(Array.isArray(r.tags)?r.tags:[]).slice(0,8).map(x=>String(x).slice(0,32)),sections:(Array.isArray(r.sections)?r.sections:[]).filter(x=>channels.includes(x)),
        source:String(r.source||'手动收集').slice(0,100),kind:String(r.kind||'笔记').slice(0,20),time:String(r.time||'').slice(0,32)};
    }
    const tokens=v=>uniq(String(v||'').split(/[,，、\s#]+/).map(s=>s.trim().slice(0,38)).filter(Boolean)).slice(0,20);
    const isManual=uid=>uid.startsWith('m_');
    function checked(obj){
      if(!obj||typeof obj.saved!=='object'||!obj.saved||!obj.read||!Array.isArray(obj.terms))throw Error('无法识别的备份');
      const out=empty();
      out.terms=tokens(obj.terms.join(','));
      for(const [uid,e] of Object.entries(obj.saved)){
        if(!safeId(uid)||!e?.item?.title||uid!==e.item.uid||typeof e.item.title!=='string')throw Error('备份中的条目无效');
        out.saved[uid]={item:simple(e.item),star:!!e.star,later:!!e.later,note:String(e.note||'').slice(0,12000),
          tags:tokens(Array.isArray(e.tags)?e.tags.join(','):''),updated:Number(e.updated)||Date.now()};
      }
      for(const [uid,t] of Object.entries(obj.read))if(safeId(uid)&&Number.isFinite(t))out.read[uid]=t;
      return out;
    }
    if(!feed.inline){
      try{const s=localStorage.getItem(key);if(s)data=checked(JSON.parse(s))}
      catch{warn='浏览器无法读取原有资料，新增内容请先导出备份。'}
      window.addEventListener('storage',e=>{
        if(e.key!==key||!e.newValue)return;
        try{data=checked(JSON.parse(e.newValue));if(state.v===6&&!form)view()}catch{}
      });
    }
    function persist(){
      if(!feed.inline){
        try{if(!warn.includes('读取原有')){localStorage.setItem(key,JSON.stringify(data));warn=''}}
        catch{warn='浏览器无法持久保存。请在关闭前导出备份。'}
      }
      save();
    }
    function remember(s){
      s.space={area,sort,period,unread};
      if(feed.inline){
        // The chat snapshot contains public item IDs and flags only, never free text.
        s.space.ids=Object.entries(data.saved).filter(([id,e])=>!isManual(id)&&(e.star||e.later)).slice(-140).map(([id,e])=>[id,Number(e.star)+Number(e.later)*2]);
        s.space.read=Object.keys(data.read).filter(id=>!isManual(id)).slice(-145);
      }
    }
    function restore(p){
      const h=p?.space;
      area=Object.hasOwn(labels,h?.area)?h.area:'today';
      if(['智能推荐','最新优先','高分优先'].includes(h?.sort))sort=h.sort;
      if(['近 24 小时','近 7 天','近 30 天'].includes(h?.period))period=h.period;
      unread=!!h?.unread;page=0;
      if(feed.inline&&Array.isArray(h?.ids)){
        for(const pair of h.ids){
          if(!Array.isArray(pair))continue;
          const [id,flags]=pair;if(!safeId(id)||!src(id)||isManual(id))continue;
          data.saved[id]={...data.saved[id],item:simple(src(id)),star:!!(flags&1),later:!!(flags&2),updated:data.saved[id]?.updated||0};
        }
        for(const id of (Array.isArray(h.read)?h.read:[]))if(safeId(id))data.read[id]=Date.now();
      }
    }
    function home(next='today'){area=next;page=0;q='';tag='';form=null;toast='';unread=false}
    function actions(r,tiny=false){
      const uid=r.uid,e=data.saved[uid]||{},read=!!data.read[uid];
      return '<div class="ib-actions'+(tiny?' ib-tiny':'')+'">'+pill('later',icon('later',14)+(e.later?'已加稍后读':'稍后读'),uid,!!e.later)+pill('star',icon('star',14,!!e.star)+(e.star?'已收藏':'收藏'),uid,!!e.star)+
        btn('edit',icon('notes',14)+(e.note||isManual(uid)?'编辑':'笔记'),uid,'ib-link')+pill('read',icon('check',14)+(read?'已读':'标为已读'),uid,read)+(feed.inline?'':'<button class="ib-link cursor-interaction" type="button" data-qa-topic="请通俗解释这条资料，说明实际影响、适用场景和仍需核实的地方。" data-qa-ids="'+esc(uid)+'">'+icon('spark',14)+'提问</button>'+(isManual(uid)?'':'<button type="button" class="ib-link" data-track-topic="'+esc(r.title)+'" data-track-ids="'+esc(uid)+'">追踪</button>'))+'</div>';
    }
    function project(r){
      const on=!!data.saved[r.uid]?.star;
      return btn('star',icon('star',14,on),r.uid,'ib-project','aria-pressed="'+on+'" aria-label="'+(on?'取消收藏':'收藏项目')+' '+esc(r.title)+'"');
    }
    function abstract(r,extra=false){
      const lead=r.intro||r.desc||'';
      if(!lead)return '';
      return '<p class="ib-intro">'+(r.intro?'<span class="ib-ai">AI</span>':'')+esc(lead)+'</p>'+(extra&&r.intro&&r.desc?'<details class="ib-extra"><summary class="cursor-interaction">来源摘要</summary>'+esc(r.desc)+'</details>':'');
    }
    function findText(r){
      const e=data.saved[r.uid];
      return [r.title,r.desc,r.intro,r.source,r.url,...(r.tags||[]),...(r.sections||[]),...(e?.tags||[]),e?.note].join(' ').toLowerCase();
    }
    function savedItems(){
      return Object.keys(data.saved).sort((a,b)=>data.saved[b].updated-data.saved[a].updated).map(src).filter(Boolean);
    }
    function noted(r){return isManual(r.uid)||!!data.saved[r.uid]?.note||!!data.saved[r.uid]?.tags.length}
    const matches=(r,words)=>words.some(w=>findText(r).includes(w.toLowerCase()));
    const hits=()=>data.terms.length?feed.items.filter(r=>matches(r,data.terms)):[];
    function privateList(){return ['star','later','notes'].includes(area)}
    function rows(){
      let xs,lead=false;
      if(area==='today'&&!q){
        lead=true;xs=metric.daily.map(p=>src(p.uid)).filter(Boolean);
      }else if(privateList()){
        xs=savedItems().filter(r=>area==='notes'?noted(r):data.saved[r.uid]?.[area]);
      }else if(area==='watch'){
        xs=hits().filter(r=>!tag||matches(r,[tag]));
      }else{
        const combined=new Map([...byUid,...[...repos].filter(([k])=>!byUid.has(k))]);
        for(const r of savedItems())combined.set(r.uid,r);
        xs=Array.from(combined.values()).filter(r=>!channels.includes(area)||r.sections?.includes(area));
      }
      if(!lead&&!privateList()&&area!=='watch'&&!q){
        const n={'近 24 小时':1,'近 7 天':7,'近 30 天':30}[period];
        xs=xs.filter(r=>within(r,n)||isManual(r.uid));
      }
      if(q){
        const words=q.toLowerCase().trim().split(/\s+/);
        xs=xs.filter(r=>{const text=findText(r);return words.every(w=>text.includes(w))});
      }
      if(unread)xs=xs.filter(r=>!data.read[r.uid]);
      if(!lead&&!privateList()){
        if(sort==='最新优先')xs.sort((a,b)=>Date.parse(b.time)-Date.parse(a.time));
        else if(sort==='高分优先')xs.sort((a,b)=>(b.score||0)-(a.score||0)||Date.parse(b.time)-Date.parse(a.time));
        else{
          const value=r=>(r.score||50)-Math.max(0,(now-Date.parse(r.time))/day)*3+8*Number(matches(r,data.terms))+6*Number(!!data.saved[r.uid]?.star);
          const order=xs.map(r=>[r,value(r)]).sort((a,b)=>b[1]-a[1]),freq=new Map();
          for(const p of order){const k=p[0].source,f=freq.get(k)||0;freq.set(k,f+1);p[1]-=Math.min(20,f)*3}
          xs=order.sort((a,b)=>b[1]-a[1]).map(p=>p[0]);
        }
      }
      return xs;
    }
    function rail(){
      const all=savedItems();
      const counts={today:metric.daily.length,star:all.filter(r=>data.saved[r.uid].star).length,later:all.filter(r=>data.saved[r.uid].later).length,notes:all.filter(noted).length,watch:hits().length};
      function item(k){
        const active=k===area,i=channels.indexOf(k);
        const c=i===-1?counts[k]:null;
        return btn('space','<span style="color:var(--rd-'+(palette[i]||'inherit')+')">'+icon(symbols[i]||k,16)+'</span>'+esc(labels[k])+(c!=null?'<small>'+num(c)+'</small>':''),k,'ib-navbtn',active?'aria-current="page"':'');
      }
      return '<aside class="ib-rail" aria-label="个人资料与频道"><div class="ib-group">'+['today','all','watch','later','star','notes'].map(item).join('')+'</div><h3>订阅频道</h3><div class="ib-group ib-channels">'+channels.map(item).join('')+'</div>'+(!feed.inline?'<div class="ib-group ib-last">'+item('backup')+'</div>':'')+'</aside>';
    }
    function headline(r){
      return r.url?'<a class="ib-title" data-opened="'+esc(r.uid)+'" target="_blank" rel="noreferrer noopener" href="'+esc(safeUrl(r.url))+'">'+esc(r.title)+' <span>↗</span></a>':'<strong class="ib-title">'+esc(r.title)+'</strong>';
    }
    function record(r){
      const uid=r.uid,e=data.saved[uid],read=!!data.read[uid];
      const channel=(area==='today'&&!q?metric.daily.find(x=>x.uid===uid)?.channel:null)||(channels.includes(area)?area:r.sections?.[0])||'手记';
      const accent=palette[channels.indexOf(channel)]||'amber';
      const note=e?.note?'<p class="ib-notetext">'+esc(e.note)+'</p>':'';
      const badges=e?.tags?.length?'<div class="ib-tags">'+e.tags.map(t=>btn('tag','#'+esc(t),t)).join('')+'</div>':'';
      const date=isManual(uid)?new Date(r.time).toLocaleDateString('zh-CN'):stamp(r.time,false);
      return '<article class="ib-entry" data-uid="'+esc(uid)+'" data-read="'+read+'" style="--ink:var(--rd-'+accent+')"><div class="ib-meta"><span class="ib-label">'+esc(channel)+'</span><span>'+esc(r.source)+'</span><time>'+esc(date)+'</time>'+(read?'<span>已读</span>':'')+'</div>'+headline(r)+abstract(r)+note+badges+'<div class="ib-foot">'+(r.rating?rating(r,'small'):'')+actions(r)+'</div></article>';
    }
    function results(){
      const xs=rows(),lead=area==='today'&&!q,per=lead?8:feed.inline?5:12;
      const pages=Math.max(1,Math.ceil(xs.length/per));page=Math.min(Math.max(0,page),pages-1);
      const range=xs.slice(page*per,(page+1)*per);
      const refs=range.map(record).join('');
      const head=lead?'':('<div class="ib-pager"><span>'+num(xs.length)+' 条'+(q?'匹配':'')+'</span><span class="rd-spacer"></span>'+btn('page','上一页',-1,'rd-pg',page?'':'disabled')+'<span>'+(page+1)+' / '+pages+'</span>'+btn('page','下一页',1,'rd-pg',page+1===pages?'disabled':'')+'</div>');
      const message=unread?'当前范围暂无未读内容。':q?'没有匹配的内容，试试更短的关键词。':area==='watch'?'输入感兴趣的词，自动汇集标题和摘要中命中的内容。':area==='notes'?'试试「收集」记下想法，或在文章下方写笔记。':area==='star'?'在文章或 GitHub 热榜点击「收藏」，即可保留到这里。':area==='later'?'在文章下方点击「稍后读」，组成自己的阅读清单。':'当前范围没有资料，可以扩大时间范围。';
      byId('inbox-results').innerHTML=head+(refs||'<div class="ib-empty">'+icon('book',28)+'<p>'+message+'</p>'+btn('space','查看今日速览','today','rd-pg')+'</div>');
    }
    function editor(){
      const e=data.saved[form.id],r=src(form.id),manual=!r||isManual(form.id);
      return '<form class="ib-editor" id="rd-ib-editor"><div class="ib-line"><h3>'+(r?'编辑资料':'快速收集')+'</h3><span class="rd-spacer"></span>'+btn('cancel',icon('close',18),'','ib-link','aria-label="关闭编辑"')+'</div>'+
        (manual?'<label>链接（可选）<input type="url" name="url" autocomplete="off" maxlength="2000" placeholder="https://…" value="'+esc(r?.url)+'"></label><label>标题<input name="title" autocomplete="off" maxlength="240" placeholder="可从网址或笔记自动提取" value="'+esc(r?.title)+'"></label>':'<strong>'+esc(r.title)+'</strong>')+
        '<label>笔记<textarea name="note" maxlength="12000" rows="3" placeholder="记下要点、想法或待读问题">'+esc(e?.note)+'</textarea></label><label>标签<input name="tags" autocomplete="off" maxlength="240" placeholder="用空格或逗号分隔" value="'+esc(e?.tags?.join(' '))+'"></label>'+
        '<div class="ib-line"><label><input type="checkbox" name="star" '+((e?e.star:true)?'checked':'')+'>收藏</label><label><input type="checkbox" name="later" '+(e?.later?'checked':'')+'>稍后读</label><span class="rd-spacer"></span>'+
        (e?btn('remove',form.pending?'确认移除':'移除记录',r.uid,'ib-remove'):'')+'<button type="submit" class="cursor-interaction ib-mainbtn">保存</button></div><p class="ib-hint">'+(feed.inline?'预览手记仅在当前页面有效。长期保存请用本地完整版。':'仅保存在此浏览器，可在「数据管理」导出备份。')+'</p><div role="alert" id="rd-ib-error"></div></form>';
    }
    function backup(){
      return '<section class="ib-backup"><h3>个人资料备份</h3><p>收藏、链接、笔记、稍后读、关键词和已读状态保存在当前浏览器。清除浏览器数据或更换电脑前请导出备份。</p><div class="ib-line">'+btn('export','导出 JSON 备份','','ib-mainbtn')+btn('markdown','导出 Markdown','','rd-pg')+'</div><h3>合并备份</h3><p>仅添加本地没有的记录。已有笔记优先保留。备份文件可能含私人内容，请妥善保存。</p><input type="file" accept=".json,application/json" id="rd-ib-import" aria-label="选择备份文件"><h3>手动更新与订阅</h3><p>点击右上角「更新一次」即可联网采集一轮并查看进度。浏览器无法启动采集时，可在项目目录运行 <code>python -X utf8 -B src/radar.py --open</code>。直接打开或刷新工作台只读取已有数据。</p><p>在项目目录运行 <code>python -X utf8 -B src/subscriptions.py</code> 可添加、暂停或恢复公开 RSS 或 Atom 来源，变更在下次手动更新后生效。</p>'+button('rd-pg','view',feed.inline?4:13,'管理信息源')+'</section>';
    }
    function overview(){
      const block=feed.pulse.day;
      const topics=['大模型与推理','科技与硬件','商业与投融资','股票市场'];
      const picks=uniq([...topics.map(t=>block.industries.find(r=>r.name===t)).filter(Boolean),...block.industries]).slice(0,4);
      if(!picks.length)return '';
      const spark=(r,i)=>{
        const peak=Math.max(1,...r.daily);
        const pts=r.daily.map((v,j)=>[3+j*19,33-29*v/peak]);
        const path=pts.map(([x,y],j)=>(j?'L':'M')+x+' '+y.toFixed(1)).join(' ');
        const svg='<svg aria-hidden="true" viewBox="0 0 120 38" preserveAspectRatio="none"><path d="'+path+' L117 38 H3 Z" fill="currentColor" opacity=".09"/><path d="'+path.split(' L117')[0]+'" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" vector-effect="non-scaling-stroke" fill="none"/><path d="M98 '+pts[5][1]+' L117 '+pts[6][1]+'" stroke="currentColor" stroke-dasharray="2 3" stroke-width="1.8" fill="none" vector-effect="non-scaling-stroke"/></svg>';
        const inner='<span>'+esc(r.name)+'</span><div><strong>'+num(r.count)+'</strong><small>条</small>'+svg+'</div>';
        return btn('trend',inner,block.industries.indexOf(r),'ib-overitem','style="--accent-ib:var(--rd-'+['blue','teal','violet','amber'][i]+')" aria-label="'+esc(r.name)+'，24 小时收录 '+r.count+' 条，查看趋势"');
      };
      return '<section class="ib-overview"><div class="ib-paneltitle"><strong>行业速览</strong><span>近 24 小时收录量 · 近 7 日走势</span><span class="rd-spacer"></span>'+button('rd-see','view',7,'全部趋势 '+icon('arrow',13))+'</div><div class="ib-sparks">'+picks.map(spark).join('')+'</div></section>';
    }
    function view(){
      const lead=area==='today',personal=privateList();
      const watch=area==='watch'?'<form id="rd-ib-watch" class="ib-watch"><label>关注词<input name="terms" maxlength="300" autocomplete="off" placeholder="例如 端侧推理、消费电子、交互设计" value="'+esc(data.terms.join(' '))+'"></label><button class="ib-mainbtn cursor-interaction" type="submit">保存关注</button></form><div class="ib-tags">'+data.terms.map(t=>pill('keyword',esc(t),t,tag===t)).join('')+'</div>':'';
      const chips=lead&&!form?'<div class="ib-signal">'+icon('trend',16)+'<b>24h 热词</b>'+feed.pulse.day.terms.slice(0,5).map((t,i)=>btn('hot',esc(t.name)+' <small>'+num(t.count)+'</small>',i)).join('')+'</div>':'';
      const controls='<div class="ib-filters"><label class="ib-search">'+icon('search',16)+'<input type="search" id="rd-ib-search" aria-label="搜索资料" placeholder="'+(lead||area==='all'?'搜索全部内容、收藏与笔记':'在当前范围搜索')+'" value="'+esc(q)+'" maxlength="160"></label>'+
        (lead||personal||area==='watch'?'':'<select id="rd-ib-period" aria-label="收录时间">'+opts(feed.inline?['近 24 小时','近 7 天']:['近 24 小时','近 7 天','近 30 天'],period)+'</select>')+
        (lead||personal?'':'<select id="rd-ib-sort" aria-label="排序">'+opts(['智能推荐','高分优先','最新优先'],sort)+'</select>')+pill('unread','只看未读','',unread)+'</div>';
      const sub=lead?feed.asOf.slice(0,10).replaceAll('-','.')+' · '+metric.daily.length+' 个频道 · '+num(feed.aiSummary.covered)+' 条本地摘要':(personal?'保存的资料随时可回看':area==='watch'?'匹配本地已收录的标题、摘要和笔记':area==='backup'?'当前浏览器的资料与设置':(feed.inline?'本周精选样本':'按发布时间与阅读价值选读'));
      const host=byId('browse');
      host.innerHTML='<div class="ib-shell">'+rail()+'<section class="ib-main"><header class="ib-header"><div><h2>'+esc(labels[area])+'</h2><p>'+esc(sub)+'</p></div>'+btn('add',icon('plus',16)+'收集','','ib-mainbtn')+'</header><div class="ib-message" role="status">'+esc(warn||toast)+'</div>'+
        (form?editor():'')+(area==='backup'?backup():((area==='股票'?stockPanel.html():'')+watch+(lead&&!form?overview()+chips:'')+controls+'<div id="rd-inbox-results" aria-live="polite"></div>'))+'</section></div>';
      if(area!=='backup')results();
    }
    function download(markdown){
      const content=markdown?['# 我的资料',...savedItems().map(r=>{
        const e=data.saved[r.uid],gap=String.fromCharCode(10,10);return '## '+r.title+gap+[r.url,r.intro||r.desc,e.note,e.tags.map(t=>'#'+t).join(' ')].filter(Boolean).join(gap);
      })].join(String.fromCharCode(10,10)):JSON.stringify({format:'personal-radar-1',content:data},null,2);
      const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([content],{type:markdown?'text/markdown;charset=utf-8':'application/json'}));
      a.download='个人信息雷达-'+new Date().toISOString().slice(0,10)+(markdown?'.md':'.json');a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500);
    }
    function cleanEntry(uid){
      const e=data.saved[uid];
      if(e&&!isManual(uid)&&!e.star&&!e.later&&!e.note&&!e.tags.length)delete data.saved[uid];
    }
    function route(){
      state.v=6;paint();save();
    }
    desk.addEventListener('click',ev=>{
      const a=ev.target.closest('[data-opened]');
      if(a&&safeId(a.dataset.opened)){data.read[a.dataset.opened]=Date.now();persist();a.closest('.ib-entry').dataset.read='true';return}
      const b=ev.target.closest('button[data-ib]');if(!b||b.disabled)return;
      const act=b.dataset.ib,k=b.dataset.id;
      toast='';
      if(act==='export'||act==='markdown'){download(act==='markdown');return}
      if(act==='space'){home(k);route();return}
      if(act==='trend'||act==='hot'){trends.select(act==='trend'?'industries':'terms',Number(k));state.v=7;paint();save();return}
      if(act==='tag'){home('all');q=k;route();return}
      if(act==='page'){page+=Number(k);results();return}
      if(act==='add'||act==='edit'){
        if(state.v!==6)home('notes');
        form={id:k};route();byId('ib-editor').querySelector('input,textarea')?.focus({preventScroll:true});return;
      }
      if(act==='cancel'){form=null;view();return}
      if(act==='remove'&&form){
        if(!form.pending){form.pending=true;b.textContent='确认移除';return}
        delete data.saved[k];delete data.read[k];form=null;persist();toast='已从个人资料移除';view();return;
      }
      if(act==='keyword'){tag=tag===k?'':k;page=0;view();return}
      if(act==='unread'){unread=!unread;page=0;view();save();return}
      if(!safeId(k)||!src(k))return;
      if(act==='read'){
        if(data.read[k])delete data.read[k];else data.read[k]=Date.now();
      }else if(act==='later'||act==='star'){
        const e=data.saved[k]??={item:simple(src(k)),note:'',tags:[],later:false,star:false};
        e[act]=!e[act];e.updated=Date.now();cleanEntry(k);
      }else return;
      persist();
      if(state.v===6){
        if(form){results();return}
        byId('browse').querySelector('.ib-rail').outerHTML=rail();results();
      }else if(b.classList.contains('ib-project'))b.outerHTML=project(src(k));
      else b.closest('.ib-actions').outerHTML=actions(src(k),true);
      if(warn&&state.v===6)byId('browse').querySelector('.ib-message').textContent=warn;
    });
    desk.addEventListener('input',e=>{
      if(e.target.id==='rd-ib-search'){q=e.target.value;page=0;results()}
    });
    desk.addEventListener('change',async ev=>{
      if(ev.target.id==='rd-ib-sort'){sort=ev.target.value;page=0;results();save()}
      if(ev.target.id==='rd-ib-period'){period=ev.target.value;page=0;results();save()}
      if(ev.target.id==='rd-ib-import'&&!feed.inline){
        try{
          const file=ev.target.files[0];if(!file)return;if(file.size>8000000)throw Error();
          const backup=JSON.parse(await file.text());if(backup.format!=='personal-radar-1')throw Error();
          const other=checked(backup.content);
          const merged={saved:{...other.saved,...data.saved},read:{...other.read,...data.read},terms:uniq([...data.terms,...other.terms]).slice(0,20)};
          localStorage.setItem(key,JSON.stringify(merged));data=merged;warn='';toast='备份已合并，现有 '+num(Object.keys(data.saved).length)+' 条个人资料';
        }catch{toast='无法导入，请检查备份格式和浏览器可用空间。'}
        if(state.v===6)view();
      }
    });
    // Use local handlers in both views. A sandboxed preview has no form navigation.
    desk.addEventListener('click',ev=>{
      const f=ev.target.closest('button[type="submit"]')?.form;
      if(!f||!['rd-ib-editor','rd-ib-watch'].includes(f.id))return;
      ev.preventDefault();
      if(f.reportValidity())applyForm(f);
    });
    desk.addEventListener('submit',ev=>{
      if(!['rd-ib-editor','rd-ib-watch'].includes(ev.target.id))return;
      ev.preventDefault();applyForm(ev.target);
    });
    function applyForm(f){
      if(f.id==='rd-ib-watch'){
        data.terms=tokens(f.elements.terms.value);tag='';page=0;
        toast=feed.inline?'关注词仅在当前预览页生效':'已更新关键词';persist();view();return;
      }
      if(f.id!=='rd-ib-editor'||!form)return;
      const fields=new FormData(f),note=String(fields.get('note')||'').trim(),tags=tokens(fields.get('tags'));
      let id=form.id,item=src(id);
      if(!id||isManual(id)){
        const entered=String(fields.get('url')||'').trim(),url=safeUrl(entered);
        if(entered&&!url){byId('ib-error').textContent='请输入有效的 http 或 https 网址。';return}
        const title=String(fields.get('title')||'').trim()||(url?new URL(url).hostname:note.slice(0,48));
        if(!title){byId('ib-error').textContent='请填写链接、标题或笔记。';return}
        if(!id&&url){
          const prior=Object.entries(data.saved).find(([,x])=>x.item.url===url);
          if(prior){byId('ib-error').textContent='链接已收集，可在「全部收件」搜索后编辑原记录。';return}
        }
        id=id||'m_'+Array.from(crypto.getRandomValues(new Uint32Array(3)),x=>x.toString(16).padStart(8,'0')).join('');
        item={uid:id,title,url,source:url?new URL(url).hostname:'手动收集',kind:url?'链接':'笔记',time:item?.time||new Date().toISOString()};
      }
      data.saved[id]={item:simple(item),star:fields.has('star'),later:fields.has('later'),note,tags,updated:Date.now()};
      cleanEntry(id);home('notes');toast=feed.inline?'已暂存到本次预览':'已保存到我的笔记';
      if(!data.saved[id]){home();toast='已清除个人标记'}
      else if(!noted(item)){area=data.saved[id].star?'star':'later';toast='已更新'}
      persist();view();
    }
    return {view,home,restore,remember,actions,project,abstract,lookup:src,qaSaved:()=>Object.values(data.saved)};
  })();
