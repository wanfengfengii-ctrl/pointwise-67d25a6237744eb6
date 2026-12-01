import argparse
import base64
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from editorial.catalog import freeze_script
from editorial.drafts import create_draft
from exhibit_core import Problem, json_text
from program.http_service import (
    build_authoring_handler, build_site_handler, initialize_authoring, initialize_site,
    make_server, serve_authoring, serve_site,
)


SAMPLES = Path(__file__).resolve().parent / 'samples'


def load_samples(path):
    assets, editorial, programs, _ = initialize_authoring(path)
    sample_assets = json.loads((SAMPLES / 'assets.json').read_text(encoding='utf-8'))
    sample_program = json.loads((SAMPLES / 'program.json').read_text(encoding='utf-8'))
    for asset_id, document in sample_assets.items():
        assets.register(document, fixed_id=asset_id)
    published = set(editorial.version_ids())
    for item in sample_program['scripts']:
        draft = create_draft(editorial, {'title': item['title'], 'sections': item['sections']},
                             fixed_id=item['draft_id'])
        if item['script_id'] not in published:
            freeze_script(editorial, assets, draft.draft_id, fixed_id=item['script_id'])
    program = programs.save(sample_program['program'], if_absent=True)
    return program.to_wire()


def request_json(base, method, path, document=None):
    payload = None if document is None else json_text(document).encode('utf-8')
    request = Request(base + path, data=payload, method=method,
                      headers={'Content-Type': 'application/json'} if payload is not None else {})
    opener = build_opener(ProxyHandler({}))
    try:
        response = opener.open(request, timeout=15)
    except HTTPError as exc:
        response = exc
    with response:
        return response.code, json.loads(response.read().decode('utf-8'))


@contextmanager
def _http_endpoint(handler):
    with make_server(handler, 0) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            worker.join()


def _ok(base, method, path, document=None, *, status=200):
    actual, response = request_json(base, method, path, document)
    if actual != status:
        raise RuntimeError(f'{method} {path} returned {actual}: {response}')
    return response


def _record_rows(record):
    rows = []
    for beat in record['beats']:
        audio = beat['audio']
        audible = base64.b64decode(audio['payload']).decode('ascii') if audio['kind'] == 'sound' else 'pause'
        rows.append([beat['sequence'], audible, beat['origin']['section_id'], beat['origin']['beat']])
    return rows


def demo():
    with TemporaryDirectory(prefix='yuwan-demo-') as workspace:
        authoring = Path(workspace) / 'authoring.db'
        site = Path(workspace) / 'site.db'
        program = load_samples(authoring)
        selected = program['script_ids'][1]
        with _http_endpoint(build_site_handler(site)) as player:
            with _http_endpoint(build_authoring_handler(authoring)) as editor:
                opened = _ok(editor, 'POST', '/open', {'program_id': program['program_id']}, status=201)
                session_id = opened['session_id']
                package = _ok(editor, 'GET', f'/packages/{session_id}')
                _ok(player, 'POST', '/intake', package)
            command = {'session_id': session_id}
            prefix = [_ok(player, 'POST', '/advance', command) for _ in range(2)]
            choice = _ok(player, 'POST', '/choose', {**command, 'script_id': selected})
            actual_prefix = [played['beat']['audio']['payload'] for played in prefix]
            expected_prefix = ['QUFBQQ==', 'QkJCQg==']
            if actual_prefix != expected_prefix or choice['played_count'] != 2:
                raise RuntimeError('Offline opening did not commit exactly the two shared beats.')
        with _http_endpoint(build_site_handler(site)) as player:
            resumed = _ok(player, 'POST', '/advance', command)
            if resumed['beat']['audio'] != {'kind': 'sound', 'payload': 'Q0NDQw=='}:
                raise RuntimeError('Reopened playback did not resume at the old wharf line.')
            tail = _ok(player, 'POST', '/advance', command)
            if tail['beat']['audio'] != {'kind': 'pause'}:
                raise RuntimeError('The closing pause did not occupy its own beat.')
            record = _ok(player, 'POST', '/close', command)
        with _http_endpoint(build_site_handler(site)) as player:
            readback = _ok(player, 'GET', f"/lookup/{record['record_id']}")
        expected_rows = [[1, 'AAAA', 'T引导', 1], [2, 'BBBB', 'T正文', 1],
                         [3, 'CCCC', 'T正文', 2], [4, 'pause', 'T结语', 1]]
        actual_rows = _record_rows(readback)
        if readback != record or readback['selected_script'] != selected or actual_rows != expected_rows:
            raise RuntimeError('The archived sequence or its frozen origins differ from the sample score.')
        print('POINTWISE_SCENARIO ' + json_text({
            'case_id': 'v6.split_boundary',
            'input': {'program': program['program_id'], 'tracks': package['tracks'], 'choice': selected},
            'expected': expected_prefix, 'actual': actual_prefix,
            'downstream_expected': expected_rows, 'downstream_actual': actual_rows,
            'code_paths': ['program/packages.py', 'player/advance.py', 'player/selection.py',
                           'closing/archive.py', 'closing/readback.py'],
            'oracle': '手排 T 稿的现场顺序。引导一拍，正文两拍，结语停顿一拍。',
        }))
        for sequence, audio, section, ordinal in actual_rows:
            print(f'{sequence} {audio} {section}/{ordinal}')


def main():
    parser = argparse.ArgumentParser(description='榆湾口述史展导听服务')
    commands = parser.add_subparsers(dest='command', required=True)
    for name, port in (('serve-authoring', 8001), ('serve-site', 8002)):
        serve = commands.add_parser(name)
        serve.add_argument('--db', required=True, type=Path)
        serve.add_argument('--port', type=int, default=port)
    initialize = commands.add_parser('init')
    initialize.add_argument('role', choices=['authoring', 'site'])
    initialize.add_argument('--db', required=True, type=Path)
    sample = commands.add_parser('load-samples')
    sample.add_argument('--db', required=True, type=Path)
    commands.add_parser('demo')
    args = parser.parse_args()
    try:
        if args.command == 'serve-authoring':
            serve_authoring(args.db, args.port)
        elif args.command == 'serve-site':
            serve_site(args.db, args.port)
        elif args.command == 'init':
            initializer = initialize_authoring if args.role == 'authoring' else initialize_site
            initializer(args.db)
        elif args.command == 'load-samples':
            print(json_text(load_samples(args.db)))
        else:
            demo()
    except Problem as exc:
        parser.exit(1, json_text(exc.document()) + '\n')


if __name__ == '__main__':
    main()
