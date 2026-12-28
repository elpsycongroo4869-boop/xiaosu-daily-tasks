/* T043 (V0.5.7) · Pending-decision secretary organization request, status tracking & grouped view. */
let orgGroupedMode=true;

function orgData(){
 return db.organize||{groups:['必须主人选择','技术验收可处理','待补证','已被后续独立候选替代'],secretary:db.secretary||'Dots',pending_count:0,pending_tids:[],pending_pairs:[],active:null,active_queue:[],latest_done:null,uncovered_tids:[],stale_tids:[],history:[],total_history:0};
}

function orgStatusBadge(state,label){
 const cls=state==='已整理'?'org-done':state==='整理中'?'org-busy':state==='待处理'?'org-wait':'org-idle';
 return `<span class="org-pill ${cls}">${esc(label||'未发起')}</span>`;
}

function orgPanel(){
 const o=orgData();
 const sec=o.secretary||db.secretary||'Dots';
 const active=o.active, done=o.latest_done;
 const statusState=active?active.state:(done?done.state:'');
 const statusLabel=active?active.state_label:(done?done.state_label:'尚未发起秘书整理');
 const hasDone=!!(done&&done.items&&done.items.length);
 const activePairs=(o.active_queue||[]).map(x=>JSON.stringify(x.scope_pairs||[]));
 const curPairs=JSON.stringify(o.pending_pairs||[]);
 const hasSameActive=activePairs.includes(curPairs);
 const canRequest=o.pending_count>0&&!hasSameActive;
 let meta='';
 if(active){
  meta=`请求编号 ${active.req_id} · ${time(active.time)} · 覆盖 ${active.scope_tids.length} 项（仅发给${sec}，不自动拍板）`;
  if((o.active_queue||[]).length>1)meta+=` · 当前未决队列共 ${o.active_queue.length} 批`;
 }else if(done){
  meta=`最近整理 ${done.req_id} · ${time(done.finished_at||done.time)} · 由${done.finished_by||sec}整理 ${done.items.length} 项`;
  if(o.stale_tids&&o.stale_tids.length){
   meta+=` · 有 ${o.stale_tids.length} 项原任务已更新、整理已过期（${o.stale_tids.join('、')}）`;
  }
  if(o.uncovered_tids&&o.uncovered_tids.length){
   meta+=` · 另有 ${o.uncovered_tids.length} 项新增待拍板未归组（${o.uncovered_tids.join('、')}）`;
  }
 }else{
  meta=`点击右侧按钮生成可追溯的待整理请求，仅给${sec}读取原始报告后按 4 类归组，不自动调用模型或拍板。`;
 }
 const toggleBtn=hasDone?`<button class="${orgGroupedMode?'active':''}" data-act="org-mode" data-param="grouped">按秘书归组查看</button><button class="${!orgGroupedMode?'active':''}" data-act="org-mode" data-param="raw">按原列表查看</button>`:'';
 const reqBtn=canRequest?`<button class="gold" data-act="org-open">请秘书整理待拍板</button>`:`<button disabled title="当前同版本待拍板已在整理队列中">${active?esc(active.state_label):'请秘书整理待拍板'}</button>`;
 const histCount=o.total_history||(o.history?o.history.length:0);
 const histBtn=histCount?`<button class="quiet" data-act="org-history">整理记录 ${histCount}</button>`:'';
 return `<section class="org-bar" aria-label="秘书整理">
  <div class="org-bar-head">
   <div class="org-bar-title"><strong>待拍板整理</strong>${orgStatusBadge(statusState,statusLabel)}</div>
   <div class="tools">${toggleBtn}${histBtn}${reqBtn}</div>
  </div>
  <p class="org-bar-meta">${esc(meta)}</p>
 </section>`;
}

function orgGroupedView(waitTasks){
 const o=orgData();
 const done=o.latest_done;
 if(!done||!done.items||!done.items.length)return '';
 const byTid=new Map(waitTasks.map(t=>[t.id,t]));
 const allByTid=new Map((db.tasks||[]).map(t=>[t.id,t]));
 const staleSet=new Set(o.stale_tids||[]);
 const groups=o.groups||['必须主人选择','技术验收可处理','待补证','已被后续独立候选替代'];
 const groupedHtml=groups.map(g=>{
  const list=done.items.filter(x=>x.group===g);
  if(!list.length)return '';
  const cards=list.map(item=>{
   const t=byTid.get(item.tid)||allByTid.get(item.tid);
   const taskIdx=t?idx(t):-1;
   const latestNote=t?recent(t):null;
   const origBody=t?((latestNote&&latestNote.text)||t.goal||result(t)||'无正文'):'原任务已归档或不在当前列表';
   const staleBadge=staleSet.has(item.tid)?`<span class="org-pill org-wait">整理已过期 · 原任务已更新</span>`:'';
   const stateNote=t&&t.state!=='待拍板'?`<span class="org-pill org-idle">当前状态：${esc(t.state)}</span>`:'';
   const verText=item.scope_version?`快照 ${item.scope_version}`:(item.version?item.version:'');
   return `<article class="org-card">
    <div class="flex wrap"><strong>${esc(item.tid)}${t?' · '+esc(t.title):''}</strong><div>${verText?`<small>${esc(verText)}</small> `:''}${staleBadge}${stateNote}</div></div>
    <dl class="org-dl">
     <div><dt>短结论</dt><dd>${esc(item.summary)}</dd></div>
     <div><dt>具体影响</dt><dd>${esc(item.impact)}</dd></div>
     <div><dt>明确选择</dt><dd>${esc(item.choice)}</dd></div>
     <div><dt>秘书推荐</dt><dd>${esc(item.recommend)}</dd></div>
     <div><dt>原验收条件</dt><dd>${esc(item.acceptance)}</dd></div>
    </dl>
    <details class="org-orig"><summary>展开原始报告与任务原文${item.source_ref?'（'+esc(item.source_ref)+'）':''}</summary>
     <pre class="org-pre">${esc(origBody)}</pre>
    </details>
    ${taskIdx>=0?`<div class="tools" style="margin-top:10px">${btn('task','查看详情','note','',taskIdx)}${btn('decision-open','记录拍板','check','',taskIdx)}${!t.duplicate?btn('next','去安排下一步','send','gold',taskIdx):''}</div>`:''}
   </article>`;
  }).join('');
  return `<section class="org-group"><div class="flex head"><h4>${esc(g)}<span class="count">${list.length}</span></h4></div>${cards}</section>`;
 }).join('');
 const covered=new Set(done.items.map(x=>x.tid));
 const extra=waitTasks.filter(t=>!covered.has(t.id));
 const extraHtml=extra.length?`<section class="org-group"><div class="flex head"><h4>新增未归组待拍板<span class="count">${extra.length}</span></h4></div><div class="panel">${extra.map(t=>row(t,false)).join('')}</div></section>`:'';
 return `<div class="org-board">${done.overview?`<p class="org-overview">${esc(done.overview)}</p>`:''}${groupedHtml}${extraHtml}</div>`;
}

async function handleOrgAction(act,p,el){
 const o=orgData();
 const sec=o.secretary||db.secretary||'Dots';
 if(act==='org-bulletin-request'){
  await write({op:'organize',action:'request',scope_type:'bulletins'},idKey());
  return true;
 }
 if(act==='org-mode'){
  orgGroupedMode=(p==='grouped');
  render();
  return true;
 }
 if(act==='org-open'){
  const tids=o.pending_tids||[];
  openBox('请秘书整理待拍板',
   `<p>将生成一条可追溯的整理请求，<strong>仅发给${esc(sec)}</strong>。${esc(sec)}下次醒来后读取原始报告、版本与证据，按「必须主人选择 / 技术验收可处理 / 待补证 / 已被后续独立候选替代」归组并改写为通俗短结论。</p>
    <div class="excerpt"><small>本次覆盖 ${tids.length} 项待拍板</small><p>${esc(tids.join('、')||'暂无')}</p></div>
    <textarea id="orgNote" rows="3" maxlength="400" placeholder="可选：给${esc(sec)}的补充说明（例如优先看哪几项）"></textarea>
    <p class="hint">不会自动调用模型、不会自动拍板、不会关闭任务或切换正式版，原始报告完整保留。</p>
    ${footer(btn('close','取消')+btn('org-submit','发送给'+sec+'整理','send','gold'))}`);
  return true;
 }
 if(act==='org-submit'){
  const text=$('orgNote')?$('orgNote').value:'';
  await write({op:'organize',action:'request',text},pendingKey);
  return true;
 }
 if(act==='org-history'){
  const isBulletin=p==='bulletins';
  const history=isBulletin?o.bulletins?.history:o.history;
  const list=(history||[]).map(h=>`<section class="wr-box"><div class="flex wrap"><strong>${esc(h.req_id)}</strong>${orgStatusBadge(h.state,h.state_label)}</div>
   <small>${esc(time(h.time))} · 覆盖 ${h.scope.length} 项${isBulletin?'简报':'（'+esc(h.scope_tids.join('、'))+'）'}</small>
   ${h.note?`<p>${esc(h.note)}</p>`:''}
   ${h.finished_at?`<small>完成：${esc(time(h.finished_at))} · ${esc(h.finished_by||sec)}</small>`:''}</section>`).join('');
  openBox((isBulletin?'简报整理记录':'待拍板整理记录')+'（最近 12 条）',list||empty('尚无秘书整理记录'));
  return true;
 }
 if(act==='decision-open'){
  target=db.tasks[Number(p)];
  if(!target)return true;
  openBox('记录拍板结论','<div class="excerpt">'+esc(target.title)+'</div><textarea id="conclusion" rows="4" maxlength="180" placeholder="写下最终决定，最多 180 字"></textarea><p class="hint">只记录决定。如需执行，请另行安排下一步。</p>'+footer(btn('close','取消')+btn('record','确认拍板','check','gold')));
  return true;
 }
 return false;
}
