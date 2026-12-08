from app.archive.books import SealedBook


def view_by_obligation(book: SealedBook):
    performances = {item['receipt']['seat']: item for item in book.performances}
    views = {}
    for assignment in book.assignments:
        performance = performances[assignment['seat']]
        views[assignment['obligation_id']] = {
            **assignment,
            'receipt': performance['receipt'],
            'qualifications': performance['qualifications'],
        }
    return {'book_id': book.book_id, 'by_obligation': views}
