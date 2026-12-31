// Personal snapshots stay separate from the public rolling feed.
const tracking=(()=>{
  const key='radar.tracking.v1',maxChars=1500000,maxTopics=15,maxMatches=5000,maxRows=56,maxPins=12,maxNotes=20;
  const tabs={all:'事件时间线',delta:'未读变化',voices:'社区观点',memory:'长期记忆'};
  const dayMs=86400000,dt=Date.parse,cut=(s,n)=>String(s??'').trim().slice(0,n).replace(/[\uD800-\uDBFF]$/,'');
  const stampT=s=>s?new Date(dt(s)+8*3600000).toISOString().slice(0,16).replace('T',' '):'—';
  const norm=s=>String(s||'').normalize('NFKC').toLowerCase().replace(/\s+/g,' ').trim();
  const words=s=>[...new Set(String(s||'').split(/[\n,;，；、]/).map(norm).filter(Boolean))];
  const url=s=>{try{const u=new URL(s);return /^https?:$/.test(u.protocol)&&!u.username&&!u.password&&u.href.length<=1800?u.href:''}catch{return ''}};
  const buttonT=(op,label,arg='',attr='')=>'<button type="button" class="cursor-interaction" data-tk="'+op+'" data-value="'+esc(arg)+'" '+attr+'>'+label+'</button>';
  const active=()=>topics.find(t=>t.id===current)||topics[0];
  let topics=[],current='',mode='all',draft=null,notice='',fault='',last=null;
  const selected=new Set();
  const fail=message=>{throw new Error(message)};
  const validId=s=>typeof s==='string'&&/^[a-z0-9_-]{1,80}$/i.test(s);
  const dateOk=s=>typeof s==='string'&&s.length<=36&&Number.isFinite(dt(s))&&/^\d{4}-\d\d-\d\d/.test(s);
  const textOk=(s,n)=>typeof s==='string'&&s.length<=n;
  const list=(x,n,test)=>Array.isArray(x)&&x.length<=n&&x.every(test);
  const unique=arr=>new Set(arr).size===arr.length;
  const safeLink=p=>p&&textOk(p.source,120)&&typeof p.url==='string'&&!!url(p.url);
  const validRow=r=>safeLink(r)&&validId(r.uid)&&textOk(r.title,350)&&dateOk(r.date)&&dateOk(r.seenAt)&&dateOk(r.changedAt)
    &&textOk(r.text,540)&&typeof r.pinned==='boolean'&&Number.isFinite(r.score)&&validId(r.group)
    &&list(r.refs,6,safeLink)&&list(r.voices,5,v=>safeLink(v)&&textOk(v.text,480)&&['评论','帖子'].includes(v.type))
    &&(!r.before||(dateOk(r.before.date)&&textOk(r.before.text,480)&&textOk(r.before.change,120)));
  const validTopic=t=>t&&validId(t.id)&&textOk(t.title,180)&&t.title.trim()&&Array.isArray(t.terms)&&t.terms.length
    &&[t.terms,t.exclude].every(a=>list(a,16,s=>textOk(s,80)&&!!norm(s)))&&typeof t.all==='boolean'
    &&list(t.seed,12,validId)&&dateOk(t.readAt)&&dateOk(t.asOf)&&dt(t.readAt)<=dt(t.asOf)
    &&list(t.items,maxRows,validRow)&&unique(t.items.map(r=>r.uid))&&t.items.filter(r=>r.pinned).length<=maxPins
    &&list(t.notes,maxNotes,n=>n&&textOk(n.text,1600)&&dateOk(n.date)&&list(n.refs,8,p=>safeLink(p)&&textOk(p.title,350)))
    &&list(t.ledger,maxMatches*2,p=>Array.isArray(p)&&validId(p[0])&&Number.isInteger(p[1])&&Number.isFinite(p[2]))
    &&list(t.runs,24,r=>r&&dateOk(r.date)&&[r.added,r.changed].every(n=>Number.isInteger(n)&&n>=0&&n<=maxMatches))
    &&[t.matches,t.added,t.changed].every(n=>Number.isSafeInteger(n)&&n>=0);
  function parse(raw){
    const bad='追踪文件格式或大小不符合要求，原数据已保留。';
    if(typeof raw!=='string'||raw.length>maxChars)fail(bad);
    let obj;
    try{obj=JSON.parse(raw)}catch{fail(bad)}
    if(obj?.version!==1||!list(obj.topics,maxTopics,validTopic)||!unique(obj.topics.map(t=>t.id)))fail(bad);
    return obj.topics;
  }
  const encode=rows=>JSON.stringify({version:1,topics:rows});
  function load(){
    try{
      last=localStorage.getItem(key);
      topics=last===null?[]:parse(last);
      fault='';
    }catch{fault='无法读取本机追踪记录。请检查浏览器存储设置或导入有效备份。'}
  }
  function commit(next,replace=false){
    if(fault&&!replace)fail(fault);
    const raw=encode(next);
    if(raw.length>maxChars)fail('追踪记录已达容量上限，请先导出备份并精简课题。');
    parse(raw);
    try{
      if(localStorage.getItem(key)!==last)fail('stale');
      localStorage.setItem(key,raw);
    }catch(e){
      if(e.message==='stale')fail('另一窗口已更新记录。请刷新本页后重试。');
      fail('未能写入浏览器存储，请检查权限或可用空间。');
    }
    topics=next;last=raw;fault='';
  }
  function store(t){
    commit(topics.some(p=>p.id===t.id)?topics.map(p=>p.id===t.id?t:p):[t,...topics]);
    current=t.id;
  }
  function context(){
    return topics.map(({id,title,terms,exclude,asOf,readAt,notes,items})=>({id,title,terms:[...terms],exclude:[...exclude],asOf,readAt,
      notes:notes.map(({date,text})=>({date,text})),
      items:items.map(({uid,url,title,source,date,text,pinned,seenAt,changedAt})=>({uid,url,title,source,date,text,pinned,seenAt,changedAt}))}));
  }
  // Fingerprint source content and references. A new local score or AI intro
  // alone must never turn an old article into a new development.
  function fingerprint(s){
    let h=0;
    for(let i=0;i<s.length;i++)h=(Math.imul(h,31)+s.charCodeAt(i))|0;
    return h;
  }
  function community(r){
    const comments=[],links=[r.url,...(r.refs||[]).map(p=>p[1])];
    for(const link of new Set(links)){
      const thread=feed.community?.[link];
      for(const c of thread?.comments||[]){
        if(!c.text||!url(c.url)||comments.some(x=>x.url===url(c.url)))continue;
        comments.push({type:'评论',source:cut('HN · '+c.author,120),url:url(c.url),text:cut(c.text,480)});
      }
    }
    if(/reddit|v2ex|lobste\.?rs|bluesky|mastodon|linux\.?do|discourse|dev\.to|掘金|少数派|即刻|知乎|hacker news/i.test(r.source)){
      const body=cut(r.desc,480);
      if(body&&!/^(?:\d+ 分 · \d+ 条评论$|原媒体\s*·|comments?$|submitted by\s|https?:\/\/\S+$)/i.test(body))
        comments.push({type:'帖子',source:cut(r.source,120),url:url(r.url),text:body});
    }
    return comments.slice(0,5);
  }
  function stance(s){
    const pos=/(?:我|个人)(?:很|非常|完全)?(?:支持|赞同|认同|同意)|\bi (?:strongly |totally |fully )?(?:agree|support|recommend)\b/i.test(s);
    const neg=/我(?:很|完全)?(?:质疑|反对|不支持|不赞同|不同意|不认同|怀疑)|\bi (?:disagree|doubt|oppose|don['’]t agree|am skep[tc]ical)\b/i.test(s);
    return pos===neg?'中性或未判明':pos?'支持线索':'质疑线索';
  }
  function candidates(){
    const groups=new Map();
    for(const e of feed.digest?.stories||[])for(const uid of e.ids)groups.set(uid,e.ids[0]);
    return feed.items.filter(r=>validId(r.uid)&&r.title&&dateOk(r.time)&&dt(r.time)<=dt(feed.asOf)&&url(r.url)).map(r=>({
      r,group:groups.get(r.uid)||r.uid,hay:norm([r.title,r.desc,r.source].join(' '))
    }));
  }
  function accept(t,rows){
    function match(w){
      const word=norm(w);
      if(!/^[a-z0-9]+$/.test(word))return s=>s.includes(word);
      const re=new RegExp('(?:^|[^a-z0-9])'+word+'(?![a-z0-9])');
      return s=>re.test(s);
    }
    const good=t.terms.map(match),bad=t.exclude.map(match),seed=new Set(t.seed);
    const hits=rows.filter(({r,hay})=>!bad.some(test=>test(hay))&&(seed.has(r.uid)||
      (t.all?good.every(test=>test(hay)):good.some(test=>test(hay)))));
    if(hits.length>maxMatches)fail('「'+t.title+'」匹配超过 '+maxMatches+' 条，请收窄关键词。已保留原有记录。');
    return hits;
  }
  const newest=(a,b)=>dt(b.changedAt)-dt(a.changedAt)||dt(b.date)-dt(a.date)||b.score-a.score;
  function trim(items,asOf,seeds){
    const pinned=items.filter(r=>r.pinned);
    const old=r=>dt(asOf)-dt(r.changedAt)>30*dayMs;
    const eligible=items.filter(r=>!r.pinned);
    const memory=eligible.filter(old).sort((a,b)=>b.score-a.score||newest(a,b)).slice(0,8);
    const latest=eligible.filter(r=>!old(r)).sort((a,b)=>Number(seeds.includes(b.uid))-Number(seeds.includes(a.uid))||newest(a,b));
    return [...pinned,...memory,...latest].slice(0,maxRows).sort(newest);
  }
  function snapshot(t,rows,baseline=false){
    const at=feed.asOf,ms=dt(at);
    if(!baseline&&dt(t.asOf)>=ms)return t;
    if(baseline&&dt(t.asOf)>ms)fail('本页快照早于课题记录，请打开最新版工作台。');
    const hits=accept(t,rows);
    const ledger=new Map(t.ledger.map(([id,fp,seen])=>[id,[fp,seen]]));
    const items=new Map(t.items.map(r=>[r.uid,r]));
    let added=0,changed=0;
    for(const {r,group} of hits){
      const old=items.get(r.uid),prior=ledger.get(r.uid);
      const refs=(r.refs||[]).filter(([s,u])=>(s!==r.source||u!==r.url)&&url(u)).slice(0,6)
        .map(([s,u])=>({source:cut(s,120),url:url(u)}));
      const voices=community(r);
      // The absence of a cached discussion is not a change in the article.
      const content={title:cut(r.title,350),source:cut(r.source,120),url:url(r.url),text:cut(r.desc,540),refs};
      const fp=fingerprint(JSON.stringify([r.title,r.desc||'',content.source,content.url,refs.map(p=>[p.source,p.url]).sort()]));
      ledger.set(r.uid,[fp,ms]);
      const changedText=prior&&prior[0]!==fp;
      const changedComments=old&&voices.some(v=>v.type==='评论'&&!old.voices.some(p=>p.url===v.url));
      const update=changedText||changedComments;
      const fresh=!old&&!prior;
      if(!baseline){if(fresh)added++;else if(update)changed++}
      if(!old&&prior&&!update&&!baseline)continue;
      const record={...content,uid:r.uid,date:r.time,group:group===r.uid&&old?old.group:group,
        voices:voices.length?voices:old?.voices||[],score:Number(r.score)||0,pinned:old?.pinned||false,
        seenAt:old?.seenAt||(prior?new Date(prior[1]).toISOString():at),
        changedAt:old&&!update?old.changedAt:at,before:old?.before||null};
      if(old&&update){
        const reason=[changedText&&'标题、摘要或出处有变化',changedComments&&'新增社区评论样本'].filter(Boolean).join('，');
        record.before={date:old.changedAt,text:cut(old.title+' · '+old.text,480),change:reason};
      }
      items.set(r.uid,record);
    }
    const retained=[...ledger].map(([uid,[fp,seen]])=>[uid,fp,seen]).sort((a,b)=>b[2]-a[2]).slice(0,maxMatches*2);
    const run={date:at,added,changed};
    return {...t,asOf:at,readAt:baseline?at:t.readAt,ledger:retained,items:trim([...items.values()],at,t.seed),
      matches:hits.length,added:baseline?0:t.added+added,changed:baseline?0:t.changed+changed,
      runs:baseline?[]:[run,...t.runs].slice(0,24)};
  }
  function sync(){
    if(feed.inline||fault||!topics.some(t=>dt(t.asOf)<dt(feed.asOf)))return;
    try{
      const pool=candidates(),errors=[];
      const next=topics.map(t=>{try{return snapshot(t,pool)}catch(e){errors.push(e.message);return t}});
      if(next.some((t,i)=>t!==topics[i]))commit(next);
      notice=errors.join(' ');
    }catch(e){notice=e.message}
  }

  const unread=(r,t)=>dt(r.changedAt)>dt(t.readAt);
  const beforeRead=(r,t)=>dt(r.seenAt)<=dt(t.readAt);
  const label=(r,t)=>!unread(r,t)?'':beforeRead(r,t)?'有变化':'新收录';
  function seedTerms(title){
    const text=title.replace(/(最近|最新|哪些|有什么|如何|怎么|请问|的进展|有哪些|为什么|对比|分析|研究|目前|的变化|什么|值得关注).*$/,'');
    const product=title.match(/Codex Cloud|Claude Code|GitHub Copilot|Stable Diffusion|Hugging Face|OpenAI Codex|端侧\s*AI|大语言模型|具身智能|自动驾驶|深度学习|产品设计|用户体验/i);
    if(product)return product[0];
    const names=[...new Set((title.match(/[a-z][a-z0-9.+#_-]{1,35}/ig)||[]).filter(w=>!/^(the|are|and|for|how|can|what|about|new|not|with|its|this|from|into|that|have)$/i.test(w)))];
    if(names.length)return names.slice(0,3).join('，');
    return cut(text.split(/[，。、：！？\s]/).find(s=>s.length>1)||title,16);
  }
  function edit(t,seedTitle='',seedIds=[]){
    draft={id:t?.id||'',title:t?.title||cut(seedTitle,180),terms:t?.terms.join('，')||seedTerms(seedTitle),
      exclude:t?.exclude.join('，')||'',all:t?.all||false,seed:t?.seed||seedIds};
    notice='';
  }
  function editor(){
    const p=draft;
    return '<form id="tk-form" class="tk-panel"><h3>'+(p.id?'编辑课题':'新建课题')+'</h3>'+
      '<label>课题名称或跟踪问题<input required maxlength="180" name="title" value="'+esc(p.title)+'" placeholder="例如，端侧 AI 如何落地？"></label>'+
      '<label>关键词<input name="terms" maxlength="720" value="'+esc(p.terms)+'" placeholder="端侧 AI，端侧推理，on-device AI"></label>'+
      '<p>用逗号分隔，最多 16 个词。匹配标题、来源和摘要，词组内可保留空格。留空时使用课题名称。</p>'+
      '<label class="tk-check"><input type="checkbox" name="all" '+(p.all?'checked':'')+'>要求所有关键词同时出现</label>'+
      '<label>排除词<input name="exclude" maxlength="720" value="'+esc(p.exclude)+'" placeholder="例如，招聘，推广"></label>'+
      (p.seed.length?'<p>附带 '+p.seed.length+' 条起始资料，同样适用排除词。</p>':'')+
      '<p>'+(p.id?'修改筛选会保留历史与结论，以当前快照重设已阅基线。':'创建时以当前手动采集快照作为已阅基线，下次采集后显示差异。')+'</p>'+
      '<div class="tk-tools"><button class="cursor-interaction" type="submit" data-primary>保存课题</button>'+buttonT('cancel','取消')+
      (p.id?buttonT('delete','删除课题',p.id):'')+'</div></form>';
  }
  function sidebar(){
    return '<aside class="tk-side"><div class="tk-tools">'+buttonT('create','＋ 新建课题','','data-primary')+
      '<span>'+topics.length+' / '+maxTopics+'</span></div><div class="tk-list">'+topics.map(t=>
        buttonT('select','<strong>'+esc(t.title)+'</strong><small>'+num(t.added)+' 新增 · '+num(t.changed)+' 变化</small>',t.id,
          'aria-pressed="'+(active()?.id===t.id&&!draft)+'"')).join('')+'</div>'+
      '<div class="tk-tools">'+buttonT('export','导出备份','',topics.length?'':'disabled')+buttonT('import','导入备份')+
      '<input type="file" id="tk-import" accept=".json,application/json" hidden></div>'+
      '<small>仅存于本机浏览器，换浏览器或清理数据前请导出备份。容量已用 '+Math.round((last||'').length/maxChars*100)+'%。</small></aside>';
  }
  function rowView(r,t){
    const status=label(r,t);
    const checks='<label class="tk-check"><input type="checkbox" data-tk-pick="'+esc(r.uid)+'" '+(selected.has(r.uid)?'checked':'')+'>选作证据</label>';
    return '<article class="tk-record">'+
      '<div class="tk-meta">'+(status?'<b>'+status+'</b> · ':'')+esc(r.source)+' · 发布于 '+esc(r.date.slice(0,10))+(r.pinned?' · 已置顶':'')+'</div>'+
      '<h4>'+link(r.url,r.title)+'</h4>'+(r.text?'<p>'+esc(r.text)+'</p>':'')+
      (r.refs.length?'<div class="tk-meta">其他出处　'+r.refs.map(p=>link(p.url,p.source)).join(' · ')+'</div>':'')+
      (r.before?'<details><summary class="cursor-interaction">'+esc(r.before.change)+' · 查看上版</summary><p>'+esc(stampT(r.before.date))+'　'+esc(r.before.text)+'</p></details>':'')+
      '<div class="tk-tools">'+checks+buttonT('pin',r.pinned?'取消置顶':'置顶保留',r.uid)+
      buttonT('ask','对已选资料提问')+
      '<button class="cursor-interaction" type="button" data-study-topic="'+esc(cut(r.title,180))+'">深入研究</button></div></article>';
  }
  function timeline(t,rows){
    if(!rows.length)return '<p class="tk-empty">'+(mode==='delta'?'暂无未读变化。下一次手动采集后，新增和变化会出现在这里。':'没有匹配的历史资料，可编辑课题调整关键词。')+'</p>';
    const groups=new Map();
    for(const r of rows){
      if(!groups.has(r.group))groups.set(r.group,[]);
      groups.get(r.group).push(r);
    }
    return [...groups.values()].map(list=>'<section class="tk-event"><div class="tk-time">'+esc(stampT(list[0].changedAt))+
      ' · '+(list.length>1?list.length+' 篇相关资料':'收录或更新')+'</div>'+rowView(list[0],t)+
      (list.length>1?'<details><summary class="cursor-interaction">展开另外 '+(list.length-1)+' 篇报道</summary>'+list.slice(1).map(r=>rowView(r,t)).join('')+'</details>':'')+'</section>').join('');
  }
  function voices(t){
    const byUrl=new Map();
    for(const r of t.items)for(const v of r.voices)if(!byUrl.has(v.url))byUrl.set(v.url,{...v,row:r});
    return [...byUrl.values()];
  }
  const platform=v=>v.type==='评论'?'HN':v.source.split(/\s*·\s*/)[0];
  function discussion(t){
    const list=voices(t);
    if(!list.length)return '<p class="tk-empty">当前课题还没有带正文摘录的社区帖子或 HN 评论样本。更新数据后再查看。</p>';
    return '<div class="tk-panel"><div class="tk-tools">'+buttonT('compare','用 DeepSeek 对比观点','','data-primary')+
      '<span>共 '+list.length+' 条样本 · '+new Set(list.map(platform)).size+' 个社区来源</span></div>'+
      '<p>按明确的第一人称措辞提示立场，混合或不明确的表达归入未判明。请核对原帖，样本不代表社区共识。</p></div>'+
      list.map(v=>'<article class="tk-record"><div class="tk-meta"><b>'+stance(v.text)+'</b> · '+esc(v.type)+' · '+link(v.url,v.source)+'</div>'+
        '<p>'+esc(v.text)+'</p><div class="tk-meta">关联资料　'+link(v.row.url,v.row.title)+'</div></article>').join('');
  }
  function memory(t){
    const rows=t.items.filter(r=>r.pinned||dt(t.asOf)-dt(r.changedAt)>30*dayMs).sort((a,b)=>Number(b.pinned)-Number(a.pinned)||newest(a,b));
    return '<form id="tk-note" class="tk-panel"><label>阶段结论<textarea required maxlength="1600" name="text" rows="3" placeholder="当前判断、证据缺口与下次要验证的问题"></textarea></label>'+
      '<div class="tk-tools"><button type="submit" class="cursor-interaction" data-primary>保存结论</button><span>附上已选的 <span id="tk-note-count">'+selected.size+'</span> 条来源链接 · 已保存 '+t.notes.length+' / '+maxNotes+'</span></div></form>'+
      t.notes.map((n,i)=>'<article class="tk-record"><div class="tk-meta">'+esc(stampT(n.date))+' · 个人结论</div><p>'+esc(n.text)+'</p>'+
        n.refs.map(p=>'<div>'+link(p.url,p.title)+'</div>').join('')+buttonT('remove-note','删除结论',i)+'</article>').join('')+
      '<h3>置顶与历史重点</h3><p class="tk-meta">每个课题可置顶 '+maxPins+' 条，另保留超过 30 天的高分资料最多 8 条。</p>'+
      (rows.length?timeline(t,rows):'<p class="tk-empty">从时间线置顶重要资料，可长期保留摘录和出处。</p>');
  }
  function topicView(t){
    const delta=t.items.filter(r=>unread(r,t)),run=t.runs[0];
    const details='<details><summary class="cursor-interaction">采集记录 · '+(run?'最近新增 '+run.added+' 条，变化 '+run.changed+' 条':'初始基线')+'</summary>'+
      '<p class="tk-meta">已阅至 '+esc(stampT(t.readAt))+'。按已打开的手动快照比较，最多保存 24 次记录。只统计新收录或内容、出处、评论样本变化，日期指采集时间。</p>'+
      t.runs.map(r=>'<div class="tk-meta">'+esc(stampT(r.date))+'　新增 '+num(r.added)+' · 变化 '+num(r.changed)+'</div>').join('')+'</details>';
    const controls='<div class="tk-tools tk-actions">'+buttonT('ask','问 DeepSeek · '+selected.size+'/8','','data-primary '+(selected.size?'':'disabled'))+
      buttonT('clear','清空已选','',selected.size?'':'disabled')+buttonT('analyze','增量分析','',delta.length?'':'disabled')+
      '<button class="cursor-interaction" type="button" data-study-topic="'+esc(t.title)+'">深入研究</button></div>';
    return '<div class="tk-heading"><h2>'+esc(t.title)+'</h2>'+buttonT('edit','编辑课题')+'</div>'+
      '<p class="tk-meta">'+(t.all?'全部匹配':'任一匹配')+'　'+t.terms.map(esc).join(' · ')+(t.exclude.length?'　排除 '+t.exclude.map(esc).join(' · '):'')+'</p>'+
      '<div class="tk-panel"><div class="tk-heading"><h3>未读　'+num(t.added)+' 条新增 · '+num(t.changed)+' 次变化</h3>'+
      buttonT('read','标为已阅','',t.added||t.changed?'':'disabled')+'</div><p>快照 '+esc(stampT(t.asOf))+' · 当前匹配 '+num(t.matches)+' 条 · 历史保留 '+t.items.length+' / '+maxRows+' 条</p>'+details+'</div>'+
      controls+'<p class="tk-meta">问答仅预填，发送前可核对摘录。增量分析最多选取 8 条未读资料与此前记录。</p>'+
      '<div class="tk-tabs">'+Object.entries(tabs).map(([k,v])=>buttonT('tab',v,k,'aria-pressed="'+(k===mode)+'"')).join('')+'</div>'+
      (mode==='voices'?discussion(t):mode==='memory'?memory(t):timeline(t,mode==='delta'?delta:t.items));
  }
  function view(){
    byId('browse').innerHTML='<section class="tk-wrap"><header><h2>课题追踪</h2><p class="tk-meta">每次手动采集后打开工作台，自动对照本机记录。追踪本身不会联网。</p></header>'+
      '<div class="tk-grid">'+sidebar()+'<div class="tk-main"><div role="status" id="tk-status">'+esc(notice||fault)+'</div>'+
      (draft?editor():active()?topicView(active()):'<div class="tk-welcome"><h2>想持续关注什么？</h2><p>设置课题，跟踪新证据和讨论。资料离开 30 天动态库后，仍能查阅置顶和历史重点。</p><div class="tk-tools">'+
      ['端侧 AI','Codex Cloud','产品设计'].map(s=>buttonT('sample',s,s)).join('')+'</div></div>')+
      '</div></div></section>';
  }

  function show(id){
    current=id;mode='all';draft=null;notice='';selected.clear();
    state.v=11;paint();save();
  }
  function message(s){
    notice=s;
    const el=desk.querySelector('#tk-status');
    if(el){el.textContent=s;el.scrollIntoView({block:'nearest'})}
  }
  function saveForm(form){
    const f=new FormData(form),title=cut(f.get('title'),180),terms=words(f.get('terms')||title),exclude=words(f.get('exclude'));
    if(!title||!terms.length)fail('请填写课题名称和关键词。');
    if(terms.length>16||exclude.length>16||[...terms,...exclude].some(w=>w.length>80))fail('关键词和排除词各限 16 个，每个不超过 80 字。');
    if(terms.some(w=>exclude.includes(w)))fail('关键词和排除词不能相同。');
    const old=topics.find(p=>p.id===draft.id);
    if(!old&&topics.length>=maxTopics)fail('课题数量已达上限，请先导出并整理旧课题。');
    const id=old?.id||('track_'+Date.now().toString(36));
    const t={...(old||{ledger:[],items:[],notes:[],runs:[]}),id,title,terms,exclude,all:f.has('all'),seed:draft.seed};
    const same=old&&old.all===t.all&&JSON.stringify([terms,exclude])===JSON.stringify([old.terms,old.exclude]);
    store(same?t:snapshot(t,candidates(),true));
    draft=null;selected.clear();mode='all';notice=same?'已保存。':'已保存，以当前快照为已阅基线。';
  }
  function saveNote(t,form){
    const text=cut(new FormData(form).get('text'),1600);
    if(!text)fail('请先输入个人结论。');
    if(t.notes.length>=maxNotes)fail('已达结论上限，请先导出备份并整理旧结论。');
    const refs=t.items.filter(r=>selected.has(r.uid)).map(({title,url,source})=>({title,url,source}));
    store({...t,notes:[{text,date:new Date().toISOString(),refs},...t.notes]});
    selected.clear();notice='已保存到本机长期记忆。';
  }
  function ask(t,action){
    let rows,question;
    if(action==='compare'){
      const list=voices(t);
      // Prefer distinct platforms and stances over the most prolific author.
      const unique=new Map();
      for(const v of list){
        const k=platform(v)+'|'+stance(v.text);
        if(!unique.has(k))unique.set(k,v);
      }
      rows=[...new Set([...unique.values(),...list])].slice(0,8).map(v=>({url:v.url,body:{
        title:cut('社区'+v.type+' · '+v.row.title,350),date:v.row.changedAt.slice(0,10),source:cut(v.source,110),
        text:'收录快照日期 '+v.row.changedAt.slice(0,10)+'。以下为社区'+v.type+'摘录，非核实事实。\n'+v.text}}));
      question='围绕“'+t.title+'”比较所选社区样本，按明确支持、质疑和无法判断分组。指出具体争议对象、论据和缺失信息，引用对应来源。不要推断整个社区的共识。';
    }else{
      const delta=action==='analyze';
      const today=t.items.filter(r=>unread(r,t)),history=t.items.filter(r=>!unread(r,t));
      const recent=today.slice(0,6);
      const picks=delta?[...recent,...history.slice(0,8-recent.length),...today.slice(6)].slice(0,8):t.items.filter(r=>selected.has(r.uid));
      rows=picks.map(r=>({url:r.url,body:{title:r.title,date:r.date.slice(0,10),source:cut(r.source,110),
        text:cut(['收录快照 '+r.seenAt+'，最近更新 '+r.changedAt+'。'+(label(r,t)||'已阅历史'),r.text,
          r.before?'上版摘录 '+r.before.date+' · '+r.before.text:''].filter(Boolean).join('\n'),2600)}}));
      question=delta?'以 '+t.readAt.slice(0,16)+' 为已阅基线，对比“'+t.title+'”的未读资料与历史摘录。区分新收录、真正的新进展和旧资料修订，说明影响及尚待核实之处。没有对照材料时明说。':
        '依据所选历史资料，通俗回答“'+t.title+'”，按时间说明证据与局限并标注出处。';
    }
    if(!rows.length)fail('请先选择可用的资料。');
    qa.open(rows,question);
  }
  function download(){
    const a=document.createElement('a'),href=URL.createObjectURL(new Blob([encode(topics)],{type:'application/json'}));
    a.href=href;a.download='课题追踪-'+feed.asOf.slice(0,10)+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(href),1000);
  }
  async function restore(file){
    if(!file)return;
    if(file.size>maxChars*4)fail('备份文件过大。');
    const rows=parse(await file.text());
    if(!confirm('备份含 '+rows.length+' 个课题。导入将替换此浏览器现有追踪记录和个人结论，继续吗？'))return;
    commit(rows,true);
    current='';draft=null;mode='all';selected.clear();notice='已导入备份。';sync();
    if(state.v===11)view();
  }
  desk.addEventListener('submit',e=>{
    const form=e.target;
    if(!['tk-form','tk-note'].includes(form.id))return;
    e.preventDefault();
    try{
      if(form.id==='tk-form')saveForm(form);else saveNote(active(),form);
      view();
    }catch(err){message(err.message)}
  });
  desk.addEventListener('change',e=>{
    const el=e.target;
    if(el.id==='tk-import'){restore(el.files[0]).catch(err=>message(err.message));el.value='';return}
    const id=el.dataset.tkPick;
    if(!id)return;
    if(el.checked&&selected.size>=8){el.checked=false;message('一次最多选择 8 条。');return}
    if(el.checked)selected.add(id);else selected.delete(id);
    const askButton=desk.querySelector('.tk-actions [data-tk="ask"]'),clearButton=desk.querySelector('[data-tk="clear"]');
    askButton.textContent='问 DeepSeek · '+selected.size+'/8';
    askButton.disabled=clearButton.disabled=!selected.size;
    const n=desk.querySelector('#tk-note-count');
    if(n)n.textContent=String(selected.size);
  });
  desk.addEventListener('click',e=>{
    const b=e.target.closest('[data-track-topic],[data-tk]');
    if(!b||b.disabled)return;
    const d=b.dataset,op=d.tk,k=d.value;
    if(d.trackTopic!==undefined){
      const ids=[...new Set((d.trackIds||'').split(',').filter(validId))].slice(0,12);
      edit(null,d.trackTopic,ids);selected.clear();state.v=11;paint();save();return;
    }
    const t=active();
    notice='';
    try{
      if(op==='select'){show(k);return}
      if(op==='export'){download();return}
      if(op==='import'){desk.querySelector('#tk-import').click();return}
      if(op==='create'||op==='sample')edit(null,k);
      if(op==='edit')edit(t);
      if(op==='cancel')draft=null;
      if(op==='delete'){
        if(!confirm('删除此课题、历史证据和个人结论？'))return;
        commit(topics.filter(p=>p.id!==k));current='';draft=null;mode='all';selected.clear();
      }
      if(op==='tab')mode=k;
      if(op==='read'){
        store({...t,readAt:t.asOf,added:0,changed:0});notice='已将当前快照设为已阅。';mode='all';
      }
      if(op==='pin'){
        if(!t.items.find(r=>r.uid===k)?.pinned&&t.items.filter(r=>r.pinned).length>=maxPins)fail('置顶已达上限，请先取消其他置顶。');
        store({...t,items:t.items.map(r=>r.uid===k?{...r,pinned:!r.pinned}:r)});
      }
      if(op==='remove-note'){
        if(!confirm('删除这条个人结论？'))return;
        store({...t,notes:t.notes.filter((n,i)=>i!==Number(k))});
      }
      if(op==='clear')selected.clear();
      if(['ask','analyze','compare'].includes(op)){ask(t,op);return}
      view();
    }catch(err){message(err.message)}
  });
  load();
  return {view,sync,show,context};
})();
