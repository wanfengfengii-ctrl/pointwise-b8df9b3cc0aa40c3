import json


class LessonRegistry:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS drafts (
                draft_id TEXT PRIMARY KEY,
                rules TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS editions (
                number INTEGER PRIMARY KEY,
                draft_id TEXT NOT NULL REFERENCES drafts(draft_id),
                rules TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rounds (
                round_id TEXT PRIMARY KEY,
                edition_id TEXT NOT NULL
            );
        ''')

    def save_draft(self, draft_id, entries):
        self.db.execute('''
            INSERT INTO drafts(draft_id, rules) VALUES (?, ?)
            ON CONFLICT(draft_id) DO UPDATE SET rules = excluded.rules
        ''', (draft_id, json.dumps(entries)))

    def load_draft(self, draft_id):
        row = self.db.execute('SELECT rules FROM drafts WHERE draft_id = ?', (draft_id,)).fetchone()
        return None if row is None else json.loads(row['rules'])

    def insert_edition(self, draft_id, entries):
        cursor = self.db.execute('INSERT INTO editions(draft_id, rules) VALUES (?, ?)',
                                 (draft_id, json.dumps(entries)))
        return f'edition-{cursor.lastrowid}'

    def load_edition(self, edition_id):
        row = self.db.execute('''
            SELECT draft_id, rules FROM editions
            WHERE number = CAST(substr(?, 9) AS INTEGER) AND 'edition-' || number = ?
        ''', (edition_id, edition_id)).fetchone()
        return None if row is None else (row['draft_id'], json.loads(row['rules']))

    def bind_round(self, round_id, edition_id):
        self.db.execute('INSERT INTO rounds(round_id, edition_id) VALUES (?, ?)', (round_id, edition_id))

    def load_round(self, round_id):
        row = self.db.execute('SELECT edition_id FROM rounds WHERE round_id = ?', (round_id,)).fetchone()
        return None if row is None else row['edition_id']
