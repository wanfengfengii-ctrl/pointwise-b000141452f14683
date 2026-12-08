from dataclasses import dataclass
import json

from app.service import Problem, json_text


@dataclass(frozen=True)
class SealedBook:
    book_id: str
    scene_id: str
    issue_id: str
    revision_id: str
    seal_request_id: str
    obligations: tuple[dict, ...]
    performances: tuple[dict, ...]
    assignments: tuple[dict, ...]

    def payload(self):
        return {
            'book_id': self.book_id, 'scene_id': self.scene_id, 'issue_id': self.issue_id,
            'revision_id': self.revision_id, 'seal_request_id': self.seal_request_id,
            'obligations': list(self.obligations), 'performances': list(self.performances),
            'assignments': list(self.assignments),
        }


def initialize_books(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS books (
        book_id TEXT PRIMARY KEY NOT NULL,
        scene_id TEXT UNIQUE NOT NULL,
        seal_request_id TEXT UNIQUE NOT NULL,
        payload TEXT NOT NULL
    )''')


def store_book(connection, book):
    connection.execute('INSERT INTO books VALUES (?, ?, ?, ?)',
                       (book.book_id, book.scene_id, book.seal_request_id, json_text(book.payload())))


def _decode(row):
    if row is None:
        return None
    snapshot = json.loads(row['payload'])
    for name in ('obligations', 'performances', 'assignments'):
        snapshot[name] = tuple(snapshot[name])
    return SealedBook(**snapshot)


def find_sealed_scene(connection, scene_id):
    row = connection.execute('SELECT payload FROM books WHERE scene_id = ?', (scene_id,)).fetchone()
    return _decode(row)


def find_by_seal_number(connection, request_id):
    row = connection.execute('SELECT payload FROM books WHERE seal_request_id = ?', (request_id,)).fetchone()
    return _decode(row)


def get_book(connection, book_id):
    row = connection.execute('SELECT payload FROM books WHERE book_id = ?', (book_id,)).fetchone()
    book = _decode(row)
    if book is None:
        raise Problem(404, 'book_not_found')
    return book
