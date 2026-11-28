import json

from closing.attribution import attribute_appearances
from closing.reconcile import reconcile_round
from evidence.eligibility import active_beats
from lesson.rules import ContractError


class ClosingStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS closing_requests (
                round_id TEXT NOT NULL REFERENCES rounds(round_id),
                request_id TEXT NOT NULL,
                outcome TEXT NOT NULL,
                PRIMARY KEY(round_id, request_id)
            );
            CREATE TABLE IF NOT EXISTS closing_artifacts (
                artifact_id TEXT PRIMARY KEY,
                round_id TEXT NOT NULL UNIQUE REFERENCES rounds(round_id),
                contents TEXT NOT NULL
            );
        ''')

    def get_request(self, round_id, request_id):
        row = self.db.execute('SELECT outcome FROM closing_requests WHERE round_id = ? AND request_id = ?',
                              (round_id, request_id)).fetchone()
        return None if row is None else json.loads(row['outcome'])

    def _save_outcome(self, outcome):
        self.db.execute('''
            INSERT INTO closing_requests(round_id, request_id, outcome) VALUES (?, ?, ?)
            ON CONFLICT(round_id, request_id) DO UPDATE SET outcome = excluded.outcome
        ''', (outcome['round_id'], outcome['request_id'], json.dumps(outcome)))

    def save_pending(self, outcome):
        self._save_outcome(outcome)

    def save_conflict(self, outcome):
        self._save_outcome(outcome)

    def seal(self, outcome):
        self.db.execute('INSERT INTO closing_artifacts(artifact_id, round_id, contents) VALUES (?, ?, ?)',
                        (outcome['artifact_id'], outcome['round_id'], json.dumps(outcome)))
        self._save_outcome(outcome)

    def get_artifact(self, artifact_id):
        row = self.db.execute('SELECT contents FROM closing_artifacts WHERE artifact_id = ?',
                              (artifact_id,)).fetchone()
        return None if row is None else json.loads(row['contents'])

    def is_closed(self, round_id):
        return self.db.execute('SELECT 1 FROM closing_artifacts WHERE round_id = ?',
                               (round_id,)).fetchone() is not None


def close_round(binding, store, ledger, requests, site, request_id, sections=None):
    round_id = binding.round_id
    previous = store.get_request(round_id, request_id)
    if previous is not None and previous['status'] == 'closed':
        return previous
    if store.is_closed(round_id):
        raise ContractError('round_closed', 'conflict')
    appearances = reconcile_round(round_id, requests, site)
    identity = {'round_id': round_id, 'request_id': request_id}
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        if appearances is None:
            pending = dict(identity, status='pending', code='awaiting_site_reconciliation')
            store.save_pending(pending)
            return pending

        section_artifacts = sections.list_artifacts(round_id) if sections is not None else []
        sealed_sequences = {sequence for artifact in section_artifacts
                            for sequence in (row['sequence'] for row in artifact['rows'])}
        sealed_beats = {beat for artifact in section_artifacts
                        for beat in (row['beat_id'] for row in artifact['rows'])}
        remaining_appearances = [row for row in appearances
                                 if row['sequence'] not in sealed_sequences]
        beats = [beat for beat in active_beats(ledger, round_id)
                 if beat.beat_id not in sealed_beats]
        remainder = attribute_appearances(binding.edition.rules, beats, remaining_appearances)
        if remainder is None:
            conflict = dict(identity, status='conflict', code='infeasible_snapshot')
            store.save_conflict(conflict)
            return conflict
        rows = []
        for artifact in section_artifacts:
            rows.extend({'card_id': row['card_id'], 'appearance_id': row['appearance_id'],
                         'beat_id': row['beat_id']} for row in artifact['rows'])
        rows.extend(remainder)
        result = dict(identity, status='closed', edition_id=binding.edition.edition_id,
                      artifact_id=f'closing-{round_id}', rows=rows)
        if section_artifacts:
            result['section_artifact_ids'] = [artifact['artifact_id'] for artifact in section_artifacts]
        store.seal(result)
        return result
