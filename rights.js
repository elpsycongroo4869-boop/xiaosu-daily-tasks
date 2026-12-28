/* V0.5.4 · 任务归属决定工程；顺位仅供下一棒选择。 */
function wrNext(g){
 return g.order.find(w=>{
  const m=db.quota_guard?.members?.[w]
  return m?.gate?.auto_dispatch_allowed && m.boundary?.clear &&
   db.members.some(x=>x.name===w&&x.quota!=='冷却中')
 })||''
}
function wrSummary(n,compact=false){
 const g=db.rights?.[n]
 if(!g)return ''
 const base=g.base, next=wrNext(g)
 const row=(k,v)=>'<div><small>'+esc(k)+'</small><span>'+esc(v)+'</span></div>'
 let left=g.holders.map(h=>h.who+' · '+h.tid+' · '+h.scope).join(' / ')
 const pending=g.pending.map(x=>x.tid+' '+x.who).join('、')
 const waiting=g.plan&&g.done.length===Object.keys(g.plan.lanes).length
 const head=g.error?'暂停核对':g.candidate?'待验收':waiting?'等待合并':left?'正在修改':base?'等待接棒':'未登记基线'
 const warning=g.error||(g.candidate?'待验收 '+g.candidate.version+'，当前开发版保持不变':waiting?'请由 '+g.plan.coordinator+' 协调合并验收':!base?'请先登记当前版本和原件，委托只入队。':'')
 return '<section class="wr-box"><div class="flex wrap"><strong>'+icon('folder',16)+' '+esc(g.workspace)+' · '+head+'</strong>'+
 (compact?'':'<div class="tools">'+btn('wr-versions','版本库','folder','',n)+btn('wr-settings','修改权设置','settings','',n)+'</div>')+'</div><div class="wr-grid">'+
 row('当前持权',left||'无人持权')+row('负责人顺位',g.order.join(' → ')||'未指定')+
 row('下一顺位建议',next||'待核对额度与可用性')+row('稳定回退点',g.stable?.version||'未指定')+row('当前基线',base?base.version+' · '+base.path:'未登记')+
 g.holders.map(h=>row(h.tid+' 开始',h.time+' · '+h.directory)).join('')+
 (base?row('基线登记 / 交付',base.time+' · '+base.who):'')+
 (pending?row('待接棒',pending):'')+
 (g.plan?row('并行协调',g.plan.coordinator+' · '+g.plan.contract)+Object.entries(g.plan.lanes).map(([id,x])=>row(id+' · '+x.who,x.directory+' → '+x.scope)).join(''):'')+
 g.done.map(x=>row(x.tid+' 已交付',x.base.version+' · '+x.base.path+' · '+x.time)).join('')+
 '</div>'+(warning?'<p class="wr-warn">'+esc(warning)+'</p>':'')+
 (base?'<details><summary>交接说明与原件校验</summary><p>'+esc(base.note)+'</p><small>SHA256 '+esc(base.sha256)+'</small></details>':'')+'</section>'
}
function wrDispatch(n,t){
 const g=db.rights?.[n],box=$('wr-alert')
 if(!box)return
 if(!g){box.textContent='未选工程，仅作一般委托，不授予项目修改权。';return}
 const next=wrNext(g), w=$('owner')?.value
 const busy=g.holders.map(x=>x.who+' '+x.tid).join('、')
 const msg=g.error||t?.write_wait||(g.candidate?'等待验收候选 '+g.candidate.version:!g.base?'缺少基线，先入队':g.plan?'受并行分工限制，仅指定范围可接手':busy?'等待 '+busy+' 完整交付':'接手前须确认最新基线 '+g.base.version)
 box.textContent=msg+'。'+(next?'下一顺位建议 '+next+(next===w?'':'，仍以明确指派为准')+'。':'顺位不替代额度和能力核查。')
}
function wrSettings(n){
 const g=db.rights[n]
 const field=(label,id,value='',placeholder='')=>'<label>'+esc(label)+'<input id="'+id+'" value="'+esc(value)+'" placeholder="'+esc(placeholder)+'"></label>'
 const release=field('版本号','wr-release','','0.5.4')+field('白板内原件相对路径','wr-path','','00_AI会议室/03_资料库/候选.zip')
 const note='<label>交接说明<textarea id="wr-note" rows="2"></textarea></label>'
 const merge=g.plan&&g.done.length===Object.keys(g.plan.lanes).length
 const initial=!g.base
 const aliases=projects().filter(x=>x!==n&&db.rights[x]?.workspace===x)
 const parallel=g.base&&!g.plan&&!g.holders.length&&g.pending.length>=2
 openBox('工程修改权',wrSummary(n,true)+'<div class="wr-edit">'+
 field('负责人顺位 · 逗号分隔','wr-order',g.order.join('，'))+
 '<small>仅推荐下一棒，不抢在手任务。候选成员应具备对应项目能力。</small>'+
 (initial?release+note:'')+btn('wr-save',initial?'登记基线与顺位':'保存顺位','check','gold',n)+
 (initial&&aliases.length&&n===g.workspace?'<details><summary>与已有工程共用修改权</summary>'+select('主工程','wr-parent',aliases,aliases[0])+btn('wr-link','确认关联','folder','',n)+'</details>':'')+
 (parallel?'<details><summary>授权并行工作</summary>'+select('合并验收协调人','wr-coord',names(),db.secretary)+
 '<label>每行填写任务号 | 独立目录 | 文件范围（逗号分隔）<textarea id="wr-lanes" placeholder="T001 | branch-a | ui,style.css&#10;T002 | branch-b | server"></textarea></label>'+
 '<label>共享契约与唯一维护人<textarea id="wr-contract"></textarea></label><small>范围不得交叉。全部交付并合并验收后，工程才可继续接棒。</small>'+btn('wr-plan','授权指定范围并行','check','',n)+'</details>':'')+
 (merge?'<h3>合并验收</h3>'+release+note+btn('wr-merge','登记合并结果','check','gold',n):'')+'</div>')
 $('wr-order').dataset.stamp=g.stamp
}
async function wrAction(action,n,el){
 if(action.startsWith('wr-v'))return versionAction(action,n,el)
 if(action==='wr-settings')return wrSettings(n)
 const fields={project:n,stamp:$('wr-order').dataset.stamp,
  order:$('wr-order').value.split(/[、,，]/).map(x=>x.trim()).filter(Boolean),
  release:$('wr-release')?.value||'',artifact:$('wr-path')?.value||'',text:$('wr-note')?.value||''}
 if(action==='wr-link')return studio('工程归并',{...fields,target:$('wr-parent').value})
 if(action==='wr-plan')return studio('并行分工',{...fields,text:$('wr-contract').value,coordinator:$('wr-coord').value,lanes:$('wr-lanes').value})
 return studio(action==='wr-merge'?'合并验收':'工程规则',fields)
}
