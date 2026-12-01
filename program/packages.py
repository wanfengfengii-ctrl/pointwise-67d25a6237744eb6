from dataclasses import dataclass

from exhibit_core import Problem, array, fields, text
from media.stream import AudibleBeat, parse_audible


@dataclass(frozen=True)
class PackagedBeat:
    section_id: str
    beat: int
    audio: AudibleBeat

    def to_wire(self):
        return {'section_id': self.section_id, 'beat': self.beat, 'audio': self.audio.to_wire()}


@dataclass(frozen=True)
class ScriptTrack:
    script_id: str
    beats: tuple[PackagedBeat, ...]

    def to_wire(self):
        return {'script_id': self.script_id, 'beats': [beat.to_wire() for beat in self.beats]}


@dataclass(frozen=True)
class SessionPackage:
    session_id: str
    program_id: str
    tracks: tuple[ScriptTrack, ...]

    @property
    def script_ids(self):
        return tuple(track.script_id for track in self.tracks)

    def track(self, script_id):
        for track in self.tracks:
            if track.script_id == script_id:
                return track
        raise Problem(422, 'script_not_in_session', f'Script {script_id} is outside this session.')


def build_package(session_id, material):
    tracks = []
    for script in material.scripts:
        beats = tuple(PackagedBeat(row.reference.section_id, row.reference.beat, row.audio)
                      for row in script.catalog)
        tracks.append(ScriptTrack(script.script_id, beats))
    return SessionPackage(session_id, material.program.program_id, tuple(tracks))


def encode_package(package):
    return {'version': 1, 'session_id': package.session_id, 'program_id': package.program_id,
            'tracks': [track.to_wire() for track in package.tracks]}


def _decode_track(document):
    fields(document, {'script_id', 'beats'})
    beats = []
    sections = set()
    active_section = None
    ordinal = 0
    for item in array(document['beats'], 'beats'):
        fields(item, {'section_id', 'beat', 'audio'})
        section_id = text(item['section_id'], 'section_id')
        if section_id != active_section:
            if section_id in sections:
                raise Problem(400, 'invalid_package', 'A section must occupy consecutive beats.')
            sections.add(section_id)
            active_section = section_id
            ordinal = 0
        ordinal += 1
        if type(item['beat']) is not int or item['beat'] != ordinal:
            raise Problem(400, 'invalid_package', 'Section beat numbers must be consecutive from one.')
        beats.append(PackagedBeat(section_id, ordinal, parse_audible(item['audio'])))
    return ScriptTrack(text(document['script_id'], 'script_id'), tuple(beats))


def decode_package(document):
    try:
        fields(document, {'version', 'session_id', 'program_id', 'tracks'})
        if type(document['version']) is not int or document['version'] != 1:
            raise Problem(400, 'invalid_package', 'Unsupported session package version.')
        tracks = tuple(_decode_track(item) for item in array(document['tracks'], 'tracks'))
        if len(tracks) not in (1, 2) or len({track.script_id for track in tracks}) != len(tracks):
            raise Problem(400, 'invalid_package', 'A package requires one or two distinct script tracks.')
        return SessionPackage(text(document['session_id'], 'session_id'),
                              text(document['program_id'], 'program_id'), tracks)
    except Problem as exc:
        if exc.code == 'invalid_package':
            raise
        raise Problem(400, 'invalid_package', exc.detail) from exc
