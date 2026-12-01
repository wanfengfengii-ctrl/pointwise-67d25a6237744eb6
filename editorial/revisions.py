from editorial.catalog import get_frozen_script
from editorial.drafts import create_draft


def start_revision(store, script_id):
    source = get_frozen_script(store, script_id)
    return create_draft(store, {
        'title': source.draft.title,
        'sections': [section.to_wire() for section in source.draft.sections],
    }, based_on=source.script_id)
