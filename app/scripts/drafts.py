from dataclasses import asdict, dataclass
import json

from app.scripts.fragments import Fragment, fragment_payload, register_fragments
from app.scripts.obligations import Obligation, validate_obligations
from app.service import Problem, SEATS, fields, json_text, text, transaction


@dataclass(frozen=True)
class DraftRevision:
    revision_id: str
    obligations: tuple[Obligation, ...]
    fragments: dict[str, Fragment]
    choices: dict[str, tuple[str, ...]]

    @property
    def obligation_ids(self):
        return tuple(item.id for item in self.obligations)


def parse_choices(value):
    fields(value, *SEATS)
    choices = {}
    for seat in SEATS:
        if not isinstance(value[seat], list):
            raise Problem(400, 'invalid_choices', seat=seat)
        identifiers = tuple(text(item, 'fragment_id') for item in value[seat])
        if len(identifiers) != len(set(identifiers)):
            raise Problem(400, 'duplicate_choice', seat=seat)
        choices[seat] = identifiers
    return choices


def decode_draft(value):
    fields(value, 'revision_id', 'obligations', 'fragments', 'choices')
    revision_id = text(value['revision_id'], 'revision_id')
    obligations = validate_obligations(value['obligations'])
    fragments = register_fragments(value['fragments'], {item.id for item in obligations})
    choices = parse_choices(value['choices'])
    for seat in SEATS:
        for fragment_id in choices[seat]:
            if fragment_id not in fragments:
                raise Problem(400, 'unknown_fragment', seat=seat, fragment_id=fragment_id)
    return DraftRevision(revision_id, obligations, fragments, choices)


def encode_draft(draft):
    return {
        'revision_id': draft.revision_id,
        'obligations': [asdict(item) for item in draft.obligations],
        'fragments': [fragment_payload(item) for item in draft.fragments.values()],
        'choices': {seat: list(draft.choices[seat]) for seat in SEATS},
    }


def initialize_drafts(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS drafts (
        revision_id TEXT PRIMARY KEY NOT NULL,
        payload TEXT NOT NULL
    )''')


def create_draft(connection, value):
    draft = decode_draft(value)
    payload = json_text(encode_draft(draft))
    with transaction(connection):
        row = connection.execute('SELECT payload FROM drafts WHERE revision_id = ?',
                                 (draft.revision_id,)).fetchone()
        if row is None:
            connection.execute('INSERT INTO drafts VALUES (?, ?)', (draft.revision_id, payload))
        elif row['payload'] != payload:
            raise Problem(409, 'revision_conflict')
    return draft


def get_draft(connection, revision_id):
    row = connection.execute('SELECT payload FROM drafts WHERE revision_id = ?', (revision_id,)).fetchone()
    if row is None:
        raise Problem(404, 'draft_not_found')
    return decode_draft(json.loads(row['payload']))
