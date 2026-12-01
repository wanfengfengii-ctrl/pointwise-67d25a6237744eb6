from dataclasses import dataclass
from uuid import uuid4

from exhibit_core import Problem, fields, transaction
from media.pauses import Pause, parse_pause
from media.timing import decode_payload, encode_payload, validate_payload


def decode_value(document):
    fields(document, {'kind'}, {'payload'})
    if document['kind'] == 'pause':
        return parse_pause(document)
    if document['kind'] == 'sound' and 'payload' in document:
        return decode_payload(document['payload'])
    raise Problem(400, 'invalid_audio', 'Provide a sound payload or an explicit pause.')


def encode_value(value):
    if isinstance(value, Pause):
        return value.to_wire()
    return {'kind': 'sound', 'payload': encode_payload(value)}


@dataclass(frozen=True)
class Asset:
    asset_id: str
    value: bytes | Pause

    def to_wire(self):
        return {'asset_id': self.asset_id, **encode_value(self.value)}


class AssetStore:
    def __init__(self, path):
        self.path = path

    def initialize(self):
        with transaction(self.path, write=True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS assets (
                asset_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                payload BLOB,
                CHECK ((kind = 'sound' AND payload IS NOT NULL) OR
                       (kind = 'pause' AND payload IS NULL))
            )''')

    def register(self, document, *, fixed_id=None):
        value = decode_value(document)
        asset_id = fixed_id or f'asset-{uuid4().hex}'
        kind = 'pause' if isinstance(value, Pause) else 'sound'
        payload = None if kind == 'pause' else value
        with transaction(self.path, write=True) as db:
            db.execute('''INSERT INTO assets (asset_id, kind, payload) VALUES (?, ?, ?)
                          ON CONFLICT(asset_id) DO NOTHING''', (asset_id, kind, payload))
            return self._get(db, asset_id)

    def get(self, asset_id):
        with transaction(self.path) as db:
            return self._get(db, asset_id)

    @staticmethod
    def _get(db, asset_id):
        row = db.execute('SELECT kind, payload FROM assets WHERE asset_id = ?', (asset_id,)).fetchone()
        if row is None:
            raise Problem(404, 'asset_not_found', f'Unknown asset {asset_id}.')
        value = Pause() if row['kind'] == 'pause' else validate_payload(row['payload'])
        return Asset(asset_id, value)
