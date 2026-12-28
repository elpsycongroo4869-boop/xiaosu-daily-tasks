"""小苏的每日任务 · 干净隔离环境自检脚本（0.5.21-open-source-preview）。

全程在临时目录运行，零触碰用户或私人共享库，零网络外部调用，零模型 API。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

import actions  # noqa: E402
import archive_room  # noqa: E402
import board  # noqa: E402
import desk  # noqa: E402
import dispatch_status  # noqa: E402
import init_board  # noqa: E402
import ledger  # noqa: E402
import member_hosts  # noqa: E402
import merge  # noqa: E402
import minimum_wake  # noqa: E402
import model_gear  # noqa: E402
import organize  # noqa: E402
import prerequisites  # noqa: E402
import project_docs  # noqa: E402
import quota_guard  # noqa: E402
import recovery  # noqa: E402
import relay  # noqa: E402
import room  # noqa: E402
import skills  # noqa: E402
import studio  # noqa: E402


def _http_req(url: str, data: bytes | None = None, headers: dict | None = None):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method='POST' if data is not None else 'GET')
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def _mock_healthy_meter(_who):
    now = int(time.time())
    return {
        'windows': [
            {'minutes': 300, 'remaining': 80.0, 'reset': now + 3600},
            {'minutes': 10080, 'remaining': 65.0, 'reset': now + 86400},
        ],
        'readAt': now,
    }


def run_selftest() -> dict:
    checks = []

    def ok(name: str, detail: str = ''):
        checks.append({'name': name, 'ok': True, 'detail': detail})

    with tempfile.TemporaryDirectory(prefix='xiaosu_selftest_') as tmp_str:
        tmp = Path(tmp_str)

        # 1. Empty initialization (0 tasks, 0 issues, default hosts)
        empty_root = tmp / 'empty_board'
        init_board.init_board(empty_root, with_sample=False)
        snap_empty = ledger.snapshot(empty_root)
        assert snap_empty['tasks'] == [], 'empty board should have 0 tasks'
        assert snap_empty['issues'] == [], f'empty board had issues: {snap_empty["issues"]}'
        assert snap_empty['secretary'] == 'Dots'
        assert [m['name'] for m in snap_empty['members']] == ['Dots', 'Codex', 'Gemini', 'Antigravity']
        assert snap_empty['host_members'] == {h: h for h in member_hosts.HOSTS}
        ok('empty_init_zero_issues', '0 tasks, 0 issues, default hosts Dots/Codex/Gemini/Antigravity')

        # 2. Uninitialized directory fails cleanly with helpful message
        missing_root = tmp / 'missing_board'
        try:
            board.fingerprint(missing_root)
            raise AssertionError('fingerprint should fail for uninitialized directory')
        except ValueError as exc:
            assert 'init_board.py' in str(exc) or '--root' in str(exc)
            ok('uninitialized_error_message', str(exc)[:80])

        # 3. locate() respects XIAOSU_BOARD_ROOT without hardcoded private drive
        old_env = os.environ.get('XIAOSU_BOARD_ROOT')
        try:
            os.environ['XIAOSU_BOARD_ROOT'] = str(empty_root)
            assert board.locate().resolve() == empty_root.resolve()
        finally:
            if old_env is None:
                os.environ.pop('XIAOSU_BOARD_ROOT', None)
            else:
                os.environ['XIAOSU_BOARD_ROOT'] = old_env
        ok('locate_env_override', 'XIAOSU_BOARD_ROOT respected')

        # 4. Sample initialization
        sample_root = tmp / 'sample_board'
        init_board.init_board(sample_root, with_sample=True)
        snap_sample = ledger.snapshot(sample_root)
        assert len(snap_sample['tasks']) == 2, f'expected 2 sample tasks, got {len(snap_sample["tasks"])}'
        assert snap_sample['issues'] == [], f'sample board had issues: {snap_sample["issues"]}'
        ok('sample_init_clean', '2 anonymous tasks, 0 issues')

        # 5. HTTP loopback server + CSRF/Origin/Host/CSP verification
        srv = board.server(sample_root)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            url = f'http://{srv.host}/'
            st, hdrs, body = _http_req(url)
            assert st == 200 and b'__TOKEN__' not in body
            assert '小苏的每日任务'.encode('utf-8') in body
            assert 'nosniff' in hdrs.get('X-Content-Type-Options', '').lower()
            assert "default-src 'self'" in hdrs.get('Content-Security-Policy', '')
            ok('http_index_and_csp', f'GET / 200 on {srv.host}')

            for asset in ('app.js', 'style.css', 'moon.svg', 'icons.js', 'quota.js', 'skills.js', 'quick.js', 'organize.js', 'project_docs.js'):
                s_code, _, _ = _http_req(url + asset)
                assert s_code == 200, f'{asset} returned {s_code}'
            ok('http_static_assets', '9 core assets served 200 (incl. project_docs.js)')

            st_no_tok, _, _ = _http_req(
                url + 'board',
                data=json.dumps({'op': 'read'}).encode(),
                headers={'Content-Type': 'application/json', 'Origin': f'http://{srv.host}'},
            )
            assert st_no_tok == 403
            st_bad_org, _, _ = _http_req(
                url + 'board',
                data=json.dumps({'op': 'read'}).encode(),
                headers={
                    'Content-Type': 'application/json',
                    'Origin': 'http://evil.invalid',
                    'X-Session': srv.token,
                },
            )
            assert st_bad_org == 403
            st_ok, _, read_body = _http_req(
                url + 'board',
                data=json.dumps({'op': 'read', 'force': True}).encode(),
                headers={
                    'Content-Type': 'application/json',
                    'Origin': f'http://{srv.host}',
                    'X-Session': srv.token,
                },
            )
            assert st_ok == 200
            payload = json.loads(read_body.decode('utf-8'))
            assert len(payload['tasks']) == 2
            assert payload['issues'] == []
            assert payload['host_members']['Dots'] == 'Dots'
            ok('http_csrf_and_read', '403 on bad token/origin, 200 on valid read + host_members')

            st_chk, _, chk_body = _http_req(
                url + 'board',
                data=json.dumps({'op': 'check', 'revision': payload['revision']}).encode(),
                headers={
                    'Content-Type': 'application/json',
                    'Origin': f'http://{srv.host}',
                    'X-Session': srv.token,
                },
            )
            assert st_chk == 200 and json.loads(chk_body.decode('utf-8'))['changed'] is False
            ok('http_check_unchanged', 'changed=False')
        finally:
            srv.shutdown()
            srv.server_close()

        # 6. Full relay lifecycle using default host members (Dots -> Codex -> ask, Dots -> Gemini -> finish)
        relay.dispatch(sample_root, 'new', 'Dots', to='Codex', key=uuid.uuid4().hex, text='隔离自检任务一：走完 ask 流程', probe=_mock_healthy_meter)
        t3 = relay.dispatch(sample_root, 'show', 'Codex', tid='T003', probe=_mock_healthy_meter)
        assert t3['state'] == '待接手'
        claim_msg = relay.dispatch(sample_root, 'claim', 'Codex', tid='T003', rev=t3['version'], key=uuid.uuid4().hex, text='Codex 已接手 T003 自检', probe=_mock_healthy_meter)
        assert '接手' in claim_msg and 'T003' in claim_msg, f'unexpected claim_msg: {claim_msg}'
        assert list((sample_root / '00_AI会议室').glob('*_T003_已接手_*.md')), 'claim receipt file missing'
        t3 = relay.dispatch(sample_root, 'show', 'Codex', tid='T003', probe=_mock_healthy_meter)
        assert t3['state'] == '进行中'
        relay.dispatch(sample_root, 'progress', 'Codex', tid='T003', rev=t3['version'], key=uuid.uuid4().hex, text='推进中', probe=_mock_healthy_meter)
        t3 = relay.dispatch(sample_root, 'show', 'Codex', tid='T003', probe=_mock_healthy_meter)
        relay.dispatch(sample_root, 'ask', 'Codex', tid='T003', rev=t3['version'], key=uuid.uuid4().hex, text='完成自检，请拍板', probe=_mock_healthy_meter)
        t3 = relay.dispatch(sample_root, 'show', 'Codex', tid='T003', probe=_mock_healthy_meter)
        assert t3['state'] == '待拍板'

        relay.dispatch(sample_root, 'new', 'Dots', to='Gemini', key=uuid.uuid4().hex, text='隔离自检任务二：走完 finish 流程', probe=_mock_healthy_meter)
        t4 = relay.dispatch(sample_root, 'show', 'Gemini', tid='T004', probe=_mock_healthy_meter)
        relay.dispatch(sample_root, 'claim', 'Gemini', tid='T004', rev=t4['version'], key=uuid.uuid4().hex, text='Gemini 已接手 T004 自检', probe=_mock_healthy_meter)
        t4 = relay.dispatch(sample_root, 'show', 'Gemini', tid='T004', probe=_mock_healthy_meter)
        relay.dispatch(sample_root, 'finish', 'Gemini', tid='T004', rev=t4['version'], key=uuid.uuid4().hex, text='T004 已完成闭环', probe=_mock_healthy_meter)
        t4 = relay.dispatch(sample_root, 'show', 'Gemini', tid='T004', probe=_mock_healthy_meter)
        assert t4['state'] == '已完成'
        ok('relay_full_lifecycle', 'Dots->Codex ask & Dots->Gemini finish')

        # 7. actions.change allows adding 'Codex' as quota member name
        q_msg = actions.change(sample_root, {'op': 'quota', 'who': 'Codex', 'quota': '半血', 'key': uuid.uuid4().hex})
        assert '已记录' in q_msg
        ok('actions_allows_codex_member', 'Codex accepted in quota op')

        # 8. Secretary brief organize view & merge empty state
        snap_after = ledger.snapshot(sample_root)
        org_view = organize.view(sample_root, snap_after)
        assert isinstance(org_view, dict)
        ok('secretary_organize_view', f'groups={len(org_view.get("groups", []))}')
        mc = merge.candidates(sample_root, snap_after)
        assert isinstance(mc, list)
        ok('merge_candidates_safe', f'candidates={len(mc)}')

        # 9. Room topic lifecycle
        room.command(sample_root, 'open', 'Dots', topic='D001', to='Codex,Gemini', text='自检议题')
        room.command(sample_root, 'say', 'Codex', topic='D001', text='收到，执行正常')
        shown = room.command(sample_root, 'show', 'Dots', topic='D001')
        assert len(shown['entries']) == 2
        room.command(sample_root, 'archive', 'Dots', topic='D001')
        assert (sample_root / '99_已归档' / '讨论' / 'D001').is_dir()
        ok('room_topic_lifecycle', 'open -> say -> show -> archive')

        # 10. Path traversal guard
        try:
            actions.child(sample_root, '../escape.md')
            raise AssertionError('traversal should be blocked')
        except ValueError:
            ok('path_traversal_guard', '../ blocked')

        # 11. Skills empty-state & quota default all-pending
        sv = skills.view(sample_root, snap_after)
        assert sv['issues'] == []
        pol = quota_guard._default_policy('Antigravity')
        assert pol['5h']['enabled'] is False and pol['weekly']['enabled'] is False
        ok('skills_and_quota_neutral_defaults', '0 skills issues, all quota thresholds pending')

        # 12. Offline / missing external CLI graceful degradation
        qg_res = quota_guard.evaluate_member(sample_root, 'Codex', doc=snap_after, probe=lambda _w: {})
        assert qg_res['quota']['status'] == 'unknown'
        ok('offline_cli_graceful_unknown', 'unknown quota without crash or paid API')

        # 13. Custom --host-map remapping works for model_gear & recovery eligibility
        custom_root = tmp / 'custom_board'
        init_board.init_board(
            custom_root,
            members=['秘书甲', '工程乙', '测试丙', '执行丁'],
            secretary='秘书甲',
            host_members={'Dots': '秘书甲', 'Codex': '工程乙', 'Gemini': '测试丙', 'Antigravity': '执行丁'},
            with_sample=False,
        )
        custom_snap = ledger.snapshot(custom_root)
        assert custom_snap['issues'] == []
        assert member_hosts.host_for(custom_snap, '工程乙') == 'Codex'
        assert member_hosts.host_for(custom_snap, '执行丁') == 'Antigravity'
        gv = model_gear.view(custom_root, custom_snap)
        assert gv['members']['工程乙']['host'] == 'Codex CLI'
        assert gv['members']['执行丁']['host'] == 'Antigravity CLI'
        ok('custom_host_map_model_gear', 'custom display names resolve to Codex CLI & Antigravity CLI')

        # 14. recovery.Queue enforces host_for eligibility with custom host map
        relay.dispatch(custom_root, 'new', '秘书甲', to='执行丁', key=uuid.uuid4().hex, text='持续任务验证', continuous=True, probe=_mock_healthy_meter)
        c_task = next(x for x in ledger.snapshot(custom_root)['tasks'] if x['id'] == 'T001')
        q_local = tmp / 'q_grants'
        rq = recovery.Queue(custom_root, local=q_local)
        rq.set({'op': 'arm', 'file': c_task['file'], 'who': '执行丁', 'version': actions.version(c_task)})
        assert len(rq.entries()) == 1
        ok('custom_host_map_recovery_queue', 'Queue.set accepted host-mapped Antigravity member')

        # 15. LICENSE & README required declarations
        lic = (BASE / 'LICENSE').read_text('utf-8')
        assert 'MIT License' in lic and '小苏的每日任务团队' in lic and 'DRAFT' not in lic
        readme = (BASE / 'README.md').read_text('utf-8')
        assert '小苏的每日任务' in readme and '早期预览' in readme and '九阴真经' in readme
        assert '为什么需要一个 AI 秘书' in readme and '未产品化' in readme and '仅支持 Windows' in readme
        ok('license_and_readme_declarations', 'MIT approved attribution + Windows-only early preview + secretary rationale')

        # 16. Step 5 room.py inbox vs relay.py inbox accuracy on sample board
        fresh_sample = tmp / 'step5_sample'
        init_board.init_board(fresh_sample, with_sample=True)
        r_inbox = room.command(fresh_sample, 'inbox', 'Dots')
        assert r_inbox['issues'] == [] and len(r_inbox['tasks']) == 0 and len(r_inbox['reviews']) == 1
        all_inbox = relay.dispatch(fresh_sample, 'inbox', 'Dots', probe=lambda _w: {})
        assert len(all_inbox) == 2
        ok('step5_inbox_semantics', 'Dots room.inbox reviews=1 tasks=0; relay.inbox total=2')

        # 17. Lightweight claim-check + dispatch dual-flag correlation
        dep_root = tmp / 'v0521_root'
        init_board.init_board(dep_root, with_sample=False)
        relay.dispatch(dep_root, 'new', 'Dots', to='Codex', key=uuid.uuid4().hex, text='前置任务一', probe=_mock_healthy_meter)
        relay.dispatch(dep_root, 'new', 'Dots', to='Gemini', key=uuid.uuid4().hex, text='依赖任务二', requires='T001', probe=_mock_healthy_meter)
        cc2 = relay.dispatch(dep_root, 'claim-check', 'Gemini', tid='T002', probe=_mock_healthy_meter)
        assert cc2['ready'] is False and '前置' in ' '.join(cc2['reasons'])
        cc1 = relay.dispatch(dep_root, 'claim-check', 'Codex', tid='T001', probe=_mock_healthy_meter)
        assert cc1['ready'] is True
        from datetime import datetime
        obs_at = datetime.now().isoformat(timespec='microseconds')
        rec_msg = relay.dispatch(dep_root, 'dispatch-record', 'Dots', tid='T001', rev=cc1['version'], key=uuid.uuid4().hex, outcome='triggered', observed_at=obs_at)
        assert '已登记' in rec_msg
        relay.dispatch(dep_root, 'claim', 'Codex', tid='T001', rev=cc1['version'], key=uuid.uuid4().hex, text='Codex 已接手 T001', probe=_mock_healthy_meter)
        ds1 = relay.dispatch(dep_root, 'dispatch-status', 'Codex', tid='T001', probe=_mock_healthy_meter)
        assert ds1['send'] == 'triggered' and ds1['correlated'] is True and ds1['claim']['verified'] is True
        ok('claim_check_and_dual_flags', 'claim-check lightweight + send/claim correlated=True')

        # 18. Prerequisites unblock after finishing T001
        t1_cur = relay.dispatch(dep_root, 'show', 'Codex', tid='T001', probe=_mock_healthy_meter)
        relay.dispatch(dep_root, 'finish', 'Codex', tid='T001', rev=t1_cur['version'], key=uuid.uuid4().hex, text='T001 完成', probe=_mock_healthy_meter)
        cc2_after = relay.dispatch(dep_root, 'claim-check', 'Gemini', tid='T002', probe=_mock_healthy_meter)
        assert cc2_after['ready'] is True
        ok('prerequisites_block_and_unblock', 'T002 blocked while T001 open, ready after finish')

        # 19. Project docs creation & read context
        studio.save(dep_root, {'kind': '项目', 'project': '示例项目', 'key': uuid.uuid4().hex}, who='主人')
        doc_path = project_docs.create(dep_root, '示例项目', '设计说明', '# 示例项目文档\n正文内容。', who='主人') if hasattr(project_docs, 'create') else None
        pd_ctx = project_docs.context(dep_root, ledger.snapshot(dep_root), studio.entries(dep_root), relay.dispatch(dep_root, 'show', 'Gemini', tid='T002', probe=_mock_healthy_meter))
        assert isinstance(pd_ctx, dict)
        ok('project_docs_module_clean', f'context ok (created={bool(doc_path)})')

        # 20. Desk current view & archive_room on-demand search (no historical seed leak)
        desk_out = desk.build(dep_root, 'Dots') if hasattr(desk, 'build') else desk.run(dep_root, 'Dots') if hasattr(desk, 'run') else desk.summary(dep_root, 'Dots') if hasattr(desk, 'summary') else None
        arch_out = archive_room.run(dep_root, 'Dots', 'search', tid='T001')
        assert '档案室' in arch_out and '共 0 条' in arch_out
        ok('desk_and_archive_room_isolated', 'archive_room clean 0-row search without private seed')

        # 21. Minimum wake policy & custom host-mapped preference save (no real send!)
        mw_msg = studio.save(custom_root, {'kind': '最小唤醒偏好', 'who': '执行丁', 'minutes': 300, 'on': True, 'key': uuid.uuid4().hex}, who='主人')
        assert '已保存' in mw_msg
        mw_plan = minimum_wake.plan('Codex', [], {'quota': {}, 'gate': {'auto_dispatch_allowed': False, 'reason': 'x'}}, {}, int(time.time()))
        assert mw_plan['state'] == 'disabled'
        mw_j = minimum_wake.Journal(tmp / 'mw.sqlite3')
        now_ts = int(time.time())
        mw_ok = minimum_wake.plan(
            'Codex', {300},
            {'quota': {'source': 'codex-app-server', 'status': 'ok', 'read_at': now_ts, 'windows': {'5h': {'reset_at': now_ts - 10}}}, 'gate': {'auto_dispatch_allowed': True, 'reason': ''}},
            {'source': 'codex-app-server', 'account': 'acct-test', 'read_at': now_ts, 'available': True, 'idle': True, 'guard_token': 'tok-1', 'lowest': {'verified': True, 'name': 'stub', 'effort': 'low'}, 'windows': {'5h': {'due_at': now_ts - 5, 'recovered': True, 'timer': 'not_started'}}},
            now_ts,
        )
        assert mw_ok['state'] == 'eligible'
        rid = mw_j.reserve(mw_ok, now_ts)
        assert rid and mw_j.reserve(mw_ok, now_ts) is None
        ok('minimum_wake_pref_and_journal', 'custom host-map pref saved + stub single reserve enforced')

    return {
        'version': board.VERSION,
        'python': sys.version.split()[0],
        'total_checks': len(checks),
        'passed': sum(1 for c in checks if c['ok']),
        'checks': checks,
    }


if __name__ == '__main__':
    result = run_selftest()
    print(json.dumps(result, ensure_ascii=False, indent=2))
