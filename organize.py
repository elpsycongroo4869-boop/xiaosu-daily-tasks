"""Secretary organization requests for pending decisions and unread bulletins.
Append-only Markdown records in 09_项目工作台.
- Local workflow role checks (who=='主人' / who==doc['secretary']) are workflow guardrails,
  NOT strong cryptographic identity authentication.
- Tracks (tid, version) snapshots so same-ID new versions are flagged as stale (整理已过期).
- Pending/active queues and lookups never truncate to the 12-item UI display cap.
- Never calls any model, never mutates original task cards/reports, never auto-approves or closes tasks.
"""
from datetime import datetime
from pathlib import Path
import argparse, json, uuid
from hashlib import sha256
from actions import ensure, clean, locked, version as task_version
from ledger import snapshot
import studio

VERSION = '0.5.16-open-source-preview'
TASKS = 'tasks'
BULLETINS = 'bulletins'
KINDS = ('整理请求', '整理中', '整理结果')
GROUPS = ('必须主人选择', '技术验收可处理', '待补证', '已被后续独立候选替代')
STATE_LABELS = {
    '待处理': '秘书整理待处理',
    '整理中': '秘书整理中',
    '已整理': '秘书整理已整理',
}


def _pending_snapshot(doc):
    rows = [t for t in doc['tasks'] if t['state'] == '待拍板' and not t['duplicate']]
    rows.sort(key=lambda t: (t.get('priority', 'P9'), t.get('id', '')))
    return [
        dict(id=t['id'], version=t.get('version') or task_version(t), title=t.get('title', '')[:120], owner=t.get('owner', ''))
        for t in rows
    ]


def bulletin_version(bulletin):
    payload = json.dumps([bulletin['summary'], bulletin['text']], ensure_ascii=False)
    return sha256(payload.encode('utf-8')).hexdigest()


def _bulletin_snapshot(bulletins):
    return [
        dict(id=b['file'], version=bulletin_version(b), title=b['summary'], owner=b['who'])
        for b in sorted(bulletins, key=lambda b: b['file'])
        if not b['owner_read']
    ]


def _current_bulletins(root, doc, rows):
    # Use the same source selection and read state as the owner's bulletin page.
    from public_view import _bulletins
    return _bulletins(root, doc, studio.bulletin_reads(rows))


def _scope_pairs(scope):
    return [[x.get('id', ''), x.get('version', '')] for x in (scope or [])]


def _replay_all(rows, doc):
    reqs = {}
    order = []
    for r in rows:
        k = r.get('kind')
        if k == '整理请求':
            rid = r.get('req_id') or r['key']
            scope = r.get('scope') or []
            reqs[rid] = dict(
                req_id=rid,
                key=r['key'],
                time=r.get('time', ''),
                updated=r.get('time', ''),
                who=r.get('who', '主人'),
                to=r.get('to', doc.get('secretary', '')),
                note=r.get('text', ''),
                scope=scope,
                scope_type=r.get('scope_type', TASKS),
                scope_tids=([x.get('id', '') for x in scope]
                            if r.get('scope_type', TASKS) == TASKS else []),
                scope_pairs=_scope_pairs(scope),
                state='待处理',
                state_label=STATE_LABELS['待处理'],
                started_at='',
                started_by='',
                finished_at='',
                finished_by='',
                overview='',
                items=[],
            )
            order.append(rid)
        elif k == '整理中':
            rid = r.get('req_id', '')
            if rid in reqs and reqs[rid]['state'] == '待处理':
                reqs[rid].update(
                    state='整理中',
                    state_label=STATE_LABELS['整理中'],
                    updated=r.get('time', ''),
                    started_at=r.get('time', ''),
                    started_by=r.get('who', ''),
                )
        elif k == '整理结果':
            rid = r.get('req_id', '')
            if rid in reqs and reqs[rid]['state'] in ('待处理', '整理中'):
                reqs[rid].update(
                    state='已整理',
                    state_label=STATE_LABELS['已整理'],
                    updated=r.get('time', ''),
                    finished_at=r.get('time', ''),
                    finished_by=r.get('who', ''),
                    overview=r.get('text', ''),
                    items=r.get('items') or [],
                )
    return [reqs[rid] for rid in reversed(order)]


def view(root, doc, rows=None, bulletins=None):
    rows = studio.entries(root) if rows is None else rows
    if bulletins is None:
        bulletins = _current_bulletins(root, doc, rows)
    all_reqs = _replay_all(rows, doc)
    tasks = _scope_view(
        [r for r in all_reqs if r['scope_type'] == TASKS],
        _pending_snapshot(doc), doc,
    )
    tasks['bulletins'] = _scope_view(
        [r for r in all_reqs if r['scope_type'] == BULLETINS],
        _bulletin_snapshot(bulletins), doc,
    )
    # Retain matching summaries on original cards across later batches and history.
    current_versions = {b['file']: bulletin_version(b) for b in bulletins}
    summaries = {}
    for req in all_reqs:
        if req['scope_type'] != BULLETINS or req['state'] != '已整理':
            continue
        for item in req['items']:
            ref = item['ref']
            if current_versions.get(ref) == item['version']:
                summaries.setdefault(ref, item)
    tasks['bulletins']['summaries'] = summaries
    return tasks


def _scope_view(all_reqs, current_pending, doc):
    active_queue = [x for x in all_reqs if x['state'] in ('待处理', '整理中')]
    active = active_queue[0] if active_queue else None
    latest_done = next((x for x in all_reqs if x['state'] == '已整理'), None)
    current_tids = [x['id'] for x in current_pending]
    current_pairs = _scope_pairs(current_pending)
    done_ver_map = {x.get('id', ''): x.get('version', '') for x in (latest_done['scope'] if latest_done else [])}
    uncovered_tids = [x['id'] for x in current_pending if x['id'] not in done_ver_map]
    stale_tids = [
        x['id'] for x in current_pending
        if x['id'] in done_ver_map and done_ver_map[x['id']] != x.get('version', '')
    ]
    return dict(
        version=VERSION,
        groups=list(GROUPS),
        secretary=doc.get('secretary', ''),
        pending_count=len(current_tids),
        pending_tids=current_tids,
        pending_pairs=current_pairs,
        active=active,
        active_queue=active_queue,
        latest_done=latest_done,
        uncovered_tids=uncovered_tids,
        stale_tids=stale_tids,
        history=all_reqs[:12],
        total_history=len(all_reqs),
    )


def inbox_items(rows, doc):
    """Return ALL untruncated pending/in-progress organize requests for the secretary."""
    return [x for x in _replay_all(rows, doc) if x['state'] in ('待处理', '整理中')]


def request_organize(root, b, who='主人'):
    ensure(who == '主人', '本机工作流约定仅由主人入口发起秘书整理请求（非强身份认证）')
    with locked(root):
        doc = snapshot(root)
        rows = studio.entries(root)
        req_key = clean(b.get('key', ''), 32, True)
        scope_type = b.get('scope_type', TASKS)
        ensure(scope_type in (TASKS, BULLETINS), '整理范围无效')
        previous = next((r for r in rows if req_key and r.get('req_key') == req_key), None)
        if previous:
            ensure(previous['kind'] == '整理请求' and previous.get('scope_type', TASKS) == scope_type,
                   '该操作编号已用于另一条操作，请重新发起')
            return dict(message='该次整理请求已记录', req_id=previous['req_id'], duplicate=True)
        is_bulletin = scope_type == BULLETINS
        label = '未读简报' if is_bulletin else '待拍板任务'
        pending = (_bulletin_snapshot(_current_bulletins(root, doc, rows))
                   if is_bulletin else _pending_snapshot(doc))
        ensure(pending, '当前没有' + label + '，无需发起秘书整理')
        scope_tids = [x['id'] for x in pending]
        scope_pairs = _scope_pairs(pending)
        active_queue = inbox_items(rows, doc)
        same_active = next((x for x in active_queue
                            if x['scope_type'] == scope_type and x['scope_pairs'] == scope_pairs), None)
        if same_active:
            return dict(
                message='已有待处理或整理中的同批同版本请求（' + same_active['req_id'] + '），请等待' + doc['secretary'] + '处理',
                req_id=same_active['req_id'],
                duplicate=True,
            )
        note = clean(b.get('text', ''), 400, True)
        req_id = 'ORG-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6].upper()
        studio.append(
            root,
            '整理请求',
            note or '请整理当前全部' + label,
            scope_type=scope_type,
            req_id=req_id,
            who=who,
            to=doc['secretary'],
            scope=pending,
            scope_tids=scope_tids if not is_bulletin else [],
            req_key=req_key,
        )
        return dict(
            message='已向' + doc['secretary'] + '发起秘书整理请求（' + req_id + '），共 ' + str(len(scope_tids)) + ' 项' + label,
            req_id=req_id,
            state='待处理',
            state_label=STATE_LABELS['待处理'],
        )


def mark_in_progress(root, req_id, who, note='', req_key=''):
    with locked(root):
        doc = snapshot(root)
        ensure(who == doc['secretary'], '本机工作流角色约束：仅当前秘书（' + doc['secretary'] + '）可受理整理请求（非强身份认证）')
        rows = studio.entries(root)
        req_key = clean(req_key, 32, True)
        previous = next((r for r in rows if req_key and r.get('req_key') == req_key), None)
        if previous:
            ensure(previous['kind'] == '整理中' and previous.get('req_id') == req_id,
                   '该操作编号已用于另一条操作，请重新发起')
            return dict(message='该次状态更新已记录', req_id=req_id)
        all_reqs = _replay_all(rows, doc)
        target = next((x for x in all_reqs if x['req_id'] == req_id), None)
        ensure(target, '未找到对应整理请求：' + str(req_id))
        ensure(target['state'] == '待处理', '该请求当前状态为 ' + target['state_label'] + '，不可重复标为整理中')
        studio.append(
            root,
            '整理中',
            clean(note, 300, True) or (who + '已开始读取原始报告与证据进行归组整理'),
            req_id=req_id,
            who=who,
            req_key=req_key,
        )
        return dict(message='已标记为秘书整理中（' + req_id + '）', req_id=req_id, state='整理中', state_label=STATE_LABELS['整理中'])


def publish_result(root, req_id, who, items, overview='', req_key=''):
    with locked(root):
        doc = snapshot(root)
        ensure(who == doc['secretary'], '本机工作流角色约束：仅当前秘书（' + doc['secretary'] + '）可提交整理归组结果，禁止其他 AI 代写（非强身份认证）')
        rows = studio.entries(root)
        req_key = clean(req_key, 32, True)
        previous = next((r for r in rows if req_key and r.get('req_key') == req_key), None)
        if previous:
            ensure(previous['kind'] == '整理结果' and previous.get('req_id') == req_id,
                   '该操作编号已用于另一条操作，请重新发起')
            return dict(message='该次整理结果已记录', req_id=req_id)
        all_reqs = _replay_all(rows, doc)
        target = next((x for x in all_reqs if x['req_id'] == req_id), None)
        ensure(target, '未找到对应整理请求：' + str(req_id))
        ensure(target['state'] in ('待处理', '整理中'), '该请求已完成整理，不可覆盖')
        ensure(isinstance(items, list) and len(items) > 0, '归组结果不能为空')
        scope_ver_map = {x.get('id', ''): x.get('version', '') for x in (target.get('scope') or [])}
        if target['scope_type'] == BULLETINS:
            normalized = _bulletin_items(items, scope_ver_map)
            label = '简报'
        else:
            normalized = _task_items(items, scope_ver_map)
            label = '待拍板任务'
        studio.append(
            root,
            '整理结果',
            clean(overview, 600, True) or (who + '已完成全部 ' + str(len(normalized)) + ' 项' + label + '整理'),
            req_id=req_id,
            who=who,
            items=normalized,
            req_key=req_key,
        )
        return dict(
            message='已发布秘书整理结果（' + req_id + '），共 ' + str(len(normalized)) + ' 项' + label,
            req_id=req_id,
            state='已整理',
            state_label=STATE_LABELS['已整理'],
        )


def _task_items(items, scope_ver_map):
    normalized = []
    seen_tids = set()
    for raw in items:
        ensure(isinstance(raw, dict), '归组条目格式错误')
        tid = clean(raw.get('tid', ''), 20)
        grp = clean(raw.get('group', ''), 30)
        ensure(grp in GROUPS, '非法归组名：' + grp)
        ensure(tid not in seen_tids, '重复归组任务编号：' + tid)
        seen_tids.add(tid)
        summary = clean(raw.get('summary', ''), 240)
        impact = clean(raw.get('impact', ''), 240)
        choice = clean(raw.get('choice', ''), 200)
        recommend = clean(raw.get('recommend', ''), 200)
        acceptance = clean(raw.get('acceptance', ''), 300)
        ensure(summary and impact and choice and recommend and acceptance,
               f'{tid} 缺少必填整理项（短结论/具体影响/明确选择/推荐/原验收条件）')
        scope_ver = scope_ver_map.get(tid, '')
        passed_ver = clean(raw.get('version', ''), 40, True)
        normalized.append(dict(
            tid=tid,
            group=grp,
            summary=summary,
            impact=impact,
            choice=choice,
            recommend=recommend,
            acceptance=acceptance,
            source_ref=clean(raw.get('source_ref', ''), 300, True),
            scope_version=scope_ver,
            version=passed_ver or scope_ver,
        ))
    missing = [tid for tid in scope_ver_map if tid not in seen_tids]
    ensure(not missing, '归组遗漏原待拍板编号，已拒绝写入：' + ', '.join(missing))
    return normalized


def _bulletin_items(items, scope_ver_map):
    normalized = []
    seen = set()
    for raw in items:
        ensure(isinstance(raw, dict), '简报整理条目格式错误')
        ref = clean(raw.get('ref', ''), 1000)
        ensure(ref in scope_ver_map and ref not in seen, '简报原件不在本批或重复：' + ref)
        version = clean(raw.get('version', ''), 64)
        ensure(version == scope_ver_map[ref], '简报版本与本批快照不一致：' + ref)
        normalized.append(dict(
            ref=ref,
            version=version,
            summary=clean(raw.get('summary', ''), 180),
            action=clean(raw.get('action', ''), 180),
        ))
        seen.add(ref)
    ensure(seen == scope_ver_map.keys(), '整理遗漏原简报，请核对本批次')
    return normalized


def handle(root, b, who='主人'):
    act = b.get('action', 'request')
    if act == 'request':
        return request_organize(root, b, who=who)
    if act == 'start':
        return mark_in_progress(root, b.get('req_id', ''), who=b.get('who', who), note=b.get('text', ''), req_key=b.get('key', ''))
    if act == 'publish':
        return publish_result(root, b.get('req_id', ''), who=b.get('who', who), items=b.get('items'), overview=b.get('text', ''), req_key=b.get('key', ''))
    raise ValueError('不支持的秘书整理操作')


if __name__ == '__main__':
    from board import locate
    p = argparse.ArgumentParser(description='Secretary brief organization CLI')
    p.add_argument('action', choices=['status', 'request', 'start', 'publish'])
    p.add_argument('--root', type=Path, default=locate())
    p.add_argument('--who', default='')
    p.add_argument('--req', default='')
    p.add_argument('--scope', choices=[TASKS, BULLETINS], default=TASKS)
    p.add_argument('--text', default='')
    p.add_argument('--file', type=Path, default=None)
    a = p.parse_args()
    a.who = a.who or ('主人' if a.action == 'request' else snapshot(a.root)['secretary'])
    if a.action == 'status':
        doc = snapshot(a.root)
        print(json.dumps(view(a.root, doc), ensure_ascii=False, indent=2))
    elif a.action == 'request':
        print(json.dumps(request_organize(a.root, {'text': a.text, 'scope_type': a.scope}, who=a.who), ensure_ascii=False))
    elif a.action == 'start':
        print(json.dumps(mark_in_progress(a.root, a.req, who=a.who, note=a.text), ensure_ascii=False))
    elif a.action == 'publish':
        ensure(a.file and a.file.is_file(), 'publish 须提供 --file JSON 路径')
        payload = json.loads(a.file.read_text('utf-8-sig'))
        items = payload.get('items') if isinstance(payload, dict) else payload
        overview = payload.get('overview', a.text) if isinstance(payload, dict) else a.text
        print(json.dumps(publish_result(a.root, a.req, who=a.who, items=items, overview=overview), ensure_ascii=False))
