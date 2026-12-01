from dataclasses import dataclass

from media.stream import AudibleBeat, parse_audible
from player.heard import Origin


@dataclass(frozen=True)
class RecordBeat:
    sequence: int
    audio: AudibleBeat
    origin: Origin

    @classmethod
    def from_wire(cls, document):
        origin = Origin(**document['origin'])
        return cls(document['sequence'], parse_audible(document['audio']), origin)

    def to_wire(self):
        return {'sequence': self.sequence, 'audio': self.audio.to_wire(), 'origin': self.origin.to_wire()}


def build_record_beats(snapshot):
    return tuple(RecordBeat(beat.sequence, beat.audio, beat.origin) for beat in snapshot.beats)
