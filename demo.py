from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.support import Classroom, call


def main():
    sample_path = Path(__file__).resolve().parent / 'samples' / 'saturday.json'
    sample = json.loads(sample_path.read_text(encoding='utf-8'))
    with ExitStack() as resources:
        directory = resources.enter_context(TemporaryDirectory())
        room = Classroom(directory).start()
        resources.callback(room.stop)

        def send(method, path, body=None, expected_http=200):
            code, result = call(room.teacher, method, path, body)
            if code != expected_http:
                raise AssertionError((method, path, expected_http, code, result))
            return result

        draft_id = sample['draft_id']
        send('POST', '/drafts', {'draft_id': draft_id, 'rules': sample['rules']})
        edition = send('POST', '/editions', {'draft_id': draft_id})
        round_id = sample['round_id']
        send('POST', '/rounds', {'round_id': round_id, 'edition_id': edition['edition_id']})
        prefix = f'/rounds/{round_id}'
        for beat in sample['beats']:
            send('POST', f'{prefix}/beats', beat)
        preview = send('POST', f'{prefix}/preview', {'card_id': 'A'})
        assert preview['assignment'] == {'A': 'h1'}, preview
        receipts = [send('POST', f'{prefix}/shows', cue) for cue in sample['shows']]
        _, actual_log = call(room.site, 'GET', f'{prefix}/appearances')
        assert actual_log['rows'] == receipts, actual_log
        refused = send('POST', f'{prefix}/corrections', {'request_id': 'w2', 'beat_id': 'h2'}, 422)
        assert refused['code'] == 'would_lose_evidence', refused
        withdrawn = send('POST', f'{prefix}/corrections', {'request_id': 'w3', 'beat_id': 'h3'})
        assert withdrawn['status'] == 'withdrawn', withdrawn
        archive = send('POST', f'{prefix}/closings', {'request_id': 'finish'})
        room.reopen()
        readback = send('GET', f"/artifacts/{archive['artifact_id']}")
        assert readback == archive, (readback, archive)
        expected = [['A', 'h2'], ['B', 'h1']]
        actual = [[row['card_id'], row['beat_id']] for row in readback['rows']]
        assert actual == expected, actual
        assert [row['appearance_id'] for row in readback['rows']] == [row['appearance_id'] for row in receipts]
        actual_cards = [row['card_id'] for row in actual_log['rows']]
        assert actual_cards == ['A', 'B'], actual_cards
        print(json.dumps({'preview': preview, 'appearances': actual_log['rows'], 'correction': withdrawn,
                          'closing': readback}, ensure_ascii=False))
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'V5.rematch', 'input': sample, 'expected': ['A', 'B'], 'actual': actual_cards,
            'downstream_expected': expected, 'downstream_actual': actual,
            'code_paths': ['rehearsal/assignment.py', 'display/gate.py', 'closing/attribution.py'],
            'oracle': 'Only A can use h2 and only h1 can support B. Both cards appear in request order.'
        }, ensure_ascii=False))


if __name__ == '__main__':
    main()
