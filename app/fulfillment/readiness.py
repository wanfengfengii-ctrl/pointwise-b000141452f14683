from dataclasses import dataclass

from app.fulfillment.assignment import ObligationAssignment, select_assignment
from app.fulfillment.evidence import VerifiedEvidence
from app.fulfillment.intake import list_received
from app.fulfillment.session import CloseContext
from app.service import SEATS


@dataclass(frozen=True)
class SettlementReadiness:
    state: str
    evidence: tuple[VerifiedEvidence, ...]
    missing: tuple[str, ...] = ()
    assignments: tuple[ObligationAssignment, ...] = ()


def assess_readiness(connection, context: CloseContext, key):
    evidence = list_received(connection, context, key)
    present = {item.receipt.seat for item in evidence}
    missing = tuple(seat for seat in SEATS if seat not in present)
    if missing:
        return SettlementReadiness('pending', evidence, missing)
    assignments = select_assignment(context.revision.obligation_ids, evidence)
    if assignments is None:
        return SettlementReadiness('incompatible', evidence)
    return SettlementReadiness('ready', evidence, assignments=assignments)
