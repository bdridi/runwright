"""The questions of a run as the bubbles of its journey count them (`dashboard/questions.py`): what one question is, who
held a question to the owner (ADR 0004) and which one still waits."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from runwright.adapters.sqlite_store import SqliteStore
from runwright.dashboard.questions import questions_of
from tests.fixtures import studio_states
from tests.test_run_journey_canvas import _Canvas

RUN = "build-42-11fe"


class _Journal(unittest.TestCase):
    """The journal of one run, written as the engine writes it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "runwright.db"
        self.store = SqliteStore(path)
        self.addCleanup(self.store.close)
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)

    def log(self, kind, node, **data):
        self.store.append(RUN, kind, node, data)

    def start(self, node):
        self.log("node_started", node, passage=1)

    def ask(self, to, ask_id="q1", node="code"):
        self.log("question", node, to=to, question="Which one?", ask_id=ask_id)

    def escalate(self, to="first-mate", node="code"):
        self.log("escalation", node, cause="question", to=to, context="developer asks owner")

    def remedy(self, remedy="answer", node="code", **data):
        self.log("remedy", node, remedy=remedy, **data)

    def answer(self, ask_id="q1", by="owner", node="code"):
        self.log("answer", node, ask_id=ask_id, by=by, answer="That one.")

    def questions(self, status="running", node="code", owner="first-mate"):
        return questions_of(self.connection, {"id": RUN, "status": status, "node": node, "owner": owner})


def row(to, count=1, waits=False, node="code"):
    return {"node": node, "to": to, "count": count, "waits": waits}


class CountTest(_Journal):
    def test_one_row_per_step_and_per_one_asked_in_the_order_first_asked(self):
        """@run-journey-returns-and-questions-C3"""
        self.start("plan")
        self.ask("product", "a", node="plan")
        self.start("code")
        self.ask("architect", "b")
        self.ask("product", "c")
        self.ask("architect", "d")
        self.assertEqual([row("product", node="plan"), row("architect", 2, True), row("product", 1, True)],
                         self.questions())

    def test_ninety_six_questions_are_counted_exactly(self):
        """@run-journey-returns-and-questions-C3"""
        self.start("code")
        for number in range(96):
            self.ask("architect", f"q{number}")
        self.assertEqual([row("architect", 96, True)], self.questions())

    def test_one_question_sent_again_and_again_is_one_question(self):
        """@run-journey-returns-and-questions-C3"""
        self.start("code")
        for _ in range(96):
            self.ask("architect")
        self.assertEqual([row("architect", 1, True)], self.questions())

    def test_a_question_belongs_to_the_step_it_was_first_asked_in(self):
        self.start("code")
        self.ask("architect", node="code")
        self.start("review")
        self.ask("architect", node="review")
        self.assertEqual(["code"], [found["node"] for found in self.questions(node="review")])

    def test_the_count_stays_exact_past_the_events_a_page_receives(self):
        for _ in range(2100):
            self.log("fact", "code", text="working")
        self.start("code")
        self.ask("architect")
        self.assertEqual([row("architect", 1, True)], self.questions())


class HolderTest(_Journal):
    def setUp(self):
        super().setUp()
        self.start("code")
        self.ask("owner")

    def held_by(self, **run):
        return [found["to"] for found in self.questions(**run)]

    def test_the_director_held_the_one_they_answered(self):
        """@run-journey-returns-and-questions-C3"""
        self.escalate()
        self.remedy(answer="That one.")
        self.answer()
        self.assertEqual(["director"], self.held_by())

    def test_the_first_mate_held_the_one_they_answered_alone(self):
        """@run-journey-returns-and-questions-C3"""
        self.escalate()
        self.remedy(answer="That one.", decided_alone=True)
        self.answer()
        self.assertEqual(["first-mate"], self.held_by())

    def test_an_open_question_is_held_by_the_one_it_was_sent_to(self):
        """@run-journey-returns-and-questions-C3"""
        self.escalate("captain:bakery:40")
        self.assertEqual([row("captain", 1, True)], self.questions(status="escalated"))

    def test_a_question_sent_straight_to_the_director_is_theirs(self):
        self.escalate("director")
        self.assertEqual(["director"], self.held_by(status="escalated"))

    def test_a_question_handed_to_a_role_stays_the_first_mate_s(self):
        """@run-journey-returns-and-questions-C3"""
        self.escalate()
        self.remedy("consult", role="architect")
        self.log("answer", "code", by="architect", answer="That one.")
        self.start("code")
        self.assertEqual([row("first-mate")], self.questions())

    def test_without_an_escalation_the_run_s_owner_holds_it(self):
        self.assertEqual(["captain"], self.held_by(owner="captain:bakery:40"))


class WaitTest(_Journal):
    def setUp(self):
        super().setUp()
        self.start("code")
        self.ask("architect")

    def waits(self, **run):
        return [found["waits"] for found in self.questions(**run)]

    def test_an_answered_question_waits_no_more(self):
        self.answer(by="architect")
        self.assertEqual([False], self.waits())

    def test_a_question_left_behind_when_its_step_started_again_waits_no_more(self):
        """@run-journey-returns-and-questions-C3"""
        self.start("code")
        self.assertEqual([row("architect")], self.questions())

    def test_a_question_sent_again_after_its_step_started_again_waits(self):
        self.start("code")
        self.ask("architect")
        self.assertEqual([True], self.waits())

    def test_a_question_of_another_step_than_the_one_being_played_does_not_wait(self):
        self.assertEqual([False], self.waits(node="review"))

    def test_nothing_waits_on_a_run_that_is_not_live(self):
        """@run-journey-returns-and-questions-C3"""
        for status in ("done", "failed", "parked"):
            with self.subTest(status):
                self.assertEqual([False], self.waits(status=status))


class RunPageTest(_Canvas):
    def test_the_page_of_a_run_receives_its_questions(self):
        """@run-journey-returns-and-questions-C3"""
        with sqlite3.connect(Path(self.folder.name) / "runwright.db") as connection:
            studio_states._event(connection, "build-42-11fe", "2026-12-30T10:00:00+00:00", "question", "proof",
                                 {"to": "architect", "question": "Which one?", "ask_id": "q1"})
        connection.close()
        self.assertEqual([row("architect", 1, True, "proof")], self.get_json("/api/run/build-42-11fe")["questions"])


if __name__ == "__main__":
    unittest.main()
