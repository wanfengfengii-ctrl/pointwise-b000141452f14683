from dataclasses import asdict, dataclass
import json

from app.scripts.fragments import Fragment, fragment_payload, register_fragments
from app.scripts.freeze import FrozenScript, decode_frozen_script, encode_frozen_script
from app.scripts.obligations import Obligation, validate_obligations
from app.service import Problem, SEATS, attest, fields, json_text, seat_id, text, verified_body


@dataclass(frozen=True)
class Ticket:
    scene_id: str
    issue_id: str
    revision_id: str
    seat: str
    obligations: tuple[Obligation, ...]
    fragments: tuple[Fragment, ...]


@dataclass(frozen=True)
class IssuedManifest:
    scene_id: str
    issue_id: str
    script: FrozenScript

    def ticket_for(self, seat):
        revision = self.script.revision
        return Ticket(self.scene_id, self.issue_id, revision.revision_id, seat, revision.obligations,
                      tuple(revision.fragments[item] for item in revision.choices[seat]))


def initialize_tickets(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS issued_scenes (
            scene_id TEXT PRIMARY KEY NOT NULL,
            issue_id TEXT UNIQUE NOT NULL,
            revision_id TEXT NOT NULL REFERENCES frozen_scripts(revision_id),
            snapshot TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tickets (
            scene_id TEXT NOT NULL REFERENCES issued_scenes(scene_id),
            seat TEXT NOT NULL CHECK (seat IN ('E', 'W')),
            payload TEXT NOT NULL,
            PRIMARY KEY (scene_id, seat)
        );
    ''')


def build_manifest(scene_id, issue_id, script):
    return IssuedManifest(scene_id, issue_id, script)


def encode_ticket(ticket, key):
    payload = {
        'scene_id': ticket.scene_id, 'issue_id': ticket.issue_id, 'revision_id': ticket.revision_id,
        'seat': ticket.seat, 'obligations': [asdict(item) for item in ticket.obligations],
        'fragments': [fragment_payload(item) for item in ticket.fragments],
    }
    return attest('issued-ticket', payload, key)


def decode_ticket(value, key):
    payload = verified_body('issued-ticket', value, key)
    fields(payload, 'scene_id', 'issue_id', 'revision_id', 'seat', 'obligations', 'fragments')
    obligations = validate_obligations(payload['obligations'])
    fragments = register_fragments(payload['fragments'], {item.id for item in obligations})
    if not fragments:
        raise Problem(422, 'empty_ticket')
    return Ticket(text(payload['scene_id'], 'scene_id'), text(payload['issue_id'], 'issue_id'),
                  text(payload['revision_id'], 'revision_id'), seat_id(payload['seat']),
                  obligations, tuple(fragments.values()))


def store_manifest(connection, manifest, key):
    connection.execute('INSERT INTO issued_scenes VALUES (?, ?, ?, ?)',
                       (manifest.scene_id, manifest.issue_id, manifest.script.revision.revision_id,
                        json_text(encode_frozen_script(manifest.script))))
    tickets = {}
    for seat in SEATS:
        payload = encode_ticket(manifest.ticket_for(seat), key)
        connection.execute('INSERT INTO tickets VALUES (?, ?, ?)',
                           (manifest.scene_id, seat, json_text(payload)))
        tickets[seat] = payload
    return tickets


def get_ticket(connection, scene_id, seat):
    row = connection.execute('SELECT payload FROM tickets WHERE scene_id = ? AND seat = ?',
                             (scene_id, seat)).fetchone()
    if row is None:
        raise Problem(404, 'ticket_not_found')
    return json.loads(row['payload'])


def load_issued_manifest(connection, scene_id):
    row = connection.execute('SELECT issue_id, snapshot FROM issued_scenes WHERE scene_id = ?',
                             (scene_id,)).fetchone()
    if row is None:
        return None
    return IssuedManifest(scene_id, row['issue_id'], decode_frozen_script(json.loads(row['snapshot'])))


def issuing_scene_for_number(connection, issue_id):
    row = connection.execute('SELECT scene_id FROM issued_scenes WHERE issue_id = ?', (issue_id,)).fetchone()
    return None if row is None else row['scene_id']
