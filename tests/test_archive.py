import unittest

from app.performance.receipts import PerformanceReceipt, encode_return, receipt_identifier
from tests import Exhibit, sample_draft, scenario


def assignments_by_id(book):
    return {item['obligation_id']: item['seat'] for item in book['assignments']}


class ArchiveTests(unittest.TestCase):
    def test_one_seat_pending(self):
        with Exhibit() as exhibit:
            exhibit.prepare()
            exhibit.issue('one')
            exhibit.deliver('one')
            exhibit.stop('issuing')
            east = exhibit.speak('one', 'E', 'E_A')
            first = exhibit.receive('one', east)
            self.assertEqual(exhibit.receive('one', east), first)
            expected = {'status': 'pending', 'scene_id': 'one', 'missing_seats': ['W']}
            self.assertEqual(exhibit.seal('one'), expected)
            exhibit.request('archive', '/seal', query={'request_id': 'seal-one'}, status=404)
            exhibit.restart('archive')
            self.assertEqual(exhibit.seal('one'), expected)
            west = exhibit.speak('one', 'W', 'W_AB')
            exhibit.receive('one', west)
            sealed = exhibit.seal('one')
            self.assertEqual(sealed['status'], 'sealed')
            book = sealed['book']
            self.assertEqual(assignments_by_id(book), {'A': 'E', 'B': 'W'})
            self.assertEqual([item['receipt'] for item in book['performances']], [east, west])
            self.assertEqual(exhibit.request('archive', '/seal', query={'request_id': 'seal-one'}), sealed)
            self.assertEqual(exhibit.request('archive', '/book', query={'book_id': book['book_id']}), book)

    def test_wrong_scene_and_conflicting_return(self):
        with Exhibit() as exhibit:
            exhibit.prepare()
            for scene in ('first', 'other'):
                exhibit.issue(scene)
                exhibit.deliver(scene)
            exhibit.stop('issuing')
            misplaced = exhibit.speak('other', 'W', 'W_AB')
            actual = exhibit.speak('first', 'W', 'W_AB')
            self.assertEqual(exhibit.receive('first', misplaced, status=422)['error'], 'return_wrong_scene')
            self.assertEqual(exhibit.request('archive', '/received', query={'scene_id': 'first'})['received'], [])
            edited = {**actual, 'fragment_id': 'E_A'}
            self.assertEqual(exhibit.receive('first', edited, status=422)['error'], 'invalid_proof')
            v = {name: item for name, item in actual.items() if name != 'proof'}
            wrong_material = encode_return(PerformanceReceipt(**{**v, 'text': '其他素材'}), exhibit.key)
            self.assertEqual(exhibit.receive('first', wrong_material, status=422)['error'], 'return_material_mismatch')
            wrong_fragment = encode_return(PerformanceReceipt(**{**v, 'fragment_id': 'E_A'}), exhibit.key)
            self.assertEqual(exhibit.receive('first', wrong_fragment, status=422)['error'], 'return_fragment_not_authorized')
            accepted = exhibit.receive('first', actual)
            replacement_id = receipt_identifier('first', actual['issue_id'], 'W', 'other-number')
            alternate = PerformanceReceipt(**{**v, 'request_id': 'other-number', 'receipt_id': replacement_id})
            conflict = exhibit.receive('first', encode_return(alternate, exhibit.key), status=409)
            self.assertEqual(conflict['error'], 'seat_return_conflict')
            self.assertEqual(exhibit.request('archive', '/received', query={'scene_id': 'first'})['received'], [accepted])
            exhibit.receive('other', misplaced)
            self.assertEqual(exhibit.seal('first')['missing_seats'], ['E'])

    def test_actual_choice_changes_assignment(self):
        with Exhibit() as exhibit:
            exhibit.prepare()
            examples = [('intro', 'E_A', {'A': 'E', 'B': 'W'}), ('outro', 'E_B', {'A': 'W', 'B': 'E'})]
            for scene, _, _ in examples:
                exhibit.issue(scene)
                exhibit.deliver(scene)
            exhibit.stop('issuing')
            observations, expectations, actual_sources, expected_sources = {}, {}, {}, {}
            for scene, selection, expected in examples:
                east = exhibit.speak(scene, 'E', selection)
                west = exhibit.speak(scene, 'W', 'W_AB')
                for seat, original in (('W', west), ('E', east)):
                    replayed = exhibit.request(seat, '/receipt', query={'request_id': original['request_id']})
                    self.assertEqual(replayed, original)
                    self.assertEqual(exhibit.receive(scene, replayed)['receipt'], original)
                book = exhibit.seal(scene)['book']
                expectations[scene] = expected
                observations[scene] = assignments_by_id(book)
                self.assertEqual(observations[scene], expected)
                query = {'book_id': book['book_id']}
                view = exhibit.request('archive', '/book/by-obligation', query=query)['by_obligation']
                by_seat = exhibit.request('archive', '/book/by-seat', query=query)['by_seat']
                originals = {'E': east, 'W': west}
                for duty, seat in expected.items():
                    row = view[duty]
                    receipt = originals[seat]
                    self.assertEqual(row['receipt'], receipt)
                    self.assertEqual(row['receipt_id'], receipt['receipt_id'])
                    self.assertEqual(row['fragment_id'], receipt['fragment_id'])
                    self.assertEqual(by_seat[seat]['obligation_id'], duty)
                    self.assertEqual(by_seat[seat]['receipt'], receipt)
                expected_sources[scene] = {duty: originals[seat]['receipt_id'] for duty, seat in expected.items()}
                actual_sources[scene] = {duty: entry['receipt_id'] for duty, entry in view.items()}
            self.assertEqual(actual_sources, expected_sources)
            scenario('v7', {'intro': ['E_A', 'W_AB'], 'outro': ['E_B', 'W_AB'],
                            'issuer_online': 'issuing' in exhibit.services},
                     expectations, observations, expected_sources, actual_sources,
                     ['app/fulfillment/evidence.py', 'app/fulfillment/assignment.py', 'app/archive/close.py',
                      'app/archive/by_obligation.py'],
                     'A or B is forced by the east fragment. The other duty belongs to west. Source IDs come from seat receipts.')

    def test_sealed_book_reread(self):
        with Exhibit() as exhibit:
            draft = sample_draft()
            draft['obligations'].reverse()
            draft['choices']['E'] = ['W_AB']
            exhibit.prepare(draft)
            for scene in ('west-first', 'east-first'):
                exhibit.issue(scene)
                exhibit.deliver(scene)
            exhibits = {}
            expected = {'A': 'E', 'B': 'W'}
            for scene, order in (('west-first', ('W', 'E')), ('east-first', ('E', 'W'))):
                originals = {seat: exhibit.speak(scene, seat, 'W_AB') for seat in order}
                self.assertNotEqual(originals['E']['receipt_id'], originals['W']['receipt_id'])
                for seat in order:
                    exhibit.receive(scene, originals[seat])
                sealed = exhibit.seal(scene)
                book = sealed['book']
                self.assertEqual([item['obligation_id'] for item in book['assignments']], ['A', 'B'])
                self.assertEqual(assignments_by_id(book), expected)
                query = {'book_id': book['book_id']}
                by_seat = exhibit.request('archive', '/book/by-seat', query=query)
                by_obligation = exhibit.request('archive', '/book/by-obligation', query=query)
                for duty, seat in expected.items():
                    self.assertEqual(by_obligation['by_obligation'][duty]['receipt'], originals[seat])
                exhibits[scene] = (sealed, query, by_seat, by_obligation)
            changed = sample_draft('R2')
            next(item for item in changed['fragments'] if item['id'] == 'W_AB').update(
                text='修改后的同号材料。', qualifications=['A'])
            exhibit.prepare(changed)
            exhibit.restart('issuing')
            self.assertEqual(exhibit.request('issuing', '/draft', query={'revision_id': 'R2'}), changed)
            exhibit.stop('issuing')
            exhibit.restart('archive')
            for scene, (sealed, query, by_seat, by_obligation) in exhibits.items():
                self.assertEqual(exhibit.seal(scene), sealed)
                self.assertEqual(exhibit.request('archive', '/book', query=query), sealed['book'])
                self.assertEqual(exhibit.request('archive', '/book/by-seat', query=query), by_seat)
                self.assertEqual(exhibit.request('archive', '/book/by-obligation', query=query), by_obligation)
                self.assertEqual(exhibit.request('archive', '/seal', query={'request_id': f'seal-{scene}'}), sealed)
            changed_number = exhibit.seal('west-first', 'new-number', status=409)
            self.assertEqual(changed_number['error'], 'scene_already_sealed')
            changed_scene = exhibit.seal('east-first', 'seal-west-first', status=409)
            self.assertEqual(changed_scene['error'], 'seal_number_conflict')
            exhibit.request('archive', '/book', query={'book_id': 'missing'}, status=404)
