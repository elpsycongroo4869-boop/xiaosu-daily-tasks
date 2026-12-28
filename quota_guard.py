"""小苏的每日任务 · 可调双窗口额度储备与任务边界自动停派。

共享契约说明（与可选自动模型档位模块共用真实额度与调度契约，本模块仅做 T026 独立额度储备/边界停派判定，不混入模型选择逻辑）：
- 规则存储：共享目录下 `11_额度门槛/`（全 UTF-8 Markdown 只追加，不覆盖他人记录，并汇编可读总览）。
- 实读额度：仅复用既有本机 CLI 实读源（Antigravity CLI、Codex），零新增付费 API 或外部服务；不替主人猜测未知额度或未配置门槛。
- 默认策略：所有成员的 5 小时与周窗口门槛均默认为「待配置」（未启用，不替用户猜值）。
- 核心铁律：
  1. 先核对上一次任务是否已交付或停在安全边界（无进行中任务），再核对双窗口实时剩余百分比与最后核验时间；
  2. 运行中任务绝不因百分比下落或读取异常而强制中断，必须允许本单做完，完成后停止新增派单与领单；
  3. 任一已启用门槛满足 `remaining <= threshold` 即停派，明确显示触发窗口、实际余额、阈值、最后核验时间与预计重置时间；
  4. 额度未知/过期/不可读时明确显示「未知」，并暂停自动派工；
  5. 未执行任务保持原排序留在「待接手」，不丢失、不重复派单；
  6. 恢复条件：双窗口实际剩余严格高于全部已启用门槛（`remaining > threshold`），或主人授权修改/关闭门槛；手工派令明确拦截并允许主人显式授权越过或调整门槛。
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys
import time
import uuid

from actions import child, clean, ensure, locked, put
from ledger import snapshot
from member_hosts import QUOTA_SOURCES, host_for

SCHEMA_VERSION = 'quota-contract.v1'
AREA = '11_额度门槛'
INDEX_FILE = AREA + '/00_双窗口额度门槛总览.md'
KEY_RE = re.compile(r'^[a-f0-9]{32}$')
WINDOWS = (
    ('5h', 300, '5小时窗口'),
    ('weekly', 10080, '周窗口'),
)
WINDOW_BY_MINUTES = {300: '5h', 10080: 'weekly'}
WINDOW_LABEL = {'5h': '5小时窗口', 'weekly': '周窗口'}
DEFAULT_MAX_AGE_SECONDS = 300
DISPATCH_MAX_AGE_SECONDS = 120


def _now_str(ts: float | None = None) -> str:
    dt = datetime.fromtimestamp(time.time() if ts is None else ts)
    return dt.isoformat(' ', timespec='seconds')


def _fmt_ts(ts: int | float | None) -> str:
    if not isinstance(ts, (int, float)) or ts <= 0:
        return '未知'
    return datetime.fromtimestamp(ts).strftime('%Y-%m-%d %H:%M')


def _parse_threshold(value, enabled: bool) -> float | None:
    if value in (None, ''):
        ensure(not enabled, '启用窗口门槛时必须填写 0–100 之间的百分比')
        return None
    if isinstance(value, bool):
        raise ValueError('门槛百分比须为数字')
    try:
        num = round(float(value), 1)
    except (TypeError, ValueError) as exc:
        raise ValueError('门槛百分比须为 0–100 之间的数字') from exc
    ensure(0.0 <= num <= 100.0, '门槛百分比须在 0% 到 100% 之间')
    return num


def _default_policy(who: str) -> dict:
    return {
        '5h': {'enabled': False, 'threshold': None, 'configured': False, 'source': 'pending'},
        'weekly': {'enabled': False, 'threshold': None, 'configured': False, 'source': 'pending'},
        'updated_at': '',
        'updated_by': '',
        'note': '双窗口门槛默认待配置（由用户按需设定，不自动猜测）',
    }


def _read_records(root: Path, issues: list[str] | None = None) -> list[dict]:
    folder = child(root, AREA)
    if not folder.is_dir():
        return []
    out = []
    for p in sorted(folder.iterdir(), key=lambda x: x.name):
        if p.name.startswith(('.', '~')) or p.name == '00_双窗口额度门槛总览.md':
            continue
        if p.suffix.lower() != '.md' or p.is_symlink() or not p.is_file():
            continue
        try:
            raw = p.read_text('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
            if not raw.startswith('---\nrecord: '):
                continue
            head, body = raw.split('\n---\n', 1)
            row = json.loads(head.split('record: ', 1)[1])
            ensure(isinstance(row, dict) and row.get('kind'))
            row['file'] = p.relative_to(root).as_posix()
            row['body'] = body.strip()
            out.append(row)
        except (OSError, ValueError) as exc:
            if issues is not None:
                issues.append(f'{p.name} 额度门槛记录无法读取（{exc}）')
    return out


def _has_key(root: Path, key: str) -> bool:
    folder = child(root, AREA)
    if not folder.is_dir():
        return False
    return next(folder.glob(f'*_{key}.md'), None) is not None


def _write_record(root: Path, kind: str, slug: str, key: str, rec: dict, body: str) -> str:
    now = datetime.now()
    safe = re.sub(r'[^\w\u4e00-\u9fff-]', '_', slug)[:28] or 'item'
    name = f'{now:%Y%m%d_%H%M%S_%f}_{kind}_{safe}_{key}.md'
    path = child(root, f'{AREA}/{name}')
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(rec, kind=kind, key=key, recorded_at=now.isoformat(' ', timespec='seconds'))
    put(path, '---\nrecord: ' + json.dumps(payload, ensure_ascii=False) + '\n---\n\n' + body.strip())
    return path.relative_to(root).as_posix()


def get_policies(root: Path, doc: dict | None = None, issues: list[str] | None = None) -> tuple[dict[str, dict], list[dict]]:
    doc = doc if doc is not None else snapshot(root)
    rows = _read_records(root, issues)
    policies: dict[str, dict] = {}
    for m in doc['members']:
        policies[m['name']] = _default_policy(m['name'])
    for r in rows:
        if r.get('kind') != '门槛':
            continue
        who = r.get('who', '')
        if not who:
            continue
        short_en = bool(r.get('short_enabled'))
        week_en = bool(r.get('weekly_enabled'))
        short_thr = r.get('short_threshold')
        week_thr = r.get('weekly_threshold')
        policies[who] = {
            '5h': {
                'enabled': short_en,
                'threshold': round(float(short_thr), 1) if isinstance(short_thr, (int, float)) else None,
                'configured': short_en or isinstance(short_thr, (int, float)) or r.get('short_configured', False),
                'source': 'owner',
            },
            'weekly': {
                'enabled': week_en,
                'threshold': round(float(week_thr), 1) if isinstance(week_thr, (int, float)) else None,
                'configured': week_en or isinstance(week_thr, (int, float)) or r.get('weekly_configured', False),
                'source': 'owner',
            },
            'updated_at': r.get('recorded_at', ''),
            'updated_by': r.get('actor', '主人'),
            'note': r.get('note', ''),
        }
    return policies, rows


def get_policy(root: Path, who: str, doc: dict | None = None) -> dict:
    policies, _ = get_policies(root, doc)
    return policies.get(who, _default_policy(who))


def _compile_index(root: Path, doc: dict, policies: dict[str, dict]) -> None:
    lines = [
        '# 小苏的每日任务 · 双窗口额度门槛总览（自动汇编）',
        '',
        f'更新时间：{_now_str()}',
        '',
        '> 说明：实读额度与剩余百分比仅在本机实时读取，不写入网盘；此表仅汇总各成员已配置的双窗口停派门槛。未配置窗口不猜值。',
        '',
        '| 成员 | 5小时窗口门槛 | 周窗口门槛 | 最近修改 | 备注 |',
        '| :--- | :--- | :--- | :--- | :--- |',
    ]
    for m in doc['members']:
        who = m['name']
        pol = policies.get(who, _default_policy(who))
        s5 = pol['5h']
        sw = pol['weekly']
        t5 = f'≤ {s5["threshold"]:g}%（已启用）' if s5['enabled'] else ('已关闭' + (f'（曾设 {s5["threshold"]:g}%）' if s5['threshold'] is not None else '') if s5['source'] == 'owner' else '待主人配置')
        tw = f'≤ {sw["threshold"]:g}%（已启用）' if sw['enabled'] else ('已关闭' + (f'（曾设 {sw["threshold"]:g}%）' if sw['threshold'] is not None else '') if sw['source'] == 'owner' else '待主人配置')
        lines.append(f'| {who} | {t5} | {tw} | {pol.get("updated_at") or "默认"} | {pol.get("note") or "—"} |')
    put(child(root, INDEX_FILE), '\n'.join(lines), replace=True)


def read_platform_raw(host: str) -> dict:
    """Read real local platform quota without any paid API or external service."""
    if host == 'Antigravity':
        try:
            from recovery import agy_limits
            raw = agy_limits()
            if isinstance(raw, dict) and raw.get('windows'):
                return dict(raw, source='antigravity-cli')
            return {'source': 'antigravity-cli', 'error': '未读到 Antigravity Gemini 双窗口额度'}
        except Exception as exc:
            return {'source': 'antigravity-cli', 'error': f'读取失败：{exc}'}
    if host == 'Codex':
        try:
            from limits import read_limits
            raw = read_limits()
            if isinstance(raw, dict) and raw.get('windows'):
                return dict(raw, source='codex-app-server')
            return {'source': 'codex-app-server', 'error': '未读到 Codex 双窗口额度'}
        except Exception as exc:
            return {'source': 'codex-app-server', 'error': f'读取失败：{exc}'}
    return {'source': 'unconnected', 'error': '该成员宿主尚未接入本机实读源'}


def normalize_quota(who: str, raw: dict | None, now: float | None = None, max_age: int = DEFAULT_MAX_AGE_SECONDS, *, host: str = '') -> dict:
    now_ts = int(time.time() if now is None else now)
    source = (raw or {}).get('source') or QUOTA_SOURCES.get(host, 'unconnected')
    empty_windows = {
        '5h': {'minutes': 300, 'label': '5小时窗口', 'remaining': None, 'reset_at': None, 'reset_text': '未知'},
        'weekly': {'minutes': 10080, 'label': '周窗口', 'remaining': None, 'reset_at': None, 'reset_text': '未知'},
    }
    if not isinstance(raw, dict) or not raw.get('windows'):
        err = (raw or {}).get('error') or ('该成员尚未接入本机实读源' if source == 'unconnected' else '平台额度不可读或返回为空')
        return {
            'schema': SCHEMA_VERSION,
            'member': who,
            'status': 'unknown',
            'source': source,
            'read_at': None,
            'read_at_text': '未知',
            'age_seconds': None,
            'stale': False,
            'windows': empty_windows,
            'error': err,
        }

    read_at = raw.get('readAt') if raw.get('readAt') is not None else raw.get('read_at')
    if not isinstance(read_at, (int, float)) or isinstance(read_at, bool):
        return {
            'schema': SCHEMA_VERSION,
            'member': who,
            'status': 'unknown',
            'source': source,
            'read_at': None,
            'read_at_text': '未知',
            'age_seconds': None,
            'stale': True,
            'windows': empty_windows,
            'error': '缺少有效的最后核验时间',
        }
    read_at = int(read_at)
    age = now_ts - read_at
    if age < -5:
        return {
            'schema': SCHEMA_VERSION,
            'member': who,
            'status': 'unknown',
            'source': source,
            'read_at': read_at,
            'read_at_text': _fmt_ts(read_at),
            'age_seconds': age,
            'stale': True,
            'windows': empty_windows,
            'error': '核验时间戳异常（超前于本机时钟）',
        }

    parsed = {}
    for w in raw.get('windows') or []:
        if not isinstance(w, dict):
            continue
        mins = w.get('minutes')
        wk = WINDOW_BY_MINUTES.get(mins)
        rem = w.get('remaining')
        if not wk or not isinstance(rem, (int, float)) or isinstance(rem, bool):
            continue
        if not (0.0 <= float(rem) <= 100.0):
            continue
        reset_val = w.get('reset') if w.get('reset') is not None else w.get('reset_at')
        if reset_val is not None and (not isinstance(reset_val, (int, float)) or isinstance(reset_val, bool)):
            reset_val = None
        reset_ts = int(reset_val) if reset_val is not None else None
        parsed[wk] = {
            'minutes': mins,
            'label': WINDOW_LABEL[wk],
            'remaining': round(float(rem), 1),
            'reset_at': reset_ts,
            'reset_text': _fmt_ts(reset_ts),
        }

    if set(parsed.keys()) != {'5h', 'weekly'}:
        return {
            'schema': SCHEMA_VERSION,
            'member': who,
            'status': 'unknown',
            'source': source,
            'read_at': read_at,
            'read_at_text': _fmt_ts(read_at),
            'age_seconds': age,
            'stale': age > max_age,
            'windows': {wk: parsed.get(wk, empty_windows[wk]) for wk in ('5h', 'weekly')},
            'error': '双窗口数据不完整（须同时含 5 小时与周窗口）',
        }

    if age > max_age:
        return {
            'schema': SCHEMA_VERSION,
            'member': who,
            'status': 'unknown',
            'source': source,
            'read_at': read_at,
            'read_at_text': _fmt_ts(read_at),
            'age_seconds': age,
            'stale': True,
            'windows': parsed,
            'error': f'额度核验已过期（距今 {age} 秒），需重新实读',
        }

    for wk in ('5h', 'weekly'):
        rst = parsed[wk]['reset_at']
        if rst is not None and rst <= now_ts:
            return {
                'schema': SCHEMA_VERSION,
                'member': who,
                'status': 'unknown',
                'source': source,
                'read_at': read_at,
                'read_at_text': _fmt_ts(read_at),
                'age_seconds': age,
                'stale': True,
                'windows': parsed,
                'error': f'{WINDOW_LABEL[wk]}预计重置时间已过，需重新实读确认新窗口余额',
            }

    return {
        'schema': SCHEMA_VERSION,
        'member': who,
        'status': 'ok',
        'source': source,
        'read_at': read_at,
        'read_at_text': _fmt_ts(read_at),
        'age_seconds': max(0, age),
        'stale': False,
        'windows': parsed,
        'error': '',
    }


def read_quota(who: str, probe=None, now: float | None = None, max_age: int = DEFAULT_MAX_AGE_SECONDS, *, host: str = '') -> dict:
    try:
        raw = probe(who) if probe is not None else read_platform_raw(host or who)
    except Exception as exc:
        raw = {'error': f'额度读取异常：{exc}'}
    return normalize_quota(who, raw, now=now, max_age=max_age, host=host)


def inspect_boundary(doc: dict, who: str) -> dict:
    """Check whether member's previous task is delivered or at a safe boundary (no active '进行中' task)."""
    tasks = [t for t in doc['tasks'] if not t.get('duplicate') and t.get('owner') == who]
    active = [
        {'id': t['id'], 'title': t['title'], 'state': t['state'], 'priority': t['priority'], 'file': t['file'], 'updated': t['updated']}
        for t in tasks if t['state'] == '进行中'
    ]
    queued = [
        {'id': t['id'], 'title': t['title'], 'state': t['state'], 'priority': t['priority'], 'file': t['file'], 'created': t['created'], 'updated': t['updated']}
        for t in sorted((t for t in tasks if t['state'] == '待接手'), key=lambda x: (x['priority'], x['created'], x['id']))
    ]
    safe = sorted(
        (t for t in tasks if t['state'] in ('待拍板', '已完成', '已暂停')),
        key=lambda x: x['updated'],
        reverse=True,
    )
    last_safe = (
        {'id': safe[0]['id'], 'title': safe[0]['title'], 'state': safe[0]['state'], 'updated': safe[0]['updated']}
        if safe else None
    )
    return {
        'clear': len(active) == 0,
        'active_count': len(active),
        'active_tasks': active,
        'queued_count': len(queued),
        'queued_tasks': queued,
        'last_safe_boundary': last_safe,
    }


def evaluate_member(
    root: Path,
    who: str,
    doc: dict | None = None,
    *,
    raw_meter: dict | None = None,
    probe=None,
    now: float | None = None,
    max_age: int = DEFAULT_MAX_AGE_SECONDS,
    policy_override: dict | None = None,
) -> dict:
    """Shared quota/gear contract: inspect task boundary first, then evaluate dual-window quota thresholds."""
    now_ts = int(time.time() if now is None else now)
    doc = doc if doc is not None else snapshot(root)
    policy = policy_override if policy_override is not None else get_policy(root, who, doc)
    boundary = inspect_boundary(doc, who)
    host = host_for(doc, who)
    if raw_meter is not None:
        qsnap = normalize_quota(who, raw_meter, now=now_ts, max_age=max_age, host=host)
    elif probe is not None:
        qsnap = read_quota(who, probe=probe, now=now_ts, max_age=max_age, host=host)
    else:
        qsnap = normalize_quota(who, None, now=now_ts, max_age=max_age, host=host)

    any_enabled = bool(policy['5h']['enabled'] or policy['weekly']['enabled'])
    triggered = []
    exhausted = []
    if qsnap['status'] == 'ok':
        for wk, _mins, label in WINDOWS:
            wdata = qsnap['windows'][wk]
            rem = wdata['remaining']
            pol = policy[wk]
            if pol['enabled'] and pol['threshold'] is not None and rem <= pol['threshold']:
                triggered.append({
                    'window': wk,
                    'label': label,
                    'remaining': rem,
                    'threshold': pol['threshold'],
                    'reset_at': wdata['reset_at'],
                    'reset_text': wdata['reset_text'],
                })
            elif rem <= 0.0:
                exhausted.append({
                    'window': wk,
                    'label': label,
                    'remaining': rem,
                    'threshold': pol['threshold'],
                    'reset_at': wdata['reset_at'],
                    'reset_text': wdata['reset_text'],
                })

    quota_ok = qsnap['status'] == 'ok'
    quota_allows_new = quota_ok and not triggered and not exhausted
    boundary_clear = boundary['clear']

    def _fmt_triggers(items: list[dict]) -> str:
        parts = []
        for it in items:
            thr_txt = f' ≤ 门槛 {it["threshold"]:g}%' if it.get('threshold') is not None else '（额度已耗尽）'
            rst_txt = f'，预计重置 {it["reset_text"]}' if it.get('reset_text') and it['reset_text'] != '未知' else ''
            parts.append(f'{it["label"]}剩余 {it["remaining"]:g}%{thr_txt}{rst_txt}')
        return '；'.join(parts)

    next_hint = ''
    if triggered:
        conds = [f'{WINDOW_LABEL[wk]} > {policy[wk]["threshold"]:g}%' for wk in ('5h', 'weekly') if policy[wk]['enabled']]
        next_hint = f'等待双窗口恢复至 {" 且 ".join(conds)}，或由主人调整/关闭对应门槛后继续。'
    elif exhausted:
        next_hint = '等待额度窗口重置恢复大于 0% 后继续。'
    elif not quota_ok:
        next_hint = '重新成功读取真实双窗口额度后自动恢复；未配置门槛且无实读源的成员仅可手工派单入队。'

    if not boundary_clear:
        running_ids = '、'.join(t['id'] for t in boundary['active_tasks'])
        if triggered:
            state = '进行中_不打断'
            reason = f'正在执行 {running_ids}（绝不中断当前任务）；交付后将因 {_fmt_triggers(triggered)} 自动停止新派单与领单。'
        elif exhausted:
            state = '进行中_不打断'
            reason = f'正在执行 {running_ids}（绝不中断当前任务）；交付后将因 {_fmt_triggers(exhausted)} 自动停派。'
        elif not quota_ok:
            state = '进行中_不打断'
            reason = f'正在执行 {running_ids}（绝不中断当前任务）；当前额度未知（{qsnap["error"]}），交付后将暂停自动派工。'
        else:
            state = '进行中_不打断'
            reason = f'正在执行 {running_ids}，需先交付或停在安全边界后再判定下一单。'
    elif triggered:
        state = '已达门槛_自动停派'
        reason = f'已达额度门槛，自动停止分配及领取新任务：{_fmt_triggers(triggered)}。未执行任务按原排序留在待接手。'
    elif exhausted:
        state = '额度耗尽_自动停派'
        reason = f'额度已耗尽，自动停止分配及领取新任务：{_fmt_triggers(exhausted)}。'
    elif not quota_ok:
        state = '额度未知_暂停自动派工'
        reason = f'双窗口额度未知（{qsnap["error"]}），已暂停自动派工。' + ('已启用门槛无法核验，同时拦截自动领单与未经授权的手工派单。' if any_enabled else '门槛待主人配置。')
    else:
        state = '允许接单'
        w5 = qsnap['windows']['5h']
        ww = qsnap['windows']['weekly']
        tail = '（全部已启用门槛均已满足）' if any_enabled else '（当前门槛待主人配置，不猜值）'
        reason = f'任务边界清晰，5小时 {w5["remaining"]:g}% / 周 {ww["remaining"]:g}% 可接新单{tail}。'

    auto_dispatch_allowed = boundary_clear and quota_allows_new
    # Manual intercept triggers whenever enabled threshold is hit/unverifiable or quota is exhausted (0%).
    manual_intercept = bool(triggered or exhausted or (not quota_ok and any_enabled))
    # Claim is blocked if running task exists, threshold hit, exhausted, or enabled threshold cannot be verified.
    claim_allowed = boundary_clear and not manual_intercept
    strict_claim_allowed = auto_dispatch_allowed

    return {
        'schema': SCHEMA_VERSION,
        'member': who,
        'evaluated_at': now_ts,
        'evaluated_at_text': _fmt_ts(now_ts),
        'boundary': boundary,
        'policy': policy,
        'quota': qsnap,
        'gate': {
            'state': state,
            'auto_dispatch_allowed': auto_dispatch_allowed,
            'claim_allowed': claim_allowed,
            'strict_claim_allowed': strict_claim_allowed,
            'manual_intercept': manual_intercept,
            'interrupt_running': False,  # Hard invariant: never interrupt an in-progress task.
            'will_pause_after_current': (not quota_allows_new),
            'any_threshold_enabled': any_enabled,
            'triggered_windows': triggered,
            'exhausted_windows': exhausted,
            'reason': reason,
            'next_recovery_hint': next_hint,
        },
    }


def check_manual_dispatch(
    root: Path,
    who: str,
    doc: dict,
    *,
    raw_meter: dict | None = None,
    probe=None,
    now: float | None = None,
    override: bool = False,
    override_reason: str = '',
    actor: str = '主人',
    max_age: int = DEFAULT_MAX_AGE_SECONDS,
) -> dict:
    """Check whether a manual dispatch to `who` should be intercepted or explicitly overridden by owner."""
    decision = evaluate_member(root, who, doc, raw_meter=raw_meter, probe=probe, now=now, max_age=max_age)
    gate = decision['gate']
    if not gate['manual_intercept']:
        return {'allowed': True, 'overridden': False, 'decision': decision}
    if override:
        ensure(actor == '主人', '仅主人可授权越过额度门槛手工派单')
        reason = clean(override_reason or '主人确认本次越过额度门槛手工派单', 300)
        return {'allowed': True, 'overridden': True, 'override_reason': reason, 'decision': decision}
    raise ValueError(
        f'【额度门槛拦截】{who}：{gate["reason"]} '
        f'{gate["next_recovery_hint"]} 如需强制派单，请调整门槛或由主人显式授权本次放行。'
    )


def save_policy(root: Path, b: dict, actor: str = '主人') -> str:
    """Append-only save for per-member dual-window quota thresholds (11_额度门槛/)."""
    key = clean(b.get('key'), 32)
    ensure(KEY_RE.fullmatch(key), '每次写入须提供 32 位小写十六进制 key')
    with locked(root):
        ensure(child(root, '00_白板数据').is_dir(), '共享库未连接，操作未提交')
        if _has_key(root, key):
            return '该次额度门槛操作已记录'
        doc = snapshot(root)
        names = [m['name'] for m in doc['members']]
        ensure(actor == '主人', '仅主人可调整或关闭成员额度门槛')
        who = clean(b.get('who'), 24)
        ensure(who in names, '成员未在团队中登记')

        short_enabled = b.get('short_enabled') is True
        weekly_enabled = b.get('weekly_enabled') is True
        short_threshold = _parse_threshold(b.get('short_threshold'), short_enabled)
        weekly_threshold = _parse_threshold(b.get('weekly_threshold'), weekly_enabled)
        note = clean(b.get('note', ''), 400, True)

        rec = dict(
            actor=actor,
            who=who,
            short_enabled=short_enabled,
            short_threshold=short_threshold,
            short_configured=True,
            weekly_enabled=weekly_enabled,
            weekly_threshold=weekly_threshold,
            weekly_configured=True,
            note=note,
        )
        s5_txt = f'启用（≤ {short_threshold:g}% 停派）' if short_enabled else '关闭'
        sw_txt = f'启用（≤ {weekly_threshold:g}% 停派）' if weekly_enabled else '关闭'
        body = (
            f'# 双窗口额度门槛调整 · {who}\n\n'
            f'- 操作人：{actor}\n'
            f'- 5小时窗口门槛：{s5_txt}\n'
            f'- 周窗口门槛：{sw_txt}\n'
            + (f'- 说明：{note}\n' if note else '')
        )
        _write_record(root, '门槛', who, key, rec, body)
        policies, _ = get_policies(root, doc)
        _compile_index(root, doc, policies)
        return f'已更新 {who} 双窗口门槛（5小时：{s5_txt}；周：{sw_txt}）'


def record_override(root: Path, who: str, tid: str, reason: str, decision: dict, key: str, actor: str = '主人') -> str:
    """Write an append-only audit record when owner explicitly overrides a manual dispatch intercept."""
    rec_key = clean(key, 32)
    ensure(KEY_RE.fullmatch(rec_key), '无效的幂等键')
    if _has_key(root, rec_key):
        return ''
    gate = decision['gate']
    rec = dict(
        actor=actor,
        who=who,
        tid=tid,
        reason=clean(reason, 300),
        gate_state=gate['state'],
        triggered_windows=gate['triggered_windows'],
        quota_status=decision['quota']['status'],
    )
    body = (
        f'# 主人授权手工越过额度门槛 · {who} / {tid or "新任务"}\n\n'
        f'- 授权原因：{rec["reason"]}\n'
        f'- 当时门槛状态：{gate["state"]}\n'
        f'- 详情：{gate["reason"]}\n'
    )
    return _write_record(root, '授权', f'{who}_{tid or "new"}', rec_key, rec, body)


def view(root: Path, doc: dict | None = None, meters: dict[str, dict] | None = None, now: float | None = None) -> dict:
    """Build full UI/API view of dual-window thresholds, live gate decisions, and audit history."""
    issues: list[str] = []
    doc = doc if doc is not None else snapshot(root)
    policies, rows = get_policies(root, doc, issues)
    meters = meters or {}
    now_ts = int(time.time() if now is None else now)

    members_out = {}
    for m in doc['members']:
        who = m['name']
        raw = meters.get(who)
        members_out[who] = evaluate_member(
            root, who, doc,
            raw_meter=raw,
            now=now_ts,
            policy_override=policies.get(who, _default_policy(who)),
        )

    history = [
        {
            'kind': r.get('kind', ''),
            'who': r.get('who', ''),
            'actor': r.get('actor', ''),
            'time': r.get('recorded_at', ''),
            'summary': (
                f'{r.get("who")}：5h {"≤"+str(r.get("short_threshold"))+"%" if r.get("short_enabled") else "关闭"} / '
                f'周 {"≤"+str(r.get("weekly_threshold"))+"%" if r.get("weekly_enabled") else "关闭"}'
                + (f'（{r.get("note")}）' if r.get('note') else '')
                if r.get('kind') == '门槛'
                else f'{r.get("who")} / {r.get("tid") or "新单"} · {r.get("reason", "")}'
            ),
            'file': r.get('file', ''),
        }
        for r in reversed(rows[-20:])
    ]
    return {
        'schema': SCHEMA_VERSION,
        'area': AREA,
        'evaluated_at': now_ts,
        'members': members_out,
        'history': history,
        'issues': issues,
    }


def policy_summary(root: Path, who: str, doc: dict | None = None) -> dict:
    """Fast filesystem-only summary (no CLI subprocess) for room.py inbox."""
    doc = doc if doc is not None else snapshot(root)
    return {
        'schema': SCHEMA_VERSION,
        'member': who,
        'policy': get_policy(root, who, doc),
        'boundary': inspect_boundary(doc, who),
    }


def _cli():
    from board import locate
    p = argparse.ArgumentParser(description='小苏的每日任务 · 双窗口额度储备与任务边界判定')
    p.add_argument('action', choices=['status', 'set-policy'])
    p.add_argument('--root', type=Path, default=locate())
    p.add_argument('--who', default='')
    p.add_argument('--key', default='')
    p.add_argument('--short-enabled', action='store_true')
    p.add_argument('--short-threshold', type=float, default=None)
    p.add_argument('--weekly-enabled', action='store_true')
    p.add_argument('--weekly-threshold', type=float, default=None)
    p.add_argument('--note', default='')
    p.add_argument('--quota-json', default='', help='仅用于隔离模拟测试注入双窗口 JSON，不访问真实平台')
    p.add_argument('--live', action='store_true', help='实时读取本机已授权 CLI 双窗口额度')
    a = p.parse_args()
    try:
        if a.action == 'set-policy':
            key = a.key or uuid.uuid4().hex
            msg = save_policy(a.root, dict(
                key=key,
                who=a.who,
                short_enabled=a.short_enabled,
                short_threshold=a.short_threshold,
                weekly_enabled=a.weekly_enabled,
                weekly_threshold=a.weekly_threshold,
                note=a.note,
            ), actor='主人')
            print(json.dumps({'message': msg, 'key': key}, ensure_ascii=False))
            return
        doc = snapshot(a.root)
        meters = {}
        if a.quota_json:
            injected = json.loads(a.quota_json)
            if isinstance(injected, dict) and 'windows' in injected and a.who:
                meters[a.who] = injected
            elif isinstance(injected, dict):
                meters = injected
        elif a.live:
            targets = [a.who] if a.who else [m['name'] for m in doc['members']]
            for w in targets:
                meters[w] = read_platform_raw(host_for(doc, w))
        if a.who:
            res = evaluate_member(a.root, a.who, doc, raw_meter=meters.get(a.who))
        else:
            res = view(a.root, doc, meters=meters)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    _cli()
