from dataclasses import asdict

from app.archive.books import SealedBook, find_by_seal_number, find_sealed_scene, store_book
from app.fulfillment.readiness import assess_readiness
from app.fulfillment.session import load_close_context
from app.service import Problem, record_id, transaction


def seal(connection, issuing_path, scene_id, request_id, key):
    with transaction(connection):
        prior = find_by_seal_number(connection, request_id)
        if prior is not None:
            if prior.scene_id != scene_id:
                raise Problem(409, 'seal_number_conflict')
            return {'status': 'sealed', 'book': prior.payload()}
        existing = find_sealed_scene(connection, scene_id)
        if existing is not None:
            raise Problem(409, 'scene_already_sealed', book_id=existing.book_id)
        context = load_close_context(issuing_path, scene_id)
        readiness = assess_readiness(connection, context, key)
        if readiness.state == 'pending':
            return {'status': 'pending', 'scene_id': scene_id, 'missing_seats': list(readiness.missing)}
        if readiness.state == 'incompatible':
            raise Problem(409, 'no_actual_assignment')
        book = SealedBook(
            book_id=record_id('book', scene_id, context.manifest.issue_id),
            scene_id=scene_id,
            issue_id=context.manifest.issue_id,
            revision_id=context.revision.revision_id,
            seal_request_id=request_id,
            obligations=tuple(asdict(item) for item in sorted(context.revision.obligations, key=lambda item: item.id)),
            performances=tuple(item.payload() for item in readiness.evidence),
            assignments=tuple(asdict(item) for item in readiness.assignments),
        )
        store_book(connection, book)
        return {'status': 'sealed', 'book': book.payload()}
