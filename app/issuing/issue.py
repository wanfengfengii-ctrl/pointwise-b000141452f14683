from app.issuing.eligibility import evaluate_choices
from app.issuing.tickets import (build_manifest, get_ticket, issuing_scene_for_number,
                                 load_issued_manifest, store_manifest)
from app.scripts.freeze import get_frozen_revision
from app.service import Problem, SEATS, transaction


def issue_pair(connection, scene_id, revision_id, issue_id, key):
    with transaction(connection):
        owner = issuing_scene_for_number(connection, issue_id)
        if owner is not None and owner != scene_id:
            raise Problem(409, 'issue_number_conflict')
        original = load_issued_manifest(connection, scene_id)
        if original is not None:
            if original.issue_id != issue_id or original.script.revision.revision_id != revision_id:
                raise Problem(409, 'scene_already_issued')
            tickets = {seat: get_ticket(connection, scene_id, seat) for seat in SEATS}
        else:
            script = get_frozen_revision(connection, revision_id)
            result = evaluate_choices(script, script.revision.choices)
            if not result.issuable:
                details = {'reason': result.reason}
                if result.failing_pair is not None:
                    details['failing_pair'] = list(result.failing_pair)
                if result.seat is not None:
                    details['seat'] = result.seat
                raise Problem(409, 'issuance_refused', **details)
            tickets = store_manifest(connection, build_manifest(scene_id, issue_id, script), key)
        return {'scene_id': scene_id, 'revision_id': revision_id, 'issue_id': issue_id, 'tickets': tickets}
