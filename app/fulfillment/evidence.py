from dataclasses import dataclass

from app.fulfillment.session import CloseContext
from app.performance.receipts import PerformanceReceipt, decode_return
from app.service import Problem


@dataclass(frozen=True)
class VerifiedEvidence:
    receipt: PerformanceReceipt
    original: dict
    qualifications: tuple[str, ...]

    def payload(self):
        return {'receipt': self.original, 'qualifications': list(self.qualifications)}


def verify_return(context: CloseContext, original, key):
    receipt = decode_return(original, key)
    if receipt.scene_id != context.scene_id:
        raise Problem(422, 'return_wrong_scene')
    if (receipt.issue_id, receipt.revision_id) != (context.manifest.issue_id, context.revision.revision_id):
        raise Problem(422, 'return_wrong_issue')
    fragment = context.authorized_fragment(receipt.seat, receipt.fragment_id)
    if (receipt.text, receipt.audio) != (fragment.text, fragment.audio):
        raise Problem(422, 'return_material_mismatch')
    return VerifiedEvidence(receipt, original, fragment.qualifications)
