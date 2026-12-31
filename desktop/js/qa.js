  const qa=(()=>{
    const scopes={feed:'动态库',saved:'我的收藏',notes:'私人笔记',report:'研究报告',knowledge:'知识库',open:'通用问答'};
    const examples=['本周有哪些开源项目值得试用？','最近的 AI 论文有哪些实际用途？','芯片行业有哪些新动向？'];
    const messages={saved:'密钥已加密保存，可以发送问题了。',removed:'已移除本机密钥。',cancelled:'已取消设置。',environment:'已移除本地文件，仍可使用环境变量中的密钥。',
      missing:'请先点击「设置密钥」配置 DeepSeek API Key，再手动发送。',auth:'密钥验证失败，请重新设置。',balance:'DeepSeek 余额不足，请在开放平台检查账户。',denied:'DeepSeek 拒绝访问，请检查账户权限。',rate:'调用过于频繁，请稍后重试。',network:'未能收到 DeepSeek 的回复，请检查网络。',input:'请求未通过校验，请精简问题或减少资料。',format:'DeepSeek 返回的内容无法解析。',service:'DeepSeek 服务暂时不可用。',error:'本机程序运行失败，请检查 Python，或在项目目录运行「python -X utf8 -B src/deepseek_qa.py」设置密钥。',
      bridge:'未能连接本机问答程序。请允许浏览器启动本地应用、访问本地网络，并确认没有其他页面同时提问。',timeout:'没有收到本机回应。请允许浏览器打开本地应用，或在项目目录运行「python -I -X utf8 -B src/workbench_link.py --install」后刷新页面。'};
    const el=id=>document.getElementById('qa-'+id);
    const cut=(x,n)=>String(x||'').slice(0,n).replace(/[\uD800-\uDBFF]$/,'');
    const uniqueText=arr=>uniq(arr.filter(Boolean)).join('\n');
    let connection=null,busy=false,query='',model=modelCenter.preferred(),scope='feed',found=[],picked=new Set(),searched=false,notice='',result=null,previous='',pinned=false;
    desk.addEventListener('radar-ready',e=>{connection=e.detail;if(state.v===10)view()},{once:true});
    function discussion(row){
      return (row.refs||[]).map(([,u])=>feed.community?.[u]).find(Boolean)||feed.community?.[row.url];
    }
    function item(r,note=''){
      const text=uniqueText([r.intro,r.desc,note&&'个人笔记 · '+note]);
      return {url:r.url,meta:[r.kind,...r.tags||[],...r.sections||[]].join(' '),score:r.score||0,
        time:r.time,body:{title:cut(r.title,350),source:cut(r.source,110),date:cut(r.time,10),text:cut(text,2600)}};
    }
    function report(r){
      const passages=r.evidence.flatMap(t=>(t.reading?.passages||[]).slice(0,2).map(p=>t.title+' · '+p.place+' · '+p.point));
      const analysis=[...(r.review?.items||[]),...(r.crossChecks||[])].map(f=>f.label+' · '+f.text);
      const lines=[r.plain?.takeaway,...r.answer.map(p=>p.text),...analysis,...passages,...r.sections.flatMap(s=>s.findings.map(f=>f.claim)),...r.evidence.map(t=>t.title),r.gap];
      return {body:{title:cut(r.question,350),source:'本地研究报告摘录',date:cut(r.asOf,16),text:cut(uniqueText(lines),2600)},
        links:r.evidence.map(t=>({title:t.title,url:t.url}))};
    }
    function evidenceRows(r){
      const out=[];
      for(const t of r.evidence){
        const notes=t.reading?.passages?.map(p=>p.place+' · '+p.point)||[];
        if(!notes.length&&!t.desc)continue;
        const label=notes.length?(t.reading.extract?'原文摘录':'正文笔记'):'来源简介';
        out.push({url:notes.length?t.reading.url:t.url,full:!!notes.length,body:{title:cut(t.title,350),source:cut(label+' · '+t.source,110),date:cut(t.time,10),text:cut(notes.length?uniqueText(notes):t.desc,2600)}});
      }
      return out.sort((a,b)=>Number(b.full)-Number(a.full)).slice(0,7);
    }
    function rank(pool,q){
      const cleaned=q.toLowerCase().replace(/最近|今日|今天|本周|这周|哪些|有什么|什么|有何|怎么|如何|有哪些|为什么|可以|值得|关注|请问|介绍|总结|最新|主要|进展|变化|动向|消息|帮我|分别|情况|适合|影响|通俗|实际|用途|试用|比较|一下|关于|推荐/g,' ');
      const words=cleaned.match(/[a-z0-9][a-z0-9+#_.-]*|[\u3400-\u9fff]{2,}/g)||[];
      const terms=uniq(words.flatMap(w=>w.length>2&&/^[\u3400-\u9fff]/.test(w)?[w,...Array.from(w.slice(1),(_,i)=>w.slice(i,i+2))]:[w])).filter(w=>!['的有','的是','哪些','的最','the','what','how','for','and','are','新进','项目的'].includes(w)).slice(0,45);
      for(const [k,extra] of [['开源','github'],['芯片','chip'],['大模型','llm'],['推理','inference'],['智能体','agent'],['英伟达','nvidia'],['设计','design'],['论文','arxiv']])if(q.includes(k))terms.push(extra);
      const span=/今天|今日|24\s*小时/.test(q)?1:/最近|这周|本周|近一周/.test(q)?7:0;
      const hits=terms.map(()=>0),rows=[];
      const match=terms.map(w=>/^[a-z0-9]+$/.test(w)?new RegExp('\\b'+w+'\\b'):null);
      for(const row of pool){
        const m=row.body,age=(now-Date.parse(m.date))/day;
        if(span&&now-Date.parse(row.time||m.date)>span*day)continue;
        const a=m.title.toLowerCase(),b=(m.source+' '+(row.meta||'')).toLowerCase(),c=m.text.toLowerCase();
        const weight=terms.map((w,i)=>{
          const has=t=>match[i]?match[i].test(t):t.includes(w);
          const v=has(a)?4:has(b)?2:has(c)?1:0;
          if(v)hits[i]++;
          return v;
        });
        if(!terms.length||weight.some(Boolean))rows.push({row,weight,base:(row.score||0)/100+1/(1+Math.max(0,age||0))});
      }
      for(const x of rows)x.rank=x.base+x.weight.reduce((s,v,i)=>s+v*(1+Math.log((pool.length+1)/(hits[i]+1))),0);
      return rows.sort((a,b)=>b.rank-a.rank).slice(0,12).map(x=>x.row);
    }
    function matchLocal(){
      let pool=[];
      if(scope==='feed')pool=feed.items.map(r=>item(r));
      if(scope==='report')pool=investigations.reports().map(report);
      if(scope==='knowledge')pool=knowledge.rows();
      if(scope==='saved'||scope==='notes')pool=inbox.qaSaved().filter(x=>scope==='saved'?x.star:x.note||x.item.uid.startsWith('m_')).map(x=>item(x.item,scope==='notes'?x.note:''));
      found=rank(pool,query);
      searched=true;pinned=false;notice='';
      picked=new Set(scope==='feed'?found.slice(0,5).map((_,i)=>i):[]);
      view();
    }
    const action=(op,label,c='',disabled=false)=>'<button type="button" class="cursor-interaction '+c+'" data-qa-do="'+op+'" '+(busy||disabled?'disabled':'')+'>'+label+'</button>';
    const sourceLinks=row=>(row.links||[]).map(t=>'<div>'+link(t.url,t.title+' ↗')+'</div>').join('');
    function preview(){
      if(scope==='open')return '<p>通用问答只发送问题和你选择带上的前文，不读取本地资料。模型无法核实实时信息。</p>';
      if(!searched)return '<p>先在本机检索。展开每一条可核对将发送的标题、来源、日期和片段。</p>';
      if(!found.length)return '<p>没有匹配的资料。试试更短的关键词，或清空问题后浏览该范围的最新资料。</p>';
      return '<div class="qa-row"><b id="qa-count">已选 '+picked.size+' / 8</b>'+action('none','取消全选')+'<span>勾选后才随问题发送</span></div>'+
       found.map(({body:m,url,links},i)=>'<div class="qa-doc"><input type="checkbox" data-qa-pick="'+i+'" aria-label="选择 '+esc(m.title)+'" '+(picked.has(i)?'checked':'')+(busy?' disabled':'')+'><details><summary><small>'+esc(m.source)+' · '+esc(m.date)+'</small>'+esc(m.title)+'</summary><p>'+esc(m.text||'仅标题')+'</p>'+(links?sourceLinks({links}):link(url,'查看原文 ↗'))+'</details></div>').join('');
    }
    function answer(){
      if(!result)return '';
      const {reply,refs,q}=result;
      let citations=0;
      const html=esc(reply.answer).replace(/\[(\d{1,5})\]/g,(str,n)=>{
        const ref=refs[Number(n)-1];
        if(!ref)return str;
        citations++;
        return ref.url?link(ref.url,str,'qa-cite'):'<button type="button" class="qa-cite" data-qa-ref="'+n+'">'+str+'</button>';
      });
      return '<section class="qa-answer"><div class="qa-row"><b>'+esc(reply.model)+'</b>'+action('follow','继续追问')+action('store','存入知识库')+action('export','导出问答')+'</div><h3>'+esc(q)+'</h3><p>'+html+'</p>'+
        (reply.truncated?'<small>回答达到了长度上限，可能不完整。</small>':'')+
        (refs.length&&!citations?'<small>本次回答未附上有效编号，请对照资料核实。</small>':'')+
        (refs.length?'<div class="qa-refs"><b>本次依据</b> · 引用编号由模型生成，请核对原文'+refs.map((r,i)=>'<details id="qa-ref-'+(i+1)+'"><summary>['+(i+1)+'] '+esc(r.body.title)+'</summary><p>'+esc(r.body.text)+'</p>'+link(r.url,'打开原文 ↗')+sourceLinks(r)+'</details>').join('')+'</div>':'')+'</section>';
    }
    function view(){
      if(state.v!==10)return;
      const lock=busy?' disabled':'';
      byId('browse').innerHTML='<div class="qa-wrap"><div class="qa-row qa-head"><h2>'+icon('spark',21)+' AI 问答</h2><span>DeepSeek</span><i></i>'+link('https://platform.deepseek.com/api_keys','获取 API Key ↗')+action('setup','设置密钥','qa-alt')+'</div>'+
       '<div class="qa-grid"><section class="qa-compose"><label for="qa-q">想弄明白什么？</label>'+
       '<textarea id="qa-q" rows="4" maxlength="1600" placeholder="输入问题，或先输入关键词在本机查找资料"'+lock+'>'+esc(query)+'</textarea>'+
       (previous?'<details class="qa-prev"><summary>本次会附上上轮问答摘录</summary><p>'+esc(previous)+'</p></details>'+action('forget','去掉前文'):'')+
       '<div class="qa-row"><select id="qa-scope" aria-label="资料范围"'+lock+'>'+Object.entries(scopes).map(([k,t])=>'<option value="'+k+'" '+(scope===k?'selected':'')+'>'+t+'</option>').join('')+'</select>'+
       (scope==='open'?'':action('search',icon('search',15)+(searched?'重新检索':'检索资料'),'qa-alt'))+'<i></i><select id="qa-model" aria-label="DeepSeek 模型"'+lock+'><option value="deepseek-flash">Flash</option><option value="deepseek-v4-pro" '+(model.endsWith('pro')?'selected':'')+'>V4 Pro</option></select></div>'+
       '<div class="qa-tip">仅在发送时调用 DeepSeek API，可能产生费用。发送问题、所选片段和显示的前文。未主动保存的对话仅保留在当前页面。</div>'+
       '<div class="qa-row">'+action('reset','新对话')+'<i></i>'+action('send',busy?'正在处理…':'发送给 DeepSeek '+icon('arrow',16),'qa-primary')+'</div>'+
       '<div role="status" aria-live="polite" id="qa-status">'+esc(notice||(!connection?'首次使用请在项目目录运行「python -I -X utf8 -B src/workbench_link.py --install」后刷新页面。':''))+'</div>'+
       answer()+(!result&&!searched&&scope==='feed'?'<div class="qa-suggest"><b>试着问问</b>'+examples.map((q,i)=>action('sample'+i,q)).join('')+'</div>':'')+
       '</section><aside><h3>'+(pinned?'所选资料':scopes[scope])+'</h3>'+preview()+'</aside></div></div>';
    }
    function clear(){
      query='';scope='feed';found=[];picked.clear();searched=false;notice='';result=null;previous='';pinned=false;
    }
    function say(msg){notice=msg;if(el('status'))el('status').textContent=msg}
    function jump(rows,q,s){
      state.v=10;
      if(!busy){
        clear();scope=s;found=rows;query=cut(q,1600);searched=true;pinned=true;
        picked=new Set(rows.slice(0,8).map((_,i)=>i));
      }
      paint();save();el('q')?.focus();
    }
    function progress(){
      return new Promise(resolve=>{
        const script=document.createElement('script');
        script.src='data/qa-progress.js?v='+Date.now();
        script.onerror=()=>{script.remove();resolve(null)};
        script.onload=()=>{const row=window.radarQA;delete window.radarQA;script.remove();resolve(row)};
        document.head.appendChild(script);
      });
    }
    const random=n=>Array.from(crypto.getRandomValues(new Uint8Array(n)),x=>x.toString(16).padStart(2,'0')).join('');
    async function launch(action){
      if(!connection){say('请先在项目目录运行「python -I -X utf8 -B src/workbench_link.py --install」后刷新页面。');return}
      const refs=found.filter((_,i)=>picked.has(i)),q=query.trim(),setup=action==='setup';
      if(!setup&&!q){say('请先输入你的问题。');el('q').focus();return}
      if(!setup&&scope!=='open'&&!refs.length){say('请先检索并勾选资料，或改选「通用问答」。');return}
      const job=random(16),cap=random(32),end=Date.now()+(setup?240000:60000);
      busy=true;notice='请允许浏览器打开本机程序。';view();
      try{
        location.assign(connection.scheme+'://'+action+'/'+connection.ticket+'/'+job+'/'+cap);
        while(Date.now()<end){
          await new Promise(r=>setTimeout(r,setup?750:350));
          const row=await progress();
          if(row?.job!==job)continue;
          if(row.stage==='settings'){say('请在本机弹出的窗口里设置密钥。');continue}
          if(row.stage!=='ready'){say(messages[row.stage]||messages.bridge);return}
          if(setup||!Number.isInteger(row.port)||row.port<1024||row.port>65535)throw Error();
          say('DeepSeek 正在回答…');
          const res=await fetch('http://127.0.0.1:'+row.port+'/ask',{method:'POST',headers:{'Content-Type':'application/json','X-Radar-Once':cap},credentials:'omit',referrerPolicy:'no-referrer',redirect:'error',signal:AbortSignal.timeout(125000),
            body:JSON.stringify({question:q,model,materials:refs.map(r=>r.body),previous})});
          const reply=await res.json();
          if(reply.error||!reply.answer){say(messages[reply.error]||messages.service);return}
          result={q,reply,refs,scope};previous='';say('已收到回答。');return;
        }
        say(messages.timeout);
      }catch{say(messages.bridge)}
      finally{busy=false;view();if(result&&notice==='已收到回答。')desk.querySelector('.qa-answer')?.scrollIntoView({block:'nearest'})}
    }
    function download(){
      const lines=[result.q,result.reply.model,'',result.reply.answer,'',...result.refs.flatMap((r,i)=>['['+(i+1)+'] '+r.body.title,r.body.source+' · '+r.body.date,r.url||'',...(r.links||[]).map(t=>t.url)])];
      const a=document.createElement('a'),url=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/plain;charset=utf-8'}));
      a.href=url;a.download='DeepSeek-问答.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }
    desk.addEventListener('input',e=>{if(e.target.id==='qa-q')query=e.target.value});
    desk.addEventListener('change',e=>{
      const t=e.target;
      if(t.id==='qa-model')model=t.value;
      if(t.id==='qa-scope'){scope=t.value;searched=false;notice='';found=[];picked.clear();pinned=false;view()}
      if(t.hasAttribute('data-qa-pick')){
        const k=Number(t.dataset.qaPick);
        if(t.checked&&picked.size>=8){t.checked=false;say('最多选择 8 条。');return}
        if(t.checked)picked.add(k);else picked.delete(k);
        el('count').textContent='已选 '+picked.size+' / 8';say('');
      }
    });
    desk.addEventListener('click',e=>{
      const b=e.target.closest('button');
      if(!b||b.disabled)return;
      const d=b.dataset;
      if(d.studyTopic){state.v=8;paint();save();investigations.fill(cut(d.studyTopic,180));return}
      if(d.qaIds){
        const rows=uniq(d.qaIds.split(',')).map(inbox.lookup).filter(Boolean);
        const manual=rows.some(x=>x.uid.startsWith('m_'));
        const refs=rows.map(x=>item(x));
        const thread=d.qaDiscussion&&rows[0]&&discussion(rows[0]);
        if(thread)for(const c of thread.comments)refs.push({url:c.url,body:{title:cut('Hacker News 社区观点 · '+thread.title,350),source:cut(c.author,110),date:'',text:cut(c.text,2600)}});
        jump(refs,d.qaTopic||'请对比这些资料。',manual?'saved':'feed');return;
      }
      if(d.qaReport!==undefined||d.qaCompare){
        const records=investigations.reports();
        const selected=(d.qaCompare||d.qaReport).split(',').map(i=>records[Number(i)]).filter(Boolean);
        const rows=selected.map(report);
        if(!d.qaCompare&&selected.length)rows.push(...evidenceRows(selected[0]));
        jump(rows,d.qaCompare?'请按日期对比两份研究。有哪些真正的新进展，哪些只是资料范围不同，哪些结论需要修正？':'请用通俗的话解释这份研究报告的核心结论、证据和局限。','report');return;
      }
      if(d.qaRef){const target=el('ref-'+d.qaRef);if(target){target.open=true;target.scrollIntoView({block:'nearest'})}return}
      const op=d.qaDo;
      if(!op||busy)return;
      if(op==='setup'||op==='send'){if(e.isTrusted)launch(op==='setup'?'setup':'ask');return}
      if(op==='search'){matchLocal();return}
      if(op.startsWith('sample')){query=examples[Number(op.slice(6))];matchLocal();return}
      if(op==='export'){download();return}
      if(op==='store'&&result){say(knowledge.record(result));return}
      if(op==='follow'){previous=cut('上轮问题 · '+result.q+'\n上轮回答 · '+result.reply.answer,3500);query='';notice='';found=result.refs;picked=new Set(found.map((_,i)=>i));scope=result.scope;searched=!!found.length;pinned=searched}
      if(op==='none')picked.clear();
      if(op==='forget')previous='';
      if(op==='reset')clear();
      view();if(['follow','reset'].includes(op))el('q')?.focus();
    });
    function open(rows,question){
      const refs=rows.slice(0,8).map(r=>({...r,body:{title:cut(r.body.title,350),date:cut(r.body.date,24),source:cut(r.body.source,110),text:cut(r.body.text,2600)}}));
      jump(refs,question,'knowledge');
    }
    async function configure(){if(busy)return '请先等待当前问答或设置结束。';await launch('setup');return notice}
    return {view,discussion,configure,open,prefer:k=>{if(!busy&&['deepseek-flash','deepseek-v4-pro'].includes(k))model=k}};
  })();
