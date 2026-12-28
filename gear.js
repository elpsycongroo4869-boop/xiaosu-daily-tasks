/* Transparent model/gear scheduling UI for team cards and task details. */
function grData(){
 return db.gear||{version:'0.5.21-open-source-preview',phases:['初期架构','核心开发','成熟维护'],members:{},tasks:{}};
}

function grMemberBadge(name){
 const m=grData().members?.[name];
 if(!m)return '';
 const mode=m.lock_model?`锁档：${m.lock_model}${m.lock_effort?' · '+m.lock_effort:''}`:(m.auto_enabled?'自动挡：已开':'自动挡：已关');
 const cls=m.lock_model?'gr-lock':(m.auto_enabled?'gr-on':'gr-off');
 const rt=m.runtime_model?`${m.runtime_model}${m.runtime_effort?' · '+m.runtime_effort:''}`:'未知（未核实）';
 return `<div class="gr-meta"><span class="gr-pill ${cls}">${esc(mode)}</span><small>阶段：${esc(m.phase)} · 成员上次实查：${esc(rt)}</small></div>`;
}

function grStatusLabel(g){
 if(g.status==='blocked_quota')return '额度阻塞（不降档）';
 if(g.status==='unknown_quota')return '额度未知（禁止自动派）';
 if(g.status==='awaiting_experiment_lock')return '实验/九阴待显式锁档';
 if(g.status==='unsupported_host')return '宿主不支持自动切换';
 if(g.status==='unverified_sku')return '建议未核SKU（阻塞）';
 if(g.selected.locked)return g.selected.lock_source;
 return '规则就绪';
}

function grTaskBox(t){
 const g=grData().tasks?.[t.id];
 if(!g)return '';
 const stCls=g.blocked?'gr-blk':(g.selected.locked?'gr-lock':'gr-on');
 const stText=grStatusLabel(g);
 const mLast=g.member_last_runtime&&g.member_last_runtime.label!=='未知（未核实）'?`（成员上次实查仅供参考：${g.member_last_runtime.label}）`:'';
 return `<section class="gr-box">
  <div class="flex wrap"><strong>模型与档位调度</strong><span class="gr-pill ${stCls}">${esc(stText)}</span></div>
  <dl class="gr-dl">
   <div><dt>规则建议</dt><dd>${esc(g.recommended.label)}<small>${esc(g.recommended.reason)}</small></dd></div>
   <div><dt>当前实选</dt><dd>${esc(g.selected.label)}<small>${esc(g.selected.reason)}</small></dd></div>
   <div><dt>本单可核真实运行</dt><dd>${esc(g.actual_runtime.label)}${g.actual_runtime.verified?`<small>${esc(g.actual_runtime.source)} · ${esc(g.actual_runtime.verified_at)}</small>`:`<small>本单当前回合无真实回执，不回填成员旧档${esc(mLast)}</small>`}</dd></div>
  </dl>
  ${g.blocked_reason?`<p class="gr-warn">${esc(g.blocked_reason)}</p>`:''}
  <div class="tools" style="margin-top:8px"><button class="quiet" data-act="gr-task" data-param="${esc(t.id)}">${g.selected.locked&&g.selected.lock_source==='任务手动锁定'?'修改/解除本单锁档':'手动锁定本单档位'}</button></div>
 </section>`;
}

async function handleGearAction(act,p,el){
 const data=grData();
 if(act==='gr-member'){
  const m=data.members?.[p];
  if(!m)return true;
  const phases=(data.phases||['初期架构','核心开发','成熟维护']).map(x=>`<option value="${esc(x)}"${m.phase===x?' selected':''}>${esc(x)}</option>`).join('');
  openBox('档位与自动挡 · '+p,
   `<p><small>宿主：${esc(m.host)} · ${esc(m.verified_flags)}</small></p>
    <p><small>${esc(m.sku_note)}</small></p>
    <label class="mg-pick"><input type="checkbox" id="grAuto"${m.auto_enabled?' checked':''}> 开启自动挡（关闭即绝不自动改档；手动锁档优先）</label>
    <div class="fields" style="margin-top:10px">
     <label>项目开发阶段<select id="grPhase">${phases}</select></label>
     <label>手动锁定模型（留空=不锁）<input id="grLockModel" maxlength="40" value="${esc(m.lock_model||'')}" placeholder="例如 Gemini Neon / Astra"></label>
     <label>手动锁定推理档<input id="grLockEffort" maxlength="24" value="${esc(m.lock_effort||'')}" placeholder="例如 High / Medium / XHigh"></label>
    </div>
    <textarea id="grNote" rows="2" maxlength="240" placeholder="可选：锁档或切换说明"></textarea>
    <p class="hint">仅保存白板调度策略，不会立即切换真实模型或消耗额度；未核实 SKU 仍会明确阻塞。</p>
    ${footer(btn('close','取消')+btn('gr-save-member','保存档位设置','check','gold',p))}`);
  return true;
 }
 if(act==='gr-save-member'){
  await write({
   op:'gear',action:'member',who:p,
   auto_enabled:!!$('grAuto')?.checked,
   phase:$('grPhase')?.value||'核心开发',
   lock_model:$('grLockModel')?.value.trim()||'',
   lock_effort:$('grLockEffort')?.value.trim()||'',
   text:$('grNote')?.value||'',
  },pendingKey);
  return true;
 }
 if(act==='gr-task'){
  const g=data.tasks?.[p];
  const cur=g?.selected?.lock_source==='任务手动锁定'?g.selected:null;
  openBox('锁定任务档位 · '+p,
   `<p>手动锁定本任务档位后，优先级高于成员自动挡，绝不静默降档；若锁定未核实 SKU 也会显式标阻。</p>
    <div class="fields">
     <label>目标模型<input id="grTModel" maxlength="40" value="${esc(cur?.model||g?.recommended?.model||'')}" placeholder="例如 Gemini Neon"></label>
     <label>目标推理档<input id="grTEffort" maxlength="24" value="${esc(cur?.effort||g?.recommended?.effort||'')}" placeholder="例如 High"></label>
    </div>
    <textarea id="grTReason" rows="2" maxlength="240" placeholder="锁定原因（例如关键验收/实验对照）"></textarea>
    ${footer(btn('close','取消')+(cur?btn('gr-unlock-task','解除锁定','','',p):'')+btn('gr-lock-task','确认锁定','check','gold',p))}`);
  return true;
 }
 if(act==='gr-lock-task'){
  await write({op:'gear',action:'task_lock',tid:p,locked:true,model:$('grTModel')?.value.trim()||'',effort:$('grTEffort')?.value.trim()||'',text:$('grTReason')?.value||''},pendingKey);
  return true;
 }
 if(act==='gr-unlock-task'){
  await write({op:'gear',action:'task_lock',tid:p,locked:false,text:'主人解除任务手动锁档'},pendingKey);
  return true;
 }
 return false;
}
