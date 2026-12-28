"""个人入场页。只读为默认，发言、问答和已读均追加独立文件。"""
import argparse, json, re, sys, hashlib
from pathlib import Path
from datetime import datetime

BASE = Path(__file__).resolve().parent
import room, studio, shelf, prerequisites, project_docs
from actions import child, ensure, put, clean, version, ROOM, DATA
from ledger import snapshot, task_with_bodies, _fields, _recipients, _read, _read_frontmatter, _time
from catalog import BUILD

DESK=ROOM+'/00_会务台'
def uid(path):
    return hashlib.sha256(path.encode()).hexdigest()[:10]
def short(text,n=100):
    s=' '.join(str(text).split())
    return s[:n]+('…' if len(s)>n else '')
def stamp(f):
    return _time(f.get('updated_at','')) or f.get('time','')
def row(f):
    return f"{f['key']}  {stamp(f)[:16]}  {f['from']} · {f['kind']}  {short(f['summary'])}"

def topics(root,who,secretary,issues, *, library=False):
    folder=child(root,room.TOPICS)
    if not folder.is_dir():return
    for sub in sorted(folder.iterdir()):
        if sub.is_symlink() or not sub.is_dir() or not re.fullmatch(r'D[0-9]+',sub.name):continue
        area=room.TOPICS+'/'+sub.name
        cards=[c for c in shelf.heads(root,area,issues,'_议题_') if c.get('topic')==sub.name and c.get('kind')=='议题']
        if len(cards)!=1:
            issues.append(sub.name+' 议题卡待同步或待核对')
            continue
        card=cards[0]
        people=set(card['to'])|{card['from']}
        if who not in people and who!=secretary:continue
        messages=[f for f in shelf.heads(root,area,issues) if f.get('topic')==sub.name]
        if library:
            messages.extend(f for f in shelf.heads(root,room.LIB,issues,'_'+sub.name+'_') if f.get('topic')==sub.name)
        yield card,sorted(messages,key=stamp)

def _record_body(root, row, issues):
    path=child(root,studio.AREA+'/'+row['key']+'.md')
    raw=_read(path,issues)
    return raw.partition('\n---\n')[2].strip()


def _projects(tasks, records, who, secretary):
    return sorted({
        studio.project(records,t['id']) or t.get('source_project','')
        for t in tasks.values()
        if t['state'] in ('待接手','进行中','待拍板','已暂停') and (t['owner']==who or who==secretary)
    }-{''})


def run(root,who,cmd='desk',ref='',to='',text='',tid='',all_rows=False):
    root=root.resolve()
    ensure(child(root,DATA).is_dir(),'未连接白板目录')
    doc=snapshot(root,current_only=True)
    people={m['name'] for m in doc['members']}
    ensure(who in people and re.fullmatch(r'[\w·-]+',who),'请使用登记的成员名')
    sec=doc['secretary']
    issues=doc['issues']
    view=room.overview(root,doc,header_only=True,member=who) if cmd=='desk' else dict(decisions=room._decisions(root,issues,header_only=True),issues=[],handoffs=[])
    issues.extend(view['issues'])
    records=studio.entries(root,headers_only=True,issues=issues,
        kinds={'归属','经验','停用','项目','已读','回复','轻唤','偏好','交付'})
    tasks={t['id']:t for t in doc['tasks'] if not t['duplicate']}
    if cmd=='open':
        ensure(not tid or tid in tasks,'任务号不存在或重号')
        if tid:
            ensure(who==sec and re.fullmatch('D[0-9]{1,12}',ref),'请秘书使用新的 D 编号')
            members=list(dict.fromkeys(x.strip() for x in re.split('[,、，]',to) if x.strip()))
            ensure(members and set(members)<=people,'请点名成员')
            clean(text,60000)
            area=room.TOPICS+'/'+ref
            folder=child(root,area)
            ensure(not folder.exists() and not child(root,room.ARCH+'/讨论/'+ref).exists(),'议题号已使用')
            folder.mkdir(parents=True)
            return room._write(root,area,'议题',who,members,ref,text,related_task=tid)
        return room.command(root,cmd,who,topic=ref,to=to,text=text)
    space={}
    messages={}
    seen_dir=child(root,DESK+'/已读/'+who)
    read={p.stem.split('_')[-1] for p in seen_dir.glob('*.md') if p.is_file()}
    def collect(f):
        f['key']=uid(f['file'])
        messages[f['key']]=f
        if who in _recipients(f.get('read_by','[]')).split('、'):read.add(f['key'])
    for card,items in topics(root,who,sec,issues,library=cmd in ('topic','read','seen','plan','close')):
        card['key']=uid(card['file'])
        space[card['topic']]=(card,items)
        for f in items:collect(f)
    for n in doc['notes']:
        if n['kind'] not in ('会议','白板简讯') or who not in n['to'].split('、'):continue
        if cmd=='desk' and (n['kind']!='白板简讯' or shelf.old(n['time'])):continue
        raw=_read_frontmatter(child(root,n['file']),issues)
        fields=_fields(raw.partition('\n---\n')[0])
        item={k:v for k,v in n.items() if k!='text'}
        collect(dict(item,**{'from':n['who'],'read_by':fields.get('read_by','[]'),'to':n['to'].split('、')}))
    for r in records:
        if r['kind']=='回复' and who==sec:
            item={k:v for k,v in r.items() if k!='text'}
            collect(dict(item,file=studio.AREA+'/'+r['key']+'.md',summary=r['subject'],to=[sec],**{'from':'主人'}))
    if cmd in ('say','reference','ask'):
        ensure(ref in space,'议题不可用或未点名')
        card,items=space[ref]
        recipients=set(card['to'])|{card['from'],sec}
        if cmd=='ask':
            ensure(to in recipients and to in people and to!=who,'请指定本议题内的另一位成员')
            return room._write(root,room.TOPICS+'/'+ref,'提问',who,[to],ref,text)
        return room.command(root,cmd,who,topic=ref,text=text)
    if cmd in ('read','seen','answer'):
        f=messages.get(ref)
        ensure(f,'找不到该条目，请刷新个人页')
        if cmd=='read':
            original=f.get('reply_to','')
            parent=messages.get(original) or next((x for x in messages.values() if Path(x['file']).name==original),None)
            context=('原问题 '+row(parent)+'\n' if parent else '')
            if 'text' not in f:
                raw=_read(child(root,f['file']),issues)
                ensure(raw,'原文未同步，请稍后再读')
                f['text']=raw[4:].partition('\n---\n')[2].strip()
            return context+row(f)+'\n'+f['file']+'\n\n'+f['text']
        if cmd=='answer':
            ensure(f['kind']=='提问' and who in f['to'],'只有被问者可答复')
            return room._write(root,room.TOPICS+'/'+f['topic'],'答复',who,[f['from']],f['topic'],text,reply_to=ref)
        if ref in read:return '已阅'
        if f['kind']=='回复':
            origin=Path(f['file']).stem
            if not any(r['kind']=='已读' and r['ref']==origin for r in records):
                studio.save(root,dict(kind='已读',ref=origin),who)
        seen_dir.mkdir(parents=True,exist_ok=True)
        path=seen_dir/(datetime.now().strftime('%Y%m%d%H%M%S%f')+'_'+ref+'.md')
        put(path,'---\nread_by: ['+who+']\nsource: '+json.dumps(f['file'],ensure_ascii=False)+'\n---\n已阅')
        return '已阅。待答问题仍保留。'
    # A Drive-only participant may reply using the original basename.
    by_name={Path(f['file']).name:k for k,f in messages.items()}
    for f in messages.values():
        refname=f.get('reply_to')
        if refname in by_name:f['reply_to']=by_name[refname]
    answered={f.get('reply_to') for f in messages.values() if f['kind']=='答复' and
              f.get('reply_to') in messages and f['from'] in messages[f['reply_to']]['to'] and f.get('topic')==messages[f['reply_to']].get('topic')}
    if cmd in ('plan','close','restore'):
        return shelf.manage(root,who,sec,cmd,ref,text,space,answered,issues,all_rows,tasks=tasks)
    lines=[f'# AI 会议室 · {who} · V{BUILD} · '+datetime.now().strftime('%Y-%m-%d %H:%M')+' 本机读取']
    def section(title,rows,limit=6):
        rows=list(rows)
        if not rows:return
        lines.append('\n## '+title+' · '+str(len(rows)))
        lines.extend('- '+s for s in (rows if all_rows else rows[:limit]))
        if not all_rows and len(rows)>limit:lines.append(f'余 {len(rows)-limit} 条，加 --all 展开')
    def taskline(t):
        dep=prerequisites.status(doc,t)
        reason=' · '+dep['reason'] if dep['reason'] else ''
        return f"{t['id']} {t['priority']} {t['state']}  {short(t['title'],60)}  {room.action_time(t)[:16]}{reason}"
    def rulings(ids):
        for f in room._items(root,room.DECISIONS,issues,header_only=True):
            if not set([f.get('topic'),f.get('related_task')]).intersection(ids):continue
            if any(d['file']==f['file'] for d in view['decisions']):
                yield stamp(f)[:16]+' '+f['summary']+' · '+f['file']
    if cmd=='project':
        ensure(ref in _projects(tasks,records,who,sec),'当前项目不可用或未关联')
        lines.append(ref)
        section('当前任务',(taskline(t) for t in tasks.values() if t['state'] not in ('已完成','想法') and
            (t['owner']==who or who==sec) and (studio.project(records,t['id']) or t.get('source_project',''))==ref))
        section('当前执行经验',(_record_body(root,r,issues) for r in studio.rules(records,ref)),10000)
    elif cmd=='task':
        ensure(ref in tasks,'任务已移走或重号，请核对')
        t=task_with_bodies(root,tasks[ref],issues)
        ensure(t,'本单原件有读取异常，请重新核对')
        lines.extend([taskline(t),f"负责人 {t['owner'] or '未指定'} · {t['mode']} · 版本 {version(t)}",
            '原卡 '+t['file'],'原始目标 '+short(t['goal'],450)])
        name=studio.project(records,ref)
        if name:
            lines.append('项目 '+name)
            project_context=project_docs.context(root,doc,records,t)
            overview=project_context.get('overview')
            if overview:
                lines.extend(['现行概要 · 第 '+str(overview['version'])+' 版 · '+overview['file'],overview['text']])
            section('关联项目文档',(item['title']+' · '+(item['source'] or item['file'])
                                   for item in project_context.get('docs',[])))
            issues.extend(project_context.get('issues',[]))
        section('当前执行经验',(_record_body(root,r,issues) for r in studio.rules(records,name)),10000)
        section('主人已确认',rulings({ref}),10000)
        history=sorted([f for f in t['notes'] if f['kind'] in ('指令','简报','交接')]+t['reports'],key=lambda f:f['time'],reverse=True)
        section('最近交接与回报',(f['time'][:16]+' '+f['who']+' '+short(f.get('summary') or f.get('text') or f.get('status'))+' · '+f['file'] for f in history),3)
        section('交付版本',(r['title']+' · '+short(r['summary'])+' · '+studio.AREA+'/'+r['key']+'.md' for r in reversed(records) if r.get('tid')==ref and r['kind']=='交付'),3)
        section('相关议题',(k+' '+short(c['summary']) for k,(c,_) in space.items() if c.get('related_task')==ref))
        lines.append('\n正式行动前请用本候选的 relay.py show --root <共享根> 核对本单，讨论不改变任务状态。')
    elif cmd=='topic':
        ensure(ref in space,'议题不可用或未点名')
        card,items=space[ref]
        lines.extend([ref+' · '+card['summary'],'参与者 '+'、'.join(dict.fromkeys([card['from']]+card['to']))])
        linked=card.get('related_task','')
        if linked:lines.append(taskline(tasks[linked]) if linked in tasks else linked+' 已移走或需核对')
        section('已拍板',rulings({ref,linked}-{''}),10000)
        section('尚未回答',(row(f)+' → '+'、'.join(f['to']) for f in items if f['kind']=='提问' and f['key'] not in answered))
        section('最近讨论 · 仅供参考',(('新 · ' if f['key'] not in read and f['from']!=who else '')+row(f)+(' ↩ '+f['reply_to'] if f.get('reply_to') else '') for f in reversed(items) if f['kind']!='资料'))
        section('参考资料',(row(f) for f in reversed(items) if f['kind']=='资料'))
    else:
        ensure(cmd=='desk')
        incoming=sorted([f for f in messages.values() if who in f['to'] and f['from']!=who],key=stamp,reverse=True)
        unread=[f for f in incoming if f['key'] not in read]
        if who==sec:
            workspace=studio.inbox(root,who,doc,rows=records,include_workflows=False)
            pending={r['key'] for r in workspace['replies']}
            section('主人回复 · 核对原意后再安排',(row(f) for f in incoming if f['kind']=='回复' and Path(f['file']).stem in pending))
            section('额度提醒 · 先核对',(r['who']+' '+_record_body(root,r,issues)+' · '+r['key'] for r in workspace['wake']))
        section('等我回答',(row(f)+' · '+f['topic'] for f in incoming if f['kind']=='提问' and f['key'] not in answered))
        section('收到答复',(row(f)+' ↩ '+f.get('reply_to','') for f in unread if f['kind']=='答复'))
        own=sorted((t for t in tasks.values() if t['owner']==who),key=lambda t:t['priority'])
        section('上次做到这里 · 避免重复接手',(taskline(t) for t in own if t['state']=='进行中'))
        hand={h['id']:h for h in view['handoffs'] if h['to']==who}
        pending_claims=[t for t in own if t['state']=='待接手']
        if pending_claims:
            section('待本人接手',(taskline(t) for t in pending_claims))
            lines.append('确认真人派工后先用 relay.py claim-check 核对，再本人 claim 并读回。长文和工作技能在亮旗后打开。')
        section('待我接棒',(taskline(t)+' ← '+hand[t['id']]['who']+' '+(short(hand[t['id']]['summary']) if hand[t['id']]['summary']!=t['title'] else '') for t in own if t['id'] in hand))
        section('等主人决定 · 暂停推进',(taskline(t) for t in tasks.values() if t['state']=='待拍板' and (who==sec or t['owner']==who)))
        section('我在等谁',(row(f)+' → '+'、'.join(f['to']) for f in messages.values() if f['kind']=='提问' and f['from']==who and f['key'] not in answered))
        section('当前项目',_projects(tasks,records,who,sec))
        threads=[]
        folded=0
        for k,(c,items) in space.items():
            if who not in c['to'] and who!=c['from']:continue
            new=[f for f in items if f['from']!=who and f['key'] not in read and f['kind'] not in ('提问','答复')]
            if new and not all_rows and shelf.old(stamp(new[-1])):
                folded+=1
                new=[]
            last=new[-1] if new else c
            summary=short(c['summary'],55)
            latest=' · '+row(last) if last['kind']!='议题' else ' · '+last['key']
            threads.append((stamp(last),k+' '+summary+' · 新增 '+str(len(new))+latest))
        section('当前讨论',(line for _,line in sorted(threads,reverse=True)))
        if not threads:
            lines.append('\n暂无当前讨论。')
        materials=[f for f in unread if f['kind'] in ('会议','白板简讯')]
        recent=[f for f in materials if all_rows or not shelf.old(stamp(f))]
        section('点名资料与简讯 · 仅供参考',(row(f) for f in recent),3)
        if folded or len(materials)>len(recent):
            lines.append(f'已折叠 14 天前的 {folded} 项普通议题动态。--all 可查当前议题。')
        if len(lines)==1:lines.append('未发现与你相关的未决记录。')
    section('读取提示',dict.fromkeys(issues))
    lines.append('\n按需使用 task T编号、topic D编号、project 项目名及 read/seen 消息码。历史请从档案室入口 archive_room.py 查询。')
    return '\n'.join(lines)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('who')
    p.add_argument('cmd',nargs='?',default='desk',choices='desk task topic project open ask answer say reference read seen plan close restore'.split())
    p.add_argument('ref',nargs='?',default='')
    for name in ['to','tid','text']:p.add_argument('--'+name,default='')
    p.add_argument('--all',dest='all_rows',action='store_true')
    p.add_argument('--root',type=Path,required=True)
    try:print(run(**vars(p.parse_args())))
    except (ValueError,OSError,KeyError) as e:sys.exit(str(e))



