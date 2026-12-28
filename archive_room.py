"""Read-only archive search. Opening records is always explicit."""
import argparse
from datetime import date
import json
from pathlib import Path
import re
import sys

from actions import ARCH, ROOM, child, ensure
from catalog import BUILD
from ledger import _fields, _read, _read_frontmatter, _recipients
import room
import shelf

BASE = Path(__file__).resolve().parent
INDEX = '04_档案室/索引'
SEED = BASE / '档案室_初始索引.json'
KINDS = ('结案议题','历史报告','旧实验','废案')
TASK = re.compile(r'T[0-9]{1,12}')
TOPIC = re.compile(r'D[0-9]{1,12}')
IDENTIFIER = re.compile(r'[\w.-]{1,100}')


def _members(root):
    issues = []
    from ledger import _members as parse_members
    names = {m['name'] for m in parse_members(_read(child(root,'00_额度与状态.md'),issues),issues)}
    raw = _read(child(root,'00_秘书.md'),issues,optional=True)
    return names, _fields(raw).get('秘书') or 'Dots'


def _record(raw):
    ensure(isinstance(raw,dict),'索引条目须为对象')
    ensure(isinstance(raw.get('id'),str) and IDENTIFIER.fullmatch(raw['id']),'索引编号无效')
    ensure(raw.get('kind') in KINDS,'索引类别无效')
    for field in ('project','tid','topic','date','title','summary','source'):
        ensure(isinstance(raw.get(field),str),'索引字段缺失：'+field)
    ensure(raw['title'].strip() and raw['source'].strip(),'索引标题或来源缺失')
    ensure(not raw['tid'] or TASK.fullmatch(raw['tid']),'任务号无效')
    ensure(not raw['topic'] or TOPIC.fullmatch(raw['topic']),'议题号无效')
    ensure(re.fullmatch(r'\d{4}-\d{2}-\d{2}',raw['date']),'日期无效')
    date.fromisoformat(raw['date'])
    ensure(isinstance(raw.get('members'),list) and all(isinstance(n,str) and n for n in raw['members']),'需填写可见成员')
    ref=raw['source']
    p=Path(ref)
    ensure(not p.is_absolute() and '\\' not in ref and ':' not in ref and '..' not in p.parts and
           (ref.startswith(ARCH+'/') or ref.startswith(ROOM+'/')),'原件须为档案或会议室内的相对路径')
    return raw


def _catalog(root, month, tid, topic, check_legacy):
    folder=child(root,INDEX)
    issues=[]
    rows={}
    conflicts=set()
    def add(raw):
        item=_record(raw)
        key=item['id']
        if key in rows and rows[key]!=item:
            conflicts.add(key)
            issues.append(key+' 有冲突的索引条目')
        else:
            rows[key]=item
    for path in [SEED,*sorted(folder.glob('*.json'))]:
        if not path.is_file() or path.is_symlink():
            continue
        try:
            content=json.loads(path.read_text('utf-8-sig'))
            ensure(isinstance(content,list),'索引文件须为数组')
            records=[_record(item) for item in content]
        except (OSError,ValueError,TypeError) as error:
            issues.append(path.name+' 待核对 · '+str(error))
            continue
        for item in records:
            add(item)
    if check_legacy:
        for path in shelf.index_files(root,month,tid):
            ref=path.stem.split('_')[0]
            if (topic and topic!=ref) or path.is_symlink():
                continue
            try:
                raw=_read_frontmatter(path,issues)
                head=json.loads(_fields(raw)['record'])
                ensure(head.get('topic')==ref,'结案卡编号不符')
                add(dict(id=path.stem,kind='结案议题',project='',tid=head['task'] if TASK.fullmatch(head['task']) else '',
                    topic=ref,date=head['time'][:10],title=ref+' 结案',summary=head['summary'],
                    source=path.relative_to(root).as_posix(),members=head['members'],details='议题原件 '+shelf.HISTORY+'/'+ref))
            except (OSError,ValueError,KeyError,TypeError) as error:
                issues.append(path.name+' 待核对 · '+str(error))
        if topic and not month and not any(r['topic']==topic for r in rows.values()):
            area=shelf.HISTORY+'/'+topic
            for card in shelf.heads(root,area,issues,'_议题_'):
                if card.get('topic')!=topic or card.get('kind')!='议题':
                    continue
                related=card.get('related_task','')
                if tid and tid!=related:
                    continue
                raw=dict(id='旧归档-'+topic,kind='结案议题',project='',tid=related,topic=topic,
                    date=card['updated_at'][:10],title=card['summary'],summary='旧归档的日期取原议题登记日期',
                    source=card['file'],members=[card['from'],*card['to']])
                try:
                    add(raw)
                except (ValueError,TypeError) as error:
                    issues.append(topic+' 待核对 · '+str(error))
    return [r for key,r in rows.items() if key not in conflicts],list(dict.fromkeys(issues))


def run(root, who, command, ref='', *, project='', tid='', topic='', month='',
        kind='', include_discarded=False, page=1):
    ensure(not tid or TASK.fullmatch(tid),'任务号格式 T001')
    ensure(not topic or TOPIC.fullmatch(topic),'议题号格式 D012')
    ensure(not month or re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month),'月份格式 YYYY-MM')
    names, secretary = _members(root)
    ensure(who in names,'请使用登记成员名')
    if command=='search':
        ensure(project or tid or topic or month,'请选择项目、任务号、议题号或归档月份')
    else:
        ensure(IDENTIFIER.fullmatch(ref),'请使用检索结果中的索引编号')
        # Make exact legacy-card IDs independently readable.
        legacy_topic=ref.removeprefix('旧归档-') if ref.startswith('旧归档-') else ref.split('_')[0]
        topic=legacy_topic if TOPIC.fullmatch(legacy_topic) else topic
    rows,issues=_catalog(root,month,tid,topic,check_legacy=bool(not project and (tid or topic or month)))
    visible=[r for r in rows if (who==secretary or who in r['members']) and
             (include_discarded or r['kind']!='废案') and (not kind or r['kind']==kind) and
             (not project or r['project']==project) and (not tid or r['tid']==tid) and
             (not topic or r['topic']==topic) and (not month or r['date'][:7]==month)]
    lines=[f'# 档案室 · V{BUILD}']
    if command=='read':
        item=next((r for r in visible if r['id']==ref),None)
        ensure(item,'档案不存在、尚未同步或不在当前可见范围')
        path=child(root,item['source'])
        raw=_read(path,issues,optional=True)
        ensure(raw,'索引原件同步待核对')
        lines.extend([item['title'],item['source'],'',raw])
        if item.get('topic') and item['kind']=='结案议题':
            active=room.TOPICS+'/'+item['topic']
            archived=shelf.HISTORY+'/'+item['topic']
            if child(root,active).is_dir():
                lines.append('议题已重开，当前原件 '+active)
            elif child(root,archived).is_dir():
                lines.append('归档议题原件 '+archived)
        elif item.get('details'):
            lines.append(item['details'])
    else:
        visible.sort(key=lambda r:(r['date'],r['id']),reverse=True)
        limit=20
        ensure(page>=1,'页码须为正数')
        for item in visible[(page-1)*limit:page*limit]:
            topic_id=item['topic']
            reopened=topic_id and child(root,room.TOPICS+'/'+topic_id).is_dir() and item['kind']=='结案议题'
            path=child(root,item['source'])
            state=' · 已重开' if reopened else ''
            source=item['source'] if path.is_file() else item['source']+'（原件同步待核对）'
            lines.append(f"- {item['id']} · {item['date']} · {item['kind']} · {item['title']}{state}")
            lines.append(f"  {item['summary']} · {source}")
        lines.append(f'第 {page} 页，共 {len(visible)} 条。结果来自已登记索引及可定位的议题月卡。')
    if issues:
        lines.extend(['读取提示：',*issues])
    return '\n'.join(lines)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('who')
    parser.add_argument('command',choices=('search','read'))
    parser.add_argument('ref',nargs='?',default='')
    parser.add_argument('--root',type=Path,required=True)
    for option in ('project','tid','topic','month'):
        parser.add_argument('--'+option,default='')
    parser.add_argument('--kind',choices=KINDS,default='')
    parser.add_argument('--include-discarded',action='store_true')
    parser.add_argument('--page',type=int,default=1)
    try:
        print(run(**vars(parser.parse_args())))
    except (ValueError,OSError,KeyError) as error:
        sys.exit(str(error))

