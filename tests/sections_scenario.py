from concurrent.futures import ThreadPoolExecutor
import unittest

from rehearsal.transport import segment
from tests.section_fixtures import classroom, post, prepare, sample
from tests.support import call


class SectionScenarios(unittest.TestCase):
    def setUp(self):
        self.room = self.enterContext(classroom())
        self.case = sample()
        self.path = prepare(self.room, self.case)
        self.first = self.show("A")

    def show(self, card, request_id=None, expected=200):
        return post(self.room, self.path + "/shows", {
            "request_id": request_id or "q" + card, "card_id": card,
        }, expected)

    def lose_b(self, when):
        self.room.relay.interrupt(self.case["round_id"], "qB", when)
        self.assertEqual(self.show("B", expected=202)["status"], "pending")

    def mark(self, mark_id):
        status, result = call(self.room.site, "POST", self.path + "/marks", {"mark_id": mark_id})
        self.assertEqual(status, 200, result)
        return result

    def section(self, request_id, mark_id, expected=200):
        return post(self.room, self.path + "/sections", {"request_id": request_id, "mark_id": mark_id}, expected)

    def artifact(self, artifact_id):
        status, actual = call(self.room.teacher, "GET", "/artifacts/" + segment(artifact_id))
        self.assertEqual(status, 200, actual)
        return actual

    def assert_rows(self, part, cut, appearances, beats):
        self.assertEqual(part["cut"], cut)
        self.assertEqual(part["rows"], [
            {"card_id": appearance["card_id"], "appearance_id": appearance["appearance_id"],
             "sequence": appearance["sequence"], "beat_id": beat}
            for appearance, beat in zip(appearances, beats, strict=True)
        ])

    def test_mark_reply_behind_later_lighting(self):
        mark_path = self.path + "/marks"
        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.room.relay.delay_response("POST", mark_path) as delivered:
                mark_reply = pool.submit(call, self.room.relay.url, "POST", mark_path, {"mark_id": "m1"})
                self.assertTrue(delivered.wait(2), "the site did not respond to the mark")
                self.lose_b("after")
            status, mark = mark_reply.result()
        self.assertEqual((status, mark["cut"]), (200, 1))
        first_section = self.section("s1", "m1")
        self.assert_rows(first_section, 1, [self.first], ["h2"])
        self.room.reopen()
        self.assertEqual(self.mark("m1"), mark)
        self.assertEqual(self.section("s1", "m1"), first_section)
        self.assertEqual(self.artifact(first_section["artifact_id"]), first_section)
        self.room.relay.allow_lookup(self.case["round_id"], "qB")
        second = self.show("B")
        self.assertEqual(second["sequence"], 2)
        for index, beat in enumerate(self.case["later_beats"]):
            post(self.room, self.path + "/beats", beat)
            if index == 0:
                preview = post(self.room, self.path + "/preview", {"card_id": "C"})
                self.assertFalse(preview["feasible"])
                self.assertEqual(self.show("C", "blocked-C", expected=409)["status"], "terminated")
        rejected = post(self.room, self.path + "/corrections", {"request_id": "w2", "beat_id": "h2"}, 422)
        self.assertEqual(rejected["status"], "rejected")
        self.assertEqual(self.show("A", "again-A")["appearance_id"], self.first["appearance_id"])
        last = self.show("C")
        final = post(self.room, self.path + "/closings", {"request_id": "end"})
        self.assertEqual(final["section_artifact_ids"], [first_section["artifact_id"]])
        rows = final["rows"]
        self.assertEqual(len(rows), 3)
        self.assertIn(rows[1]["beat_id"], ("h1", "h3"))
        self.assertEqual(rows, [
            {"card_id": row["card_id"], "appearance_id": row["appearance_id"], "beat_id": beat}
            for row, beat in zip((self.first, second, last), ("h2", rows[1]["beat_id"], "h4"), strict=True)
        ])
        self.assertEqual(self.artifact(final["artifact_id"]), final)
        self.assertEqual(self.section("s1", "m1"), first_section)

    def test_lighting_before_mark_is_inside(self):
        self.lose_b("after")
        mark = self.mark("m1")
        self.assertEqual(mark["cut"], 2)
        status, actual = call(self.room.site, "GET", self.path + "/appearances")
        self.assertEqual(status, 200, actual)
        self.assert_rows(self.section("s1", "m1"), 2, actual["rows"], ["h2", "h1"])

    def test_original_delivery_stays_eligible(self):
        self.mark("m1")
        self.lose_b("before")
        body = {"request_id": "s1", "mark_id": "m1"}
        status, result = call(self.room.teacher, "POST", self.path + "/sections", body)
        self.assertIn(status, (200, 202), result)
        if status == 202:
            self.assertEqual(result["status"], "pending")
            self.assertNotIn("artifact_id", result)
        code, second = self.room.relay.release(self.case["round_id"], "qB")
        self.assertEqual((code, second.get("sequence")), (200, 2), second)
        section = self.section("s1", "m1")
        self.assert_rows(section, 1, [self.first], ["h2"])
        if status == 200:
            self.assertEqual(result, section)

    def test_marks_cannot_be_skipped_or_reused_for_a_second_section(self):
        self.mark("m1")
        second = self.show("B")
        mark = self.mark("m2")
        self.assertEqual(mark["cut"], 2)
        self.section("s2", "m2", expected=409)
        first = self.section("s1", "m1")
        self.section("s1", "m2", expected=409)
        self.section("another-s1", "m1", expected=409)
        last = self.section("s2", "m2")
        self.assert_rows(last, 2, [second], ["h1"])
        final = post(self.room, self.path + "/closings", {"request_id": "end"})
        self.assertEqual(final["section_artifact_ids"], [first["artifact_id"], last["artifact_id"]])
        self.assertEqual([row["beat_id"] for row in final["rows"]], ["h2", "h1"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
