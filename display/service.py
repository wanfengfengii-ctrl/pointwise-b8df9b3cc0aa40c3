import argparse
from contextlib import closing
from http.server import ThreadingHTTPServer
import sqlite3

from display.attempts import AttemptStore
from display.gate import lookup, resolve_attempt, show
from display.journal import AppearanceJournal
from display.marks import MarkStore
from display.renderer import render_mark, render_round
from lesson.rules import ContractError, require_id
from rehearsal.transport import JSONHandler


def _connect(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


class DisplayHandler(JSONHandler):
    def do_GET(self):
        self.handle_route(self._get)

    def do_POST(self):
        self.handle_route(self._post, read_body=True)

    def _get(self, parts, body):
        if len(parts) < 3 or parts[0] != 'rounds':
            raise ContractError('unknown_route', 'not_found')
        round_id = require_id(parts[1], 'round_id')
        with closing(_connect(self.server.database)) as db:
            marks = MarkStore(db)
            if parts[2:] == ('marks',):
                return {'status': 'marks', 'round_id': round_id,
                        'rows': [render_mark(mark) for mark in marks.list_round(round_id)]}
            if len(parts) == 4 and parts[2] == 'marks':
                mark = marks.get(round_id, require_id(parts[3], 'mark_id'))
                if mark is None:
                    raise ContractError('unknown_mark', 'not_found')
                return render_mark(mark)
            if parts[2:] == ('appearances',):
                return render_round(AppearanceJournal(db), round_id)
            attempts = AttemptStore(db)
            if parts[2:] == ('attempts',):
                db.execute('BEGIN')
                return {'status': 'attempts', 'round_id': round_id,
                        'pending_request_ids': attempts.list_unresolved(round_id),
                        'rows': attempts.list_attempts(round_id)}
            if len(parts) == 4 and parts[2] == 'attempts':
                return lookup(attempts, round_id, require_id(parts[3], 'request_id'))
        raise ContractError('unknown_route', 'not_found')

    def _post(self, parts, body):
        if len(parts) == 3 and parts[0] == 'rounds' and parts[2] == 'marks':
            round_id = require_id(parts[1], 'round_id')
            mark_id = require_id(body.get('mark_id'), 'mark_id')
            with closing(_connect(self.server.database)) as db:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    return render_mark(MarkStore(db).record(round_id, mark_id))
        if (len(parts) not in (4, 5) or parts[0] != 'rounds' or parts[2] != 'attempts'
                or (len(parts) == 5 and parts[4] != 'resolve')):
            raise ContractError('unknown_route', 'not_found')
        round_id = require_id(parts[1], 'round_id')
        request_id = require_id(parts[3], 'request_id')
        card_id = require_id(body.get('card_id'), 'card_id')
        with closing(_connect(self.server.database)) as db:
            attempts = AttemptStore(db)
            if len(parts) == 5:
                return resolve_attempt(attempts, round_id, request_id, card_id)
            return show(attempts, AppearanceJournal(db), round_id, request_id, card_id,
                        body.get('authorization'))


def serve_display(database, port=0):
    with closing(_connect(database)) as db:
        db.execute('PRAGMA journal_mode = WAL')
        AttemptStore(db).initialize()
        AppearanceJournal(db).initialize()
        MarkStore(db).initialize()
    server = ThreadingHTTPServer(('127.0.0.1', port), DisplayHandler)
    server.database = database
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the classroom display service on loopback')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8071)
    args = parser.parse_args()
    with serve_display(args.db, args.port) as server:
        print(f'Display listening on http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
