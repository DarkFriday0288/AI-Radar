const stockPanel=(()=>{
  const format=new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
  const price=v=>format.format(v);
  const pct=v=>(v>0?'+':'')+v.toFixed(2)+'%';
  const tone=v=>v>0?'up':v<0?'down':'flat';
  const short=d=>String(d).slice(5).replace('-','/');
  const market=feed.market||{};
  const rows=(Array.isArray(market.rows)?market.rows:[]).filter(r=>r&&Array.isArray(r.history)&&r.history.length>1&&r.history.length===r.dates?.length&&r.history.every(v=>Number.isFinite(v)&&v>0)&&Number.isFinite(r.percent)&&Number.isFinite(r.close));
  let active=-1,point=0;
  // Geometry is in percentages of the plot area. Text and point markers stay in CSS pixels.
  function series(r){
    const lo=Math.min(...r.history),hi=Math.max(...r.history),last=r.history.length-1;
    const points=r.history.map((v,i)=>[i/last*100,hi===lo?50:(hi-v)/(hi-lo)*100]);
    const coords=points.map(([x,y])=>x.toFixed(2)+','+y.toFixed(2)).join(' ');
    return {lo,hi,points,coords,last};
  }
  function line(g){
    return '<svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none"><polygon fill="currentColor" opacity=".075" points="0,100 '+g.coords+' 100,100"/><polyline fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke" points="'+g.coords+'"/></svg>';
  }
  function tile(r,index){
    const g=series(r);
    const warning=r.cached?'上次结果':r.stale?'待更新':'';
    const label=r.name+'，'+r.date+' 收盘 '+price(r.close)+' 点，日涨跌幅 '+pct(r.percent)+'，'+(warning?warning+'，':'')+'查看 '+r.history.length+' 个交易日走势';
    return '<button type="button" class="mk-tile cursor-interaction" data-market-index="'+index+'" data-market-tone="'+tone(r.percent)+'" aria-label="'+esc(label)+'" aria-expanded="'+(active===index)+'" aria-controls="mk-index-detail">'+
      '<span class="mk-name">'+esc(r.name)+'</span><span class="mk-close">'+price(r.close)+'</span>'+
      '<span class="mk-meta"><b>'+pct(r.percent)+'</b><time datetime="'+esc(r.date)+'">'+esc(short(r.date))+'</time></span>'+
      '<span class="mk-spark" aria-hidden="true">'+line(g)+'<i class="mk-end" style="top:'+g.points[g.last][1]+'%"></i></span>'+
      (warning?'<small class="mk-note">'+warning+'</small>':'')+'</button>';
  }
  function value(r,j){
    const diff=j?(r.history[j]/r.history[j-1]-1)*100:0;
    return '<b>'+price(r.history[j])+' 点</b>'+(j?'<span data-market-tone="'+tone(diff)+'">'+pct(diff)+'</span>':'');
  }
  function expanded(){
    const r=rows[active];if(!r)return '';
    const g=series(r),[x,y]=g.points[point],last=g.last;
    const options=r.dates.map((date,i)=>'<option value="'+i+'" '+(i===point?'selected':'')+'>'+esc(date)+'</option>').join('');
    const title=esc(r.market)+' · '+esc(r.name)+' · '+r.history.length+' 个交易日';
    const dates=[0,...(last>2?[Math.round(last/2)]:[]),last];
    return '<div class="mk-large"><div class="mk-line"><strong>'+title+'</strong>'+
      '<span class="mk-links">'+link(r.url,'指数行情 ↗')+link(r.dataUrl,'日线数据 ↗')+'<button type="button" data-market-dismiss class="mk-dismiss cursor-interaction">收起</button></span></div>'+
      '<div class="mk-line"><select class="mk-day cursor-interaction" data-market-day aria-label="选择交易日">'+options+'</select><span class="mk-value" aria-live="polite">'+value(r,point)+'</span></div>'+
      '<div class="mk-axes"><div class="mk-plot" role="img" aria-label="'+esc(r.name)+'，'+esc(r.dates[0])+' 至 '+esc(r.date)+' 收盘点位，区间最低 '+price(g.lo)+'，最高 '+price(g.hi)+'" style="--x:'+x+'%;--y:'+y+'%">'+
      line(g)+'<i class="mk-cursor"></i><i class="mk-marker"></i></div>'+
      '<span class="mk-scale"><span>'+price(g.hi)+'</span>'+(g.hi===g.lo?'':'<span>'+price(g.lo)+'</span>')+'</span>'+
      '<div class="mk-times">'+dates.map((i,j)=>'<span style="left:'+g.points[i][0]+'%;transform:translateX('+(j===0?0:j===dates.length-1?-100:-50)+'%)">'+esc(short(r.dates[i]))+'</span>').join('')+'</div></div></div>';
  }
  function html(){
    const source=market.source?link(market.url,market.source+' ↗'):'';
    const missing=Array.isArray(market.missing)?market.missing:[];
    const status=rows.length?(missing.length?'未取得 '+missing.map(esc).join('、'):market.stale?'部分行情尚未更新':''):'暂未取得历史收盘数据，下一轮将重试。';
    const info=market.asOf?'采集于 '+esc(market.asOf.slice(0,16).replace('T',' '))+' 北京时间':'';
    return '<section class="mk-panel" aria-label="股票市场指数"><div class="mk-line mk-header"><strong>主要指数</strong><span>最近收盘 · 非实时</span><span class="mk-source">'+source+'</span></div>'+
      (rows.length?'<div class="mk-grid">'+rows.map(tile).join('')+'</div>':'')+
      '<div class="mk-detail" id="mk-index-detail">'+expanded()+'</div>'+
      (status?'<div class="mk-note" role="status">'+status+'</div>':'')+
      (rows.length?'<div class="mk-line mk-foot"><span>日涨跌幅 · '+(rows.every(r=>r.history.length===20)?'近 20 个交易日走势':'近期交易日走势')+'</span><span>'+info+'</span></div>':'')+'</section>';
  }
  function inspect(panel,index){
    const r=rows[active];
    if(!r||index===point||!Number.isInteger(index)||index<0||index>=r.history.length)return;
    point=index;
    const plot=panel.querySelector('.mk-plot');
    const [x,y]=series(r).points[index];
    plot.style.setProperty('--x',x+'%');plot.style.setProperty('--y',y+'%');
    panel.querySelector('[data-market-day]').value=String(index);
    panel.querySelector('.mk-value').innerHTML=value(r,index);
  }
  function sample(event){
    const plot=event.target.closest('.mk-plot');
    if(!plot||!rows[active])return;
    const bounds=plot.getBoundingClientRect();
    const fraction=Math.max(0,Math.min(1,(event.clientX-bounds.left)/Math.max(1,bounds.width)));
    inspect(plot.closest('.mk-panel'),Math.round(fraction*(rows[active].history.length-1)));
  }
  desk.addEventListener('pointermove',event=>{if(event.pointerType==='mouse')sample(event)});
  desk.addEventListener('change',event=>{
    if(event.target.hasAttribute('data-market-day'))inspect(event.target.closest('.mk-panel'),Number(event.target.value));
  });
  desk.addEventListener('click',event=>{
    const btn=event.target.closest('[data-market-index],[data-market-dismiss]');
    if(!btn){sample(event);return}
    const panel=btn.closest('.mk-panel');if(!panel)return;
    const previous=active,idx=Number(btn.dataset.marketIndex);
    active=rows[idx]&&idx!==active?idx:-1;
    point=active>=0?rows[active].history.length-1:0;
    panel.querySelectorAll('[data-market-index]').forEach((node,i)=>node.setAttribute('aria-expanded',String(i===active)));
    panel.querySelector('.mk-detail').innerHTML=expanded();
    if(btn.hasAttribute('data-market-dismiss'))panel.querySelector('[data-market-index="'+previous+'"]')?.focus({preventScroll:true});
  });
  return {html};
})();
