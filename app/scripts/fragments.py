from base64 import b64decode
from binascii import Error as Base64Error
from dataclasses import dataclass
from io import BytesIO
import wave

from app.scripts.obligations import validate_qualifications
from app.service import Problem, fields, text


@dataclass(frozen=True)
class Fragment:
    id: str
    text: str
    audio: str
    qualifications: tuple[str, ...]


def _audio(value):
    encoded = text(value, 'audio')
    try:
        raw = b64decode(encoded, validate=True)
        with wave.open(BytesIO(raw), 'rb') as sample:
            frames = sample.getnframes()
            expected = frames * sample.getnchannels() * sample.getsampwidth()
            if frames == 0 or len(sample.readframes(frames)) != expected:
                raise ValueError('empty or truncated audio')
    except (Base64Error, ValueError, wave.Error, EOFError, OverflowError) as error:
        raise Problem(400, 'invalid_audio') from error
    return encoded


def fragment_payload(fragment):
    return {'id': fragment.id, 'text': fragment.text, 'audio': fragment.audio,
            'qualifications': list(fragment.qualifications)}


def register_fragments(value, obligation_ids):
    if not isinstance(value, list):
        raise Problem(400, 'invalid_fragments')
    fragments = {}
    for item in value:
        fields(item, 'id', 'text', 'audio', 'qualifications')
        ident = text(item['id'], 'fragment_id')
        if ident in fragments:
            raise Problem(400, 'duplicate_fragment', fragment_id=ident)
        fragments[ident] = Fragment(
            ident, text(item['text'], 'fragment_text'), _audio(item['audio']),
            validate_qualifications(item['qualifications'], obligation_ids),
        )
    return fragments
