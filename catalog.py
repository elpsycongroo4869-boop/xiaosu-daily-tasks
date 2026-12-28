"""Single project release journal. Only index metadata is replayed."""
from actions import ensure,clean,child
import json,hashlib,re
import studio
from datetime import datetime

BUILD='0.5.21-open-source-preview'
KINDS=('工程规则','修改权','合并验收','版本决议','并行分工','工程归并')
def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def seal(root,path,head,content):
    # Append a witness before publishing a version-bearing record. A missing half blocks the workspace.
    if head.get('workspace') and head['kind'] in KINDS:
        studio.append(root,'索引校验','仅核对完整性',workspace=head['workspace'],
                      ref=path.stem,checksum=sha((content.rstrip()+'\n').encode('utf8')))

def integrity(root,rows,workspace):
    seen=set()
    records={r['key']:r for r in rows if r.get('workspace')==workspace}
    for r in records.values():
        if r['kind']!='索引校验':continue
        ref=r['ref']
        if ref in seen or ref not in records:return '索引有重复或缺失记录'
        seen.add(ref)
        try:
            if sha(child(root,studio.AREA+'/'+ref+'.md').read_bytes())!=r['checksum']:
                return '索引记录指纹冲突'
        except OSError:return '索引校验未同步'
    if any(r.get('schema') in ('0.5.13', '0.5.14', '0.5.15-open-source-preview', '0.5.16-open-source-preview', '0.5.17', '0.5.18', BUILD) and r['key'] not in seen for r in records.values()):
        return '索引缺少校验凭证'
    return ''

def tag(b):
    return [b['version'],b['path'],b['sha256']] if b else None

def validate_new(rows,workspace,base):
    import ownership as o
    for r in rows:
        if r.get('workspace')!=workspace or not r.get('base') or r.get('move')=='take':continue
        old=r['base']
        ensure(base['path'].casefold()!=old['path'].casefold(),'路径已登记，请保留原件并另存')
        ensure(o.ver(base['version'])>o.ver(old['version']),'新版本必须高于已登记的全部版本，包括退回前的版本')

def candidates(rows,workspace):
    versions={}
    for r in rows:
        if r.get('workspace')!=workspace:continue
        for b in [r.get('base'),r.get('selected')]:
            if b:versions[b['version']]=b
    return versions

def archived(rows,g):
    active=[tag(g[x]) for x in ('base','stable','candidate')]+[tag(x['base']) for x in g['done']]
    return [v for v in reversed(list(candidates(rows,g['workspace']).values())) if tag(v) not in active]

def apply(root,doc,rows,g,b,who):
    import ownership as o
    ensure(who=='主人' and b.get('confirm') is True,'须主人明确确认')
    ensure(not g['holders'] and not g['plan'],'先完成持权工作与合并验收')
    base,stable,pending=g['base'],g['stable'],g['candidate']
    action=b.get('decision')
    selected=None
    reason=clean(b.get('text'),500)
    if action=='采用候选':
        ensure(pending,'无待验收候选')
        selected=pending
    elif action=='搁置候选':
        ensure(pending,'无待验收候选')
        selected=pending
    else:
        ensure(base and not pending,'先登记现行开发版或处理候选')
        if action=='设为稳定':
            selected=base
        elif action=='登记稳定':
            # Bootstrap a separately verified pre-existing stable release.
            ensure(not stable,'已登记稳定点，只能显式改选已核现行版')
            selected=o.next_base(root,b,None,who,reason,datetime.now().isoformat(' ',timespec='seconds'))
            ensure(o.ver(selected['version'])<o.ver(base['version']),'已有稳定点需早于现行版本')
            ensure(all(o.ver(x['version'])!=o.ver(selected['version']) and x['path'].casefold()!=selected['path'].casefold()
                       for x in candidates(rows,g['workspace']).values()),'不能重复登记')
        elif action=='退回稳定':
            ensure(stable and tag(stable)!=tag(base),'无可退回的独立稳定点')
            selected=stable
        elif action=='恢复历史':
            selected=next((x for x in archived(rows,g) if x['version']==b.get('target')),None)
            ensure(selected,'请明确指定一项历史版本')
        else:raise ValueError('不支持的版本操作')
    if base:o.check_base(root,base)
    if action!='搁置候选':o.check_base(root,selected)
    ensure(b.get('expected')==selected['sha256'],'需确认所选原件的精确 SHA256')
    studio.append(root,'版本决议',reason,workspace=g['workspace'],project=b['project'],who=who,
                  previous=tag(base),decision=action,selected=selected,req_key=b.get('key',''))
    return '已记录'+action+'，未更改固定入口'

def inspect(root,name,history=False):
    import ownership as o
    from ledger import snapshot
    rows=studio.entries(root)
    ensure(any(x['kind']=='项目' and x['project']==name for x in rows),'未登记此项目')
    g=o.read(root,snapshot(root),rows,name)
    o.preflight(root,g)
    result={k:g[k] for k in ('workspace','base','stable','candidate','stamp','error','last_decision')}
    result.update(root=str(root.resolve()),build=BUILD,engine=__file__)
    if history:result['history']=archived(rows,g)
    return result

if __name__=='__main__':
    from pathlib import Path
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--project',required=True)
    p.add_argument('--history',action='store_true')
    args=p.parse_args()
    result=inspect(args.root,args.project,args.history)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if result['error']:raise SystemExit(2)
