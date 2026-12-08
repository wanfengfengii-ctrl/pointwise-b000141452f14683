"""Run the venue's two worked scenes over loopback HTTP."""

from tests import Exhibit, scenario


def main():
    examples = {'intro': ('E_A', {'A': 'E', 'B': 'W'}), 'outro': ('E_B', {'A': 'W', 'B': 'E'})}
    with Exhibit() as exhibit:
        exhibit.prepare()
        for scene_id in examples:
            exhibit.issue(scene_id)
            exhibit.deliver(scene_id)
        exhibit.stop('issuing')
        expected, observed, expected_archive, observed_archive = {}, {}, {}, {}
        for scene_id, (fragment_id, seats) in examples.items():
            east = exhibit.speak(scene_id, 'E', fragment_id)
            west = exhibit.speak(scene_id, 'W', 'W_AB')
            exhibit.receive(scene_id, east)
            pending = exhibit.seal(scene_id)
            if pending != {'status': 'pending', 'scene_id': scene_id, 'missing_seats': ['W']}:
                raise AssertionError(f'{scene_id} should wait for the west seat: {pending!r}')
            exhibit.receive(scene_id, west)
            sealed = exhibit.seal(scene_id)
            if sealed['status'] != 'sealed':
                raise AssertionError(f'{scene_id} did not seal: {sealed!r}')
            book = sealed['book']
            expected[scene_id] = seats
            observed[scene_id] = {item['obligation_id']: item['seat'] for item in book['assignments']}
            originals = {'E': east, 'W': west}
            expected_archive[scene_id] = {
                duty: {key: originals[seat][key] for key in ('seat', 'fragment_id', 'receipt_id')}
                for duty, seat in seats.items()
            }
            view = exhibit.request('archive', '/book/by-obligation', query={'book_id': book['book_id']})
            observed_archive[scene_id] = {
                duty: {key: entry[key] for key in ('seat', 'fragment_id', 'receipt_id')}
                for duty, entry in view['by_obligation'].items()
            }
            print(f'{scene_id} {book["book_id"]} {observed[scene_id]}')
        if observed != expected or observed_archive != expected_archive:
            raise AssertionError(f'archive did not retain the expected choices and first receipts: {observed_archive!r}')
        scenario('v7', {'intro': ['E_A', 'W_AB'], 'outro': ['E_B', 'W_AB'],
                        'issuer_online': 'issuing' in exhibit.services},
                 expected, observed, expected_archive, observed_archive,
                 ['app/performance/speaking.py', 'app/fulfillment/assignment.py', 'app/archive/by_obligation.py'],
                 'The east choice forces its duty. The west receipt must be linked to the other duty in the sealed book.')


if __name__ == '__main__':
    main()
