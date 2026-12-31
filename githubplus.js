  const ghNames=['周榜','总榜','日榜','月榜'];
  const ghPeriods=['本周','累计','今日','本月'];
  function ghSnapshot(i=state.gh.board){
    return [boards.weeks[ghWeek],boards.overall,boards.daily,boards.monthly][i];
  }
  function ghRankChange(r,board){
    const ranks=board.previous?.ranks;
    if(!ranks)return '';
    const last=ranks[r.url],delta=last-r.rank;
    const mark=!last?'新上榜':delta>0?'↑ '+delta:delta<0?'↓ '+(-delta):'持平';
    const hint=!last?'上次榜单中未出现':'上次第 '+last+' 名，本次第 '+r.rank+' 名';
    const tone=!last||delta>0?'up':delta<0?'down':'same';
    return '<span class="rd-gh-delta rd-gh-'+tone+'" title="'+hint+'" aria-label="'+hint+'">'+mark+'</span>';
  }
  function ghActions(r){
    if(feed.inline)return '';
    const title=esc(r.title);
    const question='请用通俗的话评测 '+title+'，说明用途、适用人群和局限，并给出一个验证价值的小实验。请区分已有证据与待核实的判断。';
    const topic=title+' 项目评测';
    return '<div class="rd-gh-actions"><button type="button" class="cursor-interaction" data-qa-topic="'+question+'" data-qa-ids="'+esc(r.uid)+'" aria-label="问 DeepSeek 评测 '+title+'">问 DeepSeek</button><button type="button" class="cursor-interaction" data-study-topic="'+topic+'" aria-label="评测项目 '+title+'" title="查看用途、维护、正式发布、开放问题与试用建议">评测项目</button></div>';
  }
  function githubView(){
    if(state.gh.board>1&&!ghSnapshot())state.gh.board=0;
    const g=state.gh,total=g.board===1,week=g.board===0;
    const snapshot=ghSnapshot(),name=ghNames[g.board],period=ghPeriods[g.board];
    const stale=week?!ghWeek&&boards.stale:snapshot?.stale;
    const source=week?boards.url:snapshot?.url;
    const tabs=[2,0,3,1].filter(i=>i<2||ghSnapshot(i));
    const switcher='<div class="rd-gh-switch" role="group" aria-label="GitHub 榜单">'+tabs.map(i=>button('','gh-tab',i,ghNames[i],'aria-pressed="'+(i===g.board)+'"')).join('')+'</div>';
    const history=week&&boards.weeks.length>1?'<select id="rd-gh-week" class="cursor-interaction" aria-label="查看往期周榜">'+boards.weeks.map((s,i)=>'<option value="'+i+'" '+(i===ghWeek?'selected':'')+'>'+(i?esc(s.week)+' · '+stamp(s.asOf,true):'最近一期')+'</option>').join('')+'</select>':'';
    const head='<div class="rd-gh-head"><h2>GitHub 热门项目</h2>'+switcher+'<span class="rd-spacer"></span>'+history+link(source,total?'GitHub 仓库搜索 ↗':'GitHub Trending ↗','rd-gh-ref')+'</div>';
    const host=byId('browse');
    if(!snapshot?.rows?.length){host.innerHTML='<section class="rd-gh">'+head+'<div class="rd-empty">暂未取得'+name+'。下次手动更新时会重试。</div></section>';return}
    const rows=snapshot.rows;
    const picked=snapshot.picks.map(id=>rows.find(r=>r.uid===id)).filter(Boolean);
    const date=esc(snapshot.asOf.slice(0,16).replace('T',' '));
    const compared=snapshot.previous?.asOf?' · 名次变化对比 '+esc(snapshot.previous.asOf.slice(0,16).replace('T',' '))+' 的榜单':feed.inline||ghWeek?'':' · 下次更新可比较名次';
    const meta='<div class="rd-gh-meta">'+(stale?'<strong>显示上次结果，等待更新</strong> · ':'')+(total?'公开非 Fork 仓库 · 累计 Star 前 '+num(rows.length)+' 名':'GitHub 全球'+name+' · '+num(rows.length)+' 个项目')+'<span> · '+date+' 北京时间采集'+compared+'</span></div>';
    const cards=picked.map((r,i)=>{
      const tone=['blue','teal','violet'][i],repo=r.title.split('/')[1];
      const stars=period+(total?' ':' +')+num(total?r.total:r.added);
      return '<article class="rd-gh-card" style="--gh:var(--rd-'+tone+')"><div class="rd-gh-tagline"><span>'+esc(r.topic)+'</span><span>'+icon('star',13)+stars+'</span></div><h3>'+link(r.url,repo+' ↗')+'</h3><p>'+esc(r.summary)+'</p><p class="rd-gh-why">'+esc(r.why)+'</p>'+ghActions(r)+'</article>';
    }).join('');
    const picks=cards?'<div class="rd-gh-lead"><h3>'+(total?name:week&&ghWeek?'当周':period)+' AI 推荐</h3><span>优先选取榜单前列、用途不同的项目</span></div><div class="rd-gh-cards">'+cards+'</div>':'';
    const aiCount=rows.filter(r=>r.ai).length;
    const scope='<div class="rd-gh-scope" role="group" aria-label="项目范围">'+['全部项目 '+rows.length,'AI 相关 '+aiCount].map((t,i)=>button('','gh-filter',i,t,'aria-pressed="'+(!!i===g.ai)+'"')).join('')+'</div>';
    const options=total?['累计 Star 优先','阅读评分优先']:['GitHub 排名',period+'增星优先','阅读评分优先'];
    const optKeys=total?[0,2]:[0,1,2];
    const sort='<select id="rd-gh-sort" class="cursor-interaction" aria-label="项目排序">'+options.map((t,i)=>'<option value="'+optKeys[i]+'" '+(g.sort===optKeys[i]?'selected':'')+'>'+t+'</option>').join('')+'</select>';
    host.innerHTML='<section class="rd-gh">'+head+meta+picks+'<div class="rd-gh-tools">'+scope+'<span class="rd-spacer"></span>'+sort+'</div><div id="rd-gh-results" aria-live="polite"></div></section>';
    githubTable();
  }
  function githubTable(){
    const g=state.gh,total=g.board===1;
    const board=ghSnapshot(),name=ghNames[g.board],period=ghPeriods[g.board];
    const list=board.rows.filter(r=>!g.ai||r.ai);
    if(g.sort===1&&!total)list.sort((a,b)=>b.added-a.added||a.rank-b.rank);
    if(g.sort===2)list.sort((a,b)=>b.score-a.score||a.rank-b.rank);
    const per=feed.inline?5:10,pages=Math.max(1,Math.ceil(list.length/per));
    ghPage=Math.max(0,Math.min(ghPage,pages-1));
    const start=ghPage*per,measure=total?'total':'added';
    const max=Math.max(1,...board.rows.map(r=>r[measure]));
    const template='rd-gh-cols '+(total?'rd-gh-all':'rd-gh-week');
    const fields='<div class="rd-gh-labels '+template+'"><span>'+name+'</span><span>仓库与用途</span><span>语言</span><span>'+period+(total?' Star':'新增 Star')+'</span>'+(total?'':'<span>累计 Star</span>')+'<span>阅读评分</span></div>';
    const html=list.slice(start,start+per).map(r=>{
      const stars=(total?'':'+')+num(r[measure]);
      const progress=Math.round(1000*r[measure]/max)/10;
      const title=link(r.url,r.title+' ↗','rd-gh-repo')+ghRankChange(r,board)+(r.archived?'<span class="rd-gh-archived">已归档</span>':'')+inbox.project(r);
      const label='<span class="rd-gh-rank">'+String(r.rank).padStart(2,'0')+'</span>';
      const topic=r.summary.length>130?r.summary.slice(0,127)+'…':r.summary;
      const details='<div class="rd-gh-about">'+title+'<p>'+esc(topic)+'</p>'+(r.intro?'<details class="ib-extra"><summary class="cursor-interaction">大模型摘要</summary>'+esc(r.intro)+'</details>':'')+ghActions(r)+'</div>';
      const lang='<span class="rd-gh-lang">'+esc(r.language||'—')+'</span>';
      const change='<div class="rd-gh-gain"><span><span class="rd-gh-mini">'+period+' </span>'+stars+' '+icon('star',12)+'</span><div class="rd-gh-bar" aria-hidden="true"><i style="width:'+progress+'%"></i></div></div>';
      const all=total?'':'<span class="rd-gh-sum"><span class="rd-gh-mini">累计 </span>'+num(r.total)+'</span>';
      return '<article class="rd-gh-entry '+template+'" data-rank="'+r.rank+'" data-stars="'+r[measure]+'">'+label+details+lang+change+all+rating(r,'board')+'</article>';
    }).join('');
    const footer='<div class="rd-gh-pager"><span>'+num(list.length)+' 个项目 · '+(ghPage+1)+' / '+pages+' 页</span><span class="rd-spacer"></span>'+button('rd-pg','gh-page',-1,'上一页',ghPage?'':'disabled')+button('rd-pg','gh-page',1,'下一页',ghPage+1===pages?'disabled':'')+'</div>';
    byId('gh-results').innerHTML=html?fields+html+footer:'<div class="rd-empty">本期暂无符合条件的项目。</div>';
  }
