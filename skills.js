'use strict';
let skillSubView='矩阵', skillStateFilter='全部';

function skData(){
 return db.skills||{catalog:[],retired:[],members:[],roles:['秘书','工程开发','测试验收','文案设计','成员'],matrix:{},delegations:[],receipts:[],summary:{total_skills:0,aligned:0,sync_needed:0,runtime_unknown:0,not_installed:0,unverified:0,unable:0,independent:0,pending_delegations:0},guardrails:[],issues:[]}
}
function skBadgeClass(st){
 return ({
  '已对齐':'ok',
  '待同步':'warn',
  '已安装（运行时未知）':'info',
  '未安装':'muted',
  '未核实':'unknown',
  '无法安装':'bad',
  '本地独立版':'shield',
  '已完成':'ok',
  '待宿主执行':'warn',
  '部分完成':'info',
  '已阻塞':'shield',
  '已阻塞_独立版保护':'shield',
  '部分阻塞/失败':'bad',
  '校验失败':'bad',
  '已取消':'muted'
 })[st]||'muted';
}
function skShortSha(s){return s?s.slice(0,12):'待登记'}
function skShortTime(t){return t?t.slice(5,16).replace('-','/'):'尚未核实'}
function skPolicyText(s){
 const rules=Object.entries(s.role_rules||{}).map(([k,v])=>k+':'+v);
 return '默认'+esc(s.default_policy||'选装')+(rules.length?' · '+esc(rules.join(' / ')):'');
}
function skFilterMatch(cell){
 if(skillStateFilter==='全部')return true;
 if(skillStateFilter==='需处理')return ['待同步','未安装','未核实','本地独立版','无法安装','已安装（运行时未知）'].includes(cell.computed_state);
 return cell.computed_state===skillStateFilter;
}
function skSearchMatch(s){
 if(!q)return true;
 const hay=[s.skill_id,s.name,s.official_version,s.source_type,s.source_ref,s.pinned_commit,s.install_method,(s.required_permissions||[]).join(' '),s.changelog,s.legacy_ref,...Object.keys(s.role_rules||{})];
 return matchText(...hay);
}
function skCellHtml(member, skill, cell){
 const cls=skBadgeClass(cell.computed_state);
 const reqFlag=cell.required_missing?'<span class="sk-tag bad">必装缺口</span>':cell.policy==='必装'?'<span class="sk-tag req">必装</span>':'';
 const delFlag=cell.pending_delegation_id?'<span class="sk-tag warn">已委托</span>':'';
 const rtCls=(!cell.runtime_verified||cell.runtime_loaded_version==='未知')?'sk-unk':(cell.needs_reload?'sk-warn':'');
 return `<button class="sk-cell st-${cls}" data-act="sk-cell" data-param="${esc(member+'|'+skill.skill_id)}">
  <div class="sk-cell-top"><span class="sk-badge st-${cls}">${esc(cell.computed_state)}</span>${reqFlag}${delFlag}</div>
  <div class="sk-ver-line"><span>文件</span><b>${esc(cell.installed_file_version)}</b></div>
  <div class="sk-ver-line ${rtCls}"><span>运行</span><b>${esc(cell.runtime_loaded_version)}</b></div>
  <div class="sk-check-time">${cell.checked_at?'核对 '+esc(skShortTime(cell.checked_at)):'尚未核实'}</div>
 </button>`;
}

function skillsPage(){
 const sk=skData(), sum=sk.summary||{}, catalog=(sk.catalog||[]).filter(skSearchMatch);
 const members=sk.members||[];
 const stats=[
  ['正式 Skill', sum.total_skills||0, ''],
  ['三层已对齐', sum.aligned||0, 'ok'],
  ['待同步 / 待重载', sum.sync_needed||0, 'warn'],
  ['运行时未知', sum.runtime_unknown||0, 'info'],
  ['未安装 / 未核实', (sum.not_installed||0)+(sum.unverified||0), 'unknown'],
  ['独立版 / 无法安装', (sum.independent||0)+(sum.unable||0), 'shield'],
  ['待执行委托', sum.pending_delegations||0, 'warn']
 ];
 const headBar=`
  <div class="sk-summary">${stats.map(([l,n,c])=>`<div class="sk-stat ${c}"><b>${n}</b><span>${esc(l)}</span></div>`).join('')}</div>
  <div class="sk-guard">${icon('shield',17)}<span><strong>安全基线：</strong>仅维护公司正式清单与真实状态回执；区分「正式目标 / 已安装文件 / 运行时加载」三层版本（未核实一律标未知）；禁止默认全装或强行加载，禁止覆盖未保存本地独立版，保留旧版回退。</span></div>
  <div class="flex wrap sk-toolbar">
   <div class="tools">
    ${btn('sk-new','新增正式 Skill','plus','gold')}
    ${btn('sk-del-member','按成员委托同步','send')}
    ${btn('sk-del-skill','按 Skill 委托同步','layers')}
    ${btn('sk-onboard','新 AI 按需接入','team')}
    ${btn('folder','打开技能库目录','folder','',sk.area||'10_技能版本库')}
   </div>
  </div>
  <div class="tabs sk-subtabs">
   ${['矩阵','清单','委托与回执'].map(v=>btn('sk-sub',v==='矩阵'?'成员状态矩阵':v==='清单'?'正式 Skill 清单 ('+catalog.length+')':'同步委托与回执 ('+(sk.delegations||[]).length+')','',skillSubView===v?'active':'',v)).join('')}
  </div>`;

 if(skillSubView==='矩阵'){
  const stateOpts=['全部','需处理','待同步','已安装（运行时未知）','未安装','未核实','本地独立版','无法安装','已对齐'];
  const filterRow=`<div class="tools sk-filters">${stateOpts.map(s=>btn('sk-filter',s,'',skillStateFilter===s?'active':'',s)).join('')}</div>`;
  if(!catalog.length)return headBar+filterRow+`<section class="panel">${empty('共享库中尚未登记正式 Skill。点击上方「新增正式 Skill」建立统一版本清单。')}</section>`;
  const rows=catalog.filter(s=>members.some(m=>skFilterMatch(sk.matrix?.[m.name]?.[s.skill_id]||{computed_state:'未核实'})));
  if(!rows.length)return headBar+filterRow+`<section class="panel">${empty('当前筛选条件下没有匹配的 Skill 状态项。')}</section>`;
  const deskTable=`<div class="sk-table-wrap"><table class="sk-table"><thead><tr>
   <th class="sk-col-skill">公司正式 Skill（目标版本）</th>
   ${members.map(m=>`<th><div class="sk-th-member">${person(m.name)}<small>${esc(m.role)}</small><button class="link sk-mini" data-act="sk-del-member" data-param="${esc(m.name)}">按成员委托</button></div></th>`).join('')}
  </tr></thead><tbody>${rows.map(s=>`<tr>
   <td class="sk-skill-meta">
    <div class="sk-skill-title"><strong>${esc(s.name)}</strong><code>${esc(s.skill_id)}</code></div>
    <div class="sk-meta-line"><span class="sk-ver-pill">目标 v${esc(s.official_version)}</span><code>SHA ${esc(skShortSha(s.content_sha256))}</code></div>
    <div class="sk-meta-sub">${skPolicyText(s)}</div>
    <div class="sk-meta-acts">
     <button class="link" data-act="sk-del-skill" data-param="${esc(s.skill_id)}">按 Skill 委托</button>
     <button class="link" data-act="sk-edit" data-param="${esc(s.skill_id)}">编辑/发新版</button>
    </div>
   </td>
   ${members.map(m=>{
    const cell=sk.matrix?.[m.name]?.[s.skill_id];
    if(!cell||!skFilterMatch(cell))return '<td class="sk-td-dim"><span class="sk-muted-dash">—</span></td>';
    return `<td>${skCellHtml(m.name,s,cell)}</td>`;
   }).join('')}
  </tr>`).join('')}</tbody></table></div>`;

  const mobileCards=`<div class="sk-mobile-list">${rows.map(s=>`<article class="panel sk-mobile-card">
   <div class="flex wrap"><div><strong>${esc(s.name)}</strong> <code>${esc(s.skill_id)}</code><div class="sk-meta-line"><span class="sk-ver-pill">目标 v${esc(s.official_version)}</span><code>SHA ${esc(skShortSha(s.content_sha256))}</code></div></div>
   <div class="tools">${btn('sk-del-skill','委托','','',s.skill_id)}${btn('sk-edit','编辑','','',s.skill_id)}</div></div>
   <div class="sk-meta-sub">${skPolicyText(s)}</div>
   <div class="sk-mobile-cells">${members.map(m=>{
    const cell=sk.matrix?.[m.name]?.[s.skill_id];
    if(!cell||!skFilterMatch(cell))return '';
    return `<div class="sk-mobile-row"><div class="sk-mobile-who">${person(m.name)}<small>${esc(m.role)}</small></div>${skCellHtml(m.name,s,cell)}</div>`;
   }).join('')}</div>
  </article>`).join('')}</div>`;
  return headBar+filterRow+deskTable+mobileCards;
 }

 if(skillSubView==='清单'){
  const cards=catalog.map(s=>`<article class="panel sk-cat-card">
   <div class="flex wrap">
    <div><div class="sk-skill-title"><strong>${esc(s.name)}</strong><code>${esc(s.skill_id)}</code></div><small>更新于 ${esc(skShortTime(s.updated_at))} · 共 ${s.release_count} 个正式发布版本</small></div>
    <span class="sk-ver-pill big">正式版 v${esc(s.official_version)}</span>
   </div>
   <dl class="sk-dl">
    <div><dt>授权源</dt><dd>${esc(s.source_type)} · <code>${esc(s.source_ref)}</code></dd></div>
    <div><dt>固定提交 / 内容校验</dt><dd><code>${esc(s.pinned_commit||'未填')}</code> · <code>SHA256: ${esc(skShortSha(s.content_sha256))}</code></dd></div>
    <div><dt>安装方式 / 必要权限</dt><dd>${esc(s.install_method)} · ${esc((s.required_permissions||[]).join('、')||'无特殊权限')}</dd></div>
    <div><dt>岗位必装 / 选装</dt><dd>${skPolicyText(s)}</dd></div>
    ${s.legacy_ref?`<div><dt>去重与历史说明</dt><dd>${esc(s.legacy_ref)}</dd></div>`:''}
    ${s.changelog?`<div><dt>版本说明</dt><dd>${esc(s.changelog)}</dd></div>`:''}
   </dl>
   <div class="tools">
    ${btn('sk-del-skill','按此 Skill 委托同步','send','gold',s.skill_id)}
    ${btn('sk-edit','发布新版本 / 编辑','edit','',s.skill_id)}
    ${btn('sk-retire','下架（保留历史）','archive','',s.skill_id)}
   </div>
   ${(s.releases||[]).length>1?`<details><summary>历史正式版本链（${s.releases.length} 版 · 可回退）</summary>${s.releases.map(r=>`<div class="sk-rel-item"><b>v${esc(r.version)}</b> <code>${esc(r.pinned_commit||'—')}</code> <code>${esc(skShortSha(r.content_sha256))}</code> <small>${esc(skShortTime(r.updated_at))}</small><p>${esc(r.changelog||'无变更说明')}</p></div>`).join('')}</details>`:''}
  </article>`).join('');
  const retired=(sk.retired||[]).length?`${hdr('已下架 Skill（保留可追溯）')}<div class="panel">${sk.retired.map(s=>`<p><code>${esc(s.skill_id)}</code> · ${esc(s.name)}（末版 v${esc(s.official_version)}）— ${esc(s.retired_reason)}</p>`).join('')}</div>`:'';
  return headBar+`<div class="grid sk-cat-grid">${cards||empty('暂无正式登记 Skill')}</div>`+retired;
 }

 // 委托与回执视图
 const dels=(sk.delegations||[]).filter(d=>!q||matchText(d.delegation_id,d.note,d.status,(d.target_members||[]).join(' '),(d.skill_ids||[]).join(' ')));
 const recs=(sk.receipts||[]).filter(r=>!q||matchText(r.delegation_id,r.member,r.skill_id,r.outcome,r.detail));
 const scopeMap={by_member:'按成员委托',by_skill:'按 Skill 委托',single:'单点委托',onboarding:'新 AI 按需接入',rollback:'旧版回退委托'};
 const actMap={sync:'同步更新',verify:'只读核验',rollback:'旧版回退'};
 const delHtml=dels.map(d=>`<article class="panel sk-del-card">
  <div class="flex wrap">
   <div><strong>${esc(d.delegation_id)}</strong> <span class="sk-tag">${esc(scopeMap[d.scope]||d.scope)}</span> <span class="sk-tag">${esc(actMap[d.action]||d.action)}</span></div>
   <span class="sk-badge st-${skBadgeClass(d.status)}">${esc(d.status)}</span>
  </div>
  <p class="sk-del-meta">目标成员：${(d.target_members||[]).map(person).join(' ')} ｜ 显式 Skill：${(d.skill_ids||[]).map(sid=>`<code>${esc(sid)} v${esc(d.target_versions?.[sid]?.version||'?')}</code>`).join(' ')}</p>
  <small>发起：${esc(d.created_by)} · ${esc(skShortTime(d.time))} · 完成 ${d.done_pairs}/${d.total_pairs}${d.blocked_pairs?' · 独立版保护阻塞 '+d.blocked_pairs:''}${d.failed_pairs?' · 失败 '+d.failed_pairs:''}</small>
  ${d.note?`<div class="excerpt">${esc(d.note)}</div>`:''}
  <div class="tools">
   ${['待宿主执行','部分完成'].includes(d.status)?btn('sk-cancel-del','取消未执行委托','stop','danger',d.delegation_id):''}
  </div>
 </article>`).join('');
 const recHtml=recs.map(r=>`<div class="sk-rec-row">
  <div class="flex wrap"><div><span class="sk-badge st-${skBadgeClass(r.outcome)}">${esc(r.outcome)}</span> <strong>${esc(r.member)}</strong> · <code>${esc(r.skill_id)}</code> <small>${esc(r.delegation_id)}</small></div><time>${esc(skShortTime(r.time))}</time></div>
  <div class="sk-rec-sub">文件：<code>${esc(r.installed_file_version||'—')}</code>（SHA <code>${esc(skShortSha(r.installed_file_sha256))}</code>）｜ 运行时：<code>${esc(r.runtime_loaded_version||'未知')}</code> ｜ 源校验：${r.source_verified?'通过':'未通过/跳过'} ｜ 回读校验：${r.readback_verified?'通过':'未通过/跳过'}${r.backup_path?' ｜ 旧版备份：<code>'+esc(r.backup_path)+'</code>':''}</div>
  ${r.detail?`<p>${esc(r.detail)}</p>`:''}
 </div>`).join('');
 return headBar+hdr('同步委托单',btn('sk-del-member','新建委托','send'))+(delHtml||`<section class="panel">${empty('尚无同步委托记录。可按成员、按 Skill 或为新 AI 发起按需同步委托。')}</section>`)+hdr('宿主真实回执流水')+(recHtml?`<section class="panel">${recHtml}</section>`:`<section class="panel">${empty('尚无宿主回执。各宿主执行 skills_cli.py 后将自动追加真实回执。')}</section>`);
}

function openSkillCell(member, skillId){
 const sk=skData();
 const s=(sk.catalog||[]).find(x=>x.skill_id===skillId);
 const cell=sk.matrix?.[member]?.[skillId];
 if(!s||!cell)return;
 const cls=skBadgeClass(cell.computed_state);
 const prevReleases=(s.releases||[]).filter(r=>r.version!==s.official_version);
 openBox(`${member} · ${s.name}`,`
  <div class="flex wrap"><div>${person(member)} <code class="sk-inline-code">${esc(s.skill_id)}</code></div><span class="sk-badge st-${cls}">${esc(cell.computed_state)}</span></div>
  <p class="sk-cell-lead">${esc(cell.detail_label)}</p>
  <div class="sk-layers">
   <div class="sk-layer"><small>① 正式目标版本</small><strong>v${esc(s.official_version)}</strong><code>提交 ${esc(s.pinned_commit||'—')}</code><code>SHA ${esc(skShortSha(s.content_sha256))}</code></div>
   <div class="sk-layer"><small>② 已安装文件版本</small><strong>${esc(cell.installed_file_version)}</strong><code>SHA ${esc(cell.installed_file_sha256?cell.installed_file_sha256.slice(0,12):'未知')}</code><span>${esc(cell.installed_path||'路径未登记')}</span></div>
   <div class="sk-layer"><small>③ 运行时实际加载</small><strong>${esc(cell.runtime_loaded_version)}</strong><span>${cell.runtime_verified?'已由宿主真实核实':'未核实 · 如实标未知（不强行加载）'}</span></div>
  </div>
  ${cell.local_independent?'<div class="sk-guard warn">检测到未入库的本地独立版本！系统已强制锁定防覆盖，宿主执行同步委托时将拒绝覆盖并保留原文件。</div>':''}
  ${cell.computed_state==='无法安装'?`<div class="sk-guard bad">无法安装原因：${esc(cell.unable_reason||'未注明')}</div>`:''}
  <dl class="sk-dl">
   <div><dt>岗位策略</dt><dd>${esc(cell.policy)}（最后核对：${esc(cell.checked_at||'尚未核实')}）</dd></div>
   <div><dt>授权源与安装方式</dt><dd>${esc(s.source_type)} · <code>${esc(s.source_ref)}</code>（${esc(s.install_method)}）</dd></div>
   <div><dt>必要权限</dt><dd>${esc((s.required_permissions||[]).join('、')||'无特殊权限')}</dd></div>
   <div><dt>旧版备份与回退</dt><dd>${cell.has_backup?`已保留旧版 ${esc(cell.backup_version)}（<code>${esc(cell.backup_ref)}</code>）`:'尚无宿主旧版备份记录'}</dd></div>
   ${cell.evidence?`<div><dt>最近核验依据</dt><dd>${esc(cell.evidence)}</dd></div>`:''}
  </dl>
  ${footer(
   btn('sk-single-sync',cell.local_independent?'发起核验委托（独立版禁覆）':'发起单点同步委托','send','gold',member+'|'+s.skill_id+'|'+(cell.local_independent?'verify':'sync'))+
   btn('sk-single-sync','仅委托只读核验','refresh','',member+'|'+s.skill_id+'|verify')+
   (prevReleases.length||cell.has_backup?btn('sk-rollback-dlg','委托回退旧版','undo','',member+'|'+s.skill_id):'')+
   btn('sk-report-dlg','登记核验状态','edit','',member+'|'+s.skill_id)
  )}
  <h4>该成员此 Skill 核验历史（${(cell.history||[]).length}）</h4>
  ${(cell.history||[]).map(h=>`<div class="sk-rel-item"><b>${esc(h.declared_status)}</b> · 文件 <code>${esc(h.installed_file_version||'未知')}</code> · 运行 <code>${esc(h.runtime_loaded_version||'未知')}</code> <small>${esc(skShortTime(h.checked_at||h.time))}</small><p>${esc(h.evidence||h.unable_reason||'—')}</p></div>`).join('')||empty('暂无历史核验记录')}
 `,true);
}

function openSkillForm(skillId=''){
 const sk=skData(), cur=skillId?(sk.catalog||[]).find(x=>x.skill_id===skillId):null;
 const roleStr=cur?Object.entries(cur.role_rules||{}).map(([k,v])=>k+':'+v).join(', '):'秘书:必装, 工程开发:选装';
 openBox(cur?`发布新版本 / 编辑 · ${cur.name}`:'新增公司正式 Skill',`
  <p class="hint">只追加发布新记录，保留历史版本链用于回退与独立版校验。默认策略严禁全量强装。</p>
  <div class="fields">
   <label>技能 ID（唯一英文标识）<input id="skId" maxlength="64" value="${esc(cur?.skill_id||'')}" ${cur?'readonly':''} placeholder="例如 xiaosu-task-board"></label>
   <label>显示名称<input id="skName" maxlength="60" value="${esc(cur?.name||'')}" placeholder="例如 我的协作技能"></label>
  </div>
  <div class="fields">
   <label>正式目标版本<input id="skVer" maxlength="40" value="${esc(cur?.official_version||'')}" placeholder="例如 2.0.0"></label>
   <label>固定提交 / 发布标签<input id="skCommit" maxlength="80" value="${esc(cur?.pinned_commit||'')}" placeholder="例如 v1.0.0 或 commit SHA"></label>
  </div>
  <div class="fields">
   <label>授权源类型<select id="skSrcType">${opt(['共享网盘','Git仓库','本地授权包','手工核对'],cur?.source_type||'共享网盘')}</select></label>
   <label>安装方式<select id="skMethod">${opt(['按需目录同步','只读网盘引用','宿主导入命令','手工核对'],cur?.install_method||'按需目录同步')}</select></label>
  </div>
  <label>原仓或授权源路径 / URL<input id="skSrcRef" maxlength="300" value="${esc(cur?.source_ref||'')}" placeholder="例如 00_AI会议室/共享Skill/example-skill"></label>
  <label>内容校验 SHA-256（64位小写十六进制，可留空标待登记）<input id="skSha" maxlength="64" value="${esc(cur?.content_sha256||'')}" placeholder="通过 skills_cli.py hash 计算"></label>
  <div class="fields">
   <label>默认策略（非全装）<select id="skDefPol">${opt(['选装','必装','禁用'],cur?.default_policy||'选装')}</select></label>
   <label>必要权限（逗号分隔）<input id="skPerms" maxlength="200" value="${esc((cur?.required_permissions||[]).join(', '))}" placeholder="本地技能目录读写, 共享网盘只读"></label>
  </div>
  <label>按岗位必装 / 选装规则（格式：岗位:必装, 岗位:选装）<input id="skRoles" maxlength="240" value="${esc(roleStr)}" placeholder="秘书:必装, 工程开发:必装, 成员:选装"></label>
  <label>去重与兼容说明（选填）<input id="skLegacy" maxlength="120" value="${esc(cur?.legacy_ref||'')}" placeholder="例如 兼容旧版目录或替换说明"></label>
  <label>版本变更说明<textarea id="skLog" rows="2" maxlength="800" placeholder="说明本次正式版改动与注意事项">${esc(cur?.changelog||'')}</textarea></label>
  ${footer(btn('close','取消')+btn('sk-save-skill',cur?'发布新正式记录':'登记正式 Skill','check','gold'))}
 `,true);
}

function renderMemberSkillChecks(member){
 const sk=skData();
 return (sk.catalog||[]).map(s=>{
  const cell=sk.matrix?.[member]?.[s.skill_id]||{computed_state:'未核实',policy:'选装',installed_file_version:'未知'};
  const warn=cell.local_independent?'（本地独立版受保护，宿主将拒绝覆盖）':cell.computed_state==='无法安装'?'（该成员当前标无法安装）':'';
  return `<label class="sk-pick-item"><input type="checkbox" name="skPick" value="${esc(s.skill_id)}" data-req="${cell.policy==='必装'&&['未安装','待同步','未核实'].includes(cell.computed_state)?'1':'0'}"><span><small>${esc(s.skill_id)} · 目标 v${esc(s.official_version)} · ${esc(cell.policy)} · 当前 ${esc(cell.computed_state)}</small>${esc(s.name)} ${warn?'<em class="danger">'+esc(warn)+'</em>':''}</span></label>`;
 }).join('')||empty('暂无正式 Skill');
}

function openDelegateByMember(presetMember=''){
 const sk=skData(), members=sk.members||[];
 if(!members.length||!(sk.catalog||[]).length)return notify('请先登记成员和正式 Skill');
 const cur=presetMember&&members.some(m=>m.name===presetMember)?presetMember:members[0].name;
 openBox('按成员发起 Skill 同步委托',`
  <p class="hint">禁止默认安装全部 Skill。请明确勾选本次仅需同步的 Skill，宿主将按授权源安装、保留旧版备份并回读校验。</p>
  <div class="fields">
   <label>目标成员<select id="skDelMember">${members.map(m=>`<option value="${esc(m.name)}" ${m.name===cur?'selected':''}>${esc(m.name)}（${esc(m.role)}）</option>`).join('')}</select></label>
   <label>委托动作<select id="skDelAction"><option value="sync">按授权源同步安装/更新</option><option value="verify">仅只读核验状态</option></select></label>
  </div>
  <div class="flex"><small>显式勾选要委托的 Skill（默认不勾选）</small><button class="link" data-act="sk-pick-req">仅勾选本岗位必装缺口</button></div>
  <div id="skMemberPickList" class="sk-picklist">${renderMemberSkillChecks(cur)}</div>
  <textarea id="skDelNote" rows="2" maxlength="600" placeholder="补充说明（选填），例如：请从共享网盘授权源更新并回读校验，不要强行重载运行中会话。"></textarea>
  ${footer(btn('close','取消')+btn('sk-submit-del','写入同步委托','send','gold','by_member'))}
 `);
}

function renderSkillMemberChecks(skillId){
 const sk=skData();
 return (sk.members||[]).map(m=>{
  const cell=sk.matrix?.[m.name]?.[skillId]||{computed_state:'未核实',policy:'选装',installed_file_version:'未知'};
  const warn=cell.local_independent?'（本地独立版受保护）':cell.computed_state==='无法安装'?'（标无法安装）':'';
  return `<label class="sk-pick-item"><input type="checkbox" name="skMemPick" value="${esc(m.name)}"><span><small>${esc(m.role)} · ${esc(cell.policy)} · 当前 ${esc(cell.computed_state)}（文件 ${esc(cell.installed_file_version)}）</small>${esc(m.name)} ${warn?'<em class="danger">'+esc(warn)+'</em>':''}</span></label>`;
 }).join('')||empty('暂无团队成员');
}

function openDelegateBySkill(presetSkill=''){
 const sk=skData(), cat=sk.catalog||[];
 if(!cat.length||!(sk.members||[]).length)return notify('请先登记正式 Skill 和成员');
 const cur=presetSkill&&cat.some(s=>s.skill_id===presetSkill)?presetSkill:cat[0].skill_id;
 openBox('按 Skill 发起成员同步委托',`
  <p class="hint">按单个正式 Skill 选择需要同步的目标成员。各宿主仅处理写明自己的委托，不强制全员安装。</p>
  <div class="fields">
   <label>目标正式 Skill<select id="skDelSkill">${cat.map(s=>`<option value="${esc(s.skill_id)}" ${s.skill_id===cur?'selected':''}>${esc(s.name)}（${esc(s.skill_id)} v${esc(s.official_version)}）</option>`).join('')}</select></label>
   <label>委托动作<select id="skDelAction"><option value="sync">按授权源同步安装/更新</option><option value="verify">仅只读核验状态</option></select></label>
  </div>
  <div id="skSkillPickList" class="sk-picklist">${renderSkillMemberChecks(cur)}</div>
  <textarea id="skDelNote" rows="2" maxlength="600" placeholder="补充说明（选填）"></textarea>
  ${footer(btn('close','取消')+btn('sk-submit-del','写入同步委托','send','gold','by_skill'))}
 `);
}

function openRollbackModal(member, skillId){
 const sk=skData(), s=(sk.catalog||[]).find(x=>x.skill_id===skillId);
 const cell=sk.matrix?.[member]?.[skillId];
 if(!s)return;
 const rels=s.releases||[];
 openBox(`委托回退旧版 · ${member} / ${s.name}`,`
  <p class="hint">选择目标历史正式版发起回退委托。宿主执行回退前仍会校验本地是否有未保存独立修改，避免覆盖独立版本。</p>
  <div class="excerpt">当前正式版：v${esc(s.official_version)} ｜ 该成员已安装文件：${esc(cell?.installed_file_version||'未知')}${cell?.has_backup?' ｜ 宿主已有本地备份 v'+esc(cell.backup_version):''}</div>
  <label>回退目标版本<select id="skRbVer">${rels.map(r=>`<option value="${esc(r.version)}">v${esc(r.version)}（${esc(r.pinned_commit||'无提交号')} · SHA ${esc(skShortSha(r.content_sha256))}）</option>`).join('')}</select></label>
  <textarea id="skRbNote" rows="2" maxlength="600" placeholder="说明回退原因（选填）"></textarea>
  ${footer(btn('sk-cell','返回详情','','',member+'|'+skillId)+btn('sk-submit-rb','写入回退委托','undo','gold',member+'|'+skillId))}
 `);
}

function openReportModal(member, skillId){
 const sk=skData(), s=(sk.catalog||[]).find(x=>x.skill_id===skillId);
 const cell=sk.matrix?.[member]?.[skillId]||{};
 if(!s)return;
 openBox(`登记核验状态 · ${member} / ${s.name}`,`
  <p class="hint">请如实记录三层版本。无法核实运行时实际加载版本时，保持「已真实核实运行时版本」关闭，系统会自动标为「未知」。</p>
  <div class="fields">
   <label>真实核验状态<select id="skRepState">${opt(['已安装','未安装','未核实','无法安装'],cell.declared_status||'未核实')}</select></label>
   <label>宿主标识<input id="skRepHost" maxlength="64" value="${esc(cell.host_id||'')}" placeholder="例如 antigravity-local / web-readonly"></label>
  </div>
  <div class="fields">
   <label>已安装文件版本<input id="skRepFileVer" maxlength="40" value="${esc(cell.installed_file_version==='未安装'?'':cell.installed_file_version||'')}" placeholder="例如 2.0.0 或 未知"></label>
   <label>已安装文件 SHA-256（选填）<input id="skRepSha" maxlength="64" value="${esc(cell.installed_file_sha256||'')}" placeholder="64位小写十六进制"></label>
  </div>
  <label>已安装文件路径（选填）<input id="skRepPath" maxlength="240" value="${esc(cell.installed_path||'')}" placeholder="例如 ~/.gemini/config/skills/..."></label>
  <div class="fields">
   <label>运行时实际加载版本<input id="skRepRtVer" maxlength="40" value="${esc(cell.runtime_verified?cell.runtime_loaded_version:'未知')}" placeholder="未知"></label>
   <label class="sk-checkline"><input type="checkbox" id="skRepRtOk" ${cell.runtime_verified?'checked':''}> 已真实核实运行时加载版本</label>
  </div>
  <label class="sk-checkline"><input type="checkbox" id="skRepLocal" ${cell.local_independent?'checked':''}> 本地存在未保存的独立修改版本（开启防覆盖保护）</label>
  <label>无法安装原因（仅状态为「无法安装」时必填）<input id="skRepUnable" maxlength="300" value="${esc(cell.unable_reason||'')}" placeholder="例如 网页端无本地磁盘写权限"></label>
  <label>核验依据<textarea id="skRepEv" rows="2" maxlength="600" placeholder="例如 本地目录回读 SHA-256 一致；当前会话未重启故运行时标未知">${esc(cell.evidence||'')}</textarea></label>
  ${footer(btn('sk-cell','返回详情','','',member+'|'+skillId)+btn('sk-submit-rep','写入真实状态回执','check','gold',member+'|'+skillId))}
 `,true);
}

function renderOnboardList(whoName, roleName){
 const sk=skData();
 const req=[], optList=[], dis=[];
 for(const s of (sk.catalog||[])){
  const pol=(s.role_rules||{})[roleName]||(s.role_rules||{})['默认']||s.default_policy||'选装';
  if(pol==='必装')req.push(s);else if(pol==='禁用')dis.push(s);else optList.push(s);
 }
 const itemHtml=(s,checked)=>`<label class="sk-pick-item"><input type="checkbox" name="skOnboardPick" value="${esc(s.skill_id)}" ${checked?'checked':''}><span><small>${esc(s.skill_id)} · v${esc(s.official_version)} · ${esc(s.install_method)} · 权限：${esc((s.required_permissions||[]).join('、')||'无')}</small>${esc(s.name)}</span></label>`;
 const cmd=`py -B -X utf8 skills_cli.py onboarding --who "${whoName}" --role "${roleName}"`;
 return `<h4>本岗位必装（${req.length} 项 · 推荐按需勾选）</h4><div class="sk-picklist">${req.map(s=>itemHtml(s,true)).join('')||empty('此岗位无必装 Skill')}</div>
  <h4>本岗位选装（${optList.length} 项 · 默认不勾选，按需自选）</h4><div class="sk-picklist">${optList.map(s=>itemHtml(s,false)).join('')||empty('无选装 Skill')}</div>
  ${dis.length?`<h4>本岗位不建议/禁用（${dis.length} 项）</h4><p><small>${dis.map(s=>esc(s.skill_id)).join('、')}</small></p>`:''}
  <h4>新 AI 本地只读拉取命令（零外部服务）</h4><div class="pre">${esc(cmd)}</div>`;
}

function openOnboardingModal(){
 const sk=skData(), members=sk.members||[], roles=sk.roles||['成员'];
 const curWho=members[0]?.name||'新AI', curRole=members[0]?.role||'成员';
 openBox('新 AI 接入 · 按岗位读取统一 Skill 清单',`
  <p class="hint">新 AI 加入团队时，读取共享网盘统一正式清单，仅按岗位选择必装和所需选装 Skill，绝不默认安装全部 Skill。</p>
  <div class="fields">
   <label>已登记成员（或先在设置中添加）<select id="skOnWho">${members.map(m=>`<option value="${esc(m.name)}" data-role="${esc(m.role)}">${esc(m.name)}（${esc(m.role)}）</option>`).join('')}</select></label>
   <label>按岗位预览清单<select id="skOnRole">${opt(roles,curRole)}</select></label>
  </div>
  <div id="skOnboardBody">${renderOnboardList(curWho,curRole)}</div>
  ${footer(btn('close','关闭')+btn('sk-submit-onboard','为所选成员生成按需接入委托','send','gold'))}
 `,true);
}

async function skillWrite(payload){
 return write({op:'skills',...payload},pendingKey);
}

async function handleSkillAction(act, p, el){
 switch(act){
  case 'sk-sub': skillSubView=p; render(); return true;
  case 'sk-filter': skillStateFilter=p; render(); return true;
  case 'sk-cell':{ const [m,sid]=p.split('|'); openSkillCell(m,sid); return true; }
  case 'sk-new': openSkillForm(''); return true;
  case 'sk-edit': openSkillForm(p); return true;
  case 'sk-del-member': openDelegateByMember(p); return true;
  case 'sk-del-skill': openDelegateBySkill(p); return true;
  case 'sk-onboard': openOnboardingModal(); return true;
  case 'sk-rollback-dlg':{ const [m,sid]=p.split('|'); openRollbackModal(m,sid); return true; }
  case 'sk-report-dlg':{ const [m,sid]=p.split('|'); openReportModal(m,sid); return true; }
  case 'sk-pick-req':{
   const boxes=[...modal.querySelectorAll('input[name=skPick]')];
   boxes.forEach(c=>{c.checked=c.dataset.req==='1'});
   return true;
  }
  case 'sk-save-skill':{
   await skillWrite({
    action:'upsert_skill',
    skill_id:$('skId').value,
    name:$('skName').value,
    official_version:$('skVer').value,
    pinned_commit:$('skCommit').value,
    source_type:$('skSrcType').value,
    install_method:$('skMethod').value,
    source_ref:$('skSrcRef').value,
    content_sha256:$('skSha').value,
    default_policy:$('skDefPol').value,
    required_permissions:$('skPerms').value,
    role_rules:$('skRoles').value,
    legacy_ref:$('skLegacy').value,
    changelog:$('skLog').value
   });
   return true;
  }
  case 'sk-retire':{
   if(confirm('下架此 Skill？历史发布记录和成员核验记录将完整保留。')){
    pendingKey=idKey();
    await skillWrite({action:'retire_skill',skill_id:p,reason:'主人在技能库手动下架'});
   }
   return true;
  }
  case 'sk-single-sync':{
   const [m,sid,dact]=p.split('|');
   await skillWrite({
    action:'delegate',
    scope:'single',
    delegate_action:dact||'sync',
    target_members:[m],
    skill_ids:[sid],
    note:dact==='verify'?'请宿主只读核验本地文件与运行时状态并写真实回执':'请宿主按已授权源同步、保留旧版备份并回读校验，禁止覆盖本地独立版'
   });
   return true;
  }
  case 'sk-submit-del':{
   const scope=p;
   const dact=$('skDelAction').value;
   const note=$('skDelNote').value;
   let members=[], skills=[];
   if(scope==='by_member'){
    members=[$('skDelMember').value];
    skills=[...modal.querySelectorAll('input[name=skPick]:checked')].map(x=>x.value);
   }else{
    skills=[$('skDelSkill').value];
    members=[...modal.querySelectorAll('input[name=skMemPick]:checked')].map(x=>x.value);
   }
   if(!skills.length||!members.length){ notify('请至少显式勾选一项成员和 Skill'); return true; }
   await skillWrite({action:'delegate',scope,delegate_action:dact,target_members:members,skill_ids:skills,note});
   return true;
  }
  case 'sk-submit-rb':{
   const [m,sid]=p.split('|'), ver=$('skRbVer').value;
   await skillWrite({
    action:'delegate',
    scope:'rollback',
    delegate_action:'rollback',
    target_members:[m],
    skill_ids:[sid],
    target_versions:{[sid]:{version:ver}},
    note:$('skRbNote').value||('回退至历史正式版 v'+ver)
   });
   return true;
  }
  case 'sk-submit-rep':{
   const [m,sid]=p.split('|');
   const rtOk=$('skRepRtOk').checked;
   await skillWrite({
    action:'report_status',
    member:m,
    skill_id:sid,
    host_id:$('skRepHost').value,
    declared_status:$('skRepState').value,
    installed_file_version:$('skRepFileVer').value,
    installed_file_sha256:$('skRepSha').value,
    installed_path:$('skRepPath').value,
    runtime_loaded_version:rtOk?$('skRepRtVer').value:'未知',
    runtime_verified:rtOk,
    local_modified:$('skRepLocal').checked,
    unable_reason:$('skRepUnable').value,
    evidence:$('skRepEv').value
   });
   return true;
  }
  case 'sk-submit-onboard':{
   const whoName=$('skOnWho').value;
   const pickedSkills=[...modal.querySelectorAll('input[name=skOnboardPick]:checked')].map(x=>x.value);
   if(!pickedSkills.length){ notify('请至少勾选一项要按需安装的 Skill'); return true; }
   await skillWrite({
    action:'delegate',
    scope:'onboarding',
    delegate_action:'sync',
    target_members:[whoName],
    skill_ids:pickedSkills,
    note:'新 AI 按岗位清单按需接入安装（仅限勾选的 '+pickedSkills.length+' 项，禁止全装与强行加载）'
   });
   return true;
  }
  case 'sk-cancel-del':{
   if(confirm('取消这条尚未完成的同步委托？历史委托单会保留。')){
    pendingKey=idKey();
    await skillWrite({action:'cancel_delegation',delegation_id:p,reason:'主人在白板取消未执行委托'});
   }
   return true;
  }
 }
 return false;
}

document.addEventListener('change',e=>{
 if(e.target.id==='skDelMember'&&$('skMemberPickList'))$('skMemberPickList').innerHTML=renderMemberSkillChecks(e.target.value);
 if(e.target.id==='skDelSkill'&&$('skSkillPickList'))$('skSkillPickList').innerHTML=renderSkillMemberChecks(e.target.value);
 if((e.target.id==='skOnWho'||e.target.id==='skOnRole')&&$('skOnboardBody')){
  if(e.target.id==='skOnWho'){
   const optEl=e.target.selectedOptions[0];
   if(optEl?.dataset.role)$('skOnRole').value=optEl.dataset.role;
  }
  $('skOnboardBody').innerHTML=renderOnboardList($('skOnWho').value,$('skOnRole').value);
 }
});
