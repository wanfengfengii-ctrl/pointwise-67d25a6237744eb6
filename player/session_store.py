from dataclasses import dataclass
import json
from typing import Generic, TypeVar

from exhibit_core import Problem, json_text, transaction
from media.stream import AudibleBeat, parse_audible
from program.packages import SessionPackage, decode_package, encode_package


@dataclass(frozen=True)
class LiveSession:
    package: SessionPackage
    selected_script: str | None
    played: tuple[AudibleBeat, ...]

    @property
    def position(self):
        return len(self.played)


Result = TypeVar('Result')


@dataclass(frozen=True)
class SessionChange(Generic[Result]):
    result: Result
    append: AudibleBeat | None = None
    select: str | None = None


class LocalSessions:
    def __init__(self, path):
        self.path = path

    def initialize(self):
        with transaction(self.path, write=True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY, package TEXT NOT NULL, selected_script TEXT
            )''')
            db.execute('''CREATE TABLE IF NOT EXISTS actual_beats (
                session_id TEXT NOT NULL REFERENCES sessions(session_id),
                sequence INTEGER NOT NULL CHECK (sequence > 0),
                audio TEXT NOT NULL,
                PRIMARY KEY (session_id, sequence)
            )''')

    def receive(self, package):
        session_id = package.session_id
        encoded = json_text(encode_package(package))
        selected = package.script_ids[0] if len(package.tracks) == 1 else None
        with transaction(self.path, write=True) as db:
            row = db.execute('SELECT package FROM sessions WHERE session_id = ?', (session_id,)).fetchone()
            if row is None:
                db.execute('INSERT INTO sessions VALUES (?, ?, ?)', (session_id, encoded, selected))
            elif row['package'] != encoded:
                raise Problem(409, 'package_conflict', 'This session ID is already bound to another package.')
            return self._load(db, session_id)

    def apply(self, session_id, operation, *, before=None, after=None):
        with transaction(self.path, write=True) as db:
            state = self._load(db, session_id)
            if before is not None:
                preempt = before(db, state)
                if preempt is not None:
                    return preempt
            change = operation(state)
            if change.append is not None:
                db.execute('INSERT INTO actual_beats VALUES (?, ?, ?)',
                           (session_id, state.position + 1, json_text(change.append.to_wire())))
            if change.select is not None:
                db.execute('UPDATE sessions SET selected_script = ? WHERE session_id = ?',
                           (change.select, session_id))
            if after is not None:
                after(db, state, change)
            return change.result

    def read(self, session_id):
        with transaction(self.path) as db:
            return self._load(db, session_id)

    @staticmethod
    def _load(db, session_id):
        header = db.execute('SELECT package, selected_script FROM sessions WHERE session_id = ?',
                            (session_id,)).fetchone()
        if header is None:
            raise Problem(404, 'session_not_found', f'Unknown received session {session_id}.')
        rows = db.execute('SELECT sequence, audio FROM actual_beats WHERE session_id = ? ORDER BY sequence',
                          (session_id,))
        played = []
        for expected, row in enumerate(rows, 1):
            if row['sequence'] != expected:
                raise Problem(409, 'inconsistent_playback', 'The persisted playback sequence has a gap.')
            played.append(parse_audible(json.loads(row['audio'])))
        return LiveSession(decode_package(json.loads(header['package'])), header['selected_script'], tuple(played))
