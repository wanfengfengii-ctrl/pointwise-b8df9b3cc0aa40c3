import json


class SectionStore:
    """Teacher-side records of on-site marks' sealed sections."""

    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS section_requests (
                round_id TEXT NOT NULL REFERENCES rounds(round_id),
                request_id TEXT NOT NULL,
                mark_id TEXT NOT NULL,
                outcome TEXT NOT NULL,
                PRIMARY KEY(round_id, request_id)
            );
            CREATE TABLE IF NOT EXISTS section_artifacts (
                artifact_id TEXT PRIMARY KEY,
                round_id TEXT NOT NULL REFERENCES rounds(round_id),
                mark_id TEXT NOT NULL,
                ordinal INTEGER NOT NULL,
                cut INTEGER NOT NULL,
                contents TEXT NOT NULL,
                UNIQUE(round_id, mark_id),
                UNIQUE(round_id, ordinal)
            );
        ''')

    def get_request(self, round_id, request_id):
        row = self.db.execute(
            'SELECT outcome FROM section_requests WHERE round_id = ? AND request_id = ?',
            (round_id, request_id)).fetchone()
        return None if row is None else json.loads(row['outcome'])

    def save_request(self, outcome):
        self.db.execute('''
            INSERT INTO section_requests(round_id, request_id, mark_id, outcome) VALUES (?, ?, ?, ?)
            ON CONFLICT(round_id, request_id) DO UPDATE
            SET mark_id = excluded.mark_id, outcome = excluded.outcome
        ''', (outcome['round_id'], outcome['request_id'], outcome['mark_id'], json.dumps(outcome)))

    def find_by_mark(self, round_id, mark_id):
        row = self.db.execute(
            'SELECT contents FROM section_artifacts WHERE round_id = ? AND mark_id = ?',
            (round_id, mark_id)).fetchone()
        return None if row is None else json.loads(row['contents'])

    def list_artifacts(self, round_id):
        rows = self.db.execute(
            'SELECT contents FROM section_artifacts WHERE round_id = ? ORDER BY ordinal',
            (round_id,))
        return [json.loads(row['contents']) for row in rows]

    def get_artifact(self, artifact_id):
        row = self.db.execute('SELECT contents FROM section_artifacts WHERE artifact_id = ?',
                              (artifact_id,)).fetchone()
        return None if row is None else json.loads(row['contents'])

    def sealed_count(self, round_id):
        return self.db.execute('SELECT COUNT(*) FROM section_artifacts WHERE round_id = ?',
                               (round_id,)).fetchone()[0]

    def occupied_beat_ids(self, round_id):
        beats = set()
        for artifact in self.list_artifacts(round_id):
            beats.update(row['beat_id'] for row in artifact['rows'])
        return beats

    def occupied_card_ids(self, round_id):
        cards = set()
        for artifact in self.list_artifacts(round_id):
            cards.update(row['card_id'] for row in artifact['rows'])
        return cards

    def sealed_sequences(self, round_id):
        sequences = set()
        for artifact in self.list_artifacts(round_id):
            sequences.update(row['sequence'] for row in artifact['rows'])
        return sequences

    def seal(self, outcome, ordinal):
        self.db.execute('''
            INSERT INTO section_artifacts(artifact_id, round_id, mark_id, ordinal, cut, contents)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (outcome['artifact_id'], outcome['round_id'], outcome['mark_id'], ordinal,
              outcome['cut'], json.dumps(outcome)))
        self.save_request(outcome)
