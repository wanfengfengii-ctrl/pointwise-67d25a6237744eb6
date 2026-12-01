import json

from exhibit_core import Problem, fields, json_text, text, transaction

# One hall-wide policy: every break order uses the same rule set.
POLICY = 'per_script'


def section_boundaries(track):
    """Map each section in a frozen track to its last beat position (1-based)."""
    last = {}
    for index, beat in enumerate(track.beats, 1):
        last[beat.section_id] = index
    total = len(track.beats)
    # A section tail is only usable when at least one beat follows it in this script.
    return {section_id: position for section_id, position in last.items() if position < total}


def permitted_points(package, script_id, first, last):
    boundaries = section_boundaries(package.track(script_id))
    sections = package.permitted_sections(script_id)
    points = sorted({boundaries[section_id] for section_id in sections
                     if section_id in boundaries and first <= boundaries[section_id] <= last})
    return points


def _positive_int(document, key):
    value = document[key]
    if type(value) is not int or value < 1:
        raise Problem(400, 'invalid_request', f'{key} must be a positive integer.')
    return value


def parse_application(document):
    fields(document, {'session_id', 'break_id', 'inclusive_from', 'inclusive_to'})
    session_id = text(document['session_id'], 'session_id')
    break_id = text(document['break_id'], 'break_id')
    first = _positive_int(document, 'inclusive_from')
    last = _positive_int(document, 'inclusive_to')
    if first > last:
        raise Problem(400, 'invalid_request', 'The break window is inverted.')
    return session_id, break_id, first, last


def interpret_points(state, package, first, last):
    still_selectable = ([state.selected_script] if state.selected_script is not None
                        else list(package.script_ids))
    points = {script_id: permitted_points(package, script_id, first, last)
              for script_id in still_selectable}
    return still_selectable, points


def resolve_policy_outcome(selected, points):
    """Return (pause_after, state, status) for a freshly accepted order."""
    if selected is not None:
        return points[selected][0], 'confirmed', 201
    if POLICY == 'fixed':
        common = set(points[next(iter(points))])
        for script_id in points:
            common &= set(points[script_id])
        if common:
            return min(common), 'confirmed', 201
        return None, 'awaiting_choice', 202
    earliest = [values[0] for values in points.values()]
    if len(set(earliest)) == 1:
        return earliest[0], 'confirmed', 201
    return None, 'confirmed', 201


def order_view(order):
    return {'session_id': order['session_id'], 'break_id': order['break_id'],
            'inclusive_from': order['inclusive_from'], 'inclusive_to': order['inclusive_to'],
            'policy': order['policy'],
            'points_by_script': {script_id: list(values)
                                 for script_id, values in order['points_by_script'].items()},
            'pause_after': order['pause_after'], 'state': order['state']}


def _encode(order):
    return json_text(order)


class BreakStore:
    def __init__(self, path, sessions):
        self.path = path
        self.sessions = sessions

    def initialize(self):
        with transaction(self.path, write=True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS break_orders (
                break_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, document TEXT NOT NULL
            )''')

    # ---- reading -----------------------------------------------------------------
    @staticmethod
    def _load(db, break_id):
        row = db.execute('SELECT document FROM break_orders WHERE break_id = ?', (break_id,)).fetchone()
        if row is None:
            raise Problem(404, 'break_not_found', f'Unknown break order {break_id}.')
        return json.loads(row['document'])

    @staticmethod
    def _active_orders(db, session_id):
        orders = []
        for row in db.execute('SELECT document FROM break_orders WHERE session_id = ?', (session_id,)):
            order = json.loads(row['document'])
            if order['state'] in ('awaiting_choice', 'confirmed', 'paused'):
                orders.append(order)
        return orders

    @staticmethod
    def _save(db, order):
        db.execute('UPDATE break_orders SET document = ? WHERE break_id = ?',
                   (_encode(order), order['break_id']))

    # ---- applications ------------------------------------------------------------
    def apply(self, session_id, break_id, first, last):
        with transaction(self.path, write=True) as db:
            state = self.sessions._load(db, session_id)
            row = db.execute('SELECT session_id, document FROM break_orders WHERE break_id = ?',
                             (break_id,)).fetchone()
            if row is not None:
                order = json.loads(row['document'])
                if order['session_id'] != session_id:
                    raise Problem(409, 'break_conflict', 'This break order belongs to another session.')
                if (first, last) != (order['inclusive_from'], order['inclusive_to']):
                    raise Problem(409, 'break_conflict', 'This break ID is already bound to another window.')
                return order['original_status'], order['original_body']
            if first <= state.position:
                raise Problem(409, 'break_window_invalid',
                              'The break window must begin after the beats already played.')
            still_selectable, points = interpret_points(state, state.package, first, last)
            for script_id in still_selectable:
                if not points[script_id]:
                    raise Problem(409, 'break_point_unavailable',
                                  f'Script {script_id} has no permitted point inside this window.')
            pause_after, order_state, status = resolve_policy_outcome(
                state.selected_script, points)
            order = {
                'session_id': session_id, 'break_id': break_id,
                'inclusive_from': first, 'inclusive_to': last,
                'policy': POLICY,
                'points_by_script': {script_id: list(values) for script_id, values in points.items()},
                'pause_after': pause_after, 'state': order_state,
                'original_status': status,
                'resume_response': None,
            }
            order['original_body'] = order_view(order)
            db.execute('INSERT INTO break_orders VALUES (?, ?, ?)',
                       (break_id, session_id, _encode(order)))
            return status, order_view(order)

    def resume(self, break_id, session_id):
        with transaction(self.path, write=True) as db:
            order = self._load(db, break_id)
            if order['session_id'] != session_id:
                raise Problem(409, 'break_conflict', 'This break order belongs to another session.')
            stored = order['resume_response']
            if stored is not None:
                if stored['session_id'] == session_id:
                    return 200, order_view(order)
                raise Problem(409, 'break_paused', 'Another session already resumed this break order.')
            if order['state'] != 'paused':
                raise Problem(409, 'break_not_paused', 'Only a paused break order can be resumed.')
            order['state'] = 'resumed'
            order['resume_response'] = order_view(order)
            self._save(db, order)
            return 200, order_view(order)

    def read(self, break_id):
        with transaction(self.path) as db:
            return order_view(self._load(db, break_id))

    # ---- session operations (run inside the caller's transaction) ----------------
    def confirm_on_selection(self, db, session_id, script_id):
        for order in self._active_orders(db, session_id):
            if order['state'] in ('awaiting_choice', 'confirmed') and order['pause_after'] is None:
                points = order['points_by_script'].get(script_id) or []
                if not points:
                    raise Problem(409, 'break_point_unavailable',
                                  f'Script {script_id} has no permitted point in this break window.')
                order['pause_after'] = points[0]
                order['state'] = 'confirmed'
                self._save(db, order)

    def assess(self, db, state, position):
        """Return ('paused', point), ('waiting_for_break_choice', None) or None."""
        paused_point = None
        waiting = False
        for order in self._active_orders(db, state.package.session_id):
            if order['state'] == 'paused':
                paused_point = order['pause_after']
                continue
            if order['pause_after'] is not None:
                if position >= order['pause_after']:
                    order['state'] = 'paused'
                    self._save(db, order)
                    return 'paused', order['pause_after']
            else:
                required = min(point
                               for values in order['points_by_script'].values()
                               for point in values)
                if position + 1 > required:
                    waiting = True
        if paused_point is not None:
            return 'paused', paused_point
        if waiting:
            return 'waiting_for_break_choice', None
        return None

    def blocking(self, db, session_id):
        return any(order['state'] == 'paused' for order in self._active_orders(db, session_id))
