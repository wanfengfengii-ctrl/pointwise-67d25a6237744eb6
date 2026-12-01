from exhibit_core import Problem


def check_close_eligibility(snapshot):
    if snapshot.selected_script is None:
        raise Problem(409, 'choice_required', 'Choose a script before closing this session.')
    if not snapshot.complete:
        raise Problem(409, 'playback_incomplete', 'Finish playing the selected script before closing.')
    for expected, beat in enumerate(snapshot.beats, 1):
        if beat.sequence != expected or beat.origin is None or beat.origin.script_id != snapshot.selected_script:
            raise Problem(409, 'inconsistent_playback', 'Every sequence must have a selected-script origin.')
