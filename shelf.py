"""会议室的历史查询与秘书归档。归档目录是事实，月份卡是可回查的指针。"""
from datetime import datetime,timedelta
from pathlib import Path
import re,json
from actions import child,ensure,clean,put,locked,ARCH
from ledger import _fields,_scalar,_recipients,_time,_files
import room

HISTORY=ARCH+'/讨论'
CAT=ARCH+'/议题索引'

def heads(root,area,issues,pattern=''):
    # Local scan: stop at the end of frontmatter. Full text is loaded by read.
    for p in _files(child(root,area),issues):
        if pattern not in p.name:continue
        try:
            ensure(not p.is_symlink())
            with p.open(encoding='utf-8-sig') as f:
                ensure(f.readline().strip()=='---')
                lines=[]
                for line in f:
                    if line.strip()=='---':break
                    lines.append(line)
                else:raise ValueError()
            meta={k:_scalar(v) for k,v in _fields(''.join(lines)).items()}
            meta['to']=_recipients(meta.get('to','[]')).split('、')
            ensure(_time(meta['updated_at']) and meta['summary'] and meta['from'] and meta['kind'])
            yield dict(meta,file=p.relative_to(root).as_posix())
        except (OSError,ValueError,KeyError):
            issues.append(p.name+' 前言待读取或核对')

def old(when):
    date=_time(when)
    return bool(date and datetime.fromisoformat(date)<datetime.now()-timedelta(days=14))

def blockers(root,items,answered,issues):
    pending=[f for f in items if f['kind']=='提问' and f['key'] not in answered]
    unread=set()
    for f in items:
        if f['kind']!='答复':continue
        for to in f['to']:
            if not re.fullmatch(r'[\w·-]+',to):unread.add('待核对');continue
            folder=child(root,room.ROOM+'/00_会务台/已读/'+to)
            if to not in _recipients(f.get('read_by','[]')).split('、') and not any(folder.glob('*_'+f['key']+'.md')):
                unread.add(to)
    reasons=[]
    if pending:reasons.append(f'{len(pending)} 个问题未答')
    if unread:reasons.append('答复待读 · '+'、'.join(sorted(unread)))
    if issues:reasons.append('有读取异常，先核对')
    return '，'.join(reasons)

def index_files(root,month='',tid=''):
    folder=child(root,CAT)
    if not folder.is_dir():return []
    return sorted(folder.glob((month or '*')+'/'+(tid or '*')+'/D*.md'),reverse=True)

def history(root,who,sec,ref,tid,month,all_rows):
    ensure(not month or re.fullmatch(r'\d{4}-(0[1-9]|1[012])',month),'月份格式 YYYY-MM')
    ensure(not tid or re.fullmatch('T[0-9]+',tid),'任务号格式 T001')
    ensure(not ref or re.fullmatch('D[0-9]+',ref),'议题号格式 D012')
    found=[]
    issues=[]
    base=child(root,HISTORY)
    seen=set()
    def add(k,path):
        if k in seen or not re.fullmatch('D[0-9]+',k):return
        area=HISTORY+'/'+k
        folder=child(root,area)
        if not folder.is_dir():return
        if path and path.is_symlink():return
        if path:
            try:
                meta=json.loads(path.read_text('utf-8-sig').splitlines()[1].split('record: ',1)[1])
                if meta['topic']!=k:return
                if who!=sec and who not in meta['members']:return
                info=meta['time'][:10]+' '+k+' '+meta['task']+' · '+meta['summary']
            except (OSError,ValueError,KeyError,IndexError):
                issues.append(k+' 索引需核对')
                return
        else:
            cards=list(heads(root,area,issues,'_议题_'))
            if not cards:return
            c=cards[0]
            if who!=sec and who not in c['to']+[c['from']]:return
            if tid and tid!=c.get('related_task'):return
            info=k+' · 旧归档 · '+c['summary']
        seen.add(k)
        found.append(info+'\n  '+area)
        if ref:
            for f in heads(root,area,issues):
                found.append('  '+f['from']+' · '+f['summary']+' → '+f['file'])
            for f in heads(root,room.LIB,issues,'_'+ref+'_'):
                found.append('  资料 · '+f['summary']+' → '+f['file'])
    for p in index_files(root,month,tid):
        k=p.stem.split('_')[0]
        if not ref or ref==k:add(k,p)
    if not month and base.is_dir():
        for k in ([ref] if ref else sorted(p.name for p in base.iterdir())):
            add(k,None)
    if not all_rows and not ref and len(found)>10:
        found=found[:10]+['更多记录加 --all 展开']
    return '\n'.join((found or ['未找到相关归档。'])+issues)

def manage(root,who,sec,cmd,ref,text,space,answered,issues,all_rows, *, tasks=None):
    ensure(who==sec,'由当前秘书整理议题')
    if cmd=='plan':
        lines=[]
        for k,(c,items) in space.items():
            reason=blockers(root,items,answered,issues)
            when=max(f['updated_at'] for f in items)
            verdict='保留 · '+reason if reason else '可复核归档' if old(when) else '近期讨论'
            lines.append(f"{verdict}  {k}  {c.get('related_task','')}  {when[:10]}  {c['summary']}")
        return '\n'.join(['只读整理清单 · '+str(len(lines))+' 项']+(sorted(lines) if all_rows else sorted(lines)[:12])+issues)
    ensure(re.fullmatch('D[0-9]+',ref),'请指定 D 编号')
    active=child(root,room.TOPICS+'/'+ref)
    dest=child(root,HISTORY+'/'+ref)
    with locked(root):
        if cmd=='restore':
            ensure(dest.is_dir() and not active.exists(),'归档不存在，或活动目录已存在')
            active.parent.mkdir(exist_ok=True,parents=True)
            dest.rename(active)
            return ref+' 已恢复讨论，原任务状态保持不变'
        ensure(ref in space and active.is_dir() and not dest.exists(),'请核对活动议题和归档目录')
        card,items=space[ref]
        for item in items:
            if item.get('required_source'):
                required=child(root,item['required_source'])
                ensure(required.is_file(),'在用证据原件待同步，请先核对')
        ensure(not blockers(root,items,answered,issues),'还有未答、未读答复或读取异常，请先查 plan')
        ensure({p.name for p in active.iterdir() if p.suffix.lower() in ('.md','.txt')}==
               {Path(f['file']).name for f in items if Path(f['file']).parent.name==ref},'议题有新增或未识别记录，请重新查看')
        text=clean(text,600)
        tid=card.get('related_task','')
        followup=''
        if tid and tasks is not None:
            from ledger import snapshot
            t=next((row for row in snapshot(root,current_only=True)['tasks'] if row['id']==tid and not row['duplicate']),None)
            ensure(t,'关联任务不存在或重号，先核对续办入口')
            if t['state']!='已完成':
                ensure(t['owner'] and child(root,t['file']).is_file(),'关联任务的责任人或原卡待核对')
                followup='\n\n续办 · '+tid+' · '+t['owner']+' · '+t['file']
        tag=tid if re.fullmatch('T[0-9]+',tid) else '独立议题'
        now=datetime.now()
        area=CAT+'/'+now.strftime('%Y-%m')+'/'+tag
        target=child(root,area+'/'+ref+'_'+now.strftime('%Y%m%d%H%M%S%f')+'.md')
        meta=dict(time=now.isoformat(' '),topic=ref,task=tag,members=card['to']+[card['from']],summary=' '.join(text.split())[:180])
        summary='---\nrecord: '+json.dumps(meta,ensure_ascii=False)+'\n---\n# '+ref+' · '+card['summary']+'\n\n'+text+followup+'\n\n归档时记录，重开后以活动议题为准。原文 '+HISTORY+'/'+ref
        target.parent.mkdir(parents=True,exist_ok=True)
        dest.parent.mkdir(parents=True,exist_ok=True)
        active.rename(dest)
        try:put(target,summary)
        except (OSError,ValueError):
            if not active.exists():dest.rename(active)
            raise
        return ref+' 已归档 · '+target.relative_to(root).as_posix()

