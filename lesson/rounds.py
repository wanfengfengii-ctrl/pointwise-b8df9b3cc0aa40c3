from dataclasses import dataclass

from lesson.edition import Edition, load_edition
from lesson.rules import ContractError


@dataclass(frozen=True)
class RoundBinding:
    round_id: str
    edition: Edition

    def as_payload(self, closed):
        return {'status': 'round', 'round_id': self.round_id,
                'edition_id': self.edition.edition_id,
                'state': 'closed' if closed else 'open'}


def open_round(registry, round_id, edition_id):
    existing = registry.load_round(round_id)
    if existing is not None:
        if existing != edition_id:
            raise ContractError('round_edition_conflict', 'conflict')
        return load_round(registry, round_id)
    edition = load_edition(registry, edition_id)
    registry.bind_round(round_id, edition_id)
    return RoundBinding(round_id, edition)


def load_round(registry, round_id):
    edition_id = registry.load_round(round_id)
    if edition_id is None:
        raise ContractError('unknown_round', 'not_found')
    return RoundBinding(round_id, load_edition(registry, edition_id))
