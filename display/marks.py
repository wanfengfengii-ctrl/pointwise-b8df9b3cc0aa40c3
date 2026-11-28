from dataclasses import dataclass

from lesson.rules import ContractError


@dataclass(frozen=True)
class Mark:
    round_id: str
    mark_id: str
    cut: int
    ordinal: int


def _mark(row):
    return None if row is None else Mark(row['round_id'], row['mark_id'], int(row['cut']),
                                         int(row['ordinal']))


class MarkStore:
    """On-site boundaries between appearances, committed in site submission order."""

    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS marks (
                round_id TEXT NOT NULL,
                mark_id TEXT NOT NULL,
                cut INTEGER NOT NULL,
                ordinal INTEGER NOT NULL,
                PRIMARY KEY(round_id, mark_id),
                UNIQUE(round_id, ordinal)
            );
        ''')

    def get(self, round_id, mark_id):
        row = self.db.execute('SELECT * FROM marks WHERE round_id = ? AND mark_id = ?',
                              (round_id, mark_id)).fetchone()
        return _mark(row)

    def list_round(self, round_id):
        rows = self.db.execute('SELECT * FROM marks WHERE round_id = ? ORDER BY ordinal', (round_id,))
        return [_mark(row) for row in rows]

    def record(self, round_id, mark_id):
        previous = self.get(round_id, mark_id)
        if previous is not None:
            return previous
        last = self.db.execute('SELECT COALESCE(MAX(ordinal), 0) FROM marks WHERE round_id = ?',
                               (round_id,)).fetchone()[0]
        cut = self.db.execute('SELECT COALESCE(MAX(sequence), 0) FROM appearances WHERE round_id = ?',
                              (round_id,)).fetchone()[0]
        if last == 0 and cut == 0:
            raise ContractError('mark_without_appearance', 'conflict')
        prior_cut = self.db.execute('SELECT COALESCE(MAX(cut), 0) FROM marks WHERE round_id = ?',
                                    (round_id,)).fetchone()[0]
        if cut <= prior_cut:
            raise ContractError('mark_not_advanced', 'conflict')
        self.db.execute('''
            INSERT INTO marks(round_id, mark_id, cut, ordinal) VALUES (?, ?, ?, ?)
        ''', (round_id, mark_id, cut, last + 1))
        return self.get(round_id, mark_id)
