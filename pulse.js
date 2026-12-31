const trends=(()=>{
  const sections={industries:'行业趋势',terms:'热词排行'};
  let period='day',scope='industries',selected=0,page=0;
  const pageSize=8,articleSize=3;

  function control(kind,key,label,cls='',active=null,disabled=false){
    const pressed=active===null?'':' aria-pressed="'+active+'"';
    return '<button type="button" data-pulse-'+kind+'="'+esc(key)+'" class="cursor-interaction pulse-'+cls+'"'+pressed+(disabled?' disabled':'')+'>'+label+'</button>';
  }
  function pager(kind,at,n){
    if(n<=1)return '';
    return '<div class="pulse-pager">'+control(kind,-1,'上一页','page',null,!at)+'<span>'+num(at+1)+' / '+num(n)+'</span>'+control(kind,1,'下一页','page',null,at===n-1)+'</div>';
  }
  function line(values,big=false){
    const max=Math.max(1,...values);
    const points=values.map((n,i)=>(i*100+50)+','+(96-92*n/max).toFixed(2));
    const poly=points.slice(0,-1).join(' ');
    const path='M'+points.join(' L')+' L650 100 L50 100 Z';
    const draw=(coords,dashed='')=>'<polyline vector-effect="non-scaling-stroke" points="'+coords+'" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="'+(big?2:1.6)+'" '+dashed+'/>';
    const dots=big?values.map((n,i)=>'<span class="pulse-dot" style="left:'+((i+.5)/7*100).toFixed(2)+'%;bottom:'+(4+92*n/max).toFixed(2)+'%"></span>').join(''):'';
    return '<span class="pulse-plot '+(big?'pulse-graph':'pulse-spark')+'" aria-hidden="true"><svg width="100%" height="100%" viewBox="0 0 700 100" preserveAspectRatio="none"><path d="'+path+'" fill="currentColor" opacity=".08"/>'+draw(poly)+draw(points.slice(-2).join(' '),'stroke-dasharray="'+(big?'5 4':'2 2')+'"')+'</svg>'+dots+'</span>';
  }
  function series(row){
    const dates=feed.pulse.dates;
    const labels=dates.map((v,i)=>'<span>'+esc(v.slice(0,2)+'/'+v.slice(3))+'<b>'+num(row.daily[i])+'</b></span>').join('');
    return '<div class="pulse-series"><div class="pulse-sub"><span>每日收录量</span><span>北京时间 · 虚线为今日进度</span></div>'+line(row.daily,true)+'<div class="pulse-axis">'+labels+'</div></div>';
  }
  function comparison(row){
    const baseline=(period==='day'?'前 24 小时':'前 7 天')+'收录 '+num(row.previous)+' 条';
    if(!row.comparable)return '<span class="pulse-base">'+baseline+' · 基期不足</span>';
    const diff=row.count-row.previous;
    const change=diff===0?'持平':diff>0?'增加 '+num(diff)+' 条':'减少 '+num(-diff)+' 条';
    return '<span class="pulse-base">'+baseline+' · 本期'+change+'</span>';
  }
  function ranking(block,rows){
    const tabs=Object.entries(sections).map(([key,label])=>control('scope',key,label,'tab',scope===key)).join('');
    const offset=Math.floor(selected/pageSize)*pageSize;
    const list=rows.slice(offset,offset+pageSize).map((row,k)=>{
      const i=offset+k;
      const text='<span class="pulse-number">'+String(i+1).padStart(2,'0')+'</span><span class="pulse-name">'+esc(row.name)+'</span>'+line(row.daily)+'<b>'+num(row.count)+'</b>';
      return control('row',i,text,'row',i===selected);
    }).join('');
    const other=scope==='terms'?'industries':'terms';
    const related=block[other].slice(0,6).map((item,i)=>control('jump',i,esc(item.name),'chip')).join('');
    return '<aside class="pulse-rank"><div class="pulse-tabs" role="group" aria-label="查看排行">'+tabs+'</div>'+
      '<div class="pulse-labels"><span>'+(scope==='terms'?'标题热词':'行业')+'</span><span>近 7 日</span><span>条数</span></div>'+list+
      pager('next',offset/pageSize,Math.ceil(rows.length/pageSize))+(related?'<div class="pulse-related"><h3>'+sections[other]+'</h3><div class="pulse-chips">'+related+'</div></div>':'')+'</aside>';
  }
  function detail(block,row){
    if(!row)return '<div class="pulse-empty">'+(scope==='terms'?'当前时段没有重复出现的有效热词。':'当前时段暂无可归类的内容。')+'</div>';
    const lookup=new Map(feed.items.map(r=>[r.uid,r]));
    const articles=row.uids.map(id=>lookup.get(id)).filter(Boolean);
    const pages=Math.ceil(articles.length/articleSize);
    page=Math.min(page,Math.max(0,pages-1));
    const parts=articles.slice(page*articleSize,(page+1)*articleSize).map(r=>{
      const hint=r.intro||'';
      const desc=hint?'<p class="pulse-summary">'+esc(hint)+'</p>':'';
      return '<article class="pulse-article"><div class="pulse-meta"><span>'+esc(r.source)+'</span><span>'+esc(r.time.slice(5,16).replace('T',' '))+'</span></div>'+
        '<h3 class="pulse-title">'+link(r.url,r.title+' ↗','pulse-link')+'</h3>'+desc+
        '<div class="pulse-article-tools">'+rating(r,'small')+inbox.actions(r,true)+'</div></article>';
    }).join('');
    const header='<div class="pulse-selected"><h3>'+esc(row.name)+'</h3>'+comparison(row)+'</div>';
    const stats='<div class="pulse-stats">'+esc(block.label)+'收录 <b>'+num(row.count)+'</b> 条 · '+num(row.sources)+' 个来源</div>';
    const label=articles.length<row.count?'精选关联资料':'关联资料';
    return '<section class="pulse-detail" aria-live="polite">'+header+stats+series(row)+
      '<div class="pulse-article-head"><h3>'+label+'</h3>'+pager('page',page,pages)+'</div>'+
      (parts||'<p class="pulse-empty">当前快照未包含对应条目。</p>')+'</section>';
  }
  function view(){
    const data=feed.pulse;
    if(!data?.day||!data?.week){
      byId('browse').innerHTML='<div class="pulse-empty">暂未生成趋势数据。</div>';
      return;
    }
    const block=data[period],rows=block[scope];
    if(selected>=rows.length)selected=0;
    const controls=['day','week'].map(key=>control('period',key,esc(data[key].label),'period',period===key)).join('');
    const head='<div class="pulse-head"><div><h2>趋势监控</h2><p>'+esc(block.label)+' · '+num(block.total)+' 条去重资料</p></div><div class="pulse-periods" role="group" aria-label="统计时段">'+controls+'</div></div>';
    byId('browse').innerHTML='<div class="pulse-wrap" data-section="'+scope+'">'+head+
      '<div class="pulse-main">'+ranking(block,rows)+detail(block,rows[selected])+'</div><p class="pulse-note">'+esc(data.notice)+'</p></div>';
  }
  desk.addEventListener('click',event=>{
    const b=event.target.closest('.pulse-wrap button');
    if(!b||b.disabled)return;
    const d=b.dataset;
    let focus;
    if(d.pulsePage){
      page=Math.max(0,page+Number(d.pulsePage));
      focus='[data-pulse-page="'+d.pulsePage+'"]';
    }else{
      if(d.pulsePeriod){
        period=d.pulsePeriod;selected=0;
        focus='[data-pulse-period="'+period+'"]';
      }else if(d.pulseScope){
        scope=d.pulseScope;selected=0;
        focus='[data-pulse-scope="'+scope+'"]';
      }else if(d.pulseJump!==undefined){
        scope=scope==='terms'?'industries':'terms';
        selected=Number(d.pulseJump);
      }else if(d.pulseRow!==undefined){
        selected=Number(d.pulseRow);
      }else if(d.pulseNext){
        selected=(Math.floor(selected/pageSize)+Number(d.pulseNext))*pageSize;
        focus='[data-pulse-next="'+d.pulseNext+'"]';
      }else return;
      page=0;
    }
    view();
    const button=desk.querySelector(focus||'[data-pulse-row="'+selected+'"]');
    (button?.disabled?desk.querySelector('[data-pulse-row="'+selected+'"]'):button)?.focus({preventScroll:true});
  });
  function select(type,index){
    period='day';scope=type;selected=index;page=0;
  }
  return {view,select};
})();
