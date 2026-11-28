from rehearsal.assignment import find_assignment


def attribute_appearances(rules, beats, appearances):
    assignment = find_assignment(rules, beats, [appearance['card_id'] for appearance in appearances])
    if assignment is None:
        return None
    return [{'card_id': appearance['card_id'], 'appearance_id': appearance['appearance_id'],
             'beat_id': assignment[appearance['card_id']]}
            for appearance in appearances]
