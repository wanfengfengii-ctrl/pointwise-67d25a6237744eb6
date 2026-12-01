import json
from uuid import uuid4

from exhibit_core import Problem, json_text, transaction
from program.packages import build_package, decode_package, encode_package
from program.readiness import read_break_sections, resolve_opening


class DispatchStore:
    def __init__(self, path, programs, editorial, assets):
        self.path = path
        self.programs = programs
        self.editorial = editorial
        self.assets = assets

    def initialize(self):
        with transaction(self.path, write=True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS dispatches (
                session_id TEXT PRIMARY KEY, package TEXT NOT NULL
            )''')

    def open_session(self, program_id, requested=None, break_sections=None):
        material = resolve_opening(self.programs, self.editorial, self.assets, program_id, requested)
        permission = read_break_sections(material, break_sections) if break_sections is not None else None
        session_id = f'session-{uuid4().hex}'
        package = build_package(session_id, material, permission)
        with transaction(self.path, write=True) as db:
            db.execute('INSERT INTO dispatches VALUES (?, ?)', (session_id, json_text(encode_package(package))))
        return package

    def get_package(self, session_id):
        with transaction(self.path) as db:
            row = db.execute('SELECT package FROM dispatches WHERE session_id = ?', (session_id,)).fetchone()
            if row is None:
                raise Problem(404, 'package_not_found', f'Unknown issued session {session_id}.')
            return decode_package(json.loads(row['package']))

    def issued_ids(self):
        with transaction(self.path) as db:
            return [row['session_id'] for row in db.execute('SELECT session_id FROM dispatches ORDER BY session_id')]
