from dataclasses import dataclass

from lesson.rules import CardRule, ContractError, validate_rules


@dataclass(frozen=True)
class Edition:
    edition_id: str
    draft_id: str
    rules: tuple[CardRule, ...]

    def rules_payload(self):
        return [rule.as_payload() for rule in self.rules]

    def as_payload(self):
        return {'status': 'published', 'edition_id': self.edition_id,
                'draft_id': self.draft_id, 'rules': self.rules_payload()}


def freeze_edition(registry, draft_id, rules):
    edition_id = registry.insert_edition(draft_id, [rule.as_payload() for rule in rules])
    return Edition(edition_id, draft_id, tuple(rules))


def load_edition(registry, edition_id):
    stored = registry.load_edition(edition_id)
    if stored is None:
        raise ContractError('unknown_edition', 'not_found')
    draft_id, entries = stored
    return Edition(edition_id, draft_id, validate_rules(entries))
