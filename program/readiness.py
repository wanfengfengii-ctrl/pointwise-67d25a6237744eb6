from dataclasses import dataclass

from editorial.catalog import FrozenScript, get_frozen_script
from exhibit_core import Problem
from media.stream import read_beats, same_sound
from program.programs import Program, script_choices


@dataclass(frozen=True)
class OpeningMaterial:
    program: Program
    scripts: tuple[FrozenScript, ...]


def resolve_opening(programs, editorial, assets, program_id, requested=None):
    program = programs.get(program_id)
    script_ids = program.script_ids if requested is None else script_choices(requested)
    scripts = []
    for script_id in script_ids:
        try:
            script = get_frozen_script(editorial, script_id)
        except Problem as exc:
            if exc.code != 'script_not_found':
                raise
            raise Problem(422, 'script_not_frozen', f'Opening requires frozen script {script_id}.') from exc
        try:
            audio = read_beats(assets, (beat.reference.asset_id for beat in script.catalog))
        except Problem as exc:
            if exc.code not in {'asset_not_found', 'invalid_audio'}:
                raise
            raise Problem(422, 'opening_material_unavailable', exc.detail) from exc
        if any(not same_sound(beat.audio, value) for beat, value in zip(script.catalog, audio, strict=True)):
            raise Problem(422, 'opening_material_unavailable', f'Material differs from frozen script {script_id}.')
        scripts.append(script)
    return OpeningMaterial(program, tuple(scripts))
