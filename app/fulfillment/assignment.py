from dataclasses import dataclass

from app.fulfillment.evidence import VerifiedEvidence
from app.scripts.obligations import compatible_seat_orders


@dataclass(frozen=True)
class ObligationAssignment:
    obligation_id: str
    seat: str
    fragment_id: str
    receipt_id: str
    request_id: str


def select_assignment(obligation_ids, evidence: tuple[VerifiedEvidence, ...]):
    by_seat = {item.receipt.seat: item for item in evidence}
    orders = compatible_seat_orders(obligation_ids, {seat: item.qualifications for seat, item in by_seat.items()})
    if not orders:
        return None
    chosen = []
    for obligation_id, seat in zip(sorted(obligation_ids), min(orders), strict=True):
        original = by_seat[seat].receipt
        chosen.append(ObligationAssignment(obligation_id, seat, original.fragment_id,
                                           original.receipt_id, original.request_id))
    return tuple(chosen)
