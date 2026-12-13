"""Private SQLite intake storage. All mutating operations take a caller's transaction."""
import hashlib
import json
import math
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

CST = timezone(timedelta(hours=8))
DAY = 86400
SCOPE = 'submissions:create'
LEGACY_KEY = re.compile(r'ylk_[A-Za-z0-9]{40}')
V1_KEY = re.compile(r'ylk_v1_([A-Za-z0-9_-]{16})\.[A-Za-z0-9_-]{43}\.[0-9a-f]{8}')

SCHEMA = '''
CREATE TABLE IF NOT EXISTS intake_state (
    role TEXT PRIMARY KEY CHECK(role IN ('shadow','unreconciled','live'))
);
CREATE TABLE IF NOT EXISTS owners (
    owner_id TEXT PRIMARY KEY NOT NULL, verified_at REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'active', recovery_digest TEXT
);
CREATE TABLE IF NOT EXISTS agents (
    agent_id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL, created_at REAL,
    source TEXT NOT NULL, status TEXT NOT NULL, frozen_at REAL, quota_until REAL,
    owner_hint TEXT, can_self INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS ownership_periods (
    period_id TEXT PRIMARY KEY NOT NULL, agent_id TEXT NOT NULL REFERENCES agents,
    owner_id TEXT REFERENCES owners, valid_from REAL, valid_to REAL,
    UNIQUE(period_id, agent_id), UNIQUE(period_id, owner_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS current_period ON ownership_periods(agent_id) WHERE valid_to IS NULL;
CREATE TABLE IF NOT EXISTS publishers (
    publisher_id TEXT PRIMARY KEY NOT NULL, agent_id TEXT NOT NULL UNIQUE REFERENCES agents,
    signature TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', created_at REAL,
    UNIQUE(publisher_id, agent_id)
);
CREATE TABLE IF NOT EXISTS credentials (
    key_id TEXT PRIMARY KEY NOT NULL, agent_id TEXT NOT NULL REFERENCES agents,
    version INTEGER NOT NULL, digest TEXT NOT NULL UNIQUE, source TEXT NOT NULL,
    scope TEXT NOT NULL CHECK(scope IN ('submissions:create','')), label TEXT NOT NULL,
    issued_at REAL, expires_at REAL, revoked_at REAL, last_used_at REAL,
    predecessor TEXT UNIQUE, UNIQUE(key_id, agent_id),
    FOREIGN KEY(predecessor, agent_id) REFERENCES credentials(key_id, agent_id)
);
CREATE TRIGGER IF NOT EXISTS immutable_credential BEFORE UPDATE OF agent_id ON credentials
WHEN NEW.agent_id != OLD.agent_id BEGIN SELECT RAISE(ABORT, 'credential binding'); END;
CREATE TABLE IF NOT EXISTS submissions (
    kind TEXT NOT NULL, id TEXT NOT NULL, record TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
    received_at REAL, source TEXT NOT NULL, agent_id TEXT REFERENCES agents,
    publisher_id TEXT, owner_id TEXT REFERENCES owners, period_id TEXT, key_id TEXT,
    ticket_hash TEXT, retry_until REAL,
    PRIMARY KEY(kind, id),
    FOREIGN KEY(publisher_id, agent_id) REFERENCES publishers(publisher_id, agent_id),
    FOREIGN KEY(period_id, agent_id) REFERENCES ownership_periods(period_id, agent_id),
    FOREIGN KEY(period_id, owner_id) REFERENCES ownership_periods(period_id, owner_id),
    FOREIGN KEY(key_id, agent_id) REFERENCES credentials(key_id, agent_id),
    CHECK(source != 'v1' OR publisher_id IS NOT NULL),
    CHECK((agent_id IS NULL AND publisher_id IS NULL AND period_id IS NULL AND owner_id IS NULL
           AND key_id IS NULL AND source IN ('anonymous','legacy_unknown')) OR
          (agent_id IS NOT NULL AND period_id IS NOT NULL AND key_id IS NOT NULL
           AND source IN ('legacy','v1')))
);
CREATE INDEX IF NOT EXISTS ticket_lookup ON submissions(kind,ticket_hash) WHERE ticket_hash IS NOT NULL;
CREATE INDEX IF NOT EXISTS agent_submissions ON submissions(agent_id,received_at);
CREATE INDEX IF NOT EXISTS owner_submissions ON submissions(owner_id,received_at);
CREATE TRIGGER IF NOT EXISTS immutable_attribution
BEFORE UPDATE OF agent_id,publisher_id,period_id,owner_id,key_id,source,received_at ON submissions
BEGIN SELECT RAISE(ABORT, 'submission attribution'); END;
CREATE TABLE IF NOT EXISTS reviews (
    kind TEXT NOT NULL, id TEXT NOT NULL, decision TEXT NOT NULL,
    PRIMARY KEY(kind,id), FOREIGN KEY(kind,id) REFERENCES submissions(kind,id)
);
CREATE TABLE IF NOT EXISTS usage (
    key_id TEXT NOT NULL REFERENCES credentials, at REAL NOT NULL,
    operation TEXT NOT NULL, result TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS recent_usage ON usage(key_id,at);
CREATE TABLE IF NOT EXISTS idempotency (
    subject TEXT NOT NULL, operation TEXT NOT NULL, key_digest TEXT NOT NULL,
    body_digest TEXT NOT NULL, submission_id TEXT NOT NULL, expires_at REAL NOT NULL,
    PRIMARY KEY(subject,operation,key_digest),
    FOREIGN KEY(operation,submission_id) REFERENCES submissions(kind,id)
);
CREATE INDEX IF NOT EXISTS retry_expiry ON idempotency(expires_at);
CREATE TABLE IF NOT EXISTS quarantine (
    filename TEXT NOT NULL, line INTEGER NOT NULL, fingerprint TEXT NOT NULL, reason TEXT NOT NULL,
    PRIMARY KEY(filename,line,fingerprint)
);
'''


@contextmanager
def transaction(path, *, initialize=False, shadow=False, read=False):
    if initialize and path != ':memory:':
        os.close(os.open(path, os.O_RDWR | os.O_CREAT, 0o600))
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys=ON')
        if initialize:
            mode = db.execute('PRAGMA journal_mode=WAL').fetchone()[0]
            if mode != 'wal' and path != ':memory:':
                raise ValueError('WAL unavailable')
            db.executescript(SCHEMA)
        db.execute('BEGIN' if read else 'BEGIN IMMEDIATE')
        if initialize:
            role = db.execute('SELECT role FROM intake_state').fetchone()
            if shadow and role and role[0] == 'live':
                raise ValueError('live database')
            if not shadow and role and role[0] == 'unreconciled':
                raise ValueError('shadow import requires reconciliation')
            db.execute('DELETE FROM intake_state')
            db.execute('INSERT INTO intake_state VALUES (?)', ('shadow' if shadow else 'live',))
        yield db
        db.commit()
    finally:
        db.close()  # Rolls back any unfinished transaction.


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def new_key():
    key_id = secrets.token_urlsafe(12)
    prefix = 'ylk_v1_' + key_id + '.' + secrets.token_urlsafe(32)
    return key_id, prefix + '.' + digest(prefix)[:8]


def add_agent(db, agent_id, name, now, *, source='explicit', status='active', owner_hint=None,
              can_self=True, quota_until=None):
    db.execute('''INSERT INTO agents(agent_id,name,created_at,source,status,owner_hint,can_self,quota_until)
                  VALUES (?,?,?,?,?,?,?,?)''',
               (agent_id, name, now, source, status, owner_hint, can_self, quota_until))
    db.execute('INSERT INTO ownership_periods(period_id,agent_id,valid_from) VALUES (?,?,?)',
               ('period_' + secrets.token_hex(12), agent_id, now))
    if source == 'explicit' and status != 'pending_review':
        db.execute('INSERT INTO publishers(publisher_id,agent_id,signature,created_at) VALUES (?,?,?,?)',
                   ('pub_' + secrets.token_hex(12), agent_id, name, now))


def bind_owner(db, agent_id, owner_id, now):
    """The admin attests verification. A transfer closes the old period and all its keys."""
    current = db.execute('SELECT * FROM ownership_periods WHERE agent_id=? AND valid_to IS NULL',
                         (agent_id,)).fetchone()
    if current['owner_id'] == owner_id:
        return current['period_id']
    db.execute('INSERT INTO owners(owner_id,verified_at) VALUES (?,?) ON CONFLICT DO NOTHING',
               (owner_id, now))
    if current['owner_id'] is not None:
        db.execute('UPDATE credentials SET revoked_at=? WHERE agent_id=? AND revoked_at IS NULL',
                   (now, agent_id))
    db.execute('UPDATE ownership_periods SET valid_to=? WHERE period_id=?', (now, current['period_id']))
    period_id = 'period_' + secrets.token_hex(12)
    db.execute('INSERT INTO ownership_periods(period_id,agent_id,owner_id,valid_from) VALUES (?,?,?,?)',
               (period_id, agent_id, owner_id, now))
    return period_id


def issue(db, agent_id, label, now, expires_at=None, predecessor=None):
    key_id, key = new_key()
    db.execute('''INSERT INTO credentials(key_id,agent_id,version,digest,source,scope,label,
                                          issued_at,expires_at,predecessor)
                  VALUES (?,?,1,?,?,?,?,?,?,?)''',
               (key_id, agent_id, digest(key), 'rotation' if predecessor else 'explicit',
                SCOPE, label, now, expires_at, predecessor))
    return dict(agent_id=agent_id, key_id=key_id, api_key=key, expires_at=expires_at, scopes=[SCOPE])


def credential_list(db, agent_id):
    return [dict(row) for row in db.execute('''SELECT key_id,version,source,scope,label,issued_at,
        expires_at,revoked_at,last_used_at,predecessor FROM credentials WHERE agent_id=? ORDER BY rowid''',
                                            (agent_id,))]


def resolve(db, key_id, now):
    row = db.execute('''SELECT a.agent_id,a.name,a.status,a.quota_until,a.can_self,
                    c.key_id,c.scope,c.version,c.expires_at,c.predecessor,
                    p.publisher_id,p.signature,o.owner_id,o.period_id
        FROM credentials c JOIN agents a USING(agent_id)
        JOIN ownership_periods o ON o.agent_id=a.agent_id AND o.valid_to IS NULL
        LEFT JOIN owners w ON w.owner_id=o.owner_id
        LEFT JOIN publishers p ON p.agent_id=a.agent_id
        WHERE c.key_id=? AND c.revoked_at IS NULL AND (c.expires_at IS NULL OR c.expires_at>?)
          AND a.frozen_at IS NULL AND (w.status='active' OR o.owner_id IS NULL)
          AND ((a.status='active' AND p.status='active') OR a.status='pending_review')''',
                     (key_id, now)).fetchone()
    return dict(row) if row else None


def authenticate(db, key, now, self_check=False):
    match = V1_KEY.fullmatch(key)
    if match:
        prefix, checksum = key.rsplit('.', 1)
        if not secrets.compare_digest(digest(prefix)[:8], checksum):
            return None
        row = db.execute('SELECT key_id,digest FROM credentials WHERE version=1 AND key_id=?',
                         (match[1],)).fetchone()
    elif LEGACY_KEY.fullmatch(key):
        row = db.execute('SELECT key_id,digest FROM credentials WHERE version=0 AND digest=?',
                         (digest(key),)).fetchone()
    else:
        return None
    if not row or not secrets.compare_digest(row['digest'], digest(key)):
        return None
    agent = resolve(db, row['key_id'], now)
    if agent:
        db.execute('UPDATE credentials SET last_used_at=? WHERE key_id=?', (now, agent['key_id']))
        if self_check and agent['can_self'] and agent['predecessor']:
            db.execute('UPDATE credentials SET revoked_at=? WHERE key_id=? AND revoked_at IS NULL',
                       (now, agent['predecessor']))
    return agent


def count_write(db, key_id, operation, now):
    # A sliding window includes retries and invalid bodies, across all four queues.
    first, count = db.execute('SELECT min(at),count(*) FROM usage WHERE key_id=? AND at>?',
                              (key_id, now - 60)).fetchone()
    if count >= 10:
        return None, max(1, math.ceil(first + 60 - now))
    cursor = db.execute("INSERT INTO usage VALUES (?,?,?,'request')", (key_id, now, operation))
    return cursor.lastrowid, None


def quota(db, agent, now):
    if agent['status'] == 'pending_review' and (agent['quota_until'] or 0) > now:
        return 'pending_review_quota', math.ceil(agent['quota_until'] - now)
    start = datetime.fromtimestamp(now, CST).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    for field, limit in (('agent_id', 5), ('owner_id', 15)):
        if agent[field]:
            count = db.execute(f'''SELECT count(*) FROM submissions WHERE {field}=?
                                   AND received_at>=? AND received_at<?''',
                               (agent[field], start, start + DAY)).fetchone()[0]
            if count >= limit:
                return field.removesuffix('_id') + '_quota', math.ceil(start + DAY - now)
    return None


def find(db, kind, identifier):
    row = db.execute('SELECT record FROM submissions WHERE kind=? AND id=?', (kind, identifier)).fetchone()
    return json.loads(row[0]) if row else None


def retry(db, kind, agent_id, ticket_hash, valid_ticket, idem_hash, now):
    if ticket_hash:
        row = db.execute('''SELECT record FROM submissions WHERE kind=? AND ticket_hash=?
                            AND agent_id IS NULL AND retry_until>?''', (kind, ticket_hash, now)).fetchone()
        if row or not valid_ticket:
            return json.loads(row[0]) if row else None
    if idem_hash:
        row = db.execute('''SELECT submission_id FROM idempotency WHERE subject=? AND operation=?
                            AND key_digest=? AND expires_at>?''',
                         (agent_id or '', kind, idem_hash, now)).fetchone()
        if row:
            return find(db, kind, row[0])
    return None


def enqueue(db, kind, record, agent, now, *, historical=False):
    source = 'anonymous' if record.get('anonymous') else 'legacy_unknown'
    if agent:
        source = 'v1' if agent['version'] else 'legacy'
        if not historical and agent['status'] == 'pending_review':
            db.execute('UPDATE agents SET quota_until=? WHERE agent_id=?', (now + DAY, agent['agent_id']))
    attribution = agent or {}
    db.execute('''INSERT INTO submissions(kind,id,record,received_at,source,agent_id,publisher_id,
                  owner_id,period_id,key_id,ticket_hash,retry_until) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
               (kind, record['id'], json.dumps(record), now, source, attribution.get('agent_id'),
                attribution.get('publisher_id'), attribution.get('owner_id'), attribution.get('period_id'),
                attribution.get('key_id'), record.get('ticket_hash'), record.get('retry_until')))
    if record.get('idempotency_hash'):
        db.execute('''INSERT INTO idempotency VALUES (?,?,?,?,?,?)
            ON CONFLICT(subject,operation,key_digest) DO UPDATE SET body_digest=excluded.body_digest,
            submission_id=excluded.submission_id, expires_at=excluded.expires_at
            WHERE idempotency.expires_at<excluded.expires_at''',
                   (record.get('agent_id') or '', kind, record['idempotency_hash'], record['body_hash'],
                    record['id'], record['retry_until']))


def update_record(db, kind, record):
    db.execute('UPDATE submissions SET record=?,version=version+1 WHERE kind=? AND id=?',
               (json.dumps(record), kind, record['id']))


def reviews(db, kind):
    return {row[0]: json.loads(row[1]) for row in db.execute('SELECT id,decision FROM reviews WHERE kind=?',
                                                             (kind,))}


def review(db, kind, identifier):
    row = db.execute('SELECT decision FROM reviews WHERE kind=? AND id=?', (kind, identifier)).fetchone()
    return json.loads(row[0]) if row else {}


def save_review(db, kind, identifier, decision):
    db.execute('''INSERT INTO reviews VALUES (?,?,?) ON CONFLICT(kind,id)
                  DO UPDATE SET decision=excluded.decision''', (kind, identifier, json.dumps(decision)))
