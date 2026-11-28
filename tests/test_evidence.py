import json

from tests.support import HTTPCase


class EvidenceTests(HTTPCase):
    def test_distinct_same_beat_origins_and_integer_domain(self):
        self.open_round()
        first = self.beat('h1', 'shared', 4)
        second = self.beat('h4', 'shared', 4)
        self.assertEqual((first['beat_id'], second['beat_id']), ('h1', 'h4'))
        for kind, number in [('for-A', 4), ('shared', 5)]:
            self.assertEqual(self.beat('h1', kind, number, http=409)['code'], 'beat_parameter_conflict')
        for number in [True, 4.0, None]:
            with self.subTest(number=number):
                self.assertEqual(self.beat('invalid', 'shared', number, http=400)['code'], 'invalid_beat_number')
        missing = self.teacher('POST', '/rounds/r/beats', {'beat_id': 'missing', 'beat_type': 'shared'}, http=400)
        self.assertEqual(missing['code'], 'invalid_beat_number')
        self.assertEqual(self.beat('bad-type', 'unlisted', http=422)['code'], 'unknown_beat_type')
        self.assertEqual(self.active_ids(), ['h1', 'h4'])
        self.room.reopen()
        self.assertEqual(self.beat('h1', 'shared', 4), first)
        self.assertEqual(self.beat('h4', 'shared', 4), second)
        self.cue('qA', 'A')
        self.cue('qB', 'B')
        self.assertEqual({row['beat_id'] for row in self.close_round()['rows']}, {'h1', 'h4'})

    def test_withdrawal_rejects_sole_evidence_and_preserves_origins(self):
        self.open_round()
        self.beat('h1', 'shared')
        extra = self.beat('h3', 'for-C')
        shown = self.cue('qA', 'A')
        refused = self.correction('w1', 'h1', http=422, status='rejected')
        self.assertEqual(refused['code'], 'would_lose_evidence')
        self.assertNotIn('receipt_id', refused)
        self.assertEqual(self.active_ids(), ['h1', 'h3'])
        self.assertEqual(self.appearances(), [shown])
        withdrawn = self.correction('w3', 'h3')
        self.room.reopen()
        self.assertEqual(self.correction('w3', 'h3'), withdrawn)
        self.assertEqual(self.correction('w1', 'h1', http=422, status='rejected'), refused)
        self.assertEqual(self.correction('w3', 'h1', http=409, status='conflict')['code'],
                         'correction_parameter_conflict')
        self.assertEqual(self.correction('other', 'h3', http=422, status='rejected')['code'], 'inactive_beat')
        self.assertEqual(self.beat('h3', 'for-C'), extra)
        self.assertEqual(self.active_ids(), ['h1'])
        self.assertEqual(self.beats()[-1]['withdrawn_by'], 'w3')
        self.assertEqual(self.teacher('GET', '/rounds/r/corrections/w3'), withdrawn)

    def _prepare_delayed_b(self, when):
        self.open_round()
        self.beat('h2', 'for-A')
        first = self.cue('qA', 'A')
        self.beat('h1', 'shared')
        self.beat('h3', 'for-C')
        self.room.relay.interrupt('r', 'qB', when)
        pending = self.cue('qB', 'B', http=202, status='pending')
        self.assertNotIn('appearance_id', pending)
        return first

    def test_committed_show_with_lost_reply_keeps_its_evidence(self):
        first = self._prepare_delayed_b('after')
        actual_rows = self.appearances()
        self.assertEqual([row['card_id'] for row in actual_rows], ['A', 'B'])
        self.assertEqual(actual_rows[0], first)
        paused = self.correction('w2', 'h2', http=202, status='pending')
        self.assertNotIn('receipt_id', paused)
        self.assertEqual(self.teacher('GET', '/rounds/r/corrections/w2', http=202), paused)
        self.assertEqual(self.active_ids(), ['h1', 'h2', 'h3'])
        self.assertEqual(self.correction('w3', 'h3')['status'], 'withdrawn')
        self.room.reopen()
        self.assertEqual(self.teacher('GET', '/rounds/r/shows/qB', http=202)['status'], 'pending')
        self.room.relay.allow_lookup('r', 'qB')
        self.assertEqual(self.teacher('GET', '/rounds/r/shows/qB'), actual_rows[1])
        refused = self.correction('w2', 'h2', http=422, status='rejected')
        self.assertEqual(refused['code'], 'would_lose_evidence')
        self.assertEqual(self.active_ids(), ['h1', 'h2'])
        self.assertEqual(self.appearances(), actual_rows)
        artifact = self.close_round()
        actual = [[row['card_id'], row['beat_id']] for row in artifact['rows']]
        expected = [['A', 'h2'], ['B', 'h1']]
        self.assertEqual(actual, expected)
        self.assertEqual([row['appearance_id'] for row in artifact['rows']],
                         [row['appearance_id'] for row in actual_rows])
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'V6.lost_reply', 'input': {'beats': {'h1': 'shared', 'h2': 'for-A', 'h3': 'for-C'},
                                                  'lost_show': 'qB', 'withdraw': 'h2'},
            'expected': ['pending', 'rejected'], 'actual': [paused['status'], refused['status']],
            'downstream_expected': expected, 'downstream_actual': actual,
            'code_paths': ['evidence/corrections.py', 'display/gate.py', 'closing/archive.py'],
            'oracle': 'B accepts only h1, so a still-possible B makes h2 necessary for A.'
        }))

    def test_unseen_delivery_cannot_light_after_termination_and_withdrawal(self):
        first = self._prepare_delayed_b('before')
        self.assertEqual(self.site('/rounds/r/attempts/qB', http=404)['code'], 'unknown_site_attempt')
        self.room.relay.allow_lookup('r', 'qB')
        self.assertEqual(self.teacher('GET', '/rounds/r/shows/qB', http=202)['status'], 'pending')
        pending = self.correction('w2', 'h2', http=202, status='pending')
        self.assertNotIn('receipt_id', pending)
        self.assertEqual(self.active_ids(), ['h1', 'h2', 'h3'])
        self.correction('w3', 'h3')
        self.room.reopen()
        ended = self.teacher('POST', '/rounds/r/shows/qB/resolve', {}, http=409, status='terminated')
        self.assertEqual(ended['code'], 'ended_before_show')
        receipt = self.correction('w2', 'h2')
        self.assertEqual(self.active_ids(), ['h1'])
        self.assertEqual(self.room.relay.release('r', 'qB'), (409, ended))
        self.assertEqual(self.appearances(), [first])
        self.assertEqual(self.cue('qB', 'B', http=409, status='terminated'), ended)
        self.assertEqual(self.correction('w2', 'h2'), receipt)
        self.assertEqual(self.close_round()['rows'], [{'card_id': 'A', 'appearance_id': first['appearance_id'],
                                                       'beat_id': 'h1'}])
