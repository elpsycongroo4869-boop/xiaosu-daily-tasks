'use strict';

// 刷新反馈、接力当前节点、简报已阅/历史、接手回执验真与显著状态、每分钟轻量检查与红点、逐级返回与位置保持
const UX_CHECK_DEFAULT_MS = 60000;

let uxSelectedTaskFile = '';
let uxBulletinTab = '未读'; // '未读' | '历史'
let uxHistRange = 'all';    // 'all' | 'today' | '7d' | '30d'
let uxHistWho = '';
let uxHistTid = '';
let uxExpandedBulletins = new Set();

let uxCheckPaused = false;
let uxCheckTimer = null;
let uxChecking = false;
let uxPendingDigest = null;
let uxSeenState = null;

let uxSync = {
  status: 'idle', // 'idle' | 'loading' | 'updated' | 'unchanged' | 'error' | 'pending'
  lastSuccessAt: '',
  lastCheckedAt: '',
  errorMsg: '',
  pendingCount: 0,
};

let uxNavStack = [];
let uxCurrentModal = null;
let uxModalInitialInputs = new Map();
let uxPendingBackForce = false;

function uxShortClock(v) {
  if (!v) return new Date().toTimeString().slice(0, 8);
  const m = String(v).match(/(\d{2}:\d{2}:\d{2})/);
  if (m) return m[1];
  const m2 = String(v).match(/(\d{2}:\d{2})/);
  return m2 ? m2[1] : String(v).slice(-8);
}

// ---------- Refresh feedback ----------
function uxSetSync(patch) {
  uxSync = { ...uxSync, ...patch };
  uxUpdateSyncBar();
}

function uxUpdateSyncBar() {
  const pill = $('sync');
  const btnEl = $('refreshBtn');
  const dotEl = $('refreshDot');
  const toggleEl = $('checkToggle');
  if (btnEl) {
    const spinning = uxSync.status === 'loading';
    btnEl.classList.toggle('is-spinning', spinning);
    btnEl.setAttribute('aria-busy', spinning ? 'true' : 'false');
    btnEl.title = uxSync.pendingCount > 0 ? `有 ${uxSync.pendingCount} 项新更新，点击刷新` : '手动刷新';
  }
  if (dotEl) {
    dotEl.hidden = !(uxSync.pendingCount > 0);
    dotEl.textContent = uxSync.pendingCount > 99 ? '99+' : (uxSync.pendingCount > 0 ? String(uxSync.pendingCount) : '');
  }
  if (pill) {
    const last = uxSync.lastSuccessAt ? uxShortClock(uxSync.lastSuccessAt) : '尚无';
    let cls = 'ux-sync-pill';
    let txt = '';
    if (uxSync.status === 'loading') {
      cls += ' is-loading';
      txt = '正在刷新…';
    } else if (uxSync.status === 'error') {
      cls += ' is-bad bad';
      txt = `刷新失败 · 保留上次数据（最后成功读取 ${last}）`;
    } else if (uxSync.pendingCount > 0) {
      cls += ' is-new';
      txt = `发现 ${uxSync.pendingCount} 项更新 · 点击刷新（最后成功读取 ${last}）`;
    } else if (uxSync.status === 'updated') {
      cls += ' is-ok';
      txt = `刷新成功 · 已更新 · 最后成功读取 ${last}`;
    } else if (uxSync.status === 'unchanged') {
      cls += ' is-same';
      txt = `无变化 · 最后成功读取 ${last}`;
    } else {
      txt = uxSync.lastSuccessAt ? `最后成功读取 ${last}` : '准备读取…';
    }
    pill.className = cls;
    pill.textContent = txt;
  }
  if (toggleEl) {
    const minsLabel = uxCheckPaused ? '每分检查：已暂停' : '每分检查：开';
    toggleEl.innerHTML = icon(uxCheckPaused ? 'pause' : 'clock', 14) + '<span>' + minsLabel + '</span>';
    toggleEl.classList.toggle('is-paused', uxCheckPaused);
    toggleEl.setAttribute('aria-pressed', String(!uxCheckPaused));
  }
}

// ---------- Unified Status Badges & Claim Receipt Verification ----------
function uxStatusMeta(state, duplicate = false) {
  if (duplicate) return { label: '状态未知', cls: 'st-unknown', icon: 'alert' };
  switch (state) {
    case '待拍板': return { label: '待拍板', cls: 'st-review', icon: 'alert' };
    case '进行中': return { label: '进行中', cls: 'st-active', icon: 'play' };
    case '待接手': return { label: '待接手', cls: 'st-waiting', icon: 'clock' };
    case '已暂停': return { label: '已暂停', cls: 'st-paused', icon: 'pause' };
    case '已完成': return { label: '已完成', cls: 'st-done', icon: 'check' };
    case '想法':   return { label: '备忘', cls: 'st-idea', icon: 'idea' };
    default:       return { label: '状态未知', cls: 'st-unknown', icon: 'alert' };
  }
}

function uxStatusBadge(t, size = 'md') {
  const m = uxStatusMeta(t?.state, Boolean(t?.duplicate));
  const sz = size === 'lg' ? 16 : 14;
  return `<span class="status ux-status ${m.cls} sz-${size}" data-state="${esc(m.label)}">${icon(m.icon, sz)}<span>${esc(m.label)}</span></span>`;
}

const UX_DISPATCH_LABELS = {
  unrecorded: '发送结果未登记',
  triggered: '已触发发送 · 等待接单',
  failed: '发送失败 · 未触发',
  unknown: '发送结果未知',
  unconfirmed: '已触发发送 · 暂未确认',
  ambiguous: '编号重复 · 暂停核对',
};

function uxDispatchLabel(status) {
  if (status.send === 'triggered' && status.correlated) return '已触发发送';
  return UX_DISPATCH_LABELS[status.send] || UX_DISPATCH_LABELS.unrecorded;
}

function uxDispatchContent(status) {
  const sentAt = status.observed_at ? ' · '+ (status.sender ? status.sender + '观察于 ' : '观察于 ') + status.observed_at.slice(0, 19) : '';
  const claim = status.claim;
  const uncorrelated = Boolean(status.observed_at && claim?.verified && !status.correlated);
  const proof = claim?.verified
    ? `<strong>${esc(claim.who)} 已接手${uncorrelated ? '（未关联本次派单）' : ''}</strong><span>${esc(claim.time.slice(0, 19))}</span><small>本人回执原件 ${esc(claim.file)}</small>${uncorrelated ? '<small>提示：该回执未关联本次派单版本，仅作历史接单参考</small>' : ''}`
    : '<small>尚未核实负责人本人接单</small>';
  return `<div><strong>${esc(status.id)} · ${esc(uxDispatchLabel(status))}</strong><span>${esc(status.owner || '未指定负责人')}${esc(sentAt)}</span>${proof}</div>`;
}

function uxClaimReceiptBanner(t) {
  if (!t || t.state === '想法') return '';
  const s = t.dispatch_status || {id:t.id,owner:t.owner,send:t.duplicate ? 'ambiguous' : 'unrecorded',claim:t.claim_info};
  return `<div id="ux-dispatch-box" class="ux-receipt-box ${(s.claim?.verified && (!s.observed_at || s.correlated)) ? 'is-verified' : 'is-pending'}" data-phase="${esc(s.send)}">
    ${icon('note',16)}<div><div id="ux-dispatch-content" aria-live="polite">${uxDispatchContent(s)}</div>
    <small id="ux-dispatch-connection" role="status"></small>
    ${t.duplicate ? '' : btn('dispatch-check','核对本单回执','clock','link')}</div></div>`;
}

async function uxCheckTaskDispatch(background=false) {
  const box = $('ux-dispatch-box');
  if (!modal.open || uxCurrentModal?.kind !== 'detail' || !target || target.duplicate || !box) return;
  if (background && !['triggered','unknown','unconfirmed'].includes(box.dataset.phase)) return;
  const button = box.querySelector('button[data-act="dispatch-check"]');
  if (!button || button.disabled) return;
  const file = target.file, tid = target.id;
  const feedback = $('ux-dispatch-connection');
  button.disabled = true;
  if (!background) feedback.textContent = '正在核对…';
  try {
    const s = await api({op:'dispatch_status',file,tid});
    if (!box.isConnected || target?.file !== file || uxCurrentModal?.kind !== 'detail') return;
    $('ux-dispatch-content').innerHTML = uxDispatchContent(s);
    const okLink = Boolean(s.claim?.verified && (!s.observed_at || s.correlated));
    box.classList.toggle('is-verified', okLink);
    box.classList.toggle('is-pending', !okLink);
    box.dataset.phase = s.send;
    feedback.textContent = '核对时间 ' + s.checked_at + (s.send === 'unconfirmed' ? ' · 已超 3 分钟暂未确认，可点「核对本单回执」手动复查' : '');
  } catch (_) {
    feedback.textContent = '暂时无法核对 · 保留上次结果';
  } finally {
    button.disabled = false;
  }
}

// Large prominent status tag below each member's name
function uxTeamStatusBlock(m) {
  const n = m.name;
  const ownAll = db.tasks.filter(t => !t.duplicate && t.owner === n);
  const own = ownAll.filter(t => t.state !== '已完成').sort((a, b) => b.updated.localeCompare(a.updated));
  const run = own.find(t => t.state === '进行中');
  const review = own.find(t => t.state === '待拍板');
  const wait = own.filter(t => t.state === '待接手');
  const paused = own.find(t => t.state === '已暂停');
  const done = ownAll.filter(t => t.state === '已完成');
  const qg = typeof qgMember === 'function' ? qgMember(n) : null;
  const offline = /联系不上|失联|离线/.test(m.note || '');
  const exhausted = m.quota === '冷却中' || qg?.gate?.state === '额度耗尽_自动停派';

  const dateKey = v => Date.parse(String(v || '').replace(' ', 'T') + '+08:00');
  const last = [
    ...receipts().filter(x => x.who === n).map(x => ({ at: dateKey(x.time), what: x.id + ' ' + x.status })),
    ...(db.bulletins || []).filter(x => x.who === n).map(x => ({ at: dateKey(x.time), what: x.id === '简讯' ? '简讯' : x.id + ' 待拍板' })),
    ...db.tasks.flatMap(t => [...t.reports, ...t.notes].filter(r => r.who === n).map(r => ({ at: dateKey(r.time), what: t.id + ' ' + (r.kind || '回报') }))),
    ...events().filter(x => x.who === n).map(x => ({ at: x.at * 1000, what: x.id + ' ' + x.state })),
  ].filter(x => Number.isFinite(x.at)).sort((a, b) => b.at - a.at)[0];

  let cls = 'st-unknown', ico = 'clock', text = '暂无指派', sub = '';
  if (offline) {
    cls = 'st-unknown'; ico = 'alert'; text = '离线 / 联系不上';
    sub = run ? `原进行中 ${run.id} · 非实时在线` : '请勿视为在线';
  } else if (run) {
    cls = 'st-active'; ico = 'play'; text = `进行中 · ${run.id}`;
    sub = run.claim_info?.verified ? '已验真接单' : '历史卡标记';
  } else if (review) {
    cls = 'st-review'; ico = 'alert'; text = `待拍板 · ${review.id}`;
    sub = wait.length ? `另有 ${wait.length} 项待接手` : '等待主人决定';
  } else if (exhausted) {
    cls = 'st-paused'; ico = 'alert'; text = '额度耗尽 / 冷却中';
    sub = paused ? `已暂停 ${paused.id} · 非在线` : (wait.length ? `${wait.length} 项待接手（暂停新接）` : '非在线可用状态');
  } else if (wait.length) {
    cls = 'st-waiting'; ico = 'clock'; text = `待接手 · ${wait.length} 项`;
    sub = '已派未接 · 尚未开工';
  } else if (paused) {
    cls = 'st-paused'; ico = 'pause'; text = `已暂停 · ${paused.id}`;
    sub = '已保留进度';
  } else if (done.length) {
    cls = 'st-done'; ico = 'check'; text = `已完成 · ${done.length} 项`;
    sub = '当前无待办';
  } else {
    cls = 'st-unknown'; ico = 'clock'; text = '状态未知 / 暂无任务';
    sub = '仅依历史记录';
  }

  const lastTxt = last ? `最后确认 ${stamp(last.at / 1000)} · ${last.what}` : '最后确认时间未知';
  return `<span class="ux-member-state-wrap"><span class="ux-member-state-tag ${cls}">${icon(ico, 16)}<strong>${esc(text)}</strong>${sub ? `<span class="ux-member-sub">${esc(sub)}</span>` : ''}</span></span><small class="ux-member-last">${esc(lastTxt)}</small>`;
}

// ---------- Truthful Relay Route with explicit "当前" node ----------
function uxRenderRoute(t) {
  if (!t) return '';
  if (t.duplicate) {
    return `<div class="ux-route"><div class="ux-route-track"><span class="ux-route-node is-current st-unknown"><span class="ux-cur-pill">当前 · 状态未知</span><strong>编号重复，请先核对</strong></span></div></div>`;
  }
  const memberSet = new Set(names());
  const rawSteps = [...(t.notes || []).filter(x => ['简报', '指令', '交接'].includes(x.kind))]
    .reverse()
    .flatMap(x => [x.who, x.to])
    .filter(n => memberSet.has(n));
  const seq = rawSteps.filter((n, i) => !i || n !== rawSteps[i - 1]).slice(-4);

  const nodes = [];
  const pastNode = name => `<span class="ux-route-node is-past" title="曾经手记录（不代表已完成）">${person(name)}<small>经手</small></span>`;
  const arrow = '<span class="ux-route-arrow" aria-hidden="true">→</span>';

  if (t.state === '待拍板') {
    const past = [...seq];
    if (t.owner && memberSet.has(t.owner) && past[past.length - 1] !== t.owner) past.push(t.owner);
    past.slice(-3).forEach(n => nodes.push(pastNode(n)));
    const submitter = t.owner || recent(t)?.who || '';
    nodes.push(`<span class="ux-route-node is-current st-review"><span class="ux-cur-pill">${icon('alert', 13)}当前</span><strong class="ux-route-title">等待主人决定</strong><small>${esc(submitter ? submitter + ' 提交待拍板' : '等待主人拍板')}</small></span>`);
  } else if (t.state === '进行中') {
    const cur = t.owner || '';
    const past = seq.filter((n, i) => !(i === seq.length - 1 && n === cur)).slice(-3);
    past.forEach(n => nodes.push(pastNode(n)));
    if (cur) {
      const verifiedTxt = t.claim_info?.verified ? '已验真接单 · 进行中' : '进行中（未见独立接单回执）';
      nodes.push(`<span class="ux-route-node is-current st-active"><span class="ux-cur-pill">${icon('play', 13)}当前</span>${person(cur)}<small>${esc(verifiedTxt)}</small></span>`);
    } else {
      nodes.push(`<span class="ux-route-node is-current st-unknown"><span class="ux-cur-pill">${icon('alert', 13)}当前</span><strong class="ux-route-title">未指派 / 负责人未知</strong><small>状态：进行中</small></span>`);
    }
  } else if (t.state === '待接手') {
    const cur = t.owner || '';
    const past = seq.filter((n, i) => !(i === seq.length - 1 && n === cur)).slice(-3);
    past.forEach(n => nodes.push(pastNode(n)));
    if (cur) {
      nodes.push(`<span class="ux-route-node is-current st-waiting"><span class="ux-cur-pill">${icon('clock', 13)}当前</span>${person(cur)}<small>待接手（尚未接单）</small></span>`);
    } else {
      nodes.push(`<span class="ux-route-node is-current st-unknown"><span class="ux-cur-pill">${icon('alert', 13)}当前</span><strong class="ux-route-title">未指派</strong><small>待指定负责人</small></span>`);
    }
  } else if (t.state === '已暂停') {
    const cur = t.owner || '';
    const past = seq.filter((n, i) => !(i === seq.length - 1 && n === cur)).slice(-3);
    past.forEach(n => nodes.push(pastNode(n)));
    nodes.push(`<span class="ux-route-node is-current st-paused"><span class="ux-cur-pill">${icon('pause', 13)}当前</span>${cur ? person(cur) : '<strong class="ux-route-title">未指派</strong>'}<small>已暂停</small></span>`);
  } else if (t.state === '已完成') {
    const cur = t.owner || '';
    const past = seq.filter((n, i) => !(i === seq.length - 1 && n === cur)).slice(-3);
    past.forEach(n => nodes.push(pastNode(n)));
    nodes.push(`<span class="ux-route-node is-current st-done"><span class="ux-cur-pill">${icon('check', 13)}已完结</span>${cur ? person(cur) : '<strong class="ux-route-title">已完成</strong>'}<small>验收完成</small></span>`);
  } else if (t.state === '想法') {
    nodes.push(`<span class="ux-route-node is-current st-idea"><span class="ux-cur-pill">${icon('idea', 13)}当前</span><strong class="ux-route-title">尚未指派</strong><small>备忘 · 待交办</small></span>`);
  } else {
    nodes.push(`<span class="ux-route-node is-current st-unknown"><span class="ux-cur-pill">${icon('alert', 13)}当前</span><strong class="ux-route-title">状态未知</strong><small>${esc(t.owner ? '负责人：' + t.owner : '未指派')}</small></span>`);
  }

  return `<div class="ux-route"><div class="ux-route-track">${nodes.join(arrow)}</div><small class="ux-route-legend">高亮“当前”节点为实际停靠棒次；前置头像仅为曾经手记录，不代表已验收完成。</small></div>`;
}

// ---------- Owner Bulletin Read / Unread & History ----------
function uxUnreadBulletins() {
  return (db.bulletins || []).filter(b => !b.owner_read);
}

function uxReadBulletins() {
  return (db.bulletins || []).filter(b => b.owner_read);
}

function uxBulletinOrganization() {
  const scope = orgData().bulletins;
  const active = scope?.active;
  const done = scope?.latest_done;
  const current = active || done;
  const pairs = JSON.stringify(scope?.pending_pairs || []);
  const queued = scope?.active_queue.some(req => JSON.stringify(req.scope_pairs) === pairs);
  const canRequest = Boolean(scope?.pending_count) && !queued;
  const message = active
    ? '已请秘书整理 ' + active.scope.length + ' 份简报 · ' + active.req_id
    : done
      ? '最近整理 ' + done.items.length + ' 份简报 · ' + time(done.finished_at)
      : '请秘书为当前未读简报写短结论和行动项。';
  return '<section class="org-bar" aria-label="简报整理"><div class="org-bar-head">' +
    '<div class="org-bar-title"><strong>简报整理</strong>' +
    orgStatusBadge(current?.state, current?.state_label) + '</div>' +
    '<div class="tools">' +
    (scope?.total_history ? btn('org-history', '整理记录 ' + scope.total_history, '', 'quiet', 'bulletins') : '') +
    '<button class="gold" data-act="org-bulletin-request"' +
    (canRequest ? '' : ' disabled') + '>请秘书整理简报</button></div></div>' +
    '<p class="org-bar-meta">' + esc(message) + '</p></section>';
}

function uxBulletinCard(b, isHistory = false) {
  const bIdx = (db.bulletins || []).indexOf(b);
  const answered = records('回复').some(x => x.ref === b.file);
  const linkedTask = b.id && b.id !== '简讯' ? byId(b.id) : null;
  const expanded = uxExpandedBulletins.has(b.file);
  const kindPill = b.kind === '待拍板简报'
    ? `<span class="ux-b-kind is-review">待拍板简报</span>`
    : `<span class="ux-b-kind">白板简讯</span>`;
  const taskPill = linkedTask
    ? `<button class="link ux-b-task" data-act="task" data-param="${idx(linkedTask)}" title="查看对应任务">${esc(linkedTask.id)} · ${esc(linkedTask.state)}${nextArrow}</button>`
    : (b.id && b.id !== '简讯' ? `<span class="ux-b-task-static">${esc(b.id)}</span>` : '');
  const organized = orgData().bulletins?.summaries?.[b.file];
  const sourceSummary = b.summary.replace(/^待拍板 · /, '').replace(/\s+/g, ' ').trim();
  const preview = sourceSummary.length > 96 ? sourceSummary.slice(0, 96) + '…' : sourceSummary;
  const readMeta = isHistory && b.owner_read_at ? `<span class="ux-b-readat">已阅于 ${esc(time(b.owner_read_at))}</span>` : '';

  return `<article class="ux-story ${isHistory ? 'is-history' : 'is-unread'}" data-bulletin-file="${esc(b.file)}">
    <div class="ux-story-main">
      <div class="byline wrap">${person(b.who)}${kindPill}${taskPill}<time>${esc(time(b.time))}</time>${readMeta}</div>
      <p class="ux-story-sum">${esc(organized?.summary || preview)}</p>
      ${organized ? `<p class="org-bulletin-action"><strong>我要做什么</strong> ${esc(organized.action)}</p>` : ''}
      <small class="org-bulletin-source">来源 ${esc(b.who)}${b.task_title ? ' · ' + esc(b.task_title) : ''}</small>
      <div class="ux-story-acts">
        ${isHistory
          ? btn('ux-unread', '撤回未读', 'undo', 'ux-btn-lite', bIdx)
          : btn('ux-read', '已阅', 'check', 'ux-btn-read', bIdx)}
        ${btn('reply', answered ? '已回复' : '回复', 'back', 'ux-btn-lite', bIdx)}
        <button class="link ux-btn-raw" data-act="ux-raw" data-param="${esc(b.file)}" aria-expanded="${expanded ? 'true' : 'false'}">${icon('note', 14)}${expanded ? '收起原文' : '查看原文'}</button>
      </div>
      ${expanded ? `<div class="ux-story-raw"><div class="pre">${fileText(b.text || b.summary)}</div><small>原件路径（只读不移动）：${esc(b.file)}</small></div>` : ''}
    </div>
  </article>`;
}

function uxOverviewBulletins() {
  const unread = uxUnreadBulletins();
  const readCount = uxReadBulletins().length;
  const more = `<div class="ux-head-links">${readCount ? `<button class="link" data-act="ux-open-history">历史简报 ${readCount}${nextArrow}</button>` : ''}${navLink('全部简报', 'page', '秘书简报')}</div>`;
  const body = unread.length
    ? unread.slice(0, 3).map(b => uxBulletinCard(b, false)).join('')
    : empty(readCount ? `当前未读简报已清空（${readCount} 份已归入历史简报）` : '暂无简报');
  return `<section class="bulletin">${heading('秘书简报', unread.length, more)}${body}</section>`;
}

function uxMatchDateRange(timeStr, range) {
  if (!range || range === 'all') return true;
  const ms = Date.parse(String(timeStr || '').replace(' ', 'T') + '+08:00');
  if (!Number.isFinite(ms)) return false;
  const now = new Date();
  if (range === 'today') {
    const d = new Date(ms);
    return d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
  }
  const days = range === '7d' ? 7 : 30;
  return (Date.now() - ms) <= days * 86400 * 1000;
}

function uxBulletinsPage() {
  const unread = uxUnreadBulletins().filter(b => matchText(b.summary, b.who, b.id, b.text, b.task_title));
  const allRead = uxReadBulletins();
  const members = [...new Set((db.bulletins || []).map(b => b.who).filter(Boolean))];
  const tids = [...new Set((db.bulletins || []).map(b => b.id).filter(Boolean))];

  const filteredRead = allRead.filter(b =>
    (!uxHistWho || b.who === uxHistWho) &&
    (!uxHistTid || b.id === uxHistTid) &&
    uxMatchDateRange(b.time, uxHistRange) &&
    matchText(b.summary, b.who, b.id, b.text, b.task_title)
  );

  const subTabs = `<div class="tabs ux-btabs">
    ${btn('ux-btab', `当前未读 ${unread.length}`, '', uxBulletinTab === '未读' ? 'active' : '', '未读')}
    ${btn('ux-btab', `历史简报 ${allRead.length}`, 'archive', uxBulletinTab === '历史' ? 'active' : '', '历史')}
  </div>`;

  const histFilters = uxBulletinTab === '历史' ? `<div class="ux-hist-filters flex wrap">
    <label>时间<select id="uxHistRange" data-ux-filter="range">
      <option value="all" ${uxHistRange === 'all' ? 'selected' : ''}>全部时间</option>
      <option value="today" ${uxHistRange === 'today' ? 'selected' : ''}>今天</option>
      <option value="7d" ${uxHistRange === '7d' ? 'selected' : ''}>近 7 天</option>
      <option value="30d" ${uxHistRange === '30d' ? 'selected' : ''}>近 30 天</option>
    </select></label>
    <label>成员<select id="uxHistWho" data-ux-filter="who">${opt(['', ...members], uxHistWho)}</select></label>
    <label>任务<select id="uxHistTid" data-ux-filter="tid">${opt(['', ...tids], uxHistTid)}</select></label>
    ${(uxHistRange !== 'all' || uxHistWho || uxHistTid) ? btn('ux-hist-reset', '重置筛选') : ''}
  </div>` : '';

  const listHtml = uxBulletinTab === '未读'
    ? (unread.length ? unread.map(b => uxBulletinCard(b, false)).join('') : empty(allRead.length ? '当前没有未读简报，可切换「历史简报」随时查阅。' : '暂无简报'))
    : (filteredRead.length ? filteredRead.map(b => uxBulletinCard(b, true)).join('') : empty(allRead.length ? '当前筛选条件下没有匹配的历史简报' : '尚无已阅的历史简报'));

  const repliesHtml = hdr('我的回复') + (records('回复').map(r =>
    `<p class="panel"><small>${esc(time(r.time))} · ${esc(r.subject)} · ${records('已读').some(x => x.ref === r.key) ? '已读' : '待秘书读取'}</small><br>${esc(r.text)}</p>`
  ).join('') || empty('暂无回复'));

  return hdr('简报与回复') + uxBulletinOrganization() +
    subTabs + histFilters +
    `<section class="panel ux-story-list">${listHtml}</section>` +
    repliesHtml;
}

async function uxToggleBulletinRead(bIdx, markRead, btnEl) {
  const b = (db.bulletins || [])[Number(bIdx)];
  if (!b) return;
  if (btnEl) {
    if (btnEl.disabled) return;
    btnEl.disabled = true;
    btnEl.dataset.orig = btnEl.innerHTML;
    btnEl.textContent = '保存中…';
  }
  const scrollY = window.scrollY;
  try {
    const r = await api({
      op: 'studio',
      kind: markRead ? '简报已阅' : '简报未读',
      ref: b.file,
      tid: b.id === '简讯' ? '' : b.id,
      key: idKey(),
    });
    await sync(true, { silent: true, preserveScroll: true });
    window.scrollTo(0, scrollY);
    notify(r.message || (markRead ? '已标为已阅' : '已撤回为未读'));
  } catch (e) {
    // Fail-honest: NEVER fake read on write failure / offline!
    if (btnEl) {
      btnEl.disabled = false;
      if (btnEl.dataset.orig) btnEl.innerHTML = btnEl.dataset.orig;
    }
    notify((markRead ? '标记已阅失败，保留未读状态：' : '撤回未读失败，保留原状态：') + (e.message || '网络中断'));
  }
}

// ---------- 60-Second Lightweight Check & Unread Red Dots ----------
function uxSeenStorageKey() {
  return 'xiaosu_board_seen_v1:' + (db.folder || 'default');
}

function uxLoadSeen() {
  if (uxSeenState && uxSeenState.folder === (db.folder || 'default')) return uxSeenState;
  try {
    const raw = localStorage.getItem(uxSeenStorageKey());
    if (raw) {
      const parsed = JSON.parse(raw);
      uxSeenState = { folder: db.folder || 'default', tasks: parsed.tasks || {}, receipts: parsed.receipts || {}, initialized: true };
      return uxSeenState;
    }
  } catch { /* ignore storage errors */ }
  uxSeenState = { folder: db.folder || 'default', tasks: {}, receipts: {}, initialized: false };
  return uxSeenState;
}

function uxSaveSeen() {
  if (!uxSeenState) return;
  try {
    localStorage.setItem(uxSeenStorageKey(), JSON.stringify({ tasks: uxSeenState.tasks, receipts: uxSeenState.receipts }));
  } catch { /* ignore */ }
}

function uxSeedSeenIfNeeded(doc) {
  const s = uxLoadSeen();
  if (s.initialized) return;
  (doc.tasks || []).forEach(t => { s.tasks[t.id] = t.updated || ''; });
  (doc.receipts || []).forEach(r => { s.receipts[r.id] = r.time || ''; });
  s.initialized = true;
  uxSaveSeen();
}

function uxMarkTaskSeen(t) {
  if (!t || !t.id) return;
  const s = uxLoadSeen();
  const latest = uxPendingDigest?.tasks?.find(x => x.id === t.id)?.updated || t.updated || '';
  if (!s.tasks[t.id] || latest > s.tasks[t.id]) {
    s.tasks[t.id] = latest;
    uxSaveSeen();
  }
  uxUpdateNavBadges();
}

function uxMarkReceiptSeen(r) {
  if (!r || !r.id) return;
  const s = uxLoadSeen();
  const latest = uxPendingDigest?.receipts?.find(x => x.id === r.id)?.time || r.time || '';
  if (!s.receipts[r.id] || latest > s.receipts[r.id]) {
    s.receipts[r.id] = latest;
    uxSaveSeen();
  }
  uxUpdateNavBadges();
}

function uxComputeUnreadCounts() {
  const s = uxLoadSeen();
  const srcTasks = uxPendingDigest?.tasks || db.tasks || [];
  const srcBulletins = uxPendingDigest?.bulletins || db.bulletins || [];
  const srcReceipts = uxPendingDigest?.receipts || db.receipts || [];

  const unreadBulletins = srcBulletins.filter(b => !b.owner_read).length;
  let unreadTasks = 0;
  let unreadReviews = 0;
  for (const t of srcTasks) {
    if (t.duplicate) continue;
    const seenAt = s.tasks[t.id];
    if (seenAt === undefined || (t.updated && t.updated > seenAt)) {
      unreadTasks++;
      if (t.state === '待拍板') unreadReviews++;
    }
  }
  let unreadReceipts = 0;
  for (const r of srcReceipts) {
    const seenAt = s.receipts[r.id];
    if (seenAt === undefined || (r.time && r.time > seenAt)) {
      unreadReceipts++;
    }
  }
  return {
    '总览': unreadReviews,
    '秘书简报': unreadBulletins,
    '任务': unreadTasks,
    '回执': unreadReceipts,
    totalPending: uxPendingDigest ? (unreadTasks + unreadReceipts + unreadBulletins) : 0,
  };
}

function uxUpdateNavBadges() {
  const counts = uxComputeUnreadCounts();
  document.querySelectorAll('#nav button[data-act="page"]').forEach(b => {
    const name = b.dataset.param;
    const n = counts[name] || 0;
    let badge = b.querySelector('.nav-badge');
    if (n > 0) {
      if (!badge) {
        badge = document.createElement('span');
        badge.className = 'nav-badge';
        b.appendChild(badge);
      }
      badge.textContent = n > 99 ? '99+' : String(n);
      badge.title = `${name}有 ${n} 项未读`;
    } else if (badge) {
      badge.remove();
    }
  });
}

async function uxRunLightCheck() {
  if (uxChecking || uxCheckPaused || document.hidden || !db.revision) return null;
  uxChecking = true;
  try {
    const res = await api({ op: 'check', revision: db.revision });
    if (res.changed) {
      uxPendingDigest = res.digest || null;
      const counts = uxComputeUnreadCounts();
      const pendingNew = Math.max(1, counts['任务'] + counts['回执'] + counts['秘书简报']);
      uxSetSync({
        status: 'pending',
        lastCheckedAt: res.checked_at || '',
        pendingCount: pendingNew,
      });
      uxUpdateNavBadges();
    } else {
      uxPendingDigest = null;
      uxSetSync({
        lastCheckedAt: res.checked_at || '',
        pendingCount: 0,
        ...(uxSync.status === 'error' ? { status: 'unchanged' } : {}),
      });
      uxUpdateNavBadges();
    }
    return res;
  } catch (e) {
    // Offline/disconnect is normal under short-connection model; keep last data & gentle notice.
    uxSetSync({
      status: 'error',
      errorMsg: e.message || '连接中断',
    });
    return null;
  } finally {
    uxChecking = false;
  }
}

function uxStartCheckTimer() {
  if (uxCheckTimer) clearInterval(uxCheckTimer);
  const ms = Number(window.__UX_CHECK_MS__) > 0 ? Number(window.__UX_CHECK_MS__) : UX_CHECK_DEFAULT_MS;
  uxCheckTimer = setInterval(() => {
    if (!document.hidden && !uxCheckPaused) {
      uxRunLightCheck();
      uxCheckTaskDispatch(true);
    }
  }, ms);
}

function uxToggleCheckTimer() {
  uxCheckPaused = !uxCheckPaused;
  uxUpdateSyncBar();
  notify(uxCheckPaused ? '已暂停每分钟自动检查，随时可手动刷新' : '已恢复每分钟轻量检查（仅窗口打开时运行）');
}

window.uxTriggerLightCheck = uxRunLightCheck;

// ---------- Step-by-step Back Navigation & Position/Draft Preservation ----------
function uxFrameLabel() {
  if (uxCurrentModal?.title) return uxCurrentModal.title;
  if (project) return `项目 · ${project}`;
  if (page === '任务') {
    const extra = [tab !== '全部' ? tab : '', who, pri, q ? `“${q}”` : ''].filter(Boolean).join(' · ');
    return extra ? `任务（${extra}）` : '任务';
  }
  if (page === '秘书简报') {
    const hExtra = uxBulletinTab === '历史' ? [uxHistWho, uxHistTid, uxHistRange !== 'all' ? uxHistRange : ''].filter(Boolean).join('·') : '';
    return hExtra ? `秘书简报（历史·${hExtra}）` : `秘书简报（${uxBulletinTab}）`;
  }
  return page;
}

function uxSnapshotFrame() {
  return {
    page,
    project,
    tab,
    view,
    who,
    pri,
    q,
    uxBulletinTab,
    uxHistRange,
    uxHistWho,
    uxHistTid,
    selectedTaskFile: uxSelectedTaskFile,
    scrollY: window.scrollY || 0,
    modalState: uxCurrentModal ? { ...uxCurrentModal, scrollTop: modal.scrollTop || 0 } : null,
    label: uxFrameLabel(),
  };
}

function uxSameFrame(a, b) {
  if (!a || !b) return false;
  return a.page === b.page && a.project === b.project && a.tab === b.tab && a.view === b.view &&
    a.who === b.who && a.pri === b.pri && a.q === b.q && a.uxBulletinTab === b.uxBulletinTab &&
    a.uxHistRange === b.uxHistRange && a.uxHistWho === b.uxHistWho && a.uxHistTid === b.uxHistTid &&
    JSON.stringify(a.modalState?.key || null) === JSON.stringify(b.modalState?.key || null);
}

function uxPushFrame(extra = {}) {
  const snap = { ...uxSnapshotFrame(), ...extra };
  const top = uxNavStack[uxNavStack.length - 1];
  if (top && !extra.pushedByModal && !top.pushedByModal && uxSameFrame(top, snap)) {
    top.scrollY = snap.scrollY;
    top.selectedTaskFile = snap.selectedTaskFile;
    if (top.modalState && snap.modalState) top.modalState.scrollTop = snap.modalState.scrollTop;
    return;
  }
  uxNavStack.push(snap);
  if (uxNavStack.length > 30) uxNavStack.shift();
  uxUpdateBackUI();
}

function uxRecordModalInitialInputs() {
  uxModalInitialInputs = new Map();
  if (!modal.open) return;
  modal.querySelectorAll('textarea, input:not([type=checkbox]):not([type=radio]):not([type=hidden])').forEach((el, i) => {
    const k = el.id || ('idx_' + i);
    uxModalInitialInputs.set(k, el.value);
  });
}

function uxHasUnsavedModalInput() {
  if (!modal.open) return false;
  const fields = modal.querySelectorAll('textarea, input:not([type=checkbox]):not([type=radio]):not([type=hidden])');
  let dirty = false;
  fields.forEach((el, i) => {
    const k = el.id || ('idx_' + i);
    const init = uxModalInitialInputs.has(k) ? uxModalInitialInputs.get(k) : '';
    if (el.value.trim() && el.value !== init) dirty = true;
  });
  return dirty;
}

function uxShowUnsavedGuard(actionKind) {
  const existing = modal.querySelector('.ux-unsaved-guard');
  if (existing) {
    existing.scrollIntoView({ block: 'nearest' });
    return;
  }
  const inner = modal.querySelector('.inner');
  if (!inner) return;
  const bar = document.createElement('div');
  bar.className = 'ux-unsaved-guard';
  bar.setAttribute('role', 'alert');
  bar.innerHTML = `${icon('alert', 17)}<span>当前有未保存输入，直接离开会丢失已写内容。</span><div class="tools">${btn('ux-guard-stay', '继续编辑')}${btn('ux-guard-leave', actionKind === 'close' ? '放弃并关闭' : '放弃并返回上一级', '', 'danger', actionKind)}</div>`;
  inner.prepend(bar);
  bar.scrollIntoView({ block: 'nearest' });
}

function uxRestoreModal(ms) {
  if (!ms) {
    uxCurrentModal = null;
    if (modal.open) modal.close();
    return;
  }
  const t = ms.taskFile ? db.tasks.find(x => x.file === ms.taskFile) : (ms.taskId ? byId(ms.taskId) : null);
  if (ms.kind === 'detail' && t) {
    detail(t, { fromBack: true });
  } else if (ms.kind === 'compare' && t) {
    compare(t, { fromBack: true });
  } else if (ms.kind === 'pd-index') {
    pdOpen(ms.param, ms.taskId || '', {fromBack:true});
  } else if (ms.kind === 'pd-read') {
    pdRead(ms.param, {fromBack:true,projectId:ms.projectId,taskId:ms.taskId});
  } else if (ms.kind === 'rules' && ms.param) {
    rulesBox(ms.param, { fromBack: true });
  } else if (ms.kind === 'receipt' && ms.param) {
    showReceipt(ms.param, { fromBack: true });
  } else {
    uxCurrentModal = null;
    if (modal.open) modal.close();
    return;
  }
  if (ms.scrollTop) {
    requestAnimationFrame(() => { modal.scrollTop = ms.scrollTop; });
  }
}

function uxGoBack(force = false) {
  if (!uxNavStack.length) {
    if (modal.open) return uxCloseModalClean(force);
    return;
  }
  if (!force && uxHasUnsavedModalInput()) {
    uxShowUnsavedGuard('back');
    return;
  }
  const prev = uxNavStack.pop();
  page = prev.page;
  project = prev.project;
  tab = prev.tab;
  view = prev.view;
  who = prev.who;
  pri = prev.pri;
  q = prev.q;
  if ($('search')) $('search').value = q;
  uxBulletinTab = prev.uxBulletinTab || '未读';
  uxHistRange = prev.uxHistRange || 'all';
  uxHistWho = prev.uxHistWho || '';
  uxHistTid = prev.uxHistTid || '';
  uxSelectedTaskFile = prev.selectedTaskFile || '';

  if (prev.modalState) {
    render();
    uxRestoreModal(prev.modalState);
  } else {
    uxCurrentModal = null;
    if (modal.open) modal.close();
    render();
  }
  requestAnimationFrame(() => {
    window.scrollTo(0, prev.scrollY || 0);
  });
  uxUpdateBackUI();
}

function uxCloseModalClean(force = false) {
  if (!modal.open) return;
  if (!force && uxHasUnsavedModalInput()) {
    uxShowUnsavedGuard('close');
    return;
  }
  // Pop only modal-level frames down to the page frame pushed when this modal session opened.
  let basePageFrame = null;
  while (uxNavStack.length && uxNavStack[uxNavStack.length - 1].modalState) {
    uxNavStack.pop();
  }
  if (uxNavStack.length && uxNavStack[uxNavStack.length - 1].pushedByModal) {
    basePageFrame = uxNavStack.pop();
  }
  uxCurrentModal = null;
  modal.close();
  if (basePageFrame) {
    page = basePageFrame.page;
    project = basePageFrame.project;
    tab = basePageFrame.tab;
    view = basePageFrame.view;
    who = basePageFrame.who;
    pri = basePageFrame.pri;
    q = basePageFrame.q;
    if ($('search')) $('search').value = q;
    uxSelectedTaskFile = basePageFrame.selectedTaskFile || uxSelectedTaskFile;
    render();
    requestAnimationFrame(() => window.scrollTo(0, basePageFrame.scrollY || 0));
  } else {
    render();
  }
  uxUpdateBackUI();
}

function uxUpdateBackUI() {
  const btnEl = $('backBtn');
  const crumbEl = $('uxCrumb');
  const top = uxNavStack[uxNavStack.length - 1];
  if (btnEl) {
    const canBack = uxNavStack.length > 0;
    btnEl.disabled = !canBack;
    btnEl.setAttribute('aria-disabled', String(!canBack));
    btnEl.innerHTML = icon('back', 15) + '<span>返回上一级' + (canBack && top?.label ? ` · ${esc(top.label.slice(0, 14))}` : '') + '</span>';
    btnEl.title = canBack ? `返回上一级：${top.label}（快捷键 Alt+←）` : '已在起点，无可返回上一级';
  }
  if (crumbEl) {
    const trail = uxNavStack.slice(-2).map(f => f.label);
    trail.push(uxFrameLabel());
    crumbEl.textContent = trail.join(' › ');
  }
}

async function handleUxAction(act, param, el) {
  switch (act) {
    case 'ux-read':
      await uxToggleBulletinRead(param, true, el);
      return true;
    case 'ux-unread':
      await uxToggleBulletinRead(param, false, el);
      return true;
    case 'ux-raw':
      if (uxExpandedBulletins.has(param)) uxExpandedBulletins.delete(param);
      else uxExpandedBulletins.add(param);
      render();
      return true;
    case 'ux-btab':
      if (uxBulletinTab !== param) {
        uxPushFrame();
        uxBulletinTab = param;
        render();
      }
      return true;
    case 'ux-open-history':
      uxPushFrame();
      page = '秘书简报';
      project = '';
      uxBulletinTab = '历史';
      render();
      window.scrollTo(0, 0);
      return true;
    case 'ux-hist-reset':
      uxHistRange = 'all';
      uxHistWho = '';
      uxHistTid = '';
      render();
      return true;
    case 'ux-toggle-check':
      uxToggleCheckTimer();
      return true;
    case 'nav-back':
      uxGoBack(false);
      return true;
    case 'ux-guard-stay':
      modal.querySelector('.ux-unsaved-guard')?.remove();
      return true;
    case 'ux-guard-leave':
      modal.querySelector('.ux-unsaved-guard')?.remove();
      if (param === 'close') uxCloseModalClean(true);
      else uxGoBack(true);
      return true;
    default:
      return false;
  }
}

document.addEventListener('change', e => {
  const kind = e.target?.dataset?.uxFilter;
  if (!kind) return;
  uxPushFrame();
  if (kind === 'range') uxHistRange = e.target.value;
  if (kind === 'who') uxHistWho = e.target.value;
  if (kind === 'tid') uxHistTid = e.target.value;
  render();
});

document.addEventListener('visibilitychange', () => {
  if (!document.hidden && !uxCheckPaused && db.revision) {
    // Check lightly when returning to an open tab, without full redraw
    uxUpdateSyncBar();
  }
});
