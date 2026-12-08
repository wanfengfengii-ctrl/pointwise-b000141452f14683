from app.archive.books import SealedBook


def view_by_seat(book: SealedBook):
    assignments = {item['seat']: item for item in book.assignments}
    views = {}
    for performance in book.performances:
        seat = performance['receipt']['seat']
        views[seat] = {
            'obligation_id': assignments[seat]['obligation_id'],
            'receipt': performance['receipt'],
            'qualifications': performance['qualifications'],
        }
    return {'book_id': book.book_id, 'by_seat': views}
