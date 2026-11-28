from evidence.eligibility import active_beats, without_beat
from lesson.rules import ContractError
from rehearsal.assignment import find_assignment


def withdraw_beat(binding, ledger, request_id, beat_id, closed, observe):
    previous = ledger.get_correction(binding.round_id, request_id)
    if previous is not None:
        return resume_withdrawal(binding, ledger, previous, beat_id, closed, observe)
    identity = {'round_id': binding.round_id, 'request_id': request_id, 'beat_id': beat_id}
    return _decide(binding, ledger, identity, closed, observe)


def resume_withdrawal(binding, ledger, previous, beat_id, closed, observe):
    if previous['beat_id'] != beat_id:
        raise ContractError('correction_parameter_conflict', 'conflict')
    if previous['status'] != 'pending':
        return previous
    identity = {key: previous[key] for key in ('round_id', 'request_id', 'beat_id')}
    return _decide(binding, ledger, identity, closed, observe)


def _decide(binding, ledger, identity, closed, observe):
    if closed:
        raise ContractError('round_closed', 'conflict')
    round_id, beat_id = identity['round_id'], identity['beat_id']
    target = ledger.get_beat(round_id, beat_id)
    if target is not None and target.withdrawn_by is None:
        known_cards, possible_cards = observe()
    else:
        known_cards, possible_cards = (), ()
    rules = binding.edition.rules
    with ledger.db:
        ledger.db.execute('BEGIN IMMEDIATE')
        target = ledger.get_beat(round_id, beat_id)
        if target is None or target.withdrawn_by is not None:
            outcome = dict(identity, status='rejected', code='inactive_beat')
        else:
            remaining = without_beat(active_beats(ledger, round_id), beat_id)
            if find_assignment(rules, remaining, known_cards) is None:
                outcome = dict(identity, status='rejected', code='would_lose_evidence')
            elif find_assignment(rules, remaining, (*known_cards, *possible_cards)) is None:
                outcome = dict(identity, status='pending', code='awaiting_show_outcome')
            else:
                outcome = dict(identity, status='withdrawn', receipt_id=identity['request_id'])
                ledger.commit_withdrawal(outcome)
                return outcome
        ledger.save_correction_state(outcome)
        return outcome
