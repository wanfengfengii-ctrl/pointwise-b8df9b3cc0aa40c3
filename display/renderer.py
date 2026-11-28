def render_appearance(appearance, request_id=None):
    return {'status': 'shown', 'round_id': appearance.round_id,
            'request_id': appearance.request_id if request_id is None else request_id,
            'first_request_id': appearance.request_id, 'card_id': appearance.card_id,
            'appearance_id': appearance.appearance_id, 'sequence': appearance.sequence}


def render_round(journal, round_id):
    return {'status': 'appearances', 'round_id': round_id,
            'rows': [render_appearance(row) for row in journal.list_by_sequence(round_id)]}


def render_mark(mark):
    return {'status': 'marked', 'round_id': mark.round_id, 'mark_id': mark.mark_id, 'cut': mark.cut,
            'ordinal': mark.ordinal}
