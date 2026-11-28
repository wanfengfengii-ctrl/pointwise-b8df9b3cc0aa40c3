from tests.support import HTTPCase, RULES


class LessonTests(HTTPCase):
    def test_frozen_rules_survive_draft_edit_and_restart(self):
        first = self.open_round()
        revised_rules = [{'card_id': 'A', 'beat_types': ['new-kind']}]
        self.draft(revised_rules)
        revised = self.edition()
        original = self.beat('h1', 'shared', 4)
        first_receipt = self.cue('qA', 'A')

        self.room.reopen()
        self.assertEqual(self.teacher('GET', '/drafts/practice')['rules'], revised_rules)
        self.assertEqual(self.teacher('GET', f"/editions/{first['edition_id']}"), first)
        self.assertEqual(first['rules'], RULES)
        self.assertEqual(self.teacher('GET', '/rounds/r')['edition_id'], first['edition_id'])
        self.assertEqual(self.beat('h1', 'shared', 4), original)
        self.assertEqual(self.beat('h2', 'shared', 5)['status'], 'registered')
        self.assertEqual(self.beat('invalid', 'new-kind', http=422)['code'], 'unknown_beat_type')
        self.assertEqual(self.cue('qA', 'A'), first_receipt)
        self.assertEqual(self.appearances(), [first_receipt])
        self.assertEqual(self.teacher('POST', '/rounds',
                                     {'round_id': 'r', 'edition_id': first['edition_id']})['state'], 'open')
        self.assertEqual(self.teacher('POST', '/rounds',
                                     {'round_id': 'r', 'edition_id': revised['edition_id']}, http=409)['code'],
                         'round_edition_conflict')
        self.assertEqual(self.teacher('POST', '/rounds',
                                     {'round_id': 'another', 'edition_id': 'missing'}, http=404)['code'],
                         'unknown_edition')

    def test_publish_rejects_duplicate_cards_before_indexing_and_empty_eligibility(self):
        self.draft()
        good = self.edition()
        duplicate = [{'card_id': 'A', 'beat_types': ['shared']},
                     {'card_id': 'A', 'beat_types': ['for-A']}]
        self.draft(duplicate)
        rejection = self.teacher('POST', '/editions', {'draft_id': 'practice'}, http=422)
        self.assertEqual(rejection, {'status': 'rejected', 'code': 'duplicate_card'})
        self.assertEqual(self.teacher('GET', '/drafts/practice')['rules'], duplicate)
        empty = [{'card_id': 'A', 'beat_types': []}]
        self.assertEqual(self.teacher('POST', '/editions', {'draft_id': 'practice', 'rules': empty}, http=422),
                         {'status': 'rejected', 'code': 'empty_eligibility'})
        self.assertEqual(self.teacher('GET', '/drafts/practice')['rules'], duplicate)
        self.assertEqual(self.teacher('GET', '/editions/edition-2', http=404)['code'], 'unknown_edition')
        self.assertEqual(self.teacher('POST', '/rounds',
                                     {'round_id': 'r', 'edition_id': good['edition_id']})['edition_id'],
                         good['edition_id'])
        self.assertEqual(self.beat('h1', 'shared')['status'], 'registered')
        self.assertEqual(self.cue('qB', 'B')['card_id'], 'B')
