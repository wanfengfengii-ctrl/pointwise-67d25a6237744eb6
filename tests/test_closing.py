from tests.fixture import ExhibitionCase, section, trace


class ClosingTests(ExhibitionCase):
    def test_requires_selection_and_last_actual_beat(self):
        a, b, c = [self.sound(value) for value in 'ABC']
        s = self.install_script('S', [section('S引', [a]), section('S尾', [c])])
        t = self.install_script('T', [section('T引', [a]), section('T尾', [b])])
        session_id = self.begin([s, t])
        body = {'session_id': session_id}
        self.advance(session_id)
        unselected = self.request(self.site, 'POST', '/close', body, status=409, error='choice_required')
        chosen = self.choose(session_id, t)
        unfinished = self.request(self.site, 'POST', '/close', body, status=409, error='playback_incomplete')
        self.assertEqual(self.heard(session_id), chosen)
        for failure in (unselected, unfinished):
            self.assertNotIn('record_id', failure)
        self.advance(session_id)
        record = self.close_session(session_id)
        self.assertEqual(self.close_session(session_id), record)
        self.assertEqual(record['selected_script'], t)
        self.observe('v7', {'T': ['AAAA', 'BBBB'], 'calls': ['unselected', 'before_tail', 'after_tail']},
                     ['choice_required', 'playback_incomplete'], [unselected['error'], unfinished['error']],
                     [[1, 'AAAA', 'T引', 1], [2, 'BBBB', 'T尾', 1]], trace(record['beats']),
                     ['player/heard.py', 'closing/eligibility.py', 'closing/provenance.py', 'closing/records.py'],
                     '已选 T 仍需实际播放尾拍 B 才能签存两拍。')

    def test_both_tracks_exhausted_still_allow_selection(self):
        pause = self.pause()
        s = self.install_script('S', [section('S停顿', [pause])])
        t = self.install_script('T', [section('T停顿', [pause])])
        session_id = self.begin([s, t])
        self.advance(session_id)
        self.assertEqual(self.advance(session_id), {'status': 'waiting_for_choice', 'played_count': 1, 'beat': None})
        self.request(self.site, 'POST', '/close', {'session_id': session_id}, status=409, error='choice_required')
        chosen = self.choose(session_id, t)
        self.assertTrue(chosen['complete'])
        self.assertEqual(self.advance(session_id), {'status': 'finished', 'played_count': 1, 'beat': None})
        record = self.close_session(session_id)
        self.reopen_site()
        self.assertEqual(self.request(self.site, 'GET', f"/lookup/{record['record_id']}"), record)
        self.assertEqual(trace(record['beats']), [[1, 'pause', 'T停顿', 1]])

    def test_empty_script_and_empty_dual_choice(self):
        s = self.install_script('空 S', [])
        t = self.install_script('空 T', [section('空段', [])])
        solo = self.begin([s])
        self.assertEqual(self.advance(solo), {'status': 'finished', 'played_count': 0, 'beat': None})
        self.assertEqual(self.close_session(solo)['beats'], [])
        dual = self.begin([s, t])
        self.assertEqual(self.advance(dual), {'status': 'waiting_for_choice', 'played_count': 0, 'beat': None})
        self.request(self.site, 'POST', '/close', {'session_id': dual}, status=409, error='choice_required')
        self.choose(dual, t)
        archived = self.close_session(dual)
        self.assertEqual((archived['selected_script'], archived['beats']), (t, []))

    def test_original_record_survives_revision_reinitialization_and_reopen(self):
        a, c = [self.sound(value) for value in 'AC']
        s = self.install_script('S', [section('旧出处', [a])])
        session_id = self.begin([s])
        self.advance(session_id)
        first = self.close_session(session_id)
        edit = self.request(self.editor, 'POST', '/revisions', {'script_id': s}, status=201)
        self.request(self.editor, 'PUT', f"/drafts/{edit['draft_id']}",
                     {'title': '新版', 'sections': [section('新出处', [c])]})
        successor = self.freeze(edit['draft_id'])['script_id']
        self.program([successor])
        newer_package = self.open_package()
        self.receive(newer_package)
        newer_id = newer_package['session_id']
        self.advance(newer_id)
        newer_record = self.close_session(newer_id)
        self.hall.command('init', 'site', '--db', str(self.hall.site_db))
        self.hall.stop_authoring()
        self.reopen_site()
        original = self.request(self.site, 'GET', f"/lookup/{first['record_id']}")
        self.assertEqual(original, first)
        self.assertEqual(self.close_session(session_id), first)
        self.assertEqual(original['selected_script'], s)
        unknown = self.request(self.site, 'GET', '/lookup/no-record', status=404, error='record_not_found')
        self.assertNotIn('record_id', unknown)
        self.observe('v8', {'original': 'AAAA', 'revision': 'CCCC', 'lookup': 'original record ID'},
                     [[1, 'AAAA', '旧出处', 1]], trace(original['beats']),
                     [[1, 'CCCC', '新出处', 1]], trace(newer_record['beats']),
                     ['editorial/revisions.py', 'closing/records.py', 'closing/readback.py'],
                     '原案记录实际听到的 A，另场使用新版 C 并生成独立归档。')
