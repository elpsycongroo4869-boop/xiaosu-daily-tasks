"""Lossless batch merge for unclaimed tasks of the same project, owner, and mode.
- Proactively detects unclaimed (state=='待接手', unverified claim, unlocked, non-batch) groups sharing (project, owner, mode).
- Two-step workflow: plan() preview -> commit() with explicit confirm=True, exact version snapshot & parameter-verified idempotency key.
- Write-first + mandatory verbatim read-back verification BEFORE moving source cards to 99_已归档/.
- Rollback-protected archive + audit + notices: if archiving, audit, or notice write fails, restores all source cards
  and removes created artifacts (tested via fault injection; does not claim cross-file power-loss atomicity).
- Tracks real independent sub-item acceptance progress (never conflates batch state with single-item completion).
- Safe detach: restricted to unclaimed/unverified merged batch & unaccepted sub-item; rewrites merged card FIRST,
  then restores original card and writes audit, with full rollback on failure.
- Role checks (who in ('主人', secretary)) are local workflow guardrails, not strong cryptographic auth.
"""
from datetime import datetime
from pathlib import Path
import argparse, hashlib, json, re, uuid
from actions import DATA, ROOM, ARCH, ensure, clean, child, put, locked, version as task_version
from ledger import snapshot
import ownership, public_view, studio

VERSION = '0.5.8'
AUDIT_KINDS = ('合并归并', '子项进度', '拆出子项', '撤销归并')


def _goal_sha(text):
    return hashlib.sha256((text or '').strip().encode('utf-8')).hexdigest()[:16]


def _req_sig(tids, versions, title):
    payload = [list(tids or []), dict(sorted((versions or {}).items())), (title or '').strip()]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode('utf-8')).hexdigest()[:24]


def _next_tid(root):
    ids = []
    for area in (DATA, ROOM, ARCH):
        d = child(root, area)
        if not d.is_dir():
            continue
        for f in d.iterdir():
            m = re.search(r'(?<![A-Za-z0-9])T(\d{1,8})(?!\d)', f.name)
            if m:
                ids.append(int(m.group(1)))
    return 'T%03d' % (1 + max(ids, default=0))


def _active_merged_tids(rows):
    undone = {r.get('batch_id') for r in rows if r.get('kind') == '撤销归并'}
    return {
        r.get('merged_tid')
        for r in rows
        if r.get('kind') == '合并归并' and r.get('batch_id') not in undone and r.get('merged_tid')
    }


def _check_eligible(root, doc, rows, t, merged_tids=None):
    from prerequisites import linked_for_merge
    if linked_for_merge(doc, t['id']):
        return False, '该任务有前置关系，请保留独立任务卡'
    if t.get('duplicate'):
        return False, '编号重复'
    if merged_tids is None:
        merged_tids = _active_merged_tids(rows)
    if t.get('id') in merged_tids or '合并批次：' in (t.get('raw') or ''):
        return False, '该任务本身已是汇总批次单，禁止二次嵌套归并'
    if t.get('state') != '待接手':
        return False, '当前状态为 ' + str(t.get('state', '')) + '，仅允许归并「待接手」任务'
    if not t.get('owner'):
        return False, '未指定负责人'
    ci = public_view.claim_info(root, t)
    if ci.get('verified'):
        return False, '该任务已有真实接单回执，不可归并'
    proj = ownership.project_of(rows, t)
    if not proj:
        return False, '未归属项目，仅支持同项目归并'
    g = ownership.read(root, doc, rows, proj)
    if any(h.get('tid') == t['id'] for h in g.get('holders', [])):
        return False, '该任务已持有工程写权，不可归并'
    return True, proj


def candidates(root, doc, rows=None):
    rows = studio.entries(root) if rows is None else rows
    merged_tids = _active_merged_tids(rows)
    buckets = {}
    for t in doc['tasks']:
        ok, proj = _check_eligible(root, doc, rows, t, merged_tids=merged_tids)
        if not ok:
            continue
        key = (proj, t['owner'], t['mode'])
        buckets.setdefault(key, []).append(dict(
            id=t['id'],
            title=t['title'],
            priority=t['priority'],
            owner=t['owner'],
            mode=t['mode'],
            project=proj,
            version=t.get('version') or task_version(t),
            file=t['file'],
        ))
    out = []
    for (proj, owner, mode), items in sorted(buckets.items()):
        if len(items) < 2:
            continue
        items.sort(key=lambda x: (x['priority'], x['id']))
        out.append(dict(
            project=proj,
            owner=owner,
            mode=mode,
            count=len(items),
            tids=[x['id'] for x in items],
            items=items,
        ))
    return out


def _compose_merged_goal(title, sources):
    lines = [
        title,
        '',
        '【批次归并说明】本单由以下同项目同成员未认领任务无损归并而成，每项保留原编号、完整原目标与独立验收条件（单次完成不冒充全组完成）：',
        '',
    ]
    for i, s in enumerate(sources, 1):
        sid = s.get('id') or s.get('tid')
        lines.append(f'### 子项 {i}：{sid} · {s["title"]}（原优先级 {s["priority"]}）')
        lines.append((s.get('goal') or s['title']).strip())
        lines.append(f'独立验收：{sid} 须单独核验上述原目标并留痕。')
        lines.append('')
    return '\n'.join(lines).strip()


def plan(root, tids, title='', who='主人'):
    ensure(isinstance(tids, list) and len(tids) >= 2, '请至少选择 2 个待接手任务进行归并')
    seen = set()
    ordered = []
    for x in tids:
        tid = clean(str(x), 20)
        ensure(tid not in seen, '任务编号重复：' + tid)
        seen.add(tid)
        ordered.append(tid)
    doc = snapshot(root)
    rows = studio.entries(root)
    merged_tids = _active_merged_tids(rows)
    by_id = {t['id']: t for t in doc['tasks'] if not t['duplicate']}
    sources = []
    common = None
    for tid in ordered:
        t = by_id.get(tid)
        ensure(t, '未找到任务或编号重复：' + tid)
        ok, info = _check_eligible(root, doc, rows, t, merged_tids=merged_tids)
        ensure(ok, f'{tid} 不可归并：{info}')
        proj = info
        sig = (proj, t['owner'], t['mode'])
        if common is None:
            common = sig
        else:
            ensure(sig[0] == common[0], f'{tid} 所属项目（{sig[0]}）与首项（{common[0]}）不同，禁止跨项目归并')
            ensure(sig[1] == common[1], f'{tid} 负责人（{sig[1]}）与首项（{common[1]}）不同，禁止跨成员归并')
            ensure(sig[2] == common[2], f'{tid} 推进授权方式（{sig[2]}）与首项（{common[2]}）不同，禁止自动合并不同授权')
        goal_txt = (t.get('goal') or '').strip() or t['title']
        sources.append(dict(
            id=t['id'],
            title=t['title'],
            priority=t['priority'],
            owner=t['owner'],
            mode=t['mode'],
            project=proj,
            version=t.get('version') or task_version(t),
            file=t['file'],
            goal=goal_txt,
            goal_sha256=_goal_sha(goal_txt),
        ))
    proj, owner, mode = common
    pri = min(s['priority'] for s in sources)
    merged_title = clean(title, 65, True) or f'{proj}：{owner}批次归并（{"/".join(ordered[:3])}{"等" if len(ordered) > 3 else ""}共{len(ordered)}项）'
    combined = _compose_merged_goal(merged_title, sources)
    versions = {s['id']: s['version'] for s in sources}
    plan_hash = hashlib.sha256(json.dumps([ordered, versions, merged_title], ensure_ascii=False).encode()).hexdigest()[:16]
    return dict(
        version=VERSION,
        plan_hash=plan_hash,
        project=proj,
        owner=owner,
        mode=mode,
        priority=pri,
        title=merged_title,
        tids=ordered,
        versions=versions,
        sources=sources,
        combined_text=combined,
    )


def commit(root, body, who='主人'):
    ensure(body.get('confirm') is True, '归并写入须明确确认（confirm=true）')
    req_key = clean(body.get('key', ''), 32)
    ensure(re.fullmatch('[a-f0-9]{32}', req_key), '缺少有效的 32 位幂等操作键')
    tids = body.get('tids')
    expected_versions = body.get('versions') or {}
    ensure(isinstance(expected_versions, dict), '缺少原任务版本快照')
    req_title = clean(body.get('title', ''), 65, True)
    sig = _req_sig(tids, expected_versions, req_title)
    with locked(root):
        doc = snapshot(root)
        ensure(who in ('主人', doc['secretary']), '本机工作流角色约束：仅主人或当前秘书可确认执行归并（非强身份认证）')
        rows = studio.entries(root)
        prev = next((r for r in rows if r.get('kind') == '合并归并' and r.get('req_key') == req_key), None)
        if prev:
            ensure(prev.get('req_sig') == sig, '幂等键冲突：该操作键已用于不同归并参数，已拒绝重复使用')
            return dict(message='该次归并操作已记录', merged_tid=prev['merged_tid'], batch_id=prev['batch_id'], duplicate=True)
        pl = plan(root, tids, title=req_title, who=who)
        for s in pl['sources']:
            ensure(expected_versions.get(s['id']) == s['version'],
                   f'{s["id"]} 在确认前已变化（期望 {expected_versions.get(s["id"])}，实际 {s["version"]}），已中止归并')
        data_dir, room_dir, arch_dir = child(root, DATA), child(root, ROOM), child(root, ARCH)
        now_dt = datetime.now()
        now_str = now_dt.strftime('%Y-%m-%d %H:%M:%S.%f')
        stamp = re.sub(r'\D', '', now_str)
        new_tid = _next_tid(root)
        batch_id = 'BAT-' + now_dt.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6].upper()
        safe_name = re.sub(r'[^\w一-龥-]', '', pl['title'])[:15] or '批次归并'
        new_path = child(data_dir, f'{pl["priority"]}_{new_tid}_任务_{safe_name}_{req_key}.md')
        card_text = (
            f'编号：{new_tid}\n'
            f'优先级：{pl["priority"]}\n'
            f'标题：{pl["title"]}\n'
            f'状态：待接手\n'
            f'参与成员：{pl["owner"]}\n'
            f'负责人：{pl["owner"]}\n'
            f'推进方式：{pl["mode"]}\n'
            f'创建时间：{now_str}\n'
            f'派单人：{who}\n'
            f'所属工程：{pl["project"]}\n'
            f'归并来源：{", ".join(pl["tids"])}\n'
            f'合并批次：{batch_id}\n'
            f'任务目标：\n{pl["combined_text"]}'
        )
        # 1. Write new merged card FIRST, then mandatory verbatim read-back verification!
        put(new_path, card_text)
        try:
            readback = new_path.read_text('utf-8-sig')
            for s in pl['sources']:
                ensure(s['id'] in readback and s['goal'].strip() in readback,
                       f'合并单回读校验失败，缺少 {s["id"]} 原目标，已中止且未动原卡')
        except Exception:
            new_path.unlink(missing_ok=True)
            raise

        # 2. Archive source cards + write project link, room notices & immutable batch audit under unified rollback!
        arch_dir.mkdir(exist_ok=True)
        moved = []
        created_files = []
        archived_sources = []
        try:
            for s in pl['sources']:
                src = child(root, s['file'])
                ensure(src.parent == data_dir and src.is_file(), f'原卡不存在：{s["file"]}')
                dst = child(arch_dir, src.name)
                if dst.exists():
                    dst = child(arch_dir, src.stem + '_' + stamp + src.suffix)
                src.rename(dst)
                moved.append((src, dst))
                archived_sources.append(dict(
                    tid=s['id'],
                    title=s['title'],
                    priority=s['priority'],
                    version=s['version'],
                    orig_file=s['file'],
                    archived_file=dst.relative_to(root).as_posix(),
                    goal=s['goal'],
                    goal_sha256=s['goal_sha256'],
                ))

            link_path = studio.append(root, '归属', pl['project'], tid=new_tid, project=pl['project'])
            created_files.append(link_path)

            for item in archived_sources:
                notice = (
                    f'---\nfrom: {who}\nto: [{pl["owner"]}, {doc["secretary"]}]\nrelated_task: {item["tid"]}\n'
                    f'updated_at: {now_str}\nkind: 简报\n'
                    f'summary: "{item["tid"]} 已无损并入 {new_tid}（非取消需求），原卡已安全归档。"\n'
                    f'action: merged_into\nmerged_into: {new_tid}\nbatch_id: {batch_id}\nread_by: []\n---\n\n'
                    f'{item["tid"]} 已无损并入 {new_tid}（批次 {batch_id}），并非取消需求。原卡已安全移至 {item["archived_file"]}，原目标与独立验收条件已逐字保留。'
                )
                npath = child(room_dir, f'{stamp}_{item["tid"]}_并入_{new_tid}_{uuid.uuid4().hex[:8]}.md')
                put(npath, notice)
                created_files.append(npath)

            audit_path = studio.append(
                root,
                '合并归并',
                f'{who} 将 {", ".join(pl["tids"])} 无损归并为 {new_tid}（{pl["project"]} / {pl["owner"]} / {pl["mode"]}）',
                batch_id=batch_id,
                merged_tid=new_tid,
                merged_file=new_path.relative_to(root).as_posix(),
                project=pl['project'],
                owner=pl['owner'],
                mode=pl['mode'],
                title=pl['title'],
                who=who,
                sources=archived_sources,
                req_key=req_key,
                req_sig=sig,
            )
            created_files.append(audit_path)
        except Exception:
            for cf in reversed(created_files):
                try:
                    if cf and Path(cf).exists():
                        Path(cf).unlink(missing_ok=True)
                except OSError:
                    pass
            for src, dst in reversed(moved):
                if dst.exists() and not src.exists():
                    dst.rename(src)
            new_path.unlink(missing_ok=True)
            raise

        return dict(
            message=f'已将 {len(archived_sources)} 项未认领任务无损归并为 {new_tid}（原卡已安全归档至 99_已归档，无删改）',
            merged_tid=new_tid,
            batch_id=batch_id,
            archived_count=len(archived_sources),
        )


def set_subitem(root, batch_id, tid, status, who='主人', note='', req_key=''):
    ensure(status in ('待验收', '已验收'), '子项状态仅支持「待验收」或「已验收」')
    with locked(root):
        doc = snapshot(root)
        ensure(who in ('主人', doc['secretary']), '本机工作流角色约束：仅主人或秘书可更新子项独立验收状态')
        rows = studio.entries(root)
        v = view(root, doc, rows=rows)
        bat = next((b for b in v['batches'] if b['batch_id'] == batch_id), None)
        ensure(bat and bat['status'] == 'active', '未找到有效归并批次')
        sub = next((x for x in bat['sources'] if x['tid'] == tid and not x.get('detached')), None)
        ensure(sub, f'批次 {batch_id} 中未找到在组子项 {tid}')
        studio.append(
            root,
            '子项进度',
            clean(note, 300, True) or f'{tid} 独立验收标记为：{status}',
            batch_id=batch_id,
            merged_tid=bat['merged_tid'],
            tid=tid,
            status=status,
            who=who,
            req_key=clean(req_key, 32, True),
        )
        return dict(message=f'已将子项 {tid} 独立验收标记为「{status}」（不影响其他子项及总单状态）')


def detach(root, batch_id, tid, who='主人', reason='', req_key=''):
    """Safely detach one unaccepted sub-item ONLY while merged batch is still 待接手 & unverified.
    Rewrites merged card FIRST, then restores original card & writes audit, with full rollback on failure.
    """
    with locked(root):
        doc = snapshot(root)
        ensure(who in ('主人', doc['secretary']), '本机工作流角色约束：仅主人或秘书可拆出子项')
        rows = studio.entries(root)
        v = view(root, doc, rows=rows)
        bat = next((b for b in v['batches'] if b['batch_id'] == batch_id), None)
        ensure(bat and bat['status'] == 'active', '未找到有效归并批次')
        merged_task = next((t for t in doc['tasks'] if t['id'] == bat['merged_tid'] and not t['duplicate']), None)
        from prerequisites import linked_for_merge
        ensure(not linked_for_merge(doc,bat['merged_tid']),'汇总单有前置关系，先核对并清理关系')
        ensure(merged_task and merged_task['state'] == '待接手', '汇总单已开始执行或已完成，禁止拆出子项以防重复派单')
        ensure(not public_view.claim_info(root, merged_task).get('verified'), '汇总单已有真实接单回执，禁止拆出子项以防重复派单')
        sub = next((x for x in bat['sources'] if x['tid'] == tid and not x.get('detached')), None)
        ensure(sub, f'批次 {batch_id} 中未找到可拆出子项 {tid}')
        ensure(sub.get('acceptance') != '已验收', f'子项 {tid} 已验收，禁止拆出')
        remaining = [x for x in bat['sources'] if not x.get('detached') and x['tid'] != tid]
        ensure(len(remaining) >= 1, '拆出后汇总单无剩余子项，请改用「撤销归并」恢复全部原卡')

        arch_path = child(root, sub['archived_file'])
        orig_path = child(root, sub['orig_file'])
        m_path = child(root, merged_task['file'])
        ensure(arch_path.is_file(), '原归档文件缺失，无法恢复：' + sub['archived_file'])
        ensure(not orig_path.exists(), '目标位置已存在同名原卡：' + sub['orig_file'])
        ensure(m_path.is_file(), '汇总单文件缺失：' + merged_task['file'])

        orig_merged_text = m_path.read_text('utf-8-sig')
        head_part, sep, _ = orig_merged_text.partition('\n任务目标：\n')
        ensure(sep, '汇总单结构异常，已中止拆出')
        rem_tids = ', '.join(x['tid'] for x in remaining)
        updated_head = re.sub(r'(?m)^归并来源：.*$', '归并来源：' + rem_tids, head_part)
        new_goal = _compose_merged_goal(bat['title'], remaining)
        updated_merged_text = updated_head + '\n任务目标：\n' + new_goal

        # 1. Rewrite merged card FIRST & verify remaining goals intact
        put(m_path, updated_merged_text, replace=True)
        restored = False
        try:
            rb = m_path.read_text('utf-8-sig')
            ensure(tid not in rb.split('归并来源：', 1)[1].splitlines()[0], '汇总单来源行未更新')
            for x in remaining:
                ensure(x['tid'] in rb, f'更新后汇总单缺少剩余子项 {x["tid"]}')
            # 2. Restore original source card
            arch_path.rename(orig_path)
            restored = True
            # 3. Append audit
            studio.append(
                root,
                '拆出子项',
                clean(reason, 300, True) or f'已从 {bat["merged_tid"]} 移除并无损恢复 {tid} 原卡',
                batch_id=batch_id,
                merged_tid=bat['merged_tid'],
                tid=tid,
                restored_file=sub['orig_file'],
                remaining_tids=[x['tid'] for x in remaining],
                who=who,
                req_key=clean(req_key, 32, True),
            )
        except Exception:
            if restored and orig_path.exists() and not arch_path.exists():
                orig_path.rename(arch_path)
            put(m_path, orig_merged_text, replace=True)
            raise
        return dict(message=f'已更新汇总单 {bat["merged_tid"]} 并无损恢复 {tid} 原卡，历史记录完整保留')


def undo(root, batch_id, who='主人', reason='', req_key=''):
    with locked(root):
        doc = snapshot(root)
        ensure(who in ('主人', doc['secretary']), '本机工作流角色约束：仅主人或秘书可撤销未接手归并')
        rows = studio.entries(root)
        v = view(root, doc, rows=rows)
        bat = next((b for b in v['batches'] if b['batch_id'] == batch_id), None)
        ensure(bat and bat['status'] == 'active', '未找到有效归并批次')
        merged_task = next((t for t in doc['tasks'] if t['id'] == bat['merged_tid'] and not t['duplicate']), None)
        from prerequisites import linked_for_merge
        ensure(not linked_for_merge(doc,bat['merged_tid']),'汇总单有前置关系，先核对并清理关系')
        ensure(merged_task and merged_task['state'] == '待接手', '汇总单已开始执行或已完成，不可整批撤销')
        ensure(not public_view.claim_info(root, merged_task).get('verified'), '汇总单已有真实接单回执，不可整批撤销')
        restored = []
        m_src = child(root, merged_task['file'])
        m_dst = None
        try:
            for sub in bat['sources']:
                if sub.get('detached'):
                    continue
                arch_path = child(root, sub['archived_file'])
                orig_path = child(root, sub['orig_file'])
                ensure(arch_path.is_file() and not orig_path.exists(), f'恢复 {sub["tid"]} 路径冲突或原档缺失')
                arch_path.rename(orig_path)
                restored.append((arch_path, orig_path))
            arch_dir = child(root, ARCH)
            arch_dir.mkdir(exist_ok=True)
            m_dst = child(arch_dir, m_src.name)
            if m_dst.exists():
                m_dst = child(arch_dir, m_src.stem + '_' + datetime.now().strftime('%Y%m%d%H%M%S') + m_src.suffix)
            m_src.rename(m_dst)
            studio.append(
                root,
                '撤销归并',
                clean(reason, 300, True) or f'已撤销归并 {bat["merged_tid"]}，全部原任务已无损恢复',
                batch_id=batch_id,
                merged_tid=bat['merged_tid'],
                archived_merged=m_dst.relative_to(root).as_posix(),
                who=who,
                req_key=clean(req_key, 32, True),
            )
        except Exception:
            if m_dst and m_dst.exists() and not m_src.exists():
                m_dst.rename(m_src)
            for arch_path, orig_path in reversed(restored):
                if orig_path.exists() and not arch_path.exists():
                    orig_path.rename(arch_path)
            raise
        return dict(message=f'已撤销归并 {bat["merged_tid"]}，全部 {len(restored)} 份原任务已无损恢复至白板')


def view(root, doc, rows=None):
    rows = studio.entries(root) if rows is None else rows
    batches = {}
    order = []
    for r in rows:
        k = r.get('kind')
        if k == '合并归并':
            bid = r['batch_id']
            srcs = [dict(x, acceptance='待验收', detached=False) for x in (r.get('sources') or [])]
            batches[bid] = dict(
                batch_id=bid,
                merged_tid=r['merged_tid'],
                merged_file=r.get('merged_file', ''),
                project=r.get('project', ''),
                owner=r.get('owner', ''),
                mode=r.get('mode', ''),
                title=r.get('title', ''),
                time=r.get('time', ''),
                who=r.get('who', ''),
                status='active',
                sources=srcs,
            )
            order.append(bid)
        elif k == '子项进度':
            bid = r.get('batch_id', '')
            if bid in batches:
                for x in batches[bid]['sources']:
                    if x['tid'] == r.get('tid'):
                        x['acceptance'] = r.get('status', '待验收')
        elif k == '拆出子项':
            bid = r.get('batch_id', '')
            if bid in batches:
                for x in batches[bid]['sources']:
                    if x['tid'] == r.get('tid'):
                        x['detached'] = True
        elif k == '撤销归并':
            bid = r.get('batch_id', '')
            if bid in batches:
                batches[bid]['status'] = 'undone'
    by_id = {t['id']: t for t in doc['tasks'] if not t['duplicate']}
    out_batches = []
    for bid in reversed(order):
        b = batches[bid]
        active_subs = [x for x in b['sources'] if not x['detached']]
        done_cnt = sum(1 for x in active_subs if x['acceptance'] == '已验收')
        total_cnt = len(active_subs)
        if b['status'] == 'undone':
            prog = '已撤销归并'
        elif total_cnt == 0:
            prog = '子项已全部拆出'
        elif done_cnt == 0:
            prog = f'未验收（0/{total_cnt}）'
        elif done_cnt < total_cnt:
            prog = f'部分完成（{done_cnt}/{total_cnt}）'
        else:
            prog = f'全部子项已验收（{done_cnt}/{total_cnt}）'
        mt = by_id.get(b['merged_tid'])
        unclaimed = bool(b['status'] == 'active' and mt and mt['state'] == '待接手' and not public_view.claim_info(root, mt).get('verified'))
        b['done_count'] = done_cnt
        b['total_count'] = total_cnt
        b['progress_label'] = prog
        b['merged_state'] = mt['state'] if mt else '已归档'
        b['can_undo'] = unclaimed
        b['can_detach'] = bool(unclaimed and total_cnt >= 2)
        out_batches.append(b)
    return dict(
        version=VERSION,
        candidates=candidates(root, doc, rows=rows),
        batches=out_batches,
    )


def handle(root, b, who='主人'):
    act = b.get('action', '')
    if act == 'plan':
        return plan(root, b.get('tids') or [], title=b.get('title', ''), who=who)
    if act == 'commit':
        return commit(root, b, who=who)
    if act == 'subitem':
        return set_subitem(root, b.get('batch_id', ''), b.get('tid', ''), b.get('status', ''), who=who, note=b.get('text', ''), req_key=b.get('key', ''))
    if act == 'detach':
        return detach(root, b.get('batch_id', ''), b.get('tid', ''), who=who, reason=b.get('text', ''), req_key=b.get('key', ''))
    if act == 'undo':
        return undo(root, b.get('batch_id', ''), who=who, reason=b.get('text', ''), req_key=b.get('key', ''))
    raise ValueError('不支持的归并操作')


if __name__ == '__main__':
    from board import locate
    p = argparse.ArgumentParser(description='Unclaimed task lossless batch merge CLI')
    p.add_argument('action', choices=['candidates', 'plan', 'commit', 'subitem', 'detach', 'undo'])
    p.add_argument('--root', type=Path, default=locate())
    p.add_argument('--who', default='')
    p.add_argument('--tids', default='')
    p.add_argument('--title', default='')
    p.add_argument('--batch', default='')
    p.add_argument('--tid', default='')
    p.add_argument('--status', default='已验收')
    p.add_argument('--confirm', action='store_true')
    a = p.parse_args()
    a.who = a.who or snapshot(a.root)['secretary']
    if a.action == 'candidates':
        doc = snapshot(a.root)
        print(json.dumps(view(a.root, doc), ensure_ascii=False, indent=2))
    elif a.action == 'plan':
        tids = [x.strip() for x in a.tids.split(',') if x.strip()]
        print(json.dumps(plan(a.root, tids, title=a.title, who=a.who), ensure_ascii=False, indent=2))
    elif a.action == 'commit':
        tids = [x.strip() for x in a.tids.split(',') if x.strip()]
        pl = plan(a.root, tids, title=a.title, who=a.who)
        print(json.dumps(commit(a.root, dict(tids=pl['tids'], versions=pl['versions'], title=pl['title'], confirm=a.confirm, key=uuid.uuid4().hex), who=a.who), ensure_ascii=False))
    elif a.action == 'subitem':
        print(json.dumps(set_subitem(a.root, a.batch, a.tid, a.status, who=a.who), ensure_ascii=False))
    elif a.action == 'detach':
        print(json.dumps(detach(a.root, a.batch, a.tid, who=a.who), ensure_ascii=False))
    elif a.action == 'undo':
        print(json.dumps(undo(a.root, a.batch, who=a.who), ensure_ascii=False))
