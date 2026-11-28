from tests.support import HTTPCase


class ShowTests(HTTPCase):
    def test_preview_pure_and_first_receipt_replays(self):
        self.open_round()
        self.beat('h1', 'shared')
        before = self.site('/rounds/r/attempts')
        for _ in range(2):
            sample = self.teacher('POST', '/rounds/r/preview', {'card_id': 'A'})
            self.assertEqual(sample['assignment'], {'A': 'h1'})
            self.assertTrue(sample['feasible'])
        impossible = self.teacher('POST', '/rounds/r/preview', {'card_id': 'C'})
        self.assertFalse(impossible['feasible'])
        self.assertIsNone(impossible['assignment'])
        self.assertEqual(self.teacher('POST', '/rounds/r/preview', {'card_id': 'unknown'}, http=404)['code'],
                         'unknown_card')
        self.assertEqual(self.teacher('GET', '/rounds/r/shows')['rows'], [])
        self.assertEqual(self.site('/rounds/r/attempts'), before)
        self.assertEqual(self.appearances(), [])
        shown = self.cue('qA', 'A')
        self.assertEqual(self.cue('qA', 'A'), shown)
        alias = self.cue('again', 'A')
        self.assertEqual(alias['appearance_id'], shown['appearance_id'])
        self.assertEqual(alias['first_request_id'], 'qA')
        self.assertEqual(alias['request_id'], 'again')
        self.assertEqual(self.teacher('GET', '/rounds/r/shows/again'), alias)
        self.assertEqual(self.site('/rounds/r/attempts/qA'), shown)
        self.assertEqual(self.appearances(), [shown])
        self.assertEqual(self.teacher('GET', '/rounds/r/shows/missing', http=404)['code'], 'unknown_show_request')
        self.assertEqual(self.site('/rounds/r/attempts/missing', http=404)['code'], 'unknown_site_attempt')
        self.room.reopen()
        self.assertEqual(self.cue('qA', 'A'), shown)
        self.assertEqual(self.cue('again', 'A'), alias)
        self.assertEqual(self.cue('qA', 'B', http=409, status='conflict')['code'], 'show_parameter_conflict')
        self.assertEqual(self.room.relay.replay('r', 'qA', card_id='B'),
                         (409, {'status': 'conflict', 'code': 'show_parameter_conflict'}))
        self.assertEqual(self.room.relay.replay('r', 'qA'), (200, shown))
        self.assertEqual(self.site('/rounds/r/attempts/qA'), shown)
        self.assertEqual(self.appearances(), [shown])

    def test_two_cards_cannot_share_one_beat(self):
        self.open_round()
        self.beat('h1', 'shared')
        first = self.cue('qA', 'A')
        sample = self.teacher('POST', '/rounds/r/preview', {'card_id': 'B'})
        self.assertFalse(sample['feasible'])
        blocked = self.cue('qB', 'B', http=409, status='terminated')
        self.assertEqual(blocked['code'], 'insufficient_evidence')
        self.assertNotIn('appearance_id', blocked)
        self.assertEqual(self.site('/rounds/r/attempts/qB', http=409), blocked)
        self.assertEqual(self.teacher('GET', '/rounds/r/shows/qB', http=409), blocked)
        self.assertEqual(self.cue('qA', 'A'), first)
        self.assertEqual(self.appearances(), [first])
        self.assertEqual(self.close_round()['rows'][0]['beat_id'], 'h1')

    def test_rematch_after_lost_first_reply(self):
        self.open_round()
        self.beat('h1', 'shared')
        self.beat('h2', 'for-A')
        self.assertEqual(self.teacher('POST', '/rounds/r/preview', {'card_id': 'A'})['assignment'], {'A': 'h1'})
        self.room.relay.interrupt('r', 'qA', 'after')
        self.cue('qA', 'A', http=202, status='pending')
        first, = self.appearances()
        self.assertEqual(self.cue('qB', 'B', http=409, status='conflict')['code'], 'show_in_progress')
        self.room.relay.allow_lookup('r', 'qA')
        second = self.cue('qB', 'B')
        self.assertEqual(self.cue('qA', 'A'), first)
        self.assertEqual(self.appearances(), [first, second])
        self.assertEqual(self.close_round()['rows'], [
            {'card_id': 'A', 'appearance_id': first['appearance_id'], 'beat_id': 'h2'},
            {'card_id': 'B', 'appearance_id': second['appearance_id'], 'beat_id': 'h1'},
        ])

    def test_same_pending_request_resumes_after_reopen(self):
        self.open_round()
        self.beat('h1', 'shared')
        self.room.relay.interrupt('r', 'qA', 'before')
        self.cue('qA', 'A', http=202, status='pending')
        self.assertEqual(self.appearances(), [])
        self.room.reopen()
        self.assertEqual(self.cue('qA', 'B', http=409, status='conflict')['code'], 'show_parameter_conflict')
        receipt = self.cue('qA', 'A')
        self.assertEqual(self.room.relay.release('r', 'qA'), (200, receipt))
        self.assertEqual(self.appearances(), [receipt])
