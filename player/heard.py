from dataclasses import dataclass

from exhibit_core import Problem
from media.stream import AudibleBeat, same_sound


@dataclass(frozen=True)
class Origin:
    script_id: str
    section_id: str
    beat: int

    def to_wire(self):
        return {'script_id': self.script_id, 'section_id': self.section_id, 'beat': self.beat}


@dataclass(frozen=True)
class HeardBeat:
    sequence: int
    audio: AudibleBeat
    origin: Origin | None

    def to_wire(self):
        return {'sequence': self.sequence, 'audio': self.audio.to_wire(),
                'origin': self.origin.to_wire() if self.origin is not None else None}


@dataclass(frozen=True)
class HeardSnapshot:
    session_id: str
    program_id: str
    script_ids: tuple[str, ...]
    selected_script: str | None
    expected_count: int | None
    beats: tuple[HeardBeat, ...]

    @property
    def played_count(self):
        return len(self.beats)

    @property
    def complete(self):
        return self.expected_count is not None and self.expected_count == self.played_count

    def to_wire(self):
        return {'session_id': self.session_id, 'program_id': self.program_id,
                'script_ids': list(self.script_ids), 'selected_script': self.selected_script,
                'expected_count': self.expected_count, 'played_count': self.played_count,
                'complete': self.complete, 'beats': [beat.to_wire() for beat in self.beats]}


def describe_beat(track, sequence, actual):
    if track is None:
        return HeardBeat(sequence, actual, None)
    if sequence > len(track.beats):
        raise Problem(409, 'inconsistent_playback', 'Actual playback extends beyond the selected script.')
    source = track.beats[sequence - 1]
    if not same_sound(source.audio, actual):
        raise Problem(409, 'inconsistent_playback', 'Actual playback differs from the selected script.')
    return HeardBeat(sequence, actual, Origin(track.script_id, source.section_id, source.beat))


def project_heard(state):
    package = state.package
    track = package.track(state.selected_script) if state.selected_script is not None else None
    beats = tuple(describe_beat(track, sequence, audio) for sequence, audio in enumerate(state.played, 1))
    return HeardSnapshot(package.session_id, package.program_id, package.script_ids, state.selected_script,
                         len(track.beats) if track is not None else None, beats)


def read_heard(sessions, session_id):
    return project_heard(sessions.read(session_id))
