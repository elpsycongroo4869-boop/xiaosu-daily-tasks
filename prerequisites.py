"""Optional prerequisite relations. They gate eligibility, never mutate task states."""
import re

TASK_ID = re.compile(r'T[0-9]{1,12}')
EDITABLE = ('想法', '待接手', '已暂停')


def parse(value):
    if not isinstance(value, str) or len(value) > 240:
        raise ValueError('前置任务须为简短的任务编号列表')
    ids = list(dict.fromkeys(re.split(r'[\s,，、]+', value.strip().upper()))) if value.strip() else []
    if len(ids) > 12 or any(not TASK_ID.fullmatch(tid) for tid in ids):
        raise ValueError('前置任务最多 12 个，请填写 T 编号并用逗号或空格分隔')
    return ids


def reaches(doc, tid, starts):
    graph = {t['id']:t.get('prerequisites', []) for t in doc['tasks'] if not t['duplicate']}
    seen = set()
    pending = list(starts)
    while pending:
        entry = pending.pop()
        if entry == tid:
            return True
        if entry not in seen:
            seen.add(entry)
            pending.extend(graph.get(entry, ()))
    return False


def validate(doc, tid, value):
    ids = parse(value)
    if reaches(doc, tid, ids):
        raise ValueError('前置任务形成循环，不能保存')
    return ids


def status(doc, task):
    ids = task.get('prerequisites', [])
    if task.get('prerequisite_error'):
        return dict(ids=ids, blocked=True, reason='前置任务记录异常，请重新核对')
    if not ids:
        return dict(ids=[], blocked=False, reason='')
    if reaches(doc, task['id'], ids):
        return dict(ids=ids, blocked=True, reason='前置任务形成循环，请重新安排')
    tasks = {t['id']:t for t in doc['tasks']}
    proof = doc.get('prerequisite_evidence', {})
    unresolved = []
    for tid in ids:
        upstream = tasks.get(tid)
        evidence = proof.get(tid, {})
        if not upstream:
            if evidence.get('archived_complete'):
                continue
            why = '已撤销' if evidence.get('cancelled') else '缺少可核验的任务或归档回执'
        elif upstream['duplicate']:
            why = '任务重号'
        elif upstream['state']=='已完成' and evidence.get('completed'):
            continue
        elif upstream['state']=='已完成':
            why = '完成回执待核对'
        else:
            why = upstream['state']
        unresolved.append(tid+'（'+why+'）')
    return dict(ids=ids, blocked=bool(unresolved),
                reason='等待前置 '+ '、'.join(unresolved) if unresolved else '前置已满足')


def linked_for_merge(doc, tid):
    return any((t['id']==tid and (t.get('prerequisites') or t.get('prerequisite_error'))) or
               tid in t.get('prerequisites', ()) for t in doc['tasks'])

