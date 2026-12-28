"""小苏的每日任务 · 通用初始化工具（0.5.21-open-source-preview）。

用于为新用户在空目录建立干净的共享 Markdown 任务库，可选生成全匿名示例任务。
零外部依赖、零网络调用、零模型 API 费用，绝不触碰任何既有私人目录。
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import re
from pathlib import Path
import sys
import uuid

from actions import ARCH, DATA, QUOTA, ROOM, SEC, child, ensure, put
from ledger import snapshot
import studio
from member_hosts import HOSTS, HOST_FILE, validate_hosts

BASE = Path(__file__).resolve().parent
DEFAULT_MEMBERS = HOSTS

SUBDIRS = (
    DATA,
    DATA + '/04_已拍板',
    ROOM,
    ROOM + '/01_讨论中',
    ROOM + '/02_接棒箱',
    ROOM + '/03_资料库',
    studio.AREA,
    ARCH,
    '10_技能版本库',
    '11_额度门槛',
)


def _rules_doc(members: list[str], secretary: str) -> str:
    joined = '、'.join(members)
    return f"""# 00_进入必读 · AI 共享库三条铁律

> 当前成员：{joined}（秘书：{secretary}）

1. **严禁新建 `.gdoc`**：所有任务卡、简报、交接条与资料一律写入 UTF-8 编码的 `.md` 文件。
2. **只追加不覆盖，只改自己条目**：回执、交接与会议室记录均带时间戳与唯一键新建，避免云盘同步冲突副本。
3. **聊干分离**：长文报告、设计说明和交接证据沉入 `00_AI会议室/`；面向用户的聊天窗只保留简洁结论、链接与待拍板项。

## 常用目录
- `00_白板数据/`：任务卡、报数条、交接条及 `04_已拍板/`
- `00_AI会议室/`：简报、指令、`01_讨论中/`、`02_接棒箱/`、`03_资料库/`
- `09_项目工作台/`：项目登记、执行经验、交付对照与简报整理记录
- `10_技能版本库/`：可选的 Skill 版本清单与成员状态回执
- `11_额度门槛/`：可选的双窗口额度储备门槛与审计记录
- `99_已归档/`：只移不删的安全归档区

## 任务结束标记约定
成员真实完成任务并写入本人 `finish` 回执后，可在 `00_AI会议室/03_资料库/` 追加轻量 UTF-8 Markdown 标记（如 `01_<任务编号>_<短任务名>_任务结束_<时间>.md`），引用正式完成回执。暂停、失败或待拍板按实际状态记录，不冒充完成。
"""


def _quota_doc(members: list[str], stamp: str) -> str:
    lines = [
        '---',
        f'updated_at: {stamp[:16]}',
        '---',
        '',
        '| 成员 | 状态 | 最近活跃 | 备注 |',
        '| :--- | :--- | :--- | :--- |',
    ]
    for m in members:
        lines.append(f'| {m} | 满血 | — | 初始化默认状态，可按需修改 |')
    return '\n'.join(lines) + '\n'


def _write_if_missing(path: Path, content: str, force: bool) -> bool:
    if path.exists() and not force:
        return False
    put(path, content, replace=force)
    return True


def init_board(
    root: Path,
    members: list[str] | None = None,
    secretary: str = '',
    with_sample: bool = False,
    save_config: bool = False,
    force: bool = False,
    host_members: dict | None = None,
) -> dict:
    root = Path(root).expanduser().resolve()
    ensure(not root.is_symlink(), '目标路径不可为符号链接')
    raw_members = [m.strip() for m in (members or list(DEFAULT_MEMBERS)) if m.strip()]
    ensure(len(raw_members) >= 1, '至少需要一位成员')
    dedup_members = list(dict.fromkeys(raw_members))
    ensure(all(re.fullmatch(r'[\w·-]{1,16}', m) and m not in ('无', '主人', '全员') for m in dedup_members),
           '成员名须为 1–16 个字母、数字、文字、下划线、间隔点或连字符')
    bindings = validate_hosts(host_members, dedup_members) if host_members is not None else None
    sec = (secretary or dedup_members[0]).strip()
    ensure(sec in dedup_members, f'秘书 "{sec}" 必须包含在成员列表中：{dedup_members}')

    now = datetime.now()
    now_str = now.strftime('%Y-%m-%d %H:%M:%S.%f')
    stamp = now.strftime('%Y%m%d%H%M%S%f')

    root.mkdir(parents=True, exist_ok=True)
    for rel in SUBDIRS:
        child(root, rel).mkdir(parents=True, exist_ok=True)

    created = []
    skipped = []
    for rel, content in (
        ('00_进入必读_AI铁律.md', _rules_doc(dedup_members, sec)),
        (QUOTA, _quota_doc(dedup_members, now_str)),
        (SEC, f'秘书：{sec}\n'),
    ):
        p = child(root, rel)
        if _write_if_missing(p, content, force):
            created.append(rel)
        else:
            skipped.append(rel)

    if bindings is not None:
        host_path = child(root, HOST_FILE)
        if _write_if_missing(host_path, json.dumps(bindings, ensure_ascii=False, indent=2), force):
            created.append(HOST_FILE)
        else:
            skipped.append(HOST_FILE)

    if with_sample:
        existing_cards = list(child(root, DATA).glob('*_T*_任务_*.md'))
        if existing_cards and not force:
            skipped.append('sample_tasks(已存在任务卡，未覆盖)')
        else:
            worker = dedup_members[1] if len(dedup_members) > 1 else sec
            reviewer = dedup_members[2] if len(dedup_members) > 2 else worker
            k1, k2, k3, k4 = (uuid.uuid4().hex for _ in range(4))
            sample_files = [
                (
                    f'{DATA}/P2_T001_任务_示例_整理项目说明_{k1}.md',
                    f'编号：T001\n优先级：P2\n标题：示例：整理你的第一个项目说明\n状态：待接手\n'
                    f'参与成员：{worker}\n负责人：{worker}\n推进方式：逐步确认\n'
                    f'创建时间：{now_str}\n派单人：{sec}\n任务目标：\n'
                    '这是一条完全匿名的示例任务。你可以让 AI 读取它，试跑一次 claim（接手）、progress（进度）和 ask（交付待拍板）。\n',
                ),
                (
                    f'{DATA}/P2_T002_任务_示例_体验拍板流程_{k2}.md',
                    f'编号：T002\n优先级：P2\n标题：示例：体验一次待拍板交付\n状态：待拍板\n'
                    f'参与成员：{reviewer}\n负责人：{reviewer}\n推进方式：逐步确认\n'
                    f'创建时间：{now_str}\n派单人：{sec}\n任务目标：\n'
                    '示例任务：展示当执行成员通过 relay.py ask 提交成果后，白板首页会出现待拍板卡片。\n',
                ),
                (
                    f'{ROOM}/{stamp}_T002_简报_{k3}.md',
                    f'---\nfrom: {reviewer}\nto: [{sec}]\nrelated_task: T002\n'
                    f'updated_at: {now_str}\nkind: 简报\n'
                    'summary: "示例交付已完成初稿，等待你拍板确认。"\n'
                    f'state: 待拍板\nowner: {reviewer}\nmode: 逐步确认\nread_by: []\n---\n\n'
                    '这是初始化生成的匿名示例简报。点击「已阅」可把它移入历史简报，不影响 AI 侧原件。\n',
                ),
                (
                    f'{ROOM}/{stamp}_白板简讯_{k4}.md',
                    f'---\nfrom: {sec}\nto: [{", ".join(dedup_members)}]\n'
                    f'updated_at: {now_str[:16]}\nkind: 白板简讯\n'
                    'summary: "欢迎使用小苏的每日任务！本共享库仅包含本地示例数据，未连接任何外部收费 API。"\n'
                    'read_by: []\n---\n\n'
                    '首次初始化时可自定义成员名与对应宿主。正式使用前可另建一个空库。\n',
                ),
            ]
            for rel, content in sample_files:
                put(child(root, rel), content, replace=force)
                created.append(rel)

    config_path = ''
    if save_config:
        cfg_file = BASE / 'config.json'
        put(
            cfg_file,
            json.dumps(
                {
                    'shared_root': str(root),
                    'updated_at': now.isoformat(' ', timespec='seconds'),
                },
                ensure_ascii=False,
                indent=2,
            ),
            replace=True,
        )
        config_path = str(cfg_file)

    return {
        'root': str(root),
        'members': dedup_members,
        'secretary': sec,
        'host_members': snapshot(root)['host_members'],
        'with_sample': with_sample,
        'created': created,
        'skipped': skipped,
        'config_saved': config_path,
    }


def main():
    p = argparse.ArgumentParser(description='Initialize a clean shared Markdown board directory.')
    p.add_argument('--root', type=Path, required=True, help='Target shared directory path (created if missing)')
    p.add_argument('--members', default=','.join(DEFAULT_MEMBERS), help='Comma-separated member names')
    p.add_argument('--host-map', help='以 JSON 对象指定对应关系，例如 {"Codex": "工程助手"}')
    p.add_argument('--secretary', default='', help='Secretary name (must be in --members; defaults to first member)')
    p.add_argument('--with-sample', action='store_true', help='Add anonymous sample tasks and bulletin')
    p.add_argument('--save-config', action='store_true', help='Write shared_root into local config.json (gitignored)')
    p.add_argument('--force', action='store_true', help='Overwrite existing template files')
    a = p.parse_args()
    members = [x.strip() for x in a.members.split(',') if x.strip()]
    try:
        res = init_board(
            a.root,
            members=members,
            secretary=a.secretary,
            with_sample=a.with_sample,
            save_config=a.save_config,
            force=a.force,
            host_members=json.loads(a.host_map) if a.host_map is not None else None,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
