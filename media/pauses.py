from dataclasses import dataclass, field

from exhibit_core import Problem


@dataclass(frozen=True)
class Pause:
    kind: str = field(default='pause', init=False)

    def to_wire(self):
        return {'kind': self.kind}


def parse_pause(document):
    if document != {'kind': 'pause'}:
        raise Problem(400, 'invalid_audio', 'A pause requires the explicit pause marker alone.')
    return Pause()
