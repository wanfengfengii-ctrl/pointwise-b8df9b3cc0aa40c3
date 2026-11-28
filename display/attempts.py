import json

from lesson.rules import ContractError


class AttemptStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS attempts (
                round_id TEXT NOT NULL,
                request_id TEXT NOT NULL,
                card_id TEXT NOT NULL,
                outcome TEXT,
                PRIMARY KEY(round_id, request_id)
            );
        ''')

    def get_attempt(self, round_id, request_id):
        row = self.db.execute('SELECT card_id, outcome FROM attempts WHERE round_id = ? AND request_id = ?',
                              (round_id, request_id)).fetchone()
        if row is None:
            return None
        if row['outcome'] is not None:
            return json.loads(row['outcome'])
        return {'status': 'pending', 'round_id': round_id, 'request_id': request_id,
                'card_id': row['card_id']}

    def accept_attempt(self, round_id, request_id, card_id):
        previous = self.get_attempt(round_id, request_id)
        if previous is not None:
            if previous['card_id'] != card_id:
                raise ContractError('show_parameter_conflict', 'conflict')
            return previous
        self.db.execute('INSERT INTO attempts(round_id, request_id, card_id) VALUES (?, ?, ?)',
                        (round_id, request_id, card_id))
        return None

    def mark_lit(self, outcome):
        self._finish(outcome)
        return outcome

    def mark_terminated(self, round_id, request_id, card_id, reason):
        outcome = {'status': 'terminated', 'round_id': round_id, 'request_id': request_id,
                   'card_id': card_id, 'code': reason}
        self._finish(outcome)
        return outcome

    def _finish(self, outcome):
        updated = self.db.execute('''
            UPDATE attempts SET outcome = ?
            WHERE round_id = ? AND request_id = ? AND card_id = ? AND outcome IS NULL
        ''', (json.dumps(outcome), outcome['round_id'], outcome['request_id'], outcome['card_id']))
        if updated.rowcount != 1:
            raise RuntimeError('terminal outcome requires a pending attempt')

    def list_unresolved(self, round_id):
        rows = self.db.execute('''
            SELECT request_id FROM attempts WHERE round_id = ? AND outcome IS NULL ORDER BY request_id
        ''', (round_id,))
        return [row['request_id'] for row in rows]

    def list_attempts(self, round_id):
        rows = self.db.execute('SELECT request_id FROM attempts WHERE round_id = ? ORDER BY request_id',
                               (round_id,))
        return [self.get_attempt(round_id, row['request_id']) for row in rows]
