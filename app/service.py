"""Local JSON transport and storage used by the three desks."""

import argparse
from contextlib import contextmanager
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from urllib.parse import parse_qsl, urlsplit


SEATS = ('E', 'W')
MAX_BODY = 8 * 1024 * 1024


class Problem(Exception):
    def __init__(self, status, code, **details):
        super().__init__(code)
        self.status = status
        self.payload = {'error': code, **details}


def fields(value, *names):
    if not isinstance(value, dict) or value.keys() != set(names):
        raise Problem(400, 'invalid_fields', expected=sorted(names))
    return value


def text(value, name):
    if not isinstance(value, str) or not value:
        raise Problem(400, 'invalid_text', field=name)
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise Problem(400, 'invalid_text', field=name) from error
    return value


def seat_id(value):
    if value not in SEATS:
        raise Problem(400, 'unknown_seat')
    return value


def json_text(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _unique_object(pairs):
    obj = {}
    for name, value in pairs:
        if name in obj:
            raise ValueError('duplicate JSON field')
        obj[name] = value
    return obj


def _invalid_number(value):
    raise ValueError(value)


def record_id(kind, *parts):
    digest = hashlib.sha256(json_text((kind, *parts)).encode('ascii')).hexdigest()
    return f'{kind}-{digest}'


def _tag(purpose, value, key):
    message = json_text((purpose, value)).encode('ascii')
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def attest(purpose, value, key):
    return {**value, 'proof': _tag(purpose, value, key)}


def verified_body(purpose, value, key):
    if not isinstance(value, dict):
        raise Problem(400, 'invalid_record')
    proof = value.get('proof')
    payload = {name: item for name, item in value.items() if name != 'proof'}
    if not isinstance(proof, str) or len(proof) != 64 or not proof.isascii():
        raise Problem(422, 'invalid_proof')
    if not hmac.compare_digest(proof, _tag(purpose, payload, key)):
        raise Problem(422, 'invalid_proof')
    return payload


@contextmanager
def database(path, *, readonly=False):
    target = Path(path).resolve()
    if readonly:
        connection = sqlite3.connect(target.as_uri() + '?mode=ro', uri=True, isolation_level=None)
    else:
        connection = sqlite3.connect(target, isolation_level=None)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        yield connection
    finally:
        connection.close()


@contextmanager
def transaction(connection):
    connection.execute('BEGIN IMMEDIATE')
    try:
        yield
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


class JSONHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._route()

    def do_POST(self):
        self._route()

    def log_message(self, format, *args):
        pass

    def _query(self, query):
        try:
            pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=True, errors='strict')
            return _unique_object(pairs)
        except ValueError as error:
            raise Problem(400, 'invalid_query') from error

    def _body(self):
        if self.headers.get_content_type() != 'application/json':
            raise Problem(415, 'want_json')
        try:
            length = int(self.headers.get('Content-Length', ''))
        except ValueError as error:
            raise Problem(400, 'invalid_length') from error
        if length <= 0:
            raise Problem(400, 'invalid_length')
        if length > MAX_BODY:
            raise Problem(413, 'body_too_large')
        try:
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError('incomplete request body')
            value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object,
                               parse_constant=_invalid_number)
        except (ValueError, RecursionError) as error:
            raise Problem(400, 'invalid_json') from error
        if not isinstance(value, dict):
            raise Problem(400, 'want_object')
        return value

    def _route(self):
        try:
            url = urlsplit(self.path)
            if self.command == 'POST':
                if url.query:
                    raise Problem(400, 'unexpected_query')
                value = self._body()
            else:
                value = self._query(url.query)
            status, payload = self.dispatch(self.command, url.path, value)
        except Problem as error:
            status, payload = error.status, error.payload
        except sqlite3.Error:
            status, payload = 500, {'error': 'storage_error'}
        raw = json_text(payload).encode('ascii')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class DeskServer(ThreadingHTTPServer):
    def __init__(self, handler, port=0, **settings):
        self.settings = settings
        super().__init__(('127.0.0.1', port), handler)


def desk_arguments(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('--key', required=True, type=Path)
    parser.add_argument('--port', default=0, type=int)
    return parser


def read_key(path):
    key = path.read_bytes()
    if len(key) != 32:
        raise ValueError('expected a 32-byte venue key')
    return key


def run_server(handler, port, **settings):
    with DeskServer(handler, port, **settings) as server:
        print(f'http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return
