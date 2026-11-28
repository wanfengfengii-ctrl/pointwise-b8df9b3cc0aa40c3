from dataclasses import dataclass


class ContractError(Exception):
    def __init__(self, code, status='rejected'):
        super().__init__(code)
        self.result = {'status': status, 'code': code}


def require_id(value, field):
    if (not isinstance(value, str) or not 1 <= len(value) <= 128
            or not all(character.isalnum() or character in '_-' for character in value)):
        raise ContractError(f'invalid_{field}', 'invalid')
    return value


@dataclass(frozen=True)
class CardRule:
    card_id: str
    beat_types: tuple[str, ...]

    def as_payload(self):
        return {'card_id': self.card_id, 'beat_types': list(self.beat_types)}


def validate_rules(entries):
    if not isinstance(entries, list) or not entries:
        raise ContractError('empty_or_invalid_card_list')
    rules = []
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ContractError('invalid_card_rule')
        card_id = require_id(entry.get('card_id'), 'card_id')
        if card_id in seen:
            raise ContractError('duplicate_card')
        beat_types = entry.get('beat_types')
        if not isinstance(beat_types, list) or not beat_types:
            raise ContractError('empty_eligibility')
        normalized = tuple(dict.fromkeys(require_id(kind, 'beat_type') for kind in beat_types))
        seen.add(card_id)
        rules.append(CardRule(card_id, normalized))
    return tuple(rules)


def types_for_card(rules, card_id):
    for rule in rules:
        if rule.card_id == card_id:
            return rule.beat_types
    raise ContractError('unknown_card', 'not_found')


def allowed_beat_types(rules):
    return {kind for rule in rules for kind in rule.beat_types}
