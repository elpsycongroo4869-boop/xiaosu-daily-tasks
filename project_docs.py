"""Append-only project documents keyed by the existing project registration."""
from datetime import datetime
from difflib import unified_diff
import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from uuid import uuid4

from actions import child, clean, ensure, locked, put, version
from ledger import _read, _read_frontmatter, snapshot
import ownership
import studio

AREA = '12_项目文档'
SECTIONS = {'goal': '项目目标', 'constraints': '约束', 'requirements': '已确认需求', 'open': '待决定的问题'}
KEY = re.compile(r'[a-f0-9]{32}')
KINDS = ('overview', 'document', 'reference', 'idea', 'proposal', 'link')
PUBLIC = ('overview', 'document', 'reference')


def projects(rows):
    result = {}
    for row in rows:
        if row['kind']=='项目' and re.fullmatch(r'[\w-]+',row['key']):
            result.setdefault(row['project'], row['key'])
    return result


def _project(rows, project_id):
    return next((name for name, key in projects(rows).items() if key==project_id), '')


def _area(root, project_id):
    return child(root,AREA+'/'+project_id)


def _events(root, project_id):
    events, issues = [], []
    for path in sorted(_area(root,project_id).glob('*.md')):
        try:
            h = _read_frontmatter(path,issues)
            if not h:
                raise ValueError('文档前言未同步')
            row = json.loads(h.splitlines()[1].removeprefix('record: '))
            ensure(isinstance(row,dict) and row['project_id']==project_id and row['kind'] in KINDS and
                   isinstance(row['id'],str) and KEY.fullmatch(row['id']) and path.stem.endswith('_'+row['id']),
                   '文档记录身份或类别不符')
            for field in ('doc','base','title','time','by','source','reason','confirmation','proposed_by','proposal','idea','request'):
                ensure(isinstance(row.get(field),str),'文档字段不完整')
            ensure((row['doc']=='overview' or KEY.fullmatch(row['doc'])) and isinstance(row.get('tasks'),dict)
                   and all(isinstance(t,str) and isinstance(f,str) for t,f in row['tasks'].items()),
                   '文档归属不完整')
            events.append(dict(row,file=path.relative_to(root).as_posix()))
        except (OSError, ValueError, KeyError, IndexError) as error:
            issues.append(f'{path.name} · {error}')
    return events, issues


def _replay(events):
    groups = {}
    approved = set()
    for row in events:
        if row['kind'] in PUBLIC and row['confirmation']=='主人':
            groups.setdefault(row['doc'],[]).append(row)
            if row['proposal']:
                approved.add(row['proposal'])
    current, history, issues = {}, {}, []
    for doc, items in groups.items():
        parents = {}
        for item in items:
            parents.setdefault(item['base'],[]).append(item)
        chain, seen, parent = [], set(), ''
        while len(parents.get(parent,[]))==1:
            next_row = parents[parent][0]
            if next_row['id'] in seen:
                break
            seen.add(next_row['id'])
            chain.append(next_row)
            parent=next_row['id']
        if len(chain)!=len(items):
            issues.append(items[0]['title']+' 有版本冲突或记录待同步，保留最后一份可核验版本')
        if chain:
            current[doc]=dict(chain[-1],revision=len(chain))
            history[doc]=[dict(item,revision=n) for n,item in enumerate(chain,1)]
    for row in events:
        if row['kind']=='link' and row['confirmation']=='主人' and row['doc'] in current:
            existing=current[row['doc']]
            existing['tasks']={**existing['tasks'],**row['tasks']}
    return current, history, approved, issues


def _content(root, record):
    body=_read(child(root,record['file']),[]).partition('\n---\n')[2].strip()
    ensure(body or record['kind'] in ('reference','link'),'文档正文暂未同步')
    return body


def _source(root, value):
    text=clean(value,600,True)
    if not text:
        return ''
    parsed=urlsplit(text)
    if parsed.scheme:
        ensure(text.startswith('https://') and parsed.hostname and not parsed.username and not parsed.password and
               not any(c.isspace() or ord(c)<32 for c in text),'外部原件请使用有效的 HTTPS 链接')
    else:
        p=Path(text)
        ensure(not p.is_absolute() and not text.startswith('/') and ':' not in text and '\\' not in text and '..' not in p.parts
               and not any(ord(c)<32 for c in text),'请填写共享库内的相对路径')
        child(root,text)
    return text


def _source_state(root,value):
    if not value:
        return ''
    if value.startswith('https://'):
        return '外部链接已登记'
    try:
        return '原件路径可见' if child(root,value).is_file() else '原件待同步'
    except ValueError:
        return '原件路径待核对'


def _outline(fields):
    ensure(isinstance(fields,dict),'请填写概要字段')
    parts=[]
    for key,title in SECTIONS.items():
        value=clean(fields.get(key,''),1800,key!='goal')
        parts.append('## '+title+'\n'+'\n'.join('> '+line for line in value.splitlines()))
    return '\n\n'.join(parts).strip()


def fields_from(body):
    titles={v:k for k,v in SECTIONS.items()}
    result={k:[] for k in SECTIONS}
    active=''
    for line in body.splitlines():
        if line.startswith('## '):
            active=titles.get(line[3:],'')
        elif active and line.startswith('>'):
            result[active].append(line[2:] if line.startswith('> ') else '')
    return {k:'\n'.join(v) for k,v in result.items()}


def _project_tasks(doc, rows, name):
    return {t['id']:t for t in doc['tasks'] if not t['duplicate'] and ownership.project_of(rows,t)==name}


def _evidence(tasks, rows):
    for t in tasks.values():
        related=[dict(title=n['kind']+' · '+n['summary'],source=n['file'],time=n['time'],tid=t['id'])
                 for n in t['notes'] if n['kind'] in ('简报','交接','指令')]
        related.extend(dict(title='报数 · '+r['status'],source=r['file'],time=r['time'],tid=t['id'])
                       for r in t['reports'])
        related.extend(dict(title='接棒 · '+n['summary'],source=n['pointer'],time=n['time'],tid=t['id'])
                       for n in t.get('project_handoffs',[]))
        seen={}
        for entry in sorted(related,key=lambda r:r['time'],reverse=True):
            seen.setdefault(entry['source'],entry)
        yield from list(seen.values())[:3]
    for row in rows:
        if row['kind']=='交付' and row.get('tid') in tasks:
            yield dict(title=row['title'],source=studio.AREA+'/'+row['key']+'.md',time=row['time'],tid=row['tid'])


def _linked(row,tasks,tid):
    return not tid or row['tasks'].get(tid)==tasks[tid]['file']


def _state(root, doc, rows, project_id):
    name=_project(rows,project_id)
    ensure(name,'项目未登记或入口已变化')
    tasks=_project_tasks(doc,rows,name)
    if any(t['state']=='待接手' for t in tasks.values()):
        import room
        for item in room.overview(root,doc,header_only=True)['handoffs']:
            if item['id'] in tasks:
                tasks[item['id']]=dict(tasks[item['id']],project_handoffs=[dict(item,pointer=item['file'])])
    events,issues=_events(root,project_id)
    current,history,approved,conflicts=_replay(events)
    return name,tasks,events,current,history,approved,issues+conflicts


def index(root,doc,rows,project_id,tid=''):
    name,tasks,events,current,history,approved,issues=_state(root,doc,rows,project_id)
    ensure(not tid or tid in tasks,'任务已变化或不属于该项目')
    overview=current.get('overview')
    evidence=sorted(_evidence({tid:tasks[tid]} if tid else tasks,rows),key=lambda r:r['time'],reverse=True)[:30]
    documents=[dict(r,sync=_source_state(root,r['source'])) for d,r in current.items()
               if d!='overview' and _linked(r,tasks,tid)]
    applied={r['idea'] for chain in history.values() for r in chain if r['idea']}
    pending=[r for r in reversed(events) if r['kind'] in ('idea','proposal') and
             r['id'] not in approved and r['id'] not in applied and _linked(r,tasks,tid)]
    return dict(project=name,project_id=project_id,tid=tid,overview=overview,docs=documents,
                pending=pending,evidence=evidence,issues=issues,checked_at=datetime.now().isoformat(' ',timespec='seconds'),
                available=[dict(doc=r['doc'],title=r['title'],id=r['id']) for d,r in current.items()
                           if d!='overview' and tid and not _linked(r,tasks,tid)],
                tasks=[dict(id=t['id'],title=t['title'],state=t['state'],version=version(t)) for t in tasks.values()])


def read(root,doc,rows,project_id,record_id):
    _,_,events,current,history,approved,issues=_state(root,doc,rows,project_id)
    record=next((r for r in events if r['id']==record_id),None)
    ensure(record,'记录已移走或尚未同步')
    body=_content(root,record)
    entries=history.get(record['doc'],[])
    previous=next((item for item in entries if item['id']==record['base']),None)
    return dict(record=record,text=body,fields=fields_from(body) if record['doc']=='overview' else {},
                history=[{k:item[k] for k in ('id','revision','time','by','reason','confirmation')} for item in reversed(entries)],
                prior=previous['id'] if previous else '',current=current.get(record['doc'],{}).get('id',''),
                approved=record['id'] in approved,issues=issues)


def compare(root,doc,rows,project_id,record_id):
    _,_,events,_,_,_,_=_state(root,doc,rows,project_id)
    current=next((r for r in events if r['id']==record_id and r['kind'] in ('overview','document','proposal','reference')),None)
    ensure(current and current['base'],'当前记录没有可对照的前版')
    previous=next((r for r in events if r['id']==current['base'] and r['doc']==current['doc'] and
                   r['kind'] in PUBLIC and r['confirmation']=='主人'),None)
    ensure(previous,'前版正文待同步')
    diff=unified_diff(_content(root,previous).splitlines(),_content(root,current).splitlines(),
                      fromfile='前版 '+previous['time'],tofile='本版 '+current['time'],n=2,lineterm='')
    return dict(title=current['title'],text='\n'.join(diff) or '正文相同')
    

def read_source(root,doc,rows,project_id,source):
    _,tasks,events,_,_,_,_=_state(root,doc,rows,project_id)
    ensure(any(row['source']==source for row in _evidence(tasks,rows)) or
           any(row['source']==source for row in events),'原件未关联到当前项目')
    ref=_source(root,source)
    ensure(ref and not ref.startswith('https://'),'外部原件请打开 HTTPS 链接')
    path=child(root,ref)
    ensure(path.is_file(),'原件待同步')
    if path.suffix.lower() not in ('.md','.txt') or path.stat().st_size>512000:
        return dict(source=ref,text='',preview=False)
    body=_read(path,[])
    ensure(body,'原件待同步')
    return dict(source=ref,text=body,preview=True)


def edit(root,b,actor):
    op=b['action']
    project_id=clean(b.get('project_id'),100)
    request=clean(b.get('key'),32)
    ensure(KEY.fullmatch(request),'写入须有唯一操作编号')
    ensure(op in ('idea','proposal','overview','document','reference','confirm','link'))
    with locked(root):
        doc=snapshot(root,current_only=True)
        rows=studio.entries(root,headers_only=True,kinds={'项目','归属','交付'})
        _,tasks,events,current,_,approved,issues=_state(root,doc,rows,project_id)
        ensure(actor==doc['secretary'] if op=='proposal' else actor=='主人','请由主人或当前秘书按职责操作')
        ensure(not issues,'文档索引有冲突或同步异常，请先核对')
        signature=hashlib.sha256(json.dumps(b,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        existing=next((r for r in events if r['request']==request),None)
        if existing:
            ensure(existing.get('signature')==signature and existing['by']==actor,'该操作编号已用于其他写入')
            return dict(message='该次更新已记录',id=existing['id'])
        item_id=uuid4().hex
        tid=clean(b.get('tid',''),20,True)
        linked={}
        if tid:
            t=tasks.get(tid)
            ensure(t and t['file']==b.get('task_file'),'任务归属已变化，请重新核对')
            linked={tid:t['file']}
        reason=clean(b.get('reason',''),240,True)
        purpose=clean(b.get('purpose',''),160,True)
        source=_source(root,b.get('source',''))
        base=clean(b.get('base',''),32,True)
        idea=clean(b.get('idea',''),32,True)
        proposal=''
        proposed_by=''
        kind=op
        title='项目概要'
        target='overview'
        confirmation='主人'
        new_body=''
        if op=='confirm':
            proposal=clean(b.get('proposal',''),32)
            p=next((r for r in events if r['id']==proposal and r['kind']=='proposal'),None)
            ensure(p and proposal not in approved,'找不到待确认提案')
            ensure(b.get('base','')==p['base'],'确认页已过期，请重新读取提案')
            kind=p.get('target_kind')
            ensure(kind in ('overview','document'),'提案目标无效')
            target,title,source,linked,idea=p['doc'],p['title'],p['source'],p['tasks'],p['idea']
            ensure(all(t in tasks and tasks[t]['file']==f for t,f in linked.items()),'提案关联任务已有变化')
            proposed_by=p['by']
            purpose=p.get('purpose','')
            reason=reason or p['reason']
            new_body=_content(root,p)
        elif op=='link':
            target=clean(b.get('doc'),32)
            actual=current.get(target)
            ensure(actual and target!='overview' and linked,'请先选择文档和所属任务')
            ensure(base==actual['id'],'文档已更新，请重新核对')
            ensure(not all(actual['tasks'].get(t)==f for t,f in linked.items()),'文档已关联到此任务')
            title=actual['title']
        elif op=='idea':
            target=item_id
            title=clean(b.get('title'),90)
            new_body=clean(b.get('text'),2600)
            confirmation=''
        elif op=='reference':
            target=clean(b.get('doc',''),32,True) or item_id
            ensure(KEY.fullmatch(target),'文档编号无效')
            title=clean(b.get('title'),90)
            ensure(source,'请填写原文链接或共享库相对路径')
            new_body=clean(b.get('text',''),1600,True)
        else:
            content_kind=b.get('target_kind','overview') if op=='proposal' else op
            ensure(content_kind in ('overview','document'))
            if content_kind=='overview':
                new_body=_outline(b.get('fields'))
            else:
                target=clean(b.get('doc',''),32,True) or item_id
                ensure(KEY.fullmatch(target),'文档编号无效')
                title=clean(b.get('title'),90)
                new_body=clean(b.get('text'),9000)
            if op=='proposal':
                proposed_by=actor
                confirmation=''
        if idea:
            ensure(any(r['kind']=='idea' and r['id']==idea for r in events),'找不到原始想法')
        actual=current.get(target)
        if kind not in ('idea','link'):
            ensure(base==(actual['id'] if actual else ''),'现行文档已更新，请刷新后再提交')
            if actual:
                expected=b.get('target_kind','overview') if kind=='proposal' else kind
                ensure(actual['kind']==expected,'文档类型不可在修改时更换')
                linked={**actual['tasks'],**linked}
                ensure(reason,'请说明本次修改缘由')
                source=source or actual['source']
                purpose=purpose or actual.get('purpose','')
        if kind=='proposal':
            ensure(idea or source,'秘书提案请注明原想法或来源')
        row=dict(id=item_id,kind=kind,doc=target,base=base,title=title,project_id=project_id,
                 time=datetime.now().isoformat(' ',timespec='microseconds'),by=actor,
                 purpose=purpose,source=source,tasks=linked,reason=reason,confirmation=confirmation,
                 proposal=proposal,proposed_by=proposed_by,idea=idea,request=request,signature=signature)
        if kind=='proposal':
            row['target_kind']=b.get('target_kind','overview')
        area=_area(root,project_id)
        area.mkdir(parents=True,exist_ok=True)
        put(child(area,datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'_'+item_id+'.md'),
            '---\nrecord: '+json.dumps(row,ensure_ascii=False)+'\n---\n'+new_body)
    return dict(message='已记录'+('，等待主人确认' if kind in ('proposal','idea') else ''),id=item_id)


def context(root,doc,rows,task):
    name=ownership.project_of(rows,task)
    project_id=projects(rows).get(name)
    if not project_id:
        return {}
    events,issues=_events(root,project_id)
    current,_,_,conflicts=_replay(events)
    overview=current.get('overview')
    result=dict(project_id=project_id,overview=None,docs=[],issues=issues+conflicts)
    if overview:
        try:
            result['overview']=dict(file=overview['file'],version=overview['revision'],time=overview['time'],
                                    text=_content(root,overview))
        except ValueError:
            result['issues'].append('已确认概要正文待同步')
    result['docs']=[dict(title=r['title'],file=r['file'],source=r['source'],revision=r['revision'])
                    for r in current.values() if r['doc']!='overview' and r['tasks'].get(task['id'])==task['file']]
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=('index','read','propose'))
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--who',required=True)
    p.add_argument('--project',required=True)
    p.add_argument('--id',default='')
    p.add_argument('--file',type=Path)
    a=p.parse_args()
    s=snapshot(a.root,current_only=True)
    ensure(a.who in {m['name'] for m in s['members']},'请使用登记成员名')
    rows=studio.entries(a.root,headers_only=True,kinds={'项目','归属','交付'})
    key=projects(rows).get(a.project,a.project)
    if a.action=='propose':
        ensure(a.file and a.who==s['secretary'],'由当前秘书提交提案 JSON')
        body=json.loads(a.file.read_text('utf-8-sig'))
        result=edit(a.root,dict(body,action='proposal',project_id=key,key=body.get('key') or uuid4().hex),a.who)
    elif a.action=='read':
        result=read(a.root,s,rows,key,a.id)
    else:
        result=index(a.root,s,rows,key)
    print(json.dumps(result,ensure_ascii=False,indent=2))

