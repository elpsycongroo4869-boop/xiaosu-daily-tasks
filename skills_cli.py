"""小苏的每日任务 · 统一 Skill 版本库短连接 CLI。
一回合一次执行；无常驻后台、无外部网络、无额外模型 API 费用。
"""
import argparse
import json
from pathlib import Path
import sys
import uuid

from board import locate
import skills


def _parse_json_arg(text, default):
    if not text:
        return default
    return json.loads(text)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=[
        'key', 'catalog', 'view', 'inbox', 'onboarding',
        'inspect', 'hash', 'catalog-upsert', 'delegate',
        'report', 'apply', 'rollback',
    ])
    p.add_argument('--root', type=Path, default=locate())
    p.add_argument('--who', default='主人')
    p.add_argument('--role', default='')
    p.add_argument('--skill-id', default='')
    p.add_argument('--name', default='')
    p.add_argument('--version', default='')
    p.add_argument('--source-type', default='共享网盘')
    p.add_argument('--source-ref', default='')
    p.add_argument('--pinned-commit', default='')
    p.add_argument('--sha256', default='')
    p.add_argument('--install-method', default='按需目录同步')
    p.add_argument('--permissions', default='')
    p.add_argument('--default-policy', default='选装')
    p.add_argument('--role-rules', default='')
    p.add_argument('--changelog', default='')
    p.add_argument('--legacy-ref', default='')
    p.add_argument('--scope', default='single')
    p.add_argument('--delegate-action', default='sync')
    p.add_argument('--members', default='')
    p.add_argument('--skills', default='')
    p.add_argument('--note', default='')
    p.add_argument('--delegation-id', default='')
    p.add_argument('--declared-status', default='未核实')
    p.add_argument('--installed-version', default='')
    p.add_argument('--installed-sha256', default='')
    p.add_argument('--installed-path', default='')
    p.add_argument('--runtime-version', default='未知')
    p.add_argument('--runtime-verified', action='store_true')
    p.add_argument('--local-modified', action='store_true')
    p.add_argument('--unable-reason', default='')
    p.add_argument('--evidence', default='')
    p.add_argument('--host-id', default='local-cli-host')
    p.add_argument('--skills-dir', type=Path)
    p.add_argument('--backup-dir', type=Path)
    p.add_argument('--source-root', type=Path)
    p.add_argument('--runtime-map', default='')
    p.add_argument('--path', type=Path)
    p.add_argument('--key', default='')
    a = p.parse_args()

    try:
        if a.action == 'key':
            print(uuid.uuid4().hex)
            return
        if a.action == 'hash':
            sha, ver = skills.compute_skill_hash(a.path)
            print(json.dumps(dict(path=str(a.path), sha256=sha, version=ver), ensure_ascii=False))
            return
        if a.action == 'catalog':
            v = skills.view(a.root)
            print(json.dumps(dict(catalog=v['catalog'], retired=v['retired'], summary=v['summary']), ensure_ascii=False))
            return
        if a.action == 'view':
            print(json.dumps(skills.view(a.root), ensure_ascii=False))
            return
        if a.action == 'inbox':
            print(json.dumps(skills.inbox(a.root, a.who), ensure_ascii=False))
            return
        if a.action == 'onboarding':
            print(json.dumps(skills.onboarding_plan(a.root, a.who, a.role), ensure_ascii=False))
            return
        if a.action == 'inspect':
            ids = [x.strip() for x in a.skills.split(',') if x.strip()] or None
            rt = _parse_json_arg(a.runtime_map, {})
            print(json.dumps(skills.inspect_host_dir(a.root, a.skills_dir, ids, rt), ensure_ascii=False))
            return
        if a.action == 'catalog-upsert':
            res = skills.save(a.root, dict(
                action='upsert_skill',
                key=a.key,
                skill_id=a.skill_id,
                name=a.name,
                official_version=a.version,
                source_type=a.source_type,
                source_ref=a.source_ref,
                pinned_commit=a.pinned_commit,
                content_sha256=a.sha256,
                install_method=a.install_method,
                required_permissions=a.permissions,
                default_policy=a.default_policy,
                role_rules=_parse_json_arg(a.role_rules, a.role_rules) if a.role_rules.startswith('{') else a.role_rules,
                changelog=a.changelog,
                legacy_ref=a.legacy_ref,
            ), actor=a.who)
            print(json.dumps(dict(message=res), ensure_ascii=False))
            return
        if a.action == 'delegate':
            res = skills.save(a.root, dict(
                action='delegate',
                key=a.key,
                scope=a.scope,
                delegate_action=a.delegate_action,
                target_members=[x.strip() for x in a.members.split(',') if x.strip()],
                skill_ids=[x.strip() for x in a.skills.split(',') if x.strip()],
                note=a.note,
            ), actor=a.who)
            print(json.dumps(dict(message=res), ensure_ascii=False))
            return
        if a.action == 'report':
            res = skills.save(a.root, dict(
                action='report_status',
                key=a.key,
                member=a.who,
                skill_id=a.skill_id,
                host_id=a.host_id,
                declared_status=a.declared_status,
                installed_file_version=a.installed_version,
                installed_file_sha256=a.installed_sha256,
                installed_path=a.installed_path,
                runtime_loaded_version=a.runtime_version,
                runtime_verified=a.runtime_verified,
                local_modified=a.local_modified,
                unable_reason=a.unable_reason,
                evidence=a.evidence,
            ), actor=a.who)
            print(json.dumps(dict(message=res), ensure_ascii=False))
            return
        if a.action == 'apply':
            rt = _parse_json_arg(a.runtime_map, {})
            res = skills.apply_delegation(
                a.root, a.who, a.delegation_id, a.skills_dir, a.backup_dir,
                a.source_root, a.key, host_id=a.host_id, runtime_map=rt,
            )
            print(json.dumps(res, ensure_ascii=False))
            return
        if a.action == 'rollback':
            res = skills.rollback_skill(
                a.root, a.who, a.skill_id, a.skills_dir, a.backup_dir,
                a.key, host_id=a.host_id, delegation_id=a.delegation_id,
            )
            print(json.dumps(res, ensure_ascii=False))
            return
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
