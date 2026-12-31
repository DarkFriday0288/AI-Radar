const digestView=(()=>{
  const modes={'8':'8 条速览','20':'20 条精读',related:'关联报道',hn:'社区观点'};
  let mode='8';

  function ask(title,ids){
    const topic=esc(String(title).slice(0,180));
    const question=ids.length>1?'请对照所选报道，用通俗的话解释事件经过、各方说法的异同，以及仍有待核实的地方。':'请通俗解释这条资料，说明核心内容、实际影响和证据的局限。';
    return '<div class="dg-ask"><button type="button" class="cursor-interaction" data-qa-topic="'+question+'" data-qa-ids="'+esc(ids.slice(0,6).join(','))+'">问 DeepSeek</button>'+
      '<button type="button" class="cursor-interaction" data-study-topic="'+topic+'">深入研究</button><button type="button" data-track-topic="'+topic+'" data-track-ids="'+esc(ids.slice(0,12).join(','))+'">追踪事件</button></div>';
  }

  function references(rows,event){
    // A single library item can have several URLs from ingestion-time dedup.
    const details=rows.map(r=>{
      const refs=(r.refs||[]).filter(([name,url])=>url!==r.url||name!==r.source);
      const extras=refs.map(([name,url])=>link(url,name||url)).join(' · ');
      return '<li><div class="dg-meta">'+esc(r.source)+' · '+esc(stamp(r.time))+' · '+esc(r.score)+' 分</div>'+
        link(r.url,r.title,'dg-report')+(extras?'<div class="dg-meta">其他出处　'+extras+'</div>':'')+
        (rows.length>1?ask(r.title,[r.uid]):'')+'</li>';
    }).join('');
    return '<details class="dg-refs"><summary class="cursor-interaction">'+
      (rows.length>1?rows.length+' 篇相关报道':'查看出处')+' · '+num(event.sources)+' 个来源</summary><ul>'+details+'</ul></details>';
  }

  function story(event,index,byUid){
    const rows=event.ids.map(id=>byUid.get(id)).filter(Boolean);
    if(!rows.length)return '';
    const r=rows[0],signals=event.signals;
    const note=signals.length?'选读词　'+signals.map(esc).join('、')+' · 排序加 '+num(event.priority-r.score)+' 分':'按原始评分排序';
    return '<li class="dg-story"><span aria-hidden="true" class="dg-index">'+String(index+1).padStart(2,'0')+'</span>'+
      '<div class="dg-body"><div class="dg-meta"><b>'+esc(event.channel)+'</b> · '+esc(r.kind)+' · '+esc(r.source)+' · '+esc(stamp(r.time))+'</div>'+
      '<h3>'+link(r.url,r.title)+'</h3>'+inbox.abstract(r)+
      '<div class="dg-meta dg-match">'+note+(rows.length>6?' · 问答选取评分最高的 6 篇':'')+'</div>'+
      '<div class="dg-row">'+ask(r.title,rows.map(entry=>entry.uid))+inbox.actions(r,true)+'</div>'+
      '<div class="dg-row dg-read">'+references(rows,event)+rating(r,'small')+'</div></div></li>';
  }

  function criteria(d,stories){
    const counts={};
    for(const story of stories)counts[story.channel]=(counts[story.channel]||0)+1;
    const profiles=Object.entries(d.profiles).map(([channel,p])=>{
      const count=counts[channel]||0;
      return '<div class="dg-profile"><dt>'+esc(channel)+'<span>'+count+
        (mode==='related'?' 组':mode==='8'?' 条':' / '+num(p.limit))+'</span></dt><dd>'+esc(p.focus)+'</dd></div>';
    }).join('');
    return '<aside class="dg-side"><div class="dg-row"><h3>分领域选读</h3><span class="dg-meta">'+
      (mode==='related'?'关联组数':mode==='8'?'入选篇数':'入选 / 上限')+'</span></div>'+
      '<dl>'+profiles+'</dl><details><summary class="cursor-interaction">简报如何选出？</summary>'+
      '<p>从手动更新时最近 24 小时的内容中选读，跳过 GitHub 总榜记录、征稿等通知。各条以首个所属频道计数。</p>'+
      '<p>结合标题、中英文名称、动作和对象归组。MiniLM 可用时还参考语义相似度。每组展示原分最高的一篇。来源按名称计数，转载可能重复，关联报道也可能误合并。</p>'+
      '<p>领域线索在全库评分的实用项最多加 3 分。在此基础上，简报选读每匹配一类线索再加 3 分，最多加 12 分。</p>'+
      '<p>先为来源较多的事件预留一席，再给每个尚未入选的频道一席。精读版有论文时至少选一篇。空位按排序补齐，各频道遵守精读上限。关联报道列出所有合并组。</p></details></aside>';
  }

  function discussions(controls){
    const seen=new Set(),list=[];
    for(const r of feed.items){
      const d=qa.discussion(r);
      if(!d||!d.comments?.length||seen.has(d.storyId))continue;
      seen.add(d.storyId);list.push({r,d});
    }
    list.sort((a,b)=>b.d.asOf.localeCompare(a.d.asOf)||b.d.points-a.d.points);
    const rows=list.map(({r,d},i)=>'<li class="dg-story"><span class="dg-index">'+String(i+1).padStart(2,'0')+'</span><div class="dg-body"><div class="dg-meta">Hacker News · '+num(d.points)+' 分 · '+link(d.storyUrl,num(d.count)+' 条评论 ↗')+' · 采集于 '+esc(stamp(d.asOf))+'</div><h3>'+link(r.url,r.title)+'</h3>'+inbox.abstract(r)+
      d.comments.map(c=>'<div class="dg-comment">'+link(c.url,'@'+c.author+' ↗')+'　'+esc(c.text)+'</div>').join('')+
      '<div class="dg-ask"><button type="button" data-qa-ids="'+esc(r.uid)+'" data-qa-discussion="1" data-qa-topic="用中文概括文章和评论。区分作者观点、读者的质疑和还需证实的事实。">问 DeepSeek</button></div></div></li>').join('');
    byId('browse').innerHTML='<section class="dg-wrap"><div class="dg-head"><div><h2>社区观点</h2><p class="dg-meta">最近 7 天 · 每次更新最多补充 5 篇热门帖的前 3 条一级评论 · 个人意见未经核实</p></div><div class="dg-modes">'+controls+'</div></div><ol>'+(rows||'<li class="dg-empty">暂未获取热门帖的公开评论。</li>')+'</ol></section>';
  }

  function view(){
    const d=feed.digest;
    if(!d?.picks){
      byId('browse').innerHTML='<p class="dg-meta">本期暂无简报，手动更新后可查看。</p>';
      return;
    }
    const byUid=new Map(feed.items.map(row=>[row.uid,row]));
    const controls=Object.entries(modes).map(([key,label])=>
      '<button type="button" class="cursor-interaction" data-dg-mode="'+key+'" aria-pressed="'+(key===mode)+'">'+label+'</button>').join('');
    if(mode==='hn')return discussions(controls);
    const stories=d.picks[mode].map(i=>d.stories[i]);
    const empty=mode==='related'?'过去 24 小时没有识别到相同事件的多篇报道。':'过去 24 小时没有可选内容，可手动更新后再查看。';
    byId('browse').innerHTML='<section class="dg-wrap"><div class="dg-head"><div><h2>24 小时精选</h2><p class="dg-meta">截至 '+esc(stamp(feed.asOf))+' · '+num(d.articles)+' 篇候选 · '+num(d.events)+' 个事件 · '+num(d.merged)+' 组关联报道</p></div>'+
      '<div class="dg-modes" role="group" aria-label="简报篇幅">'+controls+'</div></div>'+
      '<div class="dg-main"><div><p class="dg-meta" role="status">'+
      (mode==='related'?'共 '+num(stories.length)+' 组 · 展开对照各篇报道':'本期入选 '+num(stories.length)+' 条 · 覆盖 '+new Set(stories.map(s=>s.channel)).size+' 个领域')+'</p>'+
      (stories.length?'<ol>'+stories.map((e,i)=>story(e,i,byUid)).join('')+'</ol>':'<p class="dg-empty">'+empty+'</p>')+
      '</div>'+criteria(d,stories)+'</div></section>';
  }

  desk.addEventListener('click',ev=>{
    const button=ev.target.closest('button[data-dg-mode]');
    if(!button||button.dataset.dgMode===mode)return;
    mode=button.dataset.dgMode;
    view();
    desk.querySelector('[data-dg-mode="'+mode+'"]')?.focus({preventScroll:true});
  });
  return {view};
})();
