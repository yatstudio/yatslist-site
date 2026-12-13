#!/usr/bin/env python3
"""Reconcile an offline P0 snapshot with a private, pre-cutover SQLite shadow."""
import argparse
import hashlib
import json
import math
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

if __package__:
    from . import intake_server as server, intake_store as store
else:
    import intake_server as server
    import intake_store as store

REVIEWS = {'events': 'event_reviews.json', 'jobs': 'job_reviews.json', 'hackathons': 'hackathon_reviews.json'}
HASH = re.compile('[a-f0-9]{64}')


def timestamp(value):
    if value is None:
        return None
    if type(value) in (int, float) and math.isfinite(value):
        return value
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00')) if isinstance(value, str) else None
    if not parsed or not parsed.tzinfo:
        raise ValueError
    return parsed.timestamp()


def load_agent(db, row):
    aid, digest = row['agent_id'], row['key_hash']
    if not re.fullmatch(r'agt_[a-z0-9]{8}', aid) or not HASH.fullmatch(digest):
        raise ValueError
    name = row.get('name', aid)
    if not isinstance(name, str) or not name.strip() or not isinstance(row.get('owner'), (str, type(None))):
        raise ValueError
    if 'submission_count' in row and (type(row['submission_count']) is not int or row['submission_count'] < 0):
        raise ValueError
    created = timestamp(row.get('created_at'))
    status = server._key_status(row)
    source = row.get('source', 'unknown')
    if source not in ('explicit', 'auto'):
        source = 'unknown'
    permissions = row.get('permissions', server.SUBMIT_PERMISSIONS)
    if not isinstance(permissions, list):
        raise ValueError
    scope = store.SCOPE if store.SCOPE in permissions else ''
    can_self = 'agents:self' in permissions
    quota_until = timestamp(row.get('quota_until'))
    revoked = timestamp(row.get('revoked_at'))
    expires = timestamp(row.get('expires_at'))
    existing = db.execute('''SELECT a.source,a.name,a.created_at,a.owner_hint,a.status,c.digest,c.revoked_at
                             FROM agents a JOIN credentials c
                             USING(agent_id) WHERE agent_id=?''', (aid,)).fetchone()
    if existing:
        if (existing['digest'] != digest or existing['source'] != source or existing['name'] != name
                or existing['created_at'] != created or existing['owner_hint'] != row.get('owner')
                or (existing['status'] == 'disabled' and status != 'disabled')
                or (existing['status'] == 'pending_review' and status == 'active')
                or (existing['revoked_at'] is not None and existing['revoked_at'] != revoked)):
            raise ValueError
        db.execute('UPDATE agents SET status=?,quota_until=?,can_self=? WHERE agent_id=?',
                   (status, quota_until, can_self, aid))
        db.execute('''UPDATE credentials SET revoked_at=coalesce(revoked_at,?),scope=?,expires_at=?
                      WHERE agent_id=?''', (revoked, scope, expires, aid))
    else:
        store.add_agent(db, aid, name, created, source=source, status=status, owner_hint=row.get('owner'),
                        can_self=can_self, quota_until=quota_until)
        db.execute('''INSERT INTO credentials(key_id,agent_id,version,digest,source,scope,label,
                      issued_at,expires_at,revoked_at) VALUES (?,?,0,?,?,?,'legacy',?,?,?)''',
                   ('legacy_' + aid, aid, digest, source, scope, created, expires, revoked))
    return aid


def load_submission(db, endpoint, form, row, agents):
    identifier = row['id']
    if not re.fullmatch(form.prefix + '[0-9a-f]+', identifier):
        raise ValueError
    if endpoint == 'xlist':
        item = row['person']
    else:
        item = row['payload'][form.kind]
    if not isinstance(item, dict):
        raise ValueError
    for key in ('ticket_hash', 'idempotency_hash', 'body_hash', 'edit_key_hash', 'edit_token_hash'):
        if row.get(key) is not None and not HASH.fullmatch(row[key]):
            raise ValueError
    if row.get('ticket_hash') or row.get('idempotency_hash'):
        until = row.get('retry_until')
        if not row.get('body_hash') or type(until) not in (int, float) or not math.isfinite(until):
            raise ValueError
    if 'edit_token_hash' in row:
        expiry = row.get('edit_expires_at')
        if not row['edit_token_hash'] or type(expiry) not in (int, float) or not math.isfinite(expiry):
            raise ValueError
    aid = row.get('agent_id')
    if 'anonymous' in row and row['anonymous'] is not (aid is None):
        raise ValueError
    agent = None
    if aid is not None:
        if aid not in agents or row.get('anonymous') or row.get('ticket_hash'):
            raise ValueError
        agent = db.execute('''SELECT agent_id,agents.status,version,key_id,period_id,owner_id,publisher_id
            FROM agents JOIN credentials USING(agent_id) JOIN ownership_periods USING(agent_id)
            LEFT JOIN publishers USING(agent_id) WHERE agent_id=? AND valid_to IS NULL''', (aid,)).fetchone()
    received = timestamp(row.get('received_at'))
    previous = store.find(db, endpoint, identifier)
    if previous is None:
        store.enqueue(db, endpoint, row, dict(agent) if agent else None, received, historical=True)
    elif previous != row:
        # Only P0 amendment, withdrawal and moderation fields can change between snapshots.
        mutable = {'payload', 'amended_at', 'status', 'reviewed_at', 'reviewed_via'}
        if any(previous.get(k) != row.get(k) for k in (previous.keys() | row.keys()) - mutable):
            raise ValueError
        store.update_record(db, endpoint, row)
    return identifier


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def parse(raw):
    row = json.loads(raw, object_pairs_hook=unique_object)
    if not isinstance(row, dict) or row != server._redact(row):
        raise ValueError
    return row


def migrate(directory, database, dry_run=False):
    report = {'dry_run': dry_run, 'files': {}, 'quarantine': [], 'counts': {}, 'count_mismatches': []}
    with store.transaction(':memory:' if dry_run else database, initialize=True, shadow=True) as db:
        db.execute('DELETE FROM quarantine')

        def quarantine(filename, line, raw, reason):
            # The source snapshot holds the original. Never copy suspect plaintext to the DB or logs.
            fingerprint = hashlib.sha256(raw).hexdigest()
            db.execute('INSERT OR IGNORE INTO quarantine VALUES (?,?,?,?)', (filename, line, fingerprint, reason))
            report['quarantine'].append(dict(file=filename, line=line, reason=reason))

        def import_rows(filename, field, insert):
            path = directory / filename
            seen = set()
            counts = report['files'][filename] = dict(rows=0, accepted=0, present=path.exists())
            if not path.exists():
                return seen
            with path.open('rb') as stream:
                for line, raw in enumerate(stream, 1):
                    if not raw.strip():
                        continue
                    counts['rows'] += 1
                    db.execute('SAVEPOINT import_row')
                    try:
                        row = parse(raw)
                        if row[field] in seen:
                            raise ValueError
                        identifier = insert(row)
                    except (ValueError, KeyError, TypeError, OverflowError, sqlite3.IntegrityError,
                            sqlite3.ProgrammingError, RecursionError):
                        db.execute('ROLLBACK TO import_row')
                        quarantine(filename, line, raw, 'invalid_or_conflicting_row')
                    else:
                        seen.add(identifier)
                        counts['accepted'] += 1
                    finally:
                        db.execute('RELEASE import_row')
            return seen

        declared = {}

        def agent_row(row):
            aid = load_agent(db, row)
            if 'submission_count' in row:
                declared[aid] = row['submission_count']
            return aid

        agents = import_rows('agents.jsonl', 'agent_id', agent_row)
        for endpoint, form in server._forms().items():
            filename = Path(form.queue).name
            ids = import_rows(filename, 'id', lambda row: load_submission(db, endpoint, form, row, agents))
            stored = {row[0] for row in db.execute('SELECT id FROM submissions WHERE kind=?', (endpoint,))}
            report['files'][filename]['stored'] = len(stored)
            if stored != ids:
                quarantine(filename, 0, b'', 'shadow_id_mismatch')
            if endpoint not in REVIEWS:
                continue
            review_file = directory / REVIEWS[endpoint]
            decisions = {}
            if review_file.exists():
                raw = review_file.read_bytes()
                try:
                    decisions = parse(raw)
                except (ValueError, TypeError, RecursionError):
                    quarantine(review_file.name, 0, raw, 'invalid_review_file')
            for index, (identifier, decision) in enumerate(decisions.items(), 1):
                if identifier not in ids or not isinstance(decision, dict):
                    quarantine(review_file.name, index, json.dumps(decision).encode(), 'invalid_review')
                    continue
                store.save_review(db, endpoint, identifier, decision)
            if set(store.reviews(db, endpoint)) != decisions.keys():
                quarantine(review_file.name, 0, b'', 'review_id_mismatch')
        if agents != {row[0] for row in db.execute('SELECT agent_id FROM agents')}:
            quarantine('agents.jsonl', 0, b'', 'shadow_id_mismatch')
        for aid, count in declared.items():
            actual = db.execute('SELECT count(*) FROM submissions WHERE agent_id=?', (aid,)).fetchone()[0]
            if count != actual:
                report['count_mismatches'].append(dict(agent_id=aid, declared=count, stored=actual))
        for table in ('agents', 'publishers', 'credentials', 'ownership_periods', 'submissions',
                      'idempotency', 'reviews', 'quarantine'):
            report['counts'][table] = db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
        report['reconciled'] = not report['quarantine'] and not report['count_mismatches']
        if not report['reconciled']:
            db.execute("UPDATE intake_state SET role='unreconciled'")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', required=True, type=Path, help='Offline snapshot directory')
    parser.add_argument('--db', type=Path, help='Defaults to intake.sqlite3 inside the snapshot')
    parser.add_argument('--dry-run', action='store_true', help='Run against an empty in-memory shadow')
    args = parser.parse_args()
    if not args.data_dir.is_dir() or not (args.data_dir / 'agents.jsonl').is_file():
        parser.error('expected snapshot directory with agents.jsonl')
    try:
        report = migrate(args.data_dir, args.db or args.data_dir / 'intake.sqlite3', args.dry_run)
    except (sqlite3.Error, OSError, ValueError):
        parser.error('check private input files and writable shadow database; live stores are refused')
    print(json.dumps(report, indent=2))
    return 0 if report['reconciled'] else 1


if __name__ == '__main__':
    sys.exit(main())
