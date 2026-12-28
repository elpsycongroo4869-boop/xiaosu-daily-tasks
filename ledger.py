"""Read the whiteboard's flat UTF-8 files. Nothing here creates or edits a file."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import json
from pathlib import Path
import re
import stat
from member_hosts import load_hosts
import prerequisites


BOARD = '00_白板数据'
ROOM = '00_AI会议室'
ARCHIVE = '99_已归档'
CARD = re.compile(r'(P[0-4])_(T[0-9]+)_任务_(.+)', re.I)
FIELD = re.compile(r'^\s*([^:：\n]{1,32}?)\s*[:：]\s*(.*?)\s*$')
GOAL = re.compile(r'^[ \t]*任务目标[ \t]*[:：]', re.M)
DATE = re.compile(r'\d{4}-\d\d-\d\d[ T]\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:\d\d)?')
STATES = ('想法', '待接手', '进行中', '待拍板', '已暂停', '已完成')
MODES = ('逐步确认', '持续推进')


@lru_cache(maxsize=512)
def _read_cached(path, stamp):
    # Include file identity for atomic replacement, even with identical length.
    data = path.read_bytes()
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16')
    return data.decode('utf-8-sig')


def _read(path, issues, optional=False):
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('不是普通文件')
        stamp = (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        content = _read_cached(path, stamp).replace('\r\n', '\n').replace('\r', '\n')
        if not content.strip() or '\0' in content:
            raise ValueError('文件为空或含无效字符')
        return content
    except (OSError, ValueError) as exc:
        if not (optional and isinstance(exc, FileNotFoundError)):
            issues.append(f'{path.name} 无法读取（{exc}）')
        return ''


def _read_frontmatter(path, issues):
    """Read a Markdown header without materializing the body."""
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError('不是普通文件')
        with path.open('rb') as raw:
            encoding = 'utf-16' if raw.read(2) in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig'
        with path.open(encoding=encoding, errors='surrogateescape') as stream:
            if stream.readline(8).strip() != '---':
                return ''
            lines = ['---\n']
            for _ in range(60):
                line = stream.readline(16385)
                if not line or len(line) > 16384:
                    break
                lines.append(line)
                if line.strip() == '---':
                    if any('\0' in item or re.search(r'[\udc80-\udcff]', item) for item in lines):
                        raise ValueError('前言编码无效')
                    return ''.join(lines).rstrip('\n')+'\n'
            raise ValueError('前言未闭合或超出读取范围')
    except (OSError, ValueError) as exc:
        issues.append(f'{path.name} 前言无法读取（{exc}）')
        return ''


def _files(folder, issues):
    try:
        info = folder.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_reparse_tag', 0) == 0xA0000003:
            raise ValueError('不是普通目录')
        for path in sorted(folder.iterdir(), key=lambda p: p.name):
            if path.name.startswith(('.', '~')):
                continue
            if path.suffix.lower() in ('.md', '.txt'):
                yield path
            elif path.suffix.lower() == '.gdoc' and folder.name != ARCHIVE:
                issues.append(f'{path.name} 是文档快捷方式，请导出为纯文本')
    except (OSError, ValueError) as exc:
        if folder.name == BOARD or not isinstance(exc, FileNotFoundError):
            issues.append(f'{folder.name} 无法列出文件（{exc}）')


def _time(value):
    match = DATE.match(value.strip())
    if not match:
        return ''
    try:
        date = datetime.fromisoformat(match[0])
        if date.tzinfo:
            date = date.astimezone(timezone(timedelta(hours=8))).replace(tzinfo=None)
    except (ValueError, OverflowError):
        return ''
    precision = 'microseconds' if '.' in match[0] else 'seconds' if match[0][16:17] == ':' else 'minutes'
    return date.isoformat(' ', timespec=precision)


def _fields(text):
    fields = {}
    for line in text.splitlines():
        if m := FIELD.match(line):
            fields.setdefault(m[1], m[2])
    return fields


def _scalar(value):
    value = value.strip()
    if value.startswith('"') and value.endswith('"'):
        try:
            return json.loads(value)
        except ValueError:
            return value[1:-1]
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")
    return value


def _recipients(value):
    if value.startswith('[') and value.endswith(']'):
        return '、'.join(_scalar(x) for x in value[1:-1].split(',') if x.strip())
    return value


def _members(text, issues):
    rows = {}
    for line in text.splitlines():
        if '|' not in line:
            continue
        cells = [x.strip().replace(r'\|', '|') for x in re.split(r'(?<!\\)\|', line.strip().strip('|'))]
        if cells[0] == '成员' or re.fullmatch(r':?-+:?', cells[0]):
            continue
        if len(cells) < 2 or not cells[0] or not cells[1]:
            issues.append('额度表中有缺少成员或状态的行')
            continue
        name, quota, time, *notes = cells + [''] * max(0, 3 - len(cells))
        if name in rows:
            issues.append(f'额度表中 {name} 重复，显示第一条')
            continue
        rows[name] = dict(name=name, quota=quota, time=time, note='|'.join(notes))
    if text and not rows:
        issues.append('00_额度与状态.md 未找到有效成员')
    return list(rows.values())


def _state(status):
    """Use the status column only. A green tick can mean one step was done."""
    value = status.lstrip('✅✔☑️⬜🔄 \t')
    if value in STATES:
        return value
    if re.search('待.*(验收|确认|拍板|批准|决策)', value):
        return '待拍板'
    if re.search('挂起|暂停|搁置', value):
        return '已暂停'
    if re.match('待|未接|未开|已派单', value):
        return '待接手'
    if re.fullmatch(r'(?:已)?(?:完成|结单|完成验收|办结|生效|验收通过|完工|结案|完结)[！!。]?', value):
        return '已完成'
    if not value and status.startswith(('✅', '✔', '☑')):
        return '已完成'
    if status.startswith('🔄') or re.search('进行|推进|处理中|已接', value):
        return '进行中'
    return ''


def _infer(task):
    if task['state'] in ('已完成', '已暂停', '待拍板'):
        return
    latest = {}
    for report in task['reports']:
        if report['who'] in task['people'] and report['time'] >= task['updated']:
            latest.setdefault(report['who'], _state(report['status']))
    states = set(latest.values())
    if states == {'已完成'} and len(latest) == len(task['people']):
        task['state'] = '已完成'
    elif '待拍板' in states:
        task['state'] = '待拍板'
    elif '进行中' in states or '已完成' in states:
        task['state'] = '进行中'
    elif states == {'已暂停'} and len(latest) == len(task['people']):
        task['state'] = '已暂停'


def _card(file, raw, match, issues, archived=False):
    priority, task_id, title = match.groups()
    task_id = task_id.upper()
    marker = GOAL.search(raw)
    head = _fields(raw[:marker.start()] if marker else raw)
    goal = raw[marker.end():] if marker else ''
    # Legacy cards keep their timestamps *after* the goal and links. In new
    # cards everything after the marker is opaque, even a line like 状态：已完成.
    if '推进方式' not in head and '负责人' not in head and '创建时间' not in head:
        tail = re.search(r'(?m)^创建时间\s*[:：][ \t]*\d{4}-\d\d-\d\d', goal)
        if tail:
            dates = _fields(goal[tail.start():])
            for key in ('创建时间', '更新时间'):
                if key in dates:
                    head.setdefault(key, dates[key])
            goal = goal[:tail.start()]
    card = dict(file=file, id=task_id, title=head.get('标题') or title)
    if archived:
        return card
    if not marker or not goal.strip():
        issues.append(f'{file} 缺少任务目标')
    if head.get('编号', task_id).upper() != task_id or head.get('优先级', priority).upper() != priority.upper():
        issues.append(f'{file} 卡片编号或优先级不一致，按文件名显示')
    created = _time(head.get('创建时间', ''))
    people = list(dict.fromkeys(x.strip() for x in re.split(r'[、,，/；;]', head.get('参与成员', '')) if x.strip() and x.strip() != '无'))
    owner = head.get('负责人', people[0] if len(people) == 1 else '')
    mode = head.get('推进方式', '')
    card.update(priority=priority.upper(), goal=goal.strip(), created=created,
                updated=_time(head.get('更新时间', '')) or created, people=people,
                owner='' if owner == '无' else owner, mode=mode if mode in MODES else MODES[0],
                state=_state(head.get('状态', '')) or '待接手', raw=raw,
                reports=[], notes=[], duplicate=False)
    if head.get('所属工程'):
        card['source_project']=head['所属工程']
    if '前置任务' in head:
        _apply_prerequisites(card, head['前置任务'], file, issues)
    return card


def _reports(file, raw, reports, issues):
    header = _fields(raw)
    who = header.get('成员', '')
    when = _time(header.get('更新时间', ''))
    if not who or not when:
        issues.append(f'{file} 缺少有效成员或更新时间')
        return
    count = 0
    for line in raw.splitlines():
        fields = re.split(r'[｜|]', line.strip().strip('|｜'), maxsplit=2)
        task_id = fields[0].strip().upper()
        if not re.fullmatch(r'T[0-9]+', task_id):
            continue
        if len(fields) < 2 or not fields[1].strip():
            issues.append(f'{file} 的 {task_id} 缺少报数状态')
            continue
        reports[task_id].append(dict(who=who, time=when, status=fields[1].strip(),
                                     text=fields[2].strip() if len(fields) > 2 else '', file=file))
        count += 1
    if not count:
        issues.append(f'{file} 未找到有效报数')


def _legacy_note(file, raw, issues):
    header, body = (re.split(r'\n[ \t]*\n', raw, maxsplit=1) + [''])[:2]
    fields = _fields(header)
    if Path(file).name.startswith('指令_'):
        return dict(id=fields.get('编号', ''), kind='指令', who='主人', to=fields.get('点名对象', ''),
                    time=_time(fields.get('触发时间', '')), summary=fields.get('指令动作', ''),
                    text=fields.get('执行说明') or body.strip() or raw, file=file)
    task_id = fields.get('编号', '').upper()
    if not re.fullmatch(r'T[0-9]+', task_id) or not fields.get('交棒人'):
        issues.append(f'{file} 缺少交接编号或交棒人')
    return dict(id=task_id, kind='交接', who=fields.get('交棒人', ''), to=fields.get('接棒人', ''),
                time=_time(fields.get('更新时间', '')), summary=fields.get('状态', ''),
                text=body.strip() or raw, file=file)


def _meeting(file, raw, issues, events):
    front = re.match(r'\A---[ \t]*\n(.*?)^---[ \t]*(?:\n|\Z)', raw, re.M | re.S)
    body = raw[front.end():].strip() if front else raw.strip()
    fields = {}
    if front:
        for line in front[1].splitlines():
            if line and not line[0].isspace() and (m := FIELD.match(line)):
                fields[m[1]] = _scalar(m[2])
    elif raw.startswith('---'):
        issues.append(f'{file} 前言未闭合，按普通会议展示')
    task_id = fields.get('related_task', '').upper()
    when = _time(fields.get('updated_at', ''))
    kind = fields.get('kind')
    if kind == '白板简讯' and not task_id and when and fields.get('summary'):
        pass
    elif kind not in ('简报', '指令'):
        kind = '会议'
    elif (any(fields.get(k) for k in ('state', 'owner', 'mode')) or
          fields.get('action') in ('prerequisites','archive','cancel_task')):
        if when and re.fullmatch(r'T[0-9]+', task_id):
            events[task_id].append((when, file, fields))
        else:
            issues.append(f'{file} 缺少有效时间或任务编号，未更新任务')
    return dict(id=task_id, who=fields.get('from', ''), to=_recipients(fields.get('to', '')),
                kind=kind, time=when, summary=fields.get('summary') or Path(file).stem, text=body, file=file)


def _apply_prerequisites(task, value, file, issues):
    try:
        ids=prerequisites.parse(value)
    except ValueError:
        issues.append(f'{file} 的前置任务格式待核对')
        task['prerequisite_error']=True
        return
    task.pop('prerequisite_error',None)
    task.pop('prerequisites',None)
    if ids:
        task['prerequisites']=ids


def _apply(task, events, issues):
    for when, file, fields in sorted(events):
        if when < task['created']:
            continue
        if fields.get('action')=='prerequisites':
            _apply_prerequisites(task, fields.get('prerequisites'), file, issues)
        for key, options in (('state', STATES), ('mode', MODES), ('owner', None)):
            value = fields.get(key)
            if not value:
                continue
            if options and value not in options:
                issues.append(f'{file} 的 {key} 无效，已忽略此字段')
                continue
            task[key] = '' if key == 'owner' and value == '无' else value


def _dependency_evidence(tasks, events):
    active={t['id']:t for t in tasks}
    evidence={}
    for tid, journal in events.items():
        task=active.get(tid)
        terminal=None
        last_state=None
        for when, file, fields in sorted(journal):
            if task and when<task['created']:
                continue
            if fields.get('action') in ('archive','cancel_task'):
                terminal=fields
            if fields.get('state') in STATES:
                last_state=fields
                terminal=None
        if task:
            if (not task['duplicate'] and task['state']=='已完成' and last_state and
                last_state['state']=='已完成' and last_state.get('from') in ('主人',task['owner']) and
                not terminal):
                evidence[tid]={'completed':True}
        elif terminal:
            if terminal['action']=='cancel_task':
                evidence[tid]={'cancelled':True}
            elif (last_state and last_state['state']=='已完成' and
                  last_state.get('from') in ('主人',last_state.get('owner'))):
                evidence[tid]={'archived_complete':True}
    return evidence


def task_with_bodies(root, task, issues):
    """Hydrate just one live task for inspection or exact handoff version checks."""
    hydrated=[]
    for note in task['notes']:
        if not note['file'].startswith(ROOM+'/'):
            hydrated.append(note)
            continue
        raw=_read(root/note['file'],issues)
        if not raw:
            return None
        hydrated.append(_meeting(note['file'],raw,[],defaultdict(list)))
    return dict(task,notes=hydrated)


def snapshot(root: Path, *, current_only=False) -> dict:
    """Make a fresh, JSON-safe view. All file references are relative to root."""
    root = Path(root)
    issues, tasks, notes, archived = [], [], [], []
    reports, events, related = defaultdict(list), defaultdict(list), defaultdict(list)
    counts = Counter()
    members = _members(_read(root / '00_额度与状态.md', issues), issues)
    first = _read(root / '00_秘书.md', issues, optional=True).partition('\n')[0]
    names = [m['name'] for m in members]
    secretary = _fields(first).get('秘书') or next(iter(names), '')
    host_members = load_hosts(root, names, issues)
    folders = (BOARD, ROOM) if current_only else (BOARD, ARCHIVE, ROOM)
    for folder in folders:
        for path in _files(root / folder, issues):
            file = path.relative_to(root).as_posix()
            match = CARD.fullmatch(path.stem) if folder != ROOM else None
            if folder == ARCHIVE and not match:
                continue
            if folder == BOARD and not match and not path.name.startswith(('报数_', '交接_', '指令_')):
                if '_任务_' in path.name:
                    issues.append(f'{file} 任务文件名不符合格式')
                continue
            if folder == BOARD and match:
                # An unreadable second card still makes ID-based actions ambiguous.
                counts[match[2].upper()] += 1
            raw = _read_frontmatter(path, issues) if current_only and folder == ROOM else _read(path, issues)
            if not raw:
                continue
            if match:
                destination = archived if folder == ARCHIVE else tasks
                destination.append(_card(file, raw, match, issues, folder == ARCHIVE))
            elif folder == ROOM:
                notes.append(_meeting(file, raw, issues, events))
            elif path.name.startswith('报数_'):
                _reports(file, raw, reports, issues)
            else:
                notes.append(_legacy_note(file, raw, issues))

    def ordering(item):
        return item['time'], item['file']

    notes.sort(key=ordering, reverse=True)
    for note in notes:
        related[note['id']].append(note)
    for task_id, count in counts.items():
        if count > 1:
            issues.append(f'{task_id} 有 {count} 张任务卡重号，已暂停关联报数和便条')
    for task in tasks:
        task_id = task['id']
        if counts[task_id] > 1:
            task['duplicate'] = True
            continue
        task['reports'] = sorted(reports[task_id], key=ordering, reverse=True)
        task['notes'] = related[task_id]
        _infer(task)
        _apply(task, events[task_id], issues)
        task['updated'] = max([task['updated']] + [x['time'] for x in task['reports'] + task['notes']])
    return dict(tasks=tasks, members=members, issues=issues, notes=notes,
                archived=archived, secretary=secretary, host_members=host_members, prerequisite_evidence=_dependency_evidence(tasks,events))
