from contextlib import ExitStack, contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from unittest import TestCase

from display.service import serve_display
from evidence.service import serve_teacher
from rehearsal.transport import JSONHandler, request_json, route_parts


RULES = [
    {'card_id': 'A', 'beat_types': ['shared', 'for-A']},
    {'card_id': 'B', 'beat_types': ['shared']},
    {'card_id': 'C', 'beat_types': ['for-C']},
]


@contextmanager
def running(server):
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}'
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def call(base, method, path, body=None):
    result = request_json(base, method, path, body)
    if result is None:
        raise AssertionError(f'no JSON HTTP response for {method} {path}')
    return result


class _RelayHandler(JSONHandler):
    def do_GET(self):
        self._relay('GET')

    def do_POST(self):
        self._relay('POST', self.read_body())

    def _relay(self, method, body=None):
        relay = self.server.relay
        parts = route_parts(self.path)
        attempt = len(parts) == 4 and parts[0] == 'rounds' and parts[2] == 'attempts'
        hide_reply = False
        if attempt:
            with relay.lock:
                if method == 'GET' and self.path in relay.hidden_lookups:
                    self.close_connection = True
                    return
                if method == 'POST':
                    relay.deliveries[self.path] = body
                    if self.path in relay.hold_next:
                        relay.hold_next.remove(self.path)
                        relay.held[self.path] = body
                        self.close_connection = True
                        return
                    if self.path in relay.drop_next:
                        relay.drop_next.remove(self.path)
                        hide_reply = True
        forwarded = request_json(relay.site, method, self.path, body)
        if forwarded is None or hide_reply:
            self.close_connection = True
            return
        self.send_json(forwarded[1], forwarded[0])


class Relay:
    def __init__(self):
        self.lock = Lock()
        self.hidden_lookups = set()
        self.hold_next = set()
        self.drop_next = set()
        self.deliveries = {}
        self.held = {}
        self.site = None

    @staticmethod
    def path(round_id, request_id):
        return f'/rounds/{round_id}/attempts/{request_id}'

    def bind(self, site):
        self.site = site
        server = ThreadingHTTPServer(('127.0.0.1', 0), _RelayHandler)
        server.relay = self
        return server

    def interrupt(self, round_id, request_id, when):
        path = self.path(round_id, request_id)
        with self.lock:
            self.hidden_lookups.add(path)
            (self.hold_next if when == 'before' else self.drop_next).add(path)

    def allow_lookup(self, round_id, request_id):
        with self.lock:
            self.hidden_lookups.discard(self.path(round_id, request_id))

    def release(self, round_id, request_id):
        path = self.path(round_id, request_id)
        with self.lock:
            body = self.held.pop(path)
        return call(self.site, 'POST', path, body)

    def replay(self, round_id, request_id, card_id=None):
        path = self.path(round_id, request_id)
        with self.lock:
            body = dict(self.deliveries[path])
        if card_id is not None:
            body['card_id'] = card_id
        return call(self.site, 'POST', path, body)


class Classroom:
    def __init__(self, directory, relay=False):
        self.teacher_db = Path(directory) / 'teacher.sqlite3'
        self.display_db = Path(directory) / 'display.sqlite3'
        self.relay = Relay() if relay else None
        self.stack = None

    def start(self):
        stack = ExitStack()
        with stack:
            self.site = stack.enter_context(running(serve_display(self.display_db)))
            destination = self.site
            if self.relay is not None:
                destination = stack.enter_context(running(self.relay.bind(self.site)))
            self.teacher = stack.enter_context(running(serve_teacher(self.teacher_db, destination)))
            self.stack = stack.pop_all()
        return self

    def stop(self):
        if self.stack is not None:
            self.stack.close()
            self.stack = None

    def reopen(self):
        self.stop()
        self.start()


class HTTPCase(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.room = Classroom(directory, relay=True).start()
        self.addCleanup(self.room.stop)

    def teacher(self, method, path, body=None, http=200, status=None):
        code, result = call(self.room.teacher, method, path, body)
        self.assertEqual(code, http, result)
        if status is not None:
            self.assertEqual(result['status'], status, result)
        return result

    def site(self, path, http=200):
        code, result = call(self.room.site, 'GET', path)
        self.assertEqual(code, http, result)
        return result

    def draft(self, rules=RULES, draft_id='practice'):
        return self.teacher('POST', '/drafts', {'draft_id': draft_id, 'rules': rules}, status='saved')

    def edition(self, draft_id='practice'):
        return self.teacher('POST', '/editions', {'draft_id': draft_id}, status='published')

    def open_round(self, round_id='r', rules=RULES, draft_id='practice'):
        self.draft(rules, draft_id)
        edition = self.edition(draft_id)
        self.teacher('POST', '/rounds', {'round_id': round_id, 'edition_id': edition['edition_id']}, status='round')
        return edition

    def beat(self, beat_id, kind, number=1, round_id='r', http=200):
        return self.teacher('POST', f'/rounds/{round_id}/beats',
                            {'beat_id': beat_id, 'beat_type': kind, 'beat_number': number}, http=http)

    def cue(self, request_id, card_id, round_id='r', http=200, status='shown'):
        return self.teacher('POST', f'/rounds/{round_id}/shows',
                            {'request_id': request_id, 'card_id': card_id}, http=http, status=status)

    def correction(self, request_id, beat_id, round_id='r', http=200, status='withdrawn'):
        return self.teacher('POST', f'/rounds/{round_id}/corrections',
                            {'request_id': request_id, 'beat_id': beat_id}, http=http, status=status)

    def close_round(self, request_id='finish', round_id='r', http=200, status='closed'):
        return self.teacher('POST', f'/rounds/{round_id}/closings', {'request_id': request_id},
                            http=http, status=status)

    def appearances(self, round_id='r'):
        return self.site(f'/rounds/{round_id}/appearances')['rows']

    def beats(self, round_id='r'):
        return self.teacher('GET', f'/rounds/{round_id}/beats')['rows']

    def active_ids(self, round_id='r'):
        return [beat['beat_id'] for beat in self.beats(round_id) if beat['withdrawn_by'] is None]
