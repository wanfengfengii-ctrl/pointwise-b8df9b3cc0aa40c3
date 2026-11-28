from evidence.ledger import BeatRecord as BeatRecord
from lesson.rules import ContractError, allowed_beat_types, require_id


def register_beat(binding, ledger, body, closed):
    beat_id = require_id(body.get('beat_id'), 'beat_id')
    beat_type = require_id(body.get('beat_type'), 'beat_type')
    beat_number = body.get('beat_number')
    if type(beat_number) is not int:
        raise ContractError('invalid_beat_number', 'invalid')
    existing = ledger.get_beat(binding.round_id, beat_id)
    if existing is not None:
        if (existing.beat_type, existing.beat_number) != (beat_type, beat_number):
            raise ContractError('beat_parameter_conflict', 'conflict')
        return existing.registration()
    if closed:
        raise ContractError('round_closed', 'conflict')
    if beat_type not in allowed_beat_types(binding.edition.rules):
        raise ContractError('unknown_beat_type')
    record = BeatRecord(binding.round_id, beat_id, beat_type, beat_number)
    ledger.insert_beat(record)
    return record.registration()
