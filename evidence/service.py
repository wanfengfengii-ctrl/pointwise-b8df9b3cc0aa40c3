import argparse
from contextlib import closing
from http.server import ThreadingHTTPServer
import sqlite3
from threading import Lock

from closing.archive import ClosingStore, close_round
from evidence.beats import register_beat
from evidence.corrections import withdraw_beat
from evidence.eligibility import active_beats
from evidence.ledger import EvidenceLedger
from lesson.arrangement import publish, save_draft
from lesson.edition import load_edition
from lesson.registry import LessonRegistry
from lesson.rounds import load_round, open_round
from lesson.rules import ContractError, require_id, types_for_card
from rehearsal.assignment import find_assignment
from rehearsal.dispatch import dispatch_cue, refresh_cue, resolve_cue
from rehearsal.preview import preview
from rehearsal.requests import CueRequest, CueRequestStore
from rehearsal.transport import JSONHandler, SiteClient
from sections.seal import request_section
from sections.store import SectionStore


def _connect(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def _found(value, code):
    if value is None:
        raise ContractError(code, 'not_found')
    return value


class _RoundCoordinator:
    def __init__(self):
        self.guard = Lock()
        self.locks = {}

    def lock_for(self, round_id):
        with self.guard:
            return self.locks.setdefault(round_id, Lock())


class _RoundActions:
    def __init__(self, db, binding, site, sections):
        self.db = db
        self.binding = binding
        self.round_id = binding.round_id
        self.site = site
        self.ledger = EvidenceLedger(db)
        self.requests = CueRequestStore(db)
        self.archive = ClosingStore(db)
        self.sections = sections

    def _request(self, request_id):
        return _found(self.requests.get_request(self.round_id, request_id), 'unknown_show_request')

    def _obligations(self):
        possible = []
        for cue in self.requests.list_unresolved(self.round_id):
            result = refresh_cue(self.requests, self.site, cue)
            if result['status'] == 'pending' and cue.may_light:
                possible.append(cue.card_id)
        return self.requests.confirmed_cards(self.round_id), possible

    def _show(self, body):
        card_id = require_id(body.get('card_id'), 'card_id')
        request_id = require_id(body.get('request_id'), 'request_id')
        existing = self.requests.get_request(self.round_id, request_id)
        if existing is not None:
            if existing.card_id != card_id:
                raise ContractError('show_parameter_conflict', 'conflict')
            return dispatch_cue(self.requests, self.site, existing)
        if self.archive.is_closed(self.round_id):
            raise ContractError('round_closed', 'conflict')
        edition = self.binding.edition
        types_for_card(edition.rules, card_id)
        for pending in self.requests.list_unresolved(self.round_id):
            if refresh_cue(self.requests, self.site, pending)['status'] == 'pending':
                raise ContractError('show_in_progress', 'conflict')
        occupied_beats = self.sections.occupied_beat_ids(self.round_id)
        occupied_cards = self.sections.occupied_card_ids(self.round_id)
        beats = [beat for beat in active_beats(self.ledger, self.round_id)
                 if beat.beat_id not in occupied_beats]
        confirmed = [card for card in self.requests.confirmed_cards(self.round_id)
                     if card not in occupied_cards]
        targets = [*confirmed, card_id]
        may_light = find_assignment(edition.rules, beats, targets) is not None
        authorization = {'rules': edition.rules_payload(), 'beats': [beat.as_payload() for beat in beats]}
        # Persist the authorization with its identity before making it reachable by the site.
        cue = self.requests.bind_request(CueRequest(self.round_id, request_id, card_id,
                                                   authorization, may_light))
        return dispatch_cue(self.requests, self.site, cue)

    def post(self, tail, body):
        if tail == ('beats',):
            with self.db:
                self.db.execute('BEGIN IMMEDIATE')
                return register_beat(self.binding, self.ledger, body, self.archive.is_closed(self.round_id))
        if tail == ('preview',):
            return preview(self.binding, self.ledger, self.requests,
                           require_id(body.get('card_id'), 'card_id'), self.sections)
        if tail == ('shows',):
            return self._show(body)
        if len(tail) == 3 and tail[0] == 'shows' and tail[2] == 'resolve':
            cue = self._request(require_id(tail[1], 'request_id'))
            return resolve_cue(self.requests, self.site, cue)
        if tail == ('corrections',):
            request_id = require_id(body.get('request_id'), 'request_id')
            beat_id = require_id(body.get('beat_id'), 'beat_id')
            return withdraw_beat(
                self.binding, self.ledger, request_id, beat_id,
                self.archive.is_closed(self.round_id), self._obligations,
                self.sections.occupied_beat_ids(self.round_id),
                self.sections.occupied_card_ids(self.round_id))
        if tail == ('closings',):
            return close_round(self.binding, self.archive, self.ledger, self.requests, self.site,
                               require_id(body.get('request_id'), 'request_id'), self.sections)
        if tail == ('sections',):
            request_id = require_id(body.get('request_id'), 'request_id')
            mark_id = require_id(body.get('mark_id'), 'mark_id')
            previous = self.sections.get_request(self.round_id, request_id)
            # A closed round still replays accepted section artifacts by their original number.
            if previous is not None and previous['status'] == 'sealed':
                if previous['mark_id'] != mark_id:
                    raise ContractError('section_parameter_conflict', 'conflict')
                return previous
            if self.archive.is_closed(self.round_id):
                raise ContractError('round_closed', 'conflict')
            return request_section(self.binding, self.sections, self.ledger, self.requests, self.site,
                                   request_id, mark_id)
        raise ContractError('unknown_route', 'not_found')

    def get(self, tail):
        if not tail:
            return self.binding.as_payload(self.archive.is_closed(self.round_id))
        if tail == ('beats',):
            return {'status': 'beats', 'rows': [beat.as_payload() for beat in self.ledger.list_beats(self.round_id)]}
        if tail == ('shows',):
            rows = [cue.outcome or cue.pending() for cue in self.requests.list_requests(self.round_id)]
            return {'status': 'show_requests', 'rows': rows}
        if len(tail) == 2:
            resource, request_id = tail
            require_id(request_id, 'request_id')
            if resource == 'shows':
                return refresh_cue(self.requests, self.site, self._request(request_id))
            if resource == 'corrections':
                return _found(self.ledger.get_correction(self.round_id, request_id), 'unknown_correction')
            if resource == 'closings':
                return _found(self.archive.get_request(self.round_id, request_id), 'unknown_closing_request')
        raise ContractError('unknown_route', 'not_found')


class TeacherHandler(JSONHandler):
    def do_GET(self):
        self.handle_route(self._get)

    def do_POST(self):
        self.handle_route(self._post, read_body=True)

    def _get(self, parts, body):
        with closing(_connect(self.server.database)) as db:
            registry = LessonRegistry(db)
            if len(parts) == 2:
                resource, identity = parts
                if resource == 'drafts':
                    entries = _found(registry.load_draft(identity), 'unknown_draft')
                    return {'status': 'draft', 'draft_id': identity, 'rules': entries}
                if resource == 'editions':
                    return load_edition(registry, identity).as_payload()
                if resource == 'artifacts':
                    sections = SectionStore(db)
                    artifact = sections.get_artifact(identity)
                    if artifact is None:
                        artifact = _found(ClosingStore(db).get_artifact(identity), 'unknown_artifact')
                    return artifact
            if len(parts) >= 2 and parts[0] == 'rounds':
                round_id = require_id(parts[1], 'round_id')
                with self.server.coordinator.lock_for(round_id):
                    binding = load_round(registry, round_id)
                    return _RoundActions(db, binding, self.server.site,
                                         SectionStore(db)).get(parts[2:])
        raise ContractError('unknown_route', 'not_found')

    def _post(self, parts, body):
        with closing(_connect(self.server.database)) as db:
            registry = LessonRegistry(db)
            if parts in (('drafts',), ('editions',)):
                draft_id = require_id(body.get('draft_id'), 'draft_id')
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    if parts == ('drafts',):
                        return save_draft(registry, draft_id, body.get('rules'))
                    if 'rules' in body:
                        save_draft(registry, draft_id, body['rules'])
                    return publish(registry, draft_id).as_payload()
            if parts == ('rounds',):
                round_id = require_id(body.get('round_id'), 'round_id')
                edition_id = require_id(body.get('edition_id'), 'edition_id')
                with self.server.coordinator.lock_for(round_id), db:
                    db.execute('BEGIN IMMEDIATE')
                    binding = open_round(registry, round_id, edition_id)
                    return binding.as_payload(ClosingStore(db).is_closed(round_id))
            if len(parts) >= 3 and parts[0] == 'rounds':
                round_id = require_id(parts[1], 'round_id')
                with self.server.coordinator.lock_for(round_id):
                    binding = load_round(registry, round_id)
                    return _RoundActions(db, binding, self.server.site,
                                         SectionStore(db)).post(parts[2:], body)
        raise ContractError('unknown_route', 'not_found')


def serve_teacher(database, site_url, port=0):
    site = SiteClient(site_url)
    with closing(_connect(database)) as db:
        db.execute('PRAGMA journal_mode = WAL')
        LessonRegistry(db).initialize()
        EvidenceLedger(db).initialize()
        CueRequestStore(db).initialize()
        ClosingStore(db).initialize()
        SectionStore(db).initialize()
    server = ThreadingHTTPServer(('127.0.0.1', port), TeacherHandler)
    server.database = database
    server.site = site
    server.coordinator = _RoundCoordinator()
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the classroom teacher service on loopback')
    parser.add_argument('--db', required=True)
    parser.add_argument('--site', default='http://127.0.0.1:8071')
    parser.add_argument('--port', type=int, default=8070)
    args = parser.parse_args()
    with serve_teacher(args.db, args.site, args.port) as server:
        print(f'Teacher listening on http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
