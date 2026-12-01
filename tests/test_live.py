from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier

from tests.fixture import ExhibitionCase, audible, deferred_post, section, trace


class LiveTests(ExhibitionCase):
    def test_single_script_places_pause_in_the_actual_sequence(self):
        a, c = [self.sound(value) for value in 'AC']
        pause = self.pause()
        script = self.install_script('单稿', [section('引导', [a]), section('正文', [pause, c])])
        session_id = self.begin([script])
        replies = [self.advance(session_id) for _ in range(3)]
        self.assertEqual([reply['status'] for reply in replies], ['played'] * 3)
        self.assertEqual(self.advance(session_id), {'status': 'finished', 'played_count': 3, 'beat': None})
        expected = [[1, 'AAAA', '引导', 1], [2, 'pause', '正文', 1], [3, 'CCCC', '正文', 2]]
        self.observe('v4', {'sections': [['引导', 'A'], ['正文', ['pause', 'C']]]},
                     expected, trace([reply['beat'] for reply in replies]), expected,
                     trace(self.close_session(session_id)['beats']),
                     ['player/advance.py', 'player/session_store.py', 'closing/archive.py'],
                     '按段手数三个现场序号，停顿占用第二拍。')

    def test_common_audio_ignores_asset_identity_and_waits_for_pause_difference(self):
        a1, a2 = self.sound('A'), self.sound('A')
        self.assertNotEqual(a1, a2)
        b, pause = self.sound('B'), self.pause()
        s = self.install_script('S', [section('S段', [a1, b])])
        t = self.install_script('T', [section('T段', [a2, pause])])
        session_id = self.begin([s, t])
        first = self.advance(session_id)
        self.assertEqual(first['status'], 'played')
        self.assertEqual(audible(first['beat']), 'AAAA')
        snapshot = self.heard(session_id)
        waiting = self.advance(session_id)
        self.assertEqual(waiting['played_count'], 1)
        self.assertIsNone(waiting['beat'])
        self.assertEqual(self.heard(session_id), snapshot)
        selected = self.choose(session_id, t)
        self.assertEqual(trace(selected['beats']), [[1, 'AAAA', 'T段', 1]])
        self.assertEqual(audible(self.advance(session_id)['beat']), 'pause')
        self.observe('v5', {'S': ['AAAA', 'BBBB'], 'T': ['AAAA', 'pause'], 'first_asset_ids_differ': True},
                     'waiting_for_choice', waiting['status'], [[1, 'AAAA', 'T段', 1], [2, 'pause', 'T段', 2]],
                     trace(self.close_session(session_id)['beats']),
                     ['media/stream.py', 'player/advance.py', 'player/heard.py', 'closing/archive.py'],
                     '首拍字节相等，第二拍类别分歧，选 T 后第二拍为停顿。')

    def test_invalid_choice_and_invalid_advance_preserve_state(self):
        a = self.sound('A')
        s = self.install_script('S', [section('S段', [a])])
        t = self.install_script('T', [section('T段', [a])])
        session_id = self.begin([s, t])
        initial = self.heard(session_id)
        self.request(self.site, 'POST', '/choose', {'session_id': session_id, 'script_id': 'outside'},
                     status=422, error='script_not_in_session')
        self.request(self.site, 'POST', '/advance', {'session_id': session_id, 'position': 12},
                     status=400, error='invalid_request')
        self.request(self.site, 'POST', '/advance', {'session_id': 'unknown'}, status=404, error='session_not_found')
        self.request(self.site, 'GET', '/heard/unknown', status=404, error='session_not_found')
        self.assertEqual(self.heard(session_id), initial)
        selected = self.choose(session_id, t)
        for value in (t, s):
            self.request(self.site, 'POST', '/choose', {'session_id': session_id, 'script_id': value},
                         status=409, error='already_selected')
        self.assertEqual(self.heard(session_id), selected)

    def test_offline_reopen_retains_selection_and_origins_for_common_beats(self):
        a, b, c, d = [self.sound(value) for value in 'ABCD']
        s = self.install_script('S', [section('S引', [a, b]), section('S文', [d])])
        t = self.install_script('T', [section('T引', [a, b]), section('T文', [c])])
        session_id = self.begin([s, t])
        self.hall.stop_authoring()
        self.assertEqual([audible(self.advance(session_id)['beat']) for _ in range(2)], ['AAAA', 'BBBB'])
        chosen = self.choose(session_id, t)
        self.assertEqual(chosen['selected_script'], t)
        self.assertEqual(trace(chosen['beats']), [[1, 'AAAA', 'T引', 1], [2, 'BBBB', 'T引', 2]])
        self.reopen_site()
        self.assertEqual(self.heard(session_id), chosen)
        next_beat = self.advance(session_id)['beat']
        self.observe('v6', {'S': ['AB', 'D'], 'T': ['AB', 'C'], 'offline': True, 'chosen': 'T'},
                     [[3, 'CCCC', 'T文', 1]], trace([next_beat]),
                     [[1, 'AAAA', 'T引', 1], [2, 'BBBB', 'T引', 2], [3, 'CCCC', 'T文', 1]],
                     trace(self.close_session(session_id)['beats']),
                     ['program/packages.py', 'player/session_store.py', 'player/selection.py', 'closing/archive.py'],
                     '选 T 前已听 A、B，重开应从 T 文的第一拍 C 接续。')

    def test_same_display_label_with_third_beat_pause_requires_choice(self):
        a, b, c = [self.sound(value) for value in 'ABC']
        pause = self.pause()
        s = self.install_script('S', [section('S同字', [a, b, c], '请看左侧')])
        t = self.install_script('T', [section('T同字', [a, b, pause], '请看左侧')])
        sessions = [(s, self.begin([s, t]), 'CCCC', 'S同字'), (t, self.begin([s, t]), 'pause', 'T同字')]
        self.hall.stop_authoring()
        for selected, session_id, third, source in sessions:
            with self.subTest(third=third):
                for word in ('AAAA', 'BBBB'):
                    self.assertEqual(audible(self.advance(session_id)['beat']), word)
                before = self.heard(session_id)
                self.assertEqual(self.advance(session_id),
                                 {'status': 'waiting_for_choice', 'played_count': 2, 'beat': None})
                self.assertEqual(self.heard(session_id), before)
                self.choose(session_id, selected)
                self.assertEqual(audible(self.advance(session_id)['beat']), third)
                record = self.close_session(session_id)
                self.assertEqual(trace(record['beats']), [[1, 'AAAA', source, 1], [2, 'BBBB', source, 2],
                                                          [3, third, source, 3]])
                self.assertTrue(all(beat['origin']['script_id'] == selected for beat in record['beats']))

    def test_selection_and_advance_in_both_delivery_orders_at_split_boundaries(self):
        a, b, c, d, e = [self.sound(value) for value in 'ABCDE']
        s = self.install_script('S', [section('S引', [a, b]), section('S文', [e])])
        t = self.install_script('T', [section('T引', [a]), section('T文', [b, c]), section('T尾', [d])])
        sessions = [self.begin([s, t]) for _ in range(2)]
        self.hall.stop_authoring()
        for advance_first, session_id in zip((True, False), sessions, strict=True):
            with self.subTest(advance_first=advance_first):
                body = {'session_id': session_id}
                choice_body = {**body, 'script_id': t}
                self.assertEqual(audible(self.advance(session_id)['beat']), 'AAAA')
                self.assertEqual(self.heard(session_id)['played_count'], 1)
                if advance_first:
                    with deferred_post(self.site, '/choose', choice_body) as deliver:
                        second = self.advance(session_id)
                        status, chosen = deliver()
                    self.assertEqual(status, 200, chosen)
                    self.assertIsNone(second['beat']['origin'])
                    self.assertEqual(chosen['played_count'], 2)
                else:
                    with deferred_post(self.site, '/advance', body) as deliver:
                        chosen = self.choose(session_id, t)
                        status, second = deliver()
                    self.assertEqual(status, 200, second)
                    self.assertEqual(chosen['played_count'], 1)
                    self.assertEqual(second['beat']['origin'], {'script_id': t, 'section_id': 'T文', 'beat': 1})
                self.assertEqual(audible(second['beat']), 'BBBB')
                self.assertEqual(chosen['selected_script'], t)
                self.reopen_site()
                self.assertEqual(trace(self.heard(session_id)['beats']), [[1, 'AAAA', 'T引', 1], [2, 'BBBB', 'T文', 1]])
                self.assertEqual(trace([self.advance(session_id)['beat']]), [[3, 'CCCC', 'T文', 2]])
                self.assertEqual(trace([self.advance(session_id)['beat']]), [[4, 'DDDD', 'T尾', 1]])
                record = self.close_session(session_id)
                self.assertEqual(trace(record['beats']), [[1, 'AAAA', 'T引', 1], [2, 'BBBB', 'T文', 1],
                                                          [3, 'CCCC', 'T文', 2], [4, 'DDDD', 'T尾', 1]])
                self.assertEqual(self.request(self.site, 'GET', f"/lookup/{record['record_id']}"), record)

    def test_overlapping_requests_report_one_commit_order(self):
        a, b, c = [self.sound(value) for value in 'ABC']
        s = self.install_script('S', [section('S头', [a, b])])
        t = self.install_script('T', [section('T头', [a]), section('T尾', [b, c])])
        session_id = self.begin([s, t])
        self.advance(session_id)
        gate = Barrier(2, timeout=8)

        def submit(path, body):
            gate.wait()
            return self.site.request('POST', path, body)

        with ThreadPoolExecutor(max_workers=2) as workers:
            advance = workers.submit(submit, '/advance', {'session_id': session_id})
            choose = workers.submit(submit, '/choose', {'session_id': session_id, 'script_id': t})
            advance_status, played = advance.result(timeout=20)
            choose_status, chosen = choose.result(timeout=20)
        self.assertEqual((advance_status, choose_status), (200, 200))
        self.assertEqual(played['played_count'], 2)
        self.assertIn(chosen['played_count'], (1, 2))
        origin = None if chosen['played_count'] == 2 else {'script_id': t, 'section_id': 'T尾', 'beat': 1}
        self.assertEqual(played['beat']['origin'], origin)
        self.assertEqual(self.heard(session_id)['selected_script'], t)
        self.assertEqual(trace([self.advance(session_id)['beat']]), [[3, 'CCCC', 'T尾', 2]])
        self.assertEqual(trace(self.close_session(session_id)['beats']),
                         [[1, 'AAAA', 'T头', 1], [2, 'BBBB', 'T尾', 1], [3, 'CCCC', 'T尾', 2]])

    def test_shorter_track_waits_at_its_end(self):
        a, b = [self.sound(value) for value in 'AB']
        s = self.install_script('S', [section('S段', [a])])
        t = self.install_script('T', [section('T段', [a, b])])
        session_id = self.begin([s, t])
        self.advance(session_id)
        self.assertEqual(self.advance(session_id), {'status': 'waiting_for_choice', 'played_count': 1, 'beat': None})
        self.choose(session_id, t)
        self.assertEqual(audible(self.advance(session_id)['beat']), 'BBBB')

    def test_intake_rejects_malformed_and_conflicting_packages(self):
        a = self.sound('A')
        s = self.install_script('单稿', [section('第一段', [a])])
        self.program([s])
        package = self.open_package()
        session_id = package['session_id']
        malformed = deepcopy(package)
        malformed['tracks'][0]['beats'][0]['beat'] = 2
        self.request(self.site, 'POST', '/intake', malformed, status=400, error='invalid_package')
        self.request(self.site, 'GET', f'/heard/{session_id}', status=404, error='session_not_found')
        self.receive(package)
        self.advance(session_id)
        self.assertEqual(self.receive(package), self.heard(session_id))
        changed = deepcopy(package)
        changed['tracks'][0]['beats'][0]['audio']['payload'] = 'QkJCQg=='
        self.request(self.site, 'POST', '/intake', changed, status=409, error='package_conflict')
        self.assertEqual(trace(self.heard(session_id)['beats']), [[1, 'AAAA', '第一段', 1]])
