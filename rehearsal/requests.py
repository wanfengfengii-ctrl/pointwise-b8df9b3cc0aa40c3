from dataclasses import dataclass
import json


@dataclass(frozen=True)
class CueRequest:
    round_id: str
    request_id: str
    card_id: str
    authorization: dict
    may_light: bool
    outcome: dict | None = None

    def pending(self):
        return {'status': 'pending', 'round_id': self.round_id, 'request_id': self.request_id,
                'card_id': self.card_id}


def _request(row):
    outcome = row['outcome']
    return CueRequest(row['round_id'], row['request_id'], row['card_id'],
                      json.loads(row['authorization']), bool(row['may_light']),
                      None if outcome is None else json.loads(outcome))


class CueRequestStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS cue_requests (
                round_id TEXT NOT NULL REFERENCES rounds(round_id),
                request_id TEXT NOT NULL,
                card_id TEXT NOT NULL,
                authorization TEXT NOT NULL,
                may_light INTEGER NOT NULL,
                outcome TEXT,
                PRIMARY KEY(round_id, request_id)
            );
            CREATE UNIQUE INDEX IF NOT EXISTS one_unresolved_cue_per_round
                ON cue_requests(round_id) WHERE outcome IS NULL;
        ''')

    def get_request(self, round_id, request_id):
        row = self.db.execute('SELECT * FROM cue_requests WHERE round_id = ? AND request_id = ?',
                              (round_id, request_id)).fetchone()
        return None if row is None else _request(row)

    def bind_request(self, request):
        with self.db:
            self.db.execute('''
                INSERT INTO cue_requests(round_id, request_id, card_id, authorization, may_light)
                VALUES (?, ?, ?, ?, ?)
            ''', (request.round_id, request.request_id, request.card_id,
                  json.dumps(request.authorization), int(request.may_light)))
        return request

    def save_outcome(self, request, outcome):
        with self.db:
            self.db.execute('''
                UPDATE cue_requests SET outcome = ?
                WHERE round_id = ? AND request_id = ? AND outcome IS NULL
            ''', (json.dumps(outcome), request.round_id, request.request_id))
            stored = self.get_request(request.round_id, request.request_id)
        return stored.outcome

    def list_unresolved(self, round_id):
        rows = self.db.execute('''
            SELECT * FROM cue_requests WHERE round_id = ? AND outcome IS NULL ORDER BY request_id
        ''', (round_id,))
        return [_request(row) for row in rows]

    def list_requests(self, round_id):
        rows = self.db.execute('SELECT * FROM cue_requests WHERE round_id = ? ORDER BY request_id',
                               (round_id,))
        return [_request(row) for row in rows]

    def confirmed_cards(self, round_id):
        rows = self.db.execute('SELECT outcome FROM cue_requests WHERE round_id = ? AND outcome IS NOT NULL',
                               (round_id,))
        receipts = [json.loads(row['outcome']) for row in rows]
        by_sequence = {receipt['sequence']: receipt['card_id'] for receipt in receipts
                       if receipt['status'] == 'shown'}
        return [card_id for _, card_id in sorted(by_sequence.items())]
