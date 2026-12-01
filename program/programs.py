from dataclasses import dataclass
import json

from exhibit_core import Problem, array, fields, json_text, text, transaction


def script_choices(value):
    choices = tuple(text(item, 'script_id') for item in array(value, 'script_ids'))
    if len(choices) not in (1, 2) or len(set(choices)) != len(choices):
        raise Problem(400, 'invalid_choices', 'Supply one or two distinct script IDs.')
    return choices


@dataclass(frozen=True)
class Program:
    program_id: str
    title: str
    script_ids: tuple[str, ...]

    def to_wire(self):
        return {'program_id': self.program_id, 'title': self.title, 'script_ids': list(self.script_ids)}


class ProgramStore:
    def __init__(self, path):
        self.path = path

    def initialize(self):
        with transaction(self.path, write=True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS programs (
                program_id TEXT PRIMARY KEY, title TEXT NOT NULL, script_ids TEXT NOT NULL
            )''')

    def save(self, document, *, if_absent=False):
        fields(document, {'program_id', 'title', 'script_ids'})
        item = Program(text(document['program_id'], 'program_id'), text(document['title'], 'title'),
                       script_choices(document['script_ids']))
        values = (item.program_id, item.title, json_text(item.script_ids))
        with transaction(self.path, write=True) as db:
            if if_absent:
                db.execute('INSERT INTO programs VALUES (?, ?, ?) ON CONFLICT(program_id) DO NOTHING', values)
            else:
                db.execute('''INSERT INTO programs VALUES (?, ?, ?) ON CONFLICT(program_id)
                              DO UPDATE SET title = excluded.title, script_ids = excluded.script_ids''', values)
            return self._get(db, item.program_id)

    def get(self, program_id):
        with transaction(self.path) as db:
            return self._get(db, program_id)

    @staticmethod
    def _get(db, program_id):
        row = db.execute('SELECT title, script_ids FROM programs WHERE program_id = ?', (program_id,)).fetchone()
        if row is None:
            raise Problem(404, 'program_not_found', f'Unknown program {program_id}.')
        return Program(program_id, row['title'], tuple(json.loads(row['script_ids'])))
