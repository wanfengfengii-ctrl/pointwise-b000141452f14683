from dataclasses import dataclass
import json

from app.issuing.tickets import Ticket, decode_ticket
from app.service import Problem, json_text, seat_id, transaction


@dataclass(frozen=True)
class HeldTicket:
    ticket: Ticket
    original: dict


def initialize_held_tickets(connection, local_seat):
    seat_id(local_seat)
    with transaction(connection):
        connection.execute('''CREATE TABLE IF NOT EXISTS seat_config (
            singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
            seat TEXT NOT NULL CHECK (seat IN ('E', 'W'))
        )''')
        connection.execute('''CREATE TABLE IF NOT EXISTS held_tickets (
            scene_id TEXT PRIMARY KEY NOT NULL,
            payload TEXT NOT NULL
        )''')
        connection.execute('INSERT OR IGNORE INTO seat_config VALUES (1, ?)', (local_seat,))
        row = connection.execute('SELECT seat FROM seat_config WHERE singleton = 1').fetchone()
        if row['seat'] != local_seat:
            raise Problem(409, 'seat_database_mismatch')


def accept_ticket(connection, local_seat, scene_id, value, key):
    ticket = decode_ticket(value, key)
    if ticket.seat != local_seat or ticket.scene_id != scene_id:
        raise Problem(422, 'ticket_context_mismatch')
    payload = json_text(value)
    with transaction(connection):
        row = connection.execute('SELECT payload FROM held_tickets WHERE scene_id = ?', (scene_id,)).fetchone()
        if row is None:
            connection.execute('INSERT INTO held_tickets VALUES (?, ?)', (scene_id, payload))
            return HeldTicket(ticket, value)
        if row['payload'] != payload:
            raise Problem(409, 'held_ticket_conflict')
        return HeldTicket(ticket, json.loads(row['payload']))


def load_held_ticket(connection, scene_id, key):
    row = connection.execute('SELECT payload FROM held_tickets WHERE scene_id = ?', (scene_id,)).fetchone()
    if row is None:
        raise Problem(404, 'held_ticket_not_found')
    payload = json.loads(row['payload'])
    return HeldTicket(decode_ticket(payload, key), payload)
