from dataclasses import dataclass

from exhibit_core import Problem, array, fields, text


@dataclass(frozen=True)
class Section:
    section_id: str
    label: str
    asset_ids: tuple[str, ...]

    @classmethod
    def from_wire(cls, document):
        fields(document, {'section_id', 'label', 'asset_ids'})
        asset_ids = tuple(text(asset_id, 'asset_id') for asset_id in array(document['asset_ids'], 'asset_ids'))
        return cls(text(document['section_id'], 'section_id'), text(document['label'], 'label'), asset_ids)

    def to_wire(self):
        return {'section_id': self.section_id, 'label': self.label, 'asset_ids': list(self.asset_ids)}


@dataclass(frozen=True)
class BeatReference:
    section_id: str
    beat: int
    asset_id: str


def parse_sections(value):
    return tuple(Section.from_wire(section) for section in array(value, 'sections'))


def enumerate_beats(sections):
    seen = set()
    references = []
    for section in sections:
        if section.section_id in seen:
            raise Problem(422, 'duplicate_section', f'Duplicate section {section.section_id}.')
        seen.add(section.section_id)
        for index, asset_id in enumerate(section.asset_ids, 1):
            references.append(BeatReference(section.section_id, index, asset_id))
    return tuple(references)
