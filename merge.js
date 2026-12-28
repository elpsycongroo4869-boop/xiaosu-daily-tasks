/* T022 (V0.5.8) · Unclaimed task batch merge planning, confirmation & real sub-item progress UI. */
let mergePlanCache=null;

function mergeData(){
 return db.merges||{version:'0.5.8',candidates:[],batches:[]};
}

function mergePanel(){
 const m=mergeData();
 const cands=m.candidates||[];
 const activeBatches=(m.batches||[]).filter(b=>b.status==='active');
 if(!cands.length&&!activeBatches.length)return '';
 const candHtml=cands.map((c,i)=>`<div class="mg-row">
  <div><strong>${esc(c.project)} · ${esc(c.owner)}</strong> <span class="mg-pill">${esc(c.mode)}</span>
   <small>可归并 ${c.count} 项未认领任务：${esc(c.tids.join('、'))}</small></div>
  <button class="gold" data-act="mg-plan" data-param="${i}">预览归并计划</button>
 </div>`).join('');
 const batHtml=activeBatches.map(b=>{
  const subs=b.sources.map(s=>`<div class="mg-sub">
   <span><strong>${esc(s.tid)}</strong> · ${esc(s.title)}${s.detached?' <em>（已拆出恢复原卡）</em>':''}</span>
   ${s.detached?'':`<span class="tools"><button class="quiet" data-act="mg-sub" data-batch="${esc(b.batch_id)}" data-tid="${esc(s.tid)}" data-next="${s.acceptance==='已验收'?'待验收':'已验收'}">${esc(s.acceptance==='已验收'?'✓ 已验收':'标为已验收')}</button>${b.can_detach&&s.acceptance!=='已验收'?`<button class="quiet" data-act="mg-detach" data-batch="${esc(b.batch_id)}" data-tid="${esc(s.tid)}">拆出</button>`:''}</span>`}
  </div>`).join('');
  return `<details class="mg-batch"><summary><strong>${esc(b.merged_tid)}</strong> · ${esc(b.title)} <span class="mg-pill mg-prog">${esc(b.progress_label)}</span> <small>总单状态：${esc(b.merged_state)}</small></summary>
   <div class="mg-subs">${subs}</div>
   ${b.can_undo?`<div class="tools" style="margin-top:8px"><button class="quiet" data-act="mg-undo" data-batch="${esc(b.batch_id)}">撤销归并并恢复原卡</button></div>`:''}
  </details>`;
 }).join('');
 return `<section class="mg-bar" aria-label="未认领任务归并">
  <div class="mg-head"><strong>同项目同成员 · 未认领任务归并</strong><small>仅归并尚未真实接手的同授权任务；先写入汇总单并逐字回读，再无损归档原卡。</small></div>
  ${candHtml}${batHtml}
 </section>`;
}

async function handleMergeAction(act,p,el){
 const m=mergeData();
 if(act==='mg-plan'){
  const c=(m.candidates||[])[Number(p)];
  if(!c)return true;
  try{
   const pl=await api({op:'merge',action:'plan',tids:c.tids});
   mergePlanCache=pl;
   const itemsHtml=pl.sources.map((s,i)=>`<label class="mg-pick"><input type="checkbox" checked value="${esc(s.id)}"> <strong>${esc(s.id)}</strong> · ${esc(s.title)} <small>（${esc(s.priority)} · 版本 ${esc(s.version)}）</small></label>`).join('');
   openBox('确认未认领任务归并计划',
    `<p><strong>${esc(pl.project)}</strong> · 交给 <strong>${esc(pl.owner)}</strong> · 授权方式 <strong>${esc(pl.mode)}</strong></p>
     <input id="mgTitle" maxlength="65" value="${esc(pl.title)}" placeholder="汇总单标题">
     <div class="mg-picks">${itemsHtml}</div>
     <details class="mg-preview" open><summary>预览合并后完整原目标与独立验收条件</summary><pre class="org-pre">${esc(pl.combined_text)}</pre></details>
     <p class="hint">先原子写入新汇总单并逐字回读校验，确认无遗漏后才将原卡安全移入 99_已归档（不删原件）；不同授权或已接手任务自动拒绝。</p>
     ${footer(btn('close','取消')+btn('mg-commit','确认无损归并','check','gold'))}`);
  }catch(err){notify(err.message)}
  return true;
 }
 if(act==='mg-commit'){
  if(!mergePlanCache)return true;
  const checked=[...modal.querySelectorAll('.mg-picks input:checked')].map(x=>x.value);
  if(checked.length<2)return notify('请至少保留 2 项任务进行归并');
  const title=$('mgTitle')?$('mgTitle').value.trim():mergePlanCache.title;
  const versions={};
  for(const tid of checked)versions[tid]=mergePlanCache.versions[tid];
  await write({op:'merge',action:'commit',tids:checked,versions,title,confirm:true},pendingKey);
  mergePlanCache=null;
  return true;
 }
 if(act==='mg-sub'){
  await write({op:'merge',action:'subitem',batch_id:el.dataset.batch,tid:el.dataset.tid,status:el.dataset.next},pendingKey);
  return true;
 }
 if(act==='mg-detach'){
  if(!confirm(`从批次拆出 ${el.dataset.tid} 并无损恢复原卡？`))return true;
  await write({op:'merge',action:'detach',batch_id:el.dataset.batch,tid:el.dataset.tid},pendingKey);
  return true;
 }
 if(act==='mg-undo'){
  if(!confirm('撤销本次未接手归并，并将全部原卡无损恢复至白板？'))return true;
  await write({op:'merge',action:'undo',batch_id:el.dataset.batch},pendingKey);
  return true;
 }
 return false;
}
