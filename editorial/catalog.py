from dataclasses import dataclass

from editorial.drafts import Draft, get_draft
from editorial.sections import BeatReference, enumerate_beats
from exhibit_core import Problem
from media.stream import AudibleBeat, parse_audible, read_beats


@dataclass(frozen=True)
class CatalogBeat:
    reference: BeatReference
    audio: AudibleBeat

    @classmethod
    def from_wire(cls, document):
        reference = BeatReference(document['section_id'], document['beat'], document['asset_id'])
        return cls(reference, parse_audible(document['audio']))

    def to_wire(self):
        reference = self.reference
        return {'section_id': reference.section_id, 'beat': reference.beat,
                'asset_id': reference.asset_id, 'audio': self.audio.to_wire()}


@dataclass(frozen=True)
class FrozenScript:
    script_id: str
    draft: Draft
    catalog: tuple[CatalogBeat, ...]

    @classmethod
    def from_wire(cls, document):
        catalog = tuple(CatalogBeat.from_wire(row) for row in document['catalog'])
        return cls(document['script_id'], Draft.from_wire(document['draft']), catalog)

    def to_wire(self):
        return {'script_id': self.script_id, 'draft': self.draft.to_wire(),
                'catalog': [beat.to_wire() for beat in self.catalog]}


def freeze_script(store, assets, draft_id, *, fixed_id=None):
    draft = get_draft(store, draft_id)
    references = enumerate_beats(draft.sections)
    try:
        audio = read_beats(assets, (reference.asset_id for reference in references))
    except Problem as exc:
        if exc.code != 'asset_not_found':
            raise
        raise Problem(422, 'missing_asset', exc.detail) from exc
    catalog = [CatalogBeat(reference, value).to_wire() for reference, value in zip(references, audio, strict=True)]
    return FrozenScript.from_wire(store.publish(draft.to_wire(), catalog, fixed_id=fixed_id))


def get_frozen_script(store, script_id):
    return FrozenScript.from_wire(store.load_version(script_id))
