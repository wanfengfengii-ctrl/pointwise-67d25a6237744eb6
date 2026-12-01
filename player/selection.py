from dataclasses import dataclass, replace

from exhibit_core import Problem
from player.heard import HeardSnapshot, project_heard
from player.session_store import SessionChange


@dataclass(frozen=True)
class SelectionResult:
    snapshot: HeardSnapshot

    def to_wire(self):
        return self.snapshot.to_wire()


def choose_script(sessions, breaks, session_id, script_id):
    def before(db, state):
        if breaks.blocking(db, session_id):
            raise Problem(409, 'break_paused', 'Resume the paused break order before choosing a script.')
        return None

    def choose(state):
        if len(state.package.tracks) == 1:
            raise Problem(409, 'single_script', 'A single-script session starts with its script fixed.')
        if state.selected_script is not None:
            raise Problem(409, 'already_selected', 'The session has already chosen a script.')
        state.package.track(script_id)
        selected = replace(state, selected_script=script_id)
        return SessionChange(SelectionResult(project_heard(selected)), select=script_id)

    def after(db, state, change):
        breaks.confirm_on_selection(db, session_id, script_id)

    return sessions.apply(session_id, choose, before=before, after=after)
