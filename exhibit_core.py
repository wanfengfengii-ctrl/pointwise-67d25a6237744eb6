from contextlib import contextmanager
import json
import sqlite3


class Problem(Exception):
    def __init__(self, status, code, detail):
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail

    def document(self):
        return {'error': self.code, 'detail': self.detail}


def fields(value, required, optional=frozenset()):
    if not isinstance(value, dict):
        raise Problem(400, 'invalid_request', 'Expected a JSON object.')
    missing = required - value.keys()
    extra = value.keys() - required - optional
    if missing or extra:
        raise Problem(400, 'invalid_request',
                      f'Missing fields: {sorted(missing)}. Unknown fields: {sorted(extra)}.')
    return value


def text(value, name):
    if not isinstance(value, str) or not value.strip() or '\x00' in value:
        raise Problem(400, 'invalid_request', f'{name} must be nonempty text.')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise Problem(400, 'invalid_request', f'{name} must be valid Unicode.') from exc
    return value


def array(value, name):
    if not isinstance(value, list):
        raise Problem(400, 'invalid_request', f'{name} must be a JSON array.')
    return value


def json_text(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


@contextmanager
def transaction(path, *, write=False):
    db = sqlite3.connect(path, timeout=12)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys = ON')
        with db:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
    finally:
        db.close()
