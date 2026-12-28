"""V0.5.4. Cooperative project write rights. Mutations run inside actions.locked(root)."""
import hashlib, json, re
from actions import ensure, clean, child, ROOM
import studio, catalog

def digest(b):
    return hashlib.sha256(b).hexdigest()

def token(value):
    return digest(json.dumps(value,sort_keys=True,ensure_ascii=False).encode())[:24]

def path_id(raw):
    # Use a single comparison form for Windows paths, including case and separators.
    p=clean(raw,300).replace('\\','/')
    ensure(not re.search(r'[<>:"|?*~\x00-\x1f]',p),'请用相对路径，不用通配符、盘符或短文件名')
    for part in p.split('/'):
        ensure(part and part==part.strip() and not part.endswith('.') and
               not re.match(r'(?i)^(con|aux|nul|prn|com[0-9]|lpt[0-9])(\.|$)',part),'路径含空段、跳转或保留名')
    return p

def artifact(root,path):
    p=path_id(path)
    ensure(p.startswith(('00_AI会议室/03_资料库/','01_当前版本/')),'请填白板内资料库或当前版本下的相对文件路径')
    ensure(not any(s in ('02_历史版本','99_已归档') for s in p.split('/')),'历史目录不得直接登记为现行')
    f=root
    for part in p.split('/'):
        f=child(f,part)
        ensure(not f.is_junction(),'不允许目录联接')
    ensure(f.is_file() and f.stat().st_size>0,'交付文件缺失或为空，请等待同步')
    with f.open('rb') as src:
        return dict(path=p,sha256=hashlib.file_digest(src,'sha256').hexdigest())

def ver(v):
    ensure(isinstance(v,str) and re.fullmatch(r'\d{1,6}\.\d{1,6}\.\d{1,6}',v),'请输入三段数字版本')
    return tuple(map(int,v.split('.')))

def project_of(rows,t):
    p=studio.project(rows,t['id'])
    original=t.get('source_project','')
    return p or original

def group(rows,name):
    return next((r['workspace'] for r in reversed(rows) if r['kind']=='工程归并' and r['project']==name),name)


def read(root,doc,rows,name):
    workspace=group(rows,name)
    tasks={t['id']:t for t in doc['tasks'] if group(rows,project_of(rows,t))==workspace}
    active={}; done=[]; base=None; plan=None; issues=[]
    bindings=doc.get('host_members', {})
    order=[bindings[host] for host in ('Codex','Antigravity') if host in bindings] if workspace=='小苏的每日任务' else []
    events={n['file']:n for n in doc['notes']}
    refs=set()
    history=[]
    stable=candidate=last_decision=None
    check=catalog.integrity(root,rows,workspace)
    if check:issues.append(check)
    for r in rows:
        if r.get('workspace')!=workspace:continue
        history.append(r['key'])
        if r['kind']=='版本决议':
            if r['previous']!=catalog.tag(base) or active or plan:
                issues.append('版本决议与先前基线或在手修改权冲突');continue
            selected=r['selected'];op=r['decision']
            if op in ('采用候选','搁置候选'):
                if catalog.tag(candidate)!=catalog.tag(selected):
                    issues.append('候选指纹冲突');continue
                if op=='采用候选':base=selected
                candidate=None
            elif op in ('设为稳定','登记稳定'):stable=selected
            elif op in ('退回稳定','恢复历史'):base=selected
            else:issues.append('无法识别的版本决议')
            last_decision=dict(who=r['who'],time=r['time'],action=op,note=r['text'])
        if r['kind']=='工程规则':
            order=r['order']
            if r.get('base'):
                if base or candidate:issues.append('多个开发基线，先核对工程索引')
                else:base=r['base']
        if r['kind']=='并行分工':
            plan=r['plan'];done=[]
        if r['kind']=='合并验收':
            base=r['base'];plan=None;done=[]
        if r['kind']!='修改权':continue
        tid=r['tid'];ref=r['receipt']
        refs.add(ref)
        try:
            if ref not in events or events[ref]['id']!=tid or events[ref]['who']!=r['who'] or digest(child(root,ref).read_bytes())!=r['signature']:
                issues.append(tid+' 回执缺失或变化，保留原权并停等');continue
        except OSError:
            issues.append(tid+' 回执未同步，停等');continue
        if r['move']=='legacy':
            if active or base:issues.append(tid+' 旧交付与当前基线冲突')
            else:candidate=r['base']
        elif r['move']=='take':
            if candidate or catalog.tag(r.get('base'))!=catalog.tag(base):issues.append(tid+' 接棒版本冲突')
            if tid in active or (active and not plan):issues.append('持权记录冲突')
            active[tid]=r
        else:
            if tid not in active or active[tid]['who']!=r['who']:
                issues.append(tid+' 缺接手凭证');continue
            del active[tid]
            if plan:done.append(r)
            elif candidate:issues.append('候选重复，暂停接棒')
            else:candidate=r['base']
    for tid,t in tasks.items():
        if t['duplicate']:issues.append(tid+' 重号')
        if t['state']=='进行中' and tid not in active:issues.append(tid+' 已在执行，缺少可核对的交接')
        if any('_写权_' in n['file'] and n['file'] not in refs for n in t['notes']):
            issues.append(tid+' 缺修改权记录')
    for tid,r in active.items():
        t=tasks.get(tid)
        if not t or t['state']!='进行中' or t['owner']!=r['who']:
            issues.append(tid+' 持权状态不一致，禁止自动释放')
    if any('无法读取' in i or '无法列出' in i for i in doc['issues']):issues.append('白板读取不完整')
    if plan:
        for tid in plan['lanes']:
            if tid not in tasks and not any(r['tid']==tid for r in done):issues.append(tid+' 并行任务缺失')
    holders=list(active.values())
    return dict(workspace=workspace,order=order,base=base,stable=stable,candidate=candidate,
                last_decision=last_decision,plan=plan,holders=holders,done=done,
                error='；'.join(dict.fromkeys(issues)),stamp=token([workspace,history,base,plan,order,stable,candidate]),
                pending=[dict(tid=t['id'],who=t['owner']) for t in tasks.values() if t['state']=='待接手'])

def reason(g,tid,who):
    if g['error']:return g['error']
    if g['candidate']:return '等待主人验收候选 '+g['candidate']['version']
    if not g['base']:return '请先登记当前工程版本和原件'
    plan=g['plan']
    if plan:
        if len(g['done'])==len(plan['lanes']):return '等待'+plan['coordinator']+'协调合并验收'
        if tid not in plan['lanes'] or any(r['tid']==tid for r in g['done']):return '等待并行工作合并验收'
        if plan['lanes'][tid]['who']!=who:return '并行分工指定了其他成员'
    elif g['holders']:
        return '等待'+g['holders'][0]['who']+'交付 '+g['holders'][0]['tid']
    return ''

def for_task(root,doc,rows,t):
    name=project_of(rows,t)
    if not name:return None
    g=read(root,doc,rows,name)
    g['wait']=reason(g,t['id'],t['owner']) if t['state']=='待接手' else g['error']
    return g

def check_base(root,base):
    ensure(artifact(root,base['path'])['sha256']==base['sha256'],'原件内容已变化，停止接棒')

def next_base(root,b,prior,who,text,now):
    version=clean(b.get('release'),24)
    n=ver(version)
    if prior:ensure(n>ver(prior['version']),'交付版本必须高于基线')
    data=artifact(root,b.get('artifact'))
    if prior:ensure(data['path'].casefold()!=prior['path'].casefold(),'请保留旧版并独立交付')
    return dict(**data,version=version,who=who,note=clean(text,4000),time=now)

def prepare(root,doc,rows,t,actor,b,claim,state,now):
    g=for_task(root,doc,rows,t)
    if not g:
        ensure(not b.get('accept') and not b.get('artifact') and not b.get('release'),'工程归属已变化，先核对任务')
        return None
    tid=t['id']
    held=next((r for r in g['holders'] if r['tid']==tid),None)
    data=dict(kind='修改权',tid=tid,workspace=g['workspace'],who=actor)
    if claim:
        ensure(not g['wait'],g['wait'])
        ensure(b.get('accept')==g['stamp'],'先读最新交付与交接说明，以 --accept 确认当前工程戳')
        ensure(not any(x['owner']==actor and x['state']=='进行中' for x in doc['tasks']),'仍有在手任务')
        check_base(root,g['base'])
        lane=g['plan']['lanes'][tid] if g['plan'] else dict(scope='全工程',directory='独占')
        return dict(**data,move='take',scope=lane['scope'],directory=lane['directory'],base=g['base'])
    if held:
        ensure(not g['error'],g['error'])
        if state=='进行中' and b.get('owner')==held['who']:
            check_base(root,g['base'])
            return None
        ensure(actor==held['who'] and state in ('待拍板','已完成','待接手'),'仅持权人完整交付后可交棒，暂停请保留原权')
        check_base(root,g['base'])
        base=next_base(root,b,g['base'],actor,b.get('text'),now)
        catalog.validate_new(rows,g['workspace'],base)
        for r in g['done']:
            ensure(r['base']['path'].casefold()!=base['path'].casefold() and ver(r['base']['version'])!=ver(base['version']),'并行交付须使用独立路径和唯一版本')
        return dict(**data,move='give',base=base)
    if g['plan'] and tid in g['plan']['lanes'] and not any(r['tid']==tid for r in g['done']):
        ensure(state=='待接手' and b.get('owner')==g['plan']['lanes'][tid]['who'],'已划定并行范围，不能改派')
    if t['state']=='进行中':
        # Allow a pre-upgrade owner to close a legacy work item with a verified artifact.
        if state=='进行中' and b.get('owner')==t['owner']:return None
        ensure(actor==t['owner'] and state in ('待拍板','已完成') and not g['base']
               and not g['holders'] and not g['plan'] and g['error']==tid+' 已在执行，缺少可核对的交接'
               and not any(r['kind']=='修改权' and r['tid']==tid for r in rows),
               '旧任务在手，先人工核对交付')
        return dict(**data,move='legacy',base=next_base(root,b,None,actor,b.get('text'),now))
    return None

def configure(root,doc,rows,b,who):
    from datetime import datetime
    ensure(who=='主人','仅主人可以调整工程规则')
    name=clean(b.get('project'),40)
    names={r['project'] for r in rows if r['kind']=='项目'}
    ensure(name in names,'请选择已登记项目')
    g=read(root,doc,rows,name)
    ensure(b.get('stamp')==g['stamp'],'工程已有变化，请重新核对')
    ensure(not g['error'],g['error'])
    members={m['name'] for m in doc['members']}
    kind=b['kind']; workspace=g['workspace']
    meta=dict(project=name,workspace=workspace,req_key=b.get('key',''),who=who)
    now=datetime.now().isoformat(' ',timespec='seconds')
    note=clean(b.get('text',''),1200,True)
    if kind=='版本决议':return catalog.apply(root,doc,rows,g,b,who)
    ensure(not g['candidate'],'请先处理待验收版本')
    if g['base']:check_base(root,g['base'])
    if kind=='工程规则':
        order=b.get('order')
        ensure(isinstance(order,list) and all(isinstance(x,str) and x in members for x in order)
               and len(set(order))==len(order),'负责人顺位仅填已登记成员，不重复')
        base=None if g['base'] else next_base(root,b,None,who,note,now)
        studio.append(root,kind,note or '调整负责人顺位',order=order,base=base,**meta)
    elif kind=='工程归并':
        target=b.get('target')
        ensure(not g['base'] and target in names and name==workspace and name!=target and group(rows,target)==target
               and not any(r['kind']=='工程归并' and r['workspace']==name for r in rows),'仅可在建基线前关联另一个主工程')
        meta['workspace']=target
        studio.append(root,kind,'共用 '+target+' 的基线和修改权',**meta)
    elif kind=='并行分工':
        ensure(g['base'] and not g['plan'] and not g['holders'],'须在无持权人时预先划定范围')
        check_base(root,g['base'])
        coord=clean(b.get('coordinator'),16)
        ensure(coord in members and note,'必须明确协调人和共享契约')
        lanes={};owners=set();dirs=[];scopes=[]
        def add(raw,paths):
            path=path_id(raw)
            p=path.casefold()+'/'
            ensure(not any(p.startswith(x) or x.startswith(p) for x in paths),'并行目录或文件范围有交叉')
            paths.append(p)
            return path
        for line in clean(b.get('lanes'),3000).splitlines():
            fields=line.split('|')
            ensure(len(fields)==3,'分工每行填写 任务号 | 独立目录 | 文件或目录范围')
            tid=fields[0].strip()
            pending=next((x for x in g['pending'] if x['tid']==tid),None)
            ensure(pending and pending['who'] in members and pending['who'] not in owners,'仅接受同工程中不同成员的待接任务')
            owners.add(pending['who'])
            lanes[tid]=dict(who=pending['who'],directory=add(fields[1],dirs),
                            scope='、'.join(add(x,scopes) for x in fields[2].split(',')))
        ensure(len(lanes)>=2,'至少划定两项独立任务')
        studio.append(root,kind,note,plan=dict(coordinator=coord,contract=note,lanes=lanes),**meta)
    elif kind=='合并验收':
        plan=g['plan']
        ensure(plan and not g['holders'] and len(g['done'])==len(plan['lanes']),'请等所有并行交付完整落盘')
        for r in g['done']:check_base(root,r['base'])
        base=next_base(root,b,max((x['base'] for x in g['done']),key=lambda r:ver(r['version'])),who,note,now)
        ensure(all(base['path'].casefold()!=x['base']['path'].casefold() for x in g['done']+[dict(base=g['base'])]),'合并验收须交付新文件')
        catalog.validate_new(rows,g['workspace'],base)
        studio.append(root,kind,note,base=base,coordinator=plan['coordinator'],**meta)
    else:raise ValueError('未知工程操作')
    return '已记录，当前修改权不会因顺位而转移'

# Artifacts are rehashed at the write boundary. Keep one read result per workspace per inbox.
def preflight(root,g):
    if not g['base'] or g['error']:return
    try:check_base(root,g['base'])
    except (ValueError,OSError) as exc:
        g['error']='最新基线不可用，等待核对 · '+(str(exc) if isinstance(exc,ValueError) else '无法读取')

def cached_task(root,doc,rows,t,cache):
    name=project_of(rows,t)
    if not name:return None
    workspace=group(rows,name)
    if workspace not in cache:
        g=read(root,doc,rows,name)
        preflight(root,g)
        cache[workspace]=g
    g=cache[workspace]
    return dict(g,wait=reason(g,t['id'],t['owner']) if t['state']=='待接手' else g['error'])
