from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.support import Classroom, call


def main():
    sample_path = Path(__file__).resolve().parent / 'samples' / 'sections.json'
    sample = json.loads(sample_path.read_text(encoding='utf-8'))
    with ExitStack() as resources:
        directory = resources.enter_context(TemporaryDirectory())
        room = Classroom(directory, relay=True).start()
        resources.callback(room.stop)

        def send(method, path, body=None, expected_http=200):
            code, result = call(room.teacher, method, path, body)
            if code != expected_http:
                raise AssertionError((method, path, expected_http, code, result))
            return result

        def mark(mark_id, expected_http=200):
            code, result = call(room.site, 'POST', f'{prefix}/marks', {'mark_id': mark_id})
            if code != expected_http:
                raise AssertionError((mark_id, expected_http, code, result))
            return result

        round_id = sample['round_id']
        send('POST', '/editions', {'draft_id': sample['draft_id'], 'rules': sample['rules']})
        edition = send('POST', '/editions', {'draft_id': sample['draft_id']})
        send('POST', '/rounds', {'round_id': round_id, 'edition_id': edition['edition_id']})
        prefix = f'/rounds/{round_id}'
        for beat in sample['beats']:
            send('POST', f'{prefix}/beats', beat)

        # A lights first; the tutor then commits the first on-site boundary before B appears.
        first = send('POST', f'{prefix}/shows', {'request_id': 'qA', 'card_id': 'A'})
        first_mark = mark('m1')
        assert first_mark == {'status': 'marked', 'round_id': round_id,
                              'mark_id': 'm1', 'cut': 1, 'ordinal': 1}, first_mark
        # Replaying the same mark number returns the original boundary.
        assert mark('m1') == first_mark

        # B's original delivery is bound but held outside the site, so its reply is lost.
        room.relay.interrupt(round_id, 'qB', 'before')
        pending_b = send('POST', f'{prefix}/shows', {'request_id': 'qB', 'card_id': 'B'},
                         expected_http=202)
        assert pending_b['status'] == 'pending', pending_b

        # Sealing keeps h1 for B's still-possible original delivery, fixing A onto h2.
        section = send('POST', f'{prefix}/sections', {'request_id': 's1', 'mark_id': 'm1'})
        assert section['status'] == 'sealed', section
        assert section['rows'] == [
            {'card_id': 'A', 'appearance_id': first['appearance_id'],
             'sequence': 1, 'beat_id': 'h2'}], section
        # The late original delivery is still allowed to light with its own authorization.
        code, delivered = room.relay.release(round_id, 'qB')
        assert code == 200 and delivered['sequence'] == 2, delivered
        second = send('POST', f'{prefix}/shows', {'request_id': 'qB', 'card_id': 'B'})
        assert second['appearance_id'] == delivered['appearance_id'], (second, delivered)
        # The sealed beat can no longer be withdrawn.
        refused = send('POST', f'{prefix}/corrections',
                       {'request_id': 'w2', 'beat_id': 'h2'}, expected_http=422)
        assert refused['status'] == 'rejected', refused

        # A second boundary follows the first; practice continues in the same round.
        second_mark = mark('m2')
        assert second_mark['cut'] == 2, second_mark

        # h3 does not make C feasible; the blocking rejection follows the original show contract.
        send('POST', f'{prefix}/beats', sample['later_beats'][0])
        preview = send('POST', f'{prefix}/preview', {'card_id': 'C'})
        assert not preview['feasible'], preview
        blocked = send('POST', f'{prefix}/shows', {'request_id': 'blocked-C', 'card_id': 'C'},
                       expected_http=409)
        assert blocked['status'] == 'terminated', blocked

        # h4 finally gives C an eligible beat.
        send('POST', f'{prefix}/beats', sample['later_beats'][1])
        last = send('POST', f'{prefix}/shows', {'request_id': 'qC', 'card_id': 'C'})

        # Closing keeps the sealed section fixed and attributes only the remaining appearances.
        archive = send('POST', f'{prefix}/closings', {'request_id': 'finish'})
        assert archive['section_artifact_ids'] == [section['artifact_id']], archive
        assert [row['beat_id'] for row in archive['rows']] == ['h2', 'h1', 'h4'], archive

        room.reopen()
        readback = send('GET', f"/artifacts/{archive['artifact_id']}")
        assert readback == archive, (readback, archive)
        section_readback = send('GET', f"/artifacts/{section['artifact_id']}")
        assert section_readback == section
        # Accepted section numbers still replay after the round is closed.
        assert send('POST', f'{prefix}/sections',
                    {'request_id': 's1', 'mark_id': 'm1'}) == section
        actual = [[row['card_id'], row['beat_id']] for row in readback['rows']]
        expected = [['A', 'h2'], ['B', 'h1'], ['C', 'h4']]
        assert actual == expected, actual
        print(json.dumps({'mark': first_mark, 'section': section_readback,
                          'correction': refused, 'closing': readback}, ensure_ascii=False))
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'sections.marks_and_seals', 'input': sample,
            'expected': ['h2', 'h1', 'h4'],
            'actual': [row['beat_id'] for row in readback['rows']],
            'downstream_expected': expected, 'downstream_actual': actual,
            'code_paths': ['display/marks.py', 'sections/seal.py', 'closing/archive.py'],
            'oracle': 'The boundary freezes A onto h2 so B keeps the only shared beat; later cards '
                      'use evidence outside the sealed section.'
        }, ensure_ascii=False))


if __name__ == '__main__':
    main()
