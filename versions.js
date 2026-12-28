/* V0.5.14 · archived metadata is fetched only after an explicit click. */
function versionBox(name,g,history=null){
 const busy=!!(g.error||g.plan||g.holders.length)
 const card=(label,x,actions='')=>'<section class="wr-box"><div class="flex wrap"><strong>'+esc(label)+'</strong><b>'+esc(x?.version||'未指定')+'</b></div>'+
  (x?'<p>'+esc(x.path)+'</p><small>'+esc(x.who+' · '+x.time)+'</small><details><summary>交接与 SHA256</summary><p>'+esc(x.note)+'</p><small>'+esc(x.sha256)+'</small></details>':'')+
  (actions&&!busy?'<div class="tools" style="margin-top:12px">'+actions+'</div>':'')+'</section>'
 const pick=(op,x,cl='')=>'<button class="'+cl+'" data-act="wr-vchoose" data-param="'+esc(name)+'" data-decision="'+op+'" data-ver="'+esc(x.version)+'" data-sha="'+esc(x.sha256)+'">'+op+'</button>'
 const base=g.base,stable=g.stable,pending=g.candidate
 const distinct=base&&base.version!==stable?.version
 const normal=!pending&&!busy
 const last=g.last_decision
 openBox('版本库 · '+name,'<div id="ver-snapshot" data-stamp="'+esc(g.stamp)+'"><small>工程索引只决定开发接棒。固定启动入口保持不变。</small>'+
  (busy?'<p class="wr-warn">'+esc(g.error||'持权或并行验收期间，暂停版本变更。')+'</p>':'')+
  card('当前开发版',base,normal&&distinct?pick('设为稳定',base):'')+
  (pending?card('独立候选 · 待验收',pending,pick('采用候选',pending,'gold')+pick('搁置候选',pending)):'')+
  card('稳定回退点',stable,normal&&stable&&distinct?pick('退回稳定',stable):'')+
  (normal&&base&&!stable?'<details class="wr-edit"><summary>登记已有稳定版</summary><input id="ver-release" placeholder="原版本号，例如 0.4.1"><input id="ver-path" placeholder="稳定版原件相对路径"><input id="ver-sha" placeholder="已核实的 SHA256">'+btn('wr-vregister','登记稳定','','',name)+'</details>':'')+
  (last?'<p><small>'+esc(last.time+' · '+last.who+' · '+last.action+' · '+last.note)+'</small></p>':'')+
  (history===null?btn('wr-vhistory','查阅历史','folder','',name):'<h4>历史记录 · 只读</h4>'+(history.map(x=>card('留档',x,normal?pick('恢复历史',x):'')).join('')||'<p>尚无历史版本</p>'))+
  '<section id="ver-check" hidden class="wr-edit"><strong id="ver-action"></strong><small id="ver-target"></small><textarea id="ver-note" rows="2" placeholder="填写验收结论或回退原因"></textarea>'+btn('wr-vapply','确认记录决议','check','gold',name)+'</section></div>')
}
async function versionAction(action,n,el){
 const g=db.rights[n]
 if(action==='wr-versions')return versionBox(n,g)
 const stamp=$('ver-snapshot').dataset.stamp
 if(action==='wr-vhistory'){
  const r=await api({op:'version_history',project:n})
  if(r.stamp!==stamp||r.error)return notify(r.error||'版本已变化，请刷新')
  return versionBox(n,g,r.history)
 }
 const box=$('ver-check')
 if(action==='wr-vapply'){
  const op=box.dataset.decision
  if(!op||!$('ver-note').value.trim())return notify('请填写决议依据')
  return studio('版本决议',{project:n,stamp,decision:op,target:box.dataset.ver,expected:box.dataset.sha,confirm:true,
   text:$('ver-note').value,release:box.dataset.ver,artifact:box.dataset.path||''})
 }
 const reg=action==='wr-vregister'
 const decision=reg?'登记稳定':el.dataset.decision
 const ver=reg?$('ver-release').value.trim():el.dataset.ver
 const sha=reg?$('ver-sha').value.trim().toLowerCase():el.dataset.sha
 const path=reg?$('ver-path').value.trim():''
 Object.assign(box.dataset,{decision,ver,sha,path})
 $('ver-action').textContent=decision+' · '+ver
 $('ver-target').textContent=(path?path+' · ':'')+'SHA256 '+sha
 $('ver-note').value='';box.hidden=false;box.scrollIntoView({block:'nearest'});$('ver-note').focus()
}
