import unittest

from tests import Exhibit, scenario, with_same_text_outside_ticket


class PerformanceTests(unittest.TestCase):
    def test_offline_speaking(self):
        with Exhibit() as exhibit:
            exhibit.prepare()
            exhibit.issue('s1')
            originals = {seat: exhibit.ticket('s1', seat) for seat in ('E', 'W')}
            exhibit.deliver('s1')
            exhibit.stop('issuing')
            self.assertNotIn('issuing', exhibit.services)
            east, west = exhibit.speak('s1', 'E', 'E_A'), exhibit.speak('s1', 'W', 'W_AB')
            selected = {'E': east['fragment_id'], 'W': west['fragment_id']}
            self.assertEqual(selected, {'E': 'E_A', 'W': 'W_AB'})
            actual_qualifications = {}
            for seat, receipt in (('E', east), ('W', west)):
                material = next(item for item in originals[seat]['fragments'] if item['id'] == receipt['fragment_id'])
                self.assertEqual((receipt['text'], receipt['audio']), (material['text'], material['audio']))
                looked_up = exhibit.request(seat, '/receipt', query={'request_id': receipt['request_id']})
                self.assertEqual(looked_up, receipt)
                received = exhibit.receive('s1', looked_up)
                self.assertEqual(received['receipt'], receipt)
                actual_qualifications[seat] = received['qualifications']
            qualifications = {'E': ['A'], 'W': ['A', 'B']}
            self.assertEqual(actual_qualifications, qualifications)
            scenario('v3', {'scene_id': 's1', 'issuer_online': 'issuing' in exhibit.services,
                            'selected': ['E_A', 'W_AB']},
                     {'E': 'E_A', 'W': 'W_AB'}, selected, qualifications, actual_qualifications,
                     ['app/performance/speaking.py', 'app/performance/receipts.py', 'app/fulfillment/evidence.py'],
                     'Read each actual ID and compare the original receipt and qualifications with the frozen draft.')

    def test_same_text_wrong_fragment(self):
        with Exhibit() as exhibit:
            draft = with_same_text_outside_ticket()
            originals = {item['id']: item for item in draft['fragments']}
            self.assertEqual(originals['E_A']['text'], originals['E_A_COPY']['text'])
            self.assertEqual(originals['E_A']['audio'], originals['E_A_COPY']['audio'])
            exhibit.prepare(draft)
            exhibit.issue('s1')
            exhibit.deliver('s1')
            refused = exhibit.speak('s1', 'E', 'E_A_COPY', status=422)
            self.assertEqual(refused['error'], 'fragment_not_on_ticket')
            missed = exhibit.request('E', '/receipt', query={'request_id': 's1-E'}, status=404)
            self.assertEqual(missed['error'], 'receipt_not_found')
            original = exhibit.speak('s1', 'E', 'E_A')
            self.assertEqual(exhibit.receive('s1', original)['receipt']['fragment_id'], 'E_A')

    def test_wrong_seat_and_wrong_ticket_scene(self):
        with Exhibit() as exhibit:
            exhibit.prepare()
            exhibit.issue('s1')
            west = exhibit.ticket('s1', 'W')
            denied_seat = exhibit.request('E', '/accept', body={'scene_id': 's1', 'ticket': west}, status=422)
            self.assertEqual(denied_seat['error'], 'ticket_context_mismatch')
            denied_scene = exhibit.request('W', '/accept', body={'scene_id': 's2', 'ticket': west}, status=422)
            self.assertEqual(denied_scene['error'], 'ticket_context_mismatch')
            forged = {**west, 'seat': 'E'}
            denied_proof = exhibit.request('E', '/accept', body={'scene_id': 's1', 'ticket': forged}, status=422)
            self.assertEqual(denied_proof['error'], 'invalid_proof')
            exhibit.request('E', '/held', query={'scene_id': 's1'}, status=404)
            exhibit.request('W', '/held', query={'scene_id': 's2'}, status=404)
            exhibit.deliver('s1')
            request = {'scene_id': 's1', 'seat': 'W', 'fragment_id': 'E_A', 'request_id': 'bad-seat'}
            denied = exhibit.request('E', '/speak', body=request, status=422)
            self.assertEqual(denied['error'], 'wrong_seat')
            exhibit.request('E', '/receipt', query={'request_id': 'bad-seat'}, status=404)
            self.assertEqual(exhibit.speak('s1', 'E', 'E_A')['seat'], 'E')

    def test_reopen_retry(self):
        with Exhibit() as exhibit:
            exhibit.prepare()
            exhibit.issue('s1')
            exhibit.issue('s2')
            exhibit.deliver('s1')
            exhibit.deliver('s2')
            exhibit.stop('issuing')
            original = exhibit.speak('s1', 'E', 'E_A', 'first')
            exhibit.restart('E')
            self.assertEqual(exhibit.speak('s1', 'E', 'E_A', 'first'), original)
            changed = exhibit.speak('s1', 'E', 'E_B', 'first', status=409)
            self.assertEqual(changed['error'], 'speaking_number_conflict')
            changed_scene = exhibit.speak('s2', 'E', 'E_A', 'first', status=409)
            self.assertEqual(changed_scene['error'], 'speaking_number_conflict')
            different = exhibit.speak('s1', 'E', 'E_A', 'second', status=409)
            self.assertEqual(different['error'], 'seat_already_spoken')
            exhibit.request('E', '/receipt', query={'request_id': 'second'}, status=404)
            self.assertEqual(exhibit.request('E', '/receipt', query={'request_id': 'first'}), original)
            self.assertEqual(exhibit.receive('s1', original)['receipt'], original)
            self.assertEqual(len(exhibit.request('archive', '/received', query={'scene_id': 's1'})['received']), 1)
            self.assertEqual(exhibit.speak('s2', 'E', 'E_B', 'other-scene')['fragment_id'], 'E_B')
