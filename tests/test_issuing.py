from copy import deepcopy
import unittest

from app.service import database
from tests import Exhibit, only_intro, sample_draft, scenario


class IssuingTests(unittest.TestCase):
    def test_issue_all_choices(self):
        with Exhibit() as exhibit:
            draft = sample_draft()
            exhibit.prepare(draft)
            preview = exhibit.request('issuing', '/preview', body={'revision_id': 'R1'})
            self.assertEqual(preview, {'revision_id': 'R1', 'issuable': True, 'reason': None})
            issued = exhibit.issue('spring')
            self.assertEqual(exhibit.issue('spring'), issued)
            expected_ids = {'E': ['E_B', 'E_A'], 'W': ['W_AB']}
            issued_ids = {}
            for seat, expected in expected_ids.items():
                ticket = exhibit.ticket('spring', seat)
                self.assertEqual(ticket, issued['tickets'][seat])
                self.assertEqual((ticket['scene_id'], ticket['seat'], ticket['revision_id']), ('spring', seat, 'R1'))
                issued_ids[seat] = [fragment['id'] for fragment in ticket['fragments']]
                self.assertEqual(issued_ids[seat], expected)
            conflict = exhibit.issue('another', issue_id='issue-spring', status=409)
            self.assertEqual(conflict['error'], 'issue_number_conflict')
            exhibit.ticket('another', 'E', status=404)
            exhibit.ticket('another', 'W', status=404)
            scenario('v1', {'choices': draft['choices'], 'qualifications': {'E_A': ['A'], 'E_B': ['B'],
                                                                            'W_AB': ['A', 'B']}},
                     True, preview['issuable'], expected_ids, issued_ids,
                     ['app/issuing/eligibility.py', 'app/issuing/issue.py', 'app/issuing/tickets.py'],
                     'E_B pairs with W on A and E_A pairs with W on B. Both original lists must be issued.')

    def test_one_bad_pair(self):
        with Exhibit() as exhibit:
            draft = only_intro()
            exhibit.prepare(draft)
            preview = exhibit.request('issuing', '/preview', body={'revision_id': 'R1'})
            self.assertEqual(preview['failing_pair'], ['E_A', 'W_A'])
            self.assertFalse(preview['issuable'])
            result = exhibit.issue('unsafe', status=409)
            self.assertEqual(result, {'error': 'issuance_refused', 'reason': 'unfulfillable_pair',
                                      'failing_pair': ['E_A', 'W_A']})
            errors = {seat: exhibit.ticket('unsafe', seat, status=404)['error'] for seat in ('E', 'W')}
            expected = {'E': 'ticket_not_found', 'W': 'ticket_not_found'}
            self.assertEqual(errors, expected)
            scenario('v2', {'choices': draft['choices'], 'qualifications': {'E_A': ['A'], 'E_B': ['B'],
                                                                            'W_A': ['A']}},
                     ['E_A', 'W_A'], result['failing_pair'], expected, errors,
                     ['app/issuing/eligibility.py', 'app/issuing/issue.py', 'app/issuing/tickets.py'],
                     'E_B and W_A can cover both duties. E_A and W_A both require A, leaving B uncovered.')

    def test_invalid_draft_inputs(self):
        with Exhibit() as exhibit:
            bad_drafts = []
            repeated = sample_draft('duplicate-fragment')
            repeated['fragments'].append(deepcopy(repeated['fragments'][0]))
            bad_drafts.append((repeated, 'duplicate_fragment'))
            unknown = sample_draft('unknown-obligation')
            unknown['fragments'][0]['qualifications'] = ['C']
            bad_drafts.append((unknown, 'unknown_obligation'))
            obligations = sample_draft('duplicate-obligation')
            obligations['obligations'][1]['id'] = 'A'
            bad_drafts.append((obligations, 'duplicate_obligation'))
            unknown_fragment = sample_draft('invalid-choice')
            unknown_fragment['choices']['E'].append('missing')
            bad_drafts.append((unknown_fragment, 'unknown_fragment'))
            invalid_audio = sample_draft('invalid-audio')
            invalid_audio['fragments'][0]['audio'] = 'not a WAV'
            bad_drafts.append((invalid_audio, 'invalid_audio'))
            for draft, error in bad_drafts:
                with self.subTest(error=error):
                    reply = exhibit.request('issuing', '/draft', body=draft, status=400)
                    self.assertEqual(reply['error'], error)
                    params = {'revision_id': draft['revision_id']}
                    exhibit.request('issuing', '/draft', query=params, status=404)
                    exhibit.request('issuing', '/freeze', body=params, status=404)

    def test_frozen_revision_and_preview_override(self):
        with Exhibit() as exhibit:
            original = exhibit.prepare()
            changed = sample_draft('R2')
            west = next(item for item in changed['fragments'] if item['id'] == 'W_AB')
            west.update(text='新版展场讲词。', qualifications=['A'])
            exhibit.prepare(changed)
            exhibit.restart('issuing')
            self.assertEqual(exhibit.request('issuing', '/freeze', query={'revision_id': 'R1'}), original)
            self.assertEqual(exhibit.request('issuing', '/draft', query={'revision_id': 'R2'}), changed)
            exhibit.request('issuing', '/draft', body={**changed, 'revision_id': 'R1'}, status=409)
            original_preview = exhibit.request('issuing', '/preview', body={'revision_id': 'R1'})
            self.assertTrue(original_preview['issuable'])
            alternate = exhibit.request('issuing', '/preview', body={'revision_id': 'R2',
                                                                    'choices': {'E': ['E_B'], 'W': ['W_AB']}})
            self.assertTrue(alternate['issuable'])
            exhibit.issue('new', revision_id='R2', status=409)
            exhibit.ticket('new', 'E', status=404)
            exhibit.ticket('new', 'W', status=404)
            exhibit.issue('old')
            issued_west = exhibit.ticket('old', 'W')['fragments'][0]
            expected_west = next(item for item in original['fragments'] if item['id'] == 'W_AB')
            self.assertEqual(issued_west, expected_west)
            self.assertNotEqual(issued_west['text'], west['text'])

    def test_atomic_publish(self):
        with Exhibit() as exhibit:
            exhibit.prepare()
            with database(exhibit.issuing_db) as connection:
                connection.execute('''CREATE TRIGGER prevent_second_ticket BEFORE INSERT ON tickets
                    WHEN NEW.seat = 'W' BEGIN SELECT RAISE(ABORT, 'west ticket write interrupted'); END''')
            self.assertEqual(exhibit.issue('interrupted', status=500), {'error': 'storage_error'})
            for seat in ('E', 'W'):
                exhibit.ticket('interrupted', seat, status=404)
            absent = exhibit.request('archive', '/received', query={'scene_id': 'interrupted'}, status=404)
            self.assertEqual(absent['error'], 'issued_scene_not_found')
            with database(exhibit.issuing_db) as connection:
                connection.execute('DROP TRIGGER prevent_second_ticket')
            issued = exhibit.issue('interrupted')
            for seat, expected in {'E': ['E_B', 'E_A'], 'W': ['W_AB']}.items():
                ticket = exhibit.ticket('interrupted', seat)
                self.assertEqual(ticket, issued['tickets'][seat])
                self.assertEqual([item['id'] for item in ticket['fragments']], expected)

    def test_empty_choices_and_unqualified_fragment(self):
        with Exhibit() as exhibit:
            draft = sample_draft()
            draft['choices']['W'] = []
            exhibit.prepare(draft)
            preview = exhibit.request('issuing', '/preview', body={'revision_id': 'R1'})
            self.assertEqual((preview['issuable'], preview['reason'], preview['seat']), (False, 'empty_choices', 'W'))
            result = exhibit.issue('empty', status=409)
            self.assertEqual(result['reason'], 'empty_choices')
            for seat in ('E', 'W'):
                exhibit.ticket('empty', seat, status=404)
            no_edge = sample_draft('R2')
            no_edge['fragments'][0]['qualifications'] = []
            exhibit.prepare(no_edge)
            reply = exhibit.issue('no-edge', 'R2', status=409)
            self.assertEqual(reply['failing_pair'], ['E_B', 'W_AB'])
            for seat in ('E', 'W'):
                exhibit.ticket('no-edge', seat, status=404)
            bad_override = exhibit.request('issuing', '/preview', body={'revision_id': 'R2',
                                                                       'choices': {'E': ['unknown'], 'W': ['W_AB']}})
            self.assertEqual((bad_override['issuable'], bad_override['reason']), (False, 'unknown_fragment'))

    def test_unknown_revision(self):
        with Exhibit() as exhibit:
            for revision_id in ('R1', 'missing'):
                if revision_id == 'R1':
                    exhibit.request('issuing', '/draft', body=sample_draft())
                with self.subTest(revision_id=revision_id):
                    preview = exhibit.request('issuing', '/preview', body={'revision_id': revision_id}, status=404)
                    self.assertEqual(preview['error'], 'frozen_revision_not_found')
                    exhibit.issue(revision_id, revision_id, status=404)
                    exhibit.ticket(revision_id, 'E', status=404)
                    exhibit.ticket(revision_id, 'W', status=404)
