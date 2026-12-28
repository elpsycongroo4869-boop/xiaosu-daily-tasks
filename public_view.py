"""主人视图只保留结论、执行流水和可追溯的时间。"""
import re

from datetime import datetime
from actions import child,ROOM,DATA,ensure,locked,version,put,clean
from ledger import snapshot,_read,_fields,_state
import room, studio, skills, quota_guard, organize, merge, model_gear


DUTY='08_晨笺值班'
def receipts(root):
    folder=child(root,DUTY)
    if not folder.is_dir():return []
    rows=[]
    for path in folder.glob('回执_*.md'):
        match=re.fullmatch(r'回执_([0-9A-Z]{6,12})\.md',path.name)
        if not match or path.is_symlink():continue
        try:
            with path.open(encoding='utf-8-sig') as f:raw=f.read(12000)
            def key(k):
                m=re.search(r'^'+k+r'[：:][ \t]*([^\r\n]+)',raw,re.M)
                return m[1].strip() if m else ''
            when=key('完成')[:19].replace('T',' ') or datetime.fromtimestamp(path.stat().st_mtime).isoformat(' ')
            start=key('接单')[:19].replace('T',' ')
            result=key('状态') or '未注明'
            lines=[s.strip() for s in raw.splitlines() if s.strip()]
            msg=next((s for s in lines if not s.startswith('#') and not re.match('^(状态|来源|接单|完成|任务|执行端)[：:]',s)),'')
            rows.append(dict(id=match[1],time=when,start=start,summary=(result+' · '+msg)[:180],text=raw,status=result,file=path.name,who=key('成员') or key('执行端') or '未注明'))
        except (ValueError,OSError):continue
    return sorted(rows,key=lambda x:x['time'],reverse=True)

def claim_info(root,t):
    """T019: Verify whether target owner has a real claim/work receipt on disk (compatible with legacy relay claims)."""
    owner=t.get('owner') or ''
    if not owner or t.get('duplicate'):
        return dict(verified=False,who=owner,time='',file='',summary='',kind='')
    last_dispatch=''
    for n in t.get('notes',[]):
        if n.get('kind') in ('指令','简报') and n.get('file'):
            head=_read(child(root,n['file']),[]).partition('\n---\n')[0]
            f=_fields(head)
            if f.get('state')=='待接手' and f.get('owner')==owner:
                last_dispatch=n.get('time','')
                break
    for n in t.get('notes',[]):
        if n.get('who')!=owner or not n.get('file'):
            continue
        if last_dispatch and n.get('time','')<last_dispatch:
            continue
        fname=n['file']
        head=_read(child(root,fname),[]).partition('\n---\n')[0]
        f=_fields(head)
        is_claim=('_已接手_' in fname or f.get('claim_verified')=='true' or (n.get('kind')=='简报' and f.get('state')=='进行中'))
        if is_claim:
            return dict(verified=True,who=owner,time=n.get('time',''),file=fname,summary=n.get('summary',''),kind='relay_claim')
    for r in t.get('reports',[]):
        if r.get('who')!=owner:
            continue
        if last_dispatch and r.get('time','')<last_dispatch:
            continue
        if _state(r.get('status',''))=='进行中':
            return dict(verified=True,who=owner,time=r.get('time',''),file=r.get('file',''),summary=r.get('text','') or r.get('status',''),kind='report')
    return dict(verified=False,who=owner,time='',file='',summary='',kind='')

def _bulletins(root,doc,reads,decisions=None):
    by_id={t['id']:t for t in doc['tasks'] if not t['duplicate']}
    news=[]
    for n in doc['notes']:
        if n['kind']=='白板简讯':
            st=reads.get(n['file']) or {}
            news.append(dict(id='简讯',kind='白板简讯',file=n['file'],who=n['who'],time=n['time'],
                             summary=n['summary'][:180],text=n.get('text') or n['summary'],
                             task_title='',task_state='',owner_read=bool(st.get('read')),owner_read_at=st.get('time','')))
    for item in room.review_rows(root,doc,reads=reads,decisions=decisions):
        t=by_id.get(item['id'])
        src_note=next((n for n in (t['notes'] if t else []) if n['file']==item['file']),None)
        news.append(dict(item,kind='待拍板简报',summary='待拍板 · '+item['summary'],
                         text=(src_note.get('text') if src_note else '') or item['summary'],
                         task_title=t['title'] if t else '',task_state=t['state'] if t else ''))
    return sorted(news,key=lambda x:x['time'],reverse=True)

def digest(root,doc):
    """T020: Lightweight digest for 60-second checks without full-screen redraws or model calls."""
    rows=studio.entries(root)
    reads=studio.bulletin_reads(rows)
    bullets=_bulletins(root,doc,reads)
    recs=receipts(root)
    return dict(
        tasks=[dict(id=t['id'],file=t['file'],state=t['state'],owner=t['owner'],updated=room.action_time(t),title=t['title'],duplicate=t['duplicate']) for t in doc['tasks']],
        bulletins=[dict(file=b['file'],id=b['id'],who=b['who'],time=b['time'],owner_read=b['owner_read']) for b in bullets],
        receipts=[dict(id=r['id'],file=r['file'],who=r['who'],time=r['time'],status=r['status']) for r in recs],
    )

def project(root,doc,meters=None):
    view=room.overview(root,doc)
    records=studio.view(root)
    import ownership
    rights={r['project']:ownership.read(root,doc,records,r['project']) for r in records if r['kind']=='项目'}
    import catalog
    for g in rights.values():ownership.preflight(root,g)
    # Never send the archived version ledger in the default board payload.
    records=[r for r in records if r['kind'] not in catalog.KINDS and r['kind']!='索引校验']
    reads=studio.bulletin_reads(records)
    news=_bulletins(root,doc,reads,view['decisions'])
    def clip(t):
        notes=[n for n in t['notes'] if n['kind'] in ('交接','指令','简报')]
        g=rights.get(ownership.project_of(records,t))
        wait=ownership.reason(g,t['id'],t['owner']) if g and t['state']=='待接手' else ''
        return dict(t,write_wait=wait,notes=notes,updated=room.action_time(t),claim_info=claim_info(root,t))
    skill_view=skills.view(root,doc)
    qg_view=quota_guard.view(root,doc,meters=meters)
    org_view=organize.view(root,doc,rows=records,bulletins=news)
    merge_view=merge.view(root,doc,rows=records)
    gear_view=model_gear.view(root,doc,rows=records,qg_view=qg_view)
    return dict(doc,checked_at=datetime.now().isoformat(' ',timespec='seconds'),
        rights=rights,records=records,skills=skill_view,quota_guard=qg_view,organize=org_view,merges=merge_view,gear=gear_view,tasks=[clip(t) for t in doc['tasks']],notes=[],
        bulletins=news,
        decisions=view['decisions'],handoffs=view['handoffs'],receipts=receipts(root),
        issues=doc['issues']+view['issues']+skill_view['issues']+qg_view['issues'])

def confirm(root,b):
    with locked(root):
        t=next((x for x in snapshot(root)['tasks'] if x['file']==b.get('file')),None)
        ensure(t and not t['duplicate'] and version(t)==b.get('version'),'任务已变化，请重新打开核对')
        text=' '.join(clean(b.get('text'),180).split())
        room.decide(root,t['id'],'主人',text,confirmed=True)
    return dict(message='已记录拍板结论，任务进度保持原样')

