from dataclasses import dataclass


@dataclass(frozen=True)
class Appearance:
    round_id: str
    card_id: str
    request_id: str
    appearance_id: str
    sequence: int


def _appearance(row):
    return None if row is None else Appearance(**dict(row))


class AppearanceJournal:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS appearances (
                round_id TEXT NOT NULL,
                card_id TEXT NOT NULL,
                request_id TEXT NOT NULL,
                appearance_id TEXT NOT NULL UNIQUE,
                sequence INTEGER NOT NULL,
                PRIMARY KEY(round_id, sequence),
                UNIQUE(round_id, card_id),
                UNIQUE(round_id, request_id),
                FOREIGN KEY(round_id, request_id) REFERENCES attempts(round_id, request_id)
            );
        ''')

    def find_by_request(self, round_id, request_id):
        row = self.db.execute('SELECT * FROM appearances WHERE round_id = ? AND request_id = ?',
                              (round_id, request_id)).fetchone()
        return _appearance(row)

    def find_by_card(self, round_id, card_id):
        row = self.db.execute('SELECT * FROM appearances WHERE round_id = ? AND card_id = ?',
                              (round_id, card_id)).fetchone()
        return _appearance(row)

    def append(self, round_id, request_id, card_id):
        sequence = self.db.execute('SELECT COALESCE(MAX(sequence), 0) + 1 FROM appearances WHERE round_id = ?',
                                   (round_id,)).fetchone()[0]
        appearance_id = f'{round_id}-{sequence}'
        self.db.execute('''
            INSERT INTO appearances(round_id, card_id, request_id, appearance_id, sequence)
            VALUES (?, ?, ?, ?, ?)
        ''', (round_id, card_id, request_id, appearance_id, sequence))
        return self.find_by_request(round_id, request_id)

    def list_by_sequence(self, round_id):
        rows = self.db.execute('SELECT * FROM appearances WHERE round_id = ? ORDER BY sequence',
                               (round_id,))
        return [_appearance(row) for row in rows]
