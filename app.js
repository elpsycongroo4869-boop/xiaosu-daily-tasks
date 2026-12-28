'use strict';
const $=id=>document.getElementById(id), esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const modal=$('modal'),draft=$('draft'),states=['待拍板','想法','进行中','待接手','已暂停','已完成'],levels=['满血','半血','告急','冷却中'],modes=['逐步确认','持续推进'];
const btn=(a,t,i='',cl='',param='')=>'<button class="'+cl+'" data-act="'+a+'" data-param="'+esc(param)+'">'+(i?icon(i,16):'')+esc(t)+'</button>';
const opt=(arr,cur)=>arr.map(v=>'<option '+(v===cur?'selected':'')+' value="'+esc(v)+'">'+esc(v||'不限')+'</option>').join('');
const time=v=>v?v.slice(5,16).replace('-','/'):'—';
const names=()=>db.members.map(m=>m.name), participants=t=>[...new Set([t.owner,...t.people].filter(Boolean))];
const idKey=()=>crypto.randomUUID().replaceAll('-','');
const hostOrder=['Dots','Codex','Gemini','Antigravity'];
const hostOf=n=>Object.entries(db.host_members||{}).find(([,v])=>v===n)?.[0]||n;
const hostIdx=n=>hostOrder.indexOf(hostOf(n));
const memberByHost=h=>db.host_members?.[h]||'';
let db={tasks:[],members:[],host_members:{},secretary:'Dots',issues:[]},tab='全部',who='',pri='',q='',busy=false,fetching=false,target,newKey=idKey(),pendingKey,notifyTimer,shown=40;
const initial=(n)=>'<span class="avatar a'+(Math.max(0,names().indexOf(n))%5)+'">'+esc([...n].at(-1))+'</span>';
function notify(t){$('toast').textContent=t;if(!$('toast').matches(':popover-open'))$('toast').showPopover();$('toast').classList.add('on');clearTimeout(notifyTimer);notifyTimer=setTimeout(()=>{$('toast').classList.remove('on');$('toast').hidePopover()},3600)}
async function api(body){
 const r=await fetch('/board',{method:'POST',headers:{'X-Session':document.querySelector('meta[name=session]').content,'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(18000)});
 if(r.status===403)throw Error('会话已失效，请重新打开小苏的每日任务');
 const d=await r.json();if(!r.ok)throw Error(d.error);return d
}
function date(){
 const now=new Date();
 $('date').innerHTML=icon(now.getHours()<6||now.getHours()>=18?'moon':'sun',18)+now.toLocaleString('zh-CN',{month:'long',day:'numeric',weekday:'long'}).replace('星期','　星期');
}
async function sync(force=false,opts={}){
 if(fetching&&!force)return;
 const ticket=++sync.id;
 fetching=true;
 if(opts.manual)uxSetSync({status:'loading'});
 const prevScrollY=window.scrollY;
 const draftFocused=document.activeElement===draft;
 const draftSelStart=draftFocused?draft.selectionStart:null;
 const draftSelEnd=draftFocused?draft.selectionEnd:null;
 try{
  const d=await api({op:'read',revision:db.revision,force});
  if(ticket!==sync.id)return;
  if(d.tasks){
   uxPendingDigest=null;
   if(!db.revision&&d.tasks.some(t=>t.state==='想法'))tab='全部';
   if(d.quota_guard&&(!qgState||Object.values(d.quota_guard.members||{}).some(x=>x.quota?.status==='ok')))qgState=d.quota_guard;
   db=d;if(qgState)db.quota_guard=qgState;
   uxSeedSeenIfNeeded(db);
   render();
   if(uxCurrentModal?.kind==='detail'&&modal.open&&target){
    const fresh=db.tasks.find(x=>x.file===target.file)||byId(target.id);
    if(fresh&&!uxHasUnsavedModalInput()){
     const mScroll=modal.scrollTop;
     detail(fresh,{fromBack:true});
     modal.scrollTop=mScroll;
    }
   }
   if(opts.manual||opts.preserveScroll)window.scrollTo(0,prevScrollY);
   if(draftFocused&&!$('draftBox').hidden){draft.focus({preventScroll:true});if(draftSelStart!==null)draft.setSelectionRange(draftSelStart,draftSelEnd)}
   uxSetSync({status:'updated',lastSuccessAt:d.checked_at||new Date().toTimeString().slice(0,8),lastCheckedAt:d.checked_at||'',pendingCount:0,errorMsg:''});
   if(opts.manual&&!opts.silent)notify('刷新成功，已同步最新变化');
  }else{
   uxPendingDigest=null;
   if(uxSync.status==='error')render();
   uxSetSync({status:'unchanged',lastSuccessAt:d.checked_at||uxSync.lastSuccessAt||new Date().toTimeString().slice(0,8),lastCheckedAt:d.checked_at||'',pendingCount:0,errorMsg:''});
   uxUpdateNavBadges();
   if(opts.manual&&!opts.silent)notify('已是最新，暂无变化');
  }
  date();
 }catch(e){
  if(ticket!==sync.id)return;
  uxSetSync({status:'error',errorMsg:e.message||'连接中断'});
  $('warnings').innerHTML='<p>连接中断，已保留上次数据与未提交文字。'+esc(e.message)+' '+btn('reload','重试')+'</p>';
  if(opts.manual&&!opts.silent)notify('刷新失败，已保留上次数据');
 }
 finally{if(ticket===sync.id)fetching=false}
}
sync.id=0;
async function write(b,key){
 if(busy)return;
 busy=true;document.body.setAttribute('aria-busy','true');
 try{
  const r=await api({...b,key});
  if(b.op==='new'){if(draft.value.trim()===(b.original||b.text))draft.value='';newKey=idKey();resetFilters();page=b.owner?'任务':'备忘';project='';draft.dataset.owner='';draft.dataset.project='';tab=b.owner?'全部':'想法'}
  if(b.op==='archive'||b.op==='cancel')tab='全部';if(b.op==='update'){resetFilters();page='任务';project='';tab=b.state==='已完成'?'已完成':'全部'}
  await sync(true,{silent:true});uxCurrentModal=null;while(uxNavStack.length&&(uxNavStack[uxNavStack.length-1].modalState||uxNavStack[uxNavStack.length-1].pushedByModal))uxNavStack.pop();modal.close();uxUpdateBackUI();notify(r.message)
 }catch(e){notify(e.name==='TimeoutError'||e.name==='TypeError'?'回执未收到，请重新读取核对。可原样重试。':e.message)}
 finally{busy=false;document.body.removeAttribute('aria-busy')}
}
function recent(t){
 const latest=t.notes.find(n=>n.kind==='简报'||n.kind==='指令');
 const r=t.reports.find(x=>t.people.includes(x.who))||t.reports[0];
 const h=t.notes.find(x=>x.kind==='交接');
 if(latest&&latest.time>=(r?.time||''))return latest;
 if(t.state==='待拍板'&&h&&/拍板|主人/.test(h.summary+h.to))return h;
 return r||h||t.notes[0]
}
function line(t){
 if(t.duplicate)return '编号重复，已暂停关联回报';
 const n=recent(t);
 if(n)return (n.who?n.who+' · ':'')+(n.summary||n.text||n.status);
 return t.state==='想法'?'已记下，尚未交办':t.owner+' · '+t.mode
}
function stamp(at){const d=new Date(at*1000);return [d.getMonth()+1,d.getDate(),d.getHours(),d.getMinutes()].map(x=>String(x).padStart(2,'0')).join(' ').replace(' ','/').replace(/ (\d\d)$/ ,':$1')}
// Match execution markers to receipt times. Report acknowledgements are separate events.
function events(){
 return sig.marks.map(x=>{
  const r=receipts().find(r=>r.id===x.id&&r.who===x.who);
  const at=x.state==='开始'?r?.start:['完成','失败'].includes(x.state)?r?.time:null;
  return {...x,at:at?Date.parse(at.replace(' ','T')+'+08:00')/1000||x.at:x.at}
 }).sort((a,b)=>b.at-a.at)
}
function teamLine(m){
 return uxTeamStatusBlock(m)
}
function receipts(){return db.receipts||[]}
function decisions(t){return (db.decisions||[]).filter(d=>d.id===t.id).map(d=>'<div class="excerpt"><small>已拍板　'+esc(time(d.time))+'</small><p>'+esc(d.summary)+'</p></div>').join('')}
function showReceipt(id,opts={}){
 const r=receipts().find(x=>x.id===id);if(!r)return;
 uxMarkReceiptSeen(r);
 openBox('值班回执 · '+r.id,'<div class="pre">'+esc(r.text)+'</div><h4>交接记录</h4>'+events().filter(x=>x.id===id).reverse().map(x=>'<p>'+stamp(x.at)+'　'+esc(x.who+' · '+x.state)+'</p>').join('')+'<small>'+esc(r.file)+'</small>',false,{kind:'receipt',param:id,key:'receipt:'+id,title:'值班回执 · '+r.id,fromBack:Boolean(opts.fromBack)})
}
function receipt(r){
 const report=sig.marks.find(x=>x.id===r.id&&['已汇报','待汇报'].includes(x.state));
 return `<button class="slip" data-act="receipt" data-param="${esc(r.id)}"><i class="pip ${r.status==='成功'?'ok':'warn'}"></i><span><b>${esc(r.who)}　${esc(r.id)} <small>${esc(report?.state||'')}</small></b><em>${esc(r.summary)}</em></span><time>${esc(time(r.time))}</time>${icon('right',15)}</button>`}
let page='总览',project='',view='列表',newsTarget;
const records=k=>(db.records||[]).filter(r=>r.kind===k).reverse(),projects=()=>records('项目').map(r=>r.project);
const proj=t=>records('归属').find(r=>r.tid===t.id)?.project||t.source_project||'';
const laws=n=>records('经验').filter(r=>r.project===n&&!records('停用').some(x=>x.ref===r.key));
const docs=t=>records('交付').filter(r=>!t||r.tid===t.id);
const role=n=>n===db.secretary?'秘书':records('岗位').find(x=>x.who===n)?.text||'成员';
const idx=t=>db.tasks.indexOf(t),byId=id=>db.tasks.find(t=>t.id===id&&!t.duplicate);
const empty=s=>'<p class="empty">'+esc(s)+'</p>';
const hdr=(s,b='')=>'<div class="flex head"><h3>'+esc(s)+'</h3>'+b+'</div>';
const person=n=>{const a=hostIdx(n);return '<span class="person c'+a+'"><i>'+portrait(n)+'</i>'+esc(n||'未指定')+'</span>'};
function battery(n){
 return [300,10080].map(m=>{
 const w=measured[n]?.windows?.find(x=>x.minutes===m);
 return qgBatteryCell(n,m)
 }).join('')
}
function team(full=false){
 return db.members.map(m=>{
 const n=m.name;
 return `<article class="member c${hostIdx(n)}"><button data-act="person" data-param="${esc(n)}"><span class="flex">${person(n)}<small>${esc(role(n))}</small></span>${teamLine(m)}<span class="battery" data-meter="${esc(n)}">${battery(n)}</span>${qgMemberMeta(n)}${grMemberBadge(n)}</button>${pdProjectTags(n)}${full?'<div class="tools">'+btn('delegate','交办','send','',n)+btn('gr-member','档位设置','settings','',n)+btn('qg-edit','设门槛','settings','',n)+btn('job','设岗位','edit','',n)+'</div>':''}</article>`
 }).join('')
}
function result(t){
 const n=recent(t),d=docs(t)[0];
 return d&&d.time>=(n?.time||'').slice(0,19)?d.summary:n?.summary||n?.text||n?.status||({'想法':'已记下','待接手':'白板待接手','已暂停':'已暂停','进行中':'已开始，等待下一次回报','已完成':'已完成'})[t.state]||'等待确认'
}
const owner=t=>t.owner||'';
function label(t){return uxStatusBadge(t,'md')}
function route(t){return uxRenderRoute(t)}
function row(t,card=false){
 const sel=uxSelectedTaskFile&&uxSelectedTaskFile===t.file?' is-selected':'';
 return `<button class="task ${card?'card':''}${sel}" data-act="task" data-file="${esc(t.file)}" data-param="${idx(t)}"><span class="summary"><small>${esc(proj(t)||'未归类')}　·　${esc(t.id)}　${esc(t.priority)}</small><strong>${esc(t.title)}</strong><em>${esc(t.prerequisite_status?.blocked?t.prerequisite_status.reason:t.write_wait?'待接棒 · '+t.write_wait:t.prerequisite_status?.ids.length&&t.state==='待接手'?'前置已满足 · '+result(t):result(t))}</em></span><span class="end">${person(owner(t))}${label(t)}<time>${esc(time(t.state==='想法'?t.created:t.updated))}</time></span></button>`
}
let decisionPage=0;
const sortedWait=()=>db.tasks.filter(t=>t.state==='待拍板').sort((a,b)=>a.priority.localeCompare(b.priority)||b.updated.localeCompare(a.updated));
const nextArrow=icon('right',15);
const navLink=(t,a,p)=>`<button data-act="${a}" data-param="${esc(p)}" class="link">${esc(t)}${nextArrow}</button>`;
const heading=(title,count,more='')=>`<div class="flex head"><h3>${esc(title)}${count===null?'':`<span class="count">${count}</span>`}</h3>${more}</div>`;
// Keep the source text. Only lift a short, explicit decision request.
function emphasis(t){
 const raw=String(result(t)).trim();
 const parts=raw.match(/^([^，。；\n]{1,48})[，。；]\s*((?:待拍板|请拍板|请确认|是否)[^，。；\n]{2,36}[？?。]?)$/u);
 if(parts && !/若|假如|除非|如果|一旦|仅当|否则|倘|如需|前提|暂不/.test(parts[1]))return {title:parts[2],body:parts[1],source:t.title};
 if(/^(?:待拍板|请拍板|请确认|是否).{2,38}$|^[^。！？\n]{3,38}[？?]$/u.test(raw) && raw!==t.title)return {title:raw,body:'',source:t.title};
 return {title:t.title,body:raw,source:''}
}
function decision(t){
 const focus=emphasis(t);
 const bug=/故障|漏洞|bug|异常|缺陷|错误/i.test(t.title+result(t));
 const all=sortedWait(), pos=all.indexOf(t);
 const controls=all.length>1?`<div class="pager"><button class="quiet" aria-label="上一项" data-act="turn" data-param="-1">${nextArrow}</button>${pos+1} / ${all.length}<button class="quiet" aria-label="下一项" data-act="turn" data-param="1">${nextArrow}</button>${navLink('全部','scope','待拍板')}</div>`:'';
 return `<article class="decision"><div class="flex"><button class="link" data-act="scope" data-param="待拍板" title="查看全部待拍板任务"><strong><i></i>等我拍板</strong>${nextArrow}</button>${controls||`<small>${esc(t.id)}　·　${esc(t.priority)}</small>`}</div>
 <h2>${esc(focus.title)}</h2>${focus.source?'<div class="context">'+esc(focus.source)+'</div>':''}
 <div class="byline">${person(t.owner||recent(t)?.who)}<small>${!t.owner?'提交 · ':''}${esc(time(t.updated))}${controls?'　·　'+esc(t.id)+'　·　'+esc(t.priority):''}${proj(t)?'　/　'+esc(proj(t)):''}</small></div>
 <p>${esc(focus.body)}</p>
 <div class="tools">${btn('compare','修改对照表','copy','',idx(t))}${btn('task','查看详情','note','',idx(t))}<button class="quiet" data-act="scope" data-param="待拍板">查看待拍板整理</button>
 ${!t.duplicate?btn('accept','验收','check','pass',idx(t))+btn('next',bug?'去指派修复':'去安排下一步','send','gold',idx(t)):empty('编号重复，请先核对')}</div></article>`
}
function news(b){
 const answered=records('回复').some(x=>x.ref===b.file);
 return `<div class="story"><button data-act="reply" data-param="${db.bulletins.indexOf(b)}"><span class="byline">${person(b.who)}<time>${esc(time(b.time))}</time></span><span>${esc(b.summary)}</span></button>${btn('reply',answered?'已回复':'回复','back','link',db.bulletins.indexOf(b))}</div>`
}
function home(){
 const all=db.tasks.filter(t=>t.state!=='想法'),wait=sortedWait(),active=all.filter(t=>['进行中','待接手'].includes(t.state)),done=all.filter(t=>t.state==='已完成');
 const date=new Date(),size=all.length;
 const stat=(name,title)=>`<button data-act="scope" data-param="${name}"><b>${db.tasks.filter(t=>t.state===name).length}</b>${title}</button>`;
 decisionPage=Math.max(0,Math.min(decisionPage,wait.length-1));
 return `<section class="vista">
 ${sunrise(done.length,size)}
 <div class="morning"><div class="day">${date.toLocaleDateString('zh-CN',{month:'long',day:'numeric',weekday:'long'}).replace('星期','　星期')} <span>·</span> 朝晖</div>
 <h1>${wait.length?`有 <b>${wait.length}</b> 件事等你拍板`:size&&size===done.length?'任务都已完成':'暂时没有待拍板的事'}</h1>
 <div class="summaryline">${stat('进行中','进行中')}${stat('待接手','已派未接')}${stat('已暂停','已暂停')}${stat('想法','备忘')}</div></div>
 <button class="sunlabel" title="未归档正式任务的完成比例，备忘单独计算" data-act="scope" data-param="已完成">${icon('check',16)}${size?`已完成 ${done.length} / ${size} 项`:'暂无正式任务'}${nextArrow}</button></section>
 <div class="home">
 <div class="leftside">
 <div class="lead">${wait.length?decision(wait[decisionPage]):''}</div>
 <section class="workset">${heading('正在推进',active.length,navLink('任务中心','page','任务'))}
 <div class="running">${active.map(t=>row(t,true)).join('')||empty('暂无进行中或待接手的任务')}</div></section>
 ${uxOverviewBulletins()}
 <section class="completed">${heading('一起完成的事',done.length,navLink('查看全部','scope','已完成'))}
 ${done.slice().sort((a,b)=>b.updated.localeCompare(a.updated)).slice(0,3).map(t=>`<button class="event" data-act="task" data-param="${idx(t)}">${icon('check',18)}<span>${esc(t.title)}</span><time>${esc(t.owner)}　${esc(time(t.updated))}</time></button>`).join('')||empty('验收完成后会出现在这里')}</section></div>
 <aside><div id="slot"></div>
 <section class="crew">${heading('我的团队',null,navLink('管理','page','团队'))}${team()}<small class="legend">显示剩余额度，横线表示未读取；状态仅依真实记录，不假报实时在线</small></section>
 <section class="activity">${heading('最近动态',null,navLink('查看回执','page','回执'))}${db.tasks.slice().sort((a,b)=>b.updated.localeCompare(a.updated)).slice(0,4).map(t=>`<button class="event" data-act="task" data-param="${idx(t)}"><small>${esc(time(t.updated))}　${esc(owner(t)||'未指定')} · ${esc(t.state)}</small><span>${esc(t.title)}</span></button>`).join('')||empty('暂无动态')}</section></aside></div>`
}

function matchText(...items){return items.join(' ').toLowerCase().includes(q)}
function tasks(){
 let rows=db.tasks.filter(t=>(!project||proj(t)===project)&&(!who||owner(t)===who)&&(!pri||t.priority===pri)&&matchText(t.title,t.id,t.goal,owner(t),result(t),proj(t))).sort((a,b)=>a.priority.localeCompare(b.priority)||b.updated.localeCompare(a.updated));
 const tabs=['全部','待拍板','待接手','进行中','已暂停','已完成','想法'];
 const match=(t,a)=>a==='全部'?(view!=='看板'||t.state!=='想法'):t.state===a;
 const top=(project?hdr(project,btn('pd-open','项目文档','folder','gold',project)):'')+wrSummary(project)+`<div class="flex wrap"><div class="tools">${['列表','看板'].map(v=>btn('view',v,'',view===v?'active':'',v)).join('')}${btn('filter',[pri,who].filter(Boolean).join(' · ')||'筛选','filter')}${who||pri?btn('reset','重置'):''}${btn('pick','多选','stack')}</div>${project?btn('rules','项目经验 · '+laws(project).length,'note','',project):btn('vault','归档','archive')}</div>
 <div class="tabs">${tabs.map(a=>btn('tab',(a==='全部'&&view==='看板'?'任务':a)+' '+rows.filter(t=>match(t,a)).length,'',tab===a?'active':'',a)).join('')}</div>`;
 selectable=rows.filter(t=>match(t,tab));
 const orgHtml=tab==='待拍板'&&!project&&!who&&!pri&&!q?orgPanel():'';
 const mgHtml=(tab==='全部'||tab==='待接手')?mergePanel():'';
 if(orgHtml&&orgGroupedMode&&orgData().latest_done&&orgData().latest_done.items&&orgData().latest_done.items.length){
  return top+orgHtml+orgGroupedView(selectable);
 }
 if(view==='看板'&&tab==='全部')return top+mgHtml+'<div class="kanban">'+['待接手','进行中','待拍板','已暂停','已完成'].map(a=>{const group=rows.filter(t=>t.state===a);return '<section>'+hdr(a+'　'+group.length)+group.map(t=>row(t,true)).join('')+'</section>'}).join('')+'</div>';
 return top+orgHtml+mgHtml+'<div class="'+(view==='看板'?'grid':'panel')+'">'+(selectable.map(t=>row(t,view==='看板')).join('')||empty('这里暂时没有任务'))+'</div>'
}
function library(){
 return hdr('项目文档')+'<div class="tools">'+projects().map(n=>btn('pd-open',n,'folder','',n)).join('')+'</div>'+hdr('交付与版本',btn('folder','网盘目录','folder'))+'<div class="grid">'+(docs().filter(r=>matchText(r.title,r.summary,r.text,r.tid)).map(r=>'<button class="panel file" data-act="doc" data-param="'+esc(r.key)+'">'+icon('note',27)+'<strong>'+esc(r.title)+'</strong><em>'+esc(r.summary)+'</em><small>'+esc(r.tid+' · '+r.who+' · '+time(r.time))+'</small></button>').join('')||empty('在任务详情添加交付版本，或由成员提交。'))+'</div>'+hdr('历史决定')+(db.decisions||[]).filter(r=>matchText(r.summary,r.id)).map(r=>'<p class="panel">'+esc(r.id+' · '+time(r.time)+'　'+r.summary)+'</p>').join('')
}
function autos(){
 const autoMembers=['Codex','Antigravity'].map(memberByHost).filter(Boolean);
 const autoLabel=autoMembers.length?autoMembers.join(' 与 '):'已绑定 Codex / Antigravity 的成员';
 return qgAutoSection()+minimumWakeSection()+hdr('额度恢复后续跑')+'<section class="panel"><p>'+esc(autoLabel)+'的持续推进任务，在待接手时可打开详情授权一轮文字分析。续跑前先核对任务边界与双窗口门槛，达门槛或额度未知自动暂停。</p>'+db.tasks.filter(t=>sig.grants.some(g=>g.file===t.file)||t.state==='待接手'&&autoMembers.includes(t.owner)&&t.mode==='持续推进').map(t=>row(t)).join('')+'<small>已登记 '+sig.grants.length+' 项</small></section>'+hdr('新额度窗口 · 提醒秘书轻唤')+
 '<p>白板打开时，每五分钟检查一次。确认窗口已更新且两项都高于全部已启用门槛后，给秘书留一条“回 1”的请求，一小时内有效。秘书下次读取后处理，白板不直接发消息。切换账号前请关闭。</p>'+
 autoMembers.map(n=>'<section class="panel">'+person(n)+'<div class="tools">'+[10080,300].map(m=>{
 const on=records('偏好').find(r=>r.who===n&&r.minutes===m)?.on;
 return btn('pref',(m===300?'5 小时':'周额度')+(on?' · 已开':' · 关闭'),'clock',on?'active':'',n+'|'+m)
 }).join('')+'</div></section>').join('')+hdr('最近提醒')+(records('轻唤').slice(0,6).map(r=>'<p>'+esc(time(r.time)+' · '+r.who+' · '+r.text)+'</p>').join('')||empty('尚无轻唤记录'))
}
function resetFilters(){q=pri=who='';$('search').value='';shown=40}
function go(v,opts={}){if(!opts.fromBack&&!opts.noPush)uxPushFrame();decisionPage=0;page=v;project='';tab=opts.tab||(v==='备忘'?'想法':v==='任务'?'待拍板':'全部');resetFilters();render();window.scrollTo(0,0)}
function list(){render()}
function render(){
 $('give').innerHTML='交给'+esc(draft.dataset.owner||db.secretary)+icon('send',16);
 $('warnings').innerHTML=db.issues.length?'<details><summary>有 '+db.issues.length+' 条记录待核对</summary>'+db.issues.map(esc).join('<br>')+'</details>':'';
 document.body.classList.toggle('overview',page==='总览');document.body.classList.toggle('has-question',page==='总览'&&db.tasks.some(t=>t.state==='待拍板'));
 $('nav').innerHTML=['总览','秘书简报','任务','备忘','团队','技能库','资料库','自动化','回执'].map(v=>btn('page',v,'',page===v&&!project?'current':'',v)).join('');
 $('folders').classList.toggle('current',!!project);
 $('heading').textContent=project||page;
 const box=$('draftBox'),typing=document.activeElement===draft;document.querySelector('main').append(box);box.hidden=true;
 $('content').innerHTML=page==='总览'?home():page==='团队'?'<div class="grid">'+team(true)+'</div>'+quotaInfo():page==='技能库'?skillsPage():page==='秘书简报'?uxBulletinsPage():page==='资料库'?library():page==='自动化'?autos():page==='回执'?'<div class="panel">'+receipts().filter(r=>matchText(r.id,r.text)).map(receipt).join('')+'</div>'+hdr('值班记录')+events().map(x=>'<p>'+esc(stamp(x.at)+'　'+x.who+' · '+x.id+' · '+x.state)+'</p>').join(''):tasks();
 if($('slot')){$('slot').append(box);box.hidden=false}
 if(page==='备忘'){$('content').prepend(box);box.hidden=false}if(typing&&!box.hidden)draft.focus({preventScroll:true});
 uxUpdateNavBadges();uxUpdateBackUI();uxUpdateSyncBar()
}
function diff(d){
 return !d?empty('暂无交付版本。可以先查看本次摘要，或补录前后两个版本。'):`<h4>${esc(d.title)} · ${esc(time(d.time))}</h4><p>${esc(d.summary)}</p>${!d.diff?empty('首次收录，尚无同名旧版'):d.diff.length?'<div class="diff">'+d.diff.map(l=>l.startsWith('@@')?'<small>第 '+esc(l.match(/\+(\d+)/)?.[1])+' 行附近</small>':'<div class="'+(l.startsWith('+')?'add':l.startsWith('-')?'del':'')+'">'+esc(l[0]+'  '+l.slice(1))+'</div>').join('')+'</div>':empty('两版正文相同')}<details><summary>查看本版全文</summary><div class="pre">${esc(d.text)}</div></details>`
}
function compare(t,opts={}){if(!t)return;uxSelectedTaskFile=t.file;target=t;openBox('修改对照表','<h3>'+esc(t.title)+'</h3>'+(docs(t).length?'':'<p>'+esc(result(t))+'</p>')+diff(docs(t)[0])+footer(btn('back','返回任务')+btn('upload','添加版本','plus','gold')),true,{kind:'compare',taskFile:t.file,taskId:t.id,key:'compare:'+t.file,title:'修改对照表 · '+t.id,fromBack:Boolean(opts.fromBack)})}
function dependencyInput(value=''){
 return '<label>前置任务（可选）<input id="prerequisites" maxlength="240" placeholder="例如 T001, T002" value="'+esc(value)+'"></label>';
}
function dependencySection(t){
 const dep=t.prerequisite_status;
 const editable=!t.duplicate&&['想法','待接手','已暂停'].includes(t.state);
 if(!editable&&!dep?.ids.length&&!dep?.blocked)return '';
 const links=(dep?.ids||[]).map(id=>{
  const other=byId(id);
  return other?btn('task',id,'note','',idx(other)):esc(id);
 }).join(' ');
 return '<h4>前置任务</h4>'+(dep?.reason?'<p>'+esc(dep.reason)+'</p>':'')+
  '<div class="tools">'+links+(editable?btn('edit-prerequisites','设置前置任务','edit'):'')+'</div>';
}
function detail(t,opts={}){
 if(!t)return;
 uxSelectedTaskFile=t.file;
 target=t;
 uxMarkTaskSeen(t);
 const history=[...t.reports,...t.notes].sort((a,b)=>b.time.localeCompare(a.time));
 const n=proj(t);
 openBox(t.id+'　·　'+t.state,`<div class="ux-detail-top"><h3>${esc(t.title)}</h3>${uxStatusBadge(t,'lg')}</div><div class="flex">${person(t.owner||recent(t)?.who)}<small>${esc(t.mode)}　·　${esc(t.priority)}　·　${esc(time(t.updated))}</small></div>
 ${uxClaimReceiptBanner(t)}${wrSummary(n)}
 ${dependencySection(t)}
 <div class="excerpt"><small>最新结论</small><p>${esc(result(t))}</p></div>
 ${t.duplicate?empty('编号重复，请先核对'):grTaskBox(t)+footer(btn('assign','去安排下一步','send','gold')+btn('compare','修改对照表','copy','',idx(t))+btn('decision','记录拍板','note')+(t.state==='已完成'?btn('archive','归档'):btn('finish','验收完成','check'))+btn('cancel','废弃','stop','danger')+retryButton(t))}
 <h4>接力路线</h4>${route(t)}
 <h4>所属项目</h4><div class="tools">${select('','belong',['',...projects()],n)}${btn('link','保存归属')}${pdTaskButton(t)}${n?btn('rules','执行经验 · '+laws(n).length,'note','',n):btn('newProject','新建项目')}</div>
 <h4>原始委托 · ${esc(t.created.slice(0,16))}</h4><div class="pre">${fileText(t.goal)}</div>
 ${hdr('交付资料',btn('upload','添加版本','plus'))}${docs(t).map(d=>btn('doc',d.title+' · '+time(d.time),'note','',d.key)).join('')}
 <h4>简报回复</h4>${records('回复').filter(r=>r.tid===t.id).map(r=>'<p>'+esc(time(r.time)+' · '+r.text)+'</p>').join('')||'暂无回复'}<h4>历史决定</h4>${decisions(t)||'尚无拍板记录'}
 <h4>任务进程</h4>${history.map(h=>'<details><summary>'+esc(time(h.time)+'　'+h.who+' · '+(h.kind||'回报'))+'</summary><p>'+esc(h.summary||h.status)+'</p><div class="pre">'+fileText(h.text)+'</div></details>').join('')}
 <details><summary>任务原件</summary><div class="pre">${esc(t.raw)}</div></details>`,true,{kind:'detail',taskFile:t.file,taskId:t.id,key:'detail:'+t.file,title:t.id+' · 详情',fromBack:Boolean(opts.fromBack)})
}
function rulesBox(n,opts={}){
 openBox(n+' · 项目经验','<p>用简短的正向要求写下做法。保存后，使用本版接棒工具的成员会在任务中读到它。</p>'+laws(n).map(r=>'<div class="excerpt"><small>'+esc(r.time)+'</small><p>'+esc(r.text)+'</p>'+btn('retire','停用','','',r.key)+'</div>').join('')+'<textarea id="law" maxlength="1200" placeholder="例如：用正向描述写清希望出现的内容。"></textarea>'+footer(btn('folder','记录目录','folder','','09_项目工作台')+btn('law','确认纳入执行经验','check','gold',n)),true,{kind:'rules',param:n,key:'rules:'+n,title:n+' · 项目经验',fromBack:Boolean(opts.fromBack)})
}
function studio(kind,fields){return write({op:'studio',kind,...fields},pendingKey)}
function compose(n=''){
 draft.dataset.project=project;go('总览');draft.focus();draft.scrollIntoView({block:'center'});draft.dataset.owner=n;
 $('give').innerHTML='交给'+esc(n||db.secretary)+icon('send',16)
}


function openBox(title,html,drawer=false,modalMeta=null){
 const fromBack=Boolean(modalMeta?.fromBack);
 if(!fromBack){
  if(!modal.open){uxCurrentModal=null;uxPushFrame({pushedByModal:true})}
  else if(uxCurrentModal){uxPushFrame()}
 }
 uxCurrentModal=modalMeta?{...modalMeta,fromBack:false}:{kind:'dialog',key:'dialog:'+title,title};
 const canBack=uxNavStack.length>0;
 const backHtml=canBack?'<button class="ux-modal-back" data-act="nav-back" title="返回上一级（Alt+←）">'+icon('back',16)+'<span>返回上一级</span></button>':'';
 modal.className=drawer?'drawer':'';
 modal.innerHTML='<div class="cap"><div class="ux-cap-left">'+backHtml+'<h2 id="dialogTitle">'+esc(title)+'</h2></div><button aria-label="关闭" data-act="close">'+icon('close')+'</button></div><section class="inner">'+html+'</section>';
 if(!modal.open)modal.showModal();
 modal.scrollTop=0;pendingKey=idKey();
 uxRecordModalInitialInputs();
 uxUpdateBackUI()
}
const footer=(html)=>'<footer>'+html+'</footer>';
const select=(label,id,arr,cur)=>'<label>'+label+'<select id="'+id+'">'+opt(arr,cur)+'</select></label>';
const hint='<p class="hint">逐步确认会在每一步结束时等你拍板。持续推进允许团队接力，遇到需要你决定的事再停。网盘交接在成员下次读取时生效。</p>';
function give(){
 if(!draft.value.trim()){draft.focus();return notify('先写下你想交办的事')}if(!names().length)return notify('请先在设置中添加成员');
 openBox('交办新任务','<div class="excerpt">'+esc(draft.value)+'</div><div class="fields">'+select('交给','owner',names(),draft.dataset.owner||db.secretary)+select('优先级','priority',['P0','P1','P2','P3','P4'],'P2')+select('推进方式','mode',modes,modes[0])+select('所属项目','newProject',['',...projects()],draft.dataset.project||'')+dependencyInput()+'</div><div id="qgDispatchAlert"></div><textarea id="memo" rows="2" maxlength="1000" placeholder="补充说明（选填）"></textarea>'+choices('give')+hint+footer(btn('close','再想想')+btn('commit','确认交办','send','gold')));qgRefreshDispatchAlert()
 $('qgDispatchAlert').insertAdjacentHTML('beforebegin','<div id="wr-alert"></div>')
 const update=()=>wrDispatch($('newProject').value)
 $('newProject').addEventListener('change',update);$('owner').addEventListener('change',update);update()
}
function fileText(s){return esc(s).replace(/https?:\/\/[a-zA-Z0-9./_#?=%&;:+~-]+/g,url=>'<a target="_blank" rel="noreferrer noopener" href="'+url+'">'+url+'</a>')}
function assign(){
 const t=target;
 openBox('安排下一步','<div class="excerpt">'+esc(t.title)+'</div><div class="fields">'+select('交给','owner',names(),db.secretary)+select('状态','state',['待接手','待拍板','已暂停'],'待接手')+select('推进方式','mode',modes,t.mode)+'</div><div id="qgDispatchAlert"></div><textarea id="memo" rows="4" maxlength="4000" placeholder="补充一句，例如「请 Gemini 测试这次修改，发现问题交给 Antigravity。」"></textarea>'+choices('assign')+'<p class="hint">派单默认进入「待接手」，仅目标成员实际落盘接单回执（relay claim）后才自动转为「进行中」。</p>'+hint+footer(btn('back','返回')+btn('update','写入安排','send','gold')));qgRefreshDispatchAlert()
 $('qgDispatchAlert').insertAdjacentHTML('beforebegin','<div id="wr-alert"></div>')
 $('owner').addEventListener('change',()=>wrDispatch(proj(t),t));wrDispatch(proj(t),t)
}
function confirmTask(op){
 const cancel=op==='cancel',finish=op==='finish';
 openBox(cancel?'废弃这项任务？':finish?'标为已完成？':'移入归档？','<div class="excerpt">'+esc(target.title)+'</div><p class="hint">'+(finish?'任务会留在「已完成」里，可重新安排。':'任务原件和回报会保留。成员读到通知后才会停止，已开始的操作可能仍在执行。')+'</p><textarea id="memo" rows="3" maxlength="4000" placeholder="补充说明（选填）"></textarea>'+choices(op)+footer(btn('back','返回')+btn('confirm',cancel?'废弃并通知':finish?'确认完成':'确认归档','',cancel?'danger':'gold',op)))
}
function settings(){
 openBox('成员与设置',quotaInfo()+'<p class="hint">下方是人工记录，供团队协调；点「设门槛」可按成员分别调整 5 小时与周额度停派门槛。实读额度只显示在本机，不会写入网盘。更换秘书只影响后续委托。</p>'+db.members.map((m,i)=>'<div class="setting">'+initial(m.name)+'<strong>'+esc(m.name)+'</strong>'+btn('qg-edit','设门槛','settings','',m.name)+'<select aria-label="'+esc(m.name)+'额度" data-name="'+esc(m.name)+'" data-level="'+i+'">'+opt(levels,m.quota)+'</select>'+(m.name===db.secretary?'<small>当前秘书</small>':btn('secretary','设为秘书','','',m.name))+'</div>').join('')+
 '<div class="setting"><input id="memberName" maxlength="16" placeholder="新成员名称">'+btn('add','添加成员','plus')+'</div><h4>共享资料库</h4><small>'+esc(db.folder)+'</small>'+footer(btn('folder','打开资料库','folder')))
}
function vault(){openBox('归档与资料','<p class="hint">保留已收起的任务原件，历史版本可能使用同一编号。</p>'+db.archived.map(t=>'<p>'+esc(t.id)+'　'+esc(t.title)+'</p>').join('')+footer(btn('folder','打开归档','archive','','99_已归档')+btn('folder','打开资料库','folder')))}

function revise(values){
 return write({op:'update',file:target.file,version:target.version,mode:target.mode,owner:target.owner,...values},pendingKey)
}
function save(owner=''){
 const text=draft.value.trim();if(!text){draft.focus();return notify('先写下一句话')}
 const memo=owner?$('memo').value.trim():'';
 const full=[text,memo].filter(Boolean).join('\n');
 if(full.length>6000)return notify('委托和补充说明合计不能超过 6000 字');
 write({op:'new',owner,project:owner?$('newProject').value:'',original:text,text:full,mode:owner?$('mode').value:modes[0],priority:owner?$('priority').value:'P2',prerequisites:owner?$('prerequisites').value:'',...(owner?qgOverrideFields():{})},newKey)
}
async function manage(b){
 await write(b,idKey()); if(!modal.open)settings();else if(b.op==='quota'&&modal.querySelector('[data-level]'))modal.querySelectorAll('[data-level]').forEach(el=>{el.value=db.members.find(m=>m.name===el.dataset.name)?.quota||el.value})
}
document.addEventListener('click',async e=>{
 const el=e.target.closest('button[data-act]');if(!el)return;if(busy)return notify('正在保存，请稍候');
 const p=el.dataset.param||'';
 if(el.dataset.act.startsWith('pd-')){await pdHandle(el.dataset.act,p);return;}
 if((el.dataset.act.startsWith('ux-')||el.dataset.act==='nav-back')&&await handleUxAction(el.dataset.act,p,el))return;
 if(el.dataset.act.startsWith('sk-')&&await handleSkillAction(el.dataset.act,p,el))return;
 if(el.dataset.act.startsWith('qg-')&&await handleQuotaAction(el.dataset.act,p,el))return;
 if(el.dataset.act.startsWith('wr-'))return wrAction(el.dataset.act,p,el);
 if((el.dataset.act.startsWith('org-')||el.dataset.act==='decision-open')&&await handleOrgAction(el.dataset.act,p,el))return;
 if(el.dataset.act.startsWith('mg-')&&await handleMergeAction(el.dataset.act,p,el))return;
 if(el.dataset.act==='pin-toggle'){await handlePinToggle();return;}
 if(el.dataset.act.startsWith('gr-')&&await handleGearAction(el.dataset.act,p,el))return;
 switch(el.dataset.act){
 case 'turn':{const n=sortedWait().length; if(n){decisionPage=(decisionPage+Number(p)+n)%n;render()}break}
 case 'projects':openBox('项目',footer(btn('newProject','新建项目','plus','gold'))+'<div class="projectList">'+(projects().map(n=>btn('project',n,'folder',project===n?'active':'',n)).join('')||empty('暂无项目'))+'</div>');break;
 case 'compose':compose();break;
 case 'delegate':compose(p);break;
 case 'page':go(p);break;
 case 'scope':go('任务',{tab:p});break;
 case 'view':uxPushFrame();view=p;render();break;
 case 'project':uxCurrentModal=null;while(uxNavStack.length&&(uxNavStack[uxNavStack.length-1].modalState||uxNavStack[uxNavStack.length-1].pushedByModal))uxNavStack.pop();modal.close();uxPushFrame();decisionPage=0;page='任务';resetFilters();tab='全部';project=p;render();window.scrollTo(0,0);break;
 case 'newProject':openBox('新建项目','<input id="projectName" placeholder="项目名称" maxlength="40">'+footer(btn('createProject','创建项目','plus','gold')));break;
 case 'createProject':{const n=$('projectName').value.trim();await studio('项目',{project:n});if(!modal.open){go('任务');project=n;render()}break}
 case 'rules':rulesBox(p);break;
 case 'law':await studio('经验',{project:p,text:$('law').value});if(!modal.open)rulesBox(p,{fromBack:true});break;
 case 'retire':{const n=records('经验').find(x=>x.key===p).project;if(confirm('停用这条经验？历史记录会保留。')){await studio('停用',{project:n,ref:p});if(!modal.open)rulesBox(n,{fromBack:true})}break}
 case 'link':await studio('归属',{tid:target.id,project:$('belong').value});break;
 case 'compare':compare(db.tasks[+p]);break;
 case 'accept':target=db.tasks[+p];confirmTask('finish');break;
 case 'next':target=db.tasks[+p];assign();if(el.textContent.includes('修复'))modal.querySelectorAll('[data-act=preset]').forEach(x=>{if(x.textContent==='修复问题')preset(x)});break;
 case 'upload':openBox('添加交付版本','<p>同一个任务下的同名资料自动逐行比较。</p><input id="docName" maxlength="90" placeholder="资料名" value="'+esc(docs(target)[0]?.title||target.title)+'"><textarea id="docSummary" maxlength="300" placeholder="这次修改了什么？"></textarea><textarea rows="9" id="docText" maxlength="12000" placeholder="粘贴本次完整文本或 Markdown"></textarea>'+footer(btn('back','返回')+btn('saveDoc','保存并比较','check','gold')),true);break;
 case 'saveDoc':await studio('交付',{tid:target.id,title:$('docName').value,summary:$('docSummary').value,text:$('docText').value});if(!modal.open)compare(byId(target.id),{fromBack:true});break;
 case 'doc':{const d=docs().find(x=>x.key===p),t=byId(d.tid);openBox('交付资料',diff(d)+(t?footer(btn('task','查看任务','right','',idx(t))):''),true);break}
 case 'reply':{newsTarget=db.bulletins[+p];const b=newsTarget,t=byId(b.id);openBox('回复给'+db.secretary,'<div class="excerpt"><small>'+esc(b.who+' · '+time(b.time))+'</small><p>'+esc(b.summary)+'</p></div>'+records('回复').filter(x=>x.ref===b.file).map(r=>'<p>'+esc(time(r.time)+'　'+r.text)+'</p>').join('')+'<textarea id="response" rows="4" placeholder="想让秘书怎么推进？"></textarea><p class="hint">回复留在秘书收件箱。下次读取时可见，不会直接唤醒。</p>'+footer((t?btn('task','查看任务','note','',idx(t)):'')+btn('respond','写入回复','send','gold')));break}
 case 'respond':await studio('回复',{text:$('response').value,ref:newsTarget.file,subject:newsTarget.summary.slice(0,220),tid:newsTarget.id==='简讯'?'':newsTarget.id});break;
 case 'job':openBox('设置岗位 · '+p,'<input id="job" maxlength="14" placeholder="例如 设计师"><p>当前秘书由成员设置指定。</p>'+footer(btn('jobset','保存','check','gold',p)));break;
 case 'jobset':await studio('岗位',{who:p,text:$('job').value});break;
 case 'minimum-wake-pref':{
  const [name,minutes]=p.split('|'),m=Number(minutes);
  if(!['Codex','Antigravity'].includes(hostOf(name))||![300,10080].includes(m))break;
  await studio('最小唤醒偏好',{who:name,minutes:m,on:!minimumWakeEnabled(name,m)});
  break;
 }
 case 'pref':{const [n,s]=p.split('|'),m=+s,w=measured[n]?.windows?.find(a=>a.minutes===m),on=!records('偏好').find(a=>a.who===n&&a.minutes===m)?.on;if(on&&!w?.reset)return notify('请先刷新实读额度');if(on&&!confirm('开启后，新窗口会在秘书收件箱生成一次轻唤请求。秘书实际发送短消息会消耗额度。'))break;await studio('偏好',{who:n,minutes:m,reset:w?.reset,on});break}


 case 'metric':uxPushFrame();resetFilters();tab=p;render();break;
 case 'direct':target=db.tasks[+p];assign();break;
 case 'receipt':showReceipt(p);break;
 case 'decision':openBox('记录拍板结论','<div class="excerpt">'+esc(target.title)+'</div><textarea id="conclusion" rows="4" maxlength="180" placeholder="写下最终决定，最多 180 字"></textarea><p class="hint">只记录决定。如需执行，请另行安排下一步。</p>'+footer(btn('back','返回')+btn('record','确认拍板','check','gold')));break;
 case 'record':await write({op:'decision',file:target.file,version:target.version,text:$('conclusion').value},pendingKey);break;
 
 case 'arm':case 'disarm':await permit(el.dataset.act);break;
 case 'dispatch-check':await uxCheckTaskDispatch();break;
 case 'reload':await sync(true,{manual:true});signals();readMeter(true);break;
 case 'preset':preset(el);break;
 case 'pick':pickTasks();break;
 case 'pickall':{const boxes=[...modal.querySelectorAll('.picklist input')],checked=!boxes.every(c=>c.checked);boxes.forEach(c=>c.checked=checked);picked();break}
 case 'batch':reviewBatch(p);break;
 case 'batchyes':commitBatch();break;
 case 'pickback':{const files=new Set(picks.map(t=>t.file));pickTasks();modal.querySelectorAll('.picklist input').forEach(c=>c.checked=files.has(subset[+c.value].file));if($('picked'))picked();break}
 case 'close':uxCloseModalClean(false);break;
 case 'more':shown+=40;list();break;
 case 'give':give();break;
 case 'save':save();break;
 case 'commit':save($('owner').value);break;
 case 'task':detail(db.tasks[Number(p)]);break;
 case 'edit-prerequisites':
  openBox('设置前置任务',dependencyInput((target.prerequisites||[]).join(', '))+
   '<p class="hint">全部前置完成后才可接手。清空可移除前置。</p>'+
   footer(btn('back','返回')+btn('save-prerequisites','保存前置','check','gold')));break;
 case 'save-prerequisites':{
  const file=target.file;
  await write({op:'prerequisites',file,version:target.version,prerequisites:$('prerequisites').value},pendingKey);
  if(!modal.open)detail(db.tasks.find(t=>t.file===file),{fromBack:true});
  break;
 }
 case 'back':uxGoBack(false);break;
 case 'person':uxPushFrame();decisionPage=0;page='任务';project='';resetFilters();tab='全部';who=p;render();window.scrollTo(0,0);break;
 case 'tab':uxPushFrame();if(page==='备忘'&&p!=='想法')page='任务';tab=p;shown=40;render();break;
 case 'reset':uxPushFrame();resetFilters();render();break;
 case 'filter':openBox('筛选任务','<div class="fields">'+select('成员','people',['',...names()],who)+select('优先级','priority',['','P0','P1','P2','P3','P4'],pri)+'</div>'+footer(btn('clear','重置')+btn('apply','应用筛选','check','gold')));break;
 case 'apply':if(uxNavStack.length)uxNavStack[uxNavStack.length-1].pushedByModal=false;who=$('people').value;pri=$('priority').value;shown=40;uxCurrentModal=null;modal.close();render();break;
 case 'clear':if(uxNavStack.length)uxNavStack[uxNavStack.length-1].pushedByModal=false;resetFilters();uxCurrentModal=null;modal.close();render();break;
 case 'vault':vault();break;
 case 'settings':settings();break;
 case 'folder':try{await api({op:'folder',area:p})}catch(err){notify(err.message)}break;
 case 'add':if(names().includes($('memberName').value.trim()))return notify('该成员已在团队中');manage({op:'quota',who:$('memberName').value.trim(),quota:'满血'});break;
 case 'secretary':manage({op:'secretary',who:p});break;
 case 'assign':assign();break;
 case 'cancel':case 'archive':case 'finish':confirmTask(el.dataset.act);break;
 case 'confirm':if(p==='finish')revise({state:'已完成',text:$('memo').value});else write({op:p,file:target.file,version:target.version,text:$('memo').value},pendingKey);break;
 case 'update':revise({owner:$('owner').value,state:$('state').value,mode:$('mode').value,text:$('memo').value,...qgOverrideFields()});break;
 }
});
modal.addEventListener('change',e=>{if(e.target.id==='owner'||e.target.id==='state')qgRefreshDispatchAlert();const i=e.target.dataset.level;if(i!==undefined)manage({op:'quota',who:e.target.dataset.name||db.members[i].name,quota:e.target.value})});
modal.addEventListener('click',e=>{if(e.target===modal&&!busy){const b=modal.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)uxCloseModalClean(false)}});
modal.addEventListener('cancel',e=>{e.preventDefault();if(!busy)uxCloseModalClean(false)});
draft.oninput=()=>newKey=idKey();
draft.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&!busy){e.preventDefault();if(e.ctrlKey)give();else save()}};
$('search').oninput=e=>{if(!['任务','资料库','技能库','秘书简报','回执','备忘'].includes(page)){uxPushFrame();page='任务';tab='全部';project=''}q=e.target.value.trim().toLowerCase();shown=40;list()};
document.addEventListener('keydown',e=>{
 if(e.altKey&&e.key==='ArrowLeft'){e.preventDefault();uxGoBack(false);return}
 if(modal.open)return;
 if(e.ctrlKey&&e.key==='k'){e.preventDefault();$('search').focus();return}
 const tag=(document.activeElement?.tagName||'').toUpperCase();
 if(e.key==='Backspace'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!['INPUT','TEXTAREA','SELECT'].includes(tag)&&!document.activeElement?.isContentEditable){
  if(uxNavStack.length){e.preventDefault();uxGoBack(false)}
 }
});
document.querySelectorAll('[data-i]').forEach(el=>el.innerHTML=icon(el.dataset.i,19)+el.innerHTML);
window.addEventListener('online', () => uxCheckTaskDispatch());
render();date();sync(false);signals();readMeter();uxStartCheckTimer();setInterval(()=>{if(!document.hidden)readMeter()},301000);
