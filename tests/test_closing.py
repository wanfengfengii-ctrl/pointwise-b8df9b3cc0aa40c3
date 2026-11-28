from contextlib import closing
import sqlite3

from tests.support import HTTPCase


class ClosingTests(HTTPCase):
    def test_waits_for_lost_reply_then_seals_by_original_number(self):
        self.open_round()
        self.beat('h2', 'for-A')
        self.beat('h1', 'shared', 9)
        first = self.cue('qA', 'A')
        self.room.relay.interrupt('r', 'qB', 'after')
        self.cue('qB', 'B', http=202, status='pending')
        self.assertEqual([row['card_id'] for row in self.appearances()], ['A', 'B'])
        pending = self.close_round(http=202, status='pending')
        self.assertNotIn('artifact_id', pending)
        self.assertEqual(self.teacher('GET', '/rounds/r/closings/finish', http=202), pending)
        self.assertEqual(self.teacher('GET', '/artifacts/closing-r', http=404)['code'], 'unknown_artifact')
        self.room.reopen()
        self.assertEqual(self.close_round(http=202, status='pending'), pending)
        self.room.relay.allow_lookup('r', 'qB')
        archive = self.close_round()
        second = self.site('/rounds/r/attempts/qB')
        self.assertEqual(archive['rows'], [
            {'card_id': 'A', 'appearance_id': first['appearance_id'], 'beat_id': 'h2'},
            {'card_id': 'B', 'appearance_id': second['appearance_id'], 'beat_id': 'h1'},
        ])
        self.assertEqual(self.teacher('GET', '/rounds/r/closings/finish'), archive)
        self.assertEqual(self.teacher('GET', '/artifacts/closing-r'), archive)

    def test_infeasible_existing_snapshot_produces_no_artifact(self):
        self.open_round()
        original = self.beat('h1', 'shared')
        shown = self.cue('qA', 'A')
        # An inconsistent imported ledger exercises the known-conflict boundary.
        self.room.stop()
        with closing(sqlite3.connect(self.room.teacher_db)) as db, db:
            db.execute('UPDATE beats SET withdrawn_by = ? WHERE round_id = ? AND beat_id = ?',
                       ('legacy-correction', 'r', 'h1'))
        self.room.start()
        conflict = self.close_round(http=409, status='conflict')
        self.assertEqual(conflict['code'], 'infeasible_snapshot')
        self.assertNotIn('artifact_id', conflict)
        self.assertEqual(self.teacher('GET', '/rounds/r/closings/finish', http=409), conflict)
        self.assertEqual(self.teacher('GET', '/artifacts/closing-r', http=404)['code'], 'unknown_artifact')
        self.assertEqual(self.beat('h1', 'shared'), original)
        self.assertEqual(self.active_ids(), [])
        self.assertEqual(self.appearances(), [shown])
        self.assertEqual(self.teacher('GET', '/rounds/r')['state'], 'open')
        self.beat('replacement', 'for-A')
        self.assertEqual(self.close_round()['rows'], [{'card_id': 'A', 'appearance_id': shown['appearance_id'],
                                                       'beat_id': 'replacement'}])

    def test_actual_order_distinct_artifacts_and_closed_round_replay(self):
        rules = [{'card_id': 'A', 'beat_types': ['for-A']}, {'card_id': 'B', 'beat_types': ['shared']}]
        first_edition = self.open_round(rules=rules)
        beat_b = self.beat('hB', 'shared', 9)
        self.beat('hA', 'for-A', 1)
        first = self.cue('qB', 'B')
        second = self.cue('qA', 'A')
        archive = self.close_round()
        self.assertEqual(archive['edition_id'], first_edition['edition_id'])
        self.assertEqual(archive['rows'], [
            {'card_id': 'B', 'appearance_id': first['appearance_id'], 'beat_id': 'hB'},
            {'card_id': 'A', 'appearance_id': second['appearance_id'], 'beat_id': 'hA'},
        ])
        self.assertEqual(self.beat('new', 'shared', http=409)['code'], 'round_closed')
        self.assertEqual(self.beat('hB', 'shared', 9), beat_b)
        self.assertEqual(self.cue('fresh', 'B', http=409, status='conflict')['code'], 'round_closed')
        self.assertEqual(self.correction('new', 'hB', http=409, status='conflict')['code'], 'round_closed')
        self.assertEqual(self.close_round('other', http=409, status='conflict')['code'], 'round_closed')
        self.assertEqual(self.cue('qB', 'B'), first)
        self.assertEqual(self.appearances(), [first, second])
        other_edition = self.open_round('next', draft_id='afterwards')
        self.beat('hN', 'shared', round_id='next')
        later = self.cue('qA', 'A', round_id='next')
        other = self.close_round(round_id='next')
        self.assertNotEqual(other['artifact_id'], archive['artifact_id'])
        self.assertEqual(other['edition_id'], other_edition['edition_id'])
        self.assertNotEqual(other_edition['edition_id'], first_edition['edition_id'])
        self.assertEqual(other['rows'], [{'card_id': 'A', 'appearance_id': later['appearance_id'], 'beat_id': 'hN'}])
        self.room.reopen()
        self.assertEqual(self.close_round(), archive)
        self.assertEqual(self.teacher('GET', f"/artifacts/{archive['artifact_id']}"), archive)
        self.assertEqual(self.teacher('GET', f"/artifacts/{other['artifact_id']}"), other)
        self.assertEqual(self.teacher('GET', '/artifacts/unknown', http=404)['code'], 'unknown_artifact')
        self.assertEqual(self.teacher('GET', '/rounds/r')['state'], 'closed')
        self.assertEqual(self.cue('qA', 'A'), second)
        self.assertEqual(self.appearances(), [first, second])

    def test_empty_reconciled_round_seals_empty_rows(self):
        edition = self.open_round()
        archive = self.close_round()
        self.assertEqual(archive['edition_id'], edition['edition_id'])
        self.assertEqual(archive['rows'], [])
        self.assertEqual(self.appearances(), [])
        self.assertEqual(self.teacher('GET', '/artifacts/closing-r'), archive)
