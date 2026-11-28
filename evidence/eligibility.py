from lesson.rules import types_for_card


def active_beats(ledger, round_id):
    return sorted(ledger.list_active(round_id), key=lambda beat: (beat.beat_number, beat.beat_id))


def without_beat(beats, beat_id):
    return [beat for beat in beats if beat.beat_id != beat_id]


def eligible_beats(rules, beats, card_id):
    allowed = set(types_for_card(rules, card_id))
    return [beat.beat_id for beat in beats if beat.beat_type in allowed]
