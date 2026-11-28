from dataclasses import asdict, dataclass
import json


@dataclass(frozen=True)
class BeatRecord:
    round_id: str
    beat_id: str
    beat_type: str
    beat_number: int
    withdrawn_by: str | None = None

    def as_payload(self):
        return asdict(self)

    def registration(self):
        return {'status': 'registered', 'round_id': self.round_id, 'beat_id': self.beat_id,
                'beat_type': self.beat_type, 'beat_number': self.beat_number}


def _record(row):
    return BeatRecord(row['round_id'], row['beat_id'], row['beat_type'],
                      int(row['beat_number']), row['withdrawn_by'])


class EvidenceLedger:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS beats (
                round_id TEXT NOT NULL REFERENCES rounds(round_id),
                beat_id TEXT NOT NULL,
                beat_type TEXT NOT NULL,
                beat_number TEXT NOT NULL,
                withdrawn_by TEXT,
                PRIMARY KEY(round_id, beat_id)
            );
            CREATE TABLE IF NOT EXISTS corrections (
                round_id TEXT NOT NULL,
                request_id TEXT NOT NULL,
                beat_id TEXT NOT NULL,
                outcome TEXT NOT NULL,
                PRIMARY KEY(round_id, request_id)
            );
        ''')

    def get_beat(self, round_id, beat_id):
        row = self.db.execute('SELECT * FROM beats WHERE round_id = ? AND beat_id = ?',
                              (round_id, beat_id)).fetchone()
        return None if row is None else _record(row)

    def insert_beat(self, record):
        # Decimal text preserves Python integer values outside SQLite's integer range.
        self.db.execute('''
            INSERT INTO beats(round_id, beat_id, beat_type, beat_number) VALUES (?, ?, ?, ?)
        ''', (record.round_id, record.beat_id, record.beat_type, str(record.beat_number)))

    def list_active(self, round_id):
        rows = self.db.execute('SELECT * FROM beats WHERE round_id = ? AND withdrawn_by IS NULL',
                               (round_id,))
        return [_record(row) for row in rows]

    def list_beats(self, round_id):
        rows = self.db.execute('SELECT * FROM beats WHERE round_id = ? ORDER BY beat_id', (round_id,))
        return [_record(row) for row in rows]

    def get_correction(self, round_id, request_id):
        row = self.db.execute('SELECT outcome FROM corrections WHERE round_id = ? AND request_id = ?',
                              (round_id, request_id)).fetchone()
        return None if row is None else json.loads(row['outcome'])

    def save_correction_state(self, outcome):
        self.db.execute('''
            INSERT INTO corrections(round_id, request_id, beat_id, outcome) VALUES (?, ?, ?, ?)
            ON CONFLICT(round_id, request_id) DO UPDATE SET outcome = excluded.outcome
        ''', (outcome['round_id'], outcome['request_id'], outcome['beat_id'], json.dumps(outcome)))

    def commit_withdrawal(self, outcome):
        updated = self.db.execute('''
            UPDATE beats SET withdrawn_by = ?
            WHERE round_id = ? AND beat_id = ? AND withdrawn_by IS NULL
        ''', (outcome['request_id'], outcome['round_id'], outcome['beat_id']))
        if updated.rowcount != 1:
            raise RuntimeError('withdrawal lost its active beat inside the transaction')
        self.save_correction_state(outcome)
