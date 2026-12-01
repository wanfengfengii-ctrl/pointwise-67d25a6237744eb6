from tests.fixture import ExhibitionCase, audible, section


class PreparationTests(ExhibitionCase):
    def test_revision_preserves_frozen_section_and_beat_order(self):
        a, b, c = [self.sound(value) for value in 'ABC']
        draft = self.draft('原访谈', [section('z引导', [b, a, b]), section('m空段', []), section('a正文', [c])])
        first = self.freeze(draft['draft_id'])
        revised = self.request(self.editor, 'POST', '/revisions', {'script_id': first['script_id']}, status=201)
        self.assertEqual(revised['sections'], draft['sections'])
        self.assertEqual(revised['based_on'], first['script_id'])
        self.request(self.editor, 'PUT', f"/drafts/{revised['draft_id']}",
                     {'title': '勘误', 'sections': [section('a新正文', [c]), section('z引导', [a])]})
        second = self.freeze(revised['draft_id'])
        self.assertNotEqual(first['script_id'], second['script_id'])
        self.request(self.editor, 'PUT', f"/drafts/{draft['draft_id']}",
                     {'title': '后续编辑', 'sections': [section('新开头', [a])]})
        frozen = self.request(self.editor, 'GET', f"/scripts/{first['script_id']}")
        self.assertEqual(first, frozen)
        heard = []
        for version in (first, second):
            session_id = self.begin([version['script_id']])
            event = self.advance(session_id)['beat']
            heard.append([audible(event), event['origin']['section_id']])
        catalog = [[beat['section_id'], beat['beat'], audible(beat)] for beat in frozen['catalog']]
        self.observe('v1', {'sections': [['z引导', 'BAB'], ['m空段', ''], ['a正文', 'C']]},
                     [['z引导', 1, 'BBBB'], ['z引导', 2, 'AAAA'], ['z引导', 3, 'BBBB'], ['a正文', 1, 'CCCC']],
                     catalog, [['BBBB', 'z引导'], ['CCCC', 'a新正文']], heard,
                     ['editorial/sections.py', 'editorial/catalog.py', 'program/readiness.py', 'player/advance.py'],
                     '按提交段序手排 BAB、空段、C，勘误版首拍独立改为 C。')

    def test_repeat_initialization_and_sample_load_keep_edits(self):
        path = str(self.hall.authoring_db)
        program = self.hall.command('load-samples', '--db', path)
        draft_id = 'draft-sample-t'
        script_id = 'script-sample-t'
        first = self.request(self.editor, 'GET', f'/scripts/{script_id}')
        edited = self.request(self.editor, 'PUT', f'/drafts/{draft_id}',
                              {'title': '保留的值班编辑', 'sections': [section('新', ['sample-c'])]})
        edited_program = {**program, 'title': '当班题名', 'script_ids': [script_id]}
        self.request(self.editor, 'POST', '/programs', edited_program)
        session_id = self.open_package(program['program_id'])['session_id']
        self.hall.command('init', 'authoring', '--db', path)
        self.assertEqual(self.hall.command('load-samples', '--db', path), edited_program)
        self.hall.stop_authoring()
        self.editor = self.hall.start_authoring()
        self.assertEqual(self.request(self.editor, 'GET', f'/drafts/{draft_id}'), edited)
        self.assertEqual(self.request(self.editor, 'GET', f'/scripts/{script_id}'), first)
        package = self.request(self.editor, 'GET', f'/packages/{session_id}')
        self.assertEqual([track['script_id'] for track in package['tracks']], [script_id])

    def test_invalid_assets_never_register(self):
        for value in ({'kind': 'sound', 'payload': ''}, {'kind': 'sound', 'payload': 'QQ=='},
                      {'kind': 'sound', 'payload': None}, {'kind': 'sound', 'payload': '!!!!'},
                      {'kind': 'pause', 'payload': None}, {'kind': 'unknown'}):
            with self.subTest(value=value):
                error = self.request(self.editor, 'POST', '/assets', value, status=400, error='invalid_audio')
                self.assertNotIn('asset_id', error)
        response = self.request(self.editor, 'POST', '/assets', {'kind': 'sound', 'payload': 'QUFBQQ=='}, status=201)
        self.assertEqual(self.request(self.editor, 'GET', f"/assets/{response['asset_id']}"), response)
        self.request(self.editor, 'GET', '/assets/no-asset', status=404, error='asset_not_found')

    def test_freeze_with_repeated_section_is_rejected(self):
        a = self.sound('A')
        draft = self.draft('重号', [section('同名', []), section('同名', [a])])
        self.request(self.editor, 'POST', '/freeze', {'draft_id': draft['draft_id']},
                     status=422, error='duplicate_section')
        self.assertEqual(self.request(self.editor, 'GET', '/scripts'), {'script_ids': []})

    def test_missing_last_asset_is_atomic_then_can_be_retried(self):
        a, b = [self.sound(value) for value in 'AB']
        old = self.install_script('旧稿', [section('旧稿段', [a])])
        before = self.request(self.editor, 'GET', f'/scripts/{old}')
        draft = self.draft('未齐稿', [section('首段', [a]), section('末段', ['missing-asset'])])
        failed = self.request(self.editor, 'POST', '/freeze', {'draft_id': draft['draft_id']},
                              status=422, error='missing_asset')
        self.assertNotIn('script_id', failed)
        self.assertEqual(self.request(self.editor, 'GET', '/scripts')['script_ids'], [old])
        self.assertEqual(self.request(self.editor, 'GET', f'/scripts/{old}'), before)
        self.request(self.editor, 'PUT', f"/drafts/{draft['draft_id']}",
                     {'title': '已补齐', 'sections': [section('首段', [a]), section('末段', [b])]})
        fixed = self.freeze(draft['draft_id'])
        session_id = self.begin([fixed['script_id']])
        downstream = [audible(self.advance(session_id)['beat']) for _ in range(2)]
        self.observe('v2', {'initial': ['AAAA', 'missing-asset'], 'after_edit': ['AAAA', 'BBBB']},
                     'missing_asset', failed['error'], ['AAAA', 'BBBB'], downstream,
                     ['editorial/catalog.py', 'editorial/store.py', 'player/advance.py'],
                     '末段空缺引用拒绝整稿，补入 B 后按 A、B 实播。')

    def test_open_rejects_working_id_and_keeps_issued_package_fixed(self):
        a, c = [self.sound(value) for value in 'AC']
        draft = self.draft('原稿', [section('原段', [a])])
        frozen = self.freeze(draft['draft_id'])['script_id']
        self.request(self.editor, 'PUT', f"/drafts/{draft['draft_id']}",
                     {'title': '修改稿', 'sections': [section('新段', [c])]})
        second = self.freeze(draft['draft_id'])['script_id']
        self.program([draft['draft_id']])
        failed = self.request(self.editor, 'POST', '/open', {'program_id': 'wharf'},
                              status=422, error='script_not_frozen')
        self.assertEqual(self.request(self.editor, 'GET', '/packages')['session_ids'], [])
        package = self.open_package(script_ids=[frozen])
        self.program([second])
        self.assertEqual(self.request(self.editor, 'GET', '/packages')['session_ids'], [package['session_id']])
        fetched = self.request(self.editor, 'GET', f"/packages/{package['session_id']}")
        self.assertEqual(fetched, package)
        self.receive(fetched)
        playback = self.advance(package['session_id'])['beat']
        self.observe('v3', {'opening_input': 'working draft', 'retry': 'frozen original'},
                     'script_not_frozen', failed['error'], ['AAAA', '原段'],
                     [audible(playback), playback['origin']['section_id']],
                     ['program/readiness.py', 'program/dispatch.py', 'program/packages.py', 'player/advance.py'],
                     '工作稿没有开场资格，成功交付绑定旧版的 A 和原段。')
