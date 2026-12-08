from app.performance.intake import load_held_ticket
from app.performance.receipts import (PerformanceReceipt, find_receipt, receipt_identifier,
                                      scene_has_receipt, store_first_receipt)
from app.performance.selection import select_fragment
from app.service import Problem, transaction


def speak(connection, local_seat, scene_id, seat, fragment_id, request_id, key):
    if seat != local_seat:
        raise Problem(422, 'wrong_seat')
    with transaction(connection):
        original = find_receipt(connection, request_id)
        if original is not None:
            if (original['scene_id'], original['seat'], original['fragment_id']) != (scene_id, seat, fragment_id):
                raise Problem(409, 'speaking_number_conflict')
            return original
        if scene_has_receipt(connection, scene_id):
            raise Problem(409, 'seat_already_spoken')
        held = load_held_ticket(connection, scene_id, key)
        fragment = select_fragment(held, seat, fragment_id)
        ticket = held.ticket
        receipt = PerformanceReceipt(scene_id, ticket.issue_id, ticket.revision_id, seat, request_id,
                                     receipt_identifier(scene_id, ticket.issue_id, seat, request_id),
                                     fragment.id, fragment.text, fragment.audio)
        return store_first_receipt(connection, receipt, key)
