from lesson.edition import freeze_edition
from lesson.rules import ContractError, validate_rules


def save_draft(registry, draft_id, entries):
    if not isinstance(entries, list):
        raise ContractError('invalid_draft_entries', 'invalid')
    # Keep the ordered draft intact so publication can detect repeated card IDs.
    registry.save_draft(draft_id, entries)
    return {'status': 'saved', 'draft_id': draft_id, 'rules': entries}


def publish(registry, draft_id):
    entries = registry.load_draft(draft_id)
    if entries is None:
        raise ContractError('unknown_draft', 'not_found')
    return freeze_edition(registry, draft_id, validate_rules(entries))
