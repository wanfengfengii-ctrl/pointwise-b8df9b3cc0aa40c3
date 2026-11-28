from evidence.eligibility import active_beats
from lesson.rules import ContractError
from rehearsal.assignment import find_assignment
from rehearsal.dispatch import refresh_cue


def _save_pending(store, identity, code):
    pending = dict(identity, status='pending', code=code)
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        store.save_request(pending)
    return pending


def request_section(binding, store, ledger, cue_requests, site, request_id, mark_id):
    round_id = binding.round_id
    identity = {'round_id': round_id, 'request_id': request_id, 'mark_id': mark_id}
    previous = store.get_request(round_id, request_id)
    if previous is not None:
        if previous['mark_id'] != mark_id:
            raise ContractError('section_parameter_conflict', 'conflict')
        if previous['status'] == 'sealed':
            return previous
    if store.find_by_mark(round_id, mark_id) is not None:
        raise ContractError('mark_already_sealed', 'conflict')

    response = site.read_mark(round_id, mark_id)
    if response is None:
        return _save_pending(store, identity, 'awaiting_mark_verification')
    status, body = response
    if status == 404:
        raise ContractError('unknown_mark', 'not_found')
    if status != 200 or body.get('status') != 'marked':
        return _save_pending(store, identity, 'awaiting_mark_verification')
    cut, ordinal = body['cut'], body['ordinal']

    sealed_count = store.sealed_count(round_id)
    if ordinal != sealed_count + 1:
        # Earlier marks must be sealed first; the rejected request is not accepted yet.
        raise ContractError('section_out_of_order', 'conflict')

    appearances = site.read_appearances(round_id)
    possible_cards = []
    for cue in cue_requests.list_unresolved(round_id):
        result = refresh_cue(cue_requests, site, cue)
        if result['status'] == 'pending' and cue.may_light:
            possible_cards.append(cue.card_id)
    if appearances is None:
        return _save_pending(store, identity, 'awaiting_site_reconciliation')

    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        previous = store.get_request(round_id, request_id)
        if previous is not None and previous['status'] == 'sealed':
            if previous['mark_id'] != mark_id:
                raise ContractError('section_parameter_conflict', 'conflict')
            return previous
        if store.find_by_mark(round_id, mark_id) is not None:
            raise ContractError('mark_already_sealed', 'conflict')
        if store.sealed_count(round_id) != sealed_count:
            raise ContractError('section_out_of_order', 'conflict')

        prior_artifacts = store.list_artifacts(round_id)
        if len(prior_artifacts) != sealed_count:
            raise ContractError('section_out_of_order', 'conflict')
        prior_cut = prior_artifacts[-1]['cut'] if prior_artifacts else 0
        inside = [row for row in appearances if prior_cut < row['sequence'] <= cut]
        occupied_beats = store.occupied_beat_ids(round_id)
        occupied_cards = store.occupied_card_ids(round_id)
        available = [beat for beat in active_beats(ledger, round_id)
                     if beat.beat_id not in occupied_beats]
        # Every unsealed lit card and every card whose original delivery may still light
        # must keep a distinct eligible beat; none of them may lose its evidence to this seal.
        targets = []
        for row in inside:
            if row['card_id'] not in targets:
                targets.append(row['card_id'])
        for row in appearances:
            if row['sequence'] > cut and row['card_id'] not in occupied_cards \
                    and row['card_id'] not in targets:
                targets.append(row['card_id'])
        for card in possible_cards:
            if card not in occupied_cards and card not in targets:
                targets.append(card)
        assignment = find_assignment(binding.edition.rules, available, targets)
        if assignment is None:
            # A pending original delivery may still settle (light or terminate); give it time
            # when its outcome could change feasibility, otherwise the snapshot is deterministically short.
            uncertain = possible_cards or cue_requests.list_unresolved(round_id)
            if uncertain:
                pending = dict(identity, status='pending', code='awaiting_show_outcome')
                store.save_request(pending)
                return pending
            conflict = dict(identity, status='conflict', code='infeasible_snapshot')
            store.save_request(conflict)
            return conflict

        rows = [{'card_id': row['card_id'], 'appearance_id': row['appearance_id'],
                 'sequence': row['sequence'], 'beat_id': assignment[row['card_id']]}
                for row in inside]
        outcome = dict(identity, status='sealed', artifact_id=f'section-{round_id}-{ordinal}',
                       cut=cut, rows=rows)
        store.seal(outcome, ordinal)
        return outcome
