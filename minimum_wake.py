"""Minimum wake policy, durable single attempt, and read-only verification.

The candidate has no production host adapter or scheduling entry point.
"""
from contextlib import closing
import json
import sqlite3
import uuid

SOURCES = {'Codex': 'codex-app-server', 'Antigravity': 'antigravity-cli'}
WINDOWS = {'5h': 300, 'weekly': 10080}
OVERLAP = 120
MAX_DELAY = 3600
HOST_FRESH = 30
PROMPT = '只回复 OK。'


def current_snapshot(host, source, account, now):
    observed = host.get('read_at')
    return (host.get('source') == source and isinstance(account,str) and bool(account) and host.get('account') == account
            and type(observed) is int and 0 <= now - observed <= HOST_FRESH)


def plan(who, enabled, decision, host, now):
    """Combine real quota policy with separately verified, account-scoped host state."""
    if who not in SOURCES or not enabled:
        return {'state': 'disabled'}
    quota = decision['quota']
    if not decision['gate']['auto_dispatch_allowed']:
        return {'state': 'quota_or_work_blocked', 'reason': decision['gate']['reason']}
    source = SOURCES[who]
    if (quota['source'] != source or quota['status'] != 'ok'
            or not 0 <= now - quota['read_at'] <= 120):
        return {'state': 'quota_unknown'}
    account = host.get('account')
    if not current_snapshot(host, source, account, now):
        return {'state': 'host_unknown'}
    if host.get('available') is not True or host.get('idle') is not True:
        return {'state': 'host_busy_or_unknown'}
    model = host.get('lowest') or {}
    if not (model.get('verified') is True and all(isinstance(value,str) and value.strip()
            for value in (model.get('name'),model.get('effort'),host.get('guard_token')))):
        return {'state': 'lowest_unverified'}
    target = {}
    observed = host.get('windows') or {}
    for name, minutes in WINDOWS.items():
        if minutes not in enabled:
            continue
        window = observed.get(name) or {}
        due = window.get('due_at')
        if (type(due) is int and 0 <= now-due <= MAX_DELAY and quota['read_at'] >= due
                and window.get('recovered') is True and window.get('timer') == 'not_started'):
            target[name] = {'due': due, 'prior_reset': quota['windows'][name]['reset_at']}
    if not target:
        return {'state': 'no_verified_unstarted_window'}
    for name, minutes in WINDOWS.items():
        if minutes not in enabled or name in target:
            continue
        window = observed.get(name) or {}
        due = window.get('due_at')
        if (type(due) is int and now < due + OVERLAP and window.get('timer') != 'active'
                and any(abs(due - value['due']) <= OVERLAP for value in target.values())):
            return {'state': 'waiting_for_overlapping_window'}
    return dict(state='eligible', who=who, source=source, account=account, windows=target,
                model=model['name'], effort=model['effort'], guard_token=host['guard_token'],
                quota_read_at=quota['read_at'], host_read_at=host['read_at'])


class Journal:
    """One local journal for both hosts. Reservations survive process loss."""
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS wake_attempt (
                id TEXT PRIMARY KEY, who TEXT, account TEXT, at INTEGER,
                state TEXT, plan TEXT, evidence TEXT)''')
            conn.execute('''CREATE TABLE IF NOT EXISTS wake_window (
                who TEXT, account TEXT, window TEXT, due INTEGER, attempt TEXT,
                PRIMARY KEY(who, account, window, due))''')

    def reserve(self, event, now):
        ident = uuid.uuid4().hex
        who, account = event['who'], event['account']
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            if conn.execute('''SELECT 1 FROM wake_attempt WHERE who=? AND account=?
                 AND state IN ('reserved','unknown','awaiting_evidence') LIMIT 1''', (who, account)).fetchone():
                return None
            for window in event['windows'].values():
                due = window['due']
                if conn.execute('''SELECT 1 FROM wake_window WHERE who=? AND account=? AND due BETWEEN ? AND ? LIMIT 1''',
                    (who, account, due-OVERLAP, due+OVERLAP)).fetchone():
                    return None
            recorded = {k: v for k, v in event.items() if k != 'guard_token'}
            conn.execute('INSERT INTO wake_attempt VALUES (?,?,?,?,?,?,?)',
                         (ident, who, account, now, 'reserved', json.dumps(recorded), '{}'))
            conn.executemany('INSERT INTO wake_window VALUES (?,?,?,?,?)',
                             ((who,account,name,w['due'],ident) for name,w in event['windows'].items()))
        return ident

    def read(self, ident):
        with closing(sqlite3.connect(self.path)) as conn:
            row = conn.execute('SELECT at,state,plan,evidence FROM wake_attempt WHERE id=?',(ident,)).fetchone()
        if row is None:
            raise ValueError('未找到本地尝试记录')
        return dict(id=ident, at=row[0], state=row[1], plan=json.loads(row[2]), evidence=json.loads(row[3]))

    def update(self, ident, expected, state, evidence):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('UPDATE wake_attempt SET state=?,evidence=? WHERE id=? AND state=?',
                         (state,json.dumps(evidence),ident,expected))
        return self.read(ident)


def attempt(journal, who, read, invoke, clock):
    """Only an explicitly authorized future adapter may supply invoke; tests use a stub."""
    def inspect():
        now = int(clock())
        enabled, decision, host = read(who)
        return plan(who,enabled,decision,host,now)

    try:
        first = inspect()
    except (OSError, ValueError, TypeError, KeyError):
        return {'state': 'offline_or_unreadable'}
    if first['state'] != 'eligible':
        return first
    ident = journal.reserve(first,int(clock()))
    if not ident:
        return {'state': 'already_reserved_or_review_needed'}

    try:
        next_event = inspect()
        same = next_event['state'] == 'eligible' and all(
            next_event[k] == first[k] for k in ('source','account','model','effort','windows'))
    except (OSError, ValueError, TypeError, KeyError):
        same = False
    if not same:
        return journal.update(ident,'reserved','failed',{'reason':'pre_send_recheck_failed'})
    try:
        result = invoke(ident,PROMPT,first['model'],first['effort'],next_event['guard_token'])
    except Exception:
        return journal.update(ident,'reserved','unknown',{'reason':'send_outcome_unknown'})
    if isinstance(result,dict) and result.get('id') == ident and result.get('status') == 'not_sent':
        return journal.update(ident,'reserved','failed',{'reason':'host_refused_before_send'})
    if isinstance(result,dict) and result.get('id') == ident and result.get('text') == 'OK':
        return journal.update(ident,'reserved','awaiting_evidence',{'reply':'OK'})
    return journal.update(ident,'reserved','unknown',{'reason':'reply_unverified'})


def reconcile(journal, ident, read_host, read_reply, now):
    """Read completion evidence only. An unknown result never causes a send."""
    record = journal.read(ident)
    if record['state'] in ('failed','confirmed'):
        return record
    event = record['plan']
    try:
        seen = read_host(event['who'])
        if not current_snapshot(seen,event['source'],event['account'],now):
            return record
        if record['evidence'].get('reply') != 'OK':
            reply = read_reply(ident)
            if reply.get('id') != ident or reply.get('text') != 'OK':
                return record
        resets = {}
        for name, target in event['windows'].items():
            window = seen.get('windows',{}).get(name,{})
            started, reset = window.get('started_at'), window.get('reset_at')
            if (window.get('timer') != 'active' or window.get('started_by') != ident
                    or type(started) is not int or type(reset) is not int
                    or not record['at'] <= started <= seen['read_at']
                    or reset <= started or reset == target['prior_reset']):
                return record
            resets[name] = {'started_at': started, 'reset_at': reset}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return record
    return journal.update(ident,record['state'],'confirmed',
                          {'reply':'OK','source':event['source'],'read_at':seen['read_at'],'windows':resets})

