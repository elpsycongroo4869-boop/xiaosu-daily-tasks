"""Explicit historical duty audit only. Never poll, arm, replay or append."""
from pathlib import Path
from actions import child,ensure
import public_view,recovery

def archive(root):
    old=child(root,'02_历史版本')
    duty=child(old,public_view.DUTY)
    ensure(old.is_dir() and duty.is_dir() and not any(getattr(p,'is_junction',lambda:False)() for p in (old,duty)),
           '未找到可核验的历史晨笺目录')
    return dict(source='02_历史版本/08_晨笺值班',historical=True,
                receipts=public_view.receipts(old),marks=recovery.evidence(old))

if __name__=='__main__':
    import argparse,json
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--history',action='store_true',required=True)
    print(json.dumps(archive(p.parse_args().root),ensure_ascii=False))
