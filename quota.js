'use strict';

// 可调双窗口额度储备与任务边界自动停派（前端视图与交互模块）
let qgState = null;

function qgData() {
  return qgState || db.quota_guard || { members: {}, history: [], issues: [] };
}

function qgMember(name) {
  return qgData().members?.[name] || null;
}

function qgPolicySummaryText(name) {
  const m = qgMember(name);
  if (!m) return '门槛：待主人配置';
  const p5 = m.policy?.['5h'] || {};
  const pw = m.policy?.weekly || {};
  const fmt = (p, label) => {
    if (p.enabled && p.threshold !== null && p.threshold !== undefined) return `${label} ≤${p.threshold}%`;
    if (p.source === 'owner') return `${label} 关闭`;
    return `${label} 待配置`;
  };
  return `门槛：${fmt(p5, '5h')} · ${fmt(pw, '周')}`;
}

function qgGateTone(state) {
  if (state === '允许接单') return 'ok';
  if (state === '进行中_不打断') return 'info';
  if (state === '已达门槛_自动停派' || state === '额度耗尽_自动停派') return 'bad';
  return 'unknown';
}

function qgShortGateLabel(m) {
  if (!m || !m.gate) return { text: '额度未知 · 暂停自动派工', tone: 'unknown' };
  const g = m.gate;
  if (g.state === '允许接单') return { text: '可接新单', tone: 'ok' };
  if (g.state === '进行中_不打断') {
    return {
      text: g.will_pause_after_current ? '进行中不打断 · 完成后停派' : '进行中 · 边界锁定',
      tone: g.will_pause_after_current ? 'warn' : 'info',
    };
  }
  if (g.state === '已达门槛_自动停派') {
    const trig = (g.triggered_windows || []).map(w => `${w.window === '5h' ? '5h' : '周'} ${w.remaining}%≤${w.threshold}%`).join(' / ');
    return { text: `已达门槛停派${trig ? ' · ' + trig : ''}`, tone: 'bad' };
  }
  if (g.state === '额度耗尽_自动停派') return { text: '额度耗尽 · 自动停派', tone: 'bad' };
  return { text: '额度未知 · 暂停自动派工', tone: 'unknown' };
}

function qgMemberMeta(name) {
  const m = qgMember(name);
  const badge = qgShortGateLabel(m);
  const pol = qgPolicySummaryText(name);
  const queued = m?.boundary?.queued_count || 0;
  const resetHint = (m?.gate?.triggered_windows || [])
    .map(w => w.reset_text && w.reset_text !== '未知' ? `${w.label}预计 ${w.reset_text} 重置` : '')
    .filter(Boolean).join('；');
  return `<span class="qg-member-row"><span class="qg-pill qg-${badge.tone}">${esc(badge.text)}</span><small class="qg-pol-txt">${esc(pol)}${queued ? ` · 待接 ${queued}` : ''}${resetHint ? ` · ${resetHint}` : ''}</small></span>`;
}

function qgBatteryCell(name, minutes) {
  const wk = minutes === 300 ? '5h' : 'weekly';
  const m = qgMember(name);
  const liveWin = measured[name]?.windows?.find(x => x.minutes === minutes);
  const qWin = m?.quota?.status === 'ok' ? m.quota.windows?.[wk] : null;
  const rem = liveWin ? liveWin.remaining : (qWin ? qWin.remaining : null);
  const resetTs = liveWin?.reset || qWin?.reset_at || null;
  const pol = m?.policy?.[wk] || {};
  const thr = pol.enabled && pol.threshold !== null && pol.threshold !== undefined ? Number(pol.threshold) : null;
  const hit = rem !== null && thr !== null && rem <= thr;
  const low = hit || (rem !== null && rem < 15);
  const readAtText = m?.quota?.read_at_text && m.quota.read_at_text !== '未知'
    ? m.quota.read_at_text
    : (measured[name]?.readAt ? stamp(measured[name].readAt) : '未知');
  const tipParts = [
    `${minutes === 300 ? '5小时窗口' : '周窗口'}：${rem !== null ? rem + '%' : '额度未知'}`,
    `门槛：${thr !== null ? '≤ ' + thr + '%（已启用）' : (pol.source === 'owner' ? '已关闭' : '待主人配置')}`,
    `最后核验：${readAtText}`,
    `预计重置：${resetTs ? stamp(resetTs) : '未知'}`,
  ];
  const tick = thr !== null ? `<u class="qg-tick" style="left:${Math.max(0, Math.min(100, thr))}%" title="停派门槛 ${thr}%"></u>` : '';
  return `<span class="cell" title="${esc(tipParts.join(' | '))}">${minutes === 300 ? '5 小时' : '本周'}<b class="${rem === null ? 'unknown' : low ? 'low' : ''}"><i style="width:${rem ?? 0}%"></i>${tick}</b>${rem !== null ? rem + '%' : '未知'}</span>`;
}

async function refreshQuotaEval(force = false) {
  try {
    const next = await api({ op: 'quota_eval', force });
    if (next && next.members) {
      qgState = next;
      db.quota_guard = next;
      for (const [who, item] of Object.entries(next.members)) {
        if (item.quota?.status === 'ok') {
          measured[who] = {
            readAt: item.quota.read_at,
            windows: [
              { minutes: 300, remaining: item.quota.windows['5h'].remaining, reset: item.quota.windows['5h'].reset_at },
              { minutes: 10080, remaining: item.quota.windows.weekly.remaining, reset: item.quota.windows.weekly.reset_at },
            ],
          };
        }
      }
      if (['总览', '团队', '自动化'].includes(page)) render();
      else {
        document.querySelectorAll('[data-meter]').forEach(node => {
          node.innerHTML = battery(node.dataset.meter);
        });
      }
      if (modal.open && $('qgDispatchAlert')) qgRefreshDispatchAlert();
    }
  } catch {
    // Keep last truthful snapshot on transient error.
  }
}

function minimumWakeEnabled(name, minutes) {
  return records('最小唤醒偏好').find(r=>r.who===name&&r.minutes===minutes)?.on === true;
}

function minimumWakeSection() {
  const hosts = ['Codex','Antigravity'].map(h=>[memberByHost(h),h]).filter(([name])=>name && names().includes(name));
  return hdr('额度恢复后最小唤醒') +
    '<p>各窗口默认关闭。当前只能保存偏好并核对额度，计时状态、宿主空闲和最低档尚未验真，自动唤醒停用。</p>' +
    hosts.map(([name,host])=>{
      const q = qgMember(name)?.quota;
      const prefs = [[300,'5h','5 小时'],[10080,'weekly','周额度']].map(([minutes,window,label])=>{
        const on = minimumWakeEnabled(name,minutes);
        const reset = q?.windows?.[window]?.reset_text || '未知';
        const fact = q?.status === 'ok' ? '预计重置 ' : '最近记录的重置时间 ';
        return `<div><small>${esc(label + ' · ' + fact + reset)}</small>
          ${btn('minimum-wake-pref',label + (on ? ' · 已允许' : ' · 关闭'),'clock',on?'active':'',name+'|'+minutes)}</div>`;
      }).join('');
      return `<section class="panel"><div class="flex">${person(name)}<strong>${esc(host)}</strong></div>
        <div class="tools">${prefs}</div><small>额度最后核验 ${esc(q?.read_at_text || '未知')}</small></section>`;
    }).join('');
}

function qgAutoSection() {
  const data = qgData();
  const members = db.members || [];
  const cards = members.map(mem => {
    const who = mem.name;
    const item = data.members?.[who];
    const badge = qgShortGateLabel(item);
    const q = item?.quota || { status: 'unknown', read_at_text: '未知', windows: {} };
    const pol = item?.policy || { '5h': {}, weekly: {} };
    const bnd = item?.boundary || { clear: true, active_tasks: [], queued_count: 0, queued_tasks: [] };
    const g = item?.gate || { state: '额度未知_暂停自动派工', reason: '尚未核验双窗口额度', triggered_windows: [], next_recovery_hint: '' };

    const winRow = (wk, title) => {
      const w = q.windows?.[wk] || {};
      const p = pol[wk] || {};
      const remTxt = q.status === 'ok' && w.remaining !== null && w.remaining !== undefined ? `${w.remaining}%` : '未知';
      const thrTxt = p.enabled && p.threshold !== null && p.threshold !== undefined
        ? `≤ ${p.threshold}%（已启用）`
        : (p.source === 'owner' ? '已关闭' : '待主人配置');
      const isHit = (g.triggered_windows || []).some(x => x.window === wk);
      return `<div class="qg-win ${isHit ? 'hit' : ''}">
        <div class="flex"><strong>${title}</strong><b class="${q.status !== 'ok' ? 'unk' : isHit ? 'bad' : ''}">${esc(remTxt)}</b></div>
        <small>门槛：${esc(thrTxt)}</small><small>预计重置：${esc(w.reset_text || '未知')}</small>
      </div>`;
    };

    const boundaryTxt = bnd.clear
      ? `安全边界清晰 · 待接队列 ${bnd.queued_count} 项（按原排序保留）`
      : `正在执行 ${bnd.active_tasks.map(x => x.id).join('、')}（绝不中断当前任务）`;

    return `<article class="panel qg-card">
      <div class="flex wrap">
        <div class="flex">${person(who)}<small>${esc(role(who))}</small></div>
        <span class="qg-pill qg-${badge.tone}">${esc(badge.text)}</span>
      </div>
      <div class="qg-wins">${winRow('5h', '5 小时窗口')}${winRow('weekly', '周窗口')}</div>
      <p class="qg-reason">${esc(g.reason)}</p>
      ${g.next_recovery_hint ? `<small class="qg-hint">${esc(g.next_recovery_hint)}</small>` : ''}
      <div class="qg-foot flex wrap">
        <small>最后核验：${esc(q.read_at_text || '未知')}　·　${esc(boundaryTxt)}</small>
        ${btn('qg-edit', '调整门槛 / 恢复设置', 'settings', '', who)}
      </div>
    </article>`;
  }).join('');

  const hist = (data.history || []).slice(0, 8);
  return (
    hdr('双窗口额度储备与任务边界停派',
      '<div class="tools">' + btn('qg-refresh', '刷新实读额度', 'refresh') + btn('folder', '门槛记录目录', 'folder', '', '11_额度门槛') + '</div>'
    ) +
    '<div class="sk-guard">' + icon('shield', 17) +
    '<span>所有成员的双窗口门槛默认「待配置」（不猜值），可在界面按需开启并设置百分比。先核对上一次任务已交付或停在安全边界，再读取本机已登录 CLI 的真实剩余量（无本地 CLI 时显示未知）；运行中绝不中断当前任务，达门槛或额度未知时暂停自动派单，未执行任务保持原序待接。</span></div>' +
    `<div class="grid qg-grid">${cards || empty('暂无已登记成员')}</div>` +
    (hist.length
      ? hdr('最近门槛调整与授权记录') + '<section class="panel">' + hist.map(h =>
        `<p class="qg-log-row"><small>${esc(h.time)} · ${esc(h.kind)} · ${esc(h.actor)}</small><br>${esc(h.summary)}</p>`
      ).join('') + '</section>'
      : '')
  );
}

function qgOpenPolicyModal(who) {
  const m = qgMember(who);
  const pol = m?.policy || { '5h': { enabled: false, threshold: null }, weekly: { enabled: false, threshold: null } };
  const q = m?.quota || { status: 'unknown', read_at_text: '未知', windows: {} };
  const g = m?.gate || { state: '额度未知_暂停自动派工', reason: '' };
  const s5 = pol['5h'] || {};
  const sw = pol.weekly || {};
  const w5 = q.windows?.['5h'] || {};
  const ww = q.windows?.weekly || {};

  const html = `<div class="excerpt"><div class="flex wrap"><strong>${esc(who)} · 当前状态：${esc(g.state)}</strong><small>最后核验：${esc(q.read_at_text || '未知')}</small></div><p>5 小时窗口：${q.status === 'ok' ? esc(w5.remaining + '%') : '未知'}（预计重置 ${esc(w5.reset_text || '未知')}）\n周窗口：${q.status === 'ok' ? esc(ww.remaining + '%') : '未知'}（预计重置 ${esc(ww.reset_text || '未知')}）</p><small>${esc(g.reason || '')}</small></div>` + `
    <fieldset class="qg-fieldset">
      <legend>5 小时额度接单门槛</legend>
      <label class="sk-checkline"><input type="checkbox" id="qgShortOn" ${s5.enabled ? 'checked' : ''}><span>启用 5 小时窗口门槛（剩余 ≤ 门槛即停派）</span></label>
      <label>5 小时剩余百分比门槛（0–100%，不启用可留空）
        <input type="number" id="qgShortThr" min="0" max="100" step="1" placeholder="待主人配置（不猜值）" value="${s5.threshold !== null && s5.threshold !== undefined ? esc(s5.threshold) : ''}">
      </label>
    </fieldset>
    <fieldset class="qg-fieldset">
      <legend>周额度接单门槛</legend>
      <label class="sk-checkline"><input type="checkbox" id="qgWeekOn" ${sw.enabled ? 'checked' : ''}><span>启用周窗口门槛（剩余 ≤ 门槛即停派）</span></label>
      <label>周剩余百分比门槛（0–100%，不启用可留空）
        <input type="number" id="qgWeekThr" min="0" max="100" step="1" placeholder="待主人配置（不猜值）" value="${sw.threshold !== null && sw.threshold !== undefined ? esc(sw.threshold) : ''}">
      </label>
    </fieldset>
    <label>调整 / 恢复说明（选填）
      <input id="qgPolicyNote" maxlength="400" placeholder="例如：主人调高至 15% / 临时关闭周门槛以恢复接单" value="">
    </label>
    <p class="hint">仅修改「${esc(who)}」本人门槛，不影响其他成员。运行中任务绝不中断；双窗口实际剩余严格高于全部已启用门槛（或主人调低/关闭门槛）后即自动恢复待接队列。</p>
    ${footer(btn('close', '取消') + btn('qg-save', '保存门槛设置', 'check', 'gold', who))}
  `;
  openBox(`双窗口额度门槛 · ${who}`, html);
}

async function qgSavePolicy(who) {
  const shortEnabled = $('qgShortOn')?.checked === true;
  const weeklyEnabled = $('qgWeekOn')?.checked === true;
  const sVal = $('qgShortThr')?.value?.trim() ?? '';
  const wVal = $('qgWeekThr')?.value?.trim() ?? '';
  if (shortEnabled && sVal === '') return notify('启用 5 小时门槛时，请明确填写 0–100 的百分比');
  if (weeklyEnabled && wVal === '') return notify('启用周门槛时，请明确填写 0–100 的百分比');
  const payload = {
    op: 'quota_guard',
    who,
    short_enabled: shortEnabled,
    short_threshold: sVal === '' ? null : Number(sVal),
    weekly_enabled: weeklyEnabled,
    weekly_threshold: wVal === '' ? null : Number(wVal),
    note: $('qgPolicyNote')?.value?.trim() || '',
  };
  await write(payload, pendingKey);
  await refreshQuotaEval(false);
}

function qgDispatchAlertHtml(ownerName, targetState = '待接手') {
  if (!ownerName || !['待接手', '进行中'].includes(targetState)) return '';
  const m = qgMember(ownerName);
  if (!m || !m.gate) return '';
  const g = m.gate;
  if (g.manual_intercept) {
    return `<div class="sk-guard bad qg-intercept-box">
      ${icon('alert', 18)}
      <div class="qg-intercept-body">
        <strong>双窗口额度门槛拦截 · ${esc(ownerName)}</strong>
        <p>${esc(g.reason)}</p>
        ${g.next_recovery_hint ? `<small>${esc(g.next_recovery_hint)}</small>` : ''}
        <div class="tools qg-intercept-tools">
          ${btn('qg-edit', '调整 ' + ownerName + ' 门槛', 'settings', '', ownerName)}
        </div>
        <label class="sk-checkline"><input type="checkbox" id="qgOverride"><span>主人授权：本次越过门槛手工派单并记入审计</span></label>
        <input id="qgOverrideReason" maxlength="300" placeholder="放行说明（选填，例如：主人明确批准先入队）" hidden>
      </div>
    </div>`;
  }
  if (m.quota?.status !== 'ok') {
    return `<div class="sk-guard warn qg-intercept-box">${icon('alert', 17)}<span>提示：${esc(ownerName)} 当前实读额度未知、门槛待主人配置；自动派工已暂停，本次手工派单仅入队待接。</span></div>`;
  }
  if (!m.boundary?.clear) {
    const running = (m.boundary.active_tasks || []).map(x => x.id).join('、');
    return `<div class="sk-guard qg-intercept-box">${icon('clock', 17)}<span>提示：${esc(ownerName)} 正在执行 ${esc(running)}（不会打断当前任务），新任务将按原排序留在「待接手」队列。</span></div>`;
  }
  return '';
}

function qgRefreshDispatchAlert() {
  const host = $('qgDispatchAlert');
  if (!host) return;
  const ownerEl = $('owner');
  const stateEl = $('state');
  const ownerName = ownerEl ? ownerEl.value : '';
  const stateVal = stateEl ? stateEl.value : '待接手';
  host.innerHTML = qgDispatchAlertHtml(ownerName, stateVal);
  const chk = $('qgOverride');
  if (chk) {
    chk.addEventListener('change', () => {
      const r = $('qgOverrideReason');
      if (r) r.hidden = !chk.checked;
    });
  }
}

function qgOverrideFields() {
  const chk = $('qgOverride');
  if (!chk || !chk.checked) return {};
  return {
    quota_override: true,
    override_reason: $('qgOverrideReason')?.value?.trim() || '主人确认本次越过额度门槛手工派单',
  };
}

async function handleQuotaAction(act, param) {
  switch (act) {
    case 'qg-edit':
      qgOpenPolicyModal(param);
      return true;
    case 'qg-save':
      await qgSavePolicy(param);
      return true;
    case 'qg-refresh':
      await readMeter(true);
      await refreshQuotaEval(true);
      notify('已刷新双窗口实读额度与门槛判定');
      return true;
    default:
      return false;
  }
}
