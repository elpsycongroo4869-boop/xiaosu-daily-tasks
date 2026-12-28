'use strict';
const pdLabels={goal:'项目目标',constraints:'约束',requirements:'已确认需求',open:'待决定的问题'};
let pdScope=null;
let pdForm=null;
let pdReadData=null;
let pdLoadId=0;
const pdLastIndex=new Map();

function pdField(id,label,value='',limit=1800){
 return '<label>'+esc(label)+'<textarea id="'+id+'" rows="3" maxlength="'+limit+'">'+esc(value)+'</textarea></label>';
}
function pdLine(id,label,value='',limit=600){
 return '<label>'+esc(label)+'<input id="'+id+'" maxlength="'+limit+'" value="'+esc(value)+'"></label>';
}
function pdOrigin(source){
 if(!source)return '';
 return source.startsWith('https://')
   ? '<a class="link" target="_blank" rel="noopener noreferrer" href="'+esc(source)+'">打开原文链接</a>'
   : btn('pd-source','查看原件','note','',source);
}
function pdProjectTags(who){
 const names=new Map(), ranks={'参与':0,'已暂停':1,'待拍板':2,'待接手':3,'进行中':4};
 for(const t of db.tasks){
  if(t.duplicate||['已完成','想法'].includes(t.state)||!proj(t))continue;
  if(t.owner!==who&&!(t.people||[]).includes(who))continue;
  const state=t.owner===who&&(t.state!=='进行中'||t.claim_info?.verified)?t.state:'参与';
  if(!names.has(proj(t))||ranks[state]>ranks[names.get(proj(t))])names.set(proj(t),state);
 }
 return names.size?'<div class="tools pd-tags">'+[...names].map(([n,state])=>
  btn('pd-open',n+' · '+state,'folder','quiet',n)).join('')+'</div>':'';
}
function pdTaskButton(t){
 return db.project_ids?.[proj(t)]?btn('pd-task','项目文档','folder'):''; 
}
function pdMeta(context){
 const g=db.rights?.[context.project];
 const holders=(g?.holders||[]).map(h=>h.who+' · '+h.tid).join('、');
 return '<p><small>项目 ID '+esc(context.project_id)+
  (g?.base?.version?' · 现行版本 '+esc(g.base.version):'')+
  (holders?' · 当前持权 '+esc(holders):'')+'</small></p>';
}
async function pdOpen(name,tid='',opts={}){
 const pid=db.project_ids?.[name];
 if(!pid)return notify('请先将任务关联到已登记的项目');
 const request=++pdLoadId;
 try{
  const cacheKey=pid+'|'+tid;
  let data;
  let offline=false;
  try{
   data=await api({op:'project_doc',action:'index',project_id:pid,tid});
   pdLastIndex.set(cacheKey,data);
  }catch(error){
   data=pdLastIndex.get(cacheKey);
   if(!data)throw error;
   offline=true;
  }
  if(request!==pdLoadId)return;
  pdScope=data;
  const overview=data.overview;
  const documents=data.docs.map(d=>'<p class="panel">'+btn('pd-read',d.title,'note','',d.id)+
    ' <small>'+esc('第 '+d.revision+' 版 · '+time(d.time)+(d.sync?' · '+d.sync:''))+'</small> '+pdOrigin(d.source)+
    (d.purpose?'<br><small>'+esc(d.purpose)+'</small>':'')+'</p>');
  const pending=data.pending.map(d=>'<p class="panel">'+btn('pd-read',d.title,'note','',d.id)+
    ' <small>'+esc((d.kind==='proposal'?'待主人确认':'待整理想法')+' · '+d.by+' · '+time(d.time))+'</small></p>');
  const evidence=data.evidence.map(e=>'<p class="panel"><small>'+esc(e.tid+' · '+time(e.time))+'</small> '+
    esc(e.title)+' '+pdOrigin(e.source)+'</p>');
  const links=data.available.map(d=>btn('pd-link',d.title,'','quiet',d.id)).join('');
  const taskLinks=data.tasks.filter(t=>!tid||t.id===tid).map(t=>{
   const task=byId(t.id);
   return task?btn('task',t.id+' · '+t.title,'right','',idx(task)):'';
  }).join('');
  openBox((tid?tid+' · ':'')+name+' · 项目文档',pdMeta(data)+
    (data.issues.length?'<p class="hint">'+esc(data.issues.join(' · '))+'</p>':'')+
    (offline?'<p class="hint">暂无法同步 · 上次读取 '+esc(time(data.checked_at))+'</p>':
      footer(btn('pd-overview',overview?'更新概要':'建立概要','edit','gold')+
      btn('pd-new','添加文档','plus')+btn('pd-reference','关联原文','folder')+btn('pd-idea','记下想法','note')))+
    hdr('现行概要')+(overview?'<p class="panel">'+btn('pd-read','查看概要','note','',overview.id)+
      ' <small>'+esc('第 '+overview.revision+' 版 · '+time(overview.time))+'</small></p>':empty('还没有已确认的概要'))+
    hdr('文档索引')+(documents.join('')||empty('暂无已关联文档'))+
    (links&&!offline?hdr('关联项目已有文档')+'<div class="tools">'+links+'</div>':'')+
    (pending.length?hdr('待整理与待确认')+pending.join(''):'')+
    (taskLinks?hdr('关联任务')+'<div class="tools">'+taskLinks+'</div>':'')+
    (evidence.length?hdr('交付与接棒证据')+evidence.join(''):''),
    true,{kind:'pd-index',param:name,taskId:tid,key:'pd-index:'+pid+':'+tid,title:name+' · 项目文档',fromBack:Boolean(opts.fromBack)});
 }catch(e){notify(e.message)}
}
async function pdRead(id,opts={}){
 try{
  if(opts.projectId&&opts.projectId!==pdScope?.project_id){
   const context=await api({op:'project_doc',action:'index',project_id:opts.projectId,tid:opts.taskId||''});
   pdScope=context;
  }
  const result=await api({op:'project_doc',action:'read',project_id:pdScope.project_id,id});
  pdReadData=result;
  const d=result.record;
  const canEdit=d.id===result.current&&['overview','document','reference'].includes(d.kind);
  const decisions=d.confirmation?' · 主人已确认':d.kind==='proposal'?' · 待主人确认':' · 待整理';
  const history=result.history.length>1?'<details><summary>版本记录</summary>'+result.history.map(h=>
    '<p>'+btn('pd-read','第 '+h.revision+' 版','note','',h.id)+' '+esc(time(h.time)+' · '+h.by+' · '+(h.reason||'初次登记'))+'</p>').join('')+'</details>':'';
  const outline=d.doc==='overview'&&Object.values(result.fields).some(Boolean)?Object.entries(pdLabels).map(([key,title])=>
    '<h4>'+esc(title)+'</h4><div class="pre">'+fileText(result.fields[key]||'暂无')+'</div>').join(''):'<div class="pre">'+fileText(result.text)+'</div>';
  openBox(d.title,'<p><small>'+esc(d.by+' · '+time(d.time)+decisions+(d.proposed_by?' · 整理 '+d.proposed_by:''))+'</small></p>'+
    (d.reason?'<p>'+esc('更新说明 · '+d.reason)+'</p>':'')+
    outline+(d.source?'<p>'+esc(d.source)+' '+pdOrigin(d.source)+'</p>':'')+
    (d.idea?btn('pd-read','查看原始想法','note','',d.idea):'')+
    (d.proposal?btn('pd-read','查看原提案','note','',d.proposal):'')+history+
    footer(btn('back','返回')+(canEdit?btn('pd-edit','编辑现行版','edit','gold'):'')+
      (d.kind==='proposal'&&!result.approved?btn('pd-confirm','确认并更新文档','check','gold'):'')+
      (d.kind==='idea'?btn('pd-from-idea','整理为概要','edit'):'')+
      (result.prior?btn('pd-compare','查看修改对照','copy','',d.id):'')),
    true,{kind:'pd-read',param:id,taskId:pdScope.tid,key:'pd-read:'+id,projectId:pdScope.project_id,title:d.title,fromBack:Boolean(opts.fromBack)});
 }catch(e){notify(e.message)}
}
async function pdEdit(kind,{entry=null,idea=''}={}){
 try{
  let data=entry;
  if(kind==='overview'&&!data&&pdScope.overview){
   data=await api({op:'project_doc',action:'read',project_id:pdScope.project_id,id:pdScope.overview.id});
  }
  const d=data?.record;
  pdForm={kind,doc:d?.doc||'',base:d?.id||'',idea};
  const names={overview:'更新项目概要',document:'添加项目文档',reference:'关联原文',idea:'记下想法'};
  const content=kind==='overview'?Object.entries(pdLabels).map(([key,label])=>pdField('pd-'+key,label,data?.fields[key]||'')).join('')
    :pdLine('pd-title','名称',d?.title||'',90)+pdField('pd-content',kind==='reference'?'用途（选填）':'内容',data?.text||'',kind==='document'?9000:2600);
  openBox(names[kind],content+pdLine('pd-origin',kind==='reference'?'HTTPS 链接或共享库相对路径':'来源（选填）',d?.source||'')+
   (['document','reference'].includes(kind)?pdLine('pd-purpose','用途（选填）',d?.purpose||'',160):'')+
   (d?pdLine('pd-reason','为什么修改','',240):'')+
   footer(btn('back','返回')+btn('pd-save',kind==='overview'?'确认并更新概要':'保存','check','gold')),true);
 }catch(e){notify(e.message)}
}
async function pdWrite(action,fields){
 const {project,project_id,tid}=pdScope;
 const task=tid?byId(tid):null;
 await write({op:'project_doc',action,project_id,tid,task_file:task?.file||'',...fields},pendingKey||idKey());
 if(!modal.open)await pdOpen(project,tid,{fromBack:true});
}
async function pdHandle(act,p){
 if(act==='pd-open')return pdOpen(p);
 if(act==='pd-task')return pdOpen(proj(target),target.id);
 if(act==='pd-read')return pdRead(p);
 if(act==='pd-compare'){
  try{
   const data=await api({op:'project_doc',action:'compare',project_id:pdScope.project_id,id:p});
   return openBox(data.title+' · 修改对照','<div class="pre">'+esc(data.text)+'</div>'+footer(btn('back','返回')),true);
  }catch(e){notify(e.message);return}
 }
 if(act==='pd-source'){
  try{
   const data=await api({op:'project_doc',action:'source',project_id:pdScope.project_id,source:p});
   const original=data.preview?'<div class="pre">'+fileText(data.text)+'</div>'
      :'<p>可从原件所在位置查看。</p>'+btn('pd-source-folder','打开所在目录','folder','gold',data.source);
   return openBox('原件','<small>'+esc(data.source)+'</small>'+original+footer(btn('back','返回')),true);
  }catch(e){notify(e.message);return}
 }
 if(act==='pd-source-folder'){
  try{await api({op:'project_doc',action:'source_folder',project_id:pdScope.project_id,source:p})}
  catch(e){notify(e.message)}
  return;
 }
 if(act==='pd-overview')return pdEdit('overview');
 if(act==='pd-new')return pdEdit('document');
 if(act==='pd-reference')return pdEdit('reference');
 if(act==='pd-idea')return pdEdit('idea');
 if(act==='pd-edit')return pdEdit(pdReadData.record.kind,{entry:pdReadData});
 if(act==='pd-from-idea')return pdEdit('overview',{idea:pdReadData.record.id});
 if(act==='pd-confirm')return pdWrite('confirm',{proposal:pdReadData.record.id,base:pdReadData.record.base});
 if(act==='pd-link'){
  const row=pdScope.available.find(d=>d.id===p);
  if(!row)return;
  return pdWrite('link',{doc:row.doc,base:row.id});
 }
 if(act==='pd-save'){
  const {kind,doc,base,idea}=pdForm;
  const values=kind==='overview'?{fields:Object.fromEntries(Object.keys(pdLabels).map(k=>[k,$('pd-'+k).value]))}
   :{title:$('pd-title').value,text:$('pd-content').value};
  return pdWrite(kind,{doc,base,idea,reason:$('pd-reason')?.value||'',purpose:$('pd-purpose')?.value||'',source:$('pd-origin').value,...values});
 }
}

