'use strict';
let measured={}, fetchingMeter=false, selectable=[], picks=[], subset=[], batchOp='';
function remaining(w){
 const label=w.minutes===300?'5小时':w.minutes===10080?'周':w.minutes%60===0?w.minutes/60+'小时':w.minutes+'分';
 return label+' '+w.remaining+'%';
}
function quotaLabel(m){
 const meter=measured[m.name];if(meter?.windows?.length){
  const tip=(hostOf(m.name)==='Antigravity'?'Antigravity':'Codex')+' 剩余额度 · '+new Date(meter.readAt*1000).toLocaleTimeString('zh-CN')+' 读取\n'+meter.windows.map(w=>remaining(w)+(w.reset?' · '+new Date(w.reset*1000).toLocaleString('zh-CN')+' 重置':'')).join('\n');
  return '<span class="actual" title="'+esc(tip)+'"><small>剩余 · '+stamp(meter.readAt).slice(-5)+' 实读</small>'+meter.windows.map(w=>'<span>'+esc(remaining(w))+(w.reset?'<small> ↻ '+stamp(w.reset)+'</small>':'')+'</span>').join('')+'</span>'
 }
 if(['Codex','Antigravity'].includes(hostOf(m.name)))return '<span>额度未知</span><small>手动 · '+esc(m.quota)+'</small>';
 return '<span class="byhand"><span class="quota l'+levels.indexOf(m.quota)+'">'+esc(m.quota)+'</span><small>手动标记</small></span>'
}
async function readMeter(force=false){
 if(fetchingMeter)return;fetchingMeter=true;
 await Promise.all([['Codex','limits'],['Antigravity','agy']].map(([host,op])=>[memberByHost(host),op]).filter(([name])=>name).map(async ([name,op])=>{
   try{measured[name]=await api({op,force})}catch{measured[name]={}}
   document.querySelectorAll('[data-meter]').forEach(node=>{if(node.dataset.meter===name)node.innerHTML=battery(name)})
 }));
 fetchingMeter=false;
 if(typeof refreshQuotaEval==='function')await refreshQuotaEval(false);
}
function quotaInfo(){
 return Object.entries(measured).map(([name,m])=>!m.windows?'':'<div class="limitinfo">'+name+(hostOf(name)==='Antigravity'?' · Antigravity':' · Codex')+'　'+new Date(m.readAt*1000).toLocaleTimeString()+' 读取'+m.windows.map(w=>'<p>'+esc(remaining(w))+'　'+(w.reset?new Date(w.reset*1000).toLocaleString()+' 重置':'')+'</p>').join('')+'</div>').join('')
}
let sig={marks:[],grants:[]}
async function signals(){
 try{const next=await api({op:'signals'});if(JSON.stringify(next)!==JSON.stringify(sig)){sig=next;render()}}catch{return}
 const rows=sig.marks.slice(0,5).map(v=>'<p><time>'+new Date(v.at*1000).toLocaleTimeString()+'</time>'+esc(v.who+' · '+v.state+' '+v.id)+'</p>');
 $('signs').innerHTML=rows.length?'<h2>值班记录</h2>'+rows.join(''):''
}
function retryButton(t){
 if(sig.grants.some(g=>g.file===t.file))return btn('disarm','取消自动续跑','stop');
 return !t.duplicate&&!t.prerequisite_status?.blocked&&t.state==='待接手'&&t.mode==='持续推进'&&['Antigravity','Codex'].includes(hostOf(t.owner))?btn('arm','额度可用时续跑','play'):''
}
async function permit(op){
 if(op==='arm'&&!confirm('仅授权此成员在额度可用时，用本机 CLI 处理这张卡和最近三条交接的文字分析。每五分钟检查一次，仅执行一轮，结果等你拍板。确认开启？'))return;
 try{await api({op,who:target.owner,file:target.file,version:target.version});await signals();detail(target);notify(op==='arm'?'已登记单轮续跑':'已撤销待运行登记')}catch(e){notify(e.message)}
}
const presets={
 cancel:['任务停止，不需要了','重复任务','方案已变更','已在别处完成','暂时不做了'],
 finish:['已验收，符合预期','问题已解决','已收到成果','测试通过'],
 archive:['已验收，保留资料','仅作历史参考','已合并到新任务'],
 assign:['继续推进','复核架构','开始测试','修复问题','整理成果','等我拍板','先暂停'],
 give:['先出方案','先做调研','复核架构','开始测试','修复问题','完成后汇报']
};
function choices(kind){
 return '<div class="choices" role="group" aria-label="快捷说明">'+presets[kind].map((v,i)=>'<button data-act="preset" data-kind="'+kind+'" data-param="'+i+'" aria-pressed="false">'+esc(v)+'</button>').join('')+'</div>'
}
function presetRoute(label){
 const map={
  '复核架构':[memberByHost('Codex'),'请重新审视架构，列出关键问题和修改建议。'],
  '开始测试':[memberByHost('Gemini'),'请测试当前版本，记录复现步骤和结果。'],
  '修复问题':[memberByHost('Antigravity'),'请根据测试报告修复问题，并回报复测结果。'],
  '整理成果':['','请整理成果、变更摘要和原件链接。'],
  '继续推进':['','请按现有安排继续推进，遇到需要我决定的事再停。'],
  '等我拍板':['','请等我确认后再继续。'],
  '先暂停':['','先暂停，保留现有进度。']
 };
 return map[label];
}
const routes={
 '复核架构':['','请重新审视架构，列出关键问题和修改建议。'],
 '开始测试':['','请测试当前版本，记录复现步骤和结果。'],
 '修复问题':['','请根据测试报告修复问题，并回报复测结果。'],
 '整理成果':['','请整理成果、变更摘要和原件链接。'],
 '继续推进':['','请按现有安排继续推进，遇到需要我决定的事再停。'],
 '等我拍板':['','请等我确认后再继续。'],
 '先暂停':['','先暂停，保留现有进度。']
};
function preset(el){
 const kind=el.dataset.kind, label=presets[kind][+el.dataset.param],box=el.parentElement;
 const selected=el.getAttribute('aria-pressed')!=='true';
 const m=$('memo'),route=presetRoute(label);
 const old=box.dataset.sample||'';
 const current=m.value;
 let next=current===old?'':old&&current.endsWith('\n'+old)?current.slice(0,-old.length-1):current;
 if(kind==='assign'||kind==='give'){
  for(const id of ['owner','state','mode']){
   const input=$(id);if(!input)continue;
   if(input.dataset.previous!==undefined&&input.value===input.dataset.auto)input.value=input.dataset.previous;
   delete input.dataset.previous;delete input.dataset.auto
  }
  function set(id,value){
   const input=$(id);if(!input||![...input.options].some(o=>o.value===value))return;
   input.dataset.previous=input.value;input.value=value;input.dataset.auto=value
  }
  if(selected&&route){
   if(route[0]&&names().includes(route[0]))set('owner',route[0]);
   if(kind==='assign'){
    set('state',label==='先暂停'?'已暂停':label==='等我拍板'?'待拍板':'待接手');
    if(label==='继续推进')set('mode','持续推进')
   }
  }
 }
 box.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b===el&&selected)));
 const sample=selected?(route?.[1]||label):'';
 m.value=[next,sample].filter(Boolean).join('\n');box.dataset.sample=sample;
 if(typeof qgRefreshDispatchAlert==='function')qgRefreshDispatchAlert()
}
function pickTasks(){
 subset=selectable.filter(t=>!t.duplicate);
 if(!subset.length)return notify('当前筛选下没有可选任务');
 openBox('选择任务','<p class="hint">勾选一项或多项，再选择操作。下一步可以核对后确认。</p><div class="picklist">'+subset.map((t,i)=>'<label><input type="checkbox" value="'+i+'"><span><small>'+esc(t.id)+'　'+esc(t.state)+'</small>'+esc(t.title)+'</span></label>').join('')+'</div><div class="pickfoot"><span id="picked">已选 0 项</span>'+btn('pickall','全选')+'</div>'+footer(btn('batch','安排下一步','send','gold','assign')+btn('batch','完成','check','','finish')+btn('batch','废弃','stop','danger','cancel')));
 modal.querySelectorAll('[data-act=batch]').forEach(el=>el.disabled=true);
}
function picked(){
 const all=[...modal.querySelectorAll('.picklist input')];
 picks=all.filter(el=>el.checked).map(el=>subset[+el.value]);
 $('picked').textContent='已选 '+picks.length+' 项';
 modal.querySelector('[data-act=pickall]').textContent=picks.length===all.length?'取消全选':'全选';
 modal.querySelectorAll('[data-act=batch]').forEach(el=>el.disabled=!picks.length)
}
function reviewBatch(op){
 if(!picks.length)return;
 batchOp=op;
 picks=picks.map(t=>({...t,batchKey:idKey()}));
 const assign=op==='assign',stop=op==='cancel',text=assign?'安排下一步':stop?'废弃并通知':'确认完成';
 const fields=assign?'<div class="fields">'+select('交给','owner',names(),db.secretary)+select('状态','state',['待接手','待拍板','已暂停'],'待接手')+select('推进方式','mode',modes,modes[0])+'</div><div id="qgDispatchAlert"></div>':'';
 openBox(text+' · '+picks.length+' 项','<div class="excerpt">'+picks.map(t=>esc(t.id+'　'+t.title)).join('\n')+'</div>'+fields+'<textarea id="memo" rows="2" maxlength="4000" placeholder="补充说明（选填）"></textarea>'+choices(op)+'<p class="hint">'+(stop?'任务原件保留在归档中。成员读到通知后停止。':assign?'这份安排将用于全部选中任务。':'所选任务移到「已完成」。')+'</p>'+footer(btn('pickback','返回')+btn('batchyes',text,'',stop?'danger':'gold')));
 if(assign&&typeof qgRefreshDispatchAlert==='function')qgRefreshDispatchAlert()
}
async function commitBatch(){
 if(busy||!picks.length)return;
 const op=batchOp,memo=$('memo').value,failed=[];
 const ov=op==='assign'&&typeof qgOverrideFields==='function'?qgOverrideFields():{};
 const assign=op==='assign'?{state:$('state').value,mode:$('mode').value,owner:$('owner').value,...ov}:null;
 busy=true;document.body.setAttribute('aria-busy','true');
 modal.querySelectorAll('button,select,textarea').forEach(c=>c.disabled=true);
 let count=0;
 try{
  for(const t of picks){
   try{
    await api({op:op==='cancel'?'cancel':'update',text:memo,key:t.batchKey,version:t.version,file:t.file,...(assign||{state:'已完成',mode:t.mode,owner:t.owner})});
    count++
   }catch(e){
    failed.push(t.id+'　'+e.message);
    if(e.name==='TimeoutError'||e.name==='TypeError'){failed.push('回执不明，已停止后续提交，请刷新核对。');break}
   }
  }
  modal.close();resetFilters();page='任务';tab=op==='finish'?'已完成':'全部';await sync(true);
  if(failed.length)openBox('已处理 '+count+' / '+picks.length+' 项','<p class="pre">'+esc(failed.join('\n'))+'</p>'+footer(btn('close','知道了')));
  else notify('已处理 '+count+' 项任务')
 }finally{busy=false;document.body.removeAttribute('aria-busy')}
}
modal.addEventListener('cancel',e=>{if(busy)e.preventDefault()});
modal.addEventListener('change',e=>{if(e.target.matches('.picklist input'))picked()});


