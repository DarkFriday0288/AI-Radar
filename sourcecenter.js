const sourceCenter=(()=>{
  const pageSize=16, stats=new Map((feed.sources||[]).map(s=>[s.name,s]));
  const initial=feed.catalog||{rows:[],channels:[],warning:'当前快照没有来源目录，请重新读取。'};
  const cacheKey='ai-radar.source-center.v1.'+(globalThis.location?.pathname||'');
  const current=()=>state.v===13, el=id=>document.getElementById('sc-'+id);
  const defaults=()=>({q:'',group:'',status:'',age:'',amount:'',sort:''});
  let catalog=initial,filters=defaults(),page=0,selected=new Set(),busy=false,notice='',failed=false;
  let adding=false,draft={name:'',url:'',channel:'科技'},preview=null,review=null,pending=null;
  const valid=value=>value&&Array.isArray(value.rows)&&Array.isArray(value.channels)&&typeof value.version==='string'
    &&value.rows.every(s=>s&&typeof s.name==='string'&&typeof s.url==='string'&&typeof s.enabled==='boolean');
  try{
    const saved=JSON.parse(localStorage.getItem(cacheKey));
    if(!feed.inline&&!initial.warning&&saved?.asOf===feed.asOf&&saved.base===initial.version&&valid(saved.catalog))catalog=saved.catalog;
  }catch{}
  function remember(next){
    catalog=next;
    try{
      if(!feed.inline&&!next.warning)localStorage.setItem(cacheKey,JSON.stringify({asOf:feed.asOf,base:initial.version,catalog:next}));
    }catch{}
  }
  const btn=(cmd,label,cls='',index='')=>'<button type="button" class="cursor-interaction sc-btn '+cls+'" data-sc="'+cmd+'" data-index="'+index+'"'+(busy?' disabled':'')+'>'+label+'</button>';
  const note=(value,error=false)=>{notice=value;failed=error};
  const statusOf=s=>{
    const stat=stats.get(s.name);
    if(!s.enabled)return 'paused';
    if(!stat||stat.status==='paused')return 'waiting';
    if(stat.status==='error')return 'error';
    return stat.count?'ok':'quiet';
  };
  const states={ok:'正常',error:'异常',paused:'暂停',quiet:'近 7 天无内容',waiting:'待更新'};
  const typeLabels={feed:'RSS / Atom',hn:'Hacker News',filter:'主题订阅',arxiv:'arXiv',index:'站点索引',newsrss:'Google 新闻',
    release:'版本',ghactivity:'公开动态',github:'仓库搜索',crossref:'Crossref',works:'OpenAlex',trending:'趋势榜',starboard:'总榜'};
  function select(key,label,items){
    return '<select data-scf="'+key+'" aria-label="'+label+'">'+[['',label],...items].map(([value,text])=>'<option value="'+
      esc(value)+'"'+(filters[key]===value?' selected':'')+'>'+esc(text)+'</option>').join('')+'</select>';
  }
  function matching(){
    const q=filters.q.trim().toLowerCase(),asOf=Date.parse(feed.asOf);
    const result=catalog.rows.map((s,i)=>({s,i,stat:stats.get(s.name)})).filter(({s,stat})=>{
      if(q&&![s.name,s.group,s.channel,s.url,s.mode].join(' ').toLowerCase().includes(q))return false;
      if(filters.group&&s.group!==filters.group)return false;
      const key=filters.status;
      if(key&&!(key==='enabled'?s.enabled:key==='custom'?s.custom:key==='builtin'?!s.custom:statusOf(s)===key))return false;
      const days=(asOf-Date.parse(stat?.latest||''))/86400000;
      if(filters.age==='never'&&Number.isFinite(days))return false;
      if(filters.age==='old'&&!(days>7))return false;
      if(+filters.age>0&&!(days<=Number(filters.age)))return false;
      const n=stat?.count;
      if(filters.amount==='zero'&&n!==0)return false;
      if(filters.amount==='few'&&!(n>0&&n<10))return false;
      if(filters.amount==='many'&&!(n>=10))return false;
      return true;
    });
    if(filters.sort==='count')result.sort((a,b)=>(b.stat?.count??-1)-(a.stat?.count??-1));
    if(filters.sort==='fresh')result.sort((a,b)=>(b.stat?.latest||'').localeCompare(a.stat?.latest||''));
    if(filters.sort==='name')result.sort((a,b)=>a.s.name.localeCompare(b.s.name,'zh-CN'));
    if(filters.sort==='error')result.sort((a,b)=>Number(statusOf(b.s)==='error')-Number(statusOf(a.s)==='error'));
    return result;
  }
  function overview(){
    const all=catalog.rows;
    return [['','全部来源',all.length],['enabled','启用',all.filter(s=>s.enabled).length],
      ['error','采集异常',all.filter(s=>statusOf(s)==='error').length],['paused','已暂停',all.filter(s=>!s.enabled).length],
      ['custom','自订',all.filter(s=>s.custom).length]].map(([key,label,n])=>
      '<button type="button" data-scs="'+key+'" class="sc-metric cursor-interaction" aria-pressed="'+(filters.status===key)+
      '"><span>'+label+'</span><strong>'+n+'</strong></button>').join('');
  }
  function record({s,i,stat}){
    const status=statusOf(s),count=stat?.count??'—',latest=stamp(stat?.latest);
    const info=status==='error'?'<div class="sc-error">'+esc(stat.error||'读取失败')+'</div>':!s.enabled&&['gdelt','bluesky'].includes(s.mode)?'<div class="sc-help">公共接口可能限流</div>':'';
    const details='<details><summary class="cursor-interaction">'+esc(s.host)+' · '+esc(typeLabels[s.mode]||s.mode)+'</summary>'+
      '<div class="sc-detail">'+link(s.url,s.url)+'<br>上次成功　'+esc(stamp(stat?.success))+' · 读取 '+esc(stat?.read??'—')+' 条</div></details>';
    return '<li class="sc-record"><input type="checkbox" data-sc-row="'+i+'" aria-label="选择 '+esc(s.name)+'"'+(selected.has(s.name)?' checked':'')+'>'+
      '<div class="sc-source"><strong>'+esc(s.name)+'</strong>'+(s.custom?'<small>自订</small>':'')+details+info+'</div>'+
      '<span class="sc-group">'+esc(s.group)+'</span><span class="sc-state sc-'+status+'">'+states[status]+'</span>'+
      '<span class="sc-time"><i>最新 </i>'+esc(latest)+'</span><span class="sc-count"><i>近 7 天 </i>'+esc(count)+'<i> 条</i></span>'+
      '<div class="sc-actions">'+btn('toggle',s.enabled?'暂停':'启用',s.enabled?'':'sc-blue',i)+(s.custom?btn('delete','删除','sc-delete',i):'')+'</div></li>';
  }
  function results(){
    if(!current()||!el('results'))return;
    const found=matching(),pages=Math.max(1,Math.ceil(found.length/pageSize));
    page=Math.min(page,pages-1);
    const rows=found.slice(page*pageSize,(page+1)*pageSize);
    const pager=pages>1?'<div class="sc-pager">'+(page?btn('prev','上一页'):'')+'<span>'+(page+1)+' / '+pages+'</span>'+
      (page+1<pages?btn('next','下一页'):'')+'</div>':'';
    const bulk=selected.size?'<b>已选 '+selected.size+' 个</b>'+btn('enable','批量启用')+btn('disable','批量暂停')+btn('clear','取消选择','sc-flat'):'';
    el('results').innerHTML='<div class="sc-toolbar"><div class="sc-buttons"><span>匹配 '+found.length+' 个</span>'+
      (found.length?btn('select','选择全部匹配','sc-flat'):'')+bulk+'</div>'+pager+'</div>'+
      (rows.length?'<div class="sc-record sc-columns"><input type="checkbox" id="sc-all" aria-label="勾选本页">'+
       '<span>来源与订阅地址</span><span>分组</span><span>采集状态</span><span>最新内容</span><span>近 7 天</span><span>管理</span></div>'+
       '<ul class="sc-list">'+rows.map(record).join('')+'</ul>'+pager:'<div class="sc-empty">没有匹配的来源。'+btn('reset','重置筛选','sc-flat')+'</div>');
    if(el('all')){
      const n=rows.filter(({s})=>selected.has(s.name)).length;
      el('all').checked=n===rows.length;el('all').indeterminate=n>0&&n<rows.length;
    }
  }
  function editor(){
    if(!adding)return '';
    const samples=preview?'<div class="sc-sample"><b>验证成功 · 近 30 天可收录 '+preview.count+' 条</b>'+
      (preview.rows.length?preview.rows.map(r=>'<p>'+esc(stamp(r.time))+'　'+esc(r.title)+'</p>').join(''):'<p>订阅有效，当前没有近 30 天的内容。</p>')+'</div>':'';
    return '<section class="sc-panel"><h3>添加自订来源</h3><p class="sc-help">仅支持公开 HTTPS 的 RSS 或 Atom。请勿粘贴含密钥的私人地址。验证会联网读取该订阅。</p>'+
      '<div class="sc-fields"><label>来源名称<input id="sc-name" maxlength="60" placeholder="如 设计周刊" value="'+esc(draft.name)+'"></label>'+
      '<label>订阅地址<input id="sc-url" type="url" maxlength="2048" autocomplete="off" placeholder="https://…" value="'+esc(draft.url)+'"></label>'+
      '<label>频道<select id="sc-channel">'+catalog.channels.map(c=>'<option '+(draft.channel===c?'selected':'')+'>'+esc(c)+'</option>').join('')+'</select></label></div>'+
      samples+'<div class="sc-buttons" id="sc-add-actions">'+addControls()+'</div></section>';
  }
  function addControls(){return btn(preview?'save':'preview',preview?'确认订阅':'验证并预览','sc-primary')+btn('cancel','取消')}
  function promptPanel(){
    if(pending)return '<section class="sc-panel"><h3>'+esc(pending.label)+'</h3><p class="sc-help">'+
      (pending.action==='delete'?'此操作会移除该订阅，下次手动更新后其独有内容将退出动态库。可先导出配置备份。':'更改下次手动更新的采集范围。暂停不清除保留期内的历史记录。')+
      '</p><div class="sc-buttons">'+btn('confirm','确认','sc-primary')+btn('cancel','取消')+'</div></section>';
    if(!review)return '';
    return '<section class="sc-panel"><h3>导入前核对 · '+review.changes.length+' 项变化</h3><p class="sc-help">按名称合并，保留文件未列出的来源。已跳过 '+review.ignored+
      ' 个未知内置来源。此处只校验格式，启用的地址将在下次手动更新时联网。请核对来源及地址。</p><ul class="sc-changes">'+
      review.changes.map(c=>'<li><b>'+esc(c.action)+'</b>　'+esc(c.name)+(c.url?'<br>'+esc(c.url):'')+'</li>').join('')+'</ul><div class="sc-buttons">'+
      (review.changes.length?btn('apply','确认合并','sc-primary'):'')+btn('cancel','关闭')+'</div></section>';
  }
  function view(){
    if(!current())return;
    const groupOptions=[...new Set(catalog.rows.map(s=>s.group))].map(x=>[x,x]);
    byId('browse').innerHTML='<section class="sc-root" aria-busy="'+busy+'"><div class="sc-head"><div><h2>信息源管理中心</h2>'+
      '<p class="sc-help">仅在手动更新时采集。暂停后，保留期内的历史内容仍可查看。</p></div><div class="sc-buttons">'+
      btn('reload','重新读取')+btn('export','导出配置')+btn('import','导入配置')+btn('add','＋ 添加来源','sc-primary')+
      '<input type="file" id="sc-file" accept=".json,application/json" hidden></div></div>'+
      '<div class="sc-overview">'+overview()+'</div>'+
      (catalog.warning?'<p class="sc-notice sc-error">'+esc(catalog.warning)+'</p>':'')+
      (catalog.rows.length&&!catalog.rows.some(r=>r.enabled)?'<p class="sc-notice">全部来源已暂停，请先启用至少一个来源再手动更新。</p>':'')+
      '<div id="sc-message" role="status" class="'+(notice?'sc-notice ':'')+(failed?'sc-error':'')+'">'+esc(notice)+'</div>'+
      editor()+promptPanel()+'<div class="sc-filters"><input type="search" id="sc-q" placeholder="搜索名称、域名、分组" aria-label="搜索来源" value="'+esc(filters.q)+'">'+
      select('group','全部分组',groupOptions)+select('status','全部状态',[['enabled','启用'],['builtin','内置来源'],['custom','自订来源'],...Object.entries(states)])+
      select('age','最新内容时间',[['1','24 小时内'],['7','7 天内'],['30','30 天内'],['old','超过 7 天'],['never','暂无时间']])+
      select('amount','近 7 天条数',[['zero','0 条'],['few','1 至 9 条'],['many','至少 10 条']])+
      select('sort','默认排序',[['error','异常优先'],['count','条数从多到少'],['fresh','最新内容优先'],['name','来源名称']])+btn('reset','重置','sc-flat')+'</div>'+
      '<div id="sc-results"></div><p class="sc-help">统计截至 '+esc(stamp(feed.asOf))+'，时间为北京时间。展开域名可查看订阅地址和上次成功时间。重新读取仅同步本机配置。</p></section>';
    results();
    if(busy)desk.querySelectorAll('.sc-root input,.sc-root select,.sc-root button').forEach(control=>control.disabled=true);
  }
  function reveal(){if(current())desk.querySelector('.sc-panel,#sc-message')?.scrollIntoView?.({block:'nearest'})}
  function closePanels(){review=pending=preview=null;adding=false}
  function cancelBatch(){
    if(pending?.action==='set'){pending=null;desk.querySelector('.sc-panel')?.remove()}
  }
  function reset(){filters=defaults();page=0;selected.clear()}
  function download(data){
    const url=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download='AI-Radar-sources.json';
    document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);
  }
  async function request(action,params={}){
    if(busy)return;
    busy=true;note(action==='preview'||action==='add'?'正在验证公开订阅…':'正在连接本机程序…');view();reveal();
    try{
      const result=await localAction('sources',action==='list'?{action}:{action,version:catalog.version,...params});
      if(action==='preview'){preview=result.preview;note('预览完成，确认订阅后才会保存。')}
      else if(action==='review'){review={...result.review,data:params.data};note('配置校验完成，尚未写入。')}
      else if(action==='export'){download(result.data);note('已生成配置文件，仅包含内置开关和自订来源。')}
      else{
        if(!valid(result.catalog))throw Error('本机返回的目录无效，请重新读取。');
        remember(result.catalog);closePanels();selected.clear();
        if(action==='add'){draft={name:'',url:'',channel:'科技'};reset();filters.status='custom'}
        note(action==='list'?'已重新读取本机配置。':result.message+' 设置已保存，下次手动更新生效。');
      }
    }catch(err){note(err?.message||'无法连接本机程序，请稍后再试。',true)}
    finally{busy=false;view();reveal()}
  }
  desk.addEventListener('input',event=>{
    if(!current()||busy)return;
    const target=event.target;
    if(target===el('q')){cancelBatch();filters.q=target.value;page=0;selected.clear();results()}
    if(target===el('name')||target===el('url')||target===el('channel')){
      draft={name:el('name').value,url:el('url').value,channel:el('channel').value};
      if(preview){preview=null;desk.querySelector('.sc-sample')?.remove();el('add-actions').innerHTML=addControls();el('message').textContent='内容有变化，请重新验证。'}
    }
  });
  desk.addEventListener('change',async event=>{
    if(!current()||busy)return;
    const t=event.target;
    if(t===el('file')){
      const file=t.files[0];if(!file)return;
      closePanels();
      try{
        if(file.size>512*1024)throw Error('请选择不超过 512 KB 的配置。');
        const data=JSON.parse(await file.text());
        await request('review',{data});
      }catch(err){note(err instanceof SyntaxError?'无法解析 JSON，请选择来源中心导出的配置。':err.message,true);view()}
    }else if(t.dataset.scf){cancelBatch();filters[t.dataset.scf]=t.value;page=0;selected.clear();view()}
    else if(t===el('all')||t.dataset.scRow!==undefined){
      cancelBatch();
      const chosen=t===el('all')?matching().slice(page*pageSize,(page+1)*pageSize).map(r=>r.s):[catalog.rows[Number(t.dataset.scRow)]];
      chosen.forEach(s=>t.checked?selected.add(s.name):selected.delete(s.name));results();
    }
  });
  desk.addEventListener('click',event=>{
    if(!current()||busy)return;
    const b=event.target.closest('button[data-sc],button[data-scs]');if(!b)return;
    const cmd=b.dataset.sc,source=catalog.rows[Number(b.dataset.index)];
    if(cmd==='import'){el('file').click();return}
    if(cmd==='reload')return request('list');
    if(cmd==='export')return request('export');
    if(cmd==='preview'||cmd==='save')return request(cmd==='save'?'add':'preview',{entry:{name:draft.name.trim(),url:draft.url.trim(),channel:draft.channel,enabled:true}});
    if(cmd==='apply'&&review)return request('import',{data:review.data});
    if(cmd==='confirm'&&pending)return request(pending.action,pending.params);
    if(cmd==='toggle')return request('set',{names:[source.name],enabled:!source.enabled});
    if(cmd==='clear'){cancelBatch();selected.clear();results();return}
    if(cmd==='select'){cancelBatch();selected=new Set(matching().map(r=>r.s.name));results();return}
    if(cmd==='next'||cmd==='prev'){page+=cmd==='next'?1:-1;results();el('results').scrollIntoView?.({block:'start'});return}
    closePanels();note('');
    if(cmd==='reset'||b.dataset.scs!==undefined){reset();filters.status=b.dataset.scs||''}
    if(cmd==='add')adding=true;
    if(cmd==='delete')pending={action:'delete',params:{name:source.name},label:'删除「'+source.name+'」？'};
    if(cmd==='enable'||cmd==='disable'){
      const enabled=cmd==='enable',names=catalog.rows.filter(s=>selected.has(s.name)&&s.enabled!==enabled).map(s=>s.name);
      if(names.length)pending={action:'set',params:{names,enabled},label:'确认'+(enabled?'启用':'暂停')+' '+names.length+' 个来源？'};
      else note('所选来源已处于该状态。');
    }
    view();
    if(adding)el('name')?.focus();
    if(pending)desk.querySelector('.sc-panel')?.scrollIntoView?.({block:'nearest'});
  });
  return {view};
})();
