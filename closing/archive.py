from dataclasses import dataclass

from closing.eligibility import check_close_eligibility
from closing.provenance import RecordBeat, build_record_beats
from player.heard import read_heard


@dataclass(frozen=True)
class ClosingRecord:
    record_id: str
    session_id: str
    program_id: str
    selected_script: str
    beats: tuple[RecordBeat, ...]

    @classmethod
    def from_wire(cls, document):
        beats = tuple(RecordBeat.from_wire(beat) for beat in document['beats'])
        return cls(document['record_id'], document['session_id'], document['program_id'],
                   document['selected_script'], beats)

    def to_wire(self):
        return {'record_id': self.record_id, 'session_id': self.session_id, 'program_id': self.program_id,
                'selected_script': self.selected_script, 'beats': [beat.to_wire() for beat in self.beats]}


def close_session(sessions, records, session_id):
    snapshot = read_heard(sessions, session_id)
    check_close_eligibility(snapshot)
    contents = {'program_id': snapshot.program_id, 'selected_script': snapshot.selected_script,
                'beats': [beat.to_wire() for beat in build_record_beats(snapshot)]}
    return ClosingRecord.from_wire(records.insert_once(session_id, contents))
