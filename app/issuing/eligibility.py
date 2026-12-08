from dataclasses import dataclass
from itertools import product

from app.scripts.obligations import compatible_seat_orders
from app.service import SEATS


@dataclass(frozen=True)
class ChoiceEvaluation:
    issuable: bool
    reason: str | None = None
    failing_pair: tuple[str, str] | None = None
    seat: str | None = None
    fragment_id: str | None = None


def evaluate_choices(script, choices):
    revision = script.revision
    for seat in SEATS:
        if not choices[seat]:
            return ChoiceEvaluation(False, 'empty_choices', seat=seat)
        for fragment_id in choices[seat]:
            if fragment_id not in revision.fragments:
                return ChoiceEvaluation(False, 'unknown_fragment', seat=seat, fragment_id=fragment_id)
    for east, west in product(choices['E'], choices['W']):
        qualifications = {'E': revision.fragments[east].qualifications,
                          'W': revision.fragments[west].qualifications}
        if not compatible_seat_orders(revision.obligation_ids, qualifications):
            return ChoiceEvaluation(False, 'unfulfillable_pair', (east, west))
    return ChoiceEvaluation(True)
