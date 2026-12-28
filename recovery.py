"""One authorized text turn at a time. No jobs are inferred from third-party files."""
import studio, quota_guard, prerequisites
import time,os,threading,tempfile,json,subprocess,uuid,hashlib
from pathlib import Path
from datetime import datetime
from limits import read_limits,_executable
from actions import version,ensure,change,put,child,ROOM,locked
from ledger import snapshot
from member_hosts import host_for
AGY=Path(os.environ.get('LOCALAPPDATA',''))/'agy/bin/agy.exe'
LOCAL=Path(os.environ.get('LOCALAPPDATA') or str(Path.home()))/'XiaosuTaskBoard'/'grants'
def agy_limits():
    p=subprocess.run([str(AGY),'usage','--json'],capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL)
    d=json.loads(p.stdout)
    if p.returncode or d['status']!='SUCCESS':return {}
    rows=next(x['buckets'] for x in d['command']['data']['groups'] if x['name']=='Gemini Models')
    def item(w):
        return dict(remaining=round(max(0,min(100,w['remaining_fraction']*100)),1),minutes={'weekly':10080,'5h':300}[w['window']],reset=int(datetime.fromisoformat(w['reset_time']).timestamp()) if w.get('reset_time') else None)
    return dict(windows=sorted([item(w) for w in rows],key=lambda x:x['minutes']),readAt=int(time.time()))
def quota(who,doc=None):
    host=host_for(doc,who) if doc else (who if who in ('Antigravity','Codex') else '')
    try:return {'Antigravity':agy_limits,'Codex':read_limits}[host]()
    except Exception:return {}
def valid(d,now,root=None,who='',doc=None):
    if root is not None and who:
        return quota_guard.evaluate_member(root,who,doc=doc,raw_meter=d,now=now,max_age=quota_guard.DISPATCH_MAX_AGE_SECONDS)['gate']['auto_dispatch_allowed']
    rows=(d or {}).get('windows',[])
    return (0<=now-(d or {}).get('readAt',0)<120 and len(rows)==2 and {r['minutes'] for r in rows}=={300,10080}
        and all(0<r['remaining']<=100 and (not r.get('reset') or r['reset']>now) for r in rows))
def eligible(s,g):
    t=next((x for x in s['tasks'] if x['file']==g['file']),None)
    return t if t and not t['duplicate'] and t['owner']==g['who'] and t['state']=='待接手' and t['mode']=='持续推进' and version(t)==g['version'] and not any(x['owner']==g['who'] and x['state']=='进行中' for x in s['tasks']) and not prerequisites.status(s,t)['blocked'] else None
def invoke(who,task,doc=None):
    host=host_for(doc,who) if doc else (who if who in ('Antigravity','Codex') else '')
    ensure(host in ('Antigravity','Codex'),'当前宿主不支持自动文字续跑')
    msg='仅完成下一步文字分析。禁止使用工具、访问文件、发送消息或执行任何命令。只根据以下委托给出独立中文成果和未决项，不声称已实际操作。\n'+task
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)/'answer.txt'
        argv=[str(AGY),'--no-server','--mode','plan','--disable-slash-commands','--print-timeout','160s','--output-format','json','-p',msg] if host=='Antigravity' else [_executable(),'exec','--ephemeral','--sandbox','read-only','--skip-git-repo-check','-o',str(out),'-']
        p=subprocess.run(argv,input=(msg if host=='Codex' else '').encode(),capture_output=True,timeout=180,cwd=tmp,creationflags=subprocess.CREATE_NO_WINDOW)
        ensure(p.returncode==0)
        if host=='Antigravity':
            d=json.loads(p.stdout);ensure(d['status']=='SUCCESS');return d['response']
        return out.read_text('utf8')
class Queue:
    def __init__(self,root,local=LOCAL):
        self.root=root
        self.path=local/hashlib.sha256(str(root.resolve()).lower().encode()).hexdigest()[:20]
        self.path.mkdir(parents=True,exist_ok=True)
    def entries(self):
        return sorted([(p,json.loads(p.read_text('utf8'))) for p in self.path.glob('*.json')],key=lambda x:(x[1].get('created',0),x[0].name))
    def set(self,b):
        with locked(self.root):
            for p,g in self.entries():
                if b['file']==g['file']:
                    if b['op']=='disarm':p.rename(p.with_suffix('.off'));return {}
                    raise ValueError('该任务已登记')
            ensure(b['op']=='arm')
            g=dict(file=b['file'],who=b['who'],version=b['version'],created=int(time.time()))
            doc=snapshot(self.root)
            ensure(host_for(doc,g['who']) in ('Codex','Antigravity') and eligible(doc,g),'仅支持已绑定 Codex/Antigravity 且持续推进、待接手、负责人未忙的任务')
            put(self.path/(uuid.uuid4().hex+'.json'),json.dumps(g))
        return {}
    def step(self,probe=quota,run=invoke,now=time.time):
        s=snapshot(self.root)
        by_file={x['file']:x for x in s['tasks'] if not x['duplicate']}
        ordered=sorted(self.entries(),key=lambda x:(by_file[x[1]['file']]['priority'],by_file[x[1]['file']]['created'],by_file[x[1]['file']]['id']) if x[1]['file'] in by_file else ('Z','',x[0].name))
        for p,g in ordered:
            s=snapshot(self.root)
            t=next((x for x in s['tasks'] if x['file']==g['file']),None)
            if not t or version(t)!=g['version'] or now()-g['created']>86400:
                if not s['issues']:p.rename(p.with_suffix('.stale'))
                continue
            # Check task boundary first (never interrupt running tasks), then read real dual-window quota & check thresholds.
            if not eligible(s,g):continue
            decision=quota_guard.evaluate_member(self.root,g['who'],doc=s,raw_meter=(quota(g['who'],s) if probe is quota else probe(g['who'])),now=now(),max_age=quota_guard.DISPATCH_MAX_AGE_SECONDS)
            if not decision['gate']['auto_dispatch_allowed']:continue
            with locked(self.root):
                s2=snapshot(self.root)
                t=eligible(s2,g)
                if not p.exists() or not t:continue
                d2=quota_guard.evaluate_member(self.root,g['who'],doc=s2,raw_meter=(quota(g['who'],s2) if probe is quota else probe(g['who'])),now=now(),max_age=quota_guard.DISPATCH_MAX_AGE_SECONDS)
                if not d2['gate']['auto_dispatch_allowed']:continue
                p.rename(p.with_suffix('.claimed'))
            def update(t,state,text):
                change(self.root,dict(op='update',key=uuid.uuid4().hex,file=t['file'],version=version(t),text=text,state=state,owner=g['who'],mode=t['mode'],claim_receipt=(state=='进行中')),g['who'])
            update(t,'进行中','双窗口额度高于启用门槛，已接手本轮文字分析。')
            current=next(x for x in snapshot(self.root)['tasks'] if x['file']==t['file'])
            if current['state']!='进行中' or current['owner']!=g['who'] or current['goal']!=t['goal']:return
            try:
                context='\n'.join([t['goal']]+[n['text'][:1000] for n in reversed([i for i in t['notes'] if i['kind'] in ('交接','简报','指令')][:3])])
                required=studio.context(self.root,t['id'])['required']
                prefix=('本项目已确认的执行经验：\n'+'\n'.join(required)+'\n') if required else ''
                ensure(len(prefix)+len(t['goal'])<=6000,'需人工阅读项目经验')
                ans=(invoke(g['who'],(prefix+context)[:6000],current) if run is invoke else run(g['who'],(prefix+context)[:6000])).strip()
                ensure(ans)
                put(self.path/p.with_suffix('.md').name,ans)
                update(current,'待拍板',ans[:3900])
            except Exception:
                update(current,'待拍板','续跑未能确认完成，已停止，不会自动重试。')
            return
    def loop(self):
        while True:
            try:self.step()
            except Exception as e:
                (self.path/'error.log').write_text(str(datetime.now())+' '+type(e).__name__,encoding='utf8')
            time.sleep(300)
def evidence(root):
    area=child(root,'08_晨笺值班')
    if not area.is_dir():return []
    import re
    rows=[]
    for f in area.iterdir():
        m=re.fullmatch(r'(开始|完成|失败|待汇报|已汇报)_([A-Z0-9]{6,12})_([\w·-]{1,16})\.md',f.name)
        if m and f.is_file() and not f.is_symlink():
            rows.append(dict(state=m[1],id=m[2],who=m[3],at=int(f.stat().st_mtime)))
    return sorted(rows,key=lambda x:(x['at'],x['state']!='开始'),reverse=True)[:32]

