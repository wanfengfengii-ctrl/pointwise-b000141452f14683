from dataclasses import dataclass
import json

from app.scripts.drafts import DraftRevision, decode_draft, encode_draft, get_draft
from app.service import Problem, json_text, transaction


@dataclass(frozen=True)
class FrozenScript:
    revision: DraftRevision


def encode_frozen_script(script):
    return encode_draft(script.revision)


def decode_frozen_script(payload):
    return FrozenScript(decode_draft(payload))


def initialize_frozen_scripts(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS frozen_scripts (
        revision_id TEXT PRIMARY KEY NOT NULL REFERENCES drafts(revision_id),
        payload TEXT NOT NULL
    )''')


def _find(connection, revision_id):
    row = connection.execute('SELECT payload FROM frozen_scripts WHERE revision_id = ?',
                             (revision_id,)).fetchone()
    if row is None:
        return None
    return decode_frozen_script(json.loads(row['payload']))


def freeze_revision(connection, revision_id):
    with transaction(connection):
        existing = _find(connection, revision_id)
        if existing is not None:
            return existing
        script = FrozenScript(get_draft(connection, revision_id))
        connection.execute('INSERT INTO frozen_scripts VALUES (?, ?)',
                           (revision_id, json_text(encode_frozen_script(script))))
        return script


def get_frozen_revision(connection, revision_id):
    script = _find(connection, revision_id)
    if script is None:
        raise Problem(404, 'frozen_revision_not_found')
    return script
