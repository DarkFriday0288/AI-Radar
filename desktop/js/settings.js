  // A separate, single-use channel for local settings. No API tokens or form data in the URI.
  const localAction=(()=>{
    let link=null,active=false;
    desk.addEventListener('radar-ready',e=>{link=e.detail},{once:true});
    const hex=n=>Array.from(crypto.getRandomValues(new Uint8Array(n)),v=>v.toString(16).padStart(2,'0')).join('');
    const poll=()=>new Promise(resolve=>{
      const s=document.createElement('script');s.src='data/settings-progress.js?v='+Date.now();
      s.onload=s.onerror=()=>{const m=window.radarSettings;delete window.radarSettings;s.remove();resolve(m)};
      document.head.appendChild(s);
    });
    return async(action,data)=>{
      if(!['sources','models'].includes(action))throw Error('无效设置');
      if(!link)throw Error('请先在项目目录运行「python -I -X utf8 -B src/workbench_link.py --install」后刷新页面。');
      if(active)throw Error('正在处理另一项设置，请稍后再试。');
      const job=hex(16),secret=hex(32),until=Date.now()+55000;
      active=true;
      try{
        location.assign(link.scheme+'://'+action+'/'+link.ticket+'/'+job+'/'+secret);
        while(Date.now()<until){
          await new Promise(r=>setTimeout(r,350));
          const record=await poll();
          if(record?.job!==job)continue;
          if(record.stage!=='ready'||!Number.isInteger(record.port)||record.port<1024||record.port>65535)throw Error('本机设置未启动，请重新连接工作台。');
          let info;
          try{
            const resp=await fetch('http://127.0.0.1:'+record.port+'/'+action,{method:'POST',
              headers:{'Content-Type':'application/json','X-Radar-Once':secret},credentials:'omit',
              referrerPolicy:'no-referrer',redirect:'error',signal:AbortSignal.timeout(100000),body:JSON.stringify(data)});
            info=await resp.json();
          }catch{throw Error('没有收到响应。请允许浏览器访问本地网络，重新读取设置确认结果。')}
          if(info.problem)throw Error(info.problem);
          if(!info.result)throw Error('未能完成设置，请检查本机文件和输入内容。');
          return info.result;
        }
        throw Error('未收到本机程序响应。请允许运行本机应用，或重新连接工作台。');
      }finally{active=false}
    };
  })();

  const modelCenter=(()=>{
    let info=null,status='',busy=false;
    const defaults={qa:'deepseek-flash',scoring:'minilm',summary:'auto',research:'auto'};
    let form={...defaults,...feed.modelPlan};
    try{const cached=JSON.parse(localStorage.getItem('radar.models.v1'));if(cached?.asOf===feed.asOf)form={...form,...cached.profile}}catch{}
    const act=(name,label,cls='')=>'<button class="'+cls+'" type="button" data-model="'+name+'" '+(busy?'disabled':'')+'>'+label+'</button>';
    function select(k,title,desc,items){
      if(!items.some(x=>x[0]===form[k]))items.push([form[k],'已选本机模型 · 请重新检测']);
      return '<label class="mc-choice"><span><b>'+title+'</b><small>'+desc+'</small></span><select data-mchoice="'+k+'" aria-label="'+title+'" '+(busy?'disabled':'')+'>'+items.map(([v,label])=>'<option value="'+esc(v)+'" '+(form[k]===v?'selected':'')+'>'+esc(label)+'</option>').join('')+'</select></label>';
    }
    function view(){
      if(state.v!==14)return;
      const local=()=>[['auto','自动 · '+(info?.auto||'Qwen3.5 2B / 环境变量')],['off','关闭生成'],...(info?.choices||[]).map(c=>[c.id,c.name])];
      const stateText=info?[['API Key',info.hasKey?'已配置':'未配置'],['评分文件',info.minilm?'已检测到':'未检测到'],['推理程序',info.engine?'已检测到':'未检测到'],['本地模型',info.choices.length+' 个']].map(([k,v])=>'<div><small>'+k+'</small><b>'+esc(v)+'</b></div>').join(''):'';
      byId('browse').innerHTML='<div class="mc-wrap"><div class="mc-bar"><h2>模型配置</h2>'+act('inspect','检测本机配置')+act('key','设置 DeepSeek 密钥')+'</div>'+
        '<p>仅手动发送问答时可能产生 API 费用。检测仅读取设置与文件状态，不联系模型服务。</p>'+
        (info?'<div class="mc-metrics">'+stateText+'</div>':'')+
        '<div class="mc-choices">'+
        select('qa','AI 问答','问答页仍可临时切换。密钥保存在当前 Windows 账户。',[['deepseek-flash','DeepSeek Flash'],['deepseek-v4-pro','DeepSeek V4 Pro']])+
        select('scoring','阅读评分','手动更新时生效。MiniLM 无法使用时自动采用规则。',[['minilm','本地 MiniLM + 规则'],['rules','仅使用规则']])+
        select('summary','资讯摘要','手动采集时生成新摘要。关闭后保留默认模型已缓存的内容。',local())+
        select('research','深度研究','本地生成或按关键词摘录原文。需要云端解读时请在报告中主动提问。',local())+
        '</div><div class="mc-bar">'+act('save','保存配置','mc-primary')+act('reset','填入默认值')+button('','view',10,'前往 AI 问答')+'</div><div class="mc-msg" role="status">'+esc(status)+'</div>'+
        '<details><summary>本地模型与评分说明</summary><p>将可信、适配对话的 GGUF 放到项目的 .engine/gguf/ 目录，或在 Ollama 中安装可用模型，再点击「检测本机配置」。默认优先读取 RADAR_GGUF，其次寻找 qwen3.5:2b。需要本机 llama-server 和足够的内存。检测结果只确认文件存在，不代表模型已通过推理测试。更换模型后请重新选择并保存。</p>'+
        '<p>分类评分保持五项总分 100。各频道使用独立线索和时效半衰期，详见项目内 config/digest_profiles.json。最近快照使用 '+esc(feed.scoring.method)+' 评分，已生成摘要 '+num(feed.aiSummary.covered)+' 条。</p></details></div>';
    }
    desk.addEventListener('change',e=>{
      const key=e.target.dataset.mchoice;
      if(Object.hasOwn(defaults,key)){form[key]=e.target.value;status='偏好尚未保存。';desk.querySelector('.mc-msg').textContent=status}
    });
    desk.addEventListener('click',async e=>{
      const action=e.target.closest('[data-model]')?.dataset.model;
      if(!action||busy||!e.isTrusted)return;
      if(action==='reset'){form={...defaults};status='默认值已填入，保存后生效。';view();return}
      busy=true;status='请允许浏览器打开本机程序。';view();
      try{
        if(action==='key'){status=await qa.configure();info=null}
        else{
          info=await localAction('models',action==='save'?{op:'save',profile:form}:{op:'inspect'});
          form={...info.profile};
          qa.prefer(form.qa);
          try{localStorage.setItem('radar.models.v1',JSON.stringify({asOf:feed.asOf,profile:form}))}catch{}
          status=action==='save'?'配置已保存。新问答和研究将使用这些偏好，资讯评分与摘要从下次手动更新生效。':'已读取本机设置。';
          if((!info.engine||!info.auto)&&[form.summary,form.research].includes('auto'))status+=' 默认本地推理环境尚未就绪，将保留来源简介并使用原文摘录。';
        }
      }catch(error){status=error.message}
      finally{busy=false;view()}
    });
    return {view,preferred:()=>form.qa};
  })();
