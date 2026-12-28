"""小苏的每日任务 · 统一 Skill 版本库。
全 Markdown 共享库，只追加不覆盖，零外部服务与模型 API 费用。
"""
from __future__ import annotations

from datetime import datetime
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import uuid

from actions import child, clean, ensure, locked, put
from ledger import snapshot
import studio

AREA = '10_技能版本库'
CATALOG_DIR = AREA + '/01_正式清单'
STATUS_DIR = AREA + '/02_成员状态'
DELEGATE_DIR = AREA + '/03_同步委托'
RECEIPT_DIR = AREA + '/04_同步回执'
INDEX_FILE = AREA + '/00_公司正式Skill清单.md'
WATCH_DIRS = (AREA, CATALOG_DIR, STATUS_DIR, DELEGATE_DIR, RECEIPT_DIR)

SCHEMA = 'skill-registry/v1'
SKILL_ID_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{0,63}$')
SHA256_RE = re.compile(r'^[a-f0-9]{64}$')
KEY_RE = re.compile(r'^[a-f0-9]{32}$')

SOURCE_TYPES = ('共享网盘', 'Git仓库', '本地授权包', '手工核对')
INSTALL_METHODS = ('按需目录同步', '只读网盘引用', '宿主导入命令', '手工核对')
POLICIES = ('选装', '必装', '禁用')
DECLARED_STATUSES = ('已安装', '未安装', '未核实', '无法安装')
DELEGATE_SCOPES = ('by_member', 'by_skill', 'single', 'onboarding', 'rollback')
DELEGATE_ACTIONS = ('sync', 'verify', 'rollback')
RECEIPT_OUTCOMES = ('已完成', '已阻塞_独立版保护', '校验失败', '无法安装', '已取消')
DEFAULT_ROLES = ('秘书', '工程开发', '测试验收', '文案设计', '成员')


def _now_str():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _safe_slug(text, limit=40):
    s = re.sub(r'[^\w一-龥.-]+', '_', str(text or '')).strip('_')
    return s[:limit] or 'item'


def _read_records(root, rel_dir, issues):
    folder = child(root, rel_dir)
    if not folder.is_dir():
        return []
    out = []
    for p in sorted(folder.glob('*.md')):
        if p.name.startswith('.') or p.is_symlink() or not p.is_file():
            continue
        try:
            raw = p.read_text('utf-8-sig').replace('\r\n', '\n')
            if not raw.startswith('---\nrecord: '):
                issues.append(f'{rel_dir}/{p.name} 缺少技能库结构头，已跳过')
                continue
            head, sep, body = raw.partition('\n---\n')
            if not sep:
                issues.append(f'{rel_dir}/{p.name} 结构头未闭合，已跳过')
                continue
            row = json.loads(head.split('record: ', 1)[1])
            ensure(isinstance(row, dict) and row.get('kind'))
            row.setdefault('file', p.relative_to(root).as_posix())
            row.setdefault('body', body.strip())
            out.append(row)
        except (OSError, ValueError, TypeError) as exc:
            issues.append(f'{rel_dir}/{p.name} 读取失败（{exc}）')
    return out


def _has_key(root, key):
    for rel in (CATALOG_DIR, STATUS_DIR, DELEGATE_DIR, RECEIPT_DIR):
        folder = child(root, rel)
        if folder.is_dir() and next(folder.glob(f'*_{key}.md'), None):
            return True
    return False


def _write_record(root, rel_dir, prefix, slug, key, record, body=''):
    now = datetime.now()
    stamp = now.strftime('%Y%m%d_%H%M%S_%f')
    folder = child(root, rel_dir)
    folder.mkdir(parents=True, exist_ok=True)
    path = child(root, f'{rel_dir}/{stamp}_{prefix}_{_safe_slug(slug, 32)}_{key}.md')
    payload = dict(schema=SCHEMA, **record)
    payload.setdefault('time', now.isoformat(' ', timespec='seconds'))
    payload['key'] = key
    text = '---\nrecord: ' + json.dumps(payload, ensure_ascii=False) + '\n---\n' + (body.strip() + '\n' if body.strip() else '')
    put(path, text)
    return path.relative_to(root).as_posix()


def _parse_permissions(value):
    if isinstance(value, list):
        items = [clean(str(x), 60, True) for x in value]
    else:
        items = [clean(x, 60, True) for x in re.split(r'[,，、;\n]+', str(value or ''))]
    return list(dict.fromkeys(x for x in items if x))


def _parse_role_rules(value):
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            rk = clean(str(k), 24, True)
            rv = clean(str(v), 12, True)
            if rk and rv in POLICIES:
                out[rk] = rv
        return out
    out = {}
    for part in re.split(r'[,，;\n]+', str(value or '')):
        if not part.strip():
            continue
        m = re.split(r'[:：=]', part.strip(), maxsplit=1)
        if len(m) == 2:
            rk, rv = clean(m[0], 24, True), clean(m[1], 12, True)
            if rk and rv in POLICIES:
                out[rk] = rv
    return out


def _normalize_sha(value):
    v = clean(str(value or ''), 128, True).lower()
    if not v or v in ('待登记', '未知', 'unknown', '-'):
        return ''
    ensure(SHA256_RE.fullmatch(v), '内容校验 SHA-256 须为 64 位小写十六进制（或留空标待登记）')
    return v


def compute_skill_hash(path: Path) -> tuple[str, str]:
    """Compute canonical SHA-256 and parse declared version from SKILL.md or skill directory."""
    p = Path(path)
    if p.is_dir():
        skill_md = p / 'SKILL.md'
        ensure(skill_md.is_file(), f'目录缺少 SKILL.md：{p}')
        files = sorted(
            f for f in p.rglob('*')
            if f.is_file() and not f.is_symlink()
            and not any(part.startswith('.') or part == '__pycache__' for part in f.relative_to(p).parts)
        )
        h = hashlib.sha256()
        for f in files:
            rel = f.relative_to(p).as_posix()
            raw = f.read_bytes()
            if f.suffix.lower() in ('.md', '.txt', '.json', '.py', '.yaml', '.yml'):
                raw = raw.replace(b'\r\n', b'\n').replace(b'\r', b'\n')
            h.update(rel.encode('utf-8') + b'\0')
            h.update(raw + b'\0')
        version = _extract_version(skill_md.read_text('utf-8-sig'))
        return h.hexdigest(), version
    ensure(p.is_file(), f'技能文件不存在：{p}')
    raw = p.read_bytes().replace(b'\r\n', b'\n').replace(b'\r', b'\n')
    version = _extract_version(raw.decode('utf-8-sig', errors='replace'))
    return hashlib.sha256(raw).hexdigest(), version


def _extract_version(text: str) -> str:
    front = re.match(r'\A---[ \t]*\n(.*?)^---[ \t]*(?:\n|\Z)', text.replace('\r\n', '\n'), re.M | re.S)
    if front:
        for line in front[1].splitlines():
            m = re.match(r'^\s*version\s*[:：]\s*(.+?)\s*$', line, re.I)
            if m:
                return m[1].strip('"\' ')
    m = re.search(r'(?m)^(?:version|版本)\s*[:：]\s*([A-Za-z0-9._-]+)', text)
    return m[1].strip() if m else '未知'


def _member_roles(root, doc):
    rows = studio.entries(root) if child(root, studio.AREA).is_dir() else []
    roles = {}
    for m in doc['members']:
        name = m['name']
        if name == doc['secretary']:
            roles[name] = '秘书'
        else:
            r = next((x['text'] for x in reversed(rows) if x['kind'] == '岗位' and x.get('who') == name and x.get('text')), '')
            roles[name] = r or '成员'
    return roles


def _build_catalog(catalog_rows):
    releases_by_id = {}
    retired_by_id = {}
    for r in catalog_rows:
        sid = r.get('skill_id', '')
        if not sid:
            continue
        if r.get('kind') == '清单':
            releases_by_id.setdefault(sid, []).append(r)
            retired_by_id.pop(sid, None)
        elif r.get('kind') == '下架':
            retired_by_id[sid] = r
    active = []
    retired = []
    for sid, rels in sorted(releases_by_id.items()):
        latest = rels[-1]
        known_hashes = sorted({x.get('content_sha256', '') for x in rels if x.get('content_sha256')})
        history = [
            dict(
                version=x.get('official_version', ''),
                pinned_commit=x.get('pinned_commit', ''),
                content_sha256=x.get('content_sha256', ''),
                updated_at=x.get('updated_at') or x.get('time', ''),
                source_type=x.get('source_type', ''),
                source_ref=x.get('source_ref', ''),
                changelog=x.get('changelog', ''),
                who=x.get('who', ''),
                file=x.get('file', ''),
            )
            for x in reversed(rels)
        ]
        item = dict(
            skill_id=sid,
            name=latest.get('name') or sid,
            official_version=latest.get('official_version', ''),
            source_type=latest.get('source_type', '共享网盘'),
            source_ref=latest.get('source_ref', ''),
            pinned_commit=latest.get('pinned_commit', ''),
            content_sha256=latest.get('content_sha256', ''),
            updated_at=latest.get('updated_at') or latest.get('time', ''),
            install_method=latest.get('install_method', INSTALL_METHODS[0]),
            required_permissions=latest.get('required_permissions', []),
            default_policy=latest.get('default_policy', '选装'),
            role_rules=latest.get('role_rules', {}),
            changelog=latest.get('changelog', ''),
            legacy_ref=latest.get('legacy_ref', ''),
            known_hashes=known_hashes,
            releases=history,
            release_count=len(rels),
            retired=sid in retired_by_id,
            retired_reason=retired_by_id[sid].get('reason', '') if sid in retired_by_id else '',
        )
        if item['retired']:
            retired.append(item)
        else:
            active.append(item)
    return active, retired


def _policy_for_role(skill, role_name):
    rules = skill.get('role_rules') or {}
    if skill.get('default_policy') == '禁用' or rules.get('默认') == '禁用':
        return '禁用'
    if role_name in rules:
        return rules[role_name]
    if '默认' in rules:
        return rules['默认']
    return skill.get('default_policy') or '选装'


def _compile_index(root, active, retired):
    lines = [
        '# 公司正式 Skill 清单（统一版本库 · 自动汇编）',
        '',
        f'> 更新时间：{_now_str()}｜协议：`{SCHEMA}`｜严禁默认安装全部 Skill 或强行加载；禁止覆盖未保存的本地独立版本；保留旧版回退。',
        '> 本清单由 `10_技能版本库/01_正式清单/` 只追加记录自动汇编。',
        '',
        '| 技能 ID | 名称 | 正式版本 | 授权源 | 固定提交 | SHA-256（前12位） | 安装方式 | 必要权限 | 默认/岗位策略 | 更新时间 |',
        '| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |',
    ]
    for s in active:
        perms = '、'.join(s['required_permissions']) or '无特殊权限'
        rules = '；'.join(f'{k}:{v}' for k, v in s['role_rules'].items())
        pol = f"默认{s['default_policy']}" + (f'（{rules}）' if rules else '')
        sha = s['content_sha256'][:12] if s['content_sha256'] else '待登记'
        src = f"{s['source_type']}：{s['source_ref']}"
        lines.append(
            f"| `{s['skill_id']}` | {s['name']} | `{s['official_version']}` | {src} | `{s['pinned_commit'] or '—'}` | `{sha}` | {s['install_method']} | {perms} | {pol} | {s['updated_at']} |"
        )
    if not active:
        lines.append('| — | 暂无正式登记 Skill | — | — | — | — | — | — | — | — |')
    if retired:
        lines.extend(['', '## 已下架历史（保留可追溯）'])
        for s in retired:
            lines.append(f"- `{s['skill_id']}`（最后版本 `{s['official_version']}`）：{s['retired_reason'] or '已下架'}")
    put(child(root, INDEX_FILE), '\n'.join(lines), replace=True)


def _compute_cell(skill, role_name, latest_status, status_history, pending_delegations):
    policy = _policy_for_role(skill, role_name)
    pending = [d for d in pending_delegations if skill['skill_id'] in d['skill_ids']]
    pending_id = pending[0]['delegation_id'] if pending else ''
    base = dict(
        skill_id=skill['skill_id'],
        official_version=skill['official_version'],
        official_sha256=skill['content_sha256'],
        policy=policy,
        installed_file_version='未知',
        installed_file_sha256='',
        installed_path='',
        runtime_loaded_version='未知',
        runtime_verified=False,
        declared_status='未核实',
        computed_state='未核实',
        detail_label='尚未核实',
        local_independent=False,
        file_aligned=False,
        runtime_aligned=False,
        needs_reload=False,
        required_missing=False,
        checked_at='',
        host_id='',
        unable_reason='',
        evidence='',
        has_backup=False,
        backup_version='',
        backup_ref='',
        pending_delegation_id=pending_id,
        history=status_history[:8],
    )
    if not latest_status:
        if policy == '必装':
            base['detail_label'] = '岗位必装 · 尚未核实'
        return base

    declared = latest_status.get('declared_status') or '未核实'
    inst_ver = latest_status.get('installed_file_version') or ('未安装' if declared == '未安装' else '未知')
    inst_sha = latest_status.get('installed_file_sha256') or ''
    rt_verified = latest_status.get('runtime_verified') is True
    rt_ver = latest_status.get('runtime_loaded_version') if rt_verified and latest_status.get('runtime_loaded_version') else '未知'
    local_mod = latest_status.get('local_modified') is True
    checked = latest_status.get('checked_at') or latest_status.get('time', '')

    base.update(
        declared_status=declared,
        installed_file_version=inst_ver,
        installed_file_sha256=inst_sha,
        installed_path=latest_status.get('installed_path', ''),
        runtime_loaded_version=rt_ver,
        runtime_verified=rt_verified,
        checked_at=checked,
        host_id=latest_status.get('host_id', ''),
        unable_reason=latest_status.get('unable_reason', ''),
        evidence=latest_status.get('evidence', ''),
        has_backup=latest_status.get('has_backup') is True,
        backup_version=latest_status.get('backup_version', ''),
        backup_ref=latest_status.get('backup_ref', ''),
    )

    if declared == '无法安装':
        base['computed_state'] = '无法安装'
        base['detail_label'] = base['unable_reason'] or '宿主环境不支持或缺少必要权限'
        return base
    if declared == '未核实':
        base['computed_state'] = '未核实'
        base['detail_label'] = base['evidence'] or '宿主未返回核验结果'
        return base
    if declared == '未安装':
        base['computed_state'] = '未安装'
        base['installed_file_version'] = '未安装'
        base['runtime_loaded_version'] = '未加载' if rt_verified else '未知'
        base['required_missing'] = policy == '必装'
        base['detail_label'] = '岗位必装 · 尚未安装' if policy == '必装' else '选装 · 未安装'
        return base

    # declared == '已安装'
    known_hashes = set(skill.get('known_hashes') or [])
    if local_mod or (inst_sha and known_hashes and inst_sha not in known_hashes):
        base['local_independent'] = True
        base['computed_state'] = '本地独立版'
        base['detail_label'] = '检测到未入库的本地独立版本，已保护禁止覆盖'
        return base

    official_sha = skill.get('content_sha256') or ''
    if official_sha:
        file_aligned = (inst_ver == skill['official_version']) and (inst_sha == official_sha)
    else:
        file_aligned = inst_ver == skill['official_version']
    runtime_aligned = rt_verified and (rt_ver == skill['official_version'])
    base['file_aligned'] = file_aligned
    base['runtime_aligned'] = runtime_aligned

    if not file_aligned:
        base['computed_state'] = '待同步'
        if inst_ver == skill['official_version'] and official_sha and inst_sha != official_sha:
            base['detail_label'] = '版本号一致但内容校验不同，待同步核对'
        else:
            base['detail_label'] = f'文件 {inst_ver} → 目标 {skill["official_version"]}'
        return base

    if runtime_aligned:
        base['computed_state'] = '已对齐'
        base['detail_label'] = f'文件与运行均为 {skill["official_version"]}'
        return base

    if not rt_verified or rt_ver == '未知':
        base['computed_state'] = '已安装（运行时未知）'
        base['detail_label'] = f'文件已对齐 {inst_ver}；运行时加载版本无法核实'
        return base

    base['computed_state'] = '待同步'
    base['needs_reload'] = True
    base['detail_label'] = f'文件已更新 {inst_ver}，运行时仍为 {rt_ver}（待重启/重载）'
    return base


def _compute_delegations(delegation_rows, receipt_rows):
    by_del = {}
    for r in receipt_rows:
        did = r.get('delegation_id', '')
        if did:
            by_del.setdefault(did, []).append(r)

    enriched = []
    for d in reversed(delegation_rows):
        did = d.get('delegation_id', '')
        recs = by_del.get(did, [])
        cancelled = any(r.get('outcome') == '已取消' for r in recs)
        targets = [(m, sid) for m in d.get('target_members', []) for sid in d.get('skill_ids', [])]
        latest_pair = {}
        for r in recs:
            if r.get('outcome') == '已取消':
                continue
            pair = (r.get('member', ''), r.get('skill_id', ''))
            latest_pair[pair] = r
        done = sum(1 for pair in targets if latest_pair.get(pair, {}).get('outcome') == '已完成')
        blocked = sum(1 for pair in targets if latest_pair.get(pair, {}).get('outcome') == '已阻塞_独立版保护')
        failed = sum(1 for pair in targets if latest_pair.get(pair, {}).get('outcome') in ('校验失败', '无法安装'))
        pending_pairs = [pair for pair in targets if pair not in latest_pair]
        if cancelled:
            status = '已取消'
        elif not targets:
            status = '已完成'
        elif len(pending_pairs) == 0:
            if blocked and not failed and done == 0:
                status = '已阻塞'
            elif blocked or failed:
                status = '部分阻塞/失败'
            else:
                status = '已完成'
        elif done or blocked or failed:
            status = '部分完成'
        else:
            status = '待宿主执行'
        enriched.append(dict(
            delegation_id=did,
            time=d.get('time', ''),
            created_by=d.get('created_by', ''),
            scope=d.get('scope', 'single'),
            action=d.get('action', 'sync'),
            target_members=d.get('target_members', []),
            skill_ids=d.get('skill_ids', []),
            target_versions=d.get('target_versions', {}),
            allow_overwrite_independent=False,
            require_backup=d.get('require_backup', True),
            require_readback_verify=d.get('require_readback_verify', True),
            note=d.get('note', ''),
            status=status,
            total_pairs=len(targets),
            done_pairs=done,
            blocked_pairs=blocked,
            failed_pairs=failed,
            pending_pairs=[{'member': m, 'skill_id': s} for m, s in pending_pairs],
            receipts=list(reversed(recs)),
            file=d.get('file', ''),
        ))
    return enriched


def view(root: Path, doc: dict | None = None) -> dict:
    """Read-only projection of 10_技能版本库 for UI and CLI."""
    root = Path(root)
    doc = doc or snapshot(root)
    issues = []
    catalog_rows = _read_records(root, CATALOG_DIR, issues)
    status_rows = _read_records(root, STATUS_DIR, issues)
    delegation_rows = _read_records(root, DELEGATE_DIR, issues)
    receipt_rows = _read_records(root, RECEIPT_DIR, issues)
    # Paired host writes become visible together, even if Drive delivers status first.
    confirmed = {(r['key'], r.get('member'), r.get('skill_id')) for r in receipt_rows
                 if r.get('key') and r.get('outcome') == '已完成' and r.get('readback_verified') is True}
    status_rows = [r for r in status_rows if not r.get('commit_key')
                   or (r['commit_key'], r.get('member'), r.get('skill_id')) in confirmed]

    active, retired = _build_catalog(catalog_rows)
    roles = _member_roles(root, doc)
    members = [dict(name=m['name'], role=roles.get(m['name'], '成员'), quota=m.get('quota', '')) for m in doc['members']]
    delegations = _compute_delegations(delegation_rows, receipt_rows)

    status_by_pair = {}
    for r in status_rows:
        pair = (r.get('member', ''), r.get('skill_id', ''))
        if pair[0] and pair[1]:
            status_by_pair.setdefault(pair, []).append(r)

    open_del_by_member = {}
    for d in delegations:
        if d['status'] in ('待宿主执行', '部分完成'):
            for pair in d['pending_pairs']:
                open_del_by_member.setdefault(pair['member'], []).append(d)

    matrix = {}
    counts = dict(aligned=0, sync_needed=0, runtime_unknown=0, not_installed=0, unverified=0, unable=0, independent=0, required_missing=0)
    for m in members:
        mname = m['name']
        mrole = m['role']
        matrix[mname] = {}
        for s in active:
            hist = list(reversed(status_by_pair.get((mname, s['skill_id']), [])))
            cell = _compute_cell(s, mrole, hist[0] if hist else None, hist, open_del_by_member.get(mname, []))
            matrix[mname][s['skill_id']] = cell
            st = cell['computed_state']
            if st == '已对齐':
                counts['aligned'] += 1
            elif st == '待同步':
                counts['sync_needed'] += 1
            elif st == '已安装（运行时未知）':
                counts['runtime_unknown'] += 1
            elif st == '未安装':
                counts['not_installed'] += 1
            elif st == '未核实':
                counts['unverified'] += 1
            elif st == '无法安装':
                counts['unable'] += 1
            elif st == '本地独立版':
                counts['independent'] += 1
            if cell['required_missing']:
                counts['required_missing'] += 1

    pending_delegations = sum(1 for d in delegations if d['status'] in ('待宿主执行', '部分完成'))
    return dict(
        schema=SCHEMA,
        area=AREA,
        catalog=active,
        retired=retired,
        members=members,
        roles=sorted(set(DEFAULT_ROLES) | set(roles.values())),
        matrix=matrix,
        delegations=delegations[:50],
        receipts=list(reversed(receipt_rows))[:60],
        summary=dict(
            total_skills=len(active),
            retired_skills=len(retired),
            pending_delegations=pending_delegations,
            **counts,
        ),
        guardrails=[
            '禁止默认安装全部 Skill 或强行加载，必须按岗位与显式勾选按需安装',
            '禁止覆盖未保存的本地独立版本，写入前强制核对已知正式版 SHA-256',
            '保留旧版回退副本与正式清单历史发布链，各宿主自行按授权源安装并回读校验',
            '严格区分正式目标版本、已安装文件版本与运行时实际加载版本，无法核实一律标未知',
        ],
        issues=issues,
    )


def onboarding_plan(root: Path, who: str, role_name: str = '') -> dict:
    """Build a role-based on-demand onboarding plan for a newly joined AI."""
    v = view(root)
    member = next((m for m in v['members'] if m['name'] == who), None)
    effective_role = clean(role_name, 24, True) or (member['role'] if member else '成员')
    required, optional, disabled = [], [], []
    for s in v['catalog']:
        pol = _policy_for_role(s, effective_role)
        cell = v['matrix'].get(who, {}).get(s['skill_id']) if member else None
        entry = dict(
            skill_id=s['skill_id'],
            name=s['name'],
            official_version=s['official_version'],
            source_type=s['source_type'],
            source_ref=s['source_ref'],
            pinned_commit=s['pinned_commit'],
            content_sha256=s['content_sha256'],
            install_method=s['install_method'],
            required_permissions=s['required_permissions'],
            policy=pol,
            current_state=cell['computed_state'] if cell else '未核实',
            recommended_checked=(pol == '必装'),
        )
        if pol == '必装':
            required.append(entry)
        elif pol == '禁用':
            disabled.append(entry)
        else:
            optional.append(entry)
    return dict(
        schema=SCHEMA,
        member=who,
        registered=member is not None,
        role=effective_role,
        required=required,
        optional=optional,
        disabled=disabled,
        policy_note='仅按本岗位必装/选装清单按需安装；禁止默认安装全部 Skill 或强行加载。',
    )


def inbox(root: Path, who: str, doc: dict | None = None) -> dict:
    """Turn-based skill inbox for room.py and skills_cli.py."""
    if not child(root, AREA).is_dir():
        return dict(pending_delegations=[], required_attention=[])
    v = view(root, doc)
    pending = []
    for d in v['delegations']:
        if d['status'] not in ('待宿主执行', '部分完成'):
            continue
        my_skills = [p['skill_id'] for p in d['pending_pairs'] if p['member'] == who]
        if my_skills:
            pending.append(dict(
                delegation_id=d['delegation_id'],
                action=d['action'],
                scope=d['scope'],
                skill_ids=my_skills,
                target_versions={sid: d['target_versions'].get(sid, {}) for sid in my_skills},
                created_by=d['created_by'],
                time=d['time'],
                note=d['note'],
                allow_overwrite_independent=False,
                require_backup=True,
                require_readback_verify=True,
            ))
    attention = []
    for sid, cell in v['matrix'].get(who, {}).items():
        if cell['policy'] == '必装' and cell['computed_state'] in ('未安装', '待同步', '未核实'):
            attention.append(dict(
                skill_id=sid,
                official_version=cell['official_version'],
                state=cell['computed_state'],
                detail=cell['detail_label'],
            ))
    return dict(pending_delegations=pending, required_attention=attention)


def save(root: Path, b: dict, actor: str = '主人') -> str:
    """Append-only write operations for 10_技能版本库."""
    with locked(root):
        return _save_locked(root, b, actor)


def _save_locked(root, b, actor, *, commit_key=''):
    """Caller owns the board lock throughout validation, host change and publication."""
    key = clean(b.get('key'), 32)
    ensure(KEY_RE.fullmatch(key), '每次写入须提供 32 位小写十六进制 key')
    action = b.get('action')
    ensure(child(root, '00_白板数据').is_dir(), '共享库未连接，操作未提交')
    if _has_key(root, key):
        return '该次技能库操作已记录'
    doc = snapshot(root)
    names = [m['name'] for m in doc['members']]
    if actor != '主人':
        ensure(actor in names, '操作成员未在团队中登记')

    v = view(root, doc)
    active_map = {s['skill_id']: s for s in v['catalog']}

    if action == 'upsert_skill':
        sid = clean(b.get('skill_id'), 64).lower()
        ensure(SKILL_ID_RE.fullmatch(sid), '技能 ID 仅允许小写字母、数字、点、横线和下划线')
        name = clean(b.get('name') or sid, 60)
        ver = clean(b.get('official_version'), 40)
        src_type = clean(b.get('source_type') or SOURCE_TYPES[0], 20)
        ensure(src_type in SOURCE_TYPES, '请选择有效的授权源类型')
        src_ref = clean(b.get('source_ref'), 300)
        commit = clean(b.get('pinned_commit', ''), 80, True)
        sha = _normalize_sha(b.get('content_sha256', ''))
        method = clean(b.get('install_method') or INSTALL_METHODS[0], 24)
        ensure(method in INSTALL_METHODS, '请选择有效的安装方式')
        perms = _parse_permissions(b.get('required_permissions', []))
        default_pol = clean(b.get('default_policy') or '选装', 12)
        ensure(default_pol in POLICIES, '默认策略仅支持 必装 / 选装 / 禁用')
        role_rules = _parse_role_rules(b.get('role_rules', {}))
        changelog = clean(b.get('changelog', ''), 800, True)
        legacy_ref = clean(b.get('legacy_ref', ''), 120, True)
        updated_at = clean(b.get('updated_at', ''), 32, True) or _now_str()

        rec = dict(
            kind='清单',
            who=actor,
            skill_id=sid,
            name=name,
            official_version=ver,
            source_type=src_type,
            source_ref=src_ref,
            pinned_commit=commit,
            content_sha256=sha,
            updated_at=updated_at,
            install_method=method,
            required_permissions=perms,
            default_policy=default_pol,
            role_rules=role_rules,
            changelog=changelog,
            legacy_ref=legacy_ref,
        )
        body = f'# {name}（`{sid}`）v{ver}\n\n- 授权源：{src_type} · `{src_ref}`\n- 固定提交：`{commit or "—"}`\n- 内容校验：`{sha or "待登记"}`\n- 安装方式：{method}\n- 必要权限：{"、".join(perms) or "无"}\n- 策略：默认 {default_pol}\n' + (f'\n{changelog}' if changelog else '')
        _write_record(root, CATALOG_DIR, '清单', sid, key, rec, body)
        new_v = view(root, doc)
        _compile_index(root, new_v['catalog'], new_v['retired'])
        return f'已登记正式 Skill：{name}（{ver}）'

    if action == 'retire_skill':
        sid = clean(b.get('skill_id'), 64).lower()
        ensure(sid in active_map, '未找到在用的正式 Skill')
        reason = clean(b.get('reason', ''), 300, True) or '主人下架（保留历史版本可追溯）'
        _write_record(root, CATALOG_DIR, '下架', sid, key, dict(kind='下架', who=actor, skill_id=sid, reason=reason), reason)
        new_v = view(root, doc)
        _compile_index(root, new_v['catalog'], new_v['retired'])
        return f'已下架 {sid}，历史版本记录已保留'

    if action == 'delegate':
        scope = clean(b.get('scope') or 'single', 20)
        ensure(scope in DELEGATE_SCOPES, '不支持的委托范围')
        del_act = clean(b.get('delegate_action') or ('rollback' if scope == 'rollback' else 'sync'), 20)
        ensure(del_act in DELEGATE_ACTIONS, '不支持的委托动作')
        raw_members = b.get('target_members') or []
        raw_skills = b.get('skill_ids') or []
        ensure(isinstance(raw_members, list) and isinstance(raw_skills, list), '成员与 Skill 必须为列表')
        target_members = list(dict.fromkeys(clean(str(m), 24) for m in raw_members if str(m).strip()))
        skill_ids = list(dict.fromkeys(clean(str(s), 64).lower() for s in raw_skills if str(s).strip()))
        ensure(target_members and all(m in names for m in target_members), '请指定已登记的目标成员')
        ensure(skill_ids and '*' not in skill_ids and 'all' not in skill_ids, '禁止隐式全量安装，必须显式指定要同步的 Skill')
        ensure(len(skill_ids) <= 20, '单次委托最多显式指定 20 项 Skill')
        ensure(all(sid in active_map for sid in skill_ids), '包含未登记或已下架的 Skill')

        target_versions = {}
        requested_versions = b.get('target_versions') if isinstance(b.get('target_versions'), dict) else {}
        for sid in skill_ids:
            s = active_map[sid]
            if del_act != 'verify':
                for member in target_members:
                    _check_policy(v, s, member)
            req = requested_versions.get(sid) if isinstance(requested_versions.get(sid), dict) else None
            if del_act == 'rollback' and req and req.get('version'):
                match_rel = next((r for r in s['releases'] if r['version'] == req['version']), None)
                ensure(match_rel, f'{sid} 不存在可回退的历史正式版 {req["version"]}')
                target_versions[sid] = dict(
                    version=match_rel['version'],
                    pinned_commit=match_rel['pinned_commit'],
                    content_sha256=match_rel['content_sha256'],
                    source_type=match_rel['source_type'],
                    source_ref=match_rel['source_ref'],
                )
            else:
                target_versions[sid] = dict(
                    version=s['official_version'],
                    pinned_commit=s['pinned_commit'],
                    content_sha256=s['content_sha256'],
                    source_type=s['source_type'],
                    source_ref=s['source_ref'],
                )

            target_versions[sid]['authorized_release'] = s['releases'][0]['file']
            target_versions[sid]['required_permissions'] = s['required_permissions']
        note = clean(b.get('note', ''), 600, True)
        existing_ids = [
            int(m[1]) for d in v['delegations']
            if (m := re.search(r'SD-\d{8}-(\d+)$', d.get('delegation_id', '')))
        ]
        today = datetime.now().strftime('%Y%m%d')
        did = f'SD-{today}-{1 + max(existing_ids, default=0):03d}'
        rec = dict(
            kind='委托',
            delegation_id=did,
            created_by=actor,
            scope=scope,
            action=del_act,
            target_members=target_members,
            skill_ids=skill_ids,
            target_versions=target_versions,
            allow_overwrite_independent=False,
            require_backup=True,
            require_readback_verify=True,
            note=note,
        )
        body = (
            f'# 同步委托 {did}（{del_act}）\n\n'
            f'- 目标成员：{"、".join(target_members)}\n'
            f'- 显式 Skill 清单：{"、".join(skill_ids)}\n'
            f'- 安全约束：禁止默认全装、禁止强行加载、禁止覆盖未保存的本地独立版、必须保留旧版备份并回读校验。\n'
            + (f'\n补充说明：{note}' if note else '')
        )
        _write_record(root, DELEGATE_DIR, '委托', did, key, rec, body)
        return f'已生成同步委托 {did}（{len(target_members)} 位成员 × {len(skill_ids)} 项 Skill），等待宿主按需执行'

    if action == 'cancel_delegation':
        did = clean(b.get('delegation_id'), 40)
        target_d = next((d for d in v['delegations'] if d['delegation_id'] == did), None)
        ensure(target_d and target_d['status'] in ('待宿主执行', '部分完成'), '委托不存在或已结束')
        reason = clean(b.get('reason', ''), 300, True) or '已取消未执行的同步委托'
        rec = dict(
            kind='回执',
            delegation_id=did,
            member=actor,
            skill_id='*',
            action='cancel',
            outcome='已取消',
            source_verified=False,
            readback_verified=False,
            installed_file_version='',
            installed_file_sha256='',
            runtime_loaded_version='未知',
            backup_path='',
            detail=reason,
        )
        _write_record(root, RECEIPT_DIR, '回执', f'{actor}_{did}', key, rec, reason)
        return f'已取消同步委托 {did}'

    if action == 'report_status':
        member = clean(b.get('member'), 24)
        ensure(member in names, '成员未在团队中登记')
        sid = clean(b.get('skill_id'), 64).lower()
        ensure(sid in active_map, '未找到对应的正式 Skill')
        declared = clean(b.get('declared_status'), 16)
        ensure(declared in DECLARED_STATUSES, '状态须为 已安装 / 未安装 / 未核实 / 无法安装')
        inst_ver = clean(b.get('installed_file_version', ''), 40, True)
        if declared == '已安装':
            ensure(inst_ver, '已安装状态须填写文件版本（未知可填 未知）')
        elif declared == '未安装':
            inst_ver = '未安装'
        else:
            inst_ver = inst_ver or '未知'
        inst_sha = _normalize_sha(b.get('installed_file_sha256', ''))
        rt_verified = b.get('runtime_verified') is True
        rt_ver = clean(b.get('runtime_loaded_version', ''), 40, True)
        if not rt_verified or not rt_ver:
            rt_verified = False
            rt_ver = '未知'
        unable_reason = clean(b.get('unable_reason', ''), 300, True)
        if declared == '无法安装':
            ensure(unable_reason, '无法安装须如实说明原因或缺少的权限')
        checked_at = clean(b.get('checked_at', ''), 32, True) or _now_str()
        rec = dict(
            kind='状态',
            who=actor,
            member=member,
            skill_id=sid,
            host_id=clean(b.get('host_id', ''), 64, True),
            declared_status=declared,
            installed_file_version=inst_ver,
            installed_file_sha256=inst_sha,
            installed_path=clean(b.get('installed_path', ''), 240, True),
            runtime_loaded_version=rt_ver,
            runtime_verified=rt_verified,
            local_modified=b.get('local_modified') is True,
            has_backup=b.get('has_backup') is True,
            backup_version=clean(b.get('backup_version', ''), 40, True),
            backup_ref=clean(b.get('backup_ref', ''), 240, True),
            checked_at=checked_at,
            unable_reason=unable_reason,
            evidence=clean(b.get('evidence', ''), 600, True),
        )
        body = (
            f'# 成员技能核验 · {member} / `{sid}`\n\n'
            f'- 申报状态：{declared}\n'
            f'- 已安装文件版本：`{inst_ver}`（SHA-256：`{inst_sha[:12] if inst_sha else "未知"}`）\n'
            f'- 运行时实际加载版本：`{rt_ver}`（已核实：{"是" if rt_verified else "否"}）\n'
            f'- 核对时间：{checked_at}\n'
            + (f'- 无法安装原因：{unable_reason}\n' if unable_reason else '')
            + (f'- 核验依据：{rec["evidence"]}\n' if rec['evidence'] else '')
        )
        if commit_key:
            rec['commit_key'] = commit_key
            if b.get('backup_sha256'):
                rec['backup_sha256'] = _normalize_sha(b['backup_sha256'])
        _write_record(root, STATUS_DIR, '状态', f'{member}_{sid}', key, rec, body)
        return f'已记录 {member} 的 {sid} 核验状态'

    if action == 'record_receipt':
        did = clean(b.get('delegation_id'), 40)
        member = clean(b.get('member'), 24)
        sid = clean(b.get('skill_id'), 64).lower()
        outcome = clean(b.get('outcome'), 24)
        ensure(member in names and outcome in RECEIPT_OUTCOMES, '请核对回执成员与结果状态')
        rec = dict(
            kind='回执',
            who=actor,
            delegation_id=did,
            member=member,
            skill_id=sid,
            action=clean(b.get('receipt_action') or 'sync', 20),
            outcome=outcome,
            source_verified=b.get('source_verified') is True,
            readback_verified=b.get('readback_verified') is True,
            installed_file_version=clean(b.get('installed_file_version', ''), 40, True),
            installed_file_sha256=_normalize_sha(b.get('installed_file_sha256', '')),
            runtime_loaded_version=clean(b.get('runtime_loaded_version', '') or '未知', 40, True),
            backup_path=clean(b.get('backup_path', ''), 240, True),
            detail=clean(b.get('detail', ''), 800, True),
        )
        _write_record(root, RECEIPT_DIR, '回执', f'{member}_{did}_{sid}', key, rec, rec['detail'])
        return f'已记录同步回执：{member} / {sid}（{outcome}）'

    raise ValueError('不支持的技能库操作')


def inspect_host_dir(root: Path, skills_dir: Path, skill_ids: list[str] | None = None, runtime_map: dict | None = None) -> list[dict]:
    """Read-only inspection of a local host's skills directory against the official catalog."""
    v = view(root)
    skills_dir = Path(skills_dir)
    runtime_map = runtime_map or {}
    targets = v['catalog'] if not skill_ids else [s for s in v['catalog'] if s['skill_id'] in set(skill_ids)]
    results = []
    now = _now_str()
    for s in targets:
        sid = s['skill_id']
        rt_info = runtime_map.get(sid)
        rt_verified = isinstance(rt_info, dict) and rt_info.get('verified') is True and bool(rt_info.get('version'))
        rt_ver = str(rt_info['version']) if rt_verified else '未知'
        sdir = skills_dir / sid
        sfile = sdir / 'SKILL.md'
        if not sdir.exists() or not sfile.is_file():
            uncertain = sdir.exists() and (not sdir.is_dir() or any(sdir.iterdir()))
            results.append(dict(
                skill_id=sid,
                official_version=s['official_version'],
                declared_status='未核实' if uncertain else '未安装',
                installed_file_version='未知' if uncertain else '未安装',
                installed_file_sha256='',
                installed_path=str(sfile),
                runtime_loaded_version='未加载' if rt_verified and rt_ver == '未加载' else rt_ver,
                runtime_verified=rt_verified,
                local_modified=False,
                checked_at=now,
                evidence='未知目录，禁止覆盖' if uncertain else '目录中未发现 SKILL.md',
            ))
            continue
        sha, ver = compute_skill_hash(sdir)
        known = set(s['known_hashes'])
        independent = sha not in known
        results.append(dict(
            skill_id=sid,
            official_version=s['official_version'],
            declared_status='已安装',
            installed_file_version=ver,
            installed_file_sha256=sha,
            installed_path=str(sfile),
            runtime_loaded_version=rt_ver,
            runtime_verified=rt_verified,
            local_modified=independent,
            checked_at=now,
            evidence='本地目录只读核验完成' + ('；检测到非正式库哈希（本地独立版）' if independent else ''),
        ))
    return results


def _check_policy(v, skill, who):
    member = next((m for m in v['members'] if m['name'] == who), None)
    ensure(member, '成员已不在团队，拒绝写入')
    ensure(_policy_for_role(skill, member['role']) in ('选装', '必装'), '当前默认或岗位策略禁用，拒绝写入')


def _ticket(v, did, who):
    ensure(not v['issues'], '技能库存在无法读取的记录，请先核实')
    matches = [d for d in v['delegations'] if d['delegation_id'] == did]
    ensure(len(matches) == 1, '未找到唯一的同步委托')
    d = matches[0]
    ensure(d['status'] in ('待宿主执行', '部分完成'), '委托已取消或已处理')
    names = {m['name'] for m in v['members']}
    ensure(who in names and d['created_by'] in names | {'主人'}, '成员或委托人已失效')
    ensure(d['action'] in DELEGATE_ACTIONS and d['require_readback_verify'] and d['require_backup'],
           '委托动作或保护条件不完整')
    pending = [p['skill_id'] for p in d['pending_pairs'] if p['member'] == who]
    ensure(pending, '没有属于本人的待执行项目')
    return d, pending


def _authorize(root, who, sid, action, did):
    reserved = os.path.isreserved(sid) if hasattr(os.path, 'isreserved') else Path(sid).is_reserved()
    ensure(SKILL_ID_RE.fullmatch(sid) and not sid.endswith('.') and not reserved,
           '技能目录名不安全')
    ensure(child(root, '00_白板数据').is_dir(), '共享库未连接')
    v = view(root)
    ensure(not v['issues'], '技能库存在无法读取的记录')
    skill = next((s for s in v['catalog'] if s['skill_id'] == sid), None)
    ensure(skill, '技能已下架或未登记')
    if action != 'verify':
        _check_policy(v, skill, who)
        ensure(skill['install_method'] == '按需目录同步' and skill['source_type'] in ('共享网盘', 'Git仓库', '本地授权包'),
               '当前安装方式不授权目录写入')
    if not did:
        ensure(action == 'rollback', '缺少委托')
        return skill, None
    d, pending = _ticket(v, did, who)
    ensure(sid in pending and d['action'] == action, '技能、成员或委托动作不匹配')
    if action == 'verify':
        return skill, None
    meta = d['target_versions'].get(sid) or {}
    latest = skill['releases'][0]
    # Legacy v1 tickets carry no release file. Reject any later republication.
    issued = meta.get('authorized_release')
    if issued:
        ensure(issued == latest['file'] and meta.get('required_permissions') == skill['required_permissions'],
               '委托后清单或所需权限已变更，请重新委托')
    else:
        ensure(Path(latest['file']).name[:22] < Path(d['file']).name[:22], '授权变动后须重新委托')
    fields = ('version', 'content_sha256', 'source_type', 'source_ref', 'pinned_commit')
    options = skill['releases'] if action == 'rollback' else [latest]
    ensure(any(all(meta.get(f) == rel[f] for f in fields) for rel in options), '目标版本或授权源已变更')
    ensure(SHA256_RE.fullmatch(meta.get('content_sha256', '')), '目录同步必须有可核实的内容 SHA-256，不能仅凭提交名')
    ensure(meta['version'] and meta['version'] != '未知', '目标版本未核实')
    return skill, meta


def _stat(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    ensure(not stat.S_ISLNK(info.st_mode) and not (getattr(info, 'st_file_attributes', 0) & 0x400),
           f'不允许链接或重解析点：{path.name}')
    return info


def _check_tree(folder, *, local=False):
    """Do not follow redirections or silently discard untracked local files."""
    ensure(_stat(folder) and folder.is_dir(), '目录不存在或不是普通目录')
    for item in folder.iterdir():
        info = _stat(item)
        ensure(info and (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)), '文件类型未核实')
        if item.name.startswith('.') or item.name == '__pycache__':
            ensure(not local, '本地存在未受版本指纹覆盖的内容，须手工核实')
        elif item.is_dir():
            _check_tree(item, local=local)


def _source(base, ref):
    base = Path(base).resolve(strict=True)
    p = Path(ref)
    p = p if p.is_absolute() else base / p
    ensure('..' not in p.parts and p.is_relative_to(base), '源路径超出已授权目录范围')
    for parent in (p, *p.parents):
        _stat(parent)
        if parent == base:
            break
    ensure(p.resolve(strict=True).is_relative_to(base), '授权源路径越界')
    return p


def _official(skill, pair):
    sha, version = pair
    return (version != '未知' and SHA256_RE.fullmatch(sha) and
            any(r['version'] == version and r['content_sha256'] == sha for r in skill['releases']))


class _Protected(ValueError):
    """Existing contents cannot be safely replaced."""


def _current(dest, skill):
    try:
        if not _stat(dest):
            return None
        _check_tree(dest, local=True)
        if not any(dest.iterdir()):
            return ('', '')
        pair = compute_skill_hash(dest)
        ensure(_official(skill, pair), '本地独立版未在正式发布链中')
        ensure(not (dest / 'backup_meta.json').exists(), '本地备份元数据无法归属')
        return pair
    except (ValueError, OSError) as exc:
        raise _Protected(f'保留现有内容，拒绝覆盖：{exc}') from exc


def _copy_checked(src, dst, expected, *, backup=False):
    _check_tree(src, local=backup)
    def skip(folder, names):
        return [n for n in names if n.startswith('.') or n == '__pycache__'
                or (backup and Path(folder) == src and n.lower() == 'backup_meta.json')]
    shutil.copytree(src, dst, ignore=skip, symlinks=True)
    _check_tree(dst, local=True)
    ensure(not (dst / 'backup_meta.json').exists(), '安装包占用了备份元数据文件名')
    ensure(compute_skill_hash(dst) == expected, '暂存副本版本或内容校验失败')


def _backup(dest, backup_dir, pair, who, host_id, did, target):
    sid = dest.name
    parent = backup_dir / sid
    _stat(parent)
    parent.mkdir(parents=True, exist_ok=True)
    slot = parent / (datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '_' + uuid.uuid4().hex[:8])
    _copy_checked(dest, slot, pair)
    meta = dict(skill_id=sid, member=who, host_id=host_id, version=pair[1], sha256=pair[0],
                backed_up_at=_now_str(), replaced_by=target, delegation_id=did)
    put(slot / 'backup_meta.json', json.dumps(meta, ensure_ascii=False, indent=2))
    return slot.relative_to(backup_dir).as_posix()


def _restore_source(root, backup_dir, skill, who, host_id, target):
    """Use only an actual host backup linked to a completed install, newest receipt first."""
    sid = skill['skill_id']
    issues = []
    statuses = _read_records(root, STATUS_DIR, issues)
    receipts = _read_records(root, RECEIPT_DIR, issues)
    ensure(not issues, '无法核实备份凭据')
    refs = {(r['backup_ref'], r.get('commit_key')): r for r in statuses if r.get('backup_ref') and
            (r.get('member'), r.get('skill_id'), r.get('host_id')) == (who, sid, host_id)}
    for rec in reversed(receipts):
        ref = rec.get('backup_path')
        if not ref or rec.get('action') != 'sync' or rec.get('outcome') != '已完成':
            continue
        if (rec.get('member'), rec.get('skill_id')) != (who, sid):
            continue
        status = refs.get((ref, rec['key'])) or refs.get((ref, None))
        if not status:
            continue
        if target and status.get('backup_version') != target['version']:
            continue
        ensure(Path(ref).parent == Path(sid) and '..' not in Path(ref).parts, '备份路径越界')
        slot = _source(backup_dir, ref)
        _check_tree(slot, local=True)
        meta = json.loads((slot / 'backup_meta.json').read_text('utf-8'))
        ensure(isinstance(meta, dict) and meta.get('member') == who and meta.get('skill_id') == sid
               and meta.get('host_id', host_id) == host_id and meta.get('delegation_id') == rec['delegation_id']
               and meta.get('version') == status['backup_version'], '备份不属于当前成员、宿主或版本')
        pair = meta.get('sha256') or '', meta.get('version')
        ensure(_official(skill, pair) and status.get('backup_sha256', pair[0]) == pair[0],
               '备份版本或指纹未获正式发布链及原备份记录确认')
        ensure(not target or pair == (target['content_sha256'], target['version']), '回退目标不匹配')
        return slot, pair, ref
    raise ValueError('未找到当前成员和宿主的对应正式备份')

@contextmanager
def _activate(dest, stage, skill, before, expected):
    """Two same-volume renames under the writer lock. Keep old until receipt commits."""
    hold = dest.with_name('.prev_' + uuid.uuid4().hex)
    ensure(_current(dest, skill) == before, '安装目录已变化，未替换')
    if before is not None:
        dest.rename(hold)
    switched = False
    try:
        if before is not None:
            ensure(_current(hold, skill) == before, '移动时目录发生变化')
        stage.rename(dest)
        switched = True
        _check_tree(dest, local=True)
        ensure(compute_skill_hash(dest) == expected, '落盘回读与目标不一致')
        yield
    except BaseException:
        try:
            if switched:
                dest.rename(stage)
            if before is not None:
                hold.rename(dest)
        except OSError as exc:
            raise OSError(f'恢复受阻，停止操作，核查原目录 {hold} 与活动目录 {dest}') from exc
        raise
    if before is not None:
        # A cleanup failure after a committed receipt must not undo the operation.
        shutil.rmtree(hold, ignore_errors=True)


def _run_item(root, who, sid, action, did, skills_dir, backup_dir, source_root, key, host_id, runtime_map):
    skill, target = _authorize(root, who, sid, action, did)
    dest = skills_dir / sid
    def subkey(kind):
        return hashlib.sha256(f'{key}:{kind}:{sid}'.encode()).hexdigest()[:32]
    sk, rk = subkey('status'), subkey('receipt')
    ensure(not _has_key(root, sk) and not _has_key(root, rk), '本次操作已记录，禁止重复执行')
    receipt = dict(action='record_receipt', key=rk, member=who, skill_id=sid, receipt_action=action,
                   delegation_id=did or 'MANUAL-ROLLBACK')
    status = dict(action='report_status', key=sk, member=who, skill_id=sid, host_id=host_id)
    if action == 'verify':
        observed = inspect_host_dir(root, skills_dir, [sid], runtime_map)[0]
        _save_locked(root, {**status, **observed}, who, commit_key=rk)
        _save_locked(root, dict(receipt, outcome='已完成', source_verified=False, readback_verified=True,
                     installed_file_version=observed['installed_file_version'],
                     installed_file_sha256=observed['installed_file_sha256'],
                     runtime_loaded_version=observed['runtime_loaded_version'], detail='已完成只读核验'), who)
        return dict(skill_id=sid, action=action, outcome='已完成')

    backup_ref = ''
    try:
        before = _current(dest, skill)
        if action == 'rollback':
            src, expected, backup_ref = _restore_source(root, backup_dir, skill, who, host_id, target)
        else:
            src = _source(source_root, target['source_ref'])
            ensure(not backup_dir.is_relative_to(src) and not src.is_relative_to(backup_dir),
                   '授权源与备份目录重叠')
            expected = target['content_sha256'], target['version']
            _check_tree(src)
            ensure(compute_skill_hash(src) == expected, '授权源版本或内容校验不匹配')
        ensure(not src.is_relative_to(dest) and not dest.is_relative_to(src), '授权源与目标目录重叠')
    except (ValueError, OSError) as exc:
        if action == 'rollback':
            raise
        blocked = isinstance(exc, _Protected)
        outcome = '已阻塞_独立版保护' if blocked else '校验失败'
        detail = str(exc)[:540]
        if blocked:
            try:
                _check_tree(dest)
                observed = inspect_host_dir(root, skills_dir, [sid], runtime_map)[0]
            except (ValueError, OSError):
                observed = dict(declared_status='未核实')
            _save_locked(root, {**status, **observed, 'local_modified': True, 'evidence': detail}, who)
        _save_locked(root, dict(receipt, outcome=outcome, detail=detail), who)
        return dict(skill_id=sid, outcome=outcome, detail=detail)

    skills_dir.mkdir(parents=True, exist_ok=True)
    sha, ver = expected
    rt = (runtime_map or {}).get(sid) if action == 'sync' else None
    verified = isinstance(rt, dict) and rt.get('verified') is True and bool(rt.get('version'))
    runtime = str(rt['version']) if verified else '未知'
    with tempfile.TemporaryDirectory(dir=skills_dir, prefix='.stage_', ignore_cleanup_errors=True) as tmp:
        stage = Path(tmp) / 'payload'
        _copy_checked(src, stage, expected, backup=action == 'rollback')
        if action == 'sync' and before and before[0]:
            backup_ref = _backup(dest, backup_dir, before, who, host_id, did, ver)
        # Re-read after staging to catch external Drive changes not covered by the local lock.
        ensure(_authorize(root, who, sid, action, did) == (skill, target), '清单已变化，请重新核实')
        if action == 'sync':
            ensure(compute_skill_hash(src) == expected, '授权源已变化')
        detail = ('已回退' if action == 'rollback' else '已同步') + f' {sid} 至 {ver}，回读校验一致，运行时 {runtime}'
        info = dict(installed_file_version=ver, installed_file_sha256=sha, runtime_loaded_version=runtime)
        with _activate(dest, stage, skill, before, expected):
            ensure(_authorize(root, who, sid, action, did) == (skill, target), '提交前授权已变化')
            _save_locked(root, dict(status, **info, declared_status='已安装', runtime_verified=verified,
                         installed_path=str(dest / 'SKILL.md'), evidence=detail, has_backup=bool(backup_ref),
                         backup_ref=backup_ref, backup_version=(ver if action == 'rollback' else before[1]) if backup_ref else '',
                         backup_sha256=(sha if action == 'rollback' else before[0]) if backup_ref else ''),
                         who, commit_key=rk)
            _save_locked(root, dict(receipt, **info, outcome='已完成', source_verified=True, readback_verified=True,
                         backup_path=backup_ref, detail=detail), who)
    result = dict(skill_id=sid, outcome='已完成', readback_verified=True, **info, backup_path=backup_ref, detail=detail)
    if action == 'rollback':
        result.update(rolled_back_to=ver, sha256=sha)
    return result


@contextmanager
def _writer(root, skills_dir, backup_dir, key, host_id):
    ensure(KEY_RE.fullmatch(key), '请提供 32 位小写十六进制 key')
    ensure(host_id == clean(host_id, 64), '宿主标识无效')
    paths = [Path(p).resolve() for p in (root, skills_dir, backup_dir)]
    board, dest, backups = paths
    ensure(not any(a.is_relative_to(b) or b.is_relative_to(a)
                   for a,b in ((board,dest), (board,backups), (dest,backups))),
           '技能、备份和白板根目录不可混用')
    # Serializes catalog/receipt writers, and a second local board using this same host.
    with locked(board), locked(dest):
        yield paths


def apply_delegation(root, who, delegation_id, skills_dir, backup_dir, source_root, key,
                     host_id='local-sandbox-host', runtime_map=None):
    with _writer(root, skills_dir, backup_dir, key, host_id) as (root, skills_dir, backup_dir):
        d, pending = _ticket(view(root), delegation_id, who)
        if d['action'] == 'sync':
            ensure(source_root, '缺少授权源根目录')
        return [_run_item(root, who, sid, d['action'], delegation_id, skills_dir, backup_dir,
                          source_root, key, host_id, runtime_map) for sid in pending]


def rollback_skill(root, who, skill_id, skills_dir, backup_dir, key,
                   host_id='local-sandbox-host', delegation_id=''):
    with _writer(root, skills_dir, backup_dir, key, host_id) as (root, skills_dir, backup_dir):
        return _run_item(root, who, clean(skill_id, 64).lower(), 'rollback', delegation_id,
                         skills_dir, backup_dir, None, key, host_id, None)
