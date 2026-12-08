from pathlib import Path

from app.archive.books import find_by_seal_number, get_book, initialize_books
from app.archive.by_obligation import view_by_obligation
from app.archive.by_seat import view_by_seat
from app.archive.close import seal
from app.fulfillment.intake import initialize_inbox, list_received, receive
from app.fulfillment.session import load_close_context
from app.service import (JSONHandler, Problem, database, desk_arguments, fields, read_key,
                         run_server, text)


def initialize_archive_desk(path):
    with database(path) as connection:
        initialize_inbox(connection)
        initialize_books(connection)


class ArchiveHandler(JSONHandler):
    def dispatch(self, method, path, value):
        settings = self.server.settings
        source, key = settings['issuing_path'], settings['key']
        with database(settings['path'], readonly=(method == 'GET')) as connection:
            match method, path:
                case 'POST', '/receive':
                    fields(value, 'scene_id', 'receipt')
                    context = load_close_context(source, text(value['scene_id'], 'scene_id'))
                    return 200, receive(connection, context, value['receipt'], key).payload()
                case 'GET', '/received':
                    fields(value, 'scene_id')
                    context = load_close_context(source, text(value['scene_id'], 'scene_id'))
                    received = list_received(connection, context, key)
                    return 200, {'scene_id': context.scene_id, 'received': [item.payload() for item in received]}
                case 'POST', '/seal':
                    fields(value, 'scene_id', 'request_id')
                    result = seal(connection, source, text(value['scene_id'], 'scene_id'),
                                  text(value['request_id'], 'request_id'), key)
                    return 200, result
                case 'GET', '/seal':
                    fields(value, 'request_id')
                    book = find_by_seal_number(connection, text(value['request_id'], 'request_id'))
                    if book is None:
                        raise Problem(404, 'seal_not_found')
                    return 200, {'status': 'sealed', 'book': book.payload()}
                case 'GET', '/book' | '/book/by-seat' | '/book/by-obligation':
                    fields(value, 'book_id')
                    book = get_book(connection, text(value['book_id'], 'book_id'))
                    if path == '/book/by-seat':
                        return 200, view_by_seat(book)
                    if path == '/book/by-obligation':
                        return 200, view_by_obligation(book)
                    return 200, book.payload()
        raise Problem(404, 'unknown_route')


def main(argv=None):
    parser = desk_arguments('Scene archive desk')
    parser.add_argument('--issuing-db', required=True, type=Path)
    args = parser.parse_args(argv)
    key = read_key(args.key)
    initialize_archive_desk(args.db)
    run_server(ArchiveHandler, args.port, path=args.db, key=key, issuing_path=args.issuing_db)


if __name__ == '__main__':
    main()
