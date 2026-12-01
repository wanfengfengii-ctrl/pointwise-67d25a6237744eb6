import json
import sys
import unittest

from tests.fixture import ExhibitionCase, section, trace


class BreakScene(ExhibitionCase):
    def prepare_scores(self, later_common=False):
        layouts = {"S": [("intro", "AB")], "T": [("intro", "ABC")]}
        if later_common:
            layouts["S"].extend([("middle", "CD"), ("tail", "E")])
            layouts["T"].extend([("middle", "D"), ("tail", "E")])
        else:
            layouts["S"].append(("tail", "CD"))
            layouts["T"].append(("tail", "D"))
        assets = {letter: self.sound(letter) for letter in "ABCDE"}
        scripts = {}
        for name, layout in layouts.items():
            sections = [section(key, [assets[letter] for letter in text]) for key, text in layout]
            sections.insert(1, section("empty", []))
            scripts[name] = self.install_script(name, sections)
        self.program(list(scripts.values()))
        return scripts

    def permitted_package(self, scripts, *, later_common=False):
        sections = ["intro", "middle"] if later_common else ["intro"]
        opened = self.request(self.editor, "POST", "/open", {
            "program_id": "wharf", "break_sections": {script_id: sections for script_id in scripts.values()},
        }, status=201)
        session_id = opened["session_id"]
        return self.request(self.editor, "GET", f"/packages/{session_id}")

    def expect_advance(self, session_id, count, status="played"):
        step = self.advance(session_id)
        self.assertEqual((step["status"], step["played_count"]), (status, count), step)
        if status != "played":
            self.assertIsNone(step["beat"])
        return step

    def request_break(self, session_id, first, last):
        body = {"session_id": session_id, "break_id": "rest", "inclusive_from": first, "inclusive_to": last}
        return body, self.site.request("POST", "/breaks", body)

    def check_pause(self, session_id, count):
        self.expect_advance(session_id, count, "paused")
        view = self.request(self.site, "GET", "/breaks/rest")
        self.assertEqual((view["state"], view["pause_after"]), ("paused", count))
        self.expect_advance(session_id, count, "paused")
        return view


class BreakControl(BreakScene):
    def test_ordinary_split_sections(self):
        scripts = self.prepare_scores()
        package = self.open_package()
        session_id = package["session_id"]
        self.receive(package)
        self.hall.stop_authoring()
        for count in (1, 2, 3):
            self.expect_advance(session_id, count)
        self.reopen_site()
        self.assertEqual(self.receive(package)["played_count"], 3)
        self.choose(session_id, scripts["S"])
        self.expect_advance(session_id, 4)
        record = self.close_session(session_id)
        self.assertEqual(trace(record["beats"]), [
            [1, "AAAA", "intro", 1], [2, "BBBB", "intro", 2],
            [3, "CCCC", "tail", 1], [4, "DDDD", "tail", 2],
        ])
        record_id = record["record_id"]
        self.assertEqual(self.request(self.site, "GET", f"/lookup/{record_id}"), record)
        print(json.dumps({"plain_session": session_id, "heard": trace(record["beats"])}))


class BreakExercise(BreakScene):
    def run_split(self, pick):
        scripts = self.prepare_scores()
        package = self.permitted_package(scripts)
        session_id = package["session_id"]
        self.receive(package)
        self.hall.stop_authoring()
        self.expect_advance(session_id, 1)
        rejected, response = self.request_break(session_id, 2, 2)
        self.assertEqual(response[0], 409, response)
        self.request(self.site, "GET", "/breaks/rest", status=404)
        body, original = self.request_break(session_id, 2, 3)
        status, receipt = original
        policy = receipt.get("policy")
        self.assertIn(policy, ("fixed", "per_script"), original)
        self.assertEqual((status, receipt["state"]),
                         (202, "awaiting_choice") if policy == "fixed" else (201, "confirmed"))
        self.assertIsNone(receipt["pause_after"])
        self.assertEqual(receipt["points_by_script"], {scripts["S"]: [2], scripts["T"]: [3]})
        resume = {"session_id": session_id}
        self.request(self.site, "POST", "/breaks/rest/resume", resume, status=409)
        self.expect_advance(session_id, 2)
        self.expect_advance(session_id, 2, "waiting_for_break_choice")
        self.reopen_site()
        self.assertEqual(self.receive(package)["played_count"], 2)
        self.expect_advance(session_id, 2, "waiting_for_break_choice")
        self.choose(session_id, scripts[pick])
        count = 2
        if pick == "T":
            count = 3
            self.expect_advance(session_id, count)
        paused = self.check_pause(session_id, count)
        self.request(self.site, "POST", "/close", resume, status=409)
        self.reopen_site()
        self.assertEqual(self.request(self.site, "GET", "/breaks/rest"), paused)
        resumption = self.request(self.site, "POST", "/breaks/rest/resume", resume)
        self.assertEqual(resumption["state"], "resumed")
        self.reopen_site()
        self.assertEqual(self.site.request("POST", "/breaks", body), original)
        self.request(self.site, "POST", "/breaks", rejected, status=409)
        self.assertEqual(self.request(self.site, "POST", "/breaks/rest/resume", resume), resumption)
        for sequence in range(count + 1, 5):
            self.expect_advance(session_id, sequence)
        record = self.close_session(session_id)
        expected = {
            "S": [[1, "AAAA", "intro", 1], [2, "BBBB", "intro", 2],
                  [3, "CCCC", "tail", 1], [4, "DDDD", "tail", 2]],
            "T": [[1, "AAAA", "intro", 1], [2, "BBBB", "intro", 2],
                  [3, "CCCC", "intro", 3], [4, "DDDD", "tail", 1]],
        }
        self.assertEqual(trace(record["beats"]), expected[pick])
        self.assertEqual(record["selected_script"], scripts[pick])
        print(json.dumps({"policy": policy, "selected": pick, "paused_after": count,
                          "heard": trace(record["beats"])}))

    def test_split_select_s(self):
        self.run_split("S")

    def test_split_select_t(self):
        self.run_split("T")

    def test_later_common_point(self):
        self.check_later_common(2)

    def test_equal_first_points(self):
        self.check_later_common(4)

    def check_later_common(self, first):
        scripts = self.prepare_scores(later_common=True)
        package = self.permitted_package(scripts, later_common=True)
        session_id = package["session_id"]
        self.receive(package)
        self.expect_advance(session_id, 1)
        _, response = self.request_break(session_id, first, 4)
        status, receipt = response
        self.assertEqual(status, 201, response)
        policy = receipt["policy"]
        self.assertIn(policy, ("fixed", "per_script"))
        self.expect_advance(session_id, 2)
        if policy == "per_script" and first == 2:
            self.expect_advance(session_id, 2, "waiting_for_break_choice")
            self.choose(session_id, scripts["S"])
            self.check_pause(session_id, 2)
        else:
            self.assertEqual(receipt["pause_after"], 4)
            self.expect_advance(session_id, 3)
            if first == 2:
                self.choose(session_id, scripts["S"])
            self.expect_advance(session_id, 4)
            self.check_pause(session_id, 4)

    def test_invalid_stop_section_does_not_issue(self):
        scripts = self.prepare_scores()
        issued = self.request(self.editor, "GET", "/packages")
        for bad in ("empty", "tail"):
            with self.subTest(section_id=bad):
                self.request(self.editor, "POST", "/open", {
                    "program_id": "wharf", "break_sections": {scripts["S"]: [bad], scripts["T"]: ["intro"]},
                }, status=409)
                self.assertEqual(self.request(self.editor, "GET", "/packages"), issued)


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--feature"]):
        raise SystemExit("Usage: python3 -B breaks_fixture.py [--feature]")
    case = BreakExercise if sys.argv[1:] else BreakControl
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(case)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
