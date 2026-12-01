from dataclasses import dataclass

from media.stream import same_sound
from player.heard import HeardBeat, describe_beat
from player.session_store import SessionChange


@dataclass(frozen=True)
class AdvanceResult:
    status: str
    played_count: int
    beat: HeardBeat | None = None

    def to_wire(self):
        return {'status': self.status, 'played_count': self.played_count,
                'beat': self.beat.to_wire() if self.beat is not None else None}


def advance_session(sessions, session_id):
    def advance(state):
        position = state.position
        track = None
        if state.selected_script is not None:
            track = state.package.track(state.selected_script)
            if position >= len(track.beats):
                return SessionChange(AdvanceResult('finished', position))
            audio = track.beats[position].audio
        else:
            first, second = state.package.tracks
            if position >= min(len(first.beats), len(second.beats)):
                return SessionChange(AdvanceResult('waiting_for_choice', position))
            audio = first.beats[position].audio
            if not same_sound(audio, second.beats[position].audio):
                return SessionChange(AdvanceResult('waiting_for_choice', position))
        sequence = position + 1
        played = describe_beat(track, sequence, audio)
        return SessionChange(AdvanceResult('played', sequence, played), append=audio)

    return sessions.apply(session_id, advance)
