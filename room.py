"""小苏的每日任务 · 会议室。指路文件不参与任务状态计算。"""
import argparse, studio, skills, quota_guard
from datetime import datetime
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

from actions import DATA, ROOM, ARCH, child, clean, ensure, put, version
from ledger import _files, _read, _read_frontmatter, task_with_bodies, _fields, _scalar, _recipients, _time, snapshot, GOAL

TOPICS = ROOM + '/01_讨论中'
BOX = ROOM + '/02_接棒箱'
LIB = ROOM + '/03_资料库'
DECISIONS = DATA + '/04_已拍板'


def _write(root, area, kind, who, people, ref, text, **extra):
    text = clean(text, 60000)
    now = datetime.now()
    name = f'{now:%Y%m%d%H%M%S%f}_{ref}_{kind}_{who}_{uuid4().hex[:12]}.md'
    path = child(root, area + '/' + name)
    path.parent.mkdir(exist_ok=True, parents=True)
    fields = {'from': who, 'to': people, 'updated_at': now.isoformat(' '),
              'kind': kind, 'topic' if ref.startswith('D') else 'related_task': ref,
              'summary': ' '.join(text.splitlines()[0].split())[:180], **extra, 'read_by': []}
    head = '\n'.join(f'{k}: {json.dumps(v,ensure_ascii=False)}' for k,v in fields.items())
    put(path, f'---\n{head}\n---\n\n{text}')
    return path.relative_to(root).as_posix()


def _items(root, area, issues, pattern='', *, header_only=False):
    folder = child(root, area)
    for path in _files(folder, issues):
        if pattern and pattern not in path.name:
            continue
        raw = (_read_frontmatter if header_only else _read)(path, issues)
        if not raw:
            continue
        try:
            head, sep, body = raw[4:].partition('\n---\n')
            ensure(raw.startswith('---\n') and sep)
            f = {k:_scalar(v) for k,v in _fields(head).items()}
            f['to'] = _recipients(f.get('to','[]')).split('、')
            ensure(_time(f.get('updated_at','')) and f.get('from') and f.get('summary'))
            f.update(file=path.relative_to(root).as_posix(), text=body.strip())
            yield f
        except (ValueError, TypeError, AttributeError):
            issues.append(f'{path.name} 缺少有效的会议前言，已跳过')


def _source(root,t, *, header_only=False):
    """Only trust a state-bearing event as the source of a handoff."""
    for n in t['notes']:
        if n['kind'] in ('简报','指令') and n['time'] >= t['created'] and n['time'] and n['to']==t['owner']:
            reader = _read_frontmatter if header_only else _read
            head = reader(child(root,n['file']),[]).partition('\n---\n')[0]
            fields = _fields(head)
            if fields.get('owner')==t['owner'] and fields.get('state')=='待接手':
                return n
    sender=_fields(GOAL.split(t['raw'],1)[0]).get('派单人') or '原任务卡'
    return dict(who=sender,time=t['created'],summary=t['title'],file=t['file'])


def record_handoff(root, tid, who, to, key):
    t = next((t for t in snapshot(root)['tasks'] if t['id']==tid and not t['duplicate']), None)
    if not t or t['state']!='待接手' or t['owner']!=to:
        return
    n = _source(root,t)
    if n['who']==who and n['file'].endswith('_'+key+'.md'):
        _write(root, BOX, '接棒', who, [to], tid, n['summary']+'\n\n请复核 '+n['file'],
               version=version(t), source=n['file'])


def action_time(t):
    stamps=[t['created']]+[r['time'] for r in t['reports']]
    stamps.extend(n['time'] for n in t['notes'] if n['kind'] in ('交接','指令','简报'))
    if not any(n['kind']=='会议' for n in t['notes']):
        stamps.append(t['updated'])
    return max(stamps)


def _action_fields(root,n):
    head=_read(child(root,n['file']),[]).partition('\n---\n')[0]
    return {k:_scalar(v) for k,v in _fields(head).items() if k in ('state','owner')}


def _review_source(root,t,secretary,reads):
    # ledger 已按时间、路径倒序排列。仅同一轮、同一原件的副本共享已阅记录。
    notes=(n for n in t['notes'] if n['kind'] in ('指令','简报') and n['time'] and n['time']>=t['created'])
    latest=next(notes,None)
    if not latest or latest['kind']!='简报' or not latest['who']:
        return
    fields=_action_fields(root,latest)
    if fields.get('state')!='待拍板':
        return
    author=latest['who']
    forwarded=author!=t['owner']
    if forwarded and (t['owner']!=secretary or fields.get('owner')!=secretary):
        return

    # 原卡直接在办也可交付。后续派单或接手优先，不能拿更早一棒的接单来证明本轮。
    card=_fields(GOAL.split(t['raw'],maxsplit=1)[0])
    prior=card.get('负责人',t['people'][0] if len(t['people'])==1 else '')
    active=card.get('状态')=='进行中'
    copies=[latest]
    for n in notes:
        if all(n[k]==latest[k] for k in ('time','kind','who','summary','text')) and _action_fields(root,n)==fields:
            copies.append(n)
            continue
        prev=_action_fields(root,n)
        if not prev:
            continue
        if prev.get('state')=='已完成':
            return
        prior=prev.get('owner',prior)
        active=prev.get('state')=='进行中' and n['kind']=='简报' and n['who']==author
        break
    if forwarded:
        if not active or prior!=author:
            return
    elif prior and prior!=author:
        return
    # 已存在读写记录时保持原文件引用，避免同步副本把历史简报抬回未读。
    return max(copies,key=lambda n:(n['file'] in reads,reads.get(n['file'],{}).get('time','')))


def review_rows(root, doc, *, reads=None, decisions=None):
    if reads is None:
        reads=studio.bulletin_reads(studio.entries(root))
    if decisions is None:
        decisions=_decisions(root,[])
    decided={}
    for d in decisions:
        decided[d['id']]=max(decided.get(d['id'],''),_time(d['time']))
    for t in doc['tasks']:
        if t['duplicate'] or t['state']!='待拍板':
            continue
        latest=_review_source(root,t,doc['secretary'],reads)
        if latest and latest['time']>decided.get(t['id'],''):
            read=reads.get(latest['file'],{})
            yield dict(id=t['id'],who=latest['who'],time=latest['time'],
                       summary=latest['summary'],file=latest['file'],
                       owner_read=bool(read.get('read')),owner_read_at=read.get('time',''))


def _decisions(root,issues, *, header_only=False):
    decisions=[]
    for f in _items(root, DECISIONS, issues, header_only=header_only):
        ref = f.get('topic') or f.get('related_task','')
        if (f.get('kind')=='拍板' and f.get('confirmed_by')=='主人' and f.get('evidence','').strip()
                and re.fullmatch('[TD][0-9]+',ref)):
            decisions.append(dict(id=f.get('related_task') or ref,who=f['from'],time=f['updated_at'],summary=f['summary'],file=f['file']))
        else:
            issues.append(f"{f['file']} 缺少明确的主人拍板记录")
    return decisions


def overview(root: Path, doc: dict, *, header_only=False, member=None):
    """Owner-facing summaries only. No topic or reference bodies."""
    issues, handoffs = [], []
    decisions=_decisions(root,issues,header_only=header_only)
    members = {m['name'] for m in doc['members']}
    pending = {t['id']:t for t in doc['tasks'] if not t['duplicate'] and t['state']=='待接手' and t['owner'] in members and (member is None or t['owner']==member)}
    pointers = {}
    mismatches = set()
    pending_versions = {}
    if pending:
        for f in _items(root, BOX, issues, header_only=header_only):
            t = pending.get(f.get('related_task'))
            if not t or f.get('kind')!='接棒' or f['to']!=[t['owner']]:
                continue
            n = _source(root,t,header_only=header_only)
            if f.get('source')!=n['file'] or f['from']!=n['who']:
                mismatches.add(t['id'])
                continue
            if t['id'] not in pending_versions:
                full = task_with_bodies(root,t,issues) if header_only else t
                pending_versions[t['id']] = (full.get('version') or version(full)) if full else None
            if f.get('version') and f['version']==pending_versions[t['id']]:
                pointers[t['id']] = f['file']
            else:
                mismatches.add(t['id'])
    if header_only:
        issues.extend(tid+' 接棒指针需核对，已显示正式来源' for tid in sorted(mismatches-pointers.keys()))
    for tid,t in pending.items():
        n = _source(root,t,header_only=header_only)
        handoffs.append(dict(id=tid,who=n['who'],to=t['owner'],time=n['time'],
                             summary=n['summary'],file=pointers.get(tid,n['file'])))
    return dict(decisions=decisions[::-1],handoffs=sorted(handoffs,key=lambda h:h['time'],reverse=True),issues=issues)


def decide(root, tid, who, text, confirmed=False):
    ensure(who=='主人' and confirmed is True,'请主人明确确认')
    ensure(any(t['id']==tid and not t['duplicate'] for t in snapshot(root)['tasks']),'请核对正式任务编号')
    return _write(root,DECISIONS,'拍板',who,['主人'],tid,' '.join(clean(text,180).split()),
                  confirmed_by='主人',evidence='主人在白板明确确认')


def command(root, action, who, topic='', to='', text='', tid='', confirmed_by_owner=False, evidence=''):
    ensure(child(root,DATA).is_dir(),'共享库未连接')
    doc = snapshot(root)
    members = {m['name'] for m in doc['members']}
    ensure(who in members and re.fullmatch(r'[\w·-]+',who),'成员未登记')
    secretary = who == doc['secretary']
    issues = doc['issues']
    if action=='inbox':
        view = overview(root,doc)
        invitations = []
        folder = child(root,TOPICS)
        if folder.is_dir():
            for sub in sorted(folder.iterdir()):
                if not re.fullmatch('D[0-9]+',sub.name) or not sub.is_dir() or sub.is_symlink():
                    continue
                for f in _items(root, TOPICS+'/'+sub.name, issues, '_议题_'):
                    if f['kind']=='议题' and (who in f['to'] or who==f['from']):
                        invitations.append({k:f[k] for k in ('topic','summary','file','updated_at')})
        mine = [dict(id=t['id'],state=t['state'],title=t['title'],version=version(t),file=t['file'],updated=action_time(t))
                for t in doc['tasks'] if t['owner']==who and not t['duplicate'] and t['state'] in ('待接手','进行中','待拍板')]
        mine.sort(key=lambda t:t['updated'],reverse=True)
        return dict(workspace=studio.inbox(root,who,doc),skills=skills.inbox(root,who,doc),quota_policy=quota_guard.policy_summary(root,who,doc),tasks=mine,reviews=sorted(review_rows(root,doc,decisions=view['decisions']),key=lambda r:r['time'],reverse=True) if secretary else [],handoffs=[h for h in view['handoffs'] if h['to']==who],
                    bulletins=[{k:n[k] for k in ('who','time','summary','file')} for n in doc['notes'] if n['kind']=='白板简讯' and who in n['to'].split('、')][:5],
                    topics=invitations,issues=issues+view['issues'])
    ensure(re.fullmatch('D[0-9]{1,12}',topic),'请指定议题号，如 D012')
    area = TOPICS+'/'+topic
    folder = child(root, area)
    history = child(root, ARCH+'/讨论/'+topic)
    if action=='open':
        ensure(secretary,'由当前秘书发起议题')
        people = list(dict.fromkeys(x.strip() for x in re.split('[、,，]',to) if x.strip()))
        ensure(people and set(people)<=members,'请点名已登记的成员')
        clean(text,60000)
        ensure(not history.exists() and not folder.exists(),'议题号已使用')
        folder.mkdir(parents=True)
        return _write(root,area,'议题',who,people,topic,text)
    ensure(folder.is_dir(),'未找到活动议题')
    cards = list(_items(root,area,issues,'_议题_'))
    ensure(len(cards)==1 and cards[0].get('topic')==topic and cards[0].get('kind')=='议题','请检查议题卡')
    card = cards[0]
    ensure(secretary or who in card['to'] or who==card['from'],'请查阅点名自己的议题')
    if action=='show':
        entries = [f for f in _items(root,area,issues) if f.get('topic')==topic]
        refs = [{k:f[k] for k in ('summary','file','updated_at')} for f in _items(root,LIB,issues,'_'+topic+'_')
                if f.get('topic')==topic and f['kind']=='资料']
        decisions = [d for d in overview(root,doc)['decisions'] if d['id']==topic]
        return dict(entries=entries,references=refs,decisions=decisions,issues=issues)
    if action in ('say','reference'):
        return _write(root,area if action=='say' else LIB,'发言' if action=='say' else '资料',who,card['to'],topic,text)
    ensure(secretary,'请由当前秘书记录或归档')
    if action=='decide':
        ensure(confirmed_by_owner and evidence.strip(),'须有主人明确确认及依据')
        ensure(not tid or any(t['id']==tid and not t['duplicate'] for t in doc['tasks']),'请核对正式任务编号')
        return _write(root,DECISIONS,'拍板',who,['主人'],topic,' '.join(clean(text,180).split()),
                      confirmed_by='主人',evidence=clean(evidence,1000),related_task=tid)
    ensure(action=='archive' and not history.exists(),'归档目标已存在')
    history.parent.mkdir(parents=True,exist_ok=True)
    folder.rename(history)
    return history.relative_to(root).as_posix()


if __name__=='__main__':
    from board import locate
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['inbox','show','open','say','reference','decide','archive'])
    p.add_argument('--root',type=Path,default=locate())
    p.add_argument('--who',required=True)
    for arg in ('topic','to','text','tid','evidence'):
        p.add_argument('--'+arg,default='')
    p.add_argument('--confirmed-by-owner',action='store_true')
    try:
        print(json.dumps(command(**vars(p.parse_args())),ensure_ascii=False))
    except (ValueError,OSError,KeyError) as exc:
        sys.exit(str(exc))
