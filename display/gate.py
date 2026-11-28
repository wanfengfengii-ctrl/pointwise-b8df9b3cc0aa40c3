from display.renderer import render_appearance
from evidence.beats import BeatRecord
from lesson.rules import ContractError, allowed_beat_types, require_id, types_for_card, validate_rules
from rehearsal.assignment import find_assignment


def _authorization(round_id, authorization):
    if not isinstance(authorization, dict) or not isinstance(authorization.get('beats'), list):
        raise ContractError('invalid_authorization', 'invalid')
    rules = validate_rules(authorization.get('rules'))
    beats = []
    seen = set()
    allowed = allowed_beat_types(rules)
    for raw in authorization['beats']:
        if not isinstance(raw, dict) or raw.get('round_id') != round_id:
            raise ContractError('invalid_authorization_beat', 'invalid')
        beat_id = require_id(raw.get('beat_id'), 'beat_id')
        kind = require_id(raw.get('beat_type'), 'beat_type')
        number = raw.get('beat_number')
        if beat_id in seen or type(number) is not int or kind not in allowed or raw.get('withdrawn_by') is not None:
            raise ContractError('invalid_authorization_beat', 'invalid')
        seen.add(beat_id)
        beats.append(BeatRecord(round_id, beat_id, kind, number))
    return rules, beats


def show(attempts, journal, round_id, request_id, card_id, authorization):
    with attempts.db:
        attempts.db.execute('BEGIN IMMEDIATE')
        previous = attempts.accept_attempt(round_id, request_id, card_id)
        if previous is not None and previous['status'] != 'pending':
            return previous
        rules, beats = _authorization(round_id, authorization)
        types_for_card(rules, card_id)
        appearance = journal.find_by_card(round_id, card_id)
        if appearance is None:
            cards = [row.card_id for row in journal.list_by_sequence(round_id)]
            if find_assignment(rules, beats, [*cards, card_id]) is None:
                return attempts.mark_terminated(round_id, request_id, card_id, 'insufficient_evidence')
            appearance = journal.append(round_id, request_id, card_id)
        return attempts.mark_lit(render_appearance(appearance, request_id))


def lookup(attempts, round_id, request_id):
    result = attempts.get_attempt(round_id, request_id)
    if result is None:
        raise ContractError('unknown_site_attempt', 'not_found')
    return result


def resolve_attempt(attempts, round_id, request_id, card_id):
    with attempts.db:
        attempts.db.execute('BEGIN IMMEDIATE')
        previous = attempts.accept_attempt(round_id, request_id, card_id)
        if previous is not None and previous['status'] != 'pending':
            return previous
        # The same transaction as show wins the right to finish this identity.
        return attempts.mark_terminated(round_id, request_id, card_id, 'ended_before_show')
