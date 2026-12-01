import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import json
import selectors
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest

from exhibit import request_json


PROJECT = Path(__file__).resolve().parents[1]


class Service:
    def __init__(self, role, path):
        self.process = subprocess.Popen(
            [sys.executable, '-B', 'exhibit.py', f'serve-{role}', '--db', str(path), '--port', '0'],
            cwd=PROJECT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(self.process.stdout, selectors.EVENT_READ)
                if not selector.select(timeout=12):
                    raise TimeoutError(f'{role} did not announce its HTTP port.')
            line = self.process.stdout.readline()
            if not line:
                _, errors = self.process.communicate(timeout=2)
                raise RuntimeError(f'{role} failed to start: {errors.decode(errors="replace")}')
            address = json.loads(line)
            self.base = f"http://127.0.0.1:{address['port']}"
        except BaseException:
            self.stop()
            raise

    def request(self, method, path, body=None):
        return request_json(self.base, method, path, body)

    def stop(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        self.process.stdout.close()
        self.process.stderr.close()


class Hall:
    def __init__(self):
        self.workspace = TemporaryDirectory(prefix='yuwan-regression-')
        self.authoring_db = Path(self.workspace.name) / 'authoring.db'
        self.site_db = Path(self.workspace.name) / 'site.db'
        self.authoring = None
        self.site = None

    def start_authoring(self):
        self.authoring = Service('authoring', self.authoring_db)
        return self.authoring

    def stop_authoring(self):
        if self.authoring is not None:
            self.authoring.stop()
            self.authoring = None

    def start_site(self):
        self.site = Service('site', self.site_db)
        return self.site

    def stop_site(self):
        if self.site is not None:
            self.site.stop()
            self.site = None

    def close(self):
        try:
            self.stop_site()
        finally:
            try:
                self.stop_authoring()
            finally:
                self.workspace.cleanup()

    def command(self, *argv):
        result = subprocess.run([sys.executable, '-B', 'exhibit.py', *argv], cwd=PROJECT,
                                capture_output=True, text=True, timeout=20)
        if result.returncode:
            raise AssertionError(f'{argv} exited {result.returncode}: {result.stderr}')
        return json.loads(result.stdout) if result.stdout else None


@contextmanager
def deferred_post(site, path, body):
    ready = Event()
    release = Event()

    def post():
        ready.set()
        if not release.wait(15):
            raise TimeoutError(f'No delivery order was supplied for {path}.')
        return site.request('POST', path, body)

    with ThreadPoolExecutor(max_workers=1) as workers:
        pending = workers.submit(post)

        def deliver():
            release.set()
            return pending.result(timeout=18)

        try:
            if not ready.wait(5):
                raise TimeoutError(f'Could not queue {path}.')
            yield deliver
        finally:
            release.set()


def section(section_id, asset_ids, label=None):
    return {'section_id': section_id, 'label': section_id if label is None else label,
            'asset_ids': list(asset_ids)}


def audible(beat):
    audio = beat['audio']
    if audio['kind'] == 'pause':
        return 'pause'
    return base64.b64decode(audio['payload'], validate=True).decode('ascii')


def trace(beats):
    projection = []
    for beat in beats:
        origin = beat['origin']
        projection.append([beat['sequence'], audible(beat),
                           origin['section_id'] if origin is not None else None,
                           origin['beat'] if origin is not None else None])
    return projection


class ExhibitionCase(unittest.TestCase):
    def setUp(self):
        self.hall = Hall()
        self.addCleanup(self.hall.close)
        self.editor = self.hall.start_authoring()
        self.site = self.hall.start_site()

    def request(self, service, method, path, document=None, *, status=200, error=None):
        received, body = service.request(method, path, document)
        self.assertEqual(received, status, body)
        if error is not None:
            self.assertEqual(body['error'], error)
        return body

    def sound(self, symbol):
        payload = base64.b64encode(symbol.encode('ascii') * 4).decode('ascii')
        return self.request(self.editor, 'POST', '/assets', {'kind': 'sound', 'payload': payload},
                            status=201)['asset_id']

    def pause(self):
        return self.request(self.editor, 'POST', '/assets', {'kind': 'pause'}, status=201)['asset_id']

    def draft(self, title, sections):
        return self.request(self.editor, 'POST', '/drafts', {'title': title, 'sections': sections}, status=201)

    def freeze(self, draft_id):
        return self.request(self.editor, 'POST', '/freeze', {'draft_id': draft_id}, status=201)

    def install_script(self, title, sections):
        return self.freeze(self.draft(title, sections)['draft_id'])['script_id']

    def program(self, script_ids, program_id='wharf'):
        return self.request(self.editor, 'POST', '/programs',
                            {'program_id': program_id, 'title': '榆湾旧码头', 'script_ids': script_ids})

    def open_package(self, program_id='wharf', script_ids=None):
        body = {'program_id': program_id}
        if script_ids is not None:
            body['script_ids'] = script_ids
        opened = self.request(self.editor, 'POST', '/open', body, status=201)
        return self.request(self.editor, 'GET', f"/packages/{opened['session_id']}")

    def receive(self, package):
        return self.request(self.site, 'POST', '/intake', package)

    def begin(self, script_ids):
        self.program(script_ids)
        package = self.open_package()
        self.receive(package)
        return package['session_id']

    def heard(self, session_id):
        return self.request(self.site, 'GET', f'/heard/{session_id}')

    def advance(self, session_id):
        return self.request(self.site, 'POST', '/advance', {'session_id': session_id})

    def choose(self, session_id, script_id):
        return self.request(self.site, 'POST', '/choose', {'session_id': session_id, 'script_id': script_id})

    def close_session(self, session_id):
        return self.request(self.site, 'POST', '/close', {'session_id': session_id})

    def reopen_site(self):
        self.hall.stop_site()
        self.site = self.hall.start_site()

    def observe(self, case_id, inputs, expected, actual, downstream_expected, downstream_actual, paths, oracle):
        self.assertEqual(actual, expected)
        self.assertEqual(downstream_actual, downstream_expected)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': paths, 'oracle': oracle,
        }, ensure_ascii=False, sort_keys=True))
