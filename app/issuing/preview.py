from dataclasses import dataclass

from app.issuing.eligibility import ChoiceEvaluation, evaluate_choices
from app.scripts.drafts import parse_choices
from app.scripts.freeze import get_frozen_revision


@dataclass(frozen=True)
class PreviewVerdict:
    revision_id: str
    evaluation: ChoiceEvaluation

    def payload(self):
        result = {'revision_id': self.revision_id, 'issuable': self.evaluation.issuable,
                  'reason': self.evaluation.reason}
        if self.evaluation.failing_pair is not None:
            result['failing_pair'] = list(self.evaluation.failing_pair)
        if self.evaluation.seat is not None:
            result['seat'] = self.evaluation.seat
        if self.evaluation.fragment_id is not None:
            result['fragment_id'] = self.evaluation.fragment_id
        return result


def preview_issuing(connection, revision_id, choices=None):
    script = get_frozen_revision(connection, revision_id)
    chosen = script.revision.choices if choices is None else parse_choices(choices)
    return PreviewVerdict(revision_id, evaluate_choices(script, chosen))
