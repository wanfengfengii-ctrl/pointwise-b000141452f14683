import json

from app.fulfillment.evidence import verify_return
from app.fulfillment.session import CloseContext
from app.service import Problem, json_text, transaction


def initialize_inbox(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS received_returns (
        scene_id TEXT NOT NULL,
        seat TEXT NOT NULL CHECK (seat IN ('E', 'W')),
        payload TEXT NOT NULL,
        PRIMARY KEY (scene_id, seat)
    )''')


def receive(connection, context: CloseContext, original, key):
    evidence = verify_return(context, original, key)
    scene_id, seat = evidence.receipt.scene_id, evidence.receipt.seat
    payload = json_text(original)
    with transaction(connection):
        previous = connection.execute('SELECT payload FROM received_returns WHERE scene_id = ? AND seat = ?',
                                      (scene_id, seat)).fetchone()
        if previous is None:
            connection.execute('INSERT INTO received_returns VALUES (?, ?, ?)', (scene_id, seat, payload))
        elif previous['payload'] != payload:
            raise Problem(409, 'seat_return_conflict')
    return evidence


def list_received(connection, context: CloseContext, key):
    rows = connection.execute('SELECT payload FROM received_returns WHERE scene_id = ? ORDER BY seat',
                              (context.scene_id,))
    return tuple(verify_return(context, json.loads(row['payload']), key) for row in rows)
