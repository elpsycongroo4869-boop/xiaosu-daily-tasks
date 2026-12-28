"""Read-only task reconciliation and the secretary's explicit send observation."""
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import PurePosixPath
import re

from actions import DATA, ROOM, child, ensure, locked, put, version
from ledger import _fields, _read_frontmatter, _scalar, _time, snapshot

AREA = ROOM + '/05_派单观察'
OUTCOMES = ('triggered', 'failed', 'unknown')
WAIT_SECONDS = 180
REV = re.compile(r'[0-9a-f]{20}')


def fields(root, file):
    return {key: _scalar(value) for key, value in
            _fields(_read_frontmatter(child(root, file), [])).items()}


def claim_evidence(root, task):
    """Return the current assignment boundary and its newest genuine relay claim."""
    owner = task['owner']
    boundary = (task['created'], task['file'])
    if not owner or task['duplicate']:
        return boundary, None
    claim = None
    actor = re.sub(r'[^\w一-龥·-]', '', owner)[:16] or '成员'
    pattern = rf'\d{{20}}_{re.escape(task["id"])}_已接手_{re.escape(actor)}(?:_写权)?_[0-9a-f]{{32}}\.md'
    for note in sorted(task['notes'], key=lambda item: (item['time'], item['file']), reverse=True):
        file = note['file']
        event = (note['time'], file)
        if note['kind'] not in ('简报', '指令') or not file.startswith(ROOM + '/') or event[0] < boundary[0]:
            continue
        f = fields(root, file)
        if f.get('related_task') != task['id'] or _time(f.get('updated_at', '')) != event[0]:
            continue
        if f.get('state') == '待接手' or (f.get('state') and f.get('owner') not in (None, owner)):
            return event, claim
        filename = PurePosixPath(file).name
        stamp = re.sub(r'\D', '', event[0])
        if claim or not re.fullmatch(pattern, filename) or not filename.startswith(stamp + '_'):
            continue
        if (note['who'] != owner or f.get('from') != owner or f.get('owner') != owner
                or f.get('to') != f'[{owner}]' or f.get('kind') != '简报'
                or f.get('state') != '进行中' or f.get('claim_verified') != 'true'):
            continue
        base = f.get('claim_base_version', '')
        source = f.get('claim_task_file', '')
        if (base or source) and (not REV.fullmatch(base) or source != task['file']):
            continue
        claim = dict(verified=True, who=owner, time=event[0], file=file,
                     summary=note['summary'], kind='relay_claim', base_version=base)
    return boundary, claim


def observation_path(root, task, boundary):
    scope = [task['file'], task['owner'], *boundary]
    stamp = hashlib.sha256(json.dumps(scope, ensure_ascii=False).encode('utf-8')).hexdigest()
    return child(root, f'{AREA}/{task["id"]}_{stamp}.md')


def task_status(root, task, evidence=None, now=None):
    now = now or datetime.now()
    current = now.isoformat(' ', timespec='seconds')
    boundary, claim = evidence if evidence is not None else claim_evidence(root, task)
    result = dict(id=task['id'], owner=task['owner'], checked_at=current,
                  send='unrecorded', claim=claim, correlated=False)
    if task['duplicate']:
        return dict(result, send='ambiguous')
    observation = observation_path(root, task, boundary)
    if not observation.exists():
        return result
    f = fields(root, observation.relative_to(root).as_posix())
    at = _time(f.get('observed_at', ''))
    if (f.get('related_task') != task['id'] or f.get('task_file') != task['file']
            or f.get('owner') != task['owner'] or f.get('kind') != '派单观察'
            or f.get('outcome') not in OUTCOMES or not REV.fullmatch(f.get('task_version', ''))
            or not at or at < boundary[0] or datetime.fromisoformat(at) > now):
        return dict(result, send='unknown')
    send = f['outcome']
    matched = bool(send != 'failed' and claim and claim['base_version'] == f['task_version'] and claim['time'] >= at)
    if send == 'triggered' and not matched and now - datetime.fromisoformat(at) >= timedelta(seconds=WAIT_SECONDS):
        send = 'unconfirmed'
    return dict(result, send=send, observed_at=at, sender=f.get('from', ''), correlated=matched,
                observation=observation.relative_to(root).as_posix())


def record(root, who, tid, rev, key, outcome, observed_at):
    """Record one actual outcome per assignment. There is no send operation here."""
    ensure(outcome in OUTCOMES and REV.fullmatch(rev), '请提供实际发送观察与原任务版本')
    now = datetime.now()
    try:
        at = datetime.fromisoformat(observed_at)
    except (ValueError, TypeError):
        raise ValueError('请按本机时间提供 --observed-at，例如 2026-01-01T12:00:00.000000') from None
    ensure(at.tzinfo is None and at <= now and 'T' in observed_at, '请提供已发生的本机日期和时间')
    observed = at.isoformat(' ', timespec='microseconds')
    with locked(root):
        ensure(child(root, DATA).is_dir(), '共享库未连接')
        doc = snapshot(root)
        ensure(who == doc['secretary'] and who in {m['name'] for m in doc['members']}, '仅当前秘书可登记实际发送观察')
        task = next((t for t in doc['tasks'] if t['id'] == tid and not t['duplicate']), None)
        ensure(task and task['owner'], '任务或负责人待核对')
        boundary, claim = claim_evidence(root, task)
        ensure(observed >= boundary[0], '观察时间早于当前派工')
        path = observation_path(root, task, boundary)
        data = dict(kind='派单观察', related_task=tid, task_file=task['file'], owner=task['owner'],
                    task_version=rev, outcome=outcome, observed_at=observed, operation_key=key)
        data['from'] = who
        if path.exists():
            ensure(fields(root, path.relative_to(root).as_posix()) == data,
                   '当前派工已有发送观察，请只读对账')
            return '该次发送观察已登记'
        pending = task['state'] == '待接手' and version(task) == rev
        claimed = claim and claim['base_version'] == rev and claim['time'] >= observed
        ensure(pending or claimed, '派工版本已变化，先核对原任务及实际回执')
        raw = '\n'.join(f'{name}: {json.dumps(value, ensure_ascii=False)}' for name, value in data.items())
        put(path, f'---\n{raw}\n---')
        return '实际发送观察已登记，可只读核对接单回执'

