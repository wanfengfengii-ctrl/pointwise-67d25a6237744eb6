from dataclasses import dataclass
from uuid import uuid4

from editorial.sections import Section, parse_sections
from exhibit_core import fields, text


@dataclass(frozen=True)
class Draft:
    draft_id: str
    title: str
    sections: tuple[Section, ...]
    based_on: str | None = None

    @classmethod
    def from_wire(cls, document):
        return cls(document['draft_id'], document['title'], parse_sections(document['sections']),
                   document['based_on'])

    def to_wire(self):
        return {'draft_id': self.draft_id, 'title': self.title, 'based_on': self.based_on,
                'sections': [section.to_wire() for section in self.sections]}


def _edit(draft_id, document, based_on):
    fields(document, {'title', 'sections'})
    return Draft(draft_id, text(document['title'], 'title'), parse_sections(document['sections']), based_on)


def create_draft(store, document, *, based_on=None, fixed_id=None):
    draft = _edit(fixed_id or f'draft-{uuid4().hex}', document, based_on)
    return Draft.from_wire(store.save_draft(draft.draft_id, draft.to_wire(), create=True))


def save_draft(store, draft_id, document):
    current = get_draft(store, draft_id)
    draft = _edit(draft_id, document, current.based_on)
    return Draft.from_wire(store.save_draft(draft_id, draft.to_wire()))


def get_draft(store, draft_id):
    return Draft.from_wire(store.load_draft(draft_id))
