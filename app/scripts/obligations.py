from dataclasses import dataclass

from app.service import Problem, fields, text


@dataclass(frozen=True)
class Obligation:
    id: str
    label: str


def validate_obligations(value):
    if not isinstance(value, list) or len(value) != 2:
        raise Problem(400, 'require_two_obligations')
    obligations = []
    for item in value:
        fields(item, 'id', 'label')
        obligations.append(Obligation(text(item['id'], 'obligation_id'), text(item['label'], 'label')))
    if obligations[0].id == obligations[1].id:
        raise Problem(400, 'duplicate_obligation')
    return tuple(obligations)


def validate_qualifications(value, obligation_ids):
    if not isinstance(value, list):
        raise Problem(400, 'invalid_qualifications')
    qualifications = set()
    for entry in value:
        identifier = text(entry, 'qualification')
        if identifier not in obligation_ids:
            raise Problem(400, 'unknown_obligation', obligation_id=identifier)
        qualifications.add(identifier)
    return tuple(sorted(qualifications))


def compatible_seat_orders(obligation_ids, qualifications_by_seat):
    """Return valid seat tuples, ordered by the sorted obligation IDs."""
    first, second = sorted(obligation_ids)
    left, right = sorted(qualifications_by_seat)
    orders = []
    for first_seat, second_seat in ((left, right), (right, left)):
        if (first in qualifications_by_seat[first_seat]
                and second in qualifications_by_seat[second_seat]):
            orders.append((first_seat, second_seat))
    return tuple(orders)
