from dataclasses import dataclass

from media.assets import decode_value, encode_value
from media.pauses import Pause


@dataclass(frozen=True)
class AudibleBeat:
    value: bytes | Pause

    def to_wire(self):
        return encode_value(self.value)


def parse_audible(document):
    return AudibleBeat(decode_value(document))


def resolve_beat(assets, asset_id):
    return AudibleBeat(assets.get(asset_id).value)


def read_beats(assets, asset_ids):
    resolved = {}
    ordered = []
    for asset_id in asset_ids:
        if asset_id not in resolved:
            resolved[asset_id] = resolve_beat(assets, asset_id)
        ordered.append(resolved[asset_id])
    return tuple(ordered)


def same_sound(first, second):
    return first.value == second.value
