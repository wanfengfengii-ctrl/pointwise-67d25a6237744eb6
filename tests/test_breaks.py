import unittest

from tests.fixture import ExhibitionCase, section, trace


class BreakOrderTests(ExhibitionCase):
    """Hall-wide break orders: opening permission, application, pause and resume."""

    def scores(self):
        layouts = {"S": [("intro", "AB"), ("tail", "CD")],
                   "T": [("intro", "ABC"), ("tail", "D")]}
        assets_in = {letter: self.sound(letter) for letter in "ABCD"}
        scripts = {}
        for name, layout in layouts.items():
            sections = [section(key, [assets_in[letter] for letter in text]) for key, text in layout]
            scripts[name] = self.install_script(name, sections)
        self.program(list(scripts.values()))
        return scripts

    def permitted(self, scripts, sections=("intro",)):
        opened = self.request(self.editor, "POST", "/open", {
            "program_id": "wharf",
            "break_sections": {script_id: list(sections) for script_id in scripts.values()},
        }, status=201)
        return self.request(self.editor, "GET", f"/packages/{opened['session_id']}")

    def apply(self, session_id, first, last, *, break_id="rest", status=None, error=None):
        body = {"session_id": session_id, "break_id": break_id,
                "inclusive_from": first, "inclusive_to": last}
        return self.request(self.site, "POST", "/breaks", body, status=status or 201, error=error)

    def test_application_replay_keeps_original_status_and_body(self):
        scripts = self.scores()
        package = self.permitted(scripts)
        session_id = package["session_id"]
        self.receive(package)
        self.advance(session_id)
        body = {"session_id": session_id, "break_id": "rest", "inclusive_from": 2, "inclusive_to": 3}
        first, receipt = self.site.request("POST", "/breaks", body)
        self.assertIn(first, (201, 202))
        self.assertIn(receipt["policy"], ("fixed", "per_script"))
        self.assertEqual(receipt["points_by_script"], {scripts["S"]: [2], scripts["T"]: [3]})
        self.assertEqual(self.site.request("POST", "/breaks", body), (first, receipt))

    def test_same_id_with_other_window_conflicts(self):
        scripts = self.scores()
        package = self.permitted(scripts)
        session_id = package["session_id"]
        self.receive(package)
        self.advance(session_id)
        self.apply(session_id, 2, 3)
        self.apply(session_id, 2, 4, status=409, error="break_conflict")
        second = self.permitted(scripts)
        self.receive(second)
        self.apply(second["session_id"], 2, 3, status=409, error="break_conflict")

    def test_window_errors(self):
        scripts = self.scores()
        package = self.permitted(scripts)
        session_id = package["session_id"]
        self.receive(package)
        self.advance(session_id)
        self.apply(session_id, 1, 3, break_id="a", status=409, error="break_window_invalid")
        self.apply(session_id, 3, 2, break_id="b", status=400, error="invalid_request")

    def test_unpermitted_window_occupies_no_id(self):
        scripts = self.scores()
        package = self.permitted(scripts, ("intro",))
        session_id = package["session_id"]
        self.receive(package)
        self.advance(session_id)
        # "intro" ends at beat 2 in S and beat 3 in T; a window [3,4] leaves S with no point.
        self.apply(session_id, 3, 4, status=409, error="break_point_unavailable")
        self.request(self.site, "GET", "/breaks/rest", status=404, error="break_not_found")

    def test_pause_then_resume_and_archive(self):
        scripts = self.scores()
        package = self.permitted(scripts)
        session_id = package["session_id"]
        self.receive(package)
        self.advance(session_id)
        self.apply(session_id, 2, 3)
        self.assertEqual(self.advance(session_id)["status"], "played")
        self.assertEqual(self.advance(session_id)["status"], "waiting_for_break_choice")
        self.choose(session_id, scripts["S"])
        step = self.advance(session_id)
        self.assertEqual((step["status"], step["played_count"], step["beat"]), ("paused", 2, None))
        view = self.request(self.site, "GET", "/breaks/rest")
        self.assertEqual((view["state"], view["pause_after"]), ("paused", 2))
        # A paused session holds position and refuses to close until resumed.
        self.assertEqual(self.advance(session_id)["status"], "paused")
        self.request(self.site, "POST", "/close", {"session_id": session_id},
                     status=409, error="playback_incomplete")
        resumed = self.request(self.site, "POST", "/breaks/rest/resume", {"session_id": session_id})
        self.assertEqual(resumed["state"], "resumed")
        record = self.finish_and_close(session_id)
        self.assertEqual(trace(record["beats"]), [
            [1, "AAAA", "intro", 1], [2, "BBBB", "intro", 2],
            [3, "CCCC", "tail", 1], [4, "DDDD", "tail", 2],
        ])

    def test_paused_session_refuses_selection(self):
        scripts = self.scores()
        package = self.permitted(scripts)
        session_id = package["session_id"]
        self.receive(package)
        self.advance(session_id)
        self.apply(session_id, 2, 3)
        self.assertEqual(self.advance(session_id)["status"], "played")
        self.assertEqual(self.advance(session_id)["status"], "waiting_for_break_choice")
        self.choose(session_id, scripts["T"])
        # T's earliest point is 3, so one more beat plays before the pause.
        self.assertEqual(self.advance(session_id)["status"], "played")
        self.assertEqual(self.advance(session_id)["status"], "paused")
        self.request(self.site, "POST", "/choose",
                     {"session_id": session_id, "script_id": scripts["T"]},
                     status=409, error="break_paused")

    def test_unknown_session_order_and_wrong_session(self):
        scripts = self.scores()
        package = self.permitted(scripts)
        session_id = package["session_id"]
        self.receive(package)
        self.advance(session_id)
        self.apply("session-unknown", 2, 3, status=404, error="session_not_found")
        self.request(self.site, "GET", "/breaks/nope", status=404, error="break_not_found")
        self.request(self.site, "POST", "/breaks/nope/resume", {"session_id": session_id},
                     status=404, error="break_not_found")
        self.apply(session_id, 2, 3, break_id="fine")
        self.request(self.site, "POST", "/breaks/fine/resume",
                     {"session_id": "session-unknown"}, status=409, error="break_conflict")

    def test_single_script_opening_rejects_permission(self):
        script_id = self.install_script("S", [section("intro", [self.sound("A")])])
        self.program([script_id])
        self.request(self.editor, "POST", "/open", {
            "program_id": "wharf", "break_sections": {script_id: ["intro"]},
        }, status=409, error="break_permission_ineligible")

    def test_illegal_section_tails_do_not_issue(self):
        scripts = self.scores()
        issued = self.request(self.editor, "GET", "/packages")
        for bad in ("tail", "missing"):
            with self.subTest(section_id=bad):
                self.request(self.editor, "POST", "/open", {
                    "program_id": "wharf",
                    "break_sections": {scripts["S"]: [bad], scripts["T"]: ["intro"]},
                }, status=409, error="break_permission_ineligible")
                self.assertEqual(self.request(self.editor, "GET", "/packages"), issued)

    def finish_and_close(self, session_id):
        for _ in range(8):
            step = self.advance(session_id)
            if step["status"] == "finished":
                break
        else:
            self.fail("The session never finished after resuming a break.")
        return self.close_session(session_id)


if __name__ == "__main__":
    unittest.main()
