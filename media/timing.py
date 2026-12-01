from dataclasses import dataclass
import base64
import binascii

from exhibit_core import Problem


@dataclass(frozen=True)
class BeatSpec:
    payload_bytes: int = 4

    def __post_init__(self):
        if type(self.payload_bytes) is not int or self.payload_bytes < 1:
            raise ValueError('Beat payload size must be a positive integer.')


EXHIBIT_BEAT = BeatSpec()


def validate_payload(payload, spec=EXHIBIT_BEAT):
    if not isinstance(payload, bytes) or len(payload) != spec.payload_bytes:
        raise Problem(400, 'invalid_audio', f'A sound beat requires {spec.payload_bytes} bytes.')
    return payload


def decode_payload(encoded, spec=EXHIBIT_BEAT):
    if not isinstance(encoded, str):
        raise Problem(400, 'invalid_audio', 'A sound payload must be a Base64 string.')
    try:
        payload = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise Problem(400, 'invalid_audio', 'A sound payload must be valid Base64.') from exc
    return validate_payload(payload, spec)


def encode_payload(payload):
    return base64.b64encode(validate_payload(payload)).decode('ascii')
