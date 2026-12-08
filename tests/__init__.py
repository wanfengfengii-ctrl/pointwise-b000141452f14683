"""Shared local fixture for HTTP regression tests and the worked example."""

from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from app.archive.desk import ArchiveHandler, initialize_archive_desk
from app.issuing.desk import IssuingHandler, initialize_issuing_desk
from app.performance.desk import PerformanceHandler, initialize_performance_desk
from app.service import DeskServer


SAMPLES = Path(__file__).resolve().parent.parent / 'samples'


def sample_draft(revision_id='R1'):
    draft = json.loads((SAMPLES / 'scene.json').read_text(encoding='utf-8'))
    draft['revision_id'] = revision_id
    for fragment in draft['fragments']:
        path = SAMPLES / fragment.pop('sample')
        fragment.update(json.loads(path.read_text(encoding='utf-8')))
    return draft


def only_intro():
    draft = sample_draft()
    west = next(item for item in draft['fragments'] if item['id'] == 'W_AB')
    west.update(id='W_A', qualifications=['A'])
    draft['choices']['W'] = ['W_A']
    return draft


def with_same_text_outside_ticket():
    draft = sample_draft()
    outside = deepcopy(next(item for item in draft['fragments'] if item['id'] == 'E_A'))
    outside['id'] = 'E_A_COPY'
    draft['fragments'].append(outside)
    return draft


class Exhibit:
    def __init__(self):
        self.stack = ExitStack()
        self.services = {}
        self.opener = build_opener(ProxyHandler({}))
        self.key = bytes(range(32))

    def __enter__(self):
        with self.stack:
            self.root = Path(self.stack.enter_context(TemporaryDirectory(prefix='yuwan-exhibit-')))
            self.issuing_db = self.root / 'issuing.sqlite3'
            for name in ('issuing', 'E', 'W', 'archive'):
                self.start(name)
            self.cleanup = self.stack.pop_all()
        return self

    def __exit__(self, *exc):
        self.cleanup.__exit__(*exc)

    def seat_db(self, seat):
        return self.root / f'seat-{seat}.sqlite3'

    def start(self, name):
        if name in self.services:
            raise RuntimeError(f'{name} already started')
        if name == 'issuing':
            path = self.issuing_db
            initialize_issuing_desk(path)
            server = DeskServer(IssuingHandler, path=path, key=self.key)
        elif name == 'archive':
            path = self.root / 'archive.sqlite3'
            initialize_archive_desk(path)
            server = DeskServer(ArchiveHandler, path=path, key=self.key, issuing_path=self.issuing_db)
        else:
            path = self.seat_db(name)
            initialize_performance_desk(path, name)
            server = DeskServer(PerformanceHandler, path=path, key=self.key, seat=name)
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        try:
            thread.start()
        except BaseException:
            server.server_close()
            raise
        self.services[name] = (server, thread)
        self.stack.callback(self.stop, name)

    def stop(self, name):
        service = self.services.pop(name, None)
        if service is None:
            return
        server, thread = service
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        if thread.is_alive():
            raise RuntimeError(f'{name} HTTP service did not stop')

    def restart(self, name):
        self.stop(name)
        self.start(name)

    def request(self, desk, path, *, body=None, query=None, status=200):
        server, _ = self.services[desk]
        uri = f'http://127.0.0.1:{server.server_port}{path}'
        if query is not None:
            uri += '?' + urlencode(query)
        request = Request(uri)
        if body is not None:
            request = Request(uri, data=json.dumps(body).encode('utf-8'),
                              headers={'Content-Type': 'application/json'})
        try:
            response = self.opener.open(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            payload = json.load(response)
            if response.code != status:
                raise AssertionError(f'{desk} {path}: expected HTTP {status}, got {response.code} {payload!r}')
            return payload

    def prepare(self, draft=None):
        if draft is None:
            draft = sample_draft()
        self.request('issuing', '/draft', body=draft)
        return self.request('issuing', '/freeze', body={'revision_id': draft['revision_id']})

    def issue(self, scene_id, revision_id='R1', issue_id=None, status=200):
        return self.request('issuing', '/issue', body={'scene_id': scene_id, 'revision_id': revision_id,
                                                       'issue_id': issue_id or f'issue-{scene_id}'}, status=status)

    def ticket(self, scene_id, seat, status=200):
        return self.request('issuing', '/ticket', query={'scene_id': scene_id, 'seat': seat}, status=status)

    def deliver(self, scene_id):
        for seat in ('E', 'W'):
            self.request(seat, '/accept', body={'scene_id': scene_id, 'ticket': self.ticket(scene_id, seat)})

    def speak(self, scene_id, seat, fragment_id, request_id=None, status=200):
        return self.request(seat, '/speak', body={'scene_id': scene_id, 'seat': seat, 'fragment_id': fragment_id,
                                                  'request_id': request_id or f'{scene_id}-{seat}'}, status=status)

    def receive(self, scene_id, receipt, status=200):
        return self.request('archive', '/receive', body={'scene_id': scene_id, 'receipt': receipt}, status=status)

    def seal(self, scene_id, request_id=None, status=200):
        return self.request('archive', '/seal', body={'scene_id': scene_id,
                                                       'request_id': request_id or f'seal-{scene_id}'}, status=status)


def scenario(case_id, input_data, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    record = {'case_id': case_id, 'input': input_data, 'expected': expected, 'actual': actual,
              'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
              'code_paths': code_paths, 'oracle': oracle}
    print('POINTWISE_SCENARIO ' + json.dumps(record, ensure_ascii=False, sort_keys=True))
