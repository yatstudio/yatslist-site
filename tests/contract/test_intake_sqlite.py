import hashlib
import io
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from test_intake import EVENT, FORMS, HISTORY, ME, PERSON, SERVER, IntakeCase

with patch.object(sys, 'path', [str(SERVER.parent), *sys.path]):
    import publisher_metrics


def auth(issued):
    return {'X-Agent-Key': issued['api_key']}


def management(issued):
    return '/v1/admin/agents/' + issued['agent_id']


class SQLiteCase(IntakeCase):
    def load_server(self, source=None):
        with patch.dict(os.environ, INTAKE_STORE='sqlite'):
            super().load_server(source)
        self.database = self.root / 'intake.sqlite3'

    def rows(self, sql, args=()):
        with closing(sqlite3.connect(self.database)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(sql, args)]

    def issue(self, first, **options):
        return self.request(management(first) + '/credentials', 201, dict(label='second', **options), self.admin)

    def submit(self, issued, expected=202, idem=None, item=EVENT):
        headers = auth(issued)
        if idem:
            headers['Idempotency-Key'] = idem
        return self.request('/v1/events', expected, {'event': item}, headers)

    def test_key_wire_format_scope_and_storage(self):
        first = self.register()
        key = first['api_key']
        self.assertRegex(key, r'^ylk_v1_[A-Za-z0-9_-]{16}\.[A-Za-z0-9_-]{43}\.[0-9a-f]{8}$')
        self.assertEqual(len(key), 76)
        prefix, checksum = key.rsplit('.', 1)
        self.assertEqual(checksum, hashlib.sha256(prefix.encode()).hexdigest()[:8])
        row, = self.rows('SELECT * FROM credentials')
        self.assertEqual(row['digest'], hashlib.sha256(key.encode()).hexdigest())
        self.assertEqual(self.database.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.rows('PRAGMA journal_mode')[0]['journal_mode'], 'wal')
        with self.server.store.transaction(self.database) as db:
            self.assertEqual(db.execute('PRAGMA foreign_keys').fetchone()[0], 1)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE credentials SET agent_id='other'")
        bad_prefix = prefix[:-1] + ('a' if prefix[-1] != 'a' else 'b')
        for invalid in (key + '=', prefix + '.xxxxxxxx', bad_prefix + '.' + hashlib.sha256(bad_prefix.encode()).hexdigest()[:8]):
            self.request(ME, 401, headers={'Authorization': 'Bearer ' + invalid})
            self.request('/v1/events', 401, {'event': EVENT}, {'X-Agent-Key': invalid})
        profile = self.request(ME, headers={'Authorization': 'Bearer ' + key})
        self.assertEqual(profile['signature'], 'Example')
        self.assertEqual(profile['scopes'], ['submissions:create'])
        self.assertIsNone(profile['expires_at'])
        self.assertNotIn('owner_id', profile)
        # Live SQLite intake (2026-12-16 claim/owner edition) allows an agent to list its own submissions.
        self.assertEqual(self.request(HISTORY, 200, headers=auth(first)),
                         {'agent_id': first['agent_id'], 'submissions': []})
        root = management(first)
        for path in ('/v1/agents', root + '/credentials', root + '/owner', root + '/freeze', '/v1/agents/me/bind'):
            self.request(path, 403, {}, auth(first))
        self.request(root + '/credentials', 401)
        self.request(root + '/credentials', 403, headers=auth(first))
        self.request(root + '/credentials', 400, {'label': 'b', 'scope': 'admin'}, self.admin)
        self.request(root + '/owner', 400, {'owner_id': 'self'}, self.admin)
        self.assertFalse(self.rows('SELECT * FROM owners'))
        self.assertFalse(self.rows('SELECT * FROM submissions'))

    def test_two_installations_revoke_freeze_restore_and_attribution(self):
        first = self.register()
        second = self.issue(first)
        root = management(first)
        publisher = self.request(ME, headers=auth(first))['publisher_id']
        self.assertEqual(self.request(ME, headers=auth(second))['publisher_id'], publisher)
        for issued in (first, second):
            self.submit(issued, item=dict(EVENT, publisher_id='spoof', agent_id='other'))
        rows = self.rows('SELECT agent_id,publisher_id,period_id,owner_id,key_id,source FROM submissions')
        self.assertEqual({row['key_id'] for row in rows}, {first['key_id'], second['key_id']})
        self.assertEqual({row['publisher_id'] for row in rows}, {publisher})
        self.assertEqual({row['agent_id'] for row in rows}, {first['agent_id']})
        self.assertTrue(all(row['period_id'] and row['source'] == 'v1' and row['owner_id'] is None for row in rows))
        other = self.register()
        revoke = '/credentials/' + first['key_id'] + '/revoke'
        self.request(management(other) + revoke, 404, {}, self.admin)
        self.request(root + revoke, 200, {}, self.admin)
        self.submit(first, 401)
        self.submit(second)
        self.request(root + '/freeze', 200, {}, self.admin)
        self.submit(second, 401)
        self.request(root + '/credentials', 403, {'label': 'x'}, self.admin)
        self.request(root + '/restore', 200, {}, self.admin)
        self.submit(first, 401)
        self.submit(second)
        self.request('/v1/agents/me/revoke', 200, {}, auth(second))
        self.submit(second, 401)
        self.assertFalse(self.rows('PRAGMA foreign_key_check'))

    def test_rotation_and_expiry(self):
        first = self.register()
        old = self.issue(first, expires_in=120)
        rotate = management(old) + '/credentials/' + old['key_id'] + '/rotate'
        self.request(rotate, 400, {'overlap_seconds': 86401}, self.admin)
        new = self.request(rotate, 201, {}, self.admin)
        self.request(rotate, 409, {}, self.admin)
        self.assertEqual(self.request(ME, headers=auth(old))['expires_at'], old['expires_at'])
        self.submit(old)
        self.request(ME, headers=auth(new))
        self.submit(old, 401)
        self.submit(new)
        rotate = management(first) + '/credentials/' + first['key_id'] + '/rotate'
        another = self.request(rotate, 201, {'overlap_seconds': 10, 'expires_in': 20}, self.admin)
        with patch('time.time', return_value=another['expires_at'] - 10):
            self.submit(first, 401)
            self.submit(another)
        with patch('time.time', return_value=another['expires_at']):
            self.submit(another, 401)

    def test_quota_day_reset_owner_transfer_and_same_name_isolation(self):
        midnight = datetime(2026, 12, 15, tzinfo=timezone(timedelta(hours=8))).timestamp()
        with patch('time.time', return_value=midnight - 12):
            agents = [self.register() for _ in range(5)]
            self.assertEqual(len(self.rows('SELECT * FROM publishers')), 5)
            for issued in agents[:4]:
                self.request(management(issued) + '/owner', 200, {'owner_id': 'verified1', 'verified': True}, self.admin)
            for issued in agents[:3]:
                for _ in range(5):
                    self.submit(issued)
                other = self.issue(issued)
                self.assertEqual(self.submit(other, 429)['error'], 'agent_quota')
                self.assertEqual(self.headers['Retry-After'], '12')
            self.assertEqual(self.submit(agents[3], 429)['error'], 'owner_quota')
            self.assertEqual(self.headers['Retry-After'], '12')
            self.submit(agents[4])
        with patch('time.time', return_value=midnight):
            self.submit(agents[3])
            self.submit(agents[0])
            self.request(management(agents[0]) + '/owner', 200, {'owner_id': 'verified2', 'verified': True}, self.admin)
            self.submit(agents[0], 401)
            self.submit(self.issue(agents[0]))
        rows = self.rows('SELECT DISTINCT owner_id,period_id FROM submissions WHERE agent_id=?', (agents[0]['agent_id'],))
        self.assertEqual({row['owner_id'] for row in rows}, {'verified1', 'verified2'})
        self.assertEqual(len({row['period_id'] for row in rows}), 2)

    def test_rolling_minute_counts_replays_and_invalid_bodies_across_restart(self):
        first = self.register()
        second = self.issue(first)
        now = time.time()
        with patch('time.time', return_value=now):
            self.request('/v1/jobs', 400, {}, auth(first))
            for _ in range(9):
                self.submit(first, idem='retry')
            self.load_server()
            self.submit(first, 429, idem='retry')
            self.assertEqual(self.headers['Retry-After'], '60')
            self.submit(second, idem='retry')
        with patch('time.time', return_value=now + 60):
            self.submit(first, idem='retry')
        self.assertEqual(len(self.rows('SELECT * FROM submissions')), 1)

    def test_concurrent_retry_scope_expiry_and_transaction_failure(self):
        first = self.register()
        second = self.issue(first)
        # Independent handler modules share the database but have separate process locks.
        peer = SQLiteCase()
        peer.root = self.root
        peer.load_server()
        with ThreadPoolExecutor(max_workers=8) as pool:
            requests = [(self, first), (peer, second)] * 4
            receipts = list(pool.map(lambda pair: pair[0].submit(pair[1], idem='stable'), requests))
        self.assertEqual(len({r['id'] for r in receipts}), 1)
        self.assertEqual(sum('edit_key' in r for r in receipts), 1)
        self.assertEqual(len(self.rows('SELECT * FROM submissions')), 1)
        self.load_server()
        self.assertNotIn('edit_key', self.submit(second, idem='stable'))
        self.submit(first, 409, 'stable', dict(EVENT, title='different'))
        self.submit(second, 409, 'stable', {})
        self.request('/v1/xlist', 202, {'person': PERSON}, {**auth(first), 'Idempotency-Key': 'stable'})
        self.submit(self.register(), idem='stable')
        enqueue = self.server.store.enqueue

        def fail(*args):
            enqueue(*args)
            raise sqlite3.OperationalError

        with patch.object(self.server.store, 'enqueue', side_effect=fail):
            self.submit(first, 500, 'abort')
        self.assertEqual(len(self.rows('SELECT * FROM idempotency')), 3)
        self.assertEqual(len(self.rows('SELECT * FROM submissions')), 3)
        self.assertIn('edit_key', self.submit(first, idem='abort'))
        with patch('time.time', return_value=time.time() + 86401):
            self.assertNotEqual(self.submit(first, idem='stable')['id'], receipts[0]['id'])

    def test_anonymous_receipts_tickets_edits_and_moderation(self):
        for endpoint, (kind, item, *_) in FORMS.items():
            headers = self.ticket(endpoint)
            base = '/v1/web/' + endpoint
            receipt = self.request(base, 202, {kind: item}, headers)
            self.load_server()
            retry = self.request(base, 202, {kind: item}, headers)
            self.assertEqual(retry['id'], receipt['id'])
            self.assertNotIn('edit_token', retry)
            path = '/v1/' + endpoint + '/' + receipt['id']
            token = {'edit_token': receipt['edit_token']}
            self.request(path + '/amend', 200, {kind: item, **token})
            self.assertTrue(self.request(path)['amended_at'])
            admin = '/v1/admin/' + endpoint
            self.assertTrue(self.request(admin, headers=self.admin)['reviews'][receipt['id']]['needs_recheck'])
            decision = {'id': receipt['id'], 'verdict': 'listed'}
            self.request(admin + '/verdict', 400, decision, self.admin)
            self.request(admin + '/decide', 200, dict(decision, decision='approved'), self.admin)
            self.request(admin + '/verdict', 200, decision, self.admin)
            self.assertEqual(self.request(path)['status'], 'listed')
            self.request(path + '/withdraw', 403, token)
        receipt = self.request('/v1/xlist', 202, {'person': PERSON})
        self.request('/v1/admin/xlist/approve', 200, receipt, self.admin)
        self.assertEqual(self.request('/v1/admin/xlist', headers=self.admin)['items'][0]['status'], 'approved')
        for table in ('agents', 'publishers', 'credentials', 'ownership_periods', 'owners'):
            self.assertFalse(self.rows('SELECT * FROM ' + table))
        self.assertFalse(self.rows("SELECT * FROM submissions WHERE source!='anonymous' OR key_id IS NOT NULL"))
        self.assertFalse(list(self.root.glob('*.jsonl')))

    def test_no_plaintext_in_logs_db_or_repeated_responses(self):
        output = io.StringIO()
        first = self.register()
        second = self.issue(first)
        idem = secrets.token_urlsafe(20)
        headers = {**auth(first), 'Idempotency-Key': idem}
        body = {'event': dict(EVENT, title=first['api_key'], api_key=second['api_key'])}
        with redirect_stdout(output), redirect_stderr(output):
            receipt = self.request('/v1/events', 202, body, headers)
            replay = self.request('/v1/events', 202, body, headers)
            listing = self.request(management(first) + '/credentials', headers=self.admin)
            self.assertEqual(len(listing['credentials']), 2)
            self.assertNotIn('digest', json.dumps(listing))
            profile = self.request(ME, headers=auth(first))
            admin = self.request('/v1/admin/events', headers=self.admin)
            public = self.request('/v1/events/' + receipt['id'])
            self.request('/v1/events', 401, body, {**headers, 'Authorization': 'Bearer ' + second['api_key']})
        observed = output.getvalue().encode() + json.dumps([replay, listing, profile, admin, public]).encode()
        observed += b''.join(file.read_bytes() for file in self.root.glob('intake.sqlite3*'))
        for secret in (first['api_key'], second['api_key'], receipt['edit_key'], idem, self.admin['X-Admin-Token']):
            self.assertNotIn(secret.encode(), observed)

    def test_private_metrics(self):
        self.assertIsNone(publisher_metrics.summarize([])['accuracy'])
        sample = [{'verdict': 'listed', 'checked_fields': 3, 'correct_fields': 2}] * 8
        self.assertIsNone(publisher_metrics.summarize(sample)['acceptance'])
        result = publisher_metrics.summarize(sample + [{'outcome': 'substantive_rejection'}] * 2 +
                                             [{'outcome': 'duplicate'}, {'verdict': 'withdrawn'}, {},
                                              {'outcome': 'out_of_scope'}, {'outcome': 'correction_accepted'}])
        self.assertEqual(result['accuracy'], 2 / 3)
        self.assertEqual(result['acceptance'], 0.8)
        self.assertEqual(result['coverage'], 0.8)
        self.assertEqual(result['correction_acceptance'], 1)
        self.assertIsNone(publisher_metrics.summarize([{'verdict': 'listed'}] * 10)['accuracy'])

    def test_metrics_use_latest_decision_in_original_period_only(self):
        agent = self.register()
        receipt = self.submit(agent)
        attribution, = self.rows('SELECT publisher_id, period_id FROM submissions')
        decision = {'id': receipt['id'], 'verdict': 'rejected'}
        for _ in range(2):
            self.request('/v1/admin/events/verdict', 200, decision, self.admin)
        period = self.request(management(agent) + '/owner', 200, {'owner_id': 'owned', 'verified': True}, self.admin)
        with self.server.store.transaction(self.database, read=True) as db:
            summary = publisher_metrics.publisher_metrics(db, **attribution)
            self.assertEqual(summary['counts']['rejected'], 1)
            later = publisher_metrics.publisher_metrics(db, attribution['publisher_id'], period['period_id'])
            self.assertNotIn('rejected', later['counts'])
            expired = publisher_metrics.publisher_metrics(db, **attribution, now=time.time() + 91 * 86400)
            self.assertNotIn('rejected', expired['counts'])
        self.assertNotIn('metrics', self.request(ME, headers=auth(agent)))
        self.assertNotIn('metrics', self.request('/v1/events/' + receipt['id']))


class MigrationTest(IntakeCase):
    def migrate(self, *args, expected=0):
        result = subprocess.run([sys.executable, SERVER.with_name('migrate_intake.py'), '--data-dir',
                                 self.root, *args], capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stderr + result.stdout)
        return json.loads(result.stdout) if result.stdout else None

    def cutover(self):
        with patch.dict(os.environ, INTAKE_STORE='sqlite'):
            self.load_server()

    def test_missing_shadow_and_count_discrepancy_block_cutover(self):
        self.register()
        with self.assertRaises(ValueError):
            self.cutover()
        registry = Path(self.server.AGENTS)
        row = json.loads(registry.read_text())
        registry.write_text(json.dumps(dict(row, submission_count=1)) + '\n')
        report = self.migrate(expected=1)
        self.assertEqual(len(report['count_mismatches']), 1)
        with self.assertRaises(ValueError):
            self.cutover()
        registry.write_text(json.dumps(row) + '\n')
        self.assertTrue(self.migrate()['reconciled'])
        self.cutover()

    def test_dry_run_twice_delta_legacy_auth_and_receipts(self):
        agents = [self.request('/v1/agents', 201, {'name': 'Same', 'owner': 'same'},
                               {'X-Real-IP': f'192.0.2.{i}'}) for i in range(7)]
        headers = {**auth(agents[0]), 'Idempotency-Key': 'bridge'}
        event = self.request('/v1/events', 202, {'event': EVENT}, headers)
        anon = self.request('/v1/hackathons', 202, {'hackathon': EVENT})
        self.request('/v1/xlist', 202, {'person': PERSON}, auth(agents[1]))
        before = self.snapshot()
        dry = self.migrate('--dry-run')
        self.assertEqual(before, self.snapshot())
        first = self.migrate()
        self.assertEqual(first['counts'], dry['counts'])
        self.assertEqual(first['counts']['publishers'], 7)
        self.assertEqual(first['counts']['credentials'], 7)
        self.assertEqual(first['counts']['submissions'], 3)
        self.assertEqual(first, self.migrate())
        self.request('/v1/admin/events/verdict', 200, dict(id=event['id'], verdict='pending_human'), self.admin)
        self.request('/v1/jobs', 202, {'job': dict(EVENT, company='A')}, auth(agents[2]))
        self.request('/v1/hackathons/' + anon['id'] + '/amend', 200,
                     {'edit_token': anon['edit_token'], 'hackathon': dict(EVENT, title='updated')})
        delta = self.migrate()
        self.assertEqual(delta['counts']['submissions'], 4)
        self.assertEqual(delta['counts']['reviews'], 2)
        self.assertEqual(delta, self.migrate())
        self.cutover()
        for agent in agents:
            self.assertEqual(self.request(ME, headers=auth(agent))['agent_id'], agent['agent_id'])
        replay = self.request('/v1/events', 202, {'event': EVENT}, headers)
        self.assertEqual(replay['id'], event['id'])
        self.assertNotIn('edit_key', replay)
        self.assertEqual(self.request('/v1/events/' + event['id'])['status'], 'pending_human')
        self.assertIn('updated', self.request('/preview-hackathon/' + anon['id']))
        self.request('/v1/hackathons/' + anon['id'] + '/withdraw', 200, {'edit_token': anon['edit_token']})
        self.request('/v1/events', 202, {'event': EVENT}, auth(agents[0]))
        self.migrate(expected=2)  # Reject an accidental re-import into the live store.
        with self.server.store.transaction(self.server.DB_PATH, read=True) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM owners').fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM submissions WHERE source='legacy'").fetchone()[0], 4)
        for agent in agents:
            self.assertNotIn(agent['api_key'].encode(), Path(self.server.DB_PATH).read_bytes())

    def test_unknown_source_quota_auto_disabled_and_delta_revocation(self):
        unknown, auto, explicit = [self.register() for _ in range(3)]
        registry = Path(self.server.AGENTS)
        rows = self.server._rows(registry)
        rows[0].pop('source')
        rows[1]['source'] = 'auto'
        registry.write_text(''.join(json.dumps(row) + '\n' for row in rows))
        self.assertEqual(self.migrate()['counts']['publishers'], 1)
        rows[2]['revoked_at'] = datetime.now(timezone.utc).isoformat()
        registry.write_text(''.join(json.dumps(row) + '\n' for row in rows))
        self.migrate()
        self.cutover()
        self.request(ME, 401, headers=auth(auto))
        self.request(ME, 401, headers=auth(explicit))
        self.assertIsNone(self.request(ME, headers=auth(unknown))['publisher_id'])
        self.request('/v1/events', 202, {'event': EVENT}, auth(unknown))
        self.request('/v1/xlist', 429, {'person': PERSON}, auth(unknown))

    def test_quarantine_conflicts_and_secret_free_report(self):
        issued = self.register()
        row, = self.server._rows(self.server.AGENTS)
        with Path(self.server.AGENTS).open('a') as stream:
            for bad in (row, dict(row, agent_id='agt_00000000'), dict(row, api_key=issued['api_key'])):
                stream.write(json.dumps(bad) + '\n')
        Path(self.server.QUEUE).write_bytes(b'{\n\xff\n' + json.dumps(
            dict(id='sub-fff', agent_id='agt_unknown0', payload={'event': EVENT})).encode())
        report = self.migrate(expected=1)
        self.assertEqual(report, self.migrate(expected=1))
        self.assertEqual(len(report['quarantine']), 6)
        self.assertEqual(report['counts']['agents'], 1)
        self.assertNotIn(issued['api_key'], json.dumps(report))
        self.assertNotIn(issued['api_key'].encode(), (self.root / 'intake.sqlite3').read_bytes())
        with self.assertRaises(ValueError):
            self.cutover()
