import json
from uuid import uuid4

from exhibit_core import Problem, json_text, transaction


class EditorialStore:
    def __init__(self, path):
        self.path = path

    def initialize(self):
        with transaction(self.path, write=True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS drafts (
                draft_id TEXT PRIMARY KEY, document TEXT NOT NULL
            )''')
            db.execute('''CREATE TABLE IF NOT EXISTS frozen_scripts (
                script_id TEXT PRIMARY KEY,
                draft_id TEXT NOT NULL REFERENCES drafts(draft_id),
                document TEXT NOT NULL
            )''')

    def save_draft(self, draft_id, document, *, create=False):
        with transaction(self.path, write=True) as db:
            if create:
                db.execute('''INSERT INTO drafts VALUES (?, ?)
                              ON CONFLICT(draft_id) DO NOTHING''', (draft_id, json_text(document)))
            else:
                result = db.execute('UPDATE drafts SET document = ? WHERE draft_id = ?',
                                    (json_text(document), draft_id))
                if result.rowcount != 1:
                    raise Problem(404, 'draft_not_found', f'Unknown draft {draft_id}.')
            return self._draft(db, draft_id)

    def load_draft(self, draft_id):
        with transaction(self.path) as db:
            return self._draft(db, draft_id)

    def publish(self, source, catalog, *, fixed_id=None):
        draft_id = source['draft_id']
        script_id = fixed_id or f'script-{uuid4().hex}'
        document = {'script_id': script_id, 'draft': source, 'catalog': catalog}
        with transaction(self.path, write=True) as db:
            if fixed_id is not None:
                existing = db.execute('SELECT document FROM frozen_scripts WHERE script_id = ?',
                                      (script_id,)).fetchone()
                if existing is not None:
                    return json.loads(existing['document'])
            if self._draft(db, draft_id) != source:
                raise Problem(409, 'draft_changed', 'The draft changed while its materials were being checked.')
            db.execute('INSERT INTO frozen_scripts VALUES (?, ?, ?)',
                       (script_id, draft_id, json_text(document)))
        return document

    def load_version(self, script_id):
        with transaction(self.path) as db:
            row = db.execute('SELECT document FROM frozen_scripts WHERE script_id = ?', (script_id,)).fetchone()
            if row is None:
                raise Problem(404, 'script_not_found', f'Unknown frozen script {script_id}.')
            return json.loads(row['document'])

    def version_ids(self):
        with transaction(self.path) as db:
            return [row['script_id'] for row in db.execute('SELECT script_id FROM frozen_scripts ORDER BY script_id')]

    @staticmethod
    def _draft(db, draft_id):
        row = db.execute('SELECT document FROM drafts WHERE draft_id = ?', (draft_id,)).fetchone()
        if row is None:
            raise Problem(404, 'draft_not_found', f'Unknown draft {draft_id}.')
        return json.loads(row['document'])
