from evidence.eligibility import active_beats
from lesson.rules import types_for_card
from rehearsal.assignment import find_assignment


def preview(binding, ledger, requests, card_id, sections=None):
    rules = binding.edition.rules
    types_for_card(rules, card_id)
    round_id = binding.round_id
    confirmed = requests.confirmed_cards(round_id)
    pending = requests.list_unresolved(round_id)
    beats = active_beats(ledger, round_id)
    if sections is not None:
        occupied_beats = sections.occupied_beat_ids(round_id)
        occupied_cards = sections.occupied_card_ids(round_id)
        beats = [beat for beat in beats if beat.beat_id not in occupied_beats]
        confirmed = [card for card in confirmed if card not in occupied_cards]
    assignment = find_assignment(rules, beats, [*confirmed, card_id])
    return {'status': 'preview', 'round_id': round_id, 'card_id': card_id,
            'feasible': assignment is not None, 'assignment': assignment,
            'pending_request_id': pending[0].request_id if pending else None}
