from app.performance.intake import HeldTicket
from app.service import Problem


def select_fragment(held: HeldTicket, seat, fragment_id):
    if held.ticket.seat != seat:
        raise Problem(422, 'wrong_seat')
    for fragment in held.ticket.fragments:
        if fragment.id == fragment_id:
            return fragment
    raise Problem(422, 'fragment_not_on_ticket', fragment_id=fragment_id)
