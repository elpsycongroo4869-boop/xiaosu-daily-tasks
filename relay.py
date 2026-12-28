"""A one-shot turn, invoked by a local AI host. No background polling, model calls or network."""
import studio, quota_guard, ownership, prerequisites, project_docs, dispatch_status
import argparse,json,sys,uuid,re
from pathlib import Path
from board import Store,locate
from actions import change,ensure,ROOM,child,version
from ledger import snapshot, task_with_bodies
from member_hosts import host_for

def dispatch(root, action, who, tid='', rev='', text='', to='', key='', continuous=False,
             probe=None, now=None, strict_quota=False, project='', accept='', release='', artifact='', requires=None,
             outcome='', observed_at=''):
    if action=='dispatch-record':
        ensure(re.fullmatch('[a-f0-9]{32}',key),'每次写入需唯一 --key（32位小写十六进制）')
        return dispatch_status.record(root, who, tid, rev, key, outcome, observed_at)
    if action=='claim-check':
        return claim_check(root, who, tid, probe, now, strict_quota)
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
            dep_status=prerequisites.status(s,t)
            ready=ready and not wait and not dep_status['blocked']
            reason=dep_status['reason'] if dep_status['blocked'] else (wait or (
                '已可接手' if ready else '成员冷却中' if t['owner']==who and members[who]=='冷却中'
                else gate['reason'] if t['owner']==who and t['state']=='待接手' else ''))
            result.append(dict(write_wait=wait,prerequisite_status=dep_status,ready_reason=reason,accept_required=bool(g),id=t['id'],state=t['state'],title=t['title'],owner=t['owner'],mode=t['mode'],
                version=t['version'],ready=ready,
                quota_state=gate['state'] if t['owner']==who else '',
                quota_reason=gate['reason'] if (t['owner']==who and not ready and t['state']=='待接手') else '',
                latest=next((n['summary'] for n in t['notes'] if n['kind'] in ('指令','简报')),'')))
        if action=='ready':return [r for r in result if r['ready']][:1]
        return result
    if action in ('show','dispatch-status'):
        t=lookup(s,tid)
        evidence=dispatch_status.claim_evidence(root,t)
        status=dispatch_status.task_status(root,t,evidence)
        if action=='dispatch-status':
            return status
        context=studio.context(root,tid)
        rows=studio.entries(root)
        context['project']=ownership.project_of(rows,t)
        return dict(t,claim_info=evidence[1],dispatch_status=status,write_right=ownership.cached_task(root,s,rows,t,{}),prerequisite_status=prerequisites.status(s,t),project_docs=project_docs.context(root,s,rows,t),**context)
    ensure(re.fullmatch('[a-f0-9]{32}',key),'每次写入需唯一 --key（32位小写十六进制）')
    if action=='new':
        ensure(sec,'由秘书创建委托')
        return change(root,dict(op='new',project=project,owner=to or who,key=key,text=text,prerequisites=requires or '',mode='持续推进' if continuous else '逐步确认'),
                      who,meter_probe=reader,now=now)
    if next(child(root,ROOM).glob('*_'+key+'.md'),None):
        return '该次操作已记录'
    t=lookup(s,tid)
    base=dict(accept=accept,release=release,artifact=artifact,file=t['file'],version=rev,key=key,op='update',text=text,mode=t['mode'],owner=who)
    ensure(rev==t['version'],'有新进展，先重新读取')
    if action=='prerequisites':
        ensure(sec,'由当前秘书安排前置任务')
        ensure(requires is not None,'请使用 --requires 指定前置任务，空字符串可清除')
        return change(root,dict(base,op='prerequisites',prerequisites=requires),who)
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

def claim_check(root, who, tid, probe, now, strict_quota):
    s=snapshot(root,current_only=True)
    members={m['name']:m['quota'] for m in s['members']}
    ensure(who in members and re.fullmatch(r'[\w·-]+',who),'成员未登记')
    t=lookup(s,tid)
    # One task's formal notes are needed to reproduce the current claim version.
    t=task_with_bodies(root,t,[])
    ensure(t is not None,'本单状态原件无法读取')
    _,claim=dispatch_status.claim_evidence(root,t)
    result=dict(id=tid,owner=t['owner'],state=t['state'],version=version(t),claim_info=claim)
    if t['owner']!=who or t['state']!='待接手':
        reason='当前负责人不是本人' if t['owner']!=who else '当前任务状态为'+t['state']
        return dict(result,ready=False,reasons=[reason],accept_required=False)
    right=ownership.cached_task(root,s,studio.entries(root,headers_only=True),t,{})
    wait=ownership.reason(right,tid,who) if right else ''
    deps=prerequisites.status(s,t)
    decision=quota_guard.evaluate_member(root,who,doc=s,probe=probe or quota_guard.read_platform_raw,now=now,
                                         max_age=quota_guard.DISPATCH_MAX_AGE_SECONDS)
    allowed=decision['gate']['strict_claim_allowed' if strict_quota else 'claim_allowed']
    reasons=[message for blocked,message in (
        (members[who]=='冷却中','当前成员冷却中'),(deps['blocked'],deps['reason']),
        (bool(wait),wait),(not decision['boundary']['clear'],'本人已有在手任务'),
        (not allowed,decision['gate']['reason'])) if blocked]
    return dict(result,ready=not reasons,reasons=reasons,accept_required=bool(right))


def lookup(s,tid):
    t=next((t for t in s['tasks'] if t['id']==tid),None)
    ensure(t and not t['duplicate'],'任务已移走或重号，停止执行')
    return t

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['inbox','ready','show','claim-check','dispatch-record','dispatch-status','new','claim','progress','handoff','ask','pause','finish','cancel','prerequisites','key'])
    for name in ('who','tid','rev','text','to','key','project','accept','release','artifact','outcome'):
        p.add_argument('--'+name,default='')
    p.add_argument('--observed-at', default='')
    p.add_argument('--requires',default=None)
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
