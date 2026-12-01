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


def _usable_section_tails(script):
    """Section IDs that end before this script's final beat, so a stop is still possible."""
    last = {}
    for index, beat in enumerate(script.catalog, 1):
        last[beat.reference.section_id] = index
    total = len(script.catalog)
    return {section_id for section_id, position in last.items() if position < total}


def read_break_sections(material, raw):
    """Validate the optional opening permission and return it as a per-script mapping."""
    if not isinstance(raw, dict):
        raise Problem(400, 'invalid_request', 'break_sections must be a JSON object.')
    script_ids = {script.script_id for script in material.scripts}
    if len(material.scripts) == 1 and raw:
        raise Problem(409, 'break_permission_ineligible',
                      'break_sections cannot be used for a single-script opening.')
    permission = {}
    for script_id, value in raw.items():
        if not isinstance(script_id, str):
            raise Problem(400, 'invalid_request', 'break_sections keys must be script IDs.')
        if not isinstance(value, list):
            raise Problem(400, 'invalid_request', 'Each break_sections value must be a JSON array.')
        for section_id in value:
            if not isinstance(section_id, str) or not section_id.strip() or '\x00' in section_id:
                raise Problem(400, 'invalid_request', 'Break sections must be nonempty text.')
        if script_id not in script_ids:
            raise Problem(409, 'break_permission_ineligible',
                          f'break_sections names {script_id}, which is not opening in this session.')
        script = next(item for item in material.scripts if item.script_id == script_id)
        available = _usable_section_tails(script)
        for section_id in value:
            if section_id not in available:
                raise Problem(409, 'break_permission_ineligible',
                              f'Section {section_id} in {script_id} is not an eligible section tail.')
        if value:
            permission[script_id] = tuple(sorted(set(value)))
    return permission
