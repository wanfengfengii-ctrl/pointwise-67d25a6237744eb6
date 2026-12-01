import json
from uuid import uuid4

from exhibit_core import Problem, json_text, transaction


class RecordStore:
    def __init__(self, path):
        self.path = path

    def initialize(self):
        with transaction(self.path, write=True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS closing_records (
                record_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL UNIQUE REFERENCES sessions(session_id),
                document TEXT NOT NULL
            )''')

    def insert_once(self, session_id, contents):
        with transaction(self.path, write=True) as db:
            row = db.execute('SELECT document FROM closing_records WHERE session_id = ?', (session_id,)).fetchone()
            if row is not None:
                return json.loads(row['document'])
            record_id = f'record-{uuid4().hex}'
            document = {**contents, 'record_id': record_id, 'session_id': session_id}
            db.execute('INSERT INTO closing_records VALUES (?, ?, ?)',
                       (record_id, session_id, json_text(document)))
            return document

    def get(self, record_id):
        with transaction(self.path) as db:
            row = db.execute('SELECT document FROM closing_records WHERE record_id = ?', (record_id,)).fetchone()
            if row is None:
                raise Problem(404, 'record_not_found', f'Unknown closing record {record_id}.')
            return json.loads(row['document'])
