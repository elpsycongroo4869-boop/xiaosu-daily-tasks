"""A one-shot turn, invoked by a local AI host. No background polling, model calls or network."""
import studio, quota_guard, ownership
import argparse,json,sys,uuid,re
from pathlib import Path
from board import Store,locate
from actions import change,ensure,ROOM,child
from member_hosts import host_for

def dispatch(root, action, who, tid='', rev='', text='', to='', key='', continuous=False,
             probe=None, now=None, strict_quota=False, project='', accept='', release='', artifact=''):
    s=Store(root).read()
    members={m['name']:m['quota'] for m in s['members']}
    ensure(who in members and re.fullmatch(r'[\w·-]+',who),'成员未登记')
    sec=who==s['secretary']
    reader=probe if probe is not None else lambda name: quota_guard.read_platform_raw(host_for(s, name))
    if action in ('inbox','ready'):
        decision=quota_guard.evaluate_member(root,who,doc=s,probe=reader,now=now,max_age=quota_guard.DISPATCH_MAX_AGE_SECONDS)
        gate=decision['gate']
        ordered=sorted(
            (t for t in s['tasks'] if not t['duplicate'] and t['state'] in ('待接手','进行中','待拍板') and (t['owner']==who or sec)),
            key=lambda x:(x['priority'],x['created'],x['id']),
        )
        result=[]; rights_cache={}
        rows=studio.entries(root)
        for t in ordered:
            ready=t['state']=='待接手' and t['owner']==who and members[who]!='冷却中' and gate['auto_dispatch_allowed']
            g=ownership.cached_task(root,s,rows,t,rights_cache)
            wait=g['wait'] if g else ''
            ready=ready and not wait
            result.append(dict(write_wait=wait,accept_required=bool(g),id=t['id'],state=t['state'],title=t['title'],owner=t['owner'],mode=t['mode'],
                version=t['version'],ready=ready,
                quota_state=gate['state'] if t['owner']==who else '',
                quota_reason=gate['reason'] if (t['owner']==who and not ready and t['state']=='待接手') else '',
                latest=next((n['summary'] for n in t['notes'] if n['kind'] in ('指令','简报')),'')))
        if action=='ready':return [r for r in result if r['ready']]
        return result
    if action=='show':
        t=lookup(s,tid)
        context=studio.context(root,tid)
        rows=studio.entries(root)
        context['project']=ownership.project_of(rows,t)
        return dict(t,write_right=ownership.cached_task(root,s,rows,t,{}),**context)
    ensure(re.fullmatch('[a-f0-9]{32}',key),'每次写入需唯一 --key（32位小写十六进制）')
    if action=='new':
        ensure(sec,'由秘书创建委托')
        return change(root,dict(op='new',project=project,owner=to or who,key=key,text=text,mode='持续推进' if continuous else '逐步确认'),
                      who,meter_probe=reader,now=now)
    if next(child(root,ROOM).glob('*_'+key+'.md'),None):
        return '该次操作已记录'
    t=lookup(s,tid)
    base=dict(accept=accept,release=release,artifact=artifact,file=t['file'],version=rev,key=key,op='update',text=text,mode=t['mode'],owner=who)
    ensure(rev==t['version'],'有新进展，先重新读取')
    if action=='cancel':
        ensure(sec and text.strip(),'仅秘书代办，须写明用户明确取消的原话')
        base['op']='cancel'
    else:
        ensure(t['owner']==who,'当前负责人已变化')
        if action=='claim':
            ensure(t['state']=='待接手' and members[who]!='冷却中','暂时不能接手')
            decision=quota_guard.evaluate_member(root,who,doc=s,probe=reader,now=now,max_age=quota_guard.DISPATCH_MAX_AGE_SECONDS)
            ensure(decision['boundary']['clear'],f'上一次任务尚在进行中（{"、".join(x["id"] for x in decision["boundary"]["active_tasks"])}），须先交付或停在安全边界后再领新单')
            allowed=decision['gate']['strict_claim_allowed'] if strict_quota else decision['gate']['claim_allowed']
            ensure(allowed,f'【双窗口额度停派】{decision["gate"]["reason"]}')
            base.update(state='进行中',text=text or f'{tid} · {who} 已接手开始制作',claim_receipt=True)
        else:
            # Never interrupt an already running task due to quota drop or unknown quota.
            ensure(t['state']=='进行中' and text.strip(),'请先接手并提供简报')
            if action=='handoff':
                ensure(to in members and to!=who,'请选择下一位成员')
                count=sum(n['kind']=='简报' for n in t['notes'][:next((i for i,n in enumerate(t['notes']) if n['kind']=='指令'),len(t['notes']))])
                target_dec=quota_guard.evaluate_member(root,to,doc=s,probe=reader,now=now,max_age=quota_guard.DISPATCH_MAX_AGE_SECONDS)
                if target_dec['gate']['manual_intercept']:
                    base.update(state='待拍板',text=f'目标成员 {to} 已触发额度门槛停派（{target_dec["gate"]["reason"]}），已转待拍板由主人决定。'+text)
                elif (t['mode']=='逐步确认' and not sec) or count>=15 or members[to]=='冷却中':
                    base.update(state='待拍板',text=f'建议交给{to}。'+text)
                else:
                    base.update(state='待接手',owner=to)
            else:
                state={'ask':'待拍板','finish':'已完成','progress':'进行中','pause':'已暂停'}[action]
                base.update(state=state)
    result=change(root,base,who)
    if action=='handoff' and base.get('state')=='待接手':
        from room import record_handoff
        try:
            record_handoff(root,tid,who,to,key)
        except (OSError,ValueError):
            result+='。接棒条未写入，收件箱仍按正式记录查询'
    return result

def lookup(s,tid):
    t=next((t for t in s['tasks'] if t['id']==tid),None)
    ensure(t and not t['duplicate'],'任务已移走或重号，停止执行')
    return t

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['inbox','ready','show','new','claim','progress','handoff','ask','pause','finish','cancel','key'])
    for name in ('who','tid','rev','text','to','key','project','accept','release','artifact'):
        p.add_argument('--'+name,default='')
    p.add_argument('--continuous',action='store_true')
    p.add_argument('--strict-quota',action='store_true')
    p.add_argument('--quota-json',default='',help='仅用于隔离模拟测试注入双窗口 JSON')
    p.add_argument('--root',type=Path,default=locate())
    a=p.parse_args()
    if a.action=='key':
        print(uuid.uuid4().hex)
    else:
        args=vars(a)
        qjson=args.pop('quota_json')
        if qjson:
            injected=json.loads(qjson)
            args['probe']=lambda w: injected if 'windows' in injected else injected.get(w,{})
        try:
            result=dispatch(**args)
            if a.action=='ready' and not result:sys.exit(0)
            print(json.dumps(result,ensure_ascii=False))
        except (ValueError,OSError,KeyError) as e:
            print(str(e),file=sys.stderr)
            sys.exit(1)
