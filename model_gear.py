"""Lightweight transparent model/gear scheduling rules, auto-gear switches & manual locks.
- Upward bias for important / high-rework / architecture / acceptance tasks (never silently downgrades).
- Task actual_runtime NEVER backfills from member's last runtime; verified ONLY on exact (tid, who, task_version)
  receipt with non-empty model, source, and verified_at.
- CLI flag support != SKU availability: any (model, effort) not in host-verified SKU set (including manual locks
  of unknown combinations) is explicitly marked unverified & blocked, never silently substituted.
- Nine-Yin / fair-comparison experiment keywords NEVER auto-pick High; without an explicit task lock,
  explicitly blocks as '待确认' to prevent distorting experimental controls.
- Unknown or insufficient quota NEVER claims auto-dispatchable; explicitly blocks.
- Rule-only transparent policy: never switches real models, never invokes paid APIs, never mutates user host config.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse, json, re
from actions import ensure, clean, locked, version as task_version
from ledger import snapshot
import studio
from member_hosts import host_for

VERSION = '0.5.16-open-source-preview'
PHASES = ('初期架构', '核心开发', '成熟维护')

HOST_CAPS = {
    'Antigravity': {
        'host': 'Antigravity CLI',
        'supports_auto_switch': True,
        'verified_flags': '--model / --effort（具体 SKU 须由宿主只读能力清单核实）',
        'sku_note': 'CLI 参数支持不等同于具体 SKU 可用；Hydrogen/Neon/Hive 等具体型号与档位未获宿主只读清单核实前均标未核且阻塞。',
        'tiers': {
            'light':    ('Gemini Hydrogen', 'Medium'),
            'standard': ('Gemini Neon', 'Medium'),
            'high':     ('Gemini Neon', 'High'),
            'xhigh':    ('Gemini Neon', 'XHigh'),
        },
    },
    'Codex': {
        'host': 'Codex CLI',
        'supports_auto_switch': False,
        'verified_flags': '未启用白板自动切档（仅透明建议）',
        'sku_note': 'Astra 中/高/超高按开发阶段建议；白板不直接切换真实模型。',
        'tiers': {
            'light':    ('Astra', 'Medium'),
            'standard': ('Astra', 'Medium'),
            'high':     ('Astra', 'High'),
            'xhigh':    ('Astra', 'XHigh'),
        },
    },
    'Gemini': {
        'host': 'Gemini 客户端/网页',
        'supports_auto_switch': False,
        'verified_flags': '宿主不支持程序自动切档',
        'sku_note': '仅展示规则建议与可核实状态，不自动切换。',
        'tiers': {
            'light':    ('Gemini 网页/客户端默认', '常规'),
            'standard': ('Gemini 网页/客户端默认', '常规'),
            'high':     ('Gemini 网页/客户端高阶', '高'),
            'xhigh':    ('Gemini 网页/客户端高阶', '高'),
        },
    },
    'Dots': {
        'host': '云端秘书',
        'supports_auto_switch': False,
        'verified_flags': '宿主不支持白板切档',
        'sku_note': '秘书调度由独立宿主管理，白板仅只读展示。',
        'tiers': {
            'light':    ('宿主默认', '未核实'),
            'standard': ('宿主默认', '未核实'),
            'high':     ('宿主默认', '未核实'),
            'xhigh':    ('宿主默认', '未核实'),
        },
    },
}

LOCK_RE = re.compile(r'九阴真经|独立盲窗|同题对照|公平对照|盲测|实验协议')
XHIGH_RE = re.compile(r'总架构|重构架构|深度审计|DA-001|核心框架')
HIGH_RE = re.compile(r'架构|核心|重要|关键|机制|Skill|安全|排障|验收|复杂|故障|漏洞|并发|回滚|修复')
LIGHT_RE = re.compile(r'读取|搬运|格式整理|状态查询|报数|同步索引|查重|列表|只读检查')


def _fmt_gear(model, effort):
    if not model:
        return '未知（未核实）'
    return f'{model} · {effort}' if effort else str(model)


def _has_runtime_evidence(row):
    """Require the explicit observation time, never the record creation time."""
    for key in ('who', 'model', 'source', 'verified_at'):
        value = row.get(key)
        if not isinstance(value, str) or not value.strip():
            return False
    stamp = row['verified_at']
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]{1,6})?)?(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])?', stamp):
        return False
    try:
        observed = datetime.fromisoformat(stamp)
        # Offset-free timestamps follow the board's local datetime convention.
        return observed.astimezone(timezone.utc) <= datetime.now(timezone.utc)
    except (ValueError, OverflowError, OSError):
        return False


def _member_configs(rows, members, doc=None):
    cfg = {}
    for m in members:
        name = m['name']
        host = host_for(doc, name) if doc else (name if name in HOST_CAPS else '')
        cap = HOST_CAPS.get(host, {
            'host': '未知宿主', 'supports_auto_switch': False, 'verified_flags': '未知', 'sku_note': '未核实宿主能力',
            'tiers': {'light': ('未知', ''), 'standard': ('未知', ''), 'high': ('未知', ''), 'xhigh': ('未知', '')},
        })
        cfg[name] = dict(
            who=name,
            host=cap['host'],
            supports_auto_switch=cap['supports_auto_switch'],
            verified_flags=cap['verified_flags'],
            sku_note=cap['sku_note'],
            auto_enabled=False,
            phase='核心开发',
            lock_model='',
            lock_effort='',
            lock_reason='',
            updated_at='',
            runtime_model='',
            runtime_effort='',
            runtime_source='',
            runtime_verified_at='',
        )
    for r in rows:
        k = r.get('kind')
        w = r.get('who', '')
        if k == '成员档位' and w in cfg:
            cfg[w].update(
                auto_enabled=bool(r.get('auto_enabled', False)),
                phase=r.get('phase') if r.get('phase') in PHASES else cfg[w]['phase'],
                lock_model=r.get('lock_model', ''),
                lock_effort=r.get('lock_effort', ''),
                lock_reason=r.get('text', ''),
                updated_at=r.get('time', ''),
            )
        elif k == '实查档位' and w in cfg and not r.get('tid'):
            if _has_runtime_evidence(r):
                cfg[w].update(
                    runtime_model=r.get('model', ''),
                    runtime_effort=r.get('effort', ''),
                    runtime_source=r.get('source', ''),
                    runtime_verified_at=r['verified_at'],
                )
    return cfg


def _task_locks_and_runtime(rows):
    locks = {}
    runtimes = {}
    for r in rows:
        k = r.get('kind')
        tid = r.get('tid', '')
        if not tid:
            continue
        if k == '任务锁档':
            if r.get('locked'):
                locks[tid] = dict(
                    model=r.get('model', ''),
                    effort=r.get('effort', ''),
                    reason=r.get('text', ''),
                    time=r.get('time', ''),
                )
            else:
                locks.pop(tid, None)
        elif k == '实查档位' and _has_runtime_evidence(r):
            runtimes.setdefault(tid, []).append(dict(
                who=r.get('who', ''),
                task_version=r.get('task_version', ''),
                model=r.get('model', ''),
                effort=r.get('effort', ''),
                source=r.get('source', ''),
                verified_at=r['verified_at'],
            ))
    return locks, runtimes


def _match_task_runtime(task, records_for_tid):
    """ONLY accept a receipt matching the exact same task, executor, and task version with source & verified_at."""
    who = task.get('owner', '')
    tver = task.get('version') or task_version(task)
    for r in reversed(records_for_tid or []):
        if (
            r.get('who') == who
            and r.get('task_version') == tver
            and _has_runtime_evidence(r)
        ):
            return r
    return None


def _classify_tier(task, phase, peer_low_quota=False):
    text = f"{task.get('title', '')}\n{task.get('goal', '')}"
    pri = task.get('priority', 'P2')
    if LOCK_RE.search(text):
        return 'experiment_pending', '命中九阴真经/公平对照实验关键词，禁止自动选档覆盖原实验档位，须主人显式锁档', True
    if pri == 'P0' or XHIGH_RE.search(text) or (phase == '初期架构' and HIGH_RE.search(text)):
        return 'xhigh', '初期架构/高危核心任务，向上选档至极高档以降低返工总成本', False
    if pri == 'P1' or HIGH_RE.search(text) or phase == '初期架构':
        why = 'Codex 额度告急由 Antigravity 承接关键任务，优先向上选高档' if peer_low_quota else '重要功能/关键开发，默认向上选档以降低返工成本'
        return 'high', why, False
    if LIGHT_RE.search(text) and len(text) < 400:
        return 'light', '确定性轻活（读取/格式/查询），允许建议轻量档位', False
    if peer_low_quota:
        return 'high', 'Codex 额度告急由 Antigravity 承接功能开发，优先向上选高档', False
    if phase == '成熟维护':
        return 'standard', '成熟期普通维护，建议标准中档', False
    return 'high', '普通功能边界尚不明确，按主人偏好默认向上选档防返工', False


def evaluate_task(task, member_cfg, task_lock, task_runtime_list, qg_member=None, peer_low_quota=False, verified_skus=None, doc=None):
    who = task.get('owner', '')
    host = host_for(doc, who) if (who and doc) else (who if who in HOST_CAPS else '')
    mcfg = member_cfg.get(who) if who else None
    cap = HOST_CAPS.get(host) if host else None
    phase = mcfg['phase'] if mcfg else '核心开发'
    tier, tier_reason, is_experiment = _classify_tier(task, phase, peer_low_quota=(host == 'Antigravity' and peer_low_quota))

    if is_experiment:
        rec_model, rec_effort = '', ''
        rec_label = '待确认（实验/九阴须显式指定）'
    elif cap and tier in cap['tiers']:
        rec_model, rec_effort = cap['tiers'][tier]
        rec_label = _fmt_gear(rec_model, rec_effort)
    else:
        rec_model, rec_effort = '', ''
        rec_label = '未知（未指定成员）'

    recommended = dict(tier=tier, model=rec_model, effort=rec_effort, label=rec_label, reason=tier_reason)

    # Task actual runtime: STRICTLY same task + same executor + same version + source + verified_at (NEVER backfill from member!)
    rt = _match_task_runtime(task, task_runtime_list)
    actual_runtime = dict(
        verified=bool(rt),
        model=rt['model'] if rt else '',
        effort=rt.get('effort', '') if rt else '',
        label=_fmt_gear(rt['model'], rt.get('effort', '')) if rt else '未知（未核实）',
        source=rt['source'] if rt else '',
        verified_at=rt['verified_at'] if rt else '',
    )
    # Member's last runtime shown SEPARATELY as non-authoritative reference only
    member_last_runtime = dict(
        label=_fmt_gear(mcfg['runtime_model'], mcfg['runtime_effort']) if mcfg and mcfg['runtime_model'] else '未知（未核实）',
        verified_at=mcfg['runtime_verified_at'] if mcfg else '',
        source=mcfg['runtime_source'] if mcfg else '',
    )

    # Selection precedence: task manual lock > experiment pending gate > member manual lock > member auto_enabled
    status = 'ok'
    blocked = False
    blocked_reason = ''
    locked_flag = False
    lock_source = ''
    sel_model, sel_effort, sel_reason = '', '', ''

    if task_lock:
        locked_flag = True
        lock_source = '任务手动锁定'
        sel_model, sel_effort = task_lock['model'], task_lock['effort']
        sel_reason = task_lock.get('reason') or '主人手动锁定本单档位（最高优先级）'
    elif is_experiment:
        locked_flag = True
        lock_source = '实验/九阴待确认'
        sel_model, sel_effort = '', ''
        sel_reason = tier_reason
        blocked = True
        status = 'awaiting_experiment_lock'
        blocked_reason = '命中九阴真经/公平对照实验规则，禁止自动选档造成对照失真；请主人先手动锁定本任务确切档位'
    elif mcfg and mcfg['lock_model']:
        locked_flag = True
        lock_source = '成员手动锁定'
        sel_model, sel_effort = mcfg['lock_model'], mcfg['lock_effort']
        sel_reason = mcfg.get('lock_reason') or f'主人手动锁定 {who} 档位'
    elif mcfg and mcfg['auto_enabled']:
        sel_model, sel_effort = rec_model, rec_effort
        sel_reason = '自动挡已开启 · ' + tier_reason
    else:
        sel_model, sel_effort = '', ''
        sel_reason = '成员自动挡已关闭，保持人工/宿主当前档位（不自动改档）'

    # Host capability gate check (when auto-switch would apply)
    if not blocked and mcfg and mcfg['auto_enabled'] and not locked_flag and not mcfg['supports_auto_switch']:
        blocked = True
        status = 'unsupported_host'
        blocked_reason = f'{who} 宿主（{mcfg["host"]}）不支持白板自动切换档位，仅展示建议、绝不伪造切换'

    # Quota gate check: BOTH insufficient AND unknown quota MUST block auto-dispatch (NEVER silently downgrade!)
    if not blocked and (sel_model or (mcfg and mcfg['auto_enabled'])):
        gate = (qg_member or {}).get('gate') if isinstance(qg_member, dict) else None
        allowed = gate.get('auto_dispatch_allowed') if isinstance(gate, dict) else None
        if allowed is False:
            blocked = True
            status = 'blocked_quota'
            blocked_reason = gate.get('reason') or '剩余额度不足或达门槛，明确阻塞（严禁静默降档）'
        elif allowed is not True:
            blocked = True
            status = 'unknown_quota'
            blocked_reason = '成员额度未知或未实查，不可宣称可自动派单，请先实查双额度'

    # Host-verified SKU gate: CLI flag support != specific (model, effort) SKU verified!
    host_verified = set((verified_skus or {}).get(who) or ())
    sku_verified = bool(sel_model and (sel_model, sel_effort) in host_verified)
    if not blocked and sel_model and not sku_verified:
        blocked = True
        status = 'unverified_sku'
        blocked_reason = f'目标模型/档位（{_fmt_gear(sel_model, sel_effort)}）尚未从当前宿主只读能力清单核实，明确阻塞且不静默替代'

    selected = dict(
        model=sel_model,
        effort=sel_effort,
        label=_fmt_gear(sel_model, sel_effort) if sel_model else ('待确认（实验须显式锁档）' if is_experiment else '未自动选档（人工决定）'),
        reason=sel_reason,
        locked=locked_flag,
        lock_source=lock_source,
        sku_verified=sku_verified,
    )
    return dict(
        tid=task['id'],
        owner=who,
        status=status,
        blocked=blocked,
        blocked_reason=blocked_reason,
        recommended=recommended,
        selected=selected,
        actual_runtime=actual_runtime,
        member_last_runtime=member_last_runtime,
    )


def view(root, doc, rows=None, qg_view=None, verified_skus=None):
    rows = studio.entries(root) if rows is None else rows
    mcfgs = _member_configs(rows, doc['members'], doc=doc)
    tlocks, truntimes = _task_locks_and_runtime(rows)
    qg_members = (qg_view or {}).get('members') or {}
    codex_who = (doc.get('host_members') or {}).get('Codex', 'Codex')
    codex_gate = (qg_members.get(codex_who) or {}).get('gate') or {}
    peer_low = (codex_gate.get('auto_dispatch_allowed') is False)

    tasks_out = {}
    for t in doc['tasks']:
        if t.get('duplicate'):
            continue
        who = t.get('owner', '')
        tasks_out[t['id']] = evaluate_task(
            t,
            mcfgs,
            tlocks.get(t['id']),
            truntimes.get(t['id']),
            qg_member=qg_members.get(who),
            peer_low_quota=peer_low,
            verified_skus=verified_skus,
            doc=doc,
        )
    return dict(
        version=VERSION,
        phases=list(PHASES),
        members=mcfgs,
        tasks=tasks_out,
    )


def save_member_gear(root, b, who='主人'):
    with locked(root):
        doc = snapshot(root)
        ensure(who in ('主人', doc['secretary']), '本机工作流角色约束：仅主人或秘书可调整成员档位设置（非强身份认证）')
        target = clean(b.get('who', ''), 16)
        ensure(target in {m['name'] for m in doc['members']}, '未知成员：' + target)
        phase = b.get('phase', '核心开发')
        ensure(phase in PHASES, '无效开发阶段')
        auto_on = b.get('auto_enabled') is True
        lock_model = clean(b.get('lock_model', ''), 40, True)
        lock_effort = clean(b.get('lock_effort', ''), 24, True)
        note = clean(b.get('text', ''), 240, True)
        studio.append(
            root,
            '成员档位',
            note or (f'自动挡{"开启" if auto_on else "关闭"} · 阶段 {phase}' + (f' · 手动锁定 {_fmt_gear(lock_model, lock_effort)}' if lock_model else '')),
            who=target,
            auto_enabled=auto_on,
            phase=phase,
            lock_model=lock_model,
            lock_effort=lock_effort,
            actor=who,
            req_key=clean(b.get('key', ''), 32, True),
        )
        return dict(message=f'已保存 {target} 的档位规则（仅白板策略记录，未自动切换真实宿主模型）')


def save_task_lock(root, b, who='主人'):
    with locked(root):
        doc = snapshot(root)
        ensure(who in ('主人', doc['secretary']), '本机工作流角色约束：仅主人或秘书可锁定任务档位（非强身份认证）')
        tid = clean(b.get('tid', ''), 20)
        ensure(any(t['id'] == tid and not t['duplicate'] for t in doc['tasks']), '未找到任务：' + tid)
        locked_flag = b.get('locked') is True
        model = clean(b.get('model', ''), 40, True)
        effort = clean(b.get('effort', ''), 24, True)
        reason = clean(b.get('text', ''), 240, True)
        if locked_flag:
            ensure(bool(model), '锁定任务档位须填写目标模型名')
        studio.append(
            root,
            '任务锁档',
            reason or (f'手动锁定为 {_fmt_gear(model, effort)}' if locked_flag else '解除任务手动锁档'),
            tid=tid,
            locked=locked_flag,
            model=model if locked_flag else '',
            effort=effort if locked_flag else '',
            actor=who,
            req_key=clean(b.get('key', ''), 32, True),
        )
        return dict(message=f'已{"锁定" if locked_flag else "解除"} {tid} 手动档位')


def handle(root, b, who='主人'):
    act = b.get('action', '')
    if act == 'member':
        return save_member_gear(root, b, who=who)
    if act == 'task_lock':
        return save_task_lock(root, b, who=who)
    raise ValueError('不支持的档位调度操作')


if __name__ == '__main__':
    from board import locate
    p = argparse.ArgumentParser(description='Model/gear rule evaluator CLI')
    p.add_argument('--root', type=Path, default=locate())
    a = p.parse_args()
    doc = snapshot(a.root)
    print(json.dumps(view(a.root, doc), ensure_ascii=False, indent=2))
