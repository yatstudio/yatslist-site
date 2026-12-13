"""Internal 90-day review summary. Read-only, with no public route or scoring side effects."""
import json
import time
from collections import Counter


def summarize(decisions):
    """Count final decisions once. Only explicit, attributable field checks enter accuracy."""
    counts = Counter()
    for review in decisions:
        outcome = review.get('outcome') or review.get('verdict')
        if review.get('human') == 'rejected' and outcome not in ('duplicate', 'out_of_scope', 'substantive_rejection'):
            outcome = 'rejected'
        if outcome == 'rejected' and review.get('substantive') is True:
            outcome = 'substantive_rejection'
        if outcome not in ('listed', 'substantive_rejection', 'rejected', 'duplicate', 'withdrawn',
                           'out_of_scope', 'correction_accepted', 'correction_rejected'):
            outcome = 'pending'
        counts[outcome] += 1
        if review.get('confirmed_violation') is True:
            counts['violations'] += 1
        if outcome not in ('listed', 'substantive_rejection'):
            continue
        checked = review.get('checked_fields')
        correct = review.get('correct_fields')
        if type(checked) is int and type(correct) is int and 0 <= correct <= checked and checked:
            counts['checked_submissions'] += 1
            counts['checked_fields'] += checked
            counts['correct_fields'] += correct
    new = counts['listed'] + counts['substantive_rejection']
    corrections = counts['correction_accepted'] + counts['correction_rejected']
    counts['eligible_new'] = new
    counts['corrections'] = corrections

    def ratio(numerator, denominator):
        return numerator / denominator if denominator and new + corrections >= 10 else None

    return dict(counts=dict(counts), accuracy=ratio(counts['correct_fields'], counts['checked_fields']),
                acceptance=ratio(counts['listed'], new), coverage=ratio(counts['checked_submissions'], new),
                correction_acceptance=ratio(counts['correction_accepted'], corrections))


def publisher_metrics(db, publisher_id, period_id, now=None):
    end = time.time() if now is None else now
    rows = db.execute('''SELECT r.decision FROM submissions s LEFT JOIN reviews r USING(kind,id)
        WHERE s.publisher_id=? AND s.period_id=? AND s.received_at BETWEEN ? AND ?
        AND s.kind != 'xlist' ''', (publisher_id, period_id, end - 90 * 86400, end))
    return summarize(json.loads(row[0]) if row[0] else {} for row in rows)
