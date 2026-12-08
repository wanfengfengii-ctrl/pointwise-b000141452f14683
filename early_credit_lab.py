import argparse
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler
import json
import signal
from threading import Event, Lock, Thread

from app.archive.desk import ArchiveHandler, initialize_archive_desk
from app.service import DeskServer, fields
from tests import Exhibit, sample_draft

REVISION = "R-credit"


def credit_draft():
    draft = sample_draft(REVISION)
    dual = next(fragment for fragment in draft["fragments"] if fragment["id"] == "W_AB")
    draft["fragments"].extend([
        {**dual, "id": "W_A", "qualifications": ["A"]},
        {**dual, "id": "W_B", "qualifications": ["B"]},
    ])
    draft["choices"] = {"E": ["W_AB"], "W": ["W_A", "W_B", "W_AB"]}
    return draft


def serve_in_thread(server):
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    try:
        thread.start()
    except BaseException:
        server.server_close()
        raise
    return thread


def stop_server(server, thread):
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)
    if thread.is_alive():
        raise RuntimeError("HTTP relay did not stop")


class WestRelayHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _reply(self, status, headers, payload):
        self.send_response(status)
        for name, value in headers:
            if name.lower() not in {"connection", "content-length", "transfer-encoding", "date", "server"}:
                self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _unavailable(self):
        self._reply(503, [("Content-Type", "application/json")], b'{"error":"west_unavailable"}')

    def _forward(self):
        relay = self.server
        with relay.lock:
            unavailable = relay.paused
        service = relay.lab.services.get("W")
        if unavailable or service is None:
            self._unavailable()
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else None
        headers = {name: value for name, value in self.headers.items()
                   if name.lower() not in {"host", "connection", "transfer-encoding"}}
        upstream = HTTPConnection("127.0.0.1", service[0].server_port, timeout=3)
        try:
            upstream.request(self.command, self.path, body=body, headers=headers)
            with upstream.getresponse() as response:
                status, reply_headers, payload = response.status, response.getheaders(), response.read()
        except (OSError, HTTPException):
            self._unavailable()
            return
        finally:
            upstream.close()
        with relay.lock:
            drop = relay.selector is not None and relay.selector(self.command, self.path, body, status, payload)
            if drop:
                relay.selector = None
                relay.paused = True
                relay.dropped = (self.command, self.path, status)
        if drop:
            self.close_connection = True
            return
        self._reply(status, reply_headers, payload)

    do_GET = do_POST = _forward


class WestRelay(DeskServer):
    def __init__(self, lab):
        self.lab = lab
        self.lock = Lock()
        self.selector = None
        self.paused = False
        self.dropped = None
        super().__init__(WestRelayHandler)

    def drop_reply_when(self, selector):
        with self.lock:
            self.selector = selector
            self.dropped = None

    def resume(self):
        with self.lock:
            self.selector = None
            self.paused = False


class DemoArchiveHandler(ArchiveHandler):
    def dispatch(self, method, path, value):
        if (method, path) == ("GET", "/healthz"):
            fields(value)
            lab = self.server.settings["lab"]
            desks = {name: lab.url(name) for name in ("issuing", "E", "W") if name in lab.services}
            return 200, {"status": "ready", "desks": desks}
        return super().dispatch(method, path, value)


class CreditLab(Exhibit):
    def __init__(self, archive_port=0):
        super().__init__()
        self.archive_port = archive_port
        self.relay = None

    def url(self, name):
        return f"http://127.0.0.1:{self.services[name][0].server_port}"

    def start(self, name):
        if name != "archive":
            return super().start(name)
        if name in self.services:
            raise RuntimeError("archive already started")
        if self.relay is None:
            self.relay = WestRelay(self)
            thread = serve_in_thread(self.relay)
            self.stack.callback(stop_server, self.relay, thread)
        path = self.root / "archive.sqlite3"
        initialize_archive_desk(path)
        server = DeskServer(DemoArchiveHandler, self.archive_port, path=path, key=self.key,
                            issuing_path=self.issuing_db, lab=self,
                            west_url=f"http://127.0.0.1:{self.relay.server_port}")
        self.services[name] = (server, serve_in_thread(server))
        self.stack.callback(self.stop, name)


def prepare_scene(lab, scene_id):
    lab.issue(scene_id, REVISION)
    lab.deliver(scene_id)
    receipt = lab.speak(scene_id, "E", "W_AB")
    lab.receive(scene_id, receipt)
    return receipt


def baseline():
    branches = (("W_A", "B"), ("W_B", "A"), ("W_AB", "A"))
    with CreditLab() as lab:
        assert lab.request("archive", "/healthz")["status"] == "ready"
        lab.prepare(credit_draft())
        east = {fragment: prepare_scene(lab, fragment) for fragment, _ in branches}
        lab.stop("issuing")
        for fragment, duty in branches:
            west = lab.speak(fragment, "W", fragment)
            pending = lab.seal(fragment)
            assert pending == {"status": "pending", "scene_id": fragment, "missing_seats": ["W"]}, pending
            lab.receive(fragment, west)
            response = lab.seal(fragment)
            assert response["status"] == "sealed", response
            book = response["book"]
            view = lab.request("archive", "/book/by-obligation", query={"book_id": book["book_id"]})
            entry = view["by_obligation"][duty]
            assert entry["seat"] == "E" and entry["receipt"] == east[fragment], view
            other = next(item for label, item in view["by_obligation"].items() if label != duty)
            assert other["seat"] == "W" and other["receipt"] == west, view
            print(json.dumps({"west_actual": fragment, "before_receive": pending["status"],
                              "east_after_receive": duty, "book_id": book["book_id"]}, sort_keys=True))


def serve(port):
    finished = Event()
    with CreditLab(archive_port=port) as lab:
        signal.signal(signal.SIGTERM, lambda *_: finished.set())
        print(lab.url("archive"), flush=True)
        try:
            finished.wait()
        except KeyboardInterrupt:
            return


def main():
    parser = argparse.ArgumentParser(description="Local four-desk exhibit and V1 witness")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("baseline")
    server = subcommands.add_parser("serve")
    server.add_argument("--host", default="127.0.0.1", choices=["127.0.0.1"])
    server.add_argument("--port", default=8104, type=int)
    args = parser.parse_args()
    if args.command == "serve":
        serve(args.port)
    else:
        baseline()


if __name__ == "__main__":
    main()
