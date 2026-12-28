"""本机写入。所有任务和回执均由共享目录重新读取。"""
import os, re, uuid, json, tempfile, contextlib, hashlib
from datetime import datetime
from pathlib import Path
from ledger import snapshot

DATA, ROOM, ARCH = '00_白板数据','00_AI会议室','99_已归档'
QUOTA, SEC = '00_额度与状态.md','00_秘书.md'
STATES = ('想法','待接手','进行中','待拍板','已暂停','已完成')
MODES = ('逐步确认','持续推进')
LEVELS = ('满血','半血','告急','冷却中')
def ensure(ok, message='请检查输入内容'):
    if not ok:
        raise ValueError(message)

def child(root, relative):
    p = root / relative
    ensure(not p.is_symlink() and p.resolve().is_relative_to(root.resolve()) and '..' not in p.parts,'路径超出共享库')
    return p

def put(p, text, replace=False):
    p.parent.mkdir(exist_ok=True)
    tmp = p.with_name('.'+uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('x',encoding='utf-8',newline='\n') as f:
            f.write(text.rstrip()+'\n')
            f.flush()
            os.fsync(f.fileno())
        if replace:
            os.replace(tmp,p)
        else:
            ensure(not p.exists(),'文件重名，请刷新后重试')
            tmp.rename(p)  # Windows refuses an existing target
    finally:
        tmp.unlink(missing_ok=True)

@contextlib.contextmanager
def locked(root):
    import msvcrt
    k = hashlib.sha256(str(root.resolve()).lower().encode()).hexdigest()[:24]
    with (Path(tempfile.gettempdir())/('um-'+k+'.lck')).open('a+b') as f:
        f.seek(0)
        msvcrt.locking(f.fileno(),msvcrt.LK_LOCK,1)
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def clean(s,n,optional=False):
    ensure(isinstance(s,str) and len(s)<=n and (optional or s.strip()) and '\0' not in s)
    return s.strip()

def change(root, body, actor='主人', meters=None, meter_probe=None, now=None):
    key=clean(body.get('key'),32)
    ensure(re.fullmatch('[a-f0-9]{32}',key))
    op=body.get('op')
    with locked(root):
        ensure(child(root,DATA).is_dir(),'网盘未连接，操作未提交')
        data,room,arch=[child(root,d) for d in (DATA,ROOM,ARCH)]
        for folder in (data,room,arch):
            if folder.exists() and next(folder.glob('*_'+key+'.md'),None):
                return '该次操作已记录'
        import studio, ownership, prerequisites
        s=snapshot(root)
        sec=s['secretary']
        names=[m['name'] for m in s['members']]
        now_dt=datetime.now()
        now_str=now_dt.strftime('%Y-%m-%d %H:%M:%S.%f')
        stamp=re.sub(r'\D','',now_str)
        if actor!='主人':
            ensure(actor in names,'请重新核对成员')
            if op in ('new','cancel'):
                ensure(actor==sec,'秘书已更换')
        def check_quota(target_owner):
            if not target_owner or (meters is None and meter_probe is None and body.get('enforce_quota') is not True):
                return None
            import quota_guard
            raw = meters.get(target_owner) if isinstance(meters, dict) and target_owner in meters else None
            return quota_guard.check_manual_dispatch(
                root, target_owner, s,
                raw_meter=raw,
                probe=meter_probe if raw is None else None,
                now=now,
                override=body.get('quota_override') is True,
                override_reason=clean(body.get('override_reason', ''), 300, True),
                actor=actor,
            )
        if op=='new':
            text=clean(body.get('text'),6000)
            pri=body.get('priority','P2')
            mode=body.get('mode',MODES[0])
            ensure(pri in ['P'+str(i) for i in range(5)] and mode in MODES)
            owner=body.get('owner','')
            ensure(not owner or owner in names)
            qres=check_quota(owner) if owner else None
            ids=[int(m[1]) for d in (data,room,arch) if d.exists() for f in d.iterdir()
                 if (m:=re.search(r'(?<![A-Za-z0-9])T(\d{1,8})(?!\d)',f.name))]
            tid='T%03d'%(1+max(ids,default=0))
            deps=prerequisites.validate(s,tid,body.get('prerequisites',''))
            deps_line='前置任务：'+','.join(deps)+'\n' if deps else ''
            dep_status=prerequisites.status(s,dict(id=tid,prerequisites=deps))
            title=text.splitlines()[0][:65].strip()
            state='待接手' if owner else '想法'
            name=re.sub(r'[^\w一-龥-]','',title)[:15] or '随记'
            project=clean(body.get('project',''),40,True)
            queue_reason=''
            project_line=''
            if project:
                ensure(not any(x in project for x in '\r\n'),'项目名须为一行')
                rows=studio.entries(root)
                project_line='所属工程：'+project+'\n'
                gate=ownership.read(root,s,rows,project)
                ownership.preflight(root,gate)
                queue_reason=ownership.reason(gate,tid,owner)
                ensure(any(r['kind']=='项目' and r['project']==project for r in studio.entries(root)),'项目不存在')
            extra_note = f'\n【主人授权越过额度门槛派单：{qres["override_reason"]}】' if qres and qres.get('overridden') else ''
            put(child(data,f'{pri}_{tid}_任务_{name}_{key}.md'),
                f'编号：{tid}\n优先级：{pri}\n标题：{title}\n状态：{state}\n参与成员：{owner}\n负责人：{owner or "无"}\n推进方式：{mode}\n创建时间：{now_str}\n派单人：{actor}\n{project_line}{deps_line}任务目标：\n{text}{extra_note}')
            if qres and qres.get('overridden'):
                import quota_guard
                ov_key=hashlib.sha256(f'{key}:quota_override'.encode()).hexdigest()[:32]
                quota_guard.record_override(root, owner, tid, qres['override_reason'], qres['decision'], ov_key, actor=actor)
            if project:
                try:studio.append(root,'归属',project,tid=tid,project=project)
                except OSError:return f'{tid} 已创建，请在详情重新选择项目'
            if owner and dep_status['blocked']:return f'{tid} 已入队 · '+dep_status['reason']
            if owner and queue_reason:return f'{tid} 已入队，未授权开工 · {queue_reason}'
            if qres and qres.get('overridden'):
                return f'{tid} 已按主人授权交给{owner}（越过额度门槛并留痕）'
            return f'{tid} 已交给{owner}，待接手' if owner else f'{tid} 已记下'
        if op in ('quota','secretary'):
            who=clean(body.get('who'),16)
            ensure(re.fullmatch(r'[\w·-]+',who) and who not in ['无','主人','全员'],'请使用简短的成员名')
            if op=='secretary':
                ensure(who in names)
                put(child(root,SEC),'秘书：'+who,True)
                return f'后续委托由{who}协调'
            level=body.get('quota')
            ensure(level in LEVELS)
            p=child(root,QUOTA)
            old=p.read_text('utf-8-sig') if p.exists() else '| 成员 | 状态 | 最近活跃 | 备注 |\n| --- | --- | --- | --- |\n'
            rows=old.splitlines()
            ensure(any('成员' in l and '状态' in l and '|' in l for l in rows),'额度表结构有变化，已保留原件')
            for i,l in enumerate(rows):
                cols=l.strip().strip('|').split('|')
                if len(cols)>=4 and cols[0].strip()==who:
                    cols[1]=' '+level+' '
                    rows[i]='|'+'|'.join(cols)+'|'
                    break
            else:
                ensure(who not in names or not p.exists(),'未找到对应的额度行')
                rows.append(f'| {who} | {level} | — | — |')
            updated=re.sub(r'(?m)^updated_at:.*$',f'updated_at: {now_str[:16]}','\n'.join(rows))
            ensure(not p.exists() or p.read_text('utf-8-sig')==old,'额度表刚更新，请刷新')
            put(p,updated,True)
            return '已记录成员额度'
        t=next((x for x in s['tasks'] if x['file']==body.get('file')),None)
        ensure(t and not t['duplicate'],'任务已移走或编号重复，请刷新核对')
        ensure(body.get('version')==version(t),'任务刚有进展，请关闭详情重新核对')
        tid=t['id']
        msg=clean(body.get('text',''),4000,True)
        rows=studio.entries(root)
        guard=None
        def event(summary,to,kind=None,extra='',file_tag=None):
            kind=kind or ('指令' if actor=='主人' else '简报')
            tag=file_tag or kind
            brief=json.dumps(' '.join(summary.split())[:155],ensure_ascii=False)
            if guard:tag+='_写权'
            dst=child(room,f'{stamp}_{tid}_{tag}_{key}.md')
            payload=(f'---\nfrom: {actor}\nto: [{to}]\nrelated_task: {tid}\nupdated_at: {now_str}\nkind: {kind}\nsummary: {brief}\n{extra}read_by: []\n---\n\n{summary}')
            if guard:
                # Journal first. A crash before publication leaves a visible hold.
                sig=ownership.digest((payload.rstrip()+'\n').encode('utf8'))
                studio.append(root,text=summary,receipt=dst.relative_to(root).as_posix(),signature=sig,**guard)
            put(dst,payload)
        if op=='prerequisites':
            ensure(actor in ('主人',sec),'请由主人或当前秘书安排前置任务')
            ensure(t['state'] in prerequisites.EDITABLE,'当前任务状态不允许修改前置任务')
            ensure('prerequisites' in body,'请明确提供前置任务设置')
            deps=prerequisites.validate(s,tid,body.get('prerequisites',''))
            if deps==t.get('prerequisites',[]) and not t.get('prerequisite_error'):
                return '前置任务已是当前设置'
            event('前置任务已更新 · '+('、'.join(deps) if deps else '无'),t['owner'] or sec,
                  extra='action: prerequisites\nprerequisites: '+json.dumps(','.join(deps))+'\n')
            return '已更新前置任务'
        if op=='cancel' or op=='archive':
            ensure(op=='cancel' or t['state']=='已完成')
            ownership.prepare(root,s,rows,t,actor,body,False,op,now_str)
            src=child(root,t['file'])
            ensure(src.parent==data and src.suffix.lower() in ['.txt','.md'])
            arch.mkdir(exist_ok=True)
            dst=child(arch,src.name)
            if dst.exists():
                dst=child(arch,src.stem+'_'+stamp+src.suffix)
            src.rename(dst)
            try:
                word='废弃' if op=='cancel' else '归档'
                event(f'{tid} 已{word}，停止后续工作。{msg}',', '.join(names),extra='action: '+('cancel_task' if op=='cancel' else 'archive')+'\n')
            except Exception:
                dst.rename(src)
                raise
            return '已移入归档，停止通知已写入会议室'
        ensure(op=='update')
        state=body.get('state')
        owner=body.get('owner','')
        mode=body.get('mode',t['mode'])
        ensure(state in STATES and mode in MODES and (not owner or owner in names or (owner==t['owner'] and state=='已完成')))
        ensure(state not in ('待接手','进行中') or owner,'请指定负责人')
        # 只允许原负责人续做。换人必须重新派单，新一棒由 relay 本人接手。
        continuing = t['state']=='进行中' and t['owner']==owner
        is_claim = state=='进行中' and not continuing
        if is_claim:
            ensure(t['state']=='待接手' and t['owner']==owner==actor and body.get('claim_receipt') is True,
                   '仅目标成员实际接单后才进入「进行中」，换人请先派为「待接手」')
            ensure(not any(x['id']!=tid and not x['duplicate'] and x['owner']==actor and x['state']=='进行中'
                           for x in s['tasks']),'本轮已有进行中任务，须先安全交付')
            dep_status=prerequisites.status(s,t)
            ensure(not dep_status['blocked'],dep_status['reason'])
        guard=ownership.prepare(root,s,rows,t,actor,body,is_claim,state,now_str)
        queue_reason=''
        if state=='待接手':
            g=ownership.cached_task(root,s,rows,t,{})
            if g:queue_reason=ownership.reason(g,tid,owner)
        assigning_new = state=='待接手' or is_claim
        qres = check_quota(owner) if assigning_new else None
        if qres and qres.get('overridden'):
            import quota_guard
            ov_key=hashlib.sha256(f'{key}:quota_override'.encode()).hexdigest()[:32]
            quota_guard.record_override(root, owner, tid, qres['override_reason'], qres['decision'], ov_key, actor=actor)
            msg = ((msg + '\n') if msg else '') + f'【主人授权越过额度门槛派单：{qres["override_reason"]}】'
        if is_claim:
            safe_actor = re.sub(r'[^\w一-龥·-]', '', actor)[:16] or '成员'
            claim_msg = msg if (msg and '已接手' in msg and tid in msg) else (f'{tid} · {actor} 已接手 · {msg}' if msg else f'{tid} · {actor} 已接手开始制作（{now_str[:16]}）')
            event(claim_msg, owner or sec, extra=f'state: {state}\nowner: {owner or "无"}\nmode: {mode}\nclaim_verified: true\nclaim_base_version: {body["version"]}\nclaim_task_file: {t["file"]}\n', file_tag=f'已接手_{safe_actor}')
            return f'{tid} 已由{actor}接手并写入验真回执'
        event(msg or f'{state} · {owner or "未指定"} · {mode}',owner or sec,extra=f'state: {state}\nowner: {owner or "无"}\nmode: {mode}\n')
        if state=='待接手':
            dep_status=prerequisites.status(s,t)
            if dep_status['blocked']:return '已入队 · '+dep_status['reason']
        if queue_reason and not guard:return '待接棒 · '+queue_reason
        return '安排已按主人授权写入会议室（已记录越过门槛审计）' if qres and qres.get('overridden') else '安排已写入会议室'

def version(t):
    return hashlib.sha256(json.dumps({k:v for k,v in t.items() if k!='version'},sort_keys=True).encode()).hexdigest()[:20]

