"""小苏的每日任务 · 项目工作台。独立 Markdown 记录，不改原卡。"""
from datetime import datetime
from pathlib import Path
import json, re, difflib, time, uuid
from actions import child, ensure, clean, put, locked
from ledger import snapshot, _read_frontmatter
from member_hosts import QUOTA_SOURCES, host_for
AREA='09_项目工作台'
def entries(root, *, headers_only=False, issues=None, kinds=None):
    folder=child(root,AREA)
    out=[]
    for p in sorted(folder.glob('*.md')):
        if p.is_symlink():continue
        if kinds is not None and not any('_'+kind+'_' in p.name for kind in kinds):continue
        raw=_read_frontmatter(p,issues if issues is not None else []) if headers_only else p.read_text('utf-8-sig')
        if not raw.startswith('---\nrecord: '):continue
        if headers_only:
            head,body=raw.splitlines()[1],''
        else:
            head,body=raw.split('\n---\n',1)
        try:
            row=json.loads(head.split('record: ',1)[1])
        except ValueError:
            if not headers_only:
                raise
            if issues is not None:
                issues.append(p.name+' 项目工作台前言待核对')
            continue
        row.update(key=p.stem,text=body.strip())
        out.append(row)
    return out

def append(root,kind,text,**data):
    now=datetime.now()
    path=child(root,AREA+'/'+now.strftime('%Y%m%d_%H%M%S_%f')+'_'+kind+'_'+uuid.uuid4().hex[:8]+'.md')
    head=dict(kind=kind,time=now.isoformat(' ',timespec='seconds'),**data)
    import catalog
    if head.get('workspace') and kind in catalog.KINDS:head['schema']=catalog.BUILD
    content='---\nrecord: '+json.dumps(head,ensure_ascii=False)+'\n---\n'+text
    catalog.seal(root,path,head,content)
    put(path,content)
    return path

def project(rows,tid):
    return next((r['project'] for r in reversed(rows) if r['kind']=='归属' and r['tid']==tid),'')
def rules(rows,name):
    retired={r['ref'] for r in rows if r['kind']=='停用'}
    return [r for r in rows if name and r['kind']=='经验' and r['project']==name and r['key'] not in retired]
def context(root,tid):
    rows=entries(root)
    name=project(rows,tid)
    return dict(project=name,required=[r['text'] for r in rules(rows,name)])
def inbox(root,who,doc, *, rows=None, include_workflows=True):
    rows=entries(root) if rows is None else rows
    seen={r['ref'] for r in rows if r['kind']=='已读'}
    result=dict(replies=[],wake=[],required={})
    for t in doc['tasks']:
        if t['owner']==who and t['state'] in ('待接手','进行中'):
            name=project(rows,t['id'])
            if name:result['required'][name]=[r['text'] for r in rules(rows,name)]
    if who==doc['secretary']:
        if include_workflows:
            import organize, merge
            result['organize_requests']=organize.inbox_items(rows,doc)
            result['merge_candidates']=merge.candidates(root,doc,rows=rows)
        for r in rows:
            if r['key'] in seen:continue
            if r['kind']=='回复':result['replies'].append(r)
            if r['kind']=='轻唤' and r['expires']>time.time() and enabled(rows,r['who'],r['minutes']):
                if not any(x['owner']==r['who'] and x['state']=='进行中' for x in doc['tasks']):
                    result['wake'].append(r)
    return result

def enabled(rows,who,minutes):
    return next((r['on'] for r in reversed(rows) if r['kind']=='偏好' and r['who']==who and r['minutes']==minutes),False)

def observe(root,who,meter,now=None):
    # Only queue a suggestion for the secretary. Never calls a model. Respects dual-window thresholds and deduplicates wakes.
    import quota_guard
    now=int(time.time() if now is None else now)
    windows=(meter or {}).get('windows',[])
    if not 0<=now-(meter or {}).get('readAt',0)<120 or len(windows)!=2:return
    if {w['minutes'] for w in windows}!={300,10080} or not all(w.get('reset') and w['reset']>now and w['remaining']>0 for w in windows):return
    rows=entries(root)
    if not any(enabled(rows,who,w['minutes']) for w in windows):return
    with locked(root):
        doc=snapshot(root)
        decision=quota_guard.evaluate_member(root,who,doc=doc,raw_meter=meter,now=now,max_age=quota_guard.DISPATCH_MAX_AGE_SECONDS)
        if not decision['gate']['auto_dispatch_allowed']:return
        rows=entries(root)
        seen={r['ref'] for r in rows if r['kind']=='已读'}
        active_wake=any(r['kind']=='轻唤' and r['who']==who and r['key'] not in seen and r['expires']>now for r in rows)
        due=[]
        for w in windows:
            m=w['minutes']
            setting=next((r for r in reversed(rows) if r['kind']=='偏好' and r['who']==who and r['minutes']==m),None)
            if not setting or not setting['on']:continue
            previous=next((r['reset'] for r in reversed(rows) if r['kind']=='窗口' and r['ref']==setting['key']),setting['reset'])
            if w['reset']>previous and now>=previous:
                due.append('周' if m==10080 else '5 小时')
                append(root,'窗口','已核对新窗口',ref=setting['key'],reset=w['reset'])
        if due and not active_wake and not any(t['owner']==who and t['state']=='进行中' for t in doc['tasks']):
            append(root,'轻唤','、'.join(due)+'窗口已更新且高于全部已启用门槛。若当前仍空闲且额度可用，仅请对方“回 1”。',who=who,minutes=10080 if '周' in due else 300,expires=min(now+3600,min(w['reset'] for w in windows)))

def bulletin_reads(rows):
    """Derive owner's latest read/unread status per bulletin file without mutating original reports or AI read_by."""
    state={}
    for r in rows:
        k=r.get('kind')
        ref=r.get('ref','')
        if k in ('简报已阅','简报未读') and ref and r.get('who')=='主人':
            state[ref]=dict(read=(k=='简报已阅'),time=r.get('time',''))
    return state

def save(root,b,who='主人'):
    with locked(root):
        doc=snapshot(root)
        rows=entries(root)
        req_key=clean(b.get('key',''),32,True)
        if req_key and any(r.get('req_key')==req_key for r in rows):
            return '该次操作已记录'
        kind=b['kind']
        text=clean(b.get('text',''),12000,True)
        tid=b.get('tid','')
        ref=clean(b.get('ref',''),400,True)
        name=clean(b.get('project',''),40,True)
        member=b.get('who','')
        task=next((t for t in doc['tasks'] if tid and t['id']==tid and not t['duplicate']),None)
        names={r['project'] for r in rows if r['kind']=='项目'}
        import ownership
        if kind in ('工程规则','工程归并','并行分工','合并验收','版本决议'):
            return ownership.configure(root,doc,rows,b,who)
        if kind=='项目':
            ensure(not any(x in name for x in '\r\n'),'项目名须为一行')
            ensure(name and name not in names,'请填写未使用的项目名称')
            append(root,kind,name,project=name,req_key=req_key)
        elif kind=='归属':
            ensure(task and (not name or name in names))
            ensure(task['state']!='进行中','在手任务不可更换项目')
            old=ownership.project_of(rows,task)
            if old:
                g=ownership.read(root,doc,rows,old)
                ensure(not g['error'] and not g['plan'] and not any(r['tid']==tid for r in g['holders']),'工程锁定中')
                ensure(name and (not g['base'] or ownership.group(rows,name)==g['workspace']),'已登记的工程不可绕过修改权换组')
            append(root,kind,name or '未归类',tid=tid,project=name,req_key=req_key)
        elif kind=='经验':
            ensure(name in names and who=='主人' and text and len(text)<=1200,'请确认项目，并填写 1200 字内的执行要求')
            append(root,kind,text,project=name,who=who,req_key=req_key)
        elif kind=='停用':
            ensure(who=='主人' and any(r['key']==ref for r in rules(rows,name)))
            append(root,kind,'主人停用此条经验',ref=ref,project=name,req_key=req_key)
        elif kind=='回复':
            ensure(ref and text and who=='主人','请填写回复')
            append(root,kind,text,ref=ref,subject=clean(b['subject'],240),tid=tid,to=doc['secretary'],req_key=req_key)
        elif kind=='简报已阅':
            ensure(ref and who=='主人','请确认简报原件路径')
            ensure('..' not in Path(ref).parts and not Path(ref).is_absolute(),'简报路径无效')
            cur=bulletin_reads(rows).get(ref)
            if cur and cur['read']:
                return '该简报已标记为已阅'
            append(root,kind,text or '主人已阅',ref=ref,tid=tid,who=who,req_key=req_key)
            return '已标为已阅，已移入历史简报'
        elif kind=='简报未读':
            ensure(ref and who=='主人','请确认简报原件路径')
            ensure('..' not in Path(ref).parts and not Path(ref).is_absolute(),'简报路径无效')
            cur=bulletin_reads(rows).get(ref)
            if not cur or not cur['read']:
                return '该简报当前为未读'
            append(root,kind,text or '主人撤回为未读',ref=ref,tid=tid,who=who,req_key=req_key)
            return '已撤回为未读，回到当前简报'
        elif kind=='已读':
            ensure(who==doc['secretary'] and any(r['key']==ref and r['kind'] in ('回复','轻唤') for r in rows))
            append(root,kind,'秘书已收取',ref=ref,who=who,req_key=req_key)
        elif kind=='岗位':
            ensure(member in {m['name'] for m in doc['members']} and len(text)<=14)
            append(root,kind,text,who=member,req_key=req_key)
        elif kind=='最小唤醒偏好':
            from minimum_wake import SOURCES, WINDOWS
            ensure(who=='主人' and host_for(doc, member) in SOURCES and member in {m['name'] for m in doc['members']},
                   '仅主人可设置已登记宿主的最小唤醒')
            ensure(b.get('minutes') in WINDOWS.values() and type(b.get('on')) is bool,
                   '请指定 5 小时或周窗口及开关')
            on=b['on']
            append(root,kind,'允许' if on else '关闭',who=member,minutes=b['minutes'],on=on,req_key=req_key)
        elif kind=='偏好':
            ensure(host_for(doc, member) in QUOTA_SOURCES and b['minutes'] in (300,10080))
            on=b.get('on') is True
            ensure(not on or isinstance(b.get('reset'),int) and b['reset']>time.time(),'请先刷新实读额度')
            append(root,kind,'开启' if on else '关闭',who=member,minutes=b['minutes'],on=on,reset=b.get('reset'),req_key=req_key)
        elif kind=='交付':
            ensure(task and text and who in ('主人',task['owner']),'请核对任务和交付内容')
            append(root,kind,text,who=who,tid=tid,title=clean(b['title'],90),summary=clean(b['summary'],300),req_key=req_key)
        else:raise ValueError('不支持的记录')
        if kind in ('停用','经验'):
            active=rules(entries(root),name)
            for_reading=['# '+name+' · 当前执行经验','', '由工作台根据已确认记录汇编。更新请在项目页操作。','']
            for i,r in enumerate(active,1):
                for_reading.extend([f'## {i} · '+r['time'],r['text'],''])
            safe=re.sub(r'[^\w-]','_',name)[:32]
            project_id=next(r['key'][-8:] for r in rows if r['kind']=='项目' and r['project']==name)
            compiled=child(root,AREA+'/项目经验_'+safe+'_'+project_id+'.md')
            put(compiled,'\n'.join(for_reading),replace=True)
    return '已保存到网盘目录'

def view(root):
    rows=entries(root)
    prev={}
    for r in rows:
        if r['kind']!='交付':continue
        k=(r['tid'],r['title'])
        if k in prev:
            a=prev[k].splitlines();b=r['text'].splitlines()
            r['diff']=list(difflib.unified_diff(a,b,n=2,lineterm=''))[2:]
        prev[k]=r['text']
    return rows

if __name__=='__main__':
    import argparse
    from board import locate
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['deliver','seen'])
    p.add_argument('--root',type=Path,default=locate())
    p.add_argument('--who',required=True)
    for key in ('ref','tid','summary','title','text'):p.add_argument('--'+key,default='')
    a=vars(p.parse_args())
    a['kind']='交付' if a.pop('action')=='deliver' else '已读'
    print(save(a.pop('root'),a,a.pop('who')))

