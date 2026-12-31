  // A manual investigation is independent of the main feed and its refresh cycle.
  const investigations=(()=>{
    const key='radar.reports.1',pending='radar.research.pending',draftKey='radar.research.draft';
    const examples=[
      ['技术应用','端侧大模型推理最近有哪些新进展？哪些落地方案值得关注？','chip'],
      ['产业研究','固态电池商业化进展如何？量产还面临哪些瓶颈？','brief'],
      ['产品设计','AI 设计工具如何改变从原型到代码的工作流？','design']
    ];
    const steps={plan:'拆解问题',search:'检索资料',rank:'筛选证据',fetch:'获取原文',read:'分段精读',verify:'二轮核对',analyze:'逐项分析',write:'综合结论',explain:'通俗解读'};
    const readStore=(name,temp=false)=>{try{return JSON.parse((temp?sessionStorage:localStorage).getItem(name))}catch{return null}};
    function writeStore(name,value,temp=false){
      try{const db=temp?sessionStorage:localStorage;if(value)db.setItem(name,JSON.stringify(value));else db.removeItem(name);return true}catch{return false}
    }
    let records=readStore(key),params=readStore(draftKey,true),connection=null;
    const validReport=r=>r&&typeof r.question==='string'&&typeof r.asOf==='string'&&Array.isArray(r.evidence)&&Array.isArray(r.sections)&&Array.isArray(r.answer)&&Array.isArray(r.checks);
    records=Array.isArray(records)?records.filter(validReport).slice(0,10):[];
    let question=typeof params?.q==='string'?params.q:'',days=[7,30,90,365].includes(params?.days)?params.days:30,mode=params?.mode==='local'?'local':'web';
    let selected=params?records.findIndex(r=>r.asOf===params.asOf&&r.question===question):(records.length?0:-1);
    let rounds=params?.rounds===2?2:1;
    function loadOptions(r){question=r.question;days=r.days;mode=r.mode;rounds=r.rounds?.length===2?2:1}
    if(selected>=0)loadOptions(records[selected]);
    let job=null,row=null,timer=0,tick=0,notice='',waiting=false,removeAt=-1,lastCite=null;
    const active=()=>state?.v===8;
    const el=id=>document.getElementById('dr-'+id);
    const short=iso=>String(iso||'').slice(0,16).replace('T',' ');
    const href=u=>{try{const v=new URL(u);return /^https?:$/.test(v.protocol)&&!v.password&&!v.username?v.href:''}catch{return ''}};
    const btn=(act,label,k='',css='',attrs='')=>'<button type="button" data-dr="'+act+'" data-drid="'+esc(k)+'" class="cursor-interaction '+css+'" '+attrs+'>'+label+'</button>';
    const draft=()=>writeStore(draftKey,{q:question,days,mode,rounds,asOf:records[selected]?.asOf},true);
    function displayReport(index){
      selected=index;removeAt=-1;
      if(index>=0)loadOptions(records[index]);
      else question='';
      draft();view();
    }
    function history(){
      return '<aside class="dr-history"><div class="dr-row"><h3>研究记录</h3>'+btn('new',icon('plus',14)+'新建','','dr-link',job?'disabled':'')+'</div>'+
        (records.length?records.map((r,i)=>btn('history','<strong>'+esc(r.question)+'</strong><small>'+esc(short(r.asOf).slice(5))+' · '+r.evidence.length+' 条依据</small>',i,'dr-record','aria-pressed="'+(i===selected)+'"'+(job?' disabled':''))).join(''):'<div class="dr-muted dr-nohistory">完成研究后，可在这里回看报告。</div>')+
        '<p class="dr-muted">此浏览器保留最近 10 份报告，可导出 Markdown。移除记录只清理浏览器，工作台目录仍保留最近一次研究结果，直至下次研究。</p></aside>';
    }
    function suggestions(){
      return '<section class="dr-examples"><h3>从一个问题开始</h3><div>'+examples.map(([tag,q,glyph],i)=>btn('sample','<span>'+icon(glyph,16)+esc(tag)+'</span><strong>'+esc(q)+'</strong>',i,'dr-sample')).join('')+'</div></section>';
    }
    function prompt(){
      const repo=/^(?:https:\/\/github\.com\/)?[\w-]+\/[\w.-]+\/?(?: 项目评测| 项目有哪些近期更新、真实使用反馈和同类替代方案？)?$/i.test(question.trim());
      const scope=mode==='local'?'仅在本机资料中查找，数据截至 '+short(feed.asOf)+'。不联网获取原文。':
        repo?'读取公开 README、仓库状态、正式发布和开放问题，评估成熟度、风险与试用方向。不会运行仓库代码。':'检索公开资料，读取可用的网页、项目说明和开放论文。';
      return '<section class="dr-compose"><div class="dr-title">'+icon('scope',23)+'<h2>领域深度研究</h2></div>'+
        '<div class="dr-entry"><textarea id="dr-q" rows="3" aria-label="研究问题" placeholder="输入你关心的领域和具体问题，例如，哪些端侧推理方法已经在手机上得到验证？" maxlength="180" '+(job?'disabled':'')+'>'+esc(question)+'</textarea>'+
        '<div class="dr-options"><div class="dr-switch" role="group" aria-label="研究方式">'+[['web','联网查新'],['local','仅查本地']].map(([v,label])=>btn('mode',label,v,'','aria-pressed="'+(mode===v)+'"'+(job?' disabled':''))).join('')+'</div>'+
        '<div class="dr-switch" role="group" aria-label="研究轮数">'+[1,2].map(n=>btn('rounds',n===1?'单轮':'多轮核验',n,'','aria-pressed="'+(rounds===n)+'"'+(job?' disabled':''))).join('')+'</div>'+
        '<select id="dr-days" aria-label="研究时间范围" '+(job?'disabled':'')+'>'+[7,30,90,365].map(n=>'<option value="'+n+'" '+(days===n?'selected':'')+'>近 '+n+' 天</option>').join('')+'</select>'+
        '<span id="dr-size">'+question.length+' / 180</span>'+btn('start',job?'研究中…':icon('search',16)+'开始研究','','dr-primary','id="dr-start" '+(job||!question.trim()?'disabled':''))+'</div></div>'+
        '<p class="dr-muted">'+esc(scope)+(rounds===2?'第二轮按首轮证据补查限制与反例，最多新增 6 条。':'')+(mode==='web'?'检索词会发送给公开服务，请勿输入敏感信息。':'')+'</p></section>';
    }
    function statusBox(){
      const host=el('status');if(!host)return;
      if(!job){host.innerHTML=notice?'<div class="dr-alert" role="status">'+esc(notice)+'</div>':'';return}
      const sequence=Object.keys(steps).filter(k=>(k!=='verify'||rounds===2)&&(mode==='web'||!['fetch','read'].includes(k)));
      const key=row?.stage,index=sequence.indexOf(key);
      const action=index<0?'等待本机启动':key==='search'&&mode==='local'?'查询本地':steps[key];
      const detail=index<0?'请在浏览器提示中确认打开本机应用。':row.total>1?'已处理 '+row.done+' / '+row.total+(key==='read'?' 个正文片段':key==='fetch'?' 个来源':''):mode==='local'?'本机处理，不联网':'正在处理本次研究，请稍候。';
      host.innerHTML='<section class="dr-progress" aria-live="polite"><div class="dr-row"><h3>'+esc(action)+'</h3><span>'+esc(detail)+'</span>'+(index<0?btn('stop','停止等待','','dr-link'):'')+'</div><div class="dr-steps" style="--steps:'+sequence.length+'">'+sequence.map((s,i)=>'<span data-stepstate="'+(index===i?'active':index>i?'ok':'wait')+'">'+(index>i?'✓ ':'')+esc(s==='search'&&mode==='local'?'查询本地':steps[s])+'</span>').join('')+'</div></section>';
    }
    function refs(ids){
      return ids.map(i=>btn('cite','['+esc(i)+']',i,'dr-cite','aria-label="查看依据 '+esc(i)+'"')).join(' ');
    }
    const simpleLabels=[['takeaway','一句话讲清楚'],['use','有什么用'],['limit','还差什么']];
    function readingSummary(c){
      if(c.excerpts)return '取得 '+num(c.fetched)+' 份正文，其中 '+num(c.excerpts)+' 份按关键词选取原文摘录。未使用本机模型精读。';
      return '尝试读取 '+num(c.attempted)+' 个来源，取得 '+num(c.fetched)+' 份正文。报告使用了 '+num(c.used)+' 份正文，其中 '+num(c.complete)+' 份读完了全部可提取的文字。';
    }
    function plainPanel(r){
      const a=r.plain;if(!a?.takeaway)return '';
      return '<section class="dr-simple"><div class="dr-row"><h3>通俗解读</h3><span class="dr-basis">依据 · '+esc(a.basis)+'</span></div>'+
        '<p class="dr-lead">'+esc(a.takeaway)+'</p>'+simpleLabels.slice(1).map(([k,label])=>a[k]?'<div class="dr-plainrow"><strong>'+label+'</strong><span>'+esc(a[k])+'</span></div>':'').join('')+
        '<div class="dr-muted">解读依据　'+refs(a.refs)+'</div></section>';
    }
    function placeUrl(d,p){
      const origin=href(d.url);if(!origin)return '';
      if(d.format==='PDF'&&Number.isInteger(p.page)&&p.page>0)return origin.split('#')[0]+'#page='+p.page;
      if(d.format==='网页'&&p.quote)return origin.split('#')[0]+'#:~:text='+encodeURIComponent(p.quote).replaceAll('-','%2D');
      return origin;
    }
    function readInfo(d){
      if(d.extract)return d.format+' · '+num(d.characters)+' 字符 · 关键词摘录';
      return d.format+' · '+(d.pages?num(d.pages)+' 页可读文字 · ':'')+num(d.characters)+' 字符 · 已分析 '+num(d.read)+' / '+num(d.blocks)+' 段';
    }
    function readingPanel(t){
      const d=t.reading;
      const issue=t.fetchIssue?'<small class="dr-issue">'+esc(t.fetchIssue)+'</small>':'';
      if(!d)return issue;
      return '<div class="dr-reading"><div class="dr-row"><span>'+esc(readInfo(d))+'</span>'+link(href(d.url),'打开正文 ↗','dr-link')+'</div>'+
        (d.passages.length?'<details class="dr-notes"><summary>查看 '+num(d.passages.length)+' 条原文笔记</summary>'+
        d.passages.map(p=>'<div class="dr-fragment">'+link(placeUrl(d,p),p.place+' ↗','dr-link')+' '+esc(p.point)+(p.quote?'<blockquote lang="auto" dir="auto">'+esc(p.quote)+'</blockquote>':'')+'</div>').join('')+'</details>':'')+'</div>'+issue;
    }
    function evidenceList(r){
      const dateOrder=r.evidence.slice().sort((a,b)=>b.time.localeCompare(a.time));
      return '<section id="dr-evidence" class="dr-evidence"><div class="dr-row"><h3>证据时间线</h3><span class="dr-muted">按资料日期倒序</span></div>'+
        dateOrder.map(t=>'<article class="dr-source" id="dr-ref-'+esc(t.id)+'"><div class="dr-meta"><b>['+esc(t.id)+']</b><time>'+esc(t.time.slice(0,10))+'</time><span>'+esc(t.label)+'</span><span>'+esc(t.source)+'</span><span>'+esc(t.kind)+' · '+(t.origin==='online'?'联网':'本地')+'</span>'+(t.basis?'<span class="dr-basis">'+esc(t.basis)+'</span>':'')+'</div>'+
          link(href(t.url),t.title+' ↗','dr-article')+readingPanel(t)+(t.desc?'<details><summary class="cursor-interaction">查看来源简介</summary><p>'+esc(t.desc)+'</p></details>':t.reading?'':'<small>仅有标题，详见原文。</small>')+'</article>').join('')+'</section>';
    }
    function linkedRows(list){
      return list.map(t=>'<div class="dr-fact"><b>'+esc(t.label)+'</b><div>'+esc(t.text)+' '+refs(t.refs||[])+'</div></div>').join('');
    }
    function roundsPanel(r){
      if(!Array.isArray(r.rounds)||r.rounds.length<2)return '';
      const labels=['首轮 · 主题检索','第二轮 · 补充核验'];
      return '<section class="dr-verify"><h3>研究过程</h3><div class="dr-passes">'+r.rounds.map((p,i)=>
        '<article><div class="dr-row"><b>'+labels[i]+'</b><span class="dr-basis">'+(i?'新增 ':'入选 ')+num(p.added)+' 条</span></div>'+
        '<p>'+esc(p.reason)+' '+refs(p.refs)+'</p>'+
        '<p class="dr-muted">'+(p.terms.length?'检索词　'+esc(p.terms.join(' · ')):i&&!p.searched?'未发起第二轮联网检索':'未提取到公开检索词')+'</p>'+
        '<div class="dr-passrefs">'+(p.ids.length?'联网 '+num(p.online)+' 条 · 本地 '+num(p.added-p.online)+' 条　'+refs(p.ids):i?'去重后无新增依据，结论仍以首轮材料为限。':'未找到相关依据。')+'</div></article>').join('')+'</div></section>'+
        (r.crossChecks?.length?'<section class="dr-verify"><h3>交叉核对与反方证据</h3>'+linkedRows(r.crossChecks)+'</section>':'');
    }
    function reviewPanel(r){
      const p=r.review;
      if(!p?.items?.length)return '';
      return '<section class="dr-verify dr-project"><h3>项目评测 · '+esc(p.repo)+'</h3><p class="dr-muted">'+esc(p.scope)+'</p>'+linkedRows(p.items)+'</section>';
    }
    function report(r){
      const ready=r.evidence.length>0;
      const countBy=r.counts||{},n=r.evidence.length;
      const sourceSummary='<details class="dr-method"><summary class="cursor-interaction">检索范围与来源</summary>'+(r.angle?'<p>研究重点　'+esc(r.angle)+'</p>':'')+'<p>主题词　'+esc(r.terms.join(' · ')||'未提取')+'</p><p>本地数据截至 '+esc(short(r.cached)||'未知')+'。'+esc(r.stats.method)+'，相关候选 '+num(r.stats.matched)+' 条，选入联网 '+num(r.stats.online)+' 条、本地 '+num(r.stats.local)+' 条。</p>'+
        (r.checks.length?'<div class="dr-checks">'+r.checks.map(c=>'<span>'+esc(c.name)+'　'+(c.status==='ok'?num(c.count)+' 条':esc(c.error||'未响应'))+'</span>').join('')+'</div>':'')+
        '<p>各入口的条数为跨来源去重前的结果。'+(r.coverage?.attempted?'已取得的正文按文字分段，较长的资料可能只分析重点片段。图表、公式和扫描页可能遗漏。页码按 PDF 文件计，段号按提取的网页正文计。':'本次分析使用标题及可用摘要。')+'段后编号对应参考材料，重要结论请核对原文。</p></details>';
      const basis=new Map(r.evidence.map(e=>[e.id,e.basis]));
      const prior=records.findIndex(x=>x.question.trim()===r.question.trim()&&x.asOf<r.asOf);
      const controls='<button type="button" class="dr-link" data-qa-report="'+selected+'">问 DeepSeek</button><button type="button" class="dr-link" data-track-topic="'+esc(r.question)+'">追踪课题</button>'+
        (prior<0?'':'<button type="button" class="dr-link" data-qa-compare="'+selected+','+prior+'">对比上次研究</button>')+btn('export',icon('doc',14)+'导出 Markdown','','dr-link')+btn('remove',removeAt===selected?'确认移除':'移除记录','','dr-link');
      return '<div class="dr-report"><div class="dr-row"><span class="dr-mark">'+(r.mode==='web'?'联网研究':'本地研究')+'</span><time>'+esc(short(r.asOf))+' · 北京时间</time><span class="rd-spacer"></span>'+controls+'</div>'+
        '<h2>'+esc(r.question)+'</h2><div class="dr-meta"><span>'+esc(r.since.slice(0,10))+' 至 '+esc(r.asOf.slice(0,10))+'</span><span>'+n+' 条依据</span><span>'+esc(r.model||'来源摘录')+'</span></div>'+
        (ready?'<div class="dr-mix" aria-hidden="true">'+Object.keys(countBy).map((k,i)=>'<i style="flex:'+Number(countBy[k])+';background:var(--rd-'+['blue','teal','violet','amber','faint','outline','copy'][i%7]+')"></i>').join('')+'</div><div class="dr-legend">'+Object.keys(countBy).map((k,i)=>'<span style="--c:var(--rd-'+['blue','teal','violet','amber','faint','outline','copy'][i%7]+')">'+esc(k)+' '+num(countBy[k])+'</span>').join('')+'</div>':'')+
        (r.coverage?.attempted?'<p class="dr-muted">'+esc(readingSummary(r.coverage))+'</p>':'')+sourceSummary+r.warnings.map(t=>'<div class="dr-alert">'+esc(t)+'</div>').join('')+
        reviewPanel(r)+plainPanel(r)+(r.answer.length?'<section class="dr-verdict"><h3>核心结论</h3>'+r.answer.map(p=>'<p>'+(p.basis?'<span class="dr-basis">'+esc(p.basis)+'</span>':'')+esc(p.text)+' '+refs(p.refs)+'</p>').join('')+'</section>':'')+roundsPanel(r)+
        r.sections.map(s=>'<section class="dr-lens"><h3>'+esc(s.name)+'</h3>'+s.findings.map(f=>'<div class="dr-finding"><p>'+(basis.get(f.id)?'<span class="dr-basis">'+esc(basis.get(f.id))+'</span>':'')+esc(f.claim)+' '+refs([f.id])+'</p>'+(f.meaning?'<p class="dr-muted">待核实 · '+esc(f.meaning)+'</p>':'')+'</div>').join('')+'</section>').join('')+
        (r.gap?'<section class="dr-gap"><h3>证据局限</h3><p>'+esc(r.gap)+'</p></section>':'')+
        (r.followups.length?'<section class="dr-next"><h3>继续追问</h3>'+r.followups.map((q,i)=>btn('follow',esc(q)+icon('arrow',15),i,'dr-link')).join('')+'</section>':'')+
        (ready?evidenceList(r):'')+'</div>';
    }
    function view(){
      lastCite=null;
      const selectedReport=!job&&records[selected];
      byId('browse').innerHTML='<div class="dr-layout"><div class="dr-body">'+prompt()+'<div id="dr-status"></div>'+
        (selectedReport?report(selectedReport):job?'':suggestions())+'</div>'+history()+'</div>';
      statusBox();
    }
    function saveReport(r){
      records=[r,...records.filter(x=>x.asOf!==r.asOf||x.question!==r.question)].slice(0,10);
      selected=0;loadOptions(r);
      if(!writeStore(key,records))notice='浏览器存储空间不足，报告仅在本页可用。请先导出。';
      writeStore(draftKey,null,true);
    }
    function stop(msg){
      clearTimeout(timer);job=null;row=null;notice=msg||'';writeStore(pending,null,true);
      if(active())view();
    }
    function readFile(name){
      return new Promise(resolve=>{
        const script=document.createElement('script');
        script.src='data/research-'+name+'.js?v='+Date.now()+'-'+(++tick);
        window.radarResearch=null;
        script.onload=script.onerror=()=>{
          const data=window.radarResearch;delete window.radarResearch;script.remove();
          resolve(data?.job===job?.id?data:null);
        };
        document.head.appendChild(script);
      });
    }
    async function poll(){
      if(!job||waiting)return;
      waiting=true;
      try{
        const current=job;
        const res=await readFile('progress')||(!row&&await readFile('busy'));
        if(current!==job)return;
        if(res){
          row=res;
          if(res.stage==='done'&&validReport(res.report)){
            stop();saveReport(res.report);
            if(active())view();
            else {
              const n=byId('nav').querySelector('[data-k="8"]');if(n)n.textContent='研究完成';
            }
            return;
          }
          if(res.stage==='busy'){stop('工作台已有研究或更新在运行。请等本轮结束后再试。');return}
          if(res.stage==='error'||res.stage==='done'){
            stop(res.reason==='files'?'无法读取或保存资料，请检查工作台目录。':res.reason==='network'?'本次检索未完成，请检查连接或改用本地模式。':'本次研究未完成。请缩小问题范围后重试，或检查本机连接。');return;
          }
          if(active())statusBox();
        }
        if(Date.now()-(row?.at||job.start)>(row?600000:90000)){
          stop(row?'进度暂未更新，可稍后重新研究。':'未收到本机确认。请允许浏览器打开应用，或在项目目录运行「python -I -X utf8 -B src/workbench_link.py --install」后刷新页面。');return;
        }
        timer=setTimeout(poll,950);
      }finally{waiting=false}
    }
    function start(){
      if(job||!question.trim())return;
      if(!connection){
        notice='请用本机浏览器打开工作台。若尚未连接，请在项目目录运行「python -I -X utf8 -B src/workbench_link.py --install」后刷新页面。';statusBox();return;
      }
      const clean=question.replace(/\s+/gu,' ').replace(/[\p{Cc}\p{Cf}\p{Cs}]/gu,'').trim();
      if(!clean||clean.length>180){notice='请填写 1 至 180 个字符的研究问题。';statusBox();return}
      const bytes=new TextEncoder().encode(JSON.stringify(rounds===2?{q:clean,days,mode,rounds}:{q:clean,days,mode}));
      const arg=btoa(String.fromCharCode(...bytes)).replaceAll('/','_').replaceAll('+','-').replace(/=+$/,'');
      const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
      selected=-1;removeAt=-1;notice='';row=null;job={id,start:Date.now()};draft();writeStore(pending,job,true);
      view();timer=setTimeout(poll,600);
      try{location.assign(connection.scheme+'://research/'+connection.ticket+'/'+id+'/'+arg)}
      catch{stop('浏览器无法启动本机程序，请确认已连接该工作台。')}
    }
    function exportReport(r){
      const safe=t=>String(t??'').replace(/[<>\\\[\]*_\x60#]/g,c=>'\\'+c);
      const cites=ids=>ids.map(n=>'['+n+']').join(' ');
      const lines=['# '+safe(r.question),short(r.asOf)+' 北京时间 · 近 '+r.days+' 天 · '+(r.mode==='web'?'联网研究':'本地研究')+' · '+(r.model||'来源摘录'),
        '本地库截至 '+(short(r.cached)||'未知')+'，入选 '+r.evidence.length+' 条依据。','主题词　'+r.terms.map(safe).join(' / '),...r.warnings.map(safe)];
      if(r.angle)lines.push('研究重点　'+safe(r.angle));
      if(r.coverage?.attempted)lines.push(readingSummary(r.coverage));
      const addFacts=list=>list.forEach(t=>lines.push('**'+safe(t.label)+'**　'+safe(t.text)+' '+cites(t.refs||[])));
      if(r.review?.items?.length){
        lines.push('## 项目评测 · '+safe(r.review.repo),safe(r.review.scope));
        addFacts(r.review.items);
      }
      if(r.rounds?.length>1){
        lines.push('## 研究过程');
        for(const p of r.rounds){
          lines.push('### 第 '+p.number+' 轮 · '+(p.number===1?'入选':'新增')+' '+p.added+' 条',safe(p.reason)+' '+cites(p.refs));
          if(p.terms.length)lines.push('检索词　'+p.terms.map(safe).join(' · '));
          lines.push('联网 '+p.online+' 条 · 本地 '+(p.added-p.online)+' 条　'+cites(p.ids));
        }
        if(r.crossChecks?.length){lines.push('## 交叉核对与反方证据');addFacts(r.crossChecks)}
      }
      if(r.plain?.takeaway){
        lines.push('## 通俗解读',...simpleLabels.filter(([k])=>r.plain[k]).map(([k,label])=>'**'+label+'**　'+safe(r.plain[k])),'解读依据 · '+safe(r.plain.basis)+'　'+cites(r.plain.refs));
      }
      if(r.answer.length)lines.push('## 核心结论',...r.answer.map(p=>(p.basis?'【'+safe(p.basis)+'】':'')+safe(p.text)+' '+cites(p.refs)));
      for(const section of r.sections){
        lines.push('## '+safe(section.name));
        for(const f of section.findings)lines.push(safe(f.claim)+' '+cites([f.id])+(f.meaning?'　待核实 · '+safe(f.meaning):''));
      }
      if(r.gap)lines.push('## 证据局限',safe(r.gap));
      if(r.followups.length)lines.push('## 继续追问',...r.followups.map(q=>'- '+safe(q)));
      lines.push('## 来源',r.coverage?.used?'按可读文字分析，图表和扫描页可能遗漏。请核实原文。':'根据标题及可用摘要整理，请核实原文。');
      for(const e of r.evidence){
        const u=href(e.url).replaceAll('<','%3C').replaceAll('>','%3E');
        lines.push(cites([e.id])+' ['+safe(e.title)+'](<'+u+'>)　'+safe(e.source)+' · '+e.time.slice(0,10)+' · '+safe(e.label)+' · '+(e.origin==='local'?'本地':'联网')+(e.basis?' · '+safe(e.basis):''));
        if(e.fetchIssue)lines.push(safe(e.fetchIssue));
        if(e.reading){
          const d=e.reading;lines.push(readInfo(d)+'　[打开正文](<'+href(d.url)+'>)');
          for(const p of d.passages)lines.push('- ['+safe(p.place)+'](<'+placeUrl(d,p)+'>)　'+safe(p.point)+(p.quote?'\n\n  > '+safe(p.quote):''));
        }
      }
      for(const c of r.checks)lines.push('- '+safe(c.name)+'　'+(c.status==='ok'?c.count+' 条':safe(c.error)));
      const a=document.createElement('a');a.download='深度研究-'+r.asOf.slice(0,10)+'-'+r.question.replace(/[\\/:*?"<>|]/g,'').slice(0,25)+'.md';
      a.href=URL.createObjectURL(new Blob([lines.join('\n\n')],{type:'text/markdown;charset=utf-8'}));
      a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
    }
    function fill(q){
      selected=-1;removeAt=-1;notice='';question=q;draft();view();el('q').focus();
    }
    desk.addEventListener('input',e=>{
      if(e.target.id!=='dr-q')return;
      question=e.target.value;el('size').textContent=question.length+' / 180';el('start').disabled=!question.trim()||!!job;draft();
    });
    desk.addEventListener('change',e=>{if(e.target.id==='dr-days'){days=Number(e.target.value);draft()}});
    desk.addEventListener('keydown',e=>{
      if(e.target.id==='dr-q'&&e.isTrusted&&(e.ctrlKey||e.metaKey)&&e.key==='Enter'&&!e.isComposing){e.preventDefault();start()}
    });
    desk.addEventListener('click',e=>{
      const b=e.target.closest('[data-dr]');if(!b||b.disabled)return;
      const a=b.dataset.dr,k=b.dataset.drid,r=records[selected];
      if(a==='stop'){stop('已停止等待。已启动的本机研究仍会完成。');return}
      if(a==='start'){if(e.isTrusted)start();return}
      if(a==='mode'){mode=k;draft();view();return}
      if(a==='rounds'){rounds=Number(k);draft();view();return}
      if(a==='new'){rounds=1;fill('');return}
      if(a==='sample'){fill(examples[+k][1]);return}
      if(a==='history'){notice='';displayReport(+k);return}
      if(!r)return;
      if(a==='follow'){fill(r.followups[+k]);return}
      if(a==='export'){exportReport(r);return}
      if(a==='remove'){
        if(removeAt!==selected){removeAt=selected;b.textContent='确认移除';return}
        records.splice(selected,1);writeStore(key,records);displayReport(records.length?0:-1);return;
      }
      if(a==='back'&&lastCite?.isConnected){
        lastCite.scrollIntoView({block:'center',behavior:'instant'});lastCite.focus({preventScroll:true});return;
      }
      if(a==='cite'){
        const target=el('ref-'+k);if(!target)return;
        lastCite=b;desk.querySelector('[data-dr="back"]')?.remove();
        target.insertAdjacentHTML('beforeend',btn('back','↑ 返回引用处','','dr-link'));
        desk.querySelectorAll('.dr-highlight').forEach(t=>t.classList.remove('dr-highlight'));
        target.classList.add('dr-highlight');const details=target.querySelector('details');if(details)details.open=true;
        target.scrollIntoView({block:target.offsetHeight>window.innerHeight-36?'start':'center',behavior:'instant'});target.querySelector('a')?.focus({preventScroll:true});
      }
    });
    desk.addEventListener('radar-ready',e=>{
      connection=e.detail;
      const prev=readStore(pending,true);
      if(connection&&/^[0-9a-f]{32}$/.test(prev?.id)&&Date.now()-prev.start<3600000){
        job=prev;if(active())view();timer=setTimeout(poll,100);
      }
    },{once:true});
    function openReport(index){
      if(job||!Number.isInteger(index)||!records[index])return false;
      selected=index;removeAt=-1;notice='';loadOptions(records[index]);
      state.v=8;draft();paint();save();return true;
    }
    return {view,openReport,reports:()=>records.slice(),fill:q=>{if(!job)fill(q)}};
  })();
