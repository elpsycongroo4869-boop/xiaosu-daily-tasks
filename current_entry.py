"""Launch only the meeting or archive entry from the declared current candidate."""
import argparse
import ast
from pathlib import Path
import re
import subprocess
import sys


def resolve_entry(root, tool):
    versions=root/'01_当前版本'
    if versions.resolve()!=versions:
        raise ValueError('版本入口待核对：当前版本目录不可重定向')
    note=versions/'版本说明.md'
    if note.resolve().parent!=versions:
        raise ValueError('版本入口待核对：版本说明不可指向外部')
    text=note.read_text('utf-8-sig')
    labels=re.findall(r'^# 当前版本 · ([0-9]+\.[0-9]+\.[0-9]+)(?:[（ \t]|$)',text,re.M)
    folders=re.findall(r'^- 候选实体：([^；\r\n]+)',text,re.M)
    hashes=re.findall(r'^- 候选完整包：[^\r\n]*?SHA256 ([0-9A-Fa-f]{64})(?![0-9A-Fa-f])',text,re.M)
    if len(labels)!=1 or len(folders)!=1 or len(hashes)!=1:
        raise ValueError('版本入口待核对：当前说明缺少唯一版本、路径或包指纹')
    candidate=versions/folders[0].strip().strip('「」')
    if candidate.resolve().parent!=versions or candidate.resolve()!=candidate or not candidate.is_dir():
        raise ValueError('版本入口待核对：当前候选路径无效')
    marker=candidate/'catalog.py'
    if marker.resolve().parent!=candidate or not marker.is_file():
        raise ValueError('版本入口待核对：当前候选缺少版本标识')
    build=next((node.value.value for node in ast.parse(marker.read_text('utf-8-sig')).body
               if isinstance(node,ast.Assign) and len(node.targets)==1 and
               isinstance(node.targets[0],ast.Name) and node.targets[0].id=='BUILD' and
               isinstance(node.value,ast.Constant)),None)
    entry=candidate/('desk.py' if tool=='meeting' else 'archive_room.py')
    if build!=labels[0] or entry.resolve().parent!=candidate or not entry.is_file():
        raise ValueError('版本入口待核对：当前候选版本不合或尚无所选入口')
    return entry


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('tool',choices=('meeting','archive'))
    p.add_argument('arguments',nargs=argparse.REMAINDER)
    args=p.parse_args()
    try:
        root=args.root.resolve()
        if any(a=='--root' or a.startswith('--root=') for a in args.arguments):
            raise ValueError('共享根只可在入口参数指定一次')
        entry=resolve_entry(root,args.tool)
        sys.exit(subprocess.call([sys.executable,'-B','-X','utf8',str(entry),*args.arguments,'--root',str(root)],cwd=entry.parent))
    except (ValueError,OSError,SyntaxError) as error:
        sys.exit(str(error))

