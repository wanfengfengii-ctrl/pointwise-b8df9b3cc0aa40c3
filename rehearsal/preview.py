from evidence.eligibility import active_beats
from lesson.rules import types_for_card
from rehearsal.assignment import find_assignment


def preview(binding, ledger, requests, card_id):
    rules = binding.edition.rules
    types_for_card(rules, card_id)
    round_id = binding.round_id
    confirmed = requests.confirmed_cards(round_id)
    pending = requests.list_unresolved(round_id)
    assignment = find_assignment(rules, active_beats(ledger, round_id), [*confirmed, card_id])
    return {'status': 'preview', 'round_id': round_id, 'card_id': card_id,
            'feasible': assignment is not None, 'assignment': assignment,
            'pending_request_id': pending[0].request_id if pending else None}
