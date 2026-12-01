from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import unquote, urlsplit

from closing.archive import close_session
from closing.readback import lookup_record
from closing.records import RecordStore
from editorial.catalog import freeze_script, get_frozen_script
from editorial.drafts import create_draft, get_draft, save_draft
from editorial.revisions import start_revision
from editorial.store import EditorialStore
from exhibit_core import Problem, array, fields, json_text, text
from media.assets import AssetStore
from player.advance import advance_session
from player.breaks import BreakStore, parse_application
from player.heard import read_heard
from player.intake import receive_session
from player.selection import choose_script
from player.session_store import LocalSessions
from program.dispatch import DispatchStore
from program.packages import encode_package
from program.programs import ProgramStore


def initialize_authoring(path):
    assets = AssetStore(path)
    editorial = EditorialStore(path)
    programs = ProgramStore(path)
    dispatch = DispatchStore(path, programs, editorial, assets)
    for store in (assets, editorial, programs, dispatch):
        store.initialize()
    return assets, editorial, programs, dispatch


def initialize_site(path):
    sessions = LocalSessions(path)
    records = RecordStore(path)
    sessions.initialize()
    records.initialize()
    breaks = BreakStore(path, sessions)
    breaks.initialize()
    return sessions, records, breaks


def _identifier(document, key):
    fields(document, {key})
    return text(document[key], key)


def _build_handler(routes):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self._dispatch('GET')

        def do_POST(self):
            self._dispatch('POST')

        def do_PUT(self):
            self._dispatch('PUT')

        def _dispatch(self, method):
            try:
                path = urlsplit(self.path).path.strip('/')
                resource, *parts = path.split('/')
                route = routes.get((method, resource, len(parts)))
                if route is None:
                    raise Problem(404, 'endpoint_not_found', 'Unknown service endpoint.')
                action = route[1]
                arguments = [text(unquote(part), 'path identifier') for part in parts]
                if method in ('POST', 'PUT'):
                    arguments.append(self._read_object())
                result = action(*arguments)
            except Problem as exc:
                self._write_json(exc.status, exc.document())
            else:
                status = result[0] if isinstance(result, tuple) else route[0]
                body = result[1] if isinstance(result, tuple) else result
                self._write_json(status, body)

        def _read_object(self):
            try:
                length = int(self.headers.get('Content-Length', ''))
                if length < 1:
                    raise ValueError('empty body')
                value = json.loads(self.rfile.read(length).decode('utf-8'))
            except (ValueError, RecursionError) as exc:
                raise Problem(400, 'invalid_json', 'Provide a UTF-8 JSON object.') from exc
            if not isinstance(value, dict):
                raise Problem(400, 'invalid_request', 'Provide a JSON object.')
            return value

        def _write_json(self, status, document):
            payload = json_text(document).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, message, *args):
            return

    return Handler


def build_authoring_handler(path):
    assets, editorial, programs, dispatch = initialize_authoring(path)

    def freeze(document):
        draft_id = _identifier(document, 'draft_id')
        return freeze_script(editorial, assets, draft_id).to_wire()

    def revise(document):
        return start_revision(editorial, _identifier(document, 'script_id')).to_wire()

    def open_session(document):
        fields(document, {'program_id'}, {'script_ids', 'break_sections'})
        program_id = text(document['program_id'], 'program_id')
        requested = array(document['script_ids'], 'script_ids') if 'script_ids' in document else None
        permission = document['break_sections'] if 'break_sections' in document else None
        package = dispatch.open_session(program_id, requested, permission)
        return {'session_id': package.session_id, 'program_id': package.program_id,
                'script_ids': list(package.script_ids)}

    return _build_handler({
        ('POST', 'assets', 0): (201, lambda body: assets.register(body).to_wire()),
        ('GET', 'assets', 1): (200, lambda ident: assets.get(ident).to_wire()),
        ('POST', 'drafts', 0): (201, lambda body: create_draft(editorial, body).to_wire()),
        ('GET', 'drafts', 1): (200, lambda ident: get_draft(editorial, ident).to_wire()),
        ('PUT', 'drafts', 1): (200, lambda ident, body: save_draft(editorial, ident, body).to_wire()),
        ('POST', 'revisions', 0): (201, revise),
        ('POST', 'freeze', 0): (201, freeze),
        ('GET', 'scripts', 0): (200, lambda: {'script_ids': editorial.version_ids()}),
        ('GET', 'scripts', 1): (200, lambda ident: get_frozen_script(editorial, ident).to_wire()),
        ('POST', 'programs', 0): (200, lambda body: programs.save(body).to_wire()),
        ('GET', 'programs', 1): (200, lambda ident: programs.get(ident).to_wire()),
        ('POST', 'open', 0): (201, open_session),
        ('GET', 'packages', 0): (200, lambda: {'session_ids': dispatch.issued_ids()}),
        ('GET', 'packages', 1): (200, lambda ident: encode_package(dispatch.get_package(ident))),
    })


def build_site_handler(path):
    sessions, records, breaks = initialize_site(path)

    def choose(document):
        fields(document, {'session_id', 'script_id'})
        return choose_script(sessions, breaks, text(document['session_id'], 'session_id'),
                             text(document['script_id'], 'script_id')).to_wire()

    def apply_break(document):
        session_id, break_id, first, last = parse_application(document)
        return breaks.apply(session_id, break_id, first, last)

    def resume_break(break_id, verb, document):
        if verb != 'resume':
            raise Problem(404, 'endpoint_not_found', 'Unknown service endpoint.')
        fields(document, {'session_id'})
        return breaks.resume(break_id, text(document['session_id'], 'session_id'))

    return _build_handler({
        ('POST', 'intake', 0): (200, lambda body: receive_session(sessions, body).to_wire()),
        ('POST', 'advance', 0): (200, lambda body: advance_session(sessions, breaks, _identifier(body, 'session_id')).to_wire()),
        ('POST', 'choose', 0): (200, choose),
        ('GET', 'heard', 1): (200, lambda ident: read_heard(sessions, ident).to_wire()),
        ('POST', 'breaks', 0): (201, apply_break),
        ('GET', 'breaks', 1): (200, lambda ident: breaks.read(ident)),
        ('POST', 'breaks', 2): (200, lambda ident, verb, body: resume_break(ident, verb, body)),
        ('POST', 'close', 0): (200, lambda body: close_session(sessions, records, _identifier(body, 'session_id')).to_wire()),
        ('GET', 'lookup', 1): (200, lambda ident: lookup_record(records, ident).to_wire()),
    })


def make_server(handler, port):
    return ThreadingHTTPServer(('127.0.0.1', port), handler)


def _serve(handler, port):
    with make_server(handler, port) as server:
        print(json_text({'host': '127.0.0.1', 'port': server.server_port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


def serve_authoring(path, port=8001):
    _serve(build_authoring_handler(path), port)


def serve_site(path, port=8002):
    _serve(build_site_handler(path), port)
